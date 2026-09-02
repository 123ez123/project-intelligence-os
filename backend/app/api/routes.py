import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AssetArchiveStatusResponse,
    HealthResponse,
    DashboardResponse,
    EvidenceRead,
    JobCreate,
    JobCreateResponse,
    JobRead,
    LatestJobSummary,
    AutomationSummary,
    ContentRuleRead,
    PersonaExampleCreate,
    PersonaExampleRead,
    PersonaLearningEventRead,
    PersonaProfileRead,
    PersonaSuggestionCreate,
    PersonaSuggestionRead,
    PersonaSuggestionResolve,
    PersonaWorkspaceResponse,
    ProjectActionRequest,
    ProjectDetailResponse,
    ProjectListItem,
    ProjectListResponse,
    ResearchSummary,
    ReadyResponse,
    ScreeningSummary,
    SettingsResponse,
    SystemHealthResponse,
    SystemHealthSourceResponse,
    TelegramWebhookResponse,
    L1QueueResponse,
    L2QueueResponse,
    ClaimVerificationRead,
    ContentDraftCreate,
    ContentDraftEditRequest,
    ContentDraftReadyRequest,
    ContentDraftDetailResponse,
    ContentDraftSummaryRead,
    ContentProjectOptionRead,
    ContentQueueItemRead,
    ContentQueueResponse,
    ContentWorkspaceResponse,
    GeneratedAssetApprovalRequest,
    GeneratedAssetCreateRequest,
    GeneratedAssetReconciliationRequest,
    GeneratedAssetQueueResponse,
    GeneratedAssetRead,
    SecurityFindingRead,
    TestArtifactRead,
    TestEvidenceRead,
    TestLabResponse,
    TestProjectOption,
    TestQueueItem,
    TestRunDetailResponse,
    TestRunListItem,
    TestSummary,
    VoicePreferenceRead,
)
from app.api.project_queries import (
    ProjectView,
    build_project_view,
    dashboard_counts,
    latest_research_evidence,
    list_project_views,
)
from app.core.config import get_settings
from app.core.enums import GeneratedAssetStatus, JobStatus, JobType, PersonaSuggestionStatus, ProjectStatus
from app.db.models import ContentDraft, ContentVersion, GeneratedAsset, Project, ProviderUsage, ScheduledTask, SchedulerRuntime, SystemJob, TestRun, TelegramOutbox, TelegramPollingCursor, TelegramUpdate
from app.db.session import get_session
from app.jobs.service import JobIdempotencyConflict, create_job
from app.content.queries import (
    load_content_workspace,
    load_owned_draft,
    load_owned_draft_detail,
    mark_draft_ready,
)
from app.content.learning import save_user_edit
from app.content.service import queue_content_draft
from app.assets.service import (
    approve_asset,
    cancel_asset,
    create_asset_request,
    reconcile_unknown_asset,
)
from app.providers.factory import (
    ProviderConfigurationError,
    create_image_provider,
    create_object_storage_provider,
)
from app.providers.runninghub import ImageProviderError
from app.storage.local import LocalObjectStorageProvider
from app.persona.service import (
    add_example,
    create_suggestion,
    initialize_workspace,
    load_workspace,
    resolve_suggestion,
)
from app.telegram_bot.schemas import TelegramUpdatePayload
from app.telegram_bot.service import (
    TelegramWebhookUnauthorized,
    ingest_update,
    verify_webhook_secret,
)
from app.test_lab.queries import load_test_lab_snapshot, load_test_run_bundle
from app.test_lab.l2_service import queue_l2_verification
from app.test_lab.sandbox import L2GateRejected
from app.test_lab.service import queue_l1_verification
from app.users.service import ensure_owner, find_owner_by_email
from app.storage.queries import load_asset_archive_status


router = APIRouter()
logger = logging.getLogger(__name__)


def _utc(value: datetime | None) -> datetime | None:
    """数据库测试夹具可能给 naive 时间；统一按 UTC 解释，aware 时间只做时区转换。"""
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _require_image_configuration(settings) -> None:
    """只验证提交所需配置，不发网络请求，也不创建付费任务。"""

    if settings.image_provider.lower() != "runninghub":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"图片 Provider {settings.image_provider} 尚未实现。",
        )
    mode = settings.runninghub_submit_mode.strip().lower()
    if mode not in {"model_api", "workflow"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="RUNNINGHUB_SUBMIT_MODE 必须是 model_api 或 workflow。",
        )
    required = [("RUNNINGHUB_API_KEY", settings.runninghub_api_key)]
    if mode == "workflow":
        required.extend(
            [
                ("RUNNINGHUB_WORKFLOW_ID", settings.runninghub_workflow_id),
                ("RUNNINGHUB_PROMPT_NODE_ID", settings.runninghub_prompt_node_id),
            ]
        )
    missing = [key for key, value in required if not value]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"图片 Provider 尚未配置：{', '.join(missing)}。",
        )


