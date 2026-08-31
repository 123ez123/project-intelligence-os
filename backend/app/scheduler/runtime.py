from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SchedulerRuntime


class SchedulerAlreadyRunning(RuntimeError):
    pass


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def claim_scheduler_runtime(
    session: AsyncSession,
    *,
    owner_id: str,
    instance_id: str,
    stale_after_seconds: int,
    now: datetime | None = None,
) -> SchedulerRuntime:
    current = _utc(now or datetime.now(timezone.utc))
    stale_before = current - timedelta(seconds=stale_after_seconds)
    runtime = await session.scalar(
        select(SchedulerRuntime)
        .where(SchedulerRuntime.owner_id == owner_id)
        .execution_options(populate_existing=True)
    )
    if runtime is None:
        runtime = SchedulerRuntime(
            owner_id=owner_id,
            instance_id=instance_id,
            started_at=current,
            last_heartbeat_at=current,
            stopped_at=None,
            last_summary={},
        )
        session.add(runtime)
        try:
            await session.commit()
            await session.refresh(runtime)
            return runtime
        except IntegrityError:
            await session.rollback()
            runtime = await session.scalar(
                select(SchedulerRuntime)
                .where(SchedulerRuntime.owner_id == owner_id)
                .execution_options(populate_existing=True)
            )
            if runtime is None:
                raise

    heartbeat = _utc(runtime.last_heartbeat_at)
    if runtime.stopped_at is None and heartbeat >= stale_before:
        raise SchedulerAlreadyRunning("Another scheduler instance still has a fresh heartbeat")

    claimed = await session.execute(
        update(SchedulerRuntime)
        .where(
            SchedulerRuntime.id == runtime.id,
            or_(
                SchedulerRuntime.stopped_at.is_not(None),
                SchedulerRuntime.last_heartbeat_at < stale_before,
            ),
        )
        .values(
            instance_id=instance_id,
            started_at=current,
            last_heartbeat_at=current,
            stopped_at=None,
            last_summary={},
        )
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        await session.rollback()
        raise SchedulerAlreadyRunning("Scheduler runtime was claimed concurrently")
    await session.commit()
    await session.refresh(runtime)
    return runtime


async def heartbeat_scheduler_runtime(
    session: AsyncSession,
    *,
    owner_id: str,
    instance_id: str,
    summary: dict,
    now: datetime | None = None,
) -> bool:
    current = _utc(now or datetime.now(timezone.utc))
    updated = await session.execute(
        update(SchedulerRuntime)
        .where(
            SchedulerRuntime.owner_id == owner_id,
            SchedulerRuntime.instance_id == instance_id,
            SchedulerRuntime.stopped_at.is_(None),
        )
        .values(last_heartbeat_at=current, last_summary=summary)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return updated.rowcount == 1


async def stop_scheduler_runtime(
    session: AsyncSession,
    *,
    owner_id: str,
    instance_id: str,
    now: datetime | None = None,
) -> bool:
    current = _utc(now or datetime.now(timezone.utc))
    updated = await session.execute(
        update(SchedulerRuntime)
        .where(
            SchedulerRuntime.owner_id == owner_id,
            SchedulerRuntime.instance_id == instance_id,
            SchedulerRuntime.stopped_at.is_(None),
        )
        .values(stopped_at=current, last_heartbeat_at=current)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return updated.rowcount == 1
