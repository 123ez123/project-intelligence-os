"""只读系统健康聚合；Web 与 Telegram 共用，避免两套状态判定。"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.enums import JobStatus, JobType, ContentDraftStatus
from app.db.models import ContentDraft
from app.db.models import (
    ProviderUsage, ScheduledTask, SchedulerRuntime, SystemJob,
    TelegramOutbox, TelegramPollingCursor, TelegramUpdate,
    User,
)
from app.users.service import find_owner_by_email


@dataclass(frozen=True)
class SystemHealthSourceSummary:
    source: str
    status: str
    last_activity_at: datetime | None


@dataclass(frozen=True)
class SystemHealthSummary:
    status: str
    last_activity_at: datetime | None
    reason: str
    sources: tuple[SystemHealthSourceSummary, ...]
    stuck_jobs: int
    failed_jobs: int
    waiting_approval: int
    pending_review: int
    today_ai_cost_cny: Decimal
    telegram_status: str


async def get_system_health(session: AsyncSession, *, settings: Settings, owner_id: str | None = None) -> SystemHealthSummary:
    """只输出稳定结论和聚合数字，不泄露原始错误、凭据、进程信息或路径。"""
    owner = await session.get(User, owner_id) if owner_id else await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        return SystemHealthSummary("NOT_STARTED", None, "系统尚未启动", (), 0, 0, 0, 0, Decimal("0"), "NOT_CONFIGURED")
    now = datetime.now(timezone.utc)
    tasks = list(await session.scalars(select(ScheduledTask).where(ScheduledTask.owner_id == owner.id, ScheduledTask.enabled.is_(True))))
    runtime = await session.scalar(select(SchedulerRuntime).where(SchedulerRuntime.owner_id == owner.id))
    stale_before = now - timedelta(seconds=settings.scheduler_poll_seconds * 3)
    last_job_activity = func.coalesce(SystemJob.heartbeat_at, SystemJob.started_at, SystemJob.created_at)
    stuck = int(await session.scalar(select(func.count(SystemJob.id)).where(SystemJob.owner_id == owner.id, SystemJob.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)), last_job_activity < stale_before)) or 0)
    failed = int(await session.scalar(select(func.count(SystemJob.id)).where(SystemJob.owner_id == owner.id, SystemJob.status == JobStatus.FAILED, SystemJob.created_at >= now - timedelta(days=7))) or 0)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    usage = await session.scalars(select(ProviderUsage).where(ProviderUsage.user_id == owner.id, ProviderUsage.created_at >= start))
    cost = sum((Decimal(str(u.actual_cost_cny if u.actual_cost_cny is not None else u.estimated_cost_cny)) for u in usage), Decimal("0"))
    cursor = await session.scalar(select(TelegramPollingCursor).where(TelegramPollingCursor.owner_id == owner.id))
    update = await session.scalar(select(TelegramUpdate).where(TelegramUpdate.owner_id == owner.id).order_by(TelegramUpdate.created_at.desc()).limit(1))
    sent = await session.scalar(select(TelegramOutbox).where(TelegramOutbox.owner_id == owner.id, TelegramOutbox.sent_at.is_not(None)).order_by(TelegramOutbox.sent_at.desc()).limit(1))
    latest: dict[str, SystemJob] = {}
    jobs = await session.scalars(select(SystemJob).where(SystemJob.owner_id == owner.id, SystemJob.job_type == JobType.DISCOVERY, SystemJob.status.in_((JobStatus.SUCCEEDED, JobStatus.FAILED))).order_by(SystemJob.created_at.desc()).limit(100))
    for job in jobs:
        latest.setdefault(str(job.payload.get("source", "unknown")).upper(), job)
    sources = tuple(SystemHealthSourceSummary(source=task.source.value, status="NO_DATA" if latest.get(task.source.value) is None else "FAILED" if latest[task.source.value].status == JobStatus.FAILED else "HEALTHY", last_activity_at=((latest[task.source.value].completed_at or latest[task.source.value].started_at or latest[task.source.value].created_at) if latest.get(task.source.value) else None)) for task in tasks)
    # SQLite 会把带时区时间读成 naive；统一成 UTC 后再比较，兼容 PostgreSQL/SQLite 测试库。
    heartbeat = runtime.last_heartbeat_at if runtime else None
    if heartbeat is not None and heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=timezone.utc)
    stopped = runtime is not None and runtime.stopped_at is not None
    if not tasks or runtime is None:
        overall, reason = "NOT_STARTED", "系统尚未启动"
    elif stopped:
        overall, reason = "STOPPED", "系统已停止"
    elif heartbeat is None or heartbeat < stale_before:
        overall, reason = "ATTENTION", "系统心跳已过期"
    elif any(item.status == "FAILED" for item in sources) or stuck:
        overall, reason = "ATTENTION", "部分任务需要关注"
    else:
        overall, reason = "HEALTHY", "系统运行正常"
    configured = bool(settings.telegram_bot_token and settings.telegram_allowed_chat_id)
    telegram_status = "HEALTHY" if cursor and update and sent else "NOT_CONFIGURED" if not configured else "NO_DATA"
    waiting_approval = int(await session.scalar(select(func.count(SystemJob.id)).where(SystemJob.owner_id == owner.id, SystemJob.status == JobStatus.WAITING_APPROVAL)) or 0)
    pending_review = int(await session.scalar(select(func.count(ContentDraft.id)).where(ContentDraft.owner_id == owner.id, ContentDraft.status == ContentDraftStatus.DRAFT)) or 0)
    return SystemHealthSummary(overall, heartbeat, reason, sources, stuck, failed, waiting_approval, pending_review, cost, telegram_status)
