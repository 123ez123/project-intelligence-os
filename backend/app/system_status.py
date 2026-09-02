"""系统运行状态只读查询；这里不执行任务、不连接外部 Provider。"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import SystemStatusResponse, SystemStatusSourceSummary
from app.core.config import Settings
from app.core.enums import JobStatus
from app.db.models import ProviderUsage, ScheduledTask, SchedulerRuntime, SystemJob


async def load_system_status(session: AsyncSession, *, owner_id: str, settings: Settings) -> SystemStatusResponse:
    now = datetime.now(timezone.utc)
    runtime = await session.scalar(select(SchedulerRuntime).where(SchedulerRuntime.owner_id == owner_id))
    tasks = list((await session.scalars(select(ScheduledTask).where(ScheduledTask.owner_id == owner_id))).all())
    latest_jobs = list((await session.scalars(select(SystemJob).where(SystemJob.owner_id == owner_id).order_by(SystemJob.created_at.desc()).limit(50))).all())
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    daily_cost = await session.scalar(select(func.coalesce(func.sum(ProviderUsage.actual_cost_cny), 0)).where(ProviderUsage.user_id == owner_id, ProviderUsage.created_at >= today))
    failed = sum(1 for job in latest_jobs if job.status in {JobStatus.FAILED, JobStatus.RUNNING} and (job.status == JobStatus.FAILED or (job.lease_expires_at and job.lease_expires_at < now)))
    sources = []
    for task in tasks:
        success = task.last_enqueued_at
        failure = task.updated_at if task.last_error else None
        sources.append(SystemStatusSourceSummary(source=task.source.value, last_success_at=success, last_failure_at=failure, state="FAILED" if task.last_error else ("HEALTHY" if success else "NOT_STARTED")))
    heartbeat = runtime.last_heartbeat_at if runtime else None
    stale = heartbeat is not None and heartbeat < now - timedelta(seconds=settings.scheduler_poll_seconds * 3)
    latest = max([x for x in [heartbeat, *(task.last_enqueued_at for task in tasks)] if x], default=None)
    if not tasks or runtime is None:
        status, reason = "尚未启动", "自动采集尚未启动。"
    elif runtime.stopped_at:
        status, reason = "已停止", "自动采集已停止。"
    elif stale:
        status, reason = "需要关注", "Scheduler 心跳已过期。"
    elif failed:
        status, reason = "需要关注", "有任务失败或卡住。"
    elif any(task.last_error for task in tasks):
        status, reason = "需要关注", "部分发现来源最近失败。"
    else:
        status, reason = "正常", "自动采集心跳新鲜。"
    return SystemStatusResponse(status=status, latest_activity_at=latest, reason=reason, sources=sources, stuck_or_failed_jobs=failed, daily_ai_cost_cny=Decimal(str(daily_cost or 0)), telegram_status="NEEDS_ATTENTION")
