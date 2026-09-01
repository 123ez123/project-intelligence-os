import base64
from datetime import datetime, timedelta, timezone
from hashlib import sha256

import httpx
import pytest
from sqlalchemy import update

from app.assets.service import create_asset_request
from app.core.enums import GeneratedAssetStatus, GeneratedAssetType
from app.providers.interfaces import StoredObject
from app.storage.local import LocalObjectStorageProvider
from app.storage.s3 import S3ObjectStorageProvider
from app.storage.service import archive_asset
from tests.test_content_learning import _make_draft


class FakeObjectStorage:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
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
        if self.error is not None:
            raise self.error
        return StoredObject(
            storage_path=f"s3://test-bucket/{key}",
            content_sha256=content_sha256,
            size_bytes=len(data),
            content_type=content_type,
            raw_metadata={"etag": "etag-1"},
        )


class FakeS3Client:
    def __init__(self) -> None:
        self.arguments: dict[str, object] | None = None

    def put_object(self, **arguments):
        self.arguments = arguments
        return {"ETag": '"etag-1"', "VersionId": "version-1"}


@pytest.mark.asyncio
async def test_local_provider_writes_atomically_and_reads_by_logical_path(tmp_path):
    payload = b"local-png-content"
    digest = sha256(payload).hexdigest()
    provider = LocalObjectStorageProvider(root_path=str(tmp_path / "assets"))

    stored = await provider.put_object(
        key=f"generated-assets/owner/asset/{digest}.png",
        data=payload,
        content_type="image/png",
        content_sha256=digest,
    )
    restored = await provider.read_object(
        storage_path=stored.storage_path,
        expected_sha256=digest,
        max_bytes=1024,
    )

    assert stored.storage_path == f"local://generated-assets/owner/asset/{digest}.png"
    assert str(tmp_path) not in stored.storage_path
    assert restored == payload
    assert not list((tmp_path / "assets").rglob(".asset-*"))


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["../escape.png", "/absolute.png", "safe/../../escape.png", "safe\\escape.png"])
async def test_local_provider_rejects_path_escape(tmp_path, key):
    payload = b"payload"
    provider = LocalObjectStorageProvider(root_path=str(tmp_path / "assets"))

    with pytest.raises(ValueError, match="Invalid local object key|escapes storage root"):
        await provider.put_object(
            key=key,
            data=payload,
            content_type="image/png",
            content_sha256=sha256(payload).hexdigest(),
        )


@pytest.mark.asyncio
async def test_local_provider_detects_tampered_file(tmp_path):
    payload = b"original"
    digest = sha256(payload).hexdigest()
    provider = LocalObjectStorageProvider(root_path=str(tmp_path / "assets"))
    stored = await provider.put_object(
        key=f"generated-assets/owner/asset/{digest}.png",
        data=payload,
        content_type="image/png",
        content_sha256=digest,
    )
    target = provider._target_for_storage_path(stored.storage_path)
    target.write_bytes(b"tampered")

    with pytest.raises(ValueError, match="SHA256"):
        await provider.read_object(
            storage_path=stored.storage_path,
            expected_sha256=digest,
            max_bytes=1024,
        )


async def _make_succeeded_asset(session, owner, *, suffix: str, result_url: str):
    draft = await _make_draft(session, owner, suffix=suffix)
    created = await create_asset_request(
        session,
        owner_id=owner.id,
        draft_id=draft.id,
        expected_version_number=2,
        asset_type=GeneratedAssetType.SOCIAL_COVER,
        prompt="测试归档图片",
        request_id=f"storage-{suffix}-request",
        provider="runninghub",
        workflow="workflow-1",
        estimated_cost_cny=0,
    )
    asset = created.asset
    asset.status = GeneratedAssetStatus.SUCCEEDED
    asset.result_url = result_url
    await session.commit()
    await session.refresh(asset)
    return asset


