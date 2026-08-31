from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.runner import execute_paid_analysis_job
from app.analysis.service import research_project, screen_project
from app.core.config import Settings
from app.core.enums import JobStatus, JobType
from app.db.models import Project, SystemJob
from app.discovery.filters import FilterDecision
from app.discovery.github import GitHubClient, repository_to_candidate
from app.discovery.persistence import persist_candidate
from app.jobs.service import create_job, mark_failed, mark_running, mark_succeeded
from app.providers.factory import ProviderConfigurationError, create_llm_provider
from app.telegram_bot.outbox import queue_outbox


@dataclass(frozen=True)
class TelegramResearchSummary:
    processed: int
    succeeded: int
    failed: int
    configuration_required: int


def _github_full_name(url: str) -> str:
    segments = [segment for segment in urlsplit(url).path.split("/") if segment]
    if len(segments) != 2:
        raise ValueError("GitHub URL must identify one repository")
    return f"{segments[0]}/{segments[1]}"


async def _run_screening_child(
    session: AsyncSession,
    *,
    parent: SystemJob,
    project: Project,
    settings: Settings,
) -> SystemJob:
    created = await create_job(
        session,
        job_type=JobType.RESEARCH,
        request_id=f"{parent.id}:screen",
        dedupe_key=f"telegram:child:{parent.id}:screen:v1",
        payload={"kind": "SCREENING", "project_id": project.id, "parent_job_id": parent.id},
        owner_id=parent.owner_id,
        max_retries=settings.job_default_max_retries,
        estimated_cost_cny=Decimal(str(settings.screening_request_reserve_cny)),
    )
    if created.job.status != JobStatus.QUEUED:
        return created.job
    provider = create_llm_provider(settings, task="screening")
    try:
        async def analyze():
            return await screen_project(
                session,
                owner_id=str(parent.owner_id),
                project_id=project.id,
                job_id=created.job.id,
                provider=provider,
                timeout_seconds=settings.llm_request_timeout_seconds,
                max_retries=settings.llm_max_retries,
            )

        return await execute_paid_analysis_job(
            session,
            job=created.job,
            analysis_call=analyze,
            reserved_cny=Decimal(str(settings.screening_request_reserve_cny)),
            daily_limit_cny=Decimal(str(settings.daily_ai_budget_cny)),
            lease_seconds=settings.job_lease_timeout_seconds,
        )
    finally:
        await provider.close()


async def _run_research_child(
    session: AsyncSession,
    *,
    parent: SystemJob,
    project: Project,
    settings: Settings,
    github_client: GitHubClient,
) -> SystemJob:
    created = await create_job(
        session,
        job_type=JobType.RESEARCH,
        request_id=f"{parent.id}:research",
        dedupe_key=f"telegram:child:{parent.id}:research:v1",
        payload={"kind": "RESEARCH", "project_id": project.id, "parent_job_id": parent.id},
        owner_id=parent.owner_id,
        max_retries=settings.job_default_max_retries,
        estimated_cost_cny=Decimal(str(settings.research_request_reserve_cny)),
    )
    if created.job.status != JobStatus.QUEUED:
        return created.job
    provider = create_llm_provider(settings, task="research")
    try:
        async def analyze():
            return await research_project(
                session,
                owner_id=str(parent.owner_id),
                project_id=project.id,
                job_id=created.job.id,
                llm_provider=provider,
                github_provider=github_client,
                timeout_seconds=settings.llm_request_timeout_seconds,
                max_retries=settings.llm_max_retries,
            )

        return await execute_paid_analysis_job(
            session,
            job=created.job,
            analysis_call=analyze,
            reserved_cny=Decimal(str(settings.research_request_reserve_cny)),
            daily_limit_cny=Decimal(str(settings.daily_ai_budget_cny)),
            lease_seconds=settings.job_lease_timeout_seconds,
        )
    finally:
        await provider.close()


async def _project_from_url_job(
    session: AsyncSession,
    *,
    job: SystemJob,
    github_client: GitHubClient,
) -> Project:
    url = str(job.payload["url"])
    full_name = _github_full_name(url)
    repository = await github_client.get_repository(full_name)
    release = await github_client.get_latest_release(full_name)
    candidate = repository_to_candidate(repository).with_latest_release(release)
    persisted = await persist_candidate(
        session,
        owner_id=str(job.owner_id),
        candidate=candidate,
        # 用户主动发 URL 就是明确研究意图，不再用自动发现的低信号阈值拦截。
        decision=FilterDecision(
            accepted=True,
            detail={"manual_intent": "telegram_url_research"},
        ),
        collection_job_id=job.id,
    )
    project = await session.get(Project, persisted.project_id)
    if project is None:
        raise ValueError("URL research did not create a project")
    return project


def _task_configuration_ready(settings: Settings, *, task: str) -> bool:
    provider = settings.llm_cheap_provider if task == "screening" else settings.llm_reasoning_provider
    model = settings.llm_cheap_model if task == "screening" else settings.llm_reasoning_model
    if not provider or not model:
        return False
    # 当前只有 OpenAI 适配器；未来新 Provider 在 factory 接入后在这里补其密钥检查。
    return provider.lower() == "openai" and bool(settings.openai_api_key)