def _persona_response(workspace) -> PersonaWorkspaceResponse:
    return PersonaWorkspaceResponse(
        initialized=workspace.initialized,
        profile=(
            PersonaProfileRead.model_validate(workspace.profile)
            if workspace.profile is not None
            else None
        ),
        voice_preferences=[VoicePreferenceRead.model_validate(item) for item in workspace.voice_preferences],
        content_rules=[ContentRuleRead.model_validate(item) for item in workspace.content_rules],
        examples=[PersonaExampleRead.model_validate(item) for item in workspace.examples],
        suggestions=[PersonaSuggestionRead.model_validate(item) for item in workspace.suggestions],
        learning_events=[
            PersonaLearningEventRead.model_validate(item) for item in workspace.learning_events
        ],
    )


def _content_draft_read(item) -> ContentDraftSummaryRead:
    draft = item.draft
    return ContentDraftSummaryRead(
        id=draft.id,
        project_id=draft.project_id,
        project_title=item.project_title,
        channel=draft.channel,
        status=draft.status,
        title=draft.title,
        revision_count=draft.revision_count,
        quality_status=draft.quality_status,
        current_version_number=draft.current_version_number,
        quality_checked_version_number=draft.quality_checked_version_number,
        persona_version=draft.persona_version,
        test_level=draft.test_level,
        test_confidence=draft.test_confidence,
        updated_at=draft.updated_at,
    )


def _content_draft_detail_read(item) -> ContentDraftDetailResponse:
    base = _content_draft_read(item)
    draft = item.draft
    return ContentDraftDetailResponse(
        **base.model_dump(),
        body=draft.body,
        quality_report=draft.quality_report,
        original_title=draft.original_title,
        original_body=draft.original_body,
        evidence_snapshot=draft.evidence_snapshot,
        input_snapshot=draft.input_snapshot,
        generation_prompt_version=draft.generation_prompt_version,
        quality_prompt_version=draft.quality_prompt_version,
        provider=draft.provider,
        model=draft.model,
        ready_version_number=draft.ready_version_number,
        versions=item.versions,
        learning_events=item.learning_events,
        generated_assets=[GeneratedAssetRead.model_validate(asset) for asset in item.generated_assets],
    )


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
        test=(
            TestSummary(
                test_level=view.latest_test.test_level,
                status=view.latest_test.status,
                confidence=view.latest_test.confidence,
                security_decision=view.latest_test.security_decision,
                safety_score=view.latest_test.safety_score,
                score=view.latest_test.score,
            )
            if view.latest_test
            else None
        ),
    )


def _object_storage_is_configured(settings) -> bool:
    """只返回配置是否完整，不回传任何配置值或异常原文。"""

    provider = (settings.object_storage_provider or "").strip().lower()
    if provider not in {"local", "s3", "r2"}:
        return False
    try:
        allowed_hosts = settings.object_storage_allowed_host_list
    except ValueError:
        return False
    if not allowed_hosts:
        return False
    if provider == "local":
        return bool(str(settings.object_storage_local_path or "").strip())
    required = (
        settings.object_storage_bucket,
        settings.object_storage_region,
        settings.object_storage_access_key_id,
        settings.object_storage_secret_access_key,
    )
    if any(not str(value or "").strip() for value in required):
        return False
    if provider == "r2" and not str(settings.object_storage_endpoint_url or "").strip():
        return False
    endpoint = str(settings.object_storage_endpoint_url or "").strip()
    if endpoint:
        parsed_endpoint = urlsplit(endpoint)
        if parsed_endpoint.scheme != "https" or not parsed_endpoint.hostname:
            return False
    return True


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
    settings = get_settings()
    # 通用 Jobs API 也必须绑定配置的单一 owner；首次使用时才创建本地 owner。
    owner = await ensure_owner(
        session,
        email=settings.app_owner_email,
        display_name=settings.app_owner_display_name,
    )
    try:
        result = await create_job(
            session,
            job_type=payload.job_type,
            request_id=payload.request_id,
            dedupe_key=payload.dedupe_key,
            payload=payload.payload,
            owner_id=owner.id,
            max_retries=payload.max_retries,
            estimated_cost_cny=payload.estimated_cost_cny,
        )
    except JobIdempotencyConflict as exc:
        # 全局唯一键暂不允许不同 owner 复用；对外返回明确冲突，而不是泄露任务详情或 500。
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "JOB_IDEMPOTENCY_CONFLICT", "message": "Job idempotency key is already in use"},
        ) from exc
    return JobCreateResponse(created=result.created, job=JobRead.model_validate(result.job))


