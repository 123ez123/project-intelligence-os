from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.enums import JobType
from app.db.models import ScheduledTask, SystemJob
from app.scheduler.service import ensure_discovery_schedules, enqueue_due_schedules


NOW = datetime(2026, 9, 1, 8, tzinfo=timezone.utc)


def test_scheduler_interval_constraint_stays_in_model_metadata():
    """防止 ORM 模型与已落地的 PostgreSQL 迁移再次漂移。"""

    constraint_names = {constraint.name for constraint in ScheduledTask.__table__.constraints}

    assert "ck_scheduled_tasks_interval" in constraint_names


def settings() -> Settings:
    return Settings(
        _env_file=None,
        discovery_schedule_interval_seconds=86400,
        github_discovery_max_results=5,
        hacker_news_discovery_max_results=6,
        reddit_discovery_max_results=7,
    )


@pytest.mark.asyncio
async def test_scheduler_persists_three_sources_and_deduplicates_same_tick(session, owner):
    config = settings()
    await ensure_discovery_schedules(
        session,
        owner_id=owner.id,
        settings=config,
        now=NOW,
    )
    first = await enqueue_due_schedules(
        session,
        owner_id=owner.id,
        settings=config,
        now=NOW,
    )
    second = await enqueue_due_schedules(
        session,
        owner_id=owner.id,
        settings=config,
        now=NOW,
    )

    assert first.enqueued_count == 3
    assert second.due_count == 0
    assert await session.scalar(select(func.count(ScheduledTask.id))) == 3
    assert await session.scalar(select(func.count(SystemJob.id))) == 3
    assert set(await session.scalars(select(SystemJob.job_type))) == {JobType.DISCOVERY}


@pytest.mark.asyncio
async def test_scheduler_restart_catches_up_once_not_every_missed_interval(session, owner):
    config = settings()
    tasks = await ensure_discovery_schedules(
        session,
        owner_id=owner.id,
        settings=config,
        now=NOW - timedelta(days=5),
    )
    for task in tasks:
        task.next_run_at = NOW - timedelta(days=5)
    await session.commit()

    summary = await enqueue_due_schedules(
        session,
        owner_id=owner.id,
        settings=config,
        now=NOW,
    )
    refreshed = list(await session.scalars(select(ScheduledTask)))

    assert summary.enqueued_count == 3
    assert await session.scalar(select(func.count(SystemJob.id))) == 3
    assert all(
        (task.next_run_at.replace(tzinfo=timezone.utc) if task.next_run_at.tzinfo is None else task.next_run_at) > NOW
        for task in refreshed
    )
