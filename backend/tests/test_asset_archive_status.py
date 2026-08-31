from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from app.api import routes
from app.core.config import Settings
from app.core.enums import GeneratedAssetStatus, GeneratedAssetType
from app.db.models import GeneratedAsset, User
from app.db.session import get_session
from app.main import app
from app.storage.queries import load_asset_archive_status


def _asset(owner_id: str, name: str, **overrides) -> GeneratedAsset:
    values = {
        "owner_id": owner_id,
        "project_id": f"project-{name}",
        "content_draft_id": f"draft-{name}",
        "content_version_id": f"version-{name}",
        "job_id": f"job-{name}",
        "source_version_number": 1,
        "asset_type": GeneratedAssetType.SOCIAL_COVER,
        "provider": "runninghub",
        "request_id": f"request-{name}",
        "prompt": "测试图片",
        "status": GeneratedAssetStatus.SUCCEEDED,
        "result_url": "https://cdn.example/image.png",
        "storage_attempt_count": 0,
        "result_data": {},
        "estimated_cost_cny": Decimal("0"),
    }
    values.update(overrides)
    return GeneratedAsset(**values)


@pytest.mark.asyncio
async def test_archive_status_uses_db_conditions_and_excludes_active_from_retryable(session, owner):
    now = datetime.now(timezone.utc)
    session.add_all(
        [
            _asset(owner.id, "pending"),
            _asset(
                owner.id,
                "active",
                storage_attempt_count=1,
                storage_lease_expires_at=now + timedelta(days=1),
            ),
            _asset(
                owner.id,
                "retryable",
                storage_attempt_count=2,
                storage_lease_expires_at=now - timedelta(days=1),
                storage_error_code="STORAGE_UPLOAD_FAILED",
                storage_error_message="不应通过 API 输出",
            ),
            _asset(owner.id, "exhausted", storage_attempt_count=3),
            _asset(
                owner.id,
                "third-active",
                storage_attempt_count=3,
                storage_lease_expires_at=now + timedelta(days=1),
            ),
            _asset(owner.id, "archived", storage_attempt_count=1, storage_path="s3://bucket/key"),
            _asset(owner.id, "waiting", status=GeneratedAssetStatus.WAITING_APPROVAL),
        ]
    )
    other = User(email="other@example.com", display_name="Other")
    session.add(other)
    await session.commit()
    session.add(_asset(other.id, "other-pending"))
    await session.commit()

    # naive 输入也必须按 UTC 统一，不让数据库方言决定时间语义。
    status = await load_asset_archive_status(
        session,
        owner_id=owner.id,
        now=now.replace(tzinfo=None),
    )

    assert status.pending == 1
    assert status.active_lease == 2
    assert status.failed_retryable == 1
    assert status.exhausted == 1
    assert status.archived == 1


@pytest.mark.asyncio
async def test_archive_status_api_is_single_owner_read_only_and_does_not_leak_details(
    session, owner, monkeypatch
):
    now = datetime.now(timezone.utc)
    session.add_all(
        [
            _asset(owner.id, "api-pending"),
            _asset(
                owner.id,
                "api-retryable",
                storage_attempt_count=1,
                storage_lease_expires_at=now - timedelta(days=1),
                storage_error_message="secret provider error",
            ),
            _asset(owner.id, "api-archived", storage_path="s3://bucket/asset"),
        ]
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
            response = await client.get("/api/v1/settings/status")
            workspace_response = await client.get("/api/v1/settings")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert workspace_response.status_code == 200
    body = response.json()
    assert body == {
        "status": "NOT_CONFIGURED",
        "message": "对象存储尚未配置；新图片暂不能归档，已有永久副本仍保留。",
        "storage_configured": False,
        "pending": 1,
        "active_lease": 0,
        "failed_retryable": 1,
        "exhausted": 0,
        "archived": 1,
    }
    assert "result_url" not in body
    assert "secret provider error" not in response.text
    assert workspace_response.json()["asset_archive"] == body


@pytest.mark.asyncio
async def test_archive_status_reports_storage_configured_without_returning_credentials(
    session, owner, monkeypatch
):
    session.add(
        _asset(
            owner.id,
            "configured-retryable",
            storage_attempt_count=1,
            storage_error_code="STORAGE_UPLOAD_FAILED",
        )
    )
    await session.commit()
    settings = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        object_storage_provider="s3",
        object_storage_bucket="archive-bucket",
        object_storage_region="us-east-1",
        object_storage_endpoint_url="https://s3.example",
        object_storage_access_key_id="access-key",
        object_storage_secret_access_key="secret-key",
        object_storage_allowed_hosts="cdn.example",
    )
    monkeypatch.setattr(routes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get("/api/v1/settings/status")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["storage_configured"] is True
    assert response.json()["status"] == "ATTENTION"
    assert response.json()["failed_retryable"] == 1
    assert "secret-key" not in response.text
    assert "archive-bucket" not in response.text
