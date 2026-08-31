from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from urllib.parse import urlsplit

import httpx
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import GeneratedAssetStatus
from app.db.models import GeneratedAsset
from app.providers.interfaces import ObjectStorageProvider


MAX_STORAGE_ATTEMPTS = 3
STORAGE_LEASE_SECONDS = 300
ALLOWED_IMAGE_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


class AssetArchiveError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class AssetArchiveSummary:
    processed: int
    archived: int
    failed: int


async def _download_image(
    url: str,
    *,
    allowed_hosts: tuple[str, ...],
    max_bytes: int,
    client: httpx.AsyncClient,
) -> tuple[bytes, str, str]:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in {value.lower() for value in allowed_hosts}:
        raise AssetArchiveError("STORAGE_SOURCE_NOT_ALLOWED", "图片结果地址不在 HTTPS 允许域名中")
    try:
        async with client.stream("GET", url, follow_redirects=False) as response:
            if response.is_redirect:
                raise AssetArchiveError("STORAGE_REDIRECT_REJECTED", "图片下载重定向被拒绝")
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
            extension = ALLOWED_IMAGE_TYPES.get(content_type)
            if extension is None:
                raise AssetArchiveError("STORAGE_TYPE_REJECTED", "结果不是允许的 PNG/JPEG/WebP")
            declared = response.headers.get("content-length")
            if declared and int(declared) > max_bytes:
                raise AssetArchiveError("STORAGE_SIZE_EXCEEDED", "图片超过永久存储大小上限")
            chunks: list[bytes] = []
            size = 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > max_bytes:
                    raise AssetArchiveError("STORAGE_SIZE_EXCEEDED", "图片超过永久存储大小上限")
                chunks.append(chunk)
    except AssetArchiveError:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        raise AssetArchiveError("STORAGE_DOWNLOAD_FAILED", "图片下载失败") from exc
    return b"".join(chunks), content_type, extension


async def archive_asset(
    session: AsyncSession,
    *,
    asset: GeneratedAsset,
    storage: ObjectStorageProvider,
    allowed_hosts: tuple[str, ...],
    max_bytes: int,
    client: httpx.AsyncClient,
) -> GeneratedAsset:
    if asset.status != GeneratedAssetStatus.SUCCEEDED or not asset.result_url:
        raise ValueError("Only succeeded assets with a result URL can be archived")
    if asset.storage_path:
        return asset
    if asset.storage_attempt_count >= MAX_STORAGE_ATTEMPTS:
        return asset

    # 领取归档尝试必须在数据库中原子完成。不能只修改当前 ORM 对象：两个
    # Worker 可能同时读到相同的 attempt_count，随后重复下载并上传同一张图。
    # 用“旧值仍相等”的条件更新，只有 rowcount=1 的 Worker 获得本次尝试。
    current_attempt_count = int(asset.storage_attempt_count or 0)
    now = datetime.now(timezone.utc)
    lease_expires_at = now + timedelta(seconds=STORAGE_LEASE_SECONDS)
    claim = await session.execute(
        update(GeneratedAsset)
        .where(
            GeneratedAsset.id == asset.id,
            GeneratedAsset.status == GeneratedAssetStatus.SUCCEEDED,
            GeneratedAsset.result_url.is_not(None),
            GeneratedAsset.storage_path.is_(None),
            GeneratedAsset.storage_attempt_count == current_attempt_count,
            GeneratedAsset.storage_attempt_count < MAX_STORAGE_ATTEMPTS,
            or_(
                GeneratedAsset.storage_lease_expires_at.is_(None),
                GeneratedAsset.storage_lease_expires_at < now,
            ),
        )
        .values(
            storage_attempt_count=GeneratedAsset.storage_attempt_count + 1,
            storage_lease_expires_at=lease_expires_at,
            storage_error_code="STORAGE_ARCHIVING",
            storage_error_message=None,
        )
        # SQLite 会把时区时间读成 naive datetime；不让 ORM 在 Python 侧重复
        # 评估条件，避免开发环境出现 naive/aware 比较错误。
        .execution_options(synchronize_session=False)
    )
    if claim.rowcount != 1:
        await session.rollback()
        await session.refresh(asset)
        return asset

    # 先提交租约再访问外部 URL；其他 Worker 会看见有效租约并跳过。
    # 若进程崩溃，五分钟后租约自动失效，下一轮仍可继续有限重试。
    await session.commit()
    await session.refresh(asset)
    try:
        data, content_type, extension = await _download_image(
            asset.result_url,
            allowed_hosts=allowed_hosts,
            max_bytes=max_bytes,
            client=client,
        )
        content_sha256 = sha256(data).hexdigest()
        key = f"generated-assets/{asset.owner_id}/{asset.id}/{content_sha256}.{extension}"
        stored = await storage.put_object(
            key=key,
            data=data,
            content_type=content_type,
            content_sha256=content_sha256,
        )
    except AssetArchiveError as exc:
        asset.storage_lease_expires_at = None
        asset.storage_error_code = exc.code
        asset.storage_error_message = str(exc)
        await session.commit()
        return asset
    except Exception:
        asset.storage_lease_expires_at = None
        asset.storage_error_code = "STORAGE_UPLOAD_FAILED"
        asset.storage_error_message = "对象存储上传失败；详细错误仅保留在服务日志"
        await session.commit()
        return asset

    asset.storage_path = stored.storage_path
    asset.storage_lease_expires_at = None
    asset.content_sha256 = stored.content_sha256
    asset.content_type = stored.content_type
    asset.size_bytes = stored.size_bytes
    asset.storage_error_code = None
    asset.storage_error_message = None
    asset.result_data = {
        **asset.result_data,
        "storage": {
            "path": stored.storage_path,
            "content_sha256": stored.content_sha256,
            "content_type": stored.content_type,
            "size_bytes": stored.size_bytes,
            "provider_metadata": stored.raw_metadata,
        },
    }
    await session.commit()
    await session.refresh(asset)
    return asset


async def process_pending_asset_archives(
    session: AsyncSession,
    *,
    storage: ObjectStorageProvider,
    allowed_hosts: tuple[str, ...],
    max_bytes: int,
    client: httpx.AsyncClient,
    limit: int = 10,
) -> AssetArchiveSummary:
    assets = list(
        await session.scalars(
            select(GeneratedAsset)
            .where(
                GeneratedAsset.status == GeneratedAssetStatus.SUCCEEDED,
                GeneratedAsset.result_url.is_not(None),
                GeneratedAsset.storage_path.is_(None),
                GeneratedAsset.storage_attempt_count < MAX_STORAGE_ATTEMPTS,
                or_(
                    GeneratedAsset.storage_lease_expires_at.is_(None),
                    GeneratedAsset.storage_lease_expires_at < datetime.now(timezone.utc),
                ),
            )
            .order_by(GeneratedAsset.completed_at.asc())
            .limit(limit)
        )
    )
    archived = failed = 0
    for asset in assets:
        result = await archive_asset(
            session,
            asset=asset,
            storage=storage,
            allowed_hosts=allowed_hosts,
            max_bytes=max_bytes,
            client=client,
        )
        if result.storage_path:
            archived += 1
        else:
            failed += 1
    return AssetArchiveSummary(processed=len(assets), archived=archived, failed=failed)