@router.get("/api/v1/jobs/{job_id}", response_model=JobRead, tags=["jobs"])
async def get_job(job_id: str, session: AsyncSession = Depends(get_session)) -> JobRead:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    # 不存在配置 owner 时，或任务属于其他 owner/历史无 owner 任务时，统一隐藏为 404。
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    job = await session.scalar(
        select(SystemJob).where(
            SystemJob.id == job_id,
            SystemJob.owner_id == owner.id,
        )
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return JobRead.model_validate(job)


@router.get("/api/v1/dashboard", response_model=DashboardResponse, tags=["workspace"])
async def get_dashboard(session: AsyncSession = Depends(get_session)) -> DashboardResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    provider_configured = settings.llm_task_configured("screening")
    if owner is None:
        return DashboardResponse(
            data_state="empty",
            discovered_today=0,
            waiting_approval=0,
            pending_content_review=0,
            completed_today=0,
            daily_cost_cny=Decimal("0"),
            daily_budget_cny=Decimal(str(settings.daily_ai_budget_cny)),
            provider_configured=provider_configured,
            top_projects=[],
            latest_job=None,
            automation=AutomationSummary(
                status="NOT_STARTED",
                source_count=0,
                last_run_at=None,
                next_run_at=None,
                message="自动采集尚未启动",
                runner_state="NOT_STARTED",
            ),
        )

    counts = await dashboard_counts(
        session,
        owner_id=owner.id,
        daily_budget_cny=Decimal(str(settings.daily_ai_budget_cny)),
    )
    # “今天最值得看”不能重新推荐用户已明确忽略或系统已拒绝的项目。
    # 在数据库查询阶段排除，避免前 30 条恰好全被排除后得到假空列表。
    views, _ = await list_project_views(
        session,
        owner_id=owner.id,
        exclude_statuses=(ProjectStatus.IGNORED, ProjectStatus.REJECTED),
        limit=30,
    )
    views.sort(
        key=lambda view: (
            view.latest_screening.personal_relevance_score if view.latest_screening else -1,
            view.latest_metric.stars if view.latest_metric and view.latest_metric.stars else -1,
        ),
        reverse=True,
    )
    latest_job = counts["latest_job"]
    scheduled_tasks = counts["scheduled_tasks"]
    latest_discovery_job = counts["latest_discovery_job"]
    scheduler_runtime = counts["scheduler_runtime"]
    if scheduler_runtime is None:
        runner_state = "NOT_STARTED"
    elif scheduler_runtime.stopped_at is not None:
        runner_state = "STOPPED"
    else:
        heartbeat = scheduler_runtime.last_heartbeat_at
        if heartbeat.tzinfo is None:
            heartbeat = heartbeat.replace(tzinfo=timezone.utc)
        runner_state = (
            "RUNNING"
            if heartbeat
            >= datetime.now(timezone.utc)
            - timedelta(seconds=settings.scheduler_poll_seconds * 3)
            else "STALE"
        )
    if not scheduled_tasks:
        automation = AutomationSummary(
            status="NOT_STARTED",
            source_count=0,
            last_run_at=None,
            next_run_at=None,
            message="自动采集尚未启动",
            runner_state=runner_state,
        )
    elif latest_discovery_job is None:
        automation = AutomationSummary(
            status="SCHEDULED",
            source_count=len(scheduled_tasks),
            last_run_at=None,
            next_run_at=scheduled_tasks[0].next_run_at,
            message=(
                "三个来源已排程，等待首次采集"
                if runner_state == "RUNNING"
                else "已排程，常驻采集尚未运行"
            ),
            runner_state=runner_state,
        )
    else:
        needs_attention = (
            latest_discovery_job.status == JobStatus.FAILED
            or runner_state != "RUNNING"
        )
        automation = AutomationSummary(
            status="ATTENTION" if needs_attention else "HEALTHY",
            source_count=len(scheduled_tasks),
            last_run_at=latest_discovery_job.completed_at or latest_discovery_job.started_at,
            next_run_at=scheduled_tasks[0].next_run_at,
            message=(
                "最近一次采集异常，需要查看"
                if latest_discovery_job.status == JobStatus.FAILED
                else "常驻采集未运行，需要启动"
                if runner_state != "RUNNING"
                else "自动采集运行正常"
            ),
            runner_state=runner_state,
        )
    return DashboardResponse(
        data_state="ready" if views else "empty",
        discovered_today=counts["discovered_today"],
        waiting_approval=counts["waiting_approval"],
        pending_content_review=counts["pending_content_review"],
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
            )
            if latest_job
            else None
        ),
        automation=automation,
    )


