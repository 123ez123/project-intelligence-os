import asyncio
from decimal import Decimal
from typing import Awaitable, Callable

import httpx

from app.providers.openai_responses import OpenAIResponsesProvider


class DeepSeekResponsesProvider(OpenAIResponsesProvider):
    """DeepSeek Responses API 适配器。

    DeepSeek 官方 Responses API 支持当前系统依赖的 JSON Schema 输出合同。
    复用经过验证的请求、重试与解析逻辑，但必须用独立 provider 身份记账，
    避免把 DeepSeek 的调用、错误和成本错误标记为 OpenAI。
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
    ) -> None:
        super().__init__(
            api_key=api_key,
            model=model,
            api_base_url=api_base_url,
            input_cost_cny_per_million=input_cost_cny_per_million,
            output_cost_cny_per_million=output_cost_cny_per_million,
            client=client,
            sleep=sleep,
            provider_name="deepseek",
            provider_label="DeepSeek",
        )
