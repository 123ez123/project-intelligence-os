import asyncio
from decimal import Decimal, InvalidOperation
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse

import httpx

from app.providers.interfaces import (
    ImageResult,
    ImageSubmitRequest,
    ImageTask,
    ProviderUsageResult,
)


class ImageProviderError(RuntimeError):
    """对业务暴露的安全错误；不包含 API Key、完整 Prompt 或上游响应体。"""


class ImageProviderRateLimitError(ImageProviderError):
    pass


class ImageProviderMalformedResponse(ImageProviderError):
    pass


class ImageProviderSubmitUnknown(ImageProviderError):
    """提交发生传输错误，远端是否已收费/受理无法确认。"""


class ImageProviderTaskFailed(ImageProviderError):
    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


class ImageProviderCancelUnsupported(ImageProviderError):
    pass


_QUEUED = {"QUEUED", "PENDING", "WAITING"}
_RUNNING = {"RUNNING", "PROCESSING", "IN_PROGRESS"}
_SUCCEEDED = {"SUCCESS", "SUCCEEDED", "COMPLETED"}
_FAILED = {"FAILED", "FAILURE", "ERROR"}
_CANCELLED = {"CANCELLED", "CANCELED"}
_GPT_IMAGE_2_LOW_PRICE = "gpt-image-2.0-low-price"
_GPT_IMAGE_2_LOW_PRICE_PATH = "/openapi/v2/rhart-image-g-2/text-to-image"
_SUPPORTED_ASPECT_RATIOS = {
    "1:1",
    "16:9",
    "9:16",
    "4:3",
    "3:4",
    "3:2",
    "2:3",
}
_SUPPORTED_RESOLUTIONS = {"1k", "2k", "4k"}


def _decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not parsed.is_finite() or parsed < 0:
        return None
    return parsed


