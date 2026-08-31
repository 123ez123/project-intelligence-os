from decimal import Decimal

import pytest

from app.analysis.runner import execute_paid_analysis_job
from app.budget.service import get_daily_committed_cost, reserve_budget, settle_budget
from app.core.enums import JobStatus, JobType
from app.jobs.service import create_job


@pytest.mark.asyncio
async def test_budget_reservation_and_settlement_use_net_committed_cost(session, owner):
    job = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id="budget-request-1",
            dedupe_key="budget:research:1",
            owner_id=owner.id,
        )
    ).job

    decision = await reserve_budget(
        session,
        user_id=owner.id,
        job_id=job.id,
        amount_cny=Decimal("1.50"),
        daily_limit_cny=Decimal("10"),
        reason="test reservation",
    )
    assert decision.allowed is True
    assert await get_daily_committed_cost(session, user_id=owner.id) == Decimal("1.5")

    settle_budget(
        session,
        user_id=owner.id,
        job_id=job.id,
        reserved_cny=Decimal("1.50"),
        consumed_cny=Decimal("0.42"),
    )
    await session.commit()
    assert await get_daily_committed_cost(session, user_id=owner.id) == Decimal("0.42")


@pytest.mark.asyncio
async def test_budget_gate_moves_job_to_approval_without_calling_provider(session, owner):
    first = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id="budget-request-existing",
            dedupe_key="budget:existing",
            owner_id=owner.id,
        )
    ).job
    await reserve_budget(
        session,
        user_id=owner.id,
        job_id=first.id,
        amount_cny=Decimal("9.75"),
        daily_limit_cny=Decimal("10"),
        reason="existing daily use",
    )

    blocked = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id="budget-request-blocked",
            dedupe_key="budget:blocked",
            owner_id=owner.id,
        )
    ).job
    called = False

    async def must_not_run():
        nonlocal called
        called = True
        raise AssertionError("budget gate must run before provider")

    result = await execute_paid_analysis_job(
        session,
        job=blocked,
        analysis_call=must_not_run,
        reserved_cny=Decimal("1.50"),
        daily_limit_cny=Decimal("10"),
        lease_seconds=60,
    )

    assert called is False
    assert result.status == JobStatus.WAITING_APPROVAL
    assert result.error_code == "DAILY_AI_BUDGET_EXCEEDED"
