from datetime import datetime, timezone

import httpx
import pytest

from app.api import routes
from app.core.config import Settings
from app.core.enums import JobStatus, JobType
from app.db.models import SystemJob
from app.db.session import get_session
from app.main import app


@pytest.mark.asyncio
async def test_dashboard_latest_job_does_not_expose_provider_result_payload(
    session, owner, monkeypatch
):
    """Dashboard 只给首层 UI 所需摘要，不把供应商临时结果传给浏览器。"""

    session.add(
        SystemJob(
            owner_id=owner.id,
            job_type=JobType.IMAGE,
            status=JobStatus.SUCCEEDED,
            request_id="dashboard-security-request",
            dedupe_key="dashboard-security-dedupe",
            result={
                "result_url": "https://cdn.example.test/image.png?signature=secret",
                "nested": {"provider_payload": "should-not-cross-dashboard-boundary"},
            },
            completed_at=datetime.now(timezone.utc),
        )
    )
    await session.commit()

    settings = Settings(_env_file=None, app_owner_email=owner.email)
    monkeypatch.setattr(routes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get("/api/v1/dashboard")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    assert body["latest_job"]["job_type"] == "IMAGE"
    assert set(body["latest_job"]) == {"id", "job_type", "completed_at"}
    assert "result_url" not in response.text
    assert "signature=secret" not in response.text
    assert "provider_payload" not in response.text
