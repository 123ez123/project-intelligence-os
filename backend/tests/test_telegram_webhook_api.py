import httpx
import pytest

from app.api import routes
from app.core.config import Settings
from app.db.session import get_session
from app.main import app


@pytest.mark.asyncio
async def test_webhook_route_verifies_secret_and_returns_reused_update(session, owner, monkeypatch):
    settings = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        app_owner_display_name=owner.display_name,
        database_url="sqlite+aiosqlite://",
        telegram_allowed_chat_id="123",
        telegram_webhook_secret="correct_secret",
    )
    monkeypatch.setattr(routes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    payload = {
        "update_id": 3001,
        "message": {
            "message_id": 1,
            "chat": {"id": 123},
            "from": {"id": 456},
            "text": "/status",
        },
    }
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            denied = await client.post(
                "/api/v1/telegram/webhook",
                headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
                json=payload,
            )
            accepted = await client.post(
                "/api/v1/telegram/webhook",
                headers={"X-Telegram-Bot-Api-Secret-Token": "correct_secret"},
                json=payload,
            )
            repeated = await client.post(
                "/api/v1/telegram/webhook",
                headers={"X-Telegram-Bot-Api-Secret-Token": "correct_secret"},
                json=payload,
            )
    finally:
        app.dependency_overrides.clear()

    assert denied.status_code == 403
    assert accepted.status_code == 200
    assert accepted.json() == {"accepted": True, "reused": False, "intent": "SYSTEM_STATUS"}
    assert repeated.json() == {"accepted": True, "reused": True, "intent": "SYSTEM_STATUS"}
