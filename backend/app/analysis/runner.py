from decimal import Decimal
from typing import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.service import AnalysisOutputError, AnalysisResult
from app.budget.service import release_budget, reserve_budget, settle_budget
from app.core.enums import JobStatus
from app.db.models import ProviderUsage, SystemJob
from app.jobs.service import (
    InvalidJobTransition,
    mark_failed,
    mark_running,
    mark_succeeded,
    mark_waiting_approval,
)
from app.providers.openai_responses import (
    LLMProviderError,
    LLMProviderMalformedResponse,
    LLMProviderRateLimitError,
)


AnalysisCall = Callable[[], Awaitable[AnalysisResult]]


async def execute_paid_analysis_job(
    session: AsyncSession,
    *,
    job: SystemJob,
    analysis_call: AnalysisCall,
    reserved_cny: Decimal,
    daily_limit_cny: Decimal,
    lease_seconds: int,
) -> SystemJob:
    """统一执行付费分析 Job：预算闸门、调用、记账和失败收敛。"""

    if job.owner_id is None:
        raise ValueError("Paid analysis job requires an owner")
    if job.status != JobStatus.QUEUED:
        raise ValueError(f"Paid analysis job must be QUEUED, got {job.status}")
    owner_id = job.owner_id
    job_id = job.id

    # 先原子领取，再做预算预留；未领取到的 Worker 不得触发任何付费动作。
    try:
        await mark_running(session, job, lease_seconds=lease_seconds)
    except InvalidJobTransition:
        reloaded = await session.get(SystemJob, job_id)
        if reloaded is None:
            raise ValueError("Analysis job disappeared while claiming")
        return reloaded

    budget = await reserve_budget(
        session,
        user_id=owner_id,
        job_id=job_id,
        amount_cny=reserved_cny,
        daily_limit_cny=daily_limit_cny,
        reason=f"Reserve budget for {job.job_type.value}",
    )
    if not budget.allowed:
        return await mark_waiting_approval(
            session,
            job,
            error_code="DAILY_AI_BUDGET_EXCEEDED",
            message=(
                f"Daily AI budget would be exceeded: committed {budget.committed_cny}, "
                f"requested {budget.requested_cny}, limit {budget.daily_limit_cny} CNY"
            ),
        )

    async def rollback_and_reload_job() -> SystemJob:
        # 丢弃可能只写了一半的分析结果，再单独保存失败与预算释放。
        await session.rollback()
        reloaded = await session.get(SystemJob, job_id)
        if reloaded is None:
            raise ValueError("Analysis job disappeared during rollback")
        return reloaded

    try:
        result = await analysis_call()
    except LLMProviderRateLimitError as exc:
        job = await rollback_and_reload_job()
        release_budget(
            session,
            user_id=owner_id,
            job_id=job_id,
            reserved_cny=reserved_cny,
            reason="Provider rate limited before analysis completed",
        )
        message = "LLM provider rate limit reached"
        if exc.retry_after_seconds is not None:
            message += f"; retry after {exc.retry_after_seconds} seconds"
        return await mark_failed(
            session,
            job,
            error_code="LLM_RATE_LIMITED",
            error_message=message,
        )
    except (LLMProviderMalformedResponse, AnalysisOutputError) as exc:
        job = await rollback_and_reload_job()
        failed_usage = exc.usage
        consumed_cost = (
            failed_usage.actual_cost_cny or failed_usage.estimated_cost_cny
            if failed_usage is not None
            else Decimal("0")
        )
        if consumed_cost <= 0:
            consumed_cost = reserved_cny
        settle_budget(
            session,
            user_id=owner_id,
            job_id=job_id,
            reserved_cny=reserved_cny,
            consumed_cny=consumed_cost,
        )
        if failed_usage is not None:
            session.add(
                ProviderUsage(
                    user_id=owner_id,
                    provider=failed_usage.provider,
                    model=failed_usage.model,
                    input_tokens=failed_usage.input_tokens,
                    output_tokens=failed_usage.output_tokens,
                    request_count=failed_usage.request_count,
                    estimated_cost_cny=failed_usage.estimated_cost_cny,
                    actual_cost_cny=failed_usage.actual_cost_cny,
                    reference_type="MALFORMED_OUTPUT",
                    reference_id=job_id,
                )
            )
        return await mark_failed(
            session,
            job,
            error_code="LLM_MALFORMED_RESPONSE",
            error_message=str(exc),
        )
    except LLMProviderError as exc:
        job = await rollback_and_reload_job()
        release_budget(
            session,
            user_id=owner_id,
            job_id=job_id,
            reserved_cny=reserved_cny,
            reason="Provider request failed",
        )
        return await mark_failed(
            session,
            job,
            error_code="LLM_PROVIDER_ERROR",
            error_message=str(exc),
        )
    except Exception:
        job = await rollback_and_reload_job()
        release_budget(
            session,
            user_id=owner_id,
            job_id=job_id,
            reserved_cny=reserved_cny,
            reason="Unexpected analysis error",
        )
        await mark_failed(
            session,
            job,
            error_code="ANALYSIS_INTERNAL_ERROR",
            error_message="Unexpected analysis error; inspect server logs",
        )
        raise

    reported_cost = result.usage.actual_cost_cny or result.usage.estimated_cost_cny
    # 没配置模型价格时，按事前预留值计费，不能把付费请求当成 0 成本。
    consumed_cost = reported_cost if reported_cost > 0 else reserved_cny
    settle_budget(
        session,
        user_id=owner_id,
        job_id=job_id,
        reserved_cny=reserved_cny,
        consumed_cny=consumed_cost,
    )
    return await mark_succeeded(
        session,
        job,
        result=result.summary,
        actual_cost_cny=consumed_cost,
    )
