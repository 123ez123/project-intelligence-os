import asyncio
import json
from decimal import Decimal
from typing import Any, Awaitable, Callable

import httpx

from app.providers.interfaces import LLMRequest, LLMResponse, ProviderUsageResult


class LLMProviderError(RuntimeError):
    """已归一化的 LLM Provider 错误，不包含 Secret 或完整输入。"""


class LLMProviderRateLimitError(LLMProviderError):
    def __init__(self, *, retry_after_seconds: int | None = None) -> None:
        super().__init__("LLM provider rate limit reached")
        self.retry_after_seconds = retry_after_seconds


class LLMProviderMalformedResponse(LLMProviderError):
    def __init__(self, message: str, *, usage: ProviderUsageResult | None = None) -> None:
        super().__init__(message)
        self.usage = usage


def _optional_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


class OpenAIResponsesProvider:
    """OpenAI Responses API 的结构化输出适配器。

    业务层只看 LLMProvider 合同；模型名、价格和 Key 全由配置注入。
    """

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        api_base_url: str,
        input_cost_cny_per_million: Decimal,
        output_cost_cny_per_million: Decimal,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        provider_name: str = "openai",
        provider_label: str = "OpenAI",
    ) -> None:
        self.provider_name = provider_name
        self.provider_label = provider_label
        if not api_key.strip():
            raise ValueError(f"{self.provider_label} API key is required")
        if not model.strip():
            raise ValueError(f"{self.provider_label} model is required")

        self.model = model
        self.input_cost_cny_per_million = input_cost_cny_per_million
        self.output_cost_cny_per_million = output_cost_cny_per_million
        self._sleep = sleep
        self._owns_client = client is None
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        self._client = client or httpx.AsyncClient(base_url=api_base_url.rstrip("/"))

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "OpenAIResponsesProvider":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def request(self, request: LLMRequest) -> LLMResponse:
        payload = {
            "model": self.model,
            "instructions": request.instructions,
            "input": json.dumps(request.input_data, ensure_ascii=False),
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": request.output_schema_name,
                    "strict": True,
                    "schema": request.output_schema,
                }
            },
            "max_output_tokens": request.max_output_tokens,
            "store": False,
        }
        if request.reasoning_effort is not None:
            payload["reasoning"] = {"effort": request.reasoning_effort}

        headers = dict(self._headers)
        if request.client_request_id:
            headers["X-Client-Request-Id"] = request.client_request_id

        response: httpx.Response | None = None
        for attempt in range(request.max_retries + 1):
            try:
                response = await self._client.post(
                    "/responses",
                    json=payload,
                    headers=headers,
                    timeout=httpx.Timeout(request.timeout_seconds),
                )
            except httpx.TransportError as exc:
                if attempt >= request.max_retries:
                    raise LLMProviderError(f"{self.provider_label} transport error") from exc
                await self._sleep(0.5 * (2**attempt))
                continue

            if response.status_code == 429:
                raise LLMProviderRateLimitError(
                    retry_after_seconds=_optional_int(response.headers.get("retry-after"))
                )
            if 500 <= response.status_code < 600:
                if attempt >= request.max_retries:
                    raise LLMProviderError(
                        f"{self.provider_label} server error after retries: {response.status_code}"
                    )
                await self._sleep(0.5 * (2**attempt))
                continue
            if response.is_error:
                raise LLMProviderError(
                    f"{self.provider_label} request failed with status {response.status_code}"
                )
            break

        if response is None:
            raise LLMProviderError(f"{self.provider_label} request failed without a response")

        try:
            body = response.json()
        except ValueError as exc:
            raise LLMProviderMalformedResponse(
                f"{self.provider_label} response is not JSON",
                usage=ProviderUsageResult(provider=self.provider_name, model=self.model),
            ) from exc
        malformed_usage = self._usage_from_body(body)
        if body.get("status") != "completed":
            raise LLMProviderMalformedResponse(
                f"{self.provider_label} response did not complete: {body.get('status', 'missing')}",
                usage=malformed_usage,
            )

        output_text: str | None = None
        for item in body.get("output", []):
            if item.get("type") != "message":
                continue
            for content in item.get("content", []):
                if content.get("type") == "output_text" and isinstance(content.get("text"), str):
                    output_text = content["text"]
                    break
            if output_text is not None:
                break
        if output_text is None:
            raise LLMProviderMalformedResponse(
                f"{self.provider_label} response has no structured output text",
                usage=malformed_usage,
            )

        try:
            output_data = json.loads(output_text)
        except json.JSONDecodeError as exc:
            raise LLMProviderMalformedResponse(
                f"{self.provider_label} structured output is invalid JSON",
                usage=malformed_usage,
            ) from exc
        if not isinstance(output_data, dict):
            raise LLMProviderMalformedResponse(
                f"{self.provider_label} structured output must be an object",
                usage=malformed_usage,
            )

        usage_result = self._usage_from_body(body)
        return LLMResponse(
            output_data=output_data,
            usage=usage_result,
            raw_metadata={
                "response_id": body.get("id"),
                "status": body.get("status"),
                "prompt_version": request.prompt_version,
            },
        )

    def _usage_from_body(self, body: dict[str, Any]) -> ProviderUsageResult:
        usage = body.get("usage") or {}
        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
        return ProviderUsageResult(
            provider=self.provider_name,
            model=str(body.get("model") or self.model),
            input_tokens=input_tokens if isinstance(input_tokens, int) else None,
            output_tokens=output_tokens if isinstance(output_tokens, int) else None,
            estimated_cost_cny=self._estimate_cost(input_tokens, output_tokens),
        )

    def _estimate_cost(self, input_tokens: Any, output_tokens: Any) -> Decimal:
        input_count = Decimal(input_tokens) if isinstance(input_tokens, int) else Decimal("0")
        output_count = Decimal(output_tokens) if isinstance(output_tokens, int) else Decimal("0")
        return (
            input_count * self.input_cost_cny_per_million
            + output_count * self.output_cost_cny_per_million
        ) / Decimal("1000000")

    def normalize_error(self, error: Exception) -> str:
        if isinstance(error, LLMProviderError):
            return str(error)
        return f"Unexpected {self.provider_label} provider error"
