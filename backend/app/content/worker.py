from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.runner import execute_paid_analysis_job
from app.content.service import generate_content_draft
from app.core.config import Settings
from app.core.enums import JobStatus, JobType
from app.db.models import SystemJob
from app.providers.interfaces import LLMProvider


@dataclass(frozen=True)
class ContentWorkerSummary:
    processed: int
    succeeded: int
    failed: int
    waiting_approval: int


async def process_content_jobs(
    session: AsyncSession,
    *,
    settings: Settings,
    provider: LLMProvider,
    limit: int = 5,
) -> ContentWorkerSummary:
    candidates = list(
        await session.scalars(
            select(SystemJob)
            .where(SystemJob.job_type == JobType.CONTENT, SystemJob.status == JobStatus.QUEUED)
            .order_by(SystemJob.created_at.asc())
            .limit(limit * 2)
        )
    )
    jobs = [item for item in candidates if item.payload.get("kind") == "CONTENT_DRAFT"][:limit]
    succeeded = failed = waiting = 0
    for job in jobs:
        async def content_call():
            return await generate_content_draft(
                session,
                job=job,
                provider=provider,
                settings=settings,
            )

        result = await execute_paid_analysis_job(
            session,
            job=job,
            analysis_call=content_call,
            reserved_cny=Decimal(str(settings.content_request_reserve_cny)),
            daily_limit_cny=Decimal(str(settings.daily_ai_budget_cny)),
            lease_seconds=settings.job_lease_timeout_seconds,
        )
        if result.status == JobStatus.SUCCEEDED:
            succeeded += 1
        elif result.status == JobStatus.WAITING_APPROVAL:
            waiting += 1
        else:
            failed += 1
    return ContentWorkerSummary(
        processed=len(jobs),
        succeeded=succeeded,
        failed=failed,
        waiting_approval=waiting,
    )
