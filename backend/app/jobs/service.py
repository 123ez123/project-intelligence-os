from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import JobStatus, JobType
from app.db.models import SystemJob


class InvalidJobTransition(ValueError):
    pass


class JobIdempotencyConflict(ValueError):
    """同一幂等键已经属于其他 owner，不能把任务跨 owner 复用。"""


@dataclass(frozen=True)
class JobCreationResult:
    job: SystemJob
    created: bool


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


async def create_job(
    session: AsyncSession,
    *,
    job_type: JobType,
    request_id: str,
    dedupe_key: str,
    payload: dict[str, Any] | None = None,
    owner_id: str | None = None,
    max_retries: int = 2,
    estimated_cost_cny: Decimal = Decimal("0"),
) -> JobCreationResult:
    """幂等创建 Job。

    request_id 追踪一次外部请求，dedupe_key 代表这次业务行为。
    两者都有数据库唯一约束，避免服务重启或重复 webhook 造成重复付费。
    """

    idempotency_filter = (SystemJob.request_id == request_id) | (SystemJob.dedupe_key == dedupe_key)
    if owner_id is None:
        # 兼容内部旧调用：没有 owner 的任务仍沿用历史上的全局幂等语义。
        existing = await session.scalar(select(SystemJob).where(idempotency_filter))
    else:
        # 有 owner 的调用必须先在 owner 范围内查找，避免把另一个用户的任务当成自己的结果。
        existing = await session.scalar(
            select(SystemJob).where(idempotency_filter, SystemJob.owner_id == owner_id)
        )
        if existing is None:
            # 当前数据库仍对 request_id/dedupe_key 使用全局唯一约束，尚未支持不同 owner
            # 使用相同键创建两条记录。显式返回业务冲突，避免后续 INSERT 变成 500。
            conflicting = await session.scalar(select(SystemJob).where(idempotency_filter))
            if conflicting is not None:
                raise JobIdempotencyConflict(
                    "request_id or dedupe_key is already used by another owner"
                )
    if existing:
        return JobCreationResult(job=existing, created=False)

    job = SystemJob(
        owner_id=owner_id,
        job_type=job_type,
        status=JobStatus.QUEUED,
        request_id=request_id,
        dedupe_key=dedupe_key,
        payload=payload or {},
        max_retries=max_retries,
        estimated_cost_cny=estimated_cost_cny,
    )
    session.add(job)
    try:
        await session.commit()
    except IntegrityError:
        # 两个 worker 同时提交时，最后一道数据库唯一约束会拦住重复。
        await session.rollback()
        if owner_id is None:
            existing = await session.scalar(select(SystemJob).where(idempotency_filter))
        else:
            existing = await session.scalar(
                select(SystemJob).where(idempotency_filter, SystemJob.owner_id == owner_id)
            )
            if existing is None:
                # 并发提交时，另一个 owner 可能刚刚抢先写入全局唯一键；转成可识别的业务错误。
                conflicting = await session.scalar(select(SystemJob).where(idempotency_filter))
                if conflicting is not None:
                    raise JobIdempotencyConflict(
                        "request_id or dedupe_key is already used by another owner"
                    )
        if existing is None:
            raise
        return JobCreationResult(job=existing, created=False)

    await session.refresh(job)
    return JobCreationResult(job=job, created=True)


async def mark_running(
    session: AsyncSession,
    job: SystemJob,
    *,
    lease_seconds: int,
    now: datetime | None = None,
) -> SystemJob:
    current = now or utc_now()
    # 用条件 UPDATE 原子领取任务。两个 Worker 即使拿到同一条旧对象，也只有一个能成功。
    claimed = await session.execute(
        update(SystemJob)
        .where(SystemJob.id == job.id, SystemJob.status == JobStatus.QUEUED)
        .values(
            status=JobStatus.RUNNING,
            started_at=current,
            heartbeat_at=current,
            lease_expires_at=current + timedelta(seconds=lease_seconds),
        )
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        await session.rollback()
        raise InvalidJobTransition("job was already claimed by another worker")
    await session.commit()
    await session.refresh(job)
    return job


async def mark_waiting_approval(
    session: AsyncSession,
    job: SystemJob,
    *,
    error_code: str,
    message: str,
) -> SystemJob:
    if job.status not in {JobStatus.QUEUED, JobStatus.RUNNING}:
        raise InvalidJobTransition(f"{job.status} cannot transition to WAITING_APPROVAL")

    job.status = JobStatus.WAITING_APPROVAL
    job.error_code = error_code
    job.error_message = message
    job.lease_expires_at = None
    await session.commit()
    await session.refresh(job)
    return job


async def mark_succeeded(
    session: AsyncSession,
    job: SystemJob,
    *,
    result: dict[str, Any] | None = None,
    actual_cost_cny: Decimal | None = None,
    now: datetime | None = None,
) -> SystemJob:
    if job.status != JobStatus.RUNNING:
        raise InvalidJobTransition(f"{job.status} cannot transition to SUCCEEDED")

    job.status = JobStatus.SUCCEEDED
    job.result = result or {}
    job.actual_cost_cny = actual_cost_cny
    job.completed_at = now or utc_now()
    job.lease_expires_at = None
    await session.commit()
    await session.refresh(job)
    return job


async def mark_failed(
    session: AsyncSession,
    job: SystemJob,
    *,
    error_code: str,
    error_message: str,
    now: datetime | None = None,
) -> SystemJob:
    if job.status not in {JobStatus.RUNNING, JobStatus.QUEUED}:
        raise InvalidJobTransition(f"{job.status} cannot transition to FAILED")

    job.status = JobStatus.FAILED
    job.error_code = error_code
    job.error_message = error_message
    job.completed_at = now or utc_now()
    job.lease_expires_at = None
    await session.commit()
    await session.refresh(job)
    return job


async def retry_failed(session: AsyncSession, job: SystemJob) -> SystemJob:
    if job.status != JobStatus.FAILED:
        raise InvalidJobTransition(f"{job.status} cannot be retried")
    if job.retry_count >= job.max_retries:
        raise InvalidJobTransition("job retry limit reached")

    job.retry_count += 1
    job.status = JobStatus.QUEUED
    job.started_at = None
    job.completed_at = None
    job.error_code = None
    job.error_message = None
    await session.commit()
    await session.refresh(job)
    return job


async def recover_stale_jobs(
    session: AsyncSession, *, now: datetime | None = None
) -> tuple[int, int]:
    """恢复因进程退出而遗留的 RUNNING Job。

    未超重试上限的任务重新排队；已达上限的任务失败收敛。
    不碰 WAITING_APPROVAL，避免重启绕过人工批准。
    """

    current = now or utc_now()
    jobs = list(
        await session.scalars(
            select(SystemJob).where(
                SystemJob.status == JobStatus.RUNNING,
                SystemJob.lease_expires_at.is_not(None),
                SystemJob.lease_expires_at < current,
            )
        )
    )

    requeued = 0
    failed = 0
    for job in jobs:
        job.lease_expires_at = None
        job.heartbeat_at = None
        if job.retry_count < job.max_retries:
            job.retry_count += 1
            job.status = JobStatus.QUEUED
            job.started_at = None
            job.error_code = "WORKER_RESTARTED"
            job.error_message = "Worker lease expired; job requeued safely."
            requeued += 1
        else:
            job.status = JobStatus.FAILED
            job.completed_at = current
            job.error_code = "RETRY_LIMIT_REACHED"
            job.error_message = "Worker lease expired and retry limit was reached."
            failed += 1

    await session.commit()
    return requeued, failed
