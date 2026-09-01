import json
from decimal import Decimal

import httpx
import pytest

from app.core.config import Settings
from app.providers.factory import create_image_provider
from app.providers.interfaces import ImageSubmitRequest
from app.providers.runninghub import (
    ImageProviderMalformedResponse,
    ImageProviderRateLimitError,
    ImageProviderSubmitUnknown,
    RunningHubProvider,
)


def make_provider(client: httpx.AsyncClient, **overrides) -> RunningHubProvider:
    values = {
        "api_key": "test-runninghub-key",
        "base_url": "https://runninghub.test",
        "workflow_id": "workflow-1",
        "prompt_node_id": "6",
        "prompt_field_name": "text",
        "estimated_cost_cny": Decimal("1.2500"),
        "timeout_seconds": 10,
        "poll_max_retries": 1,
        "submit_mode": "workflow",
        "client": client,
    }
    values.update(overrides)
    return RunningHubProvider(**values)


def image_request() -> ImageSubmitRequest:
    return ImageSubmitRequest(
        prompt="一张简洁的项目封面",
        workflow=None,
        timeout_seconds=8,
        metadata={"client_request_id": "local-only-do-not-send"},
    )


@pytest.mark.asyncio
async def test_default_model_api_uses_gpt_image_2_low_price_2k_16_by_9():
    seen: list[httpx.Request] = []

    def success_handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={"taskId": "rh-g2-1", "status": "RUNNING", "clientId": "client-g2"},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(success_handler), base_url="https://runninghub.test"
    ) as client:
        provider = RunningHubProvider(
            api_key="test-runninghub-key",
            base_url="https://runninghub.test",
            workflow_id=None,
            prompt_node_id=None,
            prompt_field_name="text",
            estimated_cost_cny=Decimal("1.0"),
            timeout_seconds=10,
            poll_max_retries=1,
            submit_mode="model_api",
            image_model="gpt-image-2.0-low-price",
            aspect_ratio="16:9",
            resolution="2k",
            client=client,
        )
        task = await provider.submit(image_request())

    payload = json.loads(seen[0].content)
    assert seen[0].url.path == "/openapi/v2/rhart-image-g-2/text-to-image"
    assert payload == {
        "prompt": "一张简洁的项目封面",
        "aspectRatio": "16:9",
        "resolution": "2k",
    }
    assert "apiKey" not in payload
    assert task.provider_task_id == "rh-g2-1"
    assert task.raw_metadata["model"] == "gpt-image-2.0-low-price"


@pytest.mark.asyncio
async def test_factory_defaults_to_direct_gpt_image_2_without_workflow():
    settings = Settings(_env_file=None, runninghub_api_key="test-runninghub-key")
    provider = create_image_provider(settings)
    try:
        assert settings.runninghub_base_url == "https://www.runninghub.ai"
        assert isinstance(provider, RunningHubProvider)
        assert provider.submit_mode == "model_api"
        assert provider.model_identity == "gpt-image-2.0-low-price"
        assert provider.aspect_ratio == "16:9"
        assert provider.resolution == "2k"
    finally:
        await provider.close()


@pytest.mark.asyncio
async def test_submit_uses_documented_payload_and_never_retries_unknown_outcome():
    seen: list[httpx.Request] = []

    def success_handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "code": 0,
                "msg": "success",
                "data": {"taskId": "rh-1", "taskStatus": "QUEUED", "clientId": "c-1"},
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(success_handler), base_url="https://runninghub.test"
    ) as client:
        task = await make_provider(client).submit(image_request())

    payload = json.loads(seen[0].content)
    assert seen[0].url.path == "/task/openapi/create"
    assert seen[0].headers["authorization"] == "Bearer test-runninghub-key"
    assert "clientRequestId" not in payload
    assert payload["workflowId"] == "workflow-1"
    assert payload["nodeInfoList"] == [
        {"nodeId": "6", "fieldName": "text", "fieldValue": "一张简洁的项目封面"}
    ]
    assert task.provider_task_id == "rh-1" and task.status == "QUEUED"

    calls = 0

    def transport_failure(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("connection lost after send")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(transport_failure), base_url="https://runninghub.test"
    ) as client:
        with pytest.raises(ImageProviderSubmitUnknown):
            await make_provider(client, poll_max_retries=5).submit(image_request())
    assert calls == 1