@router.get(
    "/api/v1/settings/status",
    response_model=AssetArchiveStatusResponse,
    tags=["settings"],
)
async def get_settings_status(
    session: AsyncSession = Depends(get_session),
) -> AssetArchiveStatusResponse:
    """读取单用户归档摘要；不暴露 URL、Secret 或供应商错误详情。"""

    settings = get_settings()
    storage_configured = _object_storage_is_configured(settings)
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        return AssetArchiveStatusResponse(
            status="NOT_CONFIGURED" if not storage_configured else "CONFIGURED_UNVERIFIED",
            message=(
                "对象存储尚未配置；新图片暂不能归档，已有永久副本仍保留。"
                if not storage_configured
                else "对象存储已配置，但尚未完成真实上传与读取回验。"
            ),
            storage_configured=storage_configured,
            pending=0,
            active_lease=0,
            failed_retryable=0,
            exhausted=0,
            archived=0,
        )

    archive_status = await load_asset_archive_status(session, owner_id=owner.id)
    if not storage_configured:
        archive_state = "NOT_CONFIGURED"
        archive_message = "对象存储尚未配置；新图片暂不能归档，已有永久副本仍保留。"
    elif archive_status.exhausted or archive_status.failed_retryable:
        archive_state = "ATTENTION"
        archive_message = "有图片归档失败需要关注；生图成功状态未被覆盖。"
    elif archive_status.active_lease:
        archive_state = "CONFIGURED_UNVERIFIED"
        archive_message = "图片归档正在处理；真实存储能力仍待回验。"
    elif archive_status.pending:
        archive_state = "CONFIGURED_UNVERIFIED"
        archive_message = "有图片等待归档；真实存储能力仍待回验。"
    else:
        archive_state = "CONFIGURED_UNVERIFIED"
        archive_message = "对象存储已配置，但尚未完成真实上传与读取回验。"
    return AssetArchiveStatusResponse(
        status=archive_state,
        message=archive_message,
        storage_configured=storage_configured,
        pending=archive_status.pending,
        active_lease=archive_status.active_lease,
        failed_retryable=archive_status.failed_retryable,
        exhausted=archive_status.exhausted,
        archived=archive_status.archived,
    )


@router.get(
    "/api/v1/settings",
    response_model=SettingsResponse,
    tags=["settings"],
)
async def get_settings_workspace(
    session: AsyncSession = Depends(get_session),
) -> SettingsResponse:
    """设置工作台的包裹响应；与 status 端点共享同一真实归档查询。"""

    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    cursor = latest_update = latest_sent = latest_failed = None
    if owner is not None:
        cursor = await session.scalar(select(TelegramPollingCursor).where(TelegramPollingCursor.owner_id == owner.id))
        latest_update = await session.scalar(select(TelegramUpdate).where(TelegramUpdate.owner_id == owner.id).order_by(TelegramUpdate.created_at.desc()).limit(1))
        latest_sent = await session.scalar(select(TelegramOutbox).where(TelegramOutbox.owner_id == owner.id, TelegramOutbox.sent_at.is_not(None)).order_by(TelegramOutbox.sent_at.desc()).limit(1))
        latest_failed = await session.scalar(select(TelegramOutbox).where(TelegramOutbox.owner_id == owner.id, TelegramOutbox.last_error.is_not(None)).order_by(TelegramOutbox.created_at.desc()).limit(1))
    configured = bool(settings.telegram_bot_token and settings.telegram_allowed_chat_id)
    state = "POLLING_VERIFIED" if cursor and latest_update and latest_sent else ("CONFIGURED_UNVERIFIED" if configured else "NEEDS_ATTENTION")
    telegram_response = {"status": state, "message": "本地轮询已验证。" if state == "POLLING_VERIFIED" else "Telegram 尚待验证。", "next_step": None if state == "POLLING_VERIFIED" else "运行一次受限轮询。", "transport_mode": "LOCAL_POLLING" if cursor else "NONE", "polling_cursor_present": bool(cursor), "latest_allowed_update_at": latest_update.created_at if latest_update else None, "latest_outbox_success_at": latest_sent.sent_at if latest_sent else None, "latest_outbox_failure_at": latest_failed.created_at if latest_failed else None, "webhook_verified": False}
    return SettingsResponse(asset_archive=await get_settings_status(session), telegram=telegram_response, system_health=await get_system_health(session))


