from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import BudgetEventType
from app.db.models import BudgetEvent, User


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    committed_cny: Decimal
    requested_cny: Decimal
    daily_limit_cny: Decimal


def _day_bounds(now: datetime | None = None) -> tuple[datetime, datetime]:
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


async def get_daily_committed_cost(
    session: AsyncSession,
    *,
    user_id: str,
    now: datetime | None = None,
) -> Decimal:
    start, end = _day_bounds(now)
    # RESERVED - RELEASED + CONSUMED + ADJUSTED = 当日已占用预算。
    signed_amount = case(
        (BudgetEvent.event_type == BudgetEventType.RELEASED, -BudgetEvent.amount_cny),
        else_=BudgetEvent.amount_cny,
    )
    value = await session.scalar(
        select(func.coalesce(func.sum(signed_amount), 0)).where(
            BudgetEvent.user_id == user_id,
            BudgetEvent.created_at >= start,
            BudgetEvent.created_at < end,
        )
    )
    return Decimal(value or 0)


async def reserve_budget(
    session: AsyncSession,
    *,
    user_id: str,
    job_id: str,
    amount_cny: Decimal,
    daily_limit_cny: Decimal,
    reason: str,
    now: datetime | None = None,
) -> BudgetDecision:
    # PostgreSQL 上锁住单用户行，避免并发 Job 同时越过预算。
    user = await session.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise ValueError("Budget owner does not exist")

    committed = await get_daily_committed_cost(session, user_id=user_id, now=now)
    decision = BudgetDecision(
        allowed=committed + amount_cny <= daily_limit_cny,
        committed_cny=committed,
        requested_cny=amount_cny,
        daily_limit_cny=daily_limit_cny,
    )
    if not decision.allowed:
        return decision

    session.add(
        BudgetEvent(
            user_id=user_id,
            job_id=job_id,
            event_type=BudgetEventType.RESERVED,
            amount_cny=amount_cny,
            reason=reason,
        )
    )
    await session.commit()
    return decision


def release_budget(
    session: AsyncSession,
    *,
    user_id: str,
    job_id: str,
    reserved_cny: Decimal,
    reason: str,
) -> None:
    session.add(
        BudgetEvent(
            user_id=user_id,
            job_id=job_id,
            event_type=BudgetEventType.RELEASED,
            amount_cny=reserved_cny,
            reason=reason,
        )
    )


def settle_budget(
    session: AsyncSession,
    *,
    user_id: str,
    job_id: str,
    reserved_cny: Decimal,
    consumed_cny: Decimal,
) -> None:
    release_budget(
        session,
        user_id=user_id,
        job_id=job_id,
        reserved_cny=reserved_cny,
        reason="Provider request completed; release reservation",
    )
    session.add(
        BudgetEvent(
            user_id=user_id,
            job_id=job_id,
            event_type=BudgetEventType.CONSUMED,
            amount_cny=consumed_cny,
            reason="Provider request cost consumed",
        )
    )
