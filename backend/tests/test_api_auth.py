import httpx
import pytest

from app import main
from app.core.config import Settings
from app.db.session import get_session
from app.main import app


@pytest.mark.asyncio
async def test_production_api_requires_bearer_but_health_and_webhook_keep_own_boundaries(
    session, monkeypatch
):
    settings = Settings(
        _env_file=None,
        app_env="production",
        api_access_token="private-test-token",
        database_url="sqlite+aiosqlite://",
    )
    monkeypatch.setattr(main, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            health = await client.get("/health")
            denied = await client.get("/api/v1/jobs/missing")
            wrong = await client.get(
                "/api/v1/jobs/missing", headers={"Authorization": "Bearer wrong"}
            )
            allowed = await client.get(
                "/api/v1/jobs/missing",
                headers={"Authorization": "Bearer private-test-token"},
            )
            webhook = await client.post("/api/v1/telegram/webhook", json={})
    finally:
        app.dependency_overrides.clear()

    assert health.status_code == 200
    assert denied.status_code == 401
    assert wrong.status_code == 401
    assert allowed.status_code == 404
    assert webhook.status_code != 401


@pytest.mark.asyncio
async def test_production_without_api_token_fails_closed(monkeypatch):
    settings = Settings(_env_file=None, app_env="production", api_access_token=None)
    monkeypatch.setattr(main, "get_settings", lambda: settings)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/dashboard")

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "API_AUTH_NOT_CONFIGURED"
