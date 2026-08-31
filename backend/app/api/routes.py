import logging

from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    HealthResponse,
    DashboardResponse,
    EvidenceRead,
    JobCreate,
    JobCreateResponse,
    JobRead,
    LatestJobSummary,
    ProjectActionRequest,
    ProjectDetailResponse,
    ProjectListItem,
    ProjectListResponse,
    ResearchSummary,
    ReadyResponse,
    ScreeningSummary,
    TelegramWebhookResponse,
)
from app.api.project_queries import (
    ProjectView,
    build_project_view,
    dashboard_counts,
    latest_research_evidence,
    list_project_views,
)
from app.core.config import get_settings
from app.core.enums import ProjectStatus
from app.db.models import Project, SystemJob
from app.db.session import get_session
from app.jobs.service import create_job
from app.telegram_bot.schemas import TelegramUpdatePayload
from app.telegram_bot.service import (
    TelegramWebhookUnauthorized,
    ingest_update,
    verify_webhook_secret,
)
from app.users.service import find_owner_by_email


router = APIRouter()
logger = logging.getLogger(__name__)


def _project_item(view: ProjectView) -> ProjectListItem:
    screening = view.latest_screening
    research = view.latest_research
    return ProjectListItem(
        id=view.project.id,
        title=view.project.title,
        description=view.project.description,
        canonical_url=view.project.canonical_url,
        status=view.project.status,
        favorite=view.project.favorite,
        source_names=view.source_names,
        stars=view.latest_metric.stars if view.latest_metric else None,
        trend_percent=view.trend_percent,
        last_commit_at=view.project.last_commit_at,
        screening=(
            ScreeningSummary(
                decision=screening.decision,
                personal_relevance_score=screening.personal_relevance_score,
                trend_score=screening.trend_score,
                test_worthiness_score=screening.test_worthiness_score,
                reason=screening.reason,
                categories=screening.categories,
            )
            if screening
            else None
        ),
        research=(
            ResearchSummary(
                id=research.id,
                executive_summary=research.executive_summary,
                test_recommendation=research.test_recommendation,
                created_at=research.created_at,
            )
            if research
            else None
        ),
    )


@router.get("/health", response_model=HealthResponse, tags=["system"])
async def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(status="ok", service=settings.app_name)


@router.get("/ready", response_model=ReadyResponse, tags=["system"])
async def ready(session: AsyncSession = Depends(get_session)) -> ReadyResponse:
    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:
        # 就绪检查必须返回失败，不能“吞错误后伪装健康”。
        # 对外不直接暴露数据库异常细节，完整信息留在服务日志中。
        logger.exception("Database readiness check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "DATABASE_NOT_READY", "message": "Database is not ready"},
        ) from exc
    return ReadyResponse(status="ready", database="ok")


@router.post(
    "/api/v1/jobs",
    response_model=JobCreateResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["jobs"],
)
async def submit_job(
    payload: JobCreate, session: AsyncSession = Depends(get_session)
) -> JobCreateResponse:
    result = await create_job(
        session,
        job_type=payload.job_type,
        request_id=payload.request_id,
        dedupe_key=payload.dedupe_key,
        payload=payload.payload,
        max_retries=payload.max_retries,
        estimated_cost_cny=payload.estimated_cost_cny,
    )
    return JobCreateResponse(created=result.created, job=JobRead.model_validate(result.job))


