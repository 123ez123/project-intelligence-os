import json
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest

from app.core.config import Settings
from app.providers.deepseek_responses import DeepSeekResponsesProvider
from app.providers.factory import ProviderConfigurationError, create_llm_provider
from app.providers.interfaces import LLMRequest


def _request() -> LLMRequest:
    return LLMRequest(
        prompt_version="deepseek-test-v1",
        instructions="只使用提供的事实，并严格输出 JSON。",
        input_data={"project": "example/repo"},
        output_schema_name="deepseek_test_output",
        output_schema={
            "type": "object",
            "properties": {"answer": {"type": "string"}},
            "required": ["answer"],
            "additionalProperties": False,
        },
        max_output_tokens=200,
        timeout_seconds=5,
        max_retries=0,
    )


@pytest.mark.asyncio
async def test_deepseek_uses_responses_json_schema_and_own_usage_identity():
    seen: httpx.Request | None = None

    def handler(incoming: httpx.Request) -> httpx.Response:
        nonlocal seen
        seen = incoming
        return httpx.Response(
            200,
            json={
                "id": "resp_deepseek_test",
                "status": "completed",
                "model": "deepseek-test-model",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": json.dumps({"answer": "ok"})}
                        ],
                    }
                ],
                "usage": {"input_tokens": 1000, "output_tokens": 500},
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.deepseek.test"
    ) as client:
        provider = DeepSeekResponsesProvider(
            api_key="deepseek-test-secret",
            model="deepseek-test-model",
            api_base_url="https://api.deepseek.test",
            input_cost_cny_per_million=Decimal("1"),
            output_cost_cny_per_million=Decimal("4"),
            client=client,
        )
        response = await provider.request(_request())

    assert seen is not None
    payload = json.loads(seen.content)
    assert seen.url.path == "/responses"
    assert payload["store"] is False
    assert payload["text"]["format"]["type"] == "json_schema"
    assert payload["text"]["format"]["strict"] is True
    assert response.output_data == {"answer": "ok"}
    assert response.usage.provider == "deepseek"
    assert response.usage.model == "deepseek-test-model"
    assert response.usage.estimated_cost_cny == Decimal("0.003")


@pytest.mark.asyncio
async def test_deepseek_can_disable_default_thinking_for_low_cost_structured_task():
    seen: httpx.Request | None = None

    def handler(incoming: httpx.Request) -> httpx.Response:
        nonlocal seen
        seen = incoming
        return httpx.Response(
            200,
            json={
                "id": "resp_deepseek_no_reasoning",
                "status": "completed",
                "model": "deepseek-test-model",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": json.dumps({"answer": "ok"})}
                        ],
                    }
                ],
                "usage": {"input_tokens": 100, "output_tokens": 20},
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.deepseek.test"
    ) as client:
        provider = DeepSeekResponsesProvider(
            api_key="deepseek-test-secret",
            model="deepseek-test-model",
            api_base_url="https://api.deepseek.test",
            input_cost_cny_per_million=Decimal("1"),
            output_cost_cny_per_million=Decimal("4"),
            client=client,
        )
        await provider.request(replace(_request(), reasoning_effort="none"))

    assert seen is not None
    payload = json.loads(seen.content)
    assert payload["reasoning"] == {"effort": "none"}


def test_factory_selects_deepseek_per_task_without_openai_key():
    settings = Settings(
        _env_file=None,
        llm_cheap_provider="deepseek",
        llm_cheap_model="deepseek-test-model",
        deepseek_api_key="deepseek-test-secret",
        deepseek_input_cost_cny_per_million=1,
        deepseek_output_cost_cny_per_million=4,
    )

    provider = create_llm_provider(settings, task="screening")

    assert isinstance(provider, DeepSeekResponsesProvider)
    assert provider.provider_name == "deepseek"
    assert provider.model == "deepseek-test-model"


def test_factory_fails_closed_when_deepseek_key_is_missing():
    settings = Settings(
        _env_file=None,
        llm_reasoning_provider="deepseek",
        llm_reasoning_model="deepseek-test-model",
    )

    with pytest.raises(ProviderConfigurationError, match="DEEPSEEK_API_KEY"):
        create_llm_provider(settings, task="research")


def test_factory_rejects_unknown_deepseek_price_as_free():
    settings = Settings(
        _env_file=None,
        llm_writing_provider="deepseek",
        llm_writing_model="deepseek-test-model",
        deepseek_api_key="deepseek-test-secret",
    )

    with pytest.raises(ProviderConfigurationError, match="unknown price is not free"):
        create_llm_provider(settings, task="writing")


def test_task_configuration_uses_matching_provider_key():
    settings = Settings(
        _env_file=None,
        llm_cheap_provider="deepseek",
        llm_cheap_model="deepseek-test-model",
        openai_api_key="wrong-provider-key",
        deepseek_input_cost_cny_per_million=1,
        deepseek_output_cost_cny_per_million=4,
    )
    assert settings.llm_task_configured("screening") is False

    configured = settings.model_copy(update={"deepseek_api_key": "deepseek-test-secret"})
    assert configured.llm_task_configured("screening") is True
