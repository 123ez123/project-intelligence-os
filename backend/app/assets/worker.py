from dataclasses import dataclass
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.assets.service import poll_asset, submit_approved_asset, utc_now
from app.core.enums import GeneratedAssetStatus, JobStatus
from app.db.models import GeneratedAsset, SystemJob
from app.providers.interfaces import ImageProvider, ObjectStorageProvider
from app.storage.service import process_pending_asset_archives


@dataclass(frozen=True)
class ImageWorkerSummary:
    submitted: int = 0
    polled: int = 0
    succeeded: int = 0
    failed: int = 0
    submit_unknown: int = 0
    # 归档是图片成功后的独立步骤，因此单独统计，避免运维把归档失败
    # 误读为 RunningHub 生图失败。
    archived: int = 0
    archive_failed: int = 0


async def process_image_jobs(
    session: AsyncSession,
    *,
    provider: ImageProvider,
    timeout_seconds: int,
    limit: int = 10,
    stale_submit_seconds: int = 900,
    storage: ObjectStorageProvider | None = None,
    client: httpx.AsyncClient | None = None,
    allowed_hosts: tuple[str, ...] = (),
    max_bytes: int = 10_000_000,
) -> ImageWorkerSummary:
    """执行一小批生图任务，方便 Scheduler 周期调用。

    SUBMITTING 不会被重置成 QUEUED。只有超过安全窗口的残留任务才收敛为
    SUBMIT_UNKNOWN，等待人工到供应商后台核对，绝不自动再次付费。
    """

    assets = list(
        await session.scalars(
            select(GeneratedAsset)
            .where(
                GeneratedAsset.status.in_(
                    [
                        GeneratedAssetStatus.QUEUED,
                        GeneratedAssetStatus.RUNNING,
                        GeneratedAssetStatus.SUBMITTING,
                        GeneratedAssetStatus.CANCEL_REQUESTED,
                    ]
                )
            )
            .order_by(GeneratedAsset.created_at)
            .limit(limit)
        )
    )
    submitted = polled = succeeded = failed = submit_unknown = 0
    archived = archive_failed = 0
    stale_before = utc_now() - timedelta(seconds=stale_submit_seconds)
    for asset in assets:
        if asset.status == GeneratedAssetStatus.SUBMITTING:
            updated = asset.updated_at
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=stale_before.tzinfo)
            if updated > stale_before:
                continue
            asset.status = GeneratedAssetStatus.SUBMIT_UNKNOWN
            asset.error_code = "SUBMIT_UNKNOWN"
            asset.error_message = (
                "Worker stopped during submit; check RunningHub before any new request."
            )
            job = await session.get(SystemJob, asset.job_id)
            if job is not None:
                job.status = JobStatus.FAILED
                job.error_code = "SUBMIT_UNKNOWN"
                job.error_message = asset.error_message
                job.completed_at = utc_now()
            await session.commit()
            submit_unknown += 1
            continue
        try:
            if asset.status == GeneratedAssetStatus.QUEUED:
                result = await submit_approved_asset(
                    session,
                    asset_id=asset.id,
                    provider=provider,
                    timeout_seconds=timeout_seconds,
                )
                if result.status == GeneratedAssetStatus.RUNNING:
                    submitted += 1
                elif result.status == GeneratedAssetStatus.SUBMIT_UNKNOWN:
                    submit_unknown += 1
                elif result.status == GeneratedAssetStatus.FAILED:
                    failed += 1
                continue

            result = await poll_asset(session, asset_id=asset.id, provider=provider)
            polled += 1
            if result.status == GeneratedAssetStatus.SUCCEEDED:
                succeeded += 1
            elif result.status == GeneratedAssetStatus.FAILED:
                failed += 1
        except Exception:
            # 单个坏任务不得阻塞同批其他图片；业务状态由 service 的明确错误路径负责，
            # 这里只记录失败计数并继续处理下一项，避免 Worker 整批崩溃。
            failed += 1
            await session.rollback()

    # 对象存储是可选能力：未配置时完全跳过，不创建 HTTP 客户端，也不改变
    # 现有图片 Worker 的状态和计数。配置完整时，归档服务自己通过数据库
    # 条件更新原子领取尝试，避免多个 Worker 重复下载/上传同一张图片。
    # 归档属于成功图片的后处理；任何归档异常都不能把 SUCCEEDED 改成 FAILED。
    if storage is not None and client is not None and allowed_hosts:
        try:
            archive_summary = await process_pending_asset_archives(
                session,
                storage=storage,
                allowed_hosts=allowed_hosts,
                max_bytes=max_bytes,
                client=client,
                limit=limit,
            )
            archived = archive_summary.archived
            archive_failed = archive_summary.failed
        except Exception:
            # 归档查询/外部客户端异常也只能反映在归档观察指标中；不能覆盖
            # 前面已经完成的生图结果。单个资产级异常通常已由 storage service
            # 收敛并计数，这里只兜底记录一次批处理级失败。
            await session.rollback()
            archive_failed = 1

    return ImageWorkerSummary(
        submitted=submitted,
        polled=polled,
        succeeded=succeeded,
        failed=failed,
        submit_unknown=submit_unknown,
        archived=archived,
        archive_failed=archive_failed,
    )
