import httpx
import pytest

from app.api import routes
from app.core.config import Settings
from app.db.session import get_session
from app.main import app


@pytest.mark.asyncio
async def test_persona_api_initializes_adds_example_and_requires_approval(session, owner, monkeypatch):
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
            empty = await client.get("/api/v1/persona")
            initialized = await client.post("/api/v1/persona/initialize")
            example = await client.post(
                "/api/v1/persona/examples",
                json={
                    "example_type": "USER_FINAL",
                    "title": "一篇已确认的最终稿",
                    "content": "先说结论，再给证据。",
                    "topics": ["AI 工具", "AI 工具", "测试"],
                },
            )
            suggestion = await client.post(
                "/api/v1/persona/suggestions",
                json={
                    "target": "CONTENT_RULE",
                    "target_key": "show_failure_points",
                    "proposed_value": {"statement": "明确写出失败点和限制。"},
                    "reason": "多个最终稿都补充了失败点。",
                    "evidence_refs": ["version-1", "version-2"],
                },
            )
            pending = await client.get("/api/v1/persona")
            accepted = await client.patch(
                f"/api/v1/persona/suggestions/{suggestion.json()['id']}",
                json={"decision": "ACCEPTED"},
            )
            final = await client.get("/api/v1/persona")
    finally:
        app.dependency_overrides.clear()

    assert empty.status_code == 200 and empty.json()["initialized"] is False
    assert initialized.status_code == 200 and initialized.json()["profile"]["version"] == 1
    assert example.status_code == 201 and example.json()["topics"] == ["AI 工具", "测试"]
    assert suggestion.status_code == 201
    assert pending.json()["profile"]["version"] == 1
    assert accepted.json()["status"] == "ACCEPTED"
    assert final.json()["profile"]["version"] == 2
    assert any(item["rule_key"] == "show_failure_points" for item in final.json()["content_rules"])