class RunningHubProvider:
    """RunningHub 异步图片适配器，支持直接模型 API 和旧工作流 API。

    提交接口没有公开的付费幂等保证，因此 submit 绝不自动重试。查询接口是只读
    操作，才允许有限重试。业务层还应在调用 submit 前持久化 SUBMITTING 状态，
    进程崩溃后宁可人工核对，也不能盲目再次付费。
    """

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        workflow_id: str | None,
        prompt_node_id: str | None,
        prompt_field_name: str,
        estimated_cost_cny: Decimal,
        timeout_seconds: int,
        poll_max_retries: int,
        submit_mode: str = "workflow",
        image_model: str = _GPT_IMAGE_2_LOW_PRICE,
        aspect_ratio: str = "16:9",
        resolution: str = "2k",
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not api_key.strip():
            raise ValueError("RunningHub API key is required")
        normalized_mode = submit_mode.strip().lower()
        if normalized_mode not in {"model_api", "workflow"}:
            raise ValueError("RunningHub submit mode must be model_api or workflow")
        if normalized_mode == "workflow":
            if not workflow_id or not workflow_id.strip():
                raise ValueError("RunningHub workflow id is required")
            if (
                not prompt_node_id
                or not prompt_node_id.strip()
                or not prompt_field_name.strip()
            ):
                raise ValueError("RunningHub prompt node mapping is required")
        elif image_model != _GPT_IMAGE_2_LOW_PRICE:
            raise ValueError("Unsupported RunningHub direct image model")
        if aspect_ratio not in _SUPPORTED_ASPECT_RATIOS:
            raise ValueError("Unsupported RunningHub aspect ratio")
        if resolution not in _SUPPORTED_RESOLUTIONS:
            raise ValueError("Unsupported RunningHub resolution")
        if timeout_seconds <= 0 or poll_max_retries < 0:
            raise ValueError("RunningHub timeout/retry configuration is invalid")

        self.submit_mode = normalized_mode
        self.workflow_id = workflow_id
        self.prompt_node_id = prompt_node_id
        self.prompt_field_name = prompt_field_name
        self.image_model = image_model
        self.aspect_ratio = aspect_ratio
        self.resolution = resolution
        self.model_identity = image_model if normalized_mode == "model_api" else workflow_id
        self.estimated_cost_cny = estimated_cost_cny
        self.timeout_seconds = timeout_seconds
        self.poll_max_retries = poll_max_retries
        self._api_key = api_key
        self._sleep = sleep
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(base_url=base_url.rstrip("/"))
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "RunningHubProvider":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    def estimate_cost(self, request: ImageSubmitRequest) -> Decimal:
        return self.estimated_cost_cny

    async def submit(self, request: ImageSubmitRequest) -> ImageTask:
        if self.submit_mode == "model_api":
            endpoint = _GPT_IMAGE_2_LOW_PRICE_PATH
            payload: dict[str, Any] = {
                "prompt": request.prompt,
                "aspectRatio": self.aspect_ratio,
                "resolution": self.resolution,
            }
        else:
            endpoint = "/task/openapi/create"
            node_info = list(request.metadata.get("node_info_list") or [])
            prompt_replaced = False
            normalized_nodes: list[dict[str, Any]] = []
            for raw_node in node_info:
                if not isinstance(raw_node, dict):
                    continue
                node = dict(raw_node)
                if (
                    str(node.get("nodeId")) == self.prompt_node_id
                    and str(node.get("fieldName")) == self.prompt_field_name
                ):
                    node["fieldValue"] = request.prompt
                    prompt_replaced = True
                normalized_nodes.append(node)
            if not prompt_replaced:
                normalized_nodes.append(
                    {
                        "nodeId": self.prompt_node_id,
                        "fieldName": self.prompt_field_name,
                        "fieldValue": request.prompt,
                    }
                )
            payload = {
                "apiKey": self._api_key,
                "workflowId": request.workflow or self.workflow_id,
                "nodeInfoList": normalized_nodes,
            }
        try:
            response = await self._client.post(
                endpoint,
                json=payload,
                headers=self._headers,
                timeout=httpx.Timeout(request.timeout_seconds or self.timeout_seconds),
            )
        except httpx.TransportError as exc:
            raise ImageProviderSubmitUnknown(
                "RunningHub submit transport error; submission outcome is unknown"
            ) from exc
        # 提交不是幂等操作：服务端 5xx、非 JSON 或缺字段时，不能断言“没有扣费”。
        # 这类不确定结果会进入 SUBMIT_UNKNOWN，由人工核对后再决定下一步。
        if response.status_code >= 500:
            raise ImageProviderSubmitUnknown(
                "RunningHub submit server error; submission outcome is unknown"
            )
        try:
            body = self._decode_response(response, operation="submit")
        except ImageProviderRateLimitError:
            raise
        except ImageProviderError as exc:
            raise ImageProviderSubmitUnknown(
                "RunningHub submit response was not safely conclusive"
            ) from exc
        wrapped = body.get("data")
        data = wrapped if isinstance(wrapped, dict) else body
        code = body.get("code")
        if (code not in {None, 0, "0"}) or not isinstance(data, dict):
            self._raise_api_error(body, operation="submit")
        task_id = data.get("taskId")
        if not isinstance(task_id, (str, int)) or not str(task_id):
            raise ImageProviderSubmitUnknown(
                "RunningHub accepted response without a task id; submission outcome is unknown"
            )
        raw_status = data.get("taskStatus") or data.get("status") or "QUEUED"
        try:
            normalized_status = self._normalize_status(raw_status)
        except ImageProviderMalformedResponse:
            # taskId 已可信地返回，但状态枚举可能随供应商灰度升级而变化。
            # 此时不能释放预算或再次提交，只能把任务交给人工核对。
            normalized_status = "SUBMIT_UNKNOWN"
        return ImageTask(
            provider_task_id=str(task_id),
            status=normalized_status,
            estimated_cost_cny=self.estimated_cost_cny,
            raw_metadata={
                "client_id": data.get("clientId"),
                "raw_task_status": raw_status,
                "model": self.model_identity,
                "aspect_ratio": (
                    self.aspect_ratio if self.submit_mode == "model_api" else None
                ),
                "resolution_requested": (
                    self.resolution if self.submit_mode == "model_api" else None
                ),
            },
        )

    async def poll(self, provider_task_id: str) -> ImageTask:
        body = await self._query(provider_task_id)
        status = self._status_from_query(body)
        if status == "FAILED":
            raise ImageProviderTaskFailed(
                "RunningHub task failed",
                code=str(body.get("errorCode") or "TASK_FAILED"),
            )
        return ImageTask(
            provider_task_id=provider_task_id,
            status=status,
            estimated_cost_cny=self.estimated_cost_cny,
            raw_metadata={"error_code": body.get("errorCode")},
        )

    async def get_result(self, provider_task_id: str) -> ImageResult:
        body = await self._query(provider_task_id)
        status = self._status_from_query(body)
        if status != "SUCCEEDED":
            if status == "FAILED":
                raise ImageProviderTaskFailed(
                    "RunningHub task failed",
                    code=str(body.get("errorCode") or "TASK_FAILED"),
                )
            raise ImageProviderError(f"RunningHub task result is not ready: {status}")
        results = body.get("results")
        if not isinstance(results, list) or not results:
            raise ImageProviderMalformedResponse("RunningHub success response has no result")
        first = results[0]
        if not isinstance(first, dict) or not isinstance(first.get("url"), str):
            raise ImageProviderMalformedResponse("RunningHub result has no file URL")
        parsed_url = urlparse(first["url"])
        if parsed_url.scheme != "https" or not parsed_url.netloc:
            raise ImageProviderMalformedResponse("RunningHub result URL is not a valid HTTPS URL")
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        # 不能用 ``or`` 取字段：供应商返回数字 0 时，0 是有效的真实成本而不是缺失。
        consume_raw = (
            usage["consumeMoney"]
            if "consumeMoney" in usage
            else body.get("consumeMoney")
        )
        third_party_raw = (
            usage["thirdPartyConsumeMoney"]
            if "thirdPartyConsumeMoney" in usage
            else body.get("thirdPartyConsumeMoney")
        )
        consume = _decimal(consume_raw)
        third_party = _decimal(third_party_raw)
        # 官方字段的合计语义未在文档中完全说明；两项都出现时按相加保守记账，
        # 避免把第三方费用遗漏。原始 usage 会一并保存，后续可用账单校正。
        actual_cost = (
            consume + third_party
            if consume is not None and third_party is not None
            else consume if consume is not None else third_party
        )
        return ImageResult(
            provider_task_id=provider_task_id,
            result_url=first["url"],
            usage=ProviderUsageResult(
                provider="runninghub",
                model=self.model_identity,
                estimated_cost_cny=self.estimated_cost_cny,
                actual_cost_cny=actual_cost,
            ),
            raw_metadata={
                "results": results,
                "usage": usage,
                "model": self.model_identity,
                # 这里只记录请求值；低价渠道的真实输出尺寸必须从下载图片另行核验。
                "aspect_ratio_requested": (
                    self.aspect_ratio if self.submit_mode == "model_api" else None
                ),
                "resolution_requested": (
                    self.resolution if self.submit_mode == "model_api" else None
                ),
                "output_type": first.get("outputType"),
                "task_cost_time": usage.get("taskCostTime") or body.get("taskCostTime"),
            },
        )

    async def cancel(self, provider_task_id: str) -> None:
        try:
            response = await self._client.post(
                "/task/openapi/cancel",
                json={"apiKey": self._api_key, "taskId": provider_task_id},
                headers=self._headers,
                timeout=httpx.Timeout(self.timeout_seconds),
            )
        except httpx.TransportError as exc:
            raise ImageProviderError("RunningHub cancel transport error") from exc
        body = self._decode_response(response, operation="cancel")
        if body.get("code") != 0:
            self._raise_api_error(body, operation="cancel")

    async def _query(self, provider_task_id: str) -> dict[str, Any]:
        response: httpx.Response | None = None
        for attempt in range(self.poll_max_retries + 1):
            try:
                response = await self._client.post(
                    "/openapi/v2/query",
                    json={"taskId": provider_task_id},
                    headers=self._headers,
                    timeout=httpx.Timeout(self.timeout_seconds),
                )
            except httpx.TransportError as exc:
                if attempt >= self.poll_max_retries:
                    raise ImageProviderError("RunningHub query transport error") from exc
                await self._sleep(0.5 * (2**attempt))
                continue
            if response.status_code == 429:
                raise ImageProviderRateLimitError("RunningHub query rate limit reached")
            if response.status_code >= 500 and attempt < self.poll_max_retries:
                await self._sleep(0.5 * (2**attempt))
                continue
            break
        if response is None:
            raise ImageProviderError("RunningHub query failed without a response")
        body = self._decode_response(response, operation="query")
        # V2 正常返回任务对象；同时容忍 data 包装，便于供应商灰度升级。
        data = body.get("data")
        return data if isinstance(data, dict) and "status" in data else body

    def _decode_response(self, response: httpx.Response, *, operation: str) -> dict[str, Any]:
        if response.status_code == 429:
            raise ImageProviderRateLimitError(f"RunningHub {operation} rate limit reached")
        if response.is_error:
            raise ImageProviderError(
                f"RunningHub {operation} failed with status {response.status_code}"
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise ImageProviderMalformedResponse(
                f"RunningHub {operation} response is not JSON"
            ) from exc
        if not isinstance(body, dict):
            raise ImageProviderMalformedResponse(
                f"RunningHub {operation} response must be an object"
            )
        return body

    def _raise_api_error(self, body: dict[str, Any], *, operation: str) -> None:
        code = str(body.get("code") or body.get("errorCode") or "UNKNOWN")
        if code in {"421", "1003"}:
            raise ImageProviderRateLimitError(f"RunningHub {operation} rate limit reached")
        raise ImageProviderTaskFailed(f"RunningHub {operation} was rejected", code=code)

    def _status_from_query(self, body: dict[str, Any]) -> str:
        status = body.get("status")
        if not isinstance(status, str):
            raise ImageProviderMalformedResponse("RunningHub query response has no status")
        return self._normalize_status(status)

    @staticmethod
    def _normalize_status(value: Any) -> str:
        status = str(value).upper()
        if status in _QUEUED:
            return "QUEUED"
        if status in _RUNNING:
            return "RUNNING"
        if status in _SUCCEEDED:
            return "SUCCEEDED"
        if status in _FAILED:
            return "FAILED"
        if status in _CANCELLED:
            return "CANCELLED"
        raise ImageProviderMalformedResponse("RunningHub returned an unknown task status")

    def normalize_error(self, error: Exception) -> str:
        if isinstance(error, ImageProviderError):
            return str(error)
        return "Unexpected RunningHub provider error"