async def get_system_health(session: AsyncSession) -> SystemHealthResponse:
    """按配置 owner 聚合状态。原始 result/error、Secret、进程信息永远不进入摘要。"""
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        return SystemHealthResponse(status="NOT_STARTED", reason="系统尚未启动", telegram_status="NOT_CONFIGURED")
    now = datetime.now(timezone.utc)
    tasks = list(await session.scalars(select(ScheduledTask).where(ScheduledTask.owner_id == owner.id, ScheduledTask.enabled.is_(True))))
    runtime = await session.scalar(select(SchedulerRuntime).where(SchedulerRuntime.owner_id == owner.id))
    stale_before = now - timedelta(seconds=settings.scheduler_poll_seconds * 3)
    # 只让当前卡住的任务影响总状态；失败数限定为近 7 天，避免历史失败永久污染结论。
    last_job_activity = func.coalesce(
        SystemJob.heartbeat_at,
        SystemJob.started_at,
        SystemJob.created_at,
    )
    stuck = int(await session.scalar(select(func.count(SystemJob.id)).where(SystemJob.owner_id == owner.id, SystemJob.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)), last_job_activity < stale_before)) or 0)
    failed = int(await session.scalar(select(func.count(SystemJob.id)).where(SystemJob.owner_id == owner.id, SystemJob.status == JobStatus.FAILED, SystemJob.created_at >= now - timedelta(days=7))) or 0)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    cost = sum((Decimal(str(u.actual_cost_cny if u.actual_cost_cny is not None else u.estimated_cost_cny)) for u in await session.scalars(select(ProviderUsage).where(ProviderUsage.user_id == owner.id, ProviderUsage.created_at >= start))), Decimal("0"))
    telegram_cursor = await session.scalar(select(TelegramPollingCursor).where(TelegramPollingCursor.owner_id == owner.id))
    telegram_update = await session.scalar(select(TelegramUpdate).where(TelegramUpdate.owner_id == owner.id).order_by(TelegramUpdate.created_at.desc()).limit(1))
    telegram_sent = await session.scalar(select(TelegramOutbox).where(TelegramOutbox.owner_id == owner.id, TelegramOutbox.sent_at.is_not(None)).order_by(TelegramOutbox.sent_at.desc()).limit(1))
    latest_by_source: dict[str, SystemJob] = {}
    discovery_jobs = list(await session.scalars(select(SystemJob).where(
        SystemJob.owner_id == owner.id,
        SystemJob.job_type == JobType.DISCOVERY,
        SystemJob.status.in_((JobStatus.SUCCEEDED, JobStatus.FAILED)),
    ).order_by(SystemJob.created_at.desc()).limit(100)))
    for job in discovery_jobs:
        source = str(job.payload.get("source", "unknown")).upper()
        latest_by_source.setdefault(source, job)
    sources = []
    for task in tasks:
        source = task.source.value
        job = latest_by_source.get(source)
        sources.append(SystemHealthSourceResponse(source=source, status="NO_DATA" if job is None else "FAILED" if job.status == JobStatus.FAILED else "HEALTHY", last_activity_at=(job.completed_at or job.started_at or job.created_at) if job else None))
    heartbeat = _utc(runtime.last_heartbeat_at) if runtime else None
    stopped = runtime is not None and runtime.stopped_at is not None
    if not tasks or runtime is None:
        overall, reason = "NOT_STARTED", "系统尚未启动"
    elif stopped:
        overall, reason = "STOPPED", "系统已停止"
    elif heartbeat is None or heartbeat < stale_before:
        overall, reason = "ATTENTION", "系统心跳已过期"
    elif any(item.status == "FAILED" for item in sources) or stuck:
        overall, reason = "ATTENTION", "部分任务需要关注"
    else:
        overall, reason = "HEALTHY", "系统运行正常"
    configured = bool(settings.telegram_bot_token and settings.telegram_allowed_chat_id)
    telegram_status = "HEALTHY" if telegram_cursor and telegram_update and telegram_sent else "NOT_CONFIGURED" if not configured else "NO_DATA"
    return SystemHealthResponse(status=overall, last_activity_at=heartbeat, reason=reason, sources=sources, stuck_jobs=stuck, failed_jobs=failed, today_ai_cost_cny=cost, telegram_status=telegram_status)


@router.get("/api/v1/system-health", response_model=SystemHealthResponse, tags=["system"])
async def system_health(session: AsyncSession = Depends(get_session)) -> SystemHealthResponse:
    return await get_system_health(session)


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


def _test_run_item(run: TestRun, project_title: str) -> TestRunListItem:
    return TestRunListItem(
        id=run.id,
        project_id=run.project_id,
        project_title=project_title,
        test_level=run.test_level,
        status=run.status,
        confidence=run.confidence,
        security_decision=run.security_decision,
        safety_score=run.safety_score,
        score=run.score,
        conclusion=run.conclusion,
        requires_approval=run.requires_approval,
        source_commit_sha=run.source_commit_sha,
        completed_at=run.completed_at,
        official_test_result=(
            str(run.runtime_report.get("official_test_result"))
            if isinstance(run.runtime_report, dict)
            and run.runtime_report.get("official_test_result") is not None
            else None
        ),
    )


@router.get("/api/v1/test-lab", response_model=TestLabResponse, tags=["test-lab"])
async def get_test_lab(session: AsyncSession = Depends(get_session)) -> TestLabResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        return TestLabResponse(data_state="empty", available_projects=[], queue=[], runs=[])

    snapshot = await load_test_lab_snapshot(session, owner_id=owner.id)
    project_options = [
        TestProjectOption(
            id=item.project.id,
            title=item.project.title,
            description=item.project.description,
            priority_score=item.priority_score,
        )
        for item in snapshot.projects
    ]
    queue = [
        TestQueueItem(
            job_id=item.job.id,
            project_id=item.project_id,
            project_title=item.project_title,
            test_level=item.test_level,
            status=item.job.status,
            created_at=item.job.created_at,
            error_message=item.job.error_message,
        )
        for item in snapshot.queue
    ]
    run_items = [_test_run_item(item.run, item.project_title) for item in snapshot.runs]
    return TestLabResponse(
        data_state="ready" if queue or run_items else "empty",
        available_projects=project_options,
        queue=queue,
        runs=run_items,
    )


