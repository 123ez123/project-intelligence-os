import asyncio
import re
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

import httpx


class TelegramProviderError(RuntimeError):
    """Telegram Provider 的安全错误，不包含 Bot Token 和完整响应。"""

    def __init__(self, message: str, *, error_code: int | None = None, description: str | None = None) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.description = description


def _safe_description(body: dict[str, Any]) -> str | None:
    value = body.get("description")
    if not isinstance(value, str):
        return None
    # URL、疑似 token 和路径一律抹去；只留有限、可诊断的供应商说明。
    value = re.sub(r"https?://\S+", "[url]", value)
    value = re.sub(r"/[^\s]+", "[path]", value)
    value = re.sub(r"\b\d{6,}:[\w-]+\b", "[token]", value)
    return value[:240]


class TelegramRateLimitError(TelegramProviderError):
    def __init__(self, retry_after_seconds: int | None) -> None:
        super().__init__("Telegram rate limit reached")
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True)
class SentTelegramMessage:
    message_id: str
    chat_id: str


class TelegramBotClient:
    def __init__(
        self,
        *,
        token: str,
        api_base_url: str,
        timeout_seconds: int,
        max_retries: int,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not token.strip():
            raise ValueError("Telegram bot token is required")
        self.max_retries = max_retries
        self._sleep = sleep
        self._owns_client = client is None
        self._path = f"/bot{token}"
        self._client = client or httpx.AsyncClient(
            base_url=api_base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds),
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "TelegramBotClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def send_message(
        self,
        *,
        chat_id: str,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> SentTelegramMessage:
        if not 1 <= len(text) <= 4096:
            raise ValueError("Telegram text must contain 1-4096 characters")
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup

        body = await self._post("sendMessage", payload)
        result = body.get("result")
        if not isinstance(result, dict) or not isinstance(result.get("message_id"), int):
            raise TelegramProviderError("Telegram response has no message id")
        chat = result.get("chat")
        returned_chat = chat.get("id") if isinstance(chat, dict) else chat_id
        return SentTelegramMessage(
            message_id=str(result["message_id"]),
            chat_id=str(returned_chat),
        )

    async def set_webhook(self, *, url: str, secret_token: str) -> None:
        if not url.startswith("https://"):
            raise ValueError("Telegram webhook URL must use HTTPS")
        if not secret_token:
            raise ValueError("Telegram webhook secret is required")
        body = await self._post(
            "setWebhook",
            {
                "url": url,
                "secret_token": secret_token,
                "allowed_updates": ["message"],
                "drop_pending_updates": False,
            },
        )
        if body.get("result") is not True:
            raise TelegramProviderError("Telegram did not confirm webhook setup")

    async def get_webhook_info(self) -> dict[str, Any]:
        """只读检查；轮询前必须确认没有 webhook，避免双通道竞争。"""
        body = await self._post("getWebhookInfo", {})
        result = body.get("result")
        if not isinstance(result, dict):
            raise TelegramProviderError("Telegram webhook info is invalid")
        return result

    async def get_updates(self, *, offset: int | None, timeout_seconds: int, limit: int) -> list[dict[str, Any]]:
        if not 0 <= timeout_seconds <= 50 or not 1 <= limit <= 100:
            raise ValueError("Telegram polling bounds are invalid")
        payload: dict[str, Any] = {"timeout": timeout_seconds, "limit": limit, "allowed_updates": ["message"]}
        if offset is not None:
            payload["offset"] = offset
        body = await self._post("getUpdates", payload)
        result = body.get("result")
        if not isinstance(result, list) or not all(isinstance(item, dict) for item in result):
            raise TelegramProviderError("Telegram updates response is invalid")
        return result

    async def _post(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        response: httpx.Response | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = await self._client.post(f"{self._path}/{method}", json=payload)
            except httpx.TransportError as exc:
                if attempt >= self.max_retries:
                    raise TelegramProviderError("Telegram transport error") from exc
                await self._sleep(0.5 * (2**attempt))
                continue

            body = self._safe_json(response)
            if response.status_code == 429:
                parameters = body.get("parameters") if isinstance(body, dict) else None
                retry_after = parameters.get("retry_after") if isinstance(parameters, dict) else None
                raise TelegramRateLimitError(retry_after if isinstance(retry_after, int) else None)
            if 500 <= response.status_code < 600:
                if attempt >= self.max_retries:
                    raise TelegramProviderError(
                        f"Telegram server error after retries: {response.status_code}"
                    )
                await self._sleep(0.5 * (2**attempt))
                continue
            if response.is_error or not isinstance(body, dict) or body.get("ok") is not True:
                raise TelegramProviderError(
                    f"Telegram request failed with status {response.status_code}",
                    error_code=body.get("error_code") if isinstance(body.get("error_code"), int) else response.status_code,
                    description=_safe_description(body),
                )
            return body

        raise TelegramProviderError("Telegram request failed without a response")

    @staticmethod
    def _safe_json(response: httpx.Response) -> dict[str, Any]:
        try:
            body = response.json()
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}
