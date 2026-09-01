from hashlib import sha256

import httpx
import pytest

from app.api import routes
from app.assets.service import create_asset_request
from app.core.config import Settings
from app.core.enums import GeneratedAssetStatus, GeneratedAssetType
from app.db.models import GeneratedAsset
from app.db.session import get_session
from app.main import app
from app.storage.local import LocalObjectStorageProvider

from tests.test_content_learning import _make_draft


@pytest.mark.asyncio
async def test_image_request_and_approval_are_explicit_and_idempotent(session, owner, monkeypatch):
    draft = await _make_draft(session, owner, suffix="asset-api")
    settings = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        database_url="sqlite+aiosqlite://",
        runninghub_api_key="test-key",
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
            assert asset.workflow == "gpt-image-2.0-low-price"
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


@pytest.mark.asyncio
async def test_local_archived_asset_preview_is_owner_scoped_and_hides_disk_path(
    session, owner, monkeypatch, tmp_path
):
    draft = await _make_draft(session, owner, suffix="asset-local-preview")
    payload = b"local-preview-png"
    digest = sha256(payload).hexdigest()
    settings = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        database_url="sqlite+aiosqlite://",
        object_storage_provider="local",
        object_storage_local_path=str(tmp_path / "assets"),
        object_storage_allowed_hosts="cdn.example",
    )
    storage = LocalObjectStorageProvider(root_path=settings.object_storage_local_path)
    stored = await storage.put_object(
        key=f"generated-assets/{owner.id}/asset-preview/{digest}.png",
        data=payload,
        content_type="image/png",
        content_sha256=digest,
    )
    asset = (
        await create_asset_request(
            session,
            owner_id=owner.id,
            draft_id=draft.id,
            expected_version_number=draft.current_version_number,
            asset_type=GeneratedAssetType.SOCIAL_COVER,
            prompt="本地预览",
            request_id="local-preview-request",
            provider="runninghub",
            workflow="workflow-local-preview",
            estimated_cost_cny=0,
        )
    ).asset
    asset.status = GeneratedAssetStatus.SUCCEEDED
    asset.storage_path = stored.storage_path
    asset.content_sha256 = digest
    asset.content_type = "image/png"
    asset.size_bytes = len(payload)
    await session.commit()
    await session.refresh(asset)
    monkeypatch.setattr(routes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            metadata = await client.get(f"/api/v1/assets/{asset.id}")
            preview = await client.get(f"/api/v1/assets/{asset.id}/content")
            # 旧版本素材不能随着草稿投影更新而继续进入审核预览。
            draft.current_version_number += 1
            await session.commit()
            stale = await client.get(f"/api/v1/assets/{asset.id}/content")
            draft.current_version_number -= 1
            await session.commit()
            # 被篡改的逻辑路径和摘要都必须安全失败，不能泄露磁盘内容。
            asset.storage_path = "local://../outside.png"
            await session.commit()
            path_tampered = await client.get(f"/api/v1/assets/{asset.id}/content")
            asset.storage_path = stored.storage_path
            asset.content_sha256 = "0" * 64
            await session.commit()
            hash_tampered = await client.get(f"/api/v1/assets/{asset.id}/content")
            monkeypatch.setattr(
                routes,
                "get_settings",
                lambda: settings.model_copy(update={"app_owner_email": "missing@example.test"}),
            )
            hidden = await client.get(f"/api/v1/assets/{asset.id}/content")
    finally:
        app.dependency_overrides.clear()

    assert metadata.status_code == 200
    assert metadata.json()["preview_available"] is True
    assert "storage_path" not in metadata.json()
    assert str(tmp_path) not in metadata.text
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/png"
    assert preview.headers["x-content-type-options"] == "nosniff"
    assert preview.content == payload
    assert stale.status_code == 404
    assert path_tampered.status_code == 404
    assert hash_tampered.status_code == 404
    assert hidden.status_code == 404
