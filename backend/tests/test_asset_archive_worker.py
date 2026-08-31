from decimal import Decimal

import httpx
import pytest

from app.assets.service import create_asset_request
from app.assets.worker import process_image_jobs
from app.core.enums import GeneratedAssetStatus, GeneratedAssetType
from app.providers.interfaces import StoredObject

from tests.test_content_learning import _make_draft


class NoCallImageProvider:
    """本组测试只验证已完成图片的后处理，不应触碰图片供应商。"""

    async def submit(self, request):  # pragma: no cover - 被调用即说明边界失效
        raise AssertionError("archive-only worker run must not submit images")

    async def poll(self, provider_task_id):  # pragma: no cover
        raise AssertionError("archive-only worker run must not poll images")


class FakeObjectStorage:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[dict[str, object]] = []

    async def put_object(
        self,
        *,
        key: str,
        data: bytes,
        content_type: str,
        content_sha256: str,
    ) -> StoredObject:
        self.calls.append(
            {
                "key": key,
                "data": data,
                "content_type": content_type,
                "content_sha256": content_sha256,
            }
        )
        if self.fail:
            raise RuntimeError("provider secret must not reach the asset row")
        return StoredObject(
            storage_path=f"s3://test-bucket/{key}",
            content_sha256=content_sha256,
            size_bytes=len(data),
            content_type=content_type,
        )


def _image_client(content: bytes = b"worker-image") -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "image/png"},
            content=content,
            request=request,
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def _make_succeeded_asset(session, owner, *, suffix: str):
    draft = await _make_draft(session, owner, suffix=suffix)
    created = await create_asset_request(
        session,
        owner_id=owner.id,
        draft_id=draft.id,
        expected_version_number=2,
        asset_type=GeneratedAssetType.SOCIAL_COVER,
        prompt="Worker 归档测试图片",
        request_id=f"archive-worker-{suffix}",
        provider="runninghub",
        workflow="workflow-test",
        estimated_cost_cny=Decimal("0"),
    )
    asset = created.asset
    asset.status = GeneratedAssetStatus.SUCCEEDED
    asset.result_url = "https://cdn.example/image.png"
    await session.commit()
    await session.refresh(asset)
    return asset


@pytest.mark.asyncio
async def test_worker_without_storage_keeps_existing_behavior(session, owner):
    """未配置对象存储时不创建归档请求，也不改变成功图片状态。"""

    asset = await _make_succeeded_asset(session, owner, suffix="disabled")
    summary = await process_image_jobs(
        session,
        provider=NoCallImageProvider(),
        timeout_seconds=10,
    )
    await session.refresh(asset)

    assert summary.archived == 0
    assert summary.archive_failed == 0
    assert summary.failed == 0
    assert asset.status == GeneratedAssetStatus.SUCCEEDED
    assert asset.storage_path is None


@pytest.mark.asyncio
async def test_worker_archives_completed_images_and_reports_archive_count(session, owner):
    asset = await _make_succeeded_asset(session, owner, suffix="success")
    storage = FakeObjectStorage()
    async with _image_client() as client:
        summary = await process_image_jobs(
            session,
            provider=NoCallImageProvider(),
            timeout_seconds=10,
            storage=storage,
            client=client,
            allowed_hosts=("cdn.example",),
            max_bytes=1024,
        )
    await session.refresh(asset)

    assert summary.archived == 1
    assert summary.archive_failed == 0
    assert summary.failed == 0
    assert asset.status == GeneratedAssetStatus.SUCCEEDED
    assert asset.storage_path is not None
    assert len(storage.calls) == 1


@pytest.mark.asyncio
async def test_archive_failure_does_not_turn_generated_image_into_failure(session, owner):
    asset = await _make_succeeded_asset(session, owner, suffix="failed")
    storage = FakeObjectStorage(fail=True)
    async with _image_client() as client:
        summary = await process_image_jobs(
            session,
            provider=NoCallImageProvider(),
            timeout_seconds=10,
            storage=storage,
            client=client,
            allowed_hosts=("cdn.example",),
            max_bytes=1024,
        )
    await session.refresh(asset)

    assert summary.archived == 0
    assert summary.archive_failed == 1
    assert summary.failed == 0
    assert asset.status == GeneratedAssetStatus.SUCCEEDED
    assert asset.storage_path is None
    assert asset.storage_error_code == "STORAGE_UPLOAD_FAILED"