def _image_client(
    *,
    status_code: int = 200,
    content: bytes = b"png-bytes",
    content_type: str = "image/png",
    headers: dict[str, str] | None = None,
) -> httpx.AsyncClient:
    response_headers = {"content-type": content_type}
    if headers:
        response_headers.update(headers)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code,
            headers=response_headers,
            content=content,
            request=request,
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def _archive(session, asset, storage, client, *, max_bytes: int = 1024):
    return await archive_asset(
        session,
        asset=asset,
        storage=storage,
        allowed_hosts=("cdn.example",),
        max_bytes=max_bytes,
        client=client,
    )


@pytest.mark.asyncio
async def test_successful_archive_persists_permanent_path_and_integrity_metadata(session, owner):
    payload = b"valid-png-payload"
    asset = await _make_succeeded_asset(
        session, owner, suffix="success", result_url="https://cdn.example/result.png"
    )
    storage = FakeObjectStorage()
    async with _image_client(content=payload) as client:
        archived = await _archive(session, asset, storage, client)

    digest = sha256(payload).hexdigest()
    assert archived.storage_path == f"s3://test-bucket/generated-assets/{owner.id}/{asset.id}/{digest}.png"
    assert archived.content_sha256 == digest
    assert archived.content_type == "image/png"
    assert archived.size_bytes == len(payload)
    assert archived.storage_attempt_count == 1
    assert archived.storage_error_code is None
    assert archived.result_data["storage"]["content_sha256"] == digest
    assert storage.calls[0]["content_sha256"] == digest


@pytest.mark.asyncio
async def test_successful_archive_to_local_disk_can_be_read_back(session, owner, tmp_path):
    payload = b"local-archive-png"
    asset = await _make_succeeded_asset(
        session, owner, suffix="local-success", result_url="https://cdn.example/result.png"
    )
    storage = LocalObjectStorageProvider(root_path=str(tmp_path / "assets"))
    async with _image_client(content=payload) as client:
        archived = await _archive(session, asset, storage, client)

    assert archived.storage_path is not None
    assert archived.storage_path.startswith("local://generated-assets/")
    restored = await storage.read_object(
        storage_path=archived.storage_path,
        expected_sha256=archived.content_sha256,
        max_bytes=1024,
    )
    assert restored == payload


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("case", "url", "status_code", "content_type", "headers", "content", "expected_code"),
    [
        (
            "host",
            "https://evil.example/result.png",
            200,
            "image/png",
            {},
            b"payload",
            "STORAGE_SOURCE_NOT_ALLOWED",
        ),
        (
            "redirect",
            "https://cdn.example/result.png",
            302,
            "image/png",
            {"location": "https://other.example/result.png"},
            b"",
            "STORAGE_REDIRECT_REJECTED",
        ),
        (
            "type",
            "https://cdn.example/result.gif",
            200,
            "image/gif",
            {},
            b"gif-payload",
            "STORAGE_TYPE_REJECTED",
        ),
        (
            "size",
            "https://cdn.example/result.png",
            200,
            "image/png",
            {"content-length": "11"},
            b"small",
            "STORAGE_SIZE_EXCEEDED",
        ),
    ],
)
async def test_archive_rejects_untrusted_source_or_unsupported_payload(
    session,
    owner,
    case,
    url,
    status_code,
    content_type,
    headers,
    content,
    expected_code,
):
    asset = await _make_succeeded_asset(session, owner, suffix=f"reject-{case}", result_url=url)
    storage = FakeObjectStorage()
    async with _image_client(
        status_code=status_code,
        content=content,
        content_type=content_type,
        headers=headers,
    ) as client:
        archived = await _archive(session, asset, storage, client, max_bytes=10)

    assert archived.storage_path is None
    assert archived.storage_error_code == expected_code
    assert archived.storage_attempt_count == 1
    assert storage.calls == []


@pytest.mark.asyncio
async def test_archive_stops_after_three_failed_upload_attempts(session, owner):
    asset = await _make_succeeded_asset(
        session, owner, suffix="attempt-limit", result_url="https://cdn.example/result.png"
    )
    storage = FakeObjectStorage(error=RuntimeError("provider secret must not be persisted"))

    for _ in range(3):
        async with _image_client() as client:
            archived = await _archive(session, asset, storage, client)
        await session.refresh(asset)

    assert archived.storage_path is None
    assert archived.storage_attempt_count == 3
    assert len(storage.calls) == 3
    async with _image_client() as client:
        fourth = await _archive(session, asset, storage, client)
    assert fourth.storage_attempt_count == 3
    assert len(storage.calls) == 3