@router.post(
    "/api/v1/projects/{project_id}/l1-verification",
    response_model=L1QueueResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["test-lab"],
)
async def submit_l1_verification(
    project_id: str,
    session: AsyncSession = Depends(get_session),
) -> L1QueueResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    try:
        creation = await queue_l1_verification(
            session,
            owner_id=owner.id,
            project_id=project_id,
            requested_by="WEB",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found") from exc
    return L1QueueResponse(created=creation.created, job=JobRead.model_validate(creation.job))


@router.post(
    "/api/v1/test-lab/{l1_test_run_id}/l2-verification",
    response_model=L2QueueResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["test-lab"],
)
async def submit_l2_verification(
    l1_test_run_id: str,
    session: AsyncSession = Depends(get_session),
) -> L2QueueResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="L1 test run not found")
    try:
        creation = await queue_l2_verification(
            session,
            owner_id=owner.id,
            l1_test_run_id=l1_test_run_id,
            requested_by="WEB",
            settings=settings,
        )
    except L2GateRejected as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": exc.code,
                "message": str(exc),
                "approval_required": exc.approval_required,
            },
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="L1 test run not found") from exc
    return L2QueueResponse(created=creation.created, job=JobRead.model_validate(creation.job))


@router.get(
    "/api/v1/test-lab/{test_run_id}",
    response_model=TestRunDetailResponse,
    tags=["test-lab"],
)
async def get_test_run_detail(
    test_run_id: str,
    session: AsyncSession = Depends(get_session),
) -> TestRunDetailResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    bundle = (
        await load_test_run_bundle(session, owner_id=owner.id, test_run_id=test_run_id)
        if owner is not None
        else None
    )
    if bundle is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test run not found")
    run = bundle.run
    base = _test_run_item(run, bundle.project_title)
    return TestRunDetailResponse(
        **base.model_dump(),
        policy_version=run.policy_version,
        source_ref=run.source_ref,
        environment=run.environment,
        static_report=run.static_report,
        runtime_report=run.runtime_report,
        started_at=run.started_at,
        error_message=run.error_message,
        findings=[
            SecurityFindingRead.model_validate(item, from_attributes=True)
            for item in bundle.findings
        ],
        artifacts=[
            TestArtifactRead.model_validate(item, from_attributes=True)
            for item in bundle.artifacts
        ],
        evidence=[
            TestEvidenceRead.model_validate(item, from_attributes=True)
            for item in bundle.evidence
        ],
        claim_verifications=[
            ClaimVerificationRead.model_validate(item, from_attributes=True)
            for item in bundle.claim_verifications
        ],
    )


@router.get("/api/v1/persona", response_model=PersonaWorkspaceResponse, tags=["persona"])
async def get_persona_workspace(
    session: AsyncSession = Depends(get_session),
) -> PersonaWorkspaceResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Owner not found")
    return _persona_response(await load_workspace(session, owner_id=owner.id))


@router.post("/api/v1/persona/initialize", response_model=PersonaWorkspaceResponse, tags=["persona"])
async def initialize_persona_workspace(
    session: AsyncSession = Depends(get_session),
) -> PersonaWorkspaceResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Owner not found")
    return _persona_response(await initialize_workspace(session, owner_id=owner.id))


@router.post(
    "/api/v1/persona/examples",
    response_model=PersonaExampleRead,
    status_code=status.HTTP_201_CREATED,
    tags=["persona"],
)
async def create_persona_example(
    payload: PersonaExampleCreate,
    session: AsyncSession = Depends(get_session),
) -> PersonaExampleRead:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Owner not found")
    workspace = await load_workspace(session, owner_id=owner.id)
    if not workspace.initialized:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Persona workspace is not initialized")
    example = await add_example(session, owner_id=owner.id, **payload.model_dump())
    return PersonaExampleRead.model_validate(example)


