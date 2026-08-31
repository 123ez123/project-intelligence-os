from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import JobType, SourceType
from app.db.models import ScheduledTask
from app.jobs.service import create_job


@dataclass(frozen=True)
class ScheduleDefinition:
    task_key: str
    source: SourceType
    interval_seconds: int
    payload: dict


@dataclass(frozen=True)
class SchedulerTickSummary:
    due_count: int
    enqueued_count: int
    reused_count: int
    failed_count: int


def default_discovery_schedules(settings) -> tuple[ScheduleDefinition, ...]:
    interval = settings.discovery_schedule_interval_seconds
    return (
        ScheduleDefinition(
            task_key="discovery-github",
            source=SourceType.GITHUB,
            interval_seconds=interval,
            payload={
                "source": "github",
                "query": settings.github_discovery_query,
                "max_results": settings.github_discovery_max_results,
            },
        ),
        ScheduleDefinition(
            task_key="discovery-hacker-news",
            source=SourceType.HACKER_NEWS,
            interval_seconds=interval,
            payload={
                "source": "hacker_news",
                "feed": settings.hacker_news_feed,
                "max_results": settings.hacker_news_discovery_max_results,
            },
        ),
        ScheduleDefinition(
            task_key="discovery-reddit",
            source=SourceType.REDDIT,
            interval_seconds=interval,
            payload={
                "source": "reddit",
                "subreddits": list(settings.reddit_subreddit_list),
                "max_results": settings.reddit_discovery_max_results,
            },
        ),
    )


async def ensure_discovery_schedules(
    session: AsyncSession,
    *,
    owner_id: str,
    settings,
    now: datetime | None = None,
) -> list[ScheduledTask]:
    current = now or datetime.now(timezone.utc)
    tasks: list[ScheduledTask] = []
    for definition in default_discovery_schedules(settings):
        task = await session.scalar(
            select(ScheduledTask).where(
                ScheduledTask.owner_id == owner_id,
                ScheduledTask.task_key == definition.task_key,
            )
        )
        if task is None:
            task = ScheduledTask(
                owner_id=owner_id,
                task_key=definition.task_key,
                source=definition.source,
                interval_seconds=definition.interval_seconds,
                payload=definition.payload,
                next_run_at=current,
                enabled=True,
            )
            session.add(task)
        else:
            # 配置变更只更新未来执行参数，不重置持久化游标。
            task.interval_seconds = definition.interval_seconds
            task.payload = definition.payload
        tasks.append(task)
    await session.commit()
    return tasks


def _advance_after_now(scheduled_for: datetime, *, interval_seconds: int, now: datetime) -> datetime:
    next_run = scheduled_for if scheduled_for.tzinfo else scheduled_for.replace(tzinfo=timezone.utc)
    now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    interval = timedelta(seconds=interval_seconds)
    # 重启补跑只提交一个 Job，然后把游标推进到未来，避免停机后瞬间补出大量请求。
    while next_run <= now:
        next_run += interval
    return next_run


async def enqueue_due_schedules(
    session: AsyncSession,
    *,
    owner_id: str,
    settings,
    now: datetime | None = None,
) -> SchedulerTickSummary:
    current = now or datetime.now(timezone.utc)
    lease_until = current + timedelta(seconds=60)
    due_tasks = list(
        await session.scalars(
            select(ScheduledTask)
            .where(
                ScheduledTask.owner_id == owner_id,
                ScheduledTask.enabled.is_(True),
                ScheduledTask.next_run_at <= current,
                or_(
                    ScheduledTask.lease_expires_at.is_(None),
                    ScheduledTask.lease_expires_at < current,
                ),
            )
            .order_by(ScheduledTask.next_run_at.asc())
        )
    )
    enqueued = reused = failed = 0
    for task in due_tasks:
        claimed = await session.execute(
            update(ScheduledTask)
            .where(
                ScheduledTask.id == task.id,
                ScheduledTask.next_run_at == task.next_run_at,
                or_(
                    ScheduledTask.lease_expires_at.is_(None),
                    ScheduledTask.lease_expires_at < current,
                ),
            )
            .values(lease_expires_at=lease_until)
            .execution_options(synchronize_session=False)
        )
        await session.commit()
        if claimed.rowcount != 1:
            continue
        await session.refresh(task)
        scheduled_for = (
            task.next_run_at
            if task.next_run_at.tzinfo
            else task.next_run_at.replace(tzinfo=timezone.utc)
        )
        dedupe_key = f"schedule:{owner_id}:{task.task_key}:{scheduled_for.isoformat()}"
        try:
            creation = await create_job(
                session,
                job_type=JobType.DISCOVERY,
                request_id=str(uuid4()),
                dedupe_key=dedupe_key,
                payload={
                    **task.payload,
                    "scheduled": True,
                    "schedule_task_id": task.id,
                    "scheduled_for": scheduled_for.isoformat(),
                },
                owner_id=owner_id,
                max_retries=settings.job_default_max_retries,
            )
            enqueued += int(creation.created)
            reused += int(not creation.created)
            task.last_enqueued_at = current
            task.next_run_at = _advance_after_now(
                scheduled_for,
                interval_seconds=task.interval_seconds,
                now=current,
            )
            task.last_error = None
        except Exception as exc:
            failed += 1
            # 单个来源调度异常只记录摘要，其他来源继续提交。
            task.last_error = f"{type(exc).__name__}: {str(exc)[:300]}"
        finally:
            task.lease_expires_at = None
            await session.commit()
    return SchedulerTickSummary(
        due_count=len(due_tasks),
        enqueued_count=enqueued,
        reused_count=reused,
        failed_count=failed,
    )
