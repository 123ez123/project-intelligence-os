import httpx
import pytest

from app import main
from app.api import hermes
from app.core.config import Settings
from app.db.models import Project, User
from app.db.session import get_session
from app.main import app


def _settings(owner_email: str, token: str | None = "hermes-test-token") -> Settings:
    return Settings(
        _env_file=None,
        app_env="production",
        database_url="sqlite+aiosqlite://",
        app_owner_email=owner_email,
        api_access_token="full-api-token-must-not-work-here",
        hermes_access_token=token,
    )


@pytest.mark.asyncio
async def test_hermes_requires_its_own_token_even_when_full_api_token_exists(
    session, owner, monkeypatch
):
    settings = _settings(owner.email)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(hermes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            missing = await client.get("/api/v1/hermes/brief")
            full_token = await client.get(
                "/api/v1/hermes/brief",
                headers={"Authorization": "Bearer full-api-token-must-not-work-here"},
            )
            allowed = await client.get(
                "/api/v1/hermes/brief",
                headers={"X-Hermes-Access-Token": "hermes-test-token"},
            )
    finally:
        app.dependency_overrides.clear()

    assert missing.status_code == 401
    assert full_token.status_code == 401
    assert allowed.status_code == 200
    assert allowed.json()["top_projects"] == []


@pytest.mark.asyncio
async def test_hermes_fails_closed_when_its_token_is_not_configured(session, owner, monkeypatch):
    settings = _settings(owner.email, token=None)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(hermes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get(
                "/api/v1/hermes/brief",
                headers={"X-Hermes-Access-Token": "anything"},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "HERMES_API_NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_hermes_search_is_owner_scoped_and_returns_only_safe_project_summary(
    session, owner, monkeypatch
):
    other = User(email="other-hermes@example.com", display_name="Other")
    session.add(other)
    await session.flush()
    session.add_all(
        [
            Project(
                owner_id=owner.id,
                title="Project Intelligence Searchable",
                description="safe description",
                canonical_url="https://example.com/visible",
            ),
            Project(
                owner_id=other.id,
                title="Project Intelligence Hidden",
                description="private description",
                canonical_url="https://example.com/hidden",
            ),
        ]
    )
    await session.commit()
    settings = _settings(owner.email)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(hermes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get(
                "/api/v1/hermes/projects?query=Project%20Intelligence",
                headers={"X-Hermes-Access-Token": "hermes-test-token"},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert [item["title"] for item in body["items"]] == [
        "Project Intelligence Searchable"
    ]
    assert "private description" not in response.text
    assert set(body["items"][0]) == {
        "id", "title", "description", "canonical_url", "sources", "relevance_score",
        "relevance_reason", "trend_score", "test_level", "test_status", "test_confidence",
        "official_test_result", "test_conclusion",
    }