@router.get("/api/v1/jobs/{job_id}", response_model=JobRead, tags=["jobs"])
async def get_job(job_id: str, session: AsyncSession = Depends(get_session)) -> JobRead:
    job = await session.scalar(select(SystemJob).where(SystemJob.id == job_id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return JobRead.model_validate(job)


@router.get("/api/v1/dashboard", response_model=DashboardResponse, tags=["workspace"])
async def get_dashboard(session: AsyncSession = Depends(get_session)) -> DashboardResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    provider_configured = bool(
        settings.llm_cheap_provider and settings.llm_cheap_model and settings.openai_api_key
    )
    if owner is None:
        return DashboardResponse(
            data_state="empty",
            discovered_today=0,
            waiting_approval=0,
            completed_today=0,
            daily_cost_cny=Decimal("0"),
            daily_budget_cny=Decimal(str(settings.daily_ai_budget_cny)),
            provider_configured=provider_configured,
            top_projects=[],
            latest_job=None,
        )

    counts = await dashboard_counts(
        session,
        owner_id=owner.id,
        daily_budget_cny=Decimal(str(settings.daily_ai_budget_cny)),
    )
    views, _ = await list_project_views(session, owner_id=owner.id, limit=30)
    views.sort(
        key=lambda view: (
            view.latest_screening.personal_relevance_score if view.latest_screening else -1,
            view.latest_metric.stars if view.latest_metric and view.latest_metric.stars else -1,
        ),
        reverse=True,
    )
    latest_job = counts["latest_job"]
    return DashboardResponse(
        data_state="ready" if views else "empty",
        discovered_today=counts["discovered_today"],
        waiting_approval=counts["waiting_approval"],
        completed_today=counts["completed_today"],
        daily_cost_cny=counts["daily_cost_cny"],
        daily_budget_cny=counts["daily_budget_cny"],
        provider_configured=provider_configured,
        top_projects=[_project_item(view) for view in views[:5]],
        latest_job=(
            LatestJobSummary(
                id=latest_job.id,
                job_type=latest_job.job_type,
                completed_at=latest_job.completed_at,
                result=latest_job.result,
            )
            if latest_job
            else None
        ),
    )


@router.get("/api/v1/projects", response_model=ProjectListResponse, tags=["workspace"])
async def get_projects(
    project_status: ProjectStatus | None = Query(default=None, alias="status"),
    favorite: bool | None = None,
    query: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> ProjectListResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        return ProjectListResponse(items=[], total=0, limit=limit, offset=offset)
    views, total = await list_project_views(
        session,
        owner_id=owner.id,
        status=project_status,
        favorite=favorite,
        query=query,
        limit=limit,
        offset=offset,
    )
    return ProjectListResponse(
        items=[_project_item(view) for view in views],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/api/v1/projects/{project_id}",
    response_model=ProjectDetailResponse,
    tags=["workspace"],
)
async def get_project_detail(
    project_id: str,
    session: AsyncSession = Depends(get_session),
) -> ProjectDetailResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    project = (
        await session.scalar(
            select(Project).where(Project.id == project_id, Project.owner_id == owner.id)
        )
        if owner
        else None
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    view = await build_project_view(session, project)
    item = _project_item(view)
    evidence = (
        await latest_research_evidence(session, view.latest_research.id)
        if view.latest_research
        else []
    )
    return ProjectDetailResponse(
        **item.model_dump(),
        primary_language=project.primary_language,
        license_spdx=project.license_spdx,
        topics=project.topics,
        repository_created_at=project.repository_created_at,
        repository_updated_at=project.repository_updated_at,
        latest_release=project.latest_release,
        research_report=(view.latest_research.report if view.latest_research else None),
        evidence=[
            EvidenceRead(
                evidence_type=row.evidence_type,
                statement=row.statement,
                source_title=row.source_title,
                source_url=row.source_url,
            )
            for row in evidence
        ],
    )


@router.post(
    "/api/v1/projects/{project_id}/actions",
    response_model=ProjectListItem,
    tags=["workspace"],
)
async def apply_project_action(
    project_id: str,
    payload: ProjectActionRequest,
    session: AsyncSession = Depends(get_session),
) -> ProjectListItem:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    project = (
        await session.scalar(
            select(Project).where(Project.id == project_id, Project.owner_id == owner.id)
        )
        if owner
        else None
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    transitions = {
        "SAVE": (ProjectStatus.SAVED, True),
        "WATCH": (ProjectStatus.WATCHING, project.favorite),
        "IGNORE": (ProjectStatus.IGNORED, False),
        "RESTORE": (ProjectStatus.NEW, False),
    }
    project.status, project.favorite = transitions[payload.action]
    await session.commit()
    await session.refresh(project)
    return _project_item(await build_project_view(session, project))


@router.post(
    "/api/v1/telegram/webhook",
    response_model=TelegramWebhookResponse,
    tags=["telegram"],
)
async def telegram_webhook(
    payload: TelegramUpdatePayload,
    telegram_secret: str | None = Header(
        default=None,
        alias="X-Telegram-Bot-Api-Secret-Token",
    ),
    session: AsyncSession = Depends(get_session),
) -> TelegramWebhookResponse:
    settings = get_settings()
    if not settings.telegram_webhook_secret or not settings.telegram_allowed_chat_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "TELEGRAM_NOT_CONFIGURED"},
        )
    try:
        verify_webhook_secret(telegram_secret, settings.telegram_webhook_secret)
        result = await ingest_update(
            session,
            payload=payload,
            raw_payload=payload.model_dump(mode="json"),
            allowed_chat_id=settings.telegram_allowed_chat_id,
            owner_email=settings.app_owner_email,
            owner_display_name=settings.app_owner_display_name,
            daily_budget_cny=Decimal(str(settings.daily_ai_budget_cny)),
            research_reserve_cny=Decimal(str(settings.research_request_reserve_cny)),
        )
    except TelegramWebhookUnauthorized as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "TELEGRAM_FORBIDDEN"},
        ) from exc
    return TelegramWebhookResponse(
        accepted=True,
        reused=result.reused,
        intent=result.intent.value if result.intent else None,
    )
