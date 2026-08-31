import httpx
import pytest
from sqlalchemy import select

from app.api import routes
from app.core.config import Settings
from app.core.enums import JobType
from app.db.models import SystemJob, User
from app.db.session import get_session
from app.jobs.service import create_job
from app.main import app


async def _client_for_owner(session, monkeypatch, owner: User):
    settings = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        app_owner_display_name=owner.display_name,
        database_url="sqlite+aiosqlite://",
    )
    monkeypatch.setattr(routes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_post_job_assigns_configured_owner_and_get_is_scoped(session, owner, monkeypatch):
    client = await _client_for_owner(session, monkeypatch, owner)
    try:
        async with client:
            response = await client.post(
                "/api/v1/jobs",
                json={
                    "job_type": JobType.RESEARCH.value,
                    "request_id": "api-owner-request",
                    "dedupe_key": "api-owner-dedupe",
                },
            )
            assert response.status_code == 201
            job_id = response.json()["job"]["id"]

            stored = await session.scalar(select(SystemJob).where(SystemJob.id == job_id))
            assert stored is not None
            assert stored.owner_id == owner.id

            visible = await client.get(f"/api/v1/jobs/{job_id}")
            assert visible.status_code == 200
            assert visible.json()["id"] == job_id
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_job_hides_other_owner_and_ownerless_jobs(session, owner, monkeypatch):
    other = User(email="other@example.com", display_name="Other")
    session.add(other)
    await session.commit()
    await session.refresh(other)

    other_job = (
        await create_job(
            session,
            job_type=JobType.TEST,
            request_id="other-owner-request",
            dedupe_key="other-owner-dedupe",
            owner_id=other.id,
        )
    ).job
    ownerless_job = (
        await create_job(
            session,
            job_type=JobType.TEST,
            request_id="ownerless-request",
            dedupe_key="ownerless-dedupe",
        )
    ).job

    client = await _client_for_owner(session, monkeypatch, owner)
    try:
        async with client:
            other_response = await client.get(f"/api/v1/jobs/{other_job.id}")
            ownerless_response = await client.get(f"/api/v1/jobs/{ownerless_job.id}")
    finally:
        app.dependency_overrides.clear()

    assert other_response.status_code == 404
    assert ownerless_response.status_code == 404


@pytest.mark.asyncio
async def test_post_job_rejects_idempotency_key_owned_by_another_owner(session, owner, monkeypatch):
    other = User(email="other-conflict@example.com", display_name="Other")
    session.add(other)
    await session.commit()
    await session.refresh(other)
    await create_job(
        session,
        job_type=JobType.TEST,
        request_id="cross-owner-request",
        dedupe_key="cross-owner-dedupe",
        owner_id=other.id,
    )

    client = await _client_for_owner(session, monkeypatch, owner)
    try:
        async with client:
            response = await client.post(
                "/api/v1/jobs",
                json={
                    "job_type": JobType.RESEARCH.value,
                    "request_id": "cross-owner-request",
                    "dedupe_key": "new-dedupe-key",
                },
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "JOB_IDEMPOTENCY_CONFLICT"
