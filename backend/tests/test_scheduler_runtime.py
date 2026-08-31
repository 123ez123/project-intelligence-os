from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.db.models import SchedulerRuntime
from app.scheduler.runtime import (
    SchedulerAlreadyRunning,
    claim_scheduler_runtime,
    heartbeat_scheduler_runtime,
    stop_scheduler_runtime,
)


NOW = datetime(2026, 9, 1, 8, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_scheduler_runtime_blocks_duplicate_and_allows_clean_restart(session, owner):
    first = await claim_scheduler_runtime(
        session,
        owner_id=owner.id,
        instance_id="instance-a",
        stale_after_seconds=90,
        now=NOW,
    )
    with pytest.raises(SchedulerAlreadyRunning):
        await claim_scheduler_runtime(
            session,
            owner_id=owner.id,
            instance_id="instance-b",
            stale_after_seconds=90,
            now=NOW + timedelta(seconds=30),
        )

    assert await heartbeat_scheduler_runtime(
        session,
        owner_id=owner.id,
        instance_id="instance-a",
        summary={"processed": 3},
        now=NOW + timedelta(seconds=40),
    )
    assert await stop_scheduler_runtime(
        session,
        owner_id=owner.id,
        instance_id="instance-a",
        now=NOW + timedelta(seconds=50),
    )
    restarted = await claim_scheduler_runtime(
        session,
        owner_id=owner.id,
        instance_id="instance-b",
        stale_after_seconds=90,
        now=NOW + timedelta(seconds=60),
    )

    assert restarted.id == first.id
    assert restarted.instance_id == "instance-b"
    assert restarted.stopped_at is None


@pytest.mark.asyncio
async def test_stale_runtime_can_be_taken_over_but_old_instance_cannot_heartbeat(session, owner):
    await claim_scheduler_runtime(
        session,
        owner_id=owner.id,
        instance_id="old",
        stale_after_seconds=60,
        now=NOW,
    )
    runtime = await claim_scheduler_runtime(
        session,
        owner_id=owner.id,
        instance_id="new",
        stale_after_seconds=60,
        now=NOW + timedelta(seconds=61),
    )

    assert runtime.instance_id == "new"
    assert not await heartbeat_scheduler_runtime(
        session,
        owner_id=owner.id,
        instance_id="old",
        summary={},
        now=NOW + timedelta(seconds=62),
    )
    stored = await session.scalar(select(SchedulerRuntime))
    assert stored is not None
    assert stored.instance_id == "new"