async def _finish_with_message(
    session: AsyncSession,
    *,
    job: SystemJob,
    chat_id: str,
    text: str,
    result: dict,
) -> None:
    await queue_outbox(
        session,
        owner_id=str(job.owner_id),
        chat_id=chat_id,
        dedupe_key=f"telegram:research-job:{job.id}:result",
        text=text,
    )
    await mark_succeeded(session, job, result=result)


async def process_telegram_research_jobs(
    session: AsyncSession,
    *,
    settings: Settings,
    github_client: GitHubClient,
    limit: int = 10,
) -> TelegramResearchSummary:
    candidates = list(
        await session.scalars(
            select(SystemJob)
            .where(SystemJob.job_type == JobType.RESEARCH, SystemJob.status == JobStatus.QUEUED)
            .order_by(SystemJob.created_at.asc())
            .limit(limit * 3)
        )
    )
    jobs = [
        job
        for job in candidates
        if job.payload.get("kind") in {"TELEGRAM_URL_RESEARCH", "TELEGRAM_PROJECT_RESEARCH"}
    ][:limit]
    succeeded = failed = configuration_required = 0
    for job in jobs:
        chat_id = str(job.payload["chat_id"])
        await mark_running(session, job, lease_seconds=settings.job_lease_timeout_seconds)
        try:
            if job.payload["kind"] == "TELEGRAM_URL_RESEARCH":
                project = await _project_from_url_job(
                    session,
                    job=job,
                    github_client=github_client,
                )
            else:
                project = await session.get(Project, str(job.payload["project_id"]))
                if project is None or project.owner_id != job.owner_id:
                    raise ValueError("Telegram research project does not exist")

            needs_screening = job.payload["kind"] == "TELEGRAM_URL_RESEARCH"
            configured = _task_configuration_ready(settings, task="research") and (
                not needs_screening or _task_configuration_ready(settings, task="screening")
            )
            if not configured:
                await _finish_with_message(
                    session,
                    job=job,
                    chat_id=chat_id,
                    text=(
                        f"已收录：{project.title}\n\n"
                        "LLM Provider 尚未配置，没有发起付费初筛或研究。"
                    ),
                    result={
                        "project_id": project.id,
                        "status": "PROVIDER_CONFIGURATION_REQUIRED",
                    },
                )
                configuration_required += 1
                continue

            if job.payload["kind"] == "TELEGRAM_URL_RESEARCH":
                screening_job = await _run_screening_child(
                    session,
                    parent=job,
                    project=project,
                    settings=settings,
                )
                if screening_job.status != JobStatus.SUCCEEDED:
                    await _finish_with_message(
                        session,
                        job=job,
                        chat_id=chat_id,
                        text=f"{project.title} 已收录，但初筛当前状态为 {screening_job.status.value}。",
                        result={"project_id": project.id, "screening_job_id": screening_job.id},
                    )
                    succeeded += 1
                    continue

            research_job = await _run_research_child(
                session,
                parent=job,
                project=project,
                settings=settings,
                github_client=github_client,
            )
            if research_job.status == JobStatus.SUCCEEDED:
                summary = str((research_job.result or {}).get("executive_summary") or "研究已完成。")
                text = f"{project.title}\n\n{summary}\n\n详细证据请在 Web 项目 Drawer 查看。"
            elif research_job.status == JobStatus.WAITING_APPROVAL:
                text = f"{project.title} 研究因当日 AI 预算不足，正在等待批准。"
            else:
                text = f"{project.title} 研究失败，未伪造研究结果。"
            await _finish_with_message(
                session,
                job=job,
                chat_id=chat_id,
                text=text,
                result={
                    "project_id": project.id,
                    "research_job_id": research_job.id,
                    "research_status": research_job.status.value,
                },
            )
            succeeded += 1
        except ProviderConfigurationError:
            # 配置在检查后被修改时仍安全收敛，不把它当作研究结果。
            await _finish_with_message(
                session,
                job=job,
                chat_id=chat_id,
                text="LLM Provider 配置不完整，本次没有发起付费研究。",
                result={"status": "PROVIDER_CONFIGURATION_REQUIRED"},
            )
            configuration_required += 1
        except Exception:
            await session.rollback()
            current = await session.get(SystemJob, job.id)
            if current is not None:
                await queue_outbox(
                    session,
                    owner_id=str(current.owner_id),
                    chat_id=chat_id,
                    dedupe_key=f"telegram:research-job:{current.id}:error",
                    text="URL 研究失败，系统没有生成未验证的结论。",
                )
                await mark_failed(
                    session,
                    current,
                    error_code="TELEGRAM_RESEARCH_FAILED",
                    error_message="Telegram research failed; inspect server logs",
                )
            failed += 1
    return TelegramResearchSummary(
        processed=len(jobs),
        succeeded=succeeded,
        failed=failed,
        configuration_required=configuration_required,
    )
