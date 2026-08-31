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
from app.test_lab.l2_service import execute_l2_verification
from app.test_lab.sandbox import SandboxRunner


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class L2WorkerSummary:
    processed: int
    succeeded: int
    failed: int


async def process_l2_jobs(
    session: AsyncSession,
    *,
    settings: Settings,
    github_client: GitHubClient,
    sandbox_runner: SandboxRunner,
    limit: int = 3,
) -> L2WorkerSummary:
    candidates = list(
        await session.scalars(
            select(SystemJob)
            .where(SystemJob.job_type == JobType.TEST, SystemJob.status == JobStatus.QUEUED)
            .order_by(SystemJob.created_at.asc())
            .limit(limit * 3)
        )
    )
    jobs = [job for job in candidates if job.payload.get("kind") == "L2_SANDBOX_RUNTIME"][:limit]
    succeeded = failed = 0
    for job in jobs:
        await mark_running(session, job, lease_seconds=settings.job_lease_timeout_seconds)
        try:
            result = await execute_l2_verification(
                session,
                job=job,
                settings=settings,
                github_client=github_client,
                sandbox_runner=sandbox_runner,
            )
            run = result.test_run
            await mark_succeeded(
                session,
                job,
                result={
                    "test_run_id": run.id,
                    "project_id": run.project_id,
                    "test_level": "L2",
                    "confidence": run.confidence.value,
                    "official_test_result": run.runtime_report.get("official_test_result"),
                    "score": run.score,
                    "sandbox_destroyed": run.runtime_report.get("sandbox", {}).get(
                        "cleanup_succeeded"
                    ),
                },
            )
            chat_id = job.payload.get("chat_id")
            if chat_id:
                await queue_outbox(
                    session,
                    owner_id=str(job.owner_id),
                    chat_id=str(chat_id),
                    dedupe_key=f"telegram:l2-job:{job.id}:result",
                    text=(
                        f"L2 沙箱测试完成：{run.conclusion}\n\n"
                        f"可信度 {run.confidence.value} · 得分 {run.score}\n"
                        "详细日志和 Claim 边界已保存到 Test Lab。"
                    ),
                )
                await session.commit()
            succeeded += 1
        except Exception:
            logger.exception("L2 sandbox verification failed", extra={"job_id": job.id})
            await session.rollback()
            current = await session.get(SystemJob, job.id)
            run = await session.scalar(select(TestRun).where(TestRun.job_id == job.id))
            if run is not None:
                run.status = JobStatus.FAILED
                run.error_message = "L2 sandbox failed; no successful runtime claim was recorded"
                run.completed_at = datetime.now(timezone.utc)
            if current is not None:
                chat_id = current.payload.get("chat_id")
                if chat_id:
                    await queue_outbox(
                        session,
                        owner_id=str(current.owner_id),
                        chat_id=str(chat_id),
                        dedupe_key=f"telegram:l2-job:{current.id}:error",
                        text="L2 沙箱测试失败；系统没有伪造运行结论。",
                    )
                await mark_failed(
                    session,
                    current,
                    error_code="L2_SANDBOX_FAILED",
                    error_message="L2 sandbox failed; inspect server logs",
                )
            failed += 1
    return L2WorkerSummary(processed=len(jobs), succeeded=succeeded, failed=failed)
