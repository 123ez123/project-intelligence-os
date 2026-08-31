from dataclasses import dataclass
from datetime import datetime, timezone
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.enums import JobStatus, JobType
from app.db.models import SystemJob, TestRun
from app.discovery.github import GitHubClient
from app.jobs.service import mark_failed, mark_running, mark_succeeded
from app.telegram_bot.outbox import queue_outbox
from app.test_lab.service import execute_l1_verification


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class L1WorkerSummary:
    processed: int
    succeeded: int
    failed: int


async def process_l1_jobs(
    session: AsyncSession,
    *,
    settings: Settings,
    github_client: GitHubClient,
    limit: int = 10,
) -> L1WorkerSummary:
    candidates = list(
        await session.scalars(
            select(SystemJob)
            .where(SystemJob.job_type == JobType.TEST, SystemJob.status == JobStatus.QUEUED)
            .order_by(SystemJob.created_at.asc())
            .limit(limit * 3)
        )
    )
    jobs = [
        job for job in candidates if job.payload.get("kind") == "L1_STATIC_VERIFICATION"
    ][:limit]
    succeeded = failed = 0
    for job in jobs:
        await mark_running(session, job, lease_seconds=settings.job_lease_timeout_seconds)
        try:
            result = await execute_l1_verification(
                session,
                job=job,
                github_client=github_client,
            )
            run = result.test_run
            await mark_succeeded(
                session,
                job,
                result={
                    "test_run_id": run.id,
                    "project_id": run.project_id,
                    "test_level": run.test_level.value,
                    "confidence": run.confidence.value,
                    "security_decision": run.security_decision.value if run.security_decision else None,
                    "safety_score": run.safety_score,
                    "code_executed": False,
                },
            )
            chat_id = job.payload.get("chat_id")
            if chat_id:
                await queue_outbox(
                    session,
                    owner_id=str(job.owner_id),
                    chat_id=str(chat_id),
                    dedupe_key=f"telegram:l1-job:{job.id}:result",
                    text=(
                        f"L1 静态核验完成：{run.conclusion}\n\n"
                        f"安全分 {run.safety_score} · 可信度 C\n"
                        "本阶段没有安装或运行任何项目代码。"
                    ),
                )
                await session.commit()
            succeeded += 1
        except Exception:
            logger.exception("L1 static verification failed", extra={"job_id": job.id})
            await session.rollback()
            current = await session.get(SystemJob, job.id)
            run = await session.scalar(select(TestRun).where(TestRun.job_id == job.id))
            if run is not None:
                run.status = JobStatus.FAILED
                run.error_message = "L1 static verification failed; inspect server logs"
                run.completed_at = datetime.now(timezone.utc)
            chat_id = current.payload.get("chat_id") if current is not None else None
            if current is not None:
                if chat_id:
                    await queue_outbox(
                        session,
                        owner_id=str(current.owner_id),
                        chat_id=str(chat_id),
                        dedupe_key=f"telegram:l1-job:{current.id}:error",
                        text="L1 静态核验失败；系统没有运行代码，也没有伪造测试结论。",
                    )
                await mark_failed(
                    session,
                    current,
                    error_code="L1_STATIC_VERIFICATION_FAILED",
                    error_message="L1 static verification failed; inspect server logs",
                )
            failed += 1
    return L1WorkerSummary(processed=len(jobs), succeeded=succeeded, failed=failed)
