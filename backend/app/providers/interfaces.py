from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol


@dataclass(frozen=True)
class ProviderUsageResult:
    provider: str
    model: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_cny: Decimal = Decimal("0")
    actual_cost_cny: Decimal | None = None
    request_count: int = 1


@dataclass(frozen=True)
class LLMRequest:
    prompt_version: str
    instructions: str
    input_data: dict[str, Any]
    output_schema_name: str
    output_schema: dict[str, Any]
    max_output_tokens: int
    timeout_seconds: int
    max_retries: int
    # DeepSeek Responses 默认开启高强度思考；低成本结构化任务可显式设为 none，
    # 避免推理 Token 把最终 JSON 挤出 max_output_tokens。None 保持供应商默认行为。
    reasoning_effort: str | None = None
    # 供应商侧请求追踪键；用于对账和支持排查，不宣称具有去重计费语义。
    client_request_id: str | None = None


@dataclass(frozen=True)
class LLMResponse:
    output_data: dict[str, Any]
    usage: ProviderUsageResult
    raw_metadata: dict[str, Any] = field(default_factory=dict)


class LLMProvider(Protocol):
    """业务层只依赖这个合同，不直接依赖任何供应商 SDK。"""

    async def request(self, request: LLMRequest) -> LLMResponse: ...

    def normalize_error(self, error: Exception) -> str: ...


@dataclass(frozen=True)
class ImageSubmitRequest:
    prompt: str
    workflow: str | None
    timeout_seconds: int
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ImageTask:
    provider_task_id: str
    status: str
    estimated_cost_cny: Decimal
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ImageResult:
    provider_task_id: str
    result_url: str
    usage: ProviderUsageResult
    raw_metadata: dict[str, Any] = field(default_factory=dict)


class ImageProvider(Protocol):
    async def submit(self, request: ImageSubmitRequest) -> ImageTask: ...

    async def poll(self, provider_task_id: str) -> ImageTask: ...

    async def cancel(self, provider_task_id: str) -> None: ...

    async def get_result(self, provider_task_id: str) -> ImageResult: ...

    def estimate_cost(self, request: ImageSubmitRequest) -> Decimal: ...

    def normalize_error(self, error: Exception) -> str: ...


@dataclass(frozen=True)
class StoredObject:
    storage_path: str
    content_sha256: str
    size_bytes: int
    content_type: str
    raw_metadata: dict[str, Any] = field(default_factory=dict)


class ObjectStorageProvider(Protocol):
    async def put_object(
        self,
        *,
        key: str,
        data: bytes,
        content_type: str,
        content_sha256: str,
    ) -> StoredObject: ...
