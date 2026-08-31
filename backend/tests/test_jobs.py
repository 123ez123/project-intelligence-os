from datetime import datetime, timedelta, timezone

import pytest

from app.core.enums import JobStatus, JobType
from app.jobs.service import (
    InvalidJobTransition,
    create_job,
    mark_failed,
    mark_running,
    recover_stale_jobs,
    retry_failed,
)


@pytest.mark.asyncio
async def test_create_job_is_idempotent(session):
    first = await create_job(
        session,
        job_type=JobType.DISCOVERY,
        request_id="request-1",
        dedupe_key="discovery:github:2026-08-31",
    )
    second = await create_job(
        session,
        job_type=JobType.DISCOVERY,
        request_id="request-2",
        dedupe_key="discovery:github:2026-08-31",
    )

    assert first.created is True
    assert second.created is False
    assert second.job.id == first.job.id


@pytest.mark.asyncio
async def test_retry_has_hard_limit(session):
    created = await create_job(
        session,
        job_type=JobType.RESEARCH,
        request_id="request-retry",
        dedupe_key="research:project-1:v1",
        max_retries=1,
    )
    job = await mark_failed(
        session,
        created.job,
        error_code="PROVIDER_TIMEOUT",
        error_message="Provider timed out",
    )
    job = await retry_failed(session, job)
    job = await mark_failed(
        session,
        job,
        error_code="PROVIDER_TIMEOUT",
        error_message="Provider timed out again",
    )

    with pytest.raises(InvalidJobTransition, match="retry limit reached"):
        await retry_failed(session, job)


@pytest.mark.asyncio
async def test_recover_stale_jobs_requeues_or_fails_at_limit(session):
    now = datetime.now(timezone.utc)

    recoverable = (
        await create_job(
            session,
            job_type=JobType.TEST,
            request_id="request-recoverable",
            dedupe_key="test:project-1:l1",
            max_retries=2,
        )
    ).job
    recoverable = await mark_running(session, recoverable, lease_seconds=60, now=now - timedelta(minutes=5))

    exhausted = (
        await create_job(
            session,
            job_type=JobType.CONTENT,
            request_id="request-exhausted",
            dedupe_key="content:project-1:x:v1",
            max_retries=0,
        )
    ).job
    exhausted = await mark_running(session, exhausted, lease_seconds=60, now=now - timedelta(minutes=5))

    requeued, failed = await recover_stale_jobs(session, now=now)

    await session.refresh(recoverable)
    await session.refresh(exhausted)
    assert (requeued, failed) == (1, 1)
    assert recoverable.status == JobStatus.QUEUED
    assert recoverable.retry_count == 1
    assert exhausted.status == JobStatus.FAILED
    assert exhausted.error_code == "RETRY_LIMIT_REACHED"


@pytest.mark.asyncio
async def test_waiting_approval_is_not_recovered_as_runnable(session):
    created = await create_job(
        session,
        job_type=JobType.TEST,
        request_id="request-approval",
        dedupe_key="test:project-2:l3",
    )
    created.job.status = JobStatus.WAITING_APPROVAL
    await session.commit()

    requeued, failed = await recover_stale_jobs(session)

    await session.refresh(created.job)
    assert (requeued, failed) == (0, 0)
    assert created.job.status == JobStatus.WAITING_APPROVAL


@pytest.mark.asyncio
async def test_job_can_only_be_claimed_once(session):
    created = await create_job(
        session,
        job_type=JobType.CONTENT,
        request_id="request-single-claim",
        dedupe_key="content:single-claim",
    )

    await mark_running(session, created.job, lease_seconds=60)

    with pytest.raises(InvalidJobTransition, match="already claimed"):
        await mark_running(session, created.job, lease_seconds=60)