@pytest.mark.asyncio
async def test_archive_upload_error_is_generic_and_does_not_leak_provider_message(session, owner):
    asset = await _make_succeeded_asset(
        session, owner, suffix="error-redaction", result_url="https://cdn.example/result.png"
    )
    secret = "access_key=top-secret-value"
    storage = FakeObjectStorage(error=RuntimeError(secret))
    async with _image_client() as client:
        archived = await _archive(session, asset, storage, client)

    assert archived.storage_error_code == "STORAGE_UPLOAD_FAILED"
    assert archived.storage_error_message == "对象存储上传失败；详细错误仅保留在服务日志"
    assert secret not in archived.storage_error_message


@pytest.mark.asyncio
async def test_s3_provider_sends_sha256_checksum_and_content_metadata():
    payload = b"s3-content"
    digest = sha256(payload).hexdigest()
    client = FakeS3Client()
    provider = S3ObjectStorageProvider(
        bucket="test-bucket",
        region="auto",
        endpoint_url="https://s3.example",
        access_key_id="access-key",
        secret_access_key="secret-key",
        expected_bucket_owner="123456789012",
        client=client,
    )

    stored = await provider.put_object(
        key="generated-assets/test.png",
        data=payload,
        content_type="image/png",
        content_sha256=digest,
    )

    assert client.arguments is not None
    assert client.arguments["ChecksumSHA256"] == base64.b64encode(sha256(payload).digest()).decode("ascii")
    assert client.arguments["Metadata"] == {"content-sha256": digest}
    assert client.arguments["ExpectedBucketOwner"] == "123456789012"
    assert stored.content_sha256 == digest
    assert stored.storage_path == "s3://test-bucket/generated-assets/test.png"


@pytest.mark.asyncio
async def test_archive_claim_uses_compare_and_set_for_attempt_count(session, owner):
    """已被其他 Worker 领取后，旧 ORM 快照不能再次执行上传。"""
    asset = await _make_succeeded_asset(
        session, owner, suffix="stale-claim", result_url="https://cdn.example/result.png"
    )
    # 模拟第一个 Worker 已经在数据库中领取本次尝试，但第二个 Worker
    # 仍持有旧 ORM 快照的情况。第二个 Worker 必须被条件 UPDATE 拒绝。
    await session.execute(
        update(type(asset))
        .where(type(asset).id == asset.id)
        .values(storage_attempt_count=1)
    )
    await session.commit()
    # 直接改缓存值但不标记 ORM 对象 dirty，避免测试中的自动 flush 覆盖
    # 数据库里由另一个 Worker 写入的 attempt_count=1。
    asset.__dict__["storage_attempt_count"] = 0
    asset.__dict__["storage_path"] = None
    second_storage = FakeObjectStorage()
    async with _image_client() as client:
        second = await _archive(session, asset, second_storage, client)

    assert second.storage_path is None
    assert second.storage_attempt_count == 1
    assert second_storage.calls == []


@pytest.mark.asyncio
async def test_archive_active_lease_blocks_a_fresh_worker(session, owner):
    """新 Worker 即使读到最新尝试次数，也不能抢占仍在上传的租约。"""

    asset = await _make_succeeded_asset(
        session, owner, suffix="active-lease", result_url="https://cdn.example/result.png"
    )
    asset.storage_attempt_count = 1
    asset.storage_lease_expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
    asset.storage_error_code = "STORAGE_ARCHIVING"
    await session.commit()
    await session.refresh(asset)

    second_storage = FakeObjectStorage()
    async with _image_client() as client:
        result = await _archive(session, asset, second_storage, client)

    assert result.storage_path is None
    assert result.storage_attempt_count == 1
    assert result.storage_error_code == "STORAGE_ARCHIVING"
    assert second_storage.calls == []
