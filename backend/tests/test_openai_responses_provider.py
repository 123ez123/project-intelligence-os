import json
from decimal import Decimal

import httpx
import pytest

from app.providers.interfaces import LLMRequest
from app.providers.openai_responses import (
    LLMProviderMalformedResponse,
    LLMProviderRateLimitError,
    OpenAIResponsesProvider,
)


def request(*, max_retries: int = 1) -> LLMRequest:
    return LLMRequest(
        prompt_version="test-v1",
        instructions="Only use supplied facts.",
        input_data={"project": "example/repo"},
        output_schema_name="test_output",
        output_schema={
            "type": "object",
            "properties": {"answer": {"type": "string"}},
            "required": ["answer"],
            "additionalProperties": False,
        },
        max_output_tokens=200,
        timeout_seconds=5,
        max_retries=max_retries,
    )


def completed_response() -> dict:
    return {
        "id": "resp_test",
        "status": "completed",
        "model": "test-model",
        "output": [
            {
                "type": "message",
                "content": [{"type": "output_text", "text": json.dumps({"answer": "ok"})}],
            }
        ],
        "usage": {"input_tokens": 1000, "output_tokens": 500},
    }


@pytest.mark.asyncio
async def test_structured_request_does_not_store_prompt_and_records_usage():
    seen: httpx.Request | None = None

    def handler(incoming: httpx.Request) -> httpx.Response:
        nonlocal seen
        seen = incoming
        return httpx.Response(200, json=completed_response())

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.openai.test/v1"
    ) as client:
        provider = OpenAIResponsesProvider(
            api_key="test-secret",
            model="test-model",
            api_base_url="https://api.openai.test/v1",
            input_cost_cny_per_million=Decimal("2"),
            output_cost_cny_per_million=Decimal("8"),
            client=client,
        )
        response = await provider.request(request())

    assert seen is not None
    body = json.loads(seen.content)
    assert seen.url.path == "/v1/responses"
    assert seen.headers["authorization"] == "Bearer test-secret"
    assert body["store"] is False
    assert body["text"]["format"]["type"] == "json_schema"
    assert body["text"]["format"]["strict"] is True
    assert response.output_data == {"answer": "ok"}
    assert response.usage.input_tokens == 1000
    assert response.usage.output_tokens == 500
    assert response.usage.estimated_cost_cny == Decimal("0.006")


@pytest.mark.asyncio
async def test_server_error_retries_only_to_configured_limit():
    calls = 0
    sleeps: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(500, json={"error": "temporary"})
        return httpx.Response(200, json=completed_response())

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.openai.test/v1"
    ) as client:
        provider = OpenAIResponsesProvider(
            api_key="test-secret",
            model="test-model",
            api_base_url="https://api.openai.test/v1",
            input_cost_cny_per_million=Decimal("0"),
            output_cost_cny_per_million=Decimal("0"),
            client=client,
            sleep=fake_sleep,
        )
        await provider.request(request(max_retries=1))

    assert calls == 2
    assert sleeps == [0.5]


@pytest.mark.asyncio
async def test_rate_limit_is_not_retried_aggressively():
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"retry-after": "90"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.openai.test/v1"
    ) as client:
        provider = OpenAIResponsesProvider(
            api_key="test-secret",
            model="test-model",
            api_base_url="https://api.openai.test/v1",
            input_cost_cny_per_million=Decimal("0"),
            output_cost_cny_per_million=Decimal("0"),
            client=client,
        )
        with pytest.raises(LLMProviderRateLimitError) as caught:
            await provider.request(request(max_retries=3))

    assert calls == 1
    assert caught.value.retry_after_seconds == 90


@pytest.mark.asyncio
async def test_malformed_output_preserves_usage_for_conservative_accounting():
    body = completed_response()
    body["output"] = []
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=body))

    async with httpx.AsyncClient(transport=transport, base_url="https://api.openai.test/v1") as client:
        provider = OpenAIResponsesProvider(
            api_key="test-secret",
            model="test-model",
            api_base_url="https://api.openai.test/v1",
            input_cost_cny_per_million=Decimal("2"),
            output_cost_cny_per_million=Decimal("8"),
            client=client,
        )
        with pytest.raises(LLMProviderMalformedResponse) as caught:
            await provider.request(request())

    assert caught.value.usage is not None
    assert caught.value.usage.input_tokens == 1000
    assert caught.value.usage.estimated_cost_cny == Decimal("0.006")
