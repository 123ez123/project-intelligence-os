import json

import httpx
import pytest

from app.telegram_bot.provider import TelegramBotClient, TelegramRateLimitError


@pytest.mark.asyncio
async def test_send_message_uses_plain_text_contract_and_parses_message_id():
    seen: httpx.Request | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen
        seen = request
        return httpx.Response(
            200,
            json={"ok": True, "result": {"message_id": 42, "chat": {"id": 123}}},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://telegram.test"
    ) as client:
        provider = TelegramBotClient(
            token="test-token",
            api_base_url="https://telegram.test",
            timeout_seconds=5,
            max_retries=0,
            client=client,
        )
        result = await provider.send_message(chat_id="123", text="今日推荐")

    assert seen is not None
    assert seen.url.path == "/bottest-token/sendMessage"
    assert seen.headers["content-type"] == "application/json"
    assert result.message_id == "42"
    assert result.chat_id == "123"


@pytest.mark.asyncio
async def test_telegram_server_error_has_finite_retry():
    calls = 0
    sleeps: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(500)
        return httpx.Response(
            200,
            json={"ok": True, "result": {"message_id": 1, "chat": {"id": 123}}},
        )

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://telegram.test"
    ) as client:
        provider = TelegramBotClient(
            token="test-token",
            api_base_url="https://telegram.test",
            timeout_seconds=5,
            max_retries=1,
            client=client,
            sleep=fake_sleep,
        )
        await provider.send_message(chat_id="123", text="test")

    assert calls == 2
    assert sleeps == [0.5]


@pytest.mark.asyncio
async def test_telegram_rate_limit_is_returned_without_tight_retry():
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            429,
            json={"ok": False, "parameters": {"retry_after": 30}},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://telegram.test"
    ) as client:
        provider = TelegramBotClient(
            token="test-token",
            api_base_url="https://telegram.test",
            timeout_seconds=5,
            max_retries=3,
            client=client,
        )
        with pytest.raises(TelegramRateLimitError) as caught:
            await provider.send_message(chat_id="123", text="test")

    assert calls == 1
    assert caught.value.retry_after_seconds == 30


@pytest.mark.asyncio
async def test_set_webhook_sends_secret_and_only_requests_messages():
    seen: httpx.Request | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen
        seen = request
        return httpx.Response(200, json={"ok": True, "result": True})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://telegram.test"
    ) as client:
        provider = TelegramBotClient(
            token="test-token",
            api_base_url="https://telegram.test",
            timeout_seconds=5,
            max_retries=0,
            client=client,
        )
        await provider.set_webhook(
            url="https://example.com/api/v1/telegram/webhook",
            secret_token="webhook_secret",
        )

    assert seen is not None
    assert seen.url.path == "/bottest-token/setWebhook"
    body = json.loads(seen.content)
    assert body["secret_token"] == "webhook_secret"
    assert body["allowed_updates"] == ["message"]
    assert body["drop_pending_updates"] is False