@pytest.mark.asyncio
async def test_v2_query_retries_read_only_and_preserves_all_results_and_usage():
    calls = 0
    sleeps: list[float] = []
    results = [
        {"url": "https://cdn.test/a.png", "outputType": "png"},
        {"url": "https://cdn.test/b.png", "outputType": "png"},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.url.path == "/openapi/v2/query"
        if calls == 1:
            return httpx.Response(503, json={"error": "temporary"})
        return httpx.Response(
            200,
            json={
                "taskId": "rh-2",
                "status": "SUCCESS",
                "results": results,
                "usage": {"consumeMoney": "0.80", "taskCostTime": "42"},
            },
        )

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://runninghub.test"
    ) as client:
        provider = make_provider(client, sleep=fake_sleep)
        task = await provider.poll("rh-2")
        result = await provider.get_result("rh-2")

    assert task.status == "SUCCEEDED"
    assert result.result_url == "https://cdn.test/a.png"
    assert result.raw_metadata["results"] == results
    assert result.raw_metadata["usage"]["consumeMoney"] == "0.80"
    assert result.usage.actual_cost_cny == Decimal("0.80")
    assert calls == 3 and sleeps == [0.5]


@pytest.mark.asyncio
async def test_rate_limit_and_cancel_are_normalized_without_leaking_response():
    def rate_limited(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"apiKey": "must-not-leak"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(rate_limited), base_url="https://runninghub.test"
    ) as client:
        provider = make_provider(client)
        with pytest.raises(ImageProviderRateLimitError) as caught:
            await provider.poll("rh-3")
    assert "must-not-leak" not in str(caught.value)

    seen_path = ""

    def cancelled(request: httpx.Request) -> httpx.Response:
        nonlocal seen_path
        seen_path = request.url.path
        return httpx.Response(200, json={"code": 0, "msg": "success"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(cancelled), base_url="https://runninghub.test"
    ) as client:
        await make_provider(client).cancel("rh-3")
    assert seen_path == "/task/openapi/cancel"


@pytest.mark.asyncio
async def test_submit_server_or_malformed_success_is_unknown_not_safe_failure():
    def server_error(_: httpx.Request) -> httpx.Response:
        return httpx.Response(502, json={"message": "upstream"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(server_error), base_url="https://runninghub.test"
    ) as client:
        with pytest.raises(ImageProviderSubmitUnknown):
            await make_provider(client).submit(image_request())

    def missing_task(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"code": 0, "data": {"taskStatus": "QUEUED"}})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(missing_task), base_url="https://runninghub.test"
    ) as client:
        with pytest.raises(ImageProviderSubmitUnknown):
            await make_provider(client).submit(image_request())


@pytest.mark.asyncio
async def test_result_requires_https_and_keeps_both_cost_components():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/openapi/v2/query"
        return httpx.Response(
            200,
            json={
                "taskId": "rh-4",
                "status": "SUCCESS",
                "results": [{"url": "https://cdn.test/a.png", "outputType": "png"}],
                "usage": {"consumeMoney": "0.80", "thirdPartyConsumeMoney": "0.20"},
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://runninghub.test"
    ) as client:
        result = await make_provider(client).get_result("rh-4")
    assert result.usage.actual_cost_cny == Decimal("1.00")

    def insecure(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "taskId": "rh-5",
                "status": "SUCCESS",
                "results": [{"url": "http://cdn.test/a.png"}],
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(insecure), base_url="https://runninghub.test"
    ) as client:
        with pytest.raises(ImageProviderMalformedResponse):
            await make_provider(client).get_result("rh-5")


@pytest.mark.asyncio
async def test_result_preserves_numeric_zero_cost_instead_of_treating_it_as_missing():
    def free_result(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "taskId": "rh-free",
                "status": "SUCCESS",
                "results": [{"url": "https://cdn.test/free.png"}],
                "usage": {"consumeMoney": 0, "thirdPartyConsumeMoney": 0},
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(free_result), base_url="https://runninghub.test"
    ) as client:
        result = await make_provider(client).get_result("rh-free")
    assert result.usage.actual_cost_cny == Decimal("0")


@pytest.mark.asyncio
async def test_task_id_with_unknown_status_is_manual_reconciliation_state():
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {"taskId": "rh-new-status", "taskStatus": "PAUSED_BY_PROVIDER"},
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://runninghub.test"
    ) as client:
        task = await make_provider(client).submit(image_request())
    assert task.provider_task_id == "rh-new-status"
    assert task.status == "SUBMIT_UNKNOWN"
