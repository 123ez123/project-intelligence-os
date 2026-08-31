import httpx
import pytest

from app.api import routes
from app.core.config import Settings
from app.db.models import Project
from app.db.session import get_session
from app.main import app


@pytest.mark.asyncio
async def test_content_api_shows_real_empty_state_and_rejects_missing_inputs(session, owner, monkeypatch):
    project = Project(
        owner_id=owner.id,
        canonical_url="https://github.com/example/not-ready",
        title="example/not-ready",
    )
    session.add(project)
    await session.commit()
    settings = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        database_url="sqlite+aiosqlite://",
    )
    monkeypatch.setattr(routes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            workspace = await client.get("/api/v1/content")
            rejected = await client.post(
                f"/api/v1/projects/{project.id}/content-drafts",
                json={"channel": "X"},
            )
    finally:
        app.dependency_overrides.clear()

    assert workspace.status_code == 200
    assert workspace.json()["data_state"] == "empty"
    assert workspace.json()["available_projects"] == []
    assert workspace.json()["persona_initialized"] is False
    assert rejected.status_code == 409
    assert "Research Report" in rejected.json()["detail"]
