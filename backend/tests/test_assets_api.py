import httpx
import pytest

from app.api import routes
from app.core.config import Settings
from app.core.enums import GeneratedAssetStatus
from app.db.models import GeneratedAsset
from app.db.session import get_session
from app.main import app

from tests.test_content_learning import _make_draft


@pytest.mark.asyncio
async def test_image_request_and_approval_are_explicit_and_idempotent(session, owner, monkeypatch):
    draft = await _make_draft(session, owner, suffix="asset-api")
    settings = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        database_url="sqlite+aiosqlite://",
        runninghub_api_key="test-key",
        runninghub_workflow_id="workflow-1",
        runninghub_prompt_node_id="6",
    )
    monkeypatch.setattr(routes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            requested = await client.post(
                f"/api/v1/content/drafts/{draft.id}/assets",
                json={
                    "asset_type": "SOCIAL_COVER",
                    "prompt": "深色科技氛围，不要文字",
                    "expected_version_number": 2,
                    "request_id": "api-asset-request-1",
                },
            )
            repeated = await client.post(
                f"/api/v1/content/drafts/{draft.id}/assets",
                json={
                    "asset_type": "SOCIAL_COVER",
                    "prompt": "深色科技氛围，不要文字",
                    "expected_version_number": 2,
                    "request_id": "api-asset-request-1",
                },
            )
            detail_before = await client.get(f"/api/v1/content/drafts/{draft.id}")
            approved = await client.post(
                f"/api/v1/assets/{requested.json()['asset']['id']}/approve",
                json={"approval_request_id": "api-asset-approval-1"},
            )
            # 模拟供应商成功回传临时签名 URL，确认公共 API 不会把它发给浏览器。
            asset = await session.get(GeneratedAsset, requested.json()["asset"]["id"])
            assert asset is not None
            asset.status = GeneratedAssetStatus.SUCCEEDED
            asset.result_url = "https://cdn.example/image.png?signature=provider-secret"
            await session.commit()
            public_asset = await client.get(f"/api/v1/assets/{asset.id}")
            detail_after = await client.get(f"/api/v1/content/drafts/{draft.id}")
    finally:
        app.dependency_overrides.clear()

    assert requested.status_code == 202
    assert requested.json()["asset"]["status"] == "WAITING_APPROVAL"
    assert requested.json()["job"]["status"] == "WAITING_APPROVAL"
    assert repeated.status_code == 202
    assert repeated.json()["created"] is False
    assert detail_before.status_code == 200
    assert len(detail_before.json()["generated_assets"]) == 1
    assert approved.status_code == 200
    assert approved.json()["status"] == "QUEUED"
    assert public_asset.status_code == 200
    assert "result_url" not in public_asset.json()
    assert "provider-secret" not in public_asset.text
    assert detail_after.status_code == 200
    assert "result_url" not in detail_after.text
    assert "provider-secret" not in detail_after.text


@pytest.mark.asyncio
async def test_image_request_requires_provider_configuration(session, owner, monkeypatch):
    draft = await _make_draft(session, owner, suffix="asset-unconfigured")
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
            response = await client.post(
                f"/api/v1/content/drafts/{draft.id}/assets",
                json={
                    "asset_type": "PROJECT_HEADER",
                    "prompt": "项目头图",
                    "expected_version_number": 2,
                    "request_id": "api-asset-unconfigured-1",
                },
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
    assert "尚未配置" in response.json()["detail"]