@router.post(
    "/api/v1/persona/suggestions",
    response_model=PersonaSuggestionRead,
    status_code=status.HTTP_201_CREATED,
    tags=["persona"],
)
async def submit_persona_suggestion(
    payload: PersonaSuggestionCreate,
    session: AsyncSession = Depends(get_session),
) -> PersonaSuggestionRead:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Owner not found")
    workspace = await load_workspace(session, owner_id=owner.id)
    if not workspace.initialized:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Persona workspace is not initialized")
    try:
        suggestion = await create_suggestion(session, owner_id=owner.id, **payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return PersonaSuggestionRead.model_validate(suggestion)


@router.patch(
    "/api/v1/persona/suggestions/{suggestion_id}",
    response_model=PersonaSuggestionRead,
    tags=["persona"],
)
async def decide_persona_suggestion(
    suggestion_id: str,
    payload: PersonaSuggestionResolve,
    session: AsyncSession = Depends(get_session),
) -> PersonaSuggestionRead:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Owner not found")
    try:
        suggestion = await resolve_suggestion(
            session,
            owner_id=owner.id,
            suggestion_id=suggestion_id,
            decision=PersonaSuggestionStatus(payload.decision),
            edited_value=payload.edited_value,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return PersonaSuggestionRead.model_validate(suggestion)


@router.get("/api/v1/content", response_model=ContentWorkspaceResponse, tags=["content"])
async def get_content_workspace(
    session: AsyncSession = Depends(get_session),
) -> ContentWorkspaceResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Owner not found")
    snapshot = await load_content_workspace(session, owner_id=owner.id)
    return ContentWorkspaceResponse(
        data_state="ready" if snapshot.queue or snapshot.drafts else "empty",
        persona_initialized=snapshot.initialized,
        available_projects=[
            ContentProjectOptionRead(
                id=item.project.id,
                title=item.project.title,
                test_level=item.test_run.test_level,
                test_confidence=item.test_run.confidence,
            )
            for item in snapshot.projects
        ],
        queue=[
            ContentQueueItemRead(
                job_id=item.job.id,
                project_id=str(item.job.payload.get("project_id")),
                project_title=item.project_title,
                channel=item.job.payload.get("channel"),
                status=item.job.status,
                error_code=item.job.error_code,
                error_message=item.job.error_message,
                estimated_cost_cny=item.job.estimated_cost_cny,
                actual_cost_cny=item.job.actual_cost_cny,
                evidence_saved=item.evidence_saved,
                created_at=item.job.created_at,
            )
            for item in snapshot.queue
        ],
        drafts=[_content_draft_read(item) for item in snapshot.drafts],
    )


@router.post(
    "/api/v1/projects/{project_id}/content-drafts",
    response_model=ContentQueueResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["content"],
)
async def submit_content_draft(
    project_id: str,
    payload: ContentDraftCreate,
    session: AsyncSession = Depends(get_session),
) -> ContentQueueResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    try:
        creation = await queue_content_draft(
            session,
            owner_id=owner.id,
            project_id=project_id,
            channel=payload.channel,
            requested_by="WEB",
            settings=settings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return ContentQueueResponse(created=creation.created, job=JobRead.model_validate(creation.job))


@router.get(
    "/api/v1/content/drafts/{draft_id}",
    response_model=ContentDraftDetailResponse,
    tags=["content"],
)
async def get_content_draft(
    draft_id: str,
    session: AsyncSession = Depends(get_session),
) -> ContentDraftDetailResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    item = (
        await load_owned_draft_detail(session, owner_id=owner.id, draft_id=draft_id)
        if owner is not None
        else None
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Content draft not found")
    return _content_draft_detail_read(item)


@router.patch(
    "/api/v1/content/drafts/{draft_id}",
    response_model=ContentDraftDetailResponse,
    tags=["content"],
)
async def edit_content_draft(
    draft_id: str,
    payload: ContentDraftEditRequest,
    session: AsyncSession = Depends(get_session),
) -> ContentDraftDetailResponse:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Content draft not found")
    try:
        await save_user_edit(
            session,
            owner_id=owner.id,
            draft_id=draft_id,
            title=payload.title,
            body=payload.body,
            edit_request_id=payload.edit_request_id,
            base_version_number=payload.base_version_number,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    item = await load_owned_draft_detail(session, owner_id=owner.id, draft_id=draft_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Content draft not found")
    return _content_draft_detail_read(item)


@router.patch(
    "/api/v1/content/drafts/{draft_id}/ready",
    response_model=ContentDraftSummaryRead,
    tags=["content"],
)
async def set_content_draft_ready(
    draft_id: str,
    payload: ContentDraftReadyRequest,
    session: AsyncSession = Depends(get_session),
) -> ContentDraftSummaryRead:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Content draft not found")
    try:
        await mark_draft_ready(
            session,
            owner_id=owner.id,
            draft_id=draft_id,
            expected_version_number=payload.expected_version_number,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    item = await load_owned_draft(session, owner_id=owner.id, draft_id=draft_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Content draft not found")
    return _content_draft_read(item)


@router.post(
    "/api/v1/content/drafts/{draft_id}/assets",
    response_model=GeneratedAssetQueueResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["content"],
)
async def submit_generated_asset_request(
    draft_id: str,
    payload: GeneratedAssetCreateRequest,
    session: AsyncSession = Depends(get_session),
) -> GeneratedAssetQueueResponse:
    settings = get_settings()
    _require_image_configuration(settings)
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Content draft not found")
    try:
        creation = await create_asset_request(
            session,
            owner_id=owner.id,
            draft_id=draft_id,
            expected_version_number=payload.expected_version_number,
            asset_type=payload.asset_type,
            prompt=payload.prompt,
            request_id=payload.request_id,
            provider=settings.image_provider.lower(),
            workflow=(
                settings.runninghub_image_model
                if settings.runninghub_submit_mode.strip().lower() == "model_api"
                else settings.runninghub_workflow_id
            ),
            estimated_cost_cny=Decimal(str(settings.runninghub_estimated_cost_cny)),
            max_retries=0,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    job = await session.get(SystemJob, creation.asset.job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Image job missing")
    return GeneratedAssetQueueResponse(
        created=creation.created,
        asset=GeneratedAssetRead.model_validate(creation.asset),
        job=JobRead.model_validate(job),
    )


@router.get(
    "/api/v1/assets/{asset_id}",
    response_model=GeneratedAssetRead,
    tags=["content"],
)
async def get_generated_asset(
    asset_id: str,
    session: AsyncSession = Depends(get_session),
) -> GeneratedAssetRead:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    asset = (
        await session.scalar(
            select(GeneratedAsset).where(
                GeneratedAsset.id == asset_id,
                GeneratedAsset.owner_id == owner.id,
            )
        )
        if owner is not None
        else None
    )
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated asset not found")
    return GeneratedAssetRead.model_validate(asset)


@router.get(
    "/api/v1/assets/{asset_id}/content",
    response_class=Response,
    tags=["content"],
)
async def get_generated_asset_content(
    asset_id: str,
    session: AsyncSession = Depends(get_session),
) -> Response:
    """通过 owner 隔离的 API 读取本地永久副本，不暴露绝对路径。"""

    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    asset = (
        await session.scalar(
            select(GeneratedAsset)
            # 素材必须仍绑定当前草稿版本。用户编辑出新版本后，旧素材不能继续
            # 被下载，避免审核箱把过期图片和新文案混在一起。
            .join(
                ContentDraft,
                ContentDraft.id == GeneratedAsset.content_draft_id,
            )
            .join(
                ContentVersion,
                (ContentVersion.id == GeneratedAsset.content_version_id)
                & (ContentVersion.draft_id == ContentDraft.id)
                & (ContentVersion.version_number == GeneratedAsset.source_version_number),
            )
            .where(
                GeneratedAsset.id == asset_id,
                GeneratedAsset.owner_id == owner.id,
                GeneratedAsset.status == GeneratedAssetStatus.SUCCEEDED,
                ContentDraft.owner_id == owner.id,
                ContentDraft.current_version_number == GeneratedAsset.source_version_number,
                ContentVersion.owner_id == owner.id,
            )
        )
        if owner is not None
        else None
    )
    if (
        asset is None
        or not asset.storage_path
        or not asset.content_sha256
        or asset.content_type not in {"image/jpeg", "image/png", "image/webp"}
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset content not found")
    try:
        storage = create_object_storage_provider(settings)
    except ProviderConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Asset content not found",
        ) from exc
    if not isinstance(storage, LocalObjectStorageProvider):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset content not found")
    try:
        data = await storage.read_object(
            storage_path=asset.storage_path,
            expected_sha256=asset.content_sha256,
            max_bytes=settings.object_storage_max_object_bytes,
        )
    except (FileNotFoundError, OSError, ValueError) as exc:
        logger.warning("Local asset read failed for asset %s: %s", asset.id, type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Asset content not found",
        ) from exc
    return Response(
        content=data,
        media_type=asset.content_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/api/v1/assets/{asset_id}/approve",
    response_model=GeneratedAssetRead,
    tags=["content"],
)
async def approve_generated_asset(
    asset_id: str,
    payload: GeneratedAssetApprovalRequest,
    session: AsyncSession = Depends(get_session),
) -> GeneratedAssetRead:
    settings = get_settings()
    _require_image_configuration(settings)
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated asset not found")
    try:
        asset = await approve_asset(
            session,
            owner_id=owner.id,
            asset_id=asset_id,
            approval_request_id=payload.approval_request_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return GeneratedAssetRead.model_validate(asset)


@router.post(
    "/api/v1/assets/{asset_id}/cancel",
    response_model=GeneratedAssetRead,
    tags=["content"],
)
async def cancel_generated_asset(
    asset_id: str,
    session: AsyncSession = Depends(get_session),
) -> GeneratedAssetRead:
    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated asset not found")
    current = await session.scalar(
        select(GeneratedAsset).where(
            GeneratedAsset.id == asset_id,
            GeneratedAsset.owner_id == owner.id,
        )
    )
    if current is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated asset not found")
    provider = None
    if current.status == GeneratedAssetStatus.RUNNING:
        _require_image_configuration(settings)
        try:
            provider = create_image_provider(settings)
        except ProviderConfigurationError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    try:
        asset = await cancel_asset(
            session,
            owner_id=owner.id,
            asset_id=asset_id,
            provider=provider,
        )
    except (ValueError, ImageProviderError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    finally:
        close = getattr(provider, "close", None)
        if close is not None:
            await close()
    return GeneratedAssetRead.model_validate(asset)


@router.post(
    "/api/v1/assets/{asset_id}/reconcile",
    response_model=GeneratedAssetRead,
    tags=["content"],
)
async def reconcile_generated_asset(
    asset_id: str,
    payload: GeneratedAssetReconciliationRequest,
    session: AsyncSession = Depends(get_session),
) -> GeneratedAssetRead:
    """人工核对提交未知的任务，记录远端任务、结果和费用后再恢复轮询或结算。"""

    settings = get_settings()
    owner = await find_owner_by_email(session, settings.app_owner_email)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated asset not found")
    try:
        asset = await reconcile_unknown_asset(
            session,
            owner_id=owner.id,
            asset_id=asset_id,
            outcome=payload.outcome,
            provider_task_id=payload.provider_task_id,
            result_url=payload.result_url,
            actual_cost_cny=payload.actual_cost_cny,
            note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return GeneratedAssetRead.model_validate(asset)
