import argparse
import asyncio
import hashlib
import json
import os
import signal
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.local_runtime import StackRecord, database_readiness as local_database_readiness, doctor as local_stack_doctor, load_record, safe_stop_stack, start_all, status as local_stack_status
from app.core.enums import ContentChannel, JobStatus, JobType
from app.db.models import Project, User
from app.db.session import SessionFactory
from app.analysis.runner import execute_paid_analysis_job
from app.analysis.service import research_project, screen_project
from app.discovery.github import GitHubClient
from app.discovery.runner import execute_github_discovery_job
from app.jobs.service import InvalidJobTransition, create_job, recover_stale_jobs, retry_failed
from app.providers.factory import (
    ProviderConfigurationError,
    create_image_provider,
    create_llm_provider,
    create_object_storage_provider,
)
from app.telegram_bot.digest import ensure_daily_digest
from app.telegram_bot.dispatcher import dispatch_pending_outbox
from app.telegram_bot.provider import TelegramBotClient
from app.telegram_bot.polling import poll_once
from app.telegram_bot.worker import process_telegram_research_jobs
from app.test_lab.service import queue_l1_verification
from app.test_lab.worker import process_l1_jobs
from app.test_lab.l2_service import queue_l2_verification
from app.test_lab.l2_worker import process_l2_jobs
from app.test_lab.sandbox import DockerSandboxRunner, L2GateRejected
from app.content.service import queue_content_draft
from app.content.worker import process_content_jobs
from app.assets.worker import process_image_jobs
from app.storage.service import process_pending_asset_archives
from app.infra.readiness import collect_readiness
from app.infra.deployment_readiness import collect_deployment_readiness
from app.discovery.worker import process_discovery_jobs
from app.scheduler.service import ensure_discovery_schedules, enqueue_due_schedules
from app.scheduler.telegram_digest import run_daily_telegram_digest
from app.scheduler.runtime import (
    SchedulerAlreadyRunning,
    claim_scheduler_runtime,
    heartbeat_scheduler_runtime,
    stop_scheduler_runtime,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Project Intelligence OS maintenance commands")
    commands = parser.add_subparsers(dest="command", required=True)
    local_stack = commands.add_parser("local-stack", help="仅管理本 worktree 的本地 Web/API")
    local_stack.add_argument("action", choices=["start", "status", "stop", "doctor"])
    discover = commands.add_parser(
        "discover-github",
        help="Search public GitHub repositories and persist candidates",
    )
    discover.add_argument("--query", required=True, help="GitHub repository search query")
    discover.add_argument("--max-results", type=int, default=None, help="1-100, defaults to settings")
    screening = commands.add_parser("screen-project", help="Run AI initial screening for one project")
    screening.add_argument("--project-id", required=True)
    research = commands.add_parser("research-project", help="Run evidence-bound research for one project")
    research.add_argument("--project-id", required=True)
    commands.add_parser("telegram-digest", help="Queue today's Telegram Top 5 digest")
    telegram_send = commands.add_parser("telegram-send-outbox", help="Send pending Telegram outbox")
    telegram_send.add_argument("--limit", type=int, default=20)
    telegram_poll = commands.add_parser("telegram-poll-once", help="受限读取一次 Telegram 更新")
    telegram_poll.add_argument("--limit", type=int, default=10)
    telegram_webhook = commands.add_parser(
        "telegram-set-webhook",
        help="Configure Telegram to call this service's HTTPS webhook",
    )
    telegram_webhook.add_argument("--url", required=True)
    telegram_research = commands.add_parser(
        "telegram-process-research",
        help="Process queued Telegram URL/project research jobs",
    )
    telegram_research.add_argument("--limit", type=int, default=10)
    l1_queue = commands.add_parser(
        "test-lab-queue-l1",
        help="Queue L1 static verification without running repository code",
    )
    l1_queue.add_argument("--project-id", required=True)
    l1_process = commands.add_parser(
        "test-lab-process-l1",
        help="Process queued L1 static verification jobs",
    )
    l1_process.add_argument("--limit", type=int, default=10)
    l2_queue = commands.add_parser(
        "test-lab-queue-l2",
        help="Queue an eligible L1 report for a minimum-privilege Docker runtime test",
    )
    l2_queue.add_argument("--l1-test-run-id", required=True)
    l2_process = commands.add_parser(
        "test-lab-process-l2",
        help="Process queued L2 sandbox runtime tests",
    )
    l2_process.add_argument("--limit", type=int, default=3)
    content_queue = commands.add_parser(
        "content-queue-draft",
        help="Queue an evidence-bound X or Xiaohongshu review draft",
    )
    content_queue.add_argument("--project-id", required=True)
    content_queue.add_argument("--channel", required=True, choices=["X", "XIAOHONGSHU"])
    content_process = commands.add_parser(
        "content-process-drafts",
        help="Process queued content drafts through generation and quality gates",
    )
    content_process.add_argument("--limit", type=int, default=5)
    image_process = commands.add_parser(
        "image-process-assets",
        help="Submit and poll explicitly approved image tasks",
    )
    image_process.add_argument("--limit", type=int, default=10)
    archive_assets = commands.add_parser(
        "archive-assets",
        help="将已成功生成的图片从临时 URL 归档到 S3/R2 永久存储",
    )
    archive_assets.add_argument("--limit", type=int, default=10)
    commands.add_parser(
        "phase11-readiness",
        help="只读检查 PostgreSQL、Docker、RunningHub 和对象存储条件，不发起真实调用",
    )
    commands.add_parser(
        "deployment-readiness",
        help="只读检查生产 API、Scheduler 和 V0.1 外部能力部署条件",
    )
    scheduler_tick = commands.add_parser(
        "scheduler-tick",
        help="Create due discovery jobs from persistent schedules",
    )
    scheduler_tick.add_argument("--process-limit", type=int, default=10)
    scheduler_serve = commands.add_parser(
        "scheduler-serve",
        help="Run the persistent scheduler and discovery worker continuously",
    )
    scheduler_serve.add_argument("--process-limit", type=int, default=10)
    return parser


async def _ensure_owner(email: str, display_name: str) -> User:
    async with SessionFactory() as session:
        owner = await session.scalar(select(User).where(User.email == email))
        if owner is None:
            owner = User(email=email, display_name=display_name)
            session.add(owner)
            await session.commit()
            await session.refresh(owner)
        return owner


def _daily_dedupe_key(owner_id: str, query: str, max_results: int) -> str:
    normalized = " ".join(query.split()).lower()
    digest = hashlib.sha256(f"{normalized}|{max_results}".encode()).hexdigest()[:20]
    day = datetime.now(timezone.utc).date().isoformat()
    return f"discovery:github:{owner_id}:{day}:{digest}"


def _daily_project_job_key(job_name: str, owner_id: str, project_id: str) -> str:
    day = datetime.now(timezone.utc).date().isoformat()
    return f"{job_name}:{owner_id}:{project_id}:{day}:v1"


async def _load_runnable_job(
    session,
    *,
    owner_id: str,
    project_id: str,
    job_type: JobType,
    job_name: str,
    estimated_cost_cny: Decimal,
):
    project = await session.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise ValueError("Project does not exist for the configured owner")

    creation = await create_job(
        session,
        job_type=job_type,
        request_id=str(uuid4()),
        dedupe_key=_daily_project_job_key(job_name, owner_id, project_id),
        payload={"project_id": project_id},
        owner_id=owner_id,
        max_retries=get_settings().job_default_max_retries,
        estimated_cost_cny=estimated_cost_cny,
    )
    job = creation.job
    if job.status == JobStatus.FAILED:
        try:
            job = await retry_failed(session, job)
        except InvalidJobTransition:
            # 达到重试上限后保持失败收敛，不再发起付费请求。
            pass
    return creation, job


async def discover_github(query: str, max_results: int | None) -> int:
    settings = get_settings()
    result_limit = max_results or settings.github_discovery_max_results
    if not 1 <= result_limit <= 100:
        raise ValueError("--max-results must be between 1 and 100")

    owner = await _ensure_owner(settings.app_owner_email, settings.app_owner_display_name)
    async with SessionFactory() as session:
        # CLI 也要先恢复超时 Job，否则进程异常退出后可能永久卡在 RUNNING。
        await recover_stale_jobs(session)
        creation = await create_job(
            session,
            job_type=JobType.DISCOVERY,
            request_id=str(uuid4()),
            dedupe_key=_daily_dedupe_key(owner.id, query, result_limit),
            payload={"provider": "github", "query": query, "max_results": result_limit},
            owner_id=owner.id,
            max_retries=settings.job_default_max_retries,
        )
        job = creation.job

        if job.status == JobStatus.SUCCEEDED:
            print(json.dumps({"reused": True, "job_id": job.id, "result": job.result}, ensure_ascii=False))
            return 0
        if job.status == JobStatus.FAILED:
            try:
                job = await retry_failed(session, job)
            except InvalidJobTransition:
                print(
                    json.dumps(
                        {"job_id": job.id, "status": job.status.value, "error": job.error_message},
                        ensure_ascii=False,
                    )
                )
                return 1
        if job.status != JobStatus.QUEUED:
            print(json.dumps({"job_id": job.id, "status": job.status.value}, ensure_ascii=False))
            return 0

        async with GitHubClient(
            token=settings.github_token,
            api_base_url=settings.github_api_base_url,
            api_version=settings.github_api_version,
            timeout_seconds=settings.github_request_timeout_seconds,
            max_retries=settings.github_max_retries,
        ) as client:
            job = await execute_github_discovery_job(
                session,
                job=job,
                client=client,
                query=query,
                max_results=result_limit,
                inactive_days=settings.github_inactive_days,
                lease_seconds=settings.job_lease_timeout_seconds,
            )

        print(
            json.dumps(
                {
                    "reused": not creation.created,
                    "job_id": job.id,
                    "status": job.status.value,
                    "result": job.result,
                    "error": job.error_message,
                },
                ensure_ascii=False,
            )
        )
        return 0 if job.status == JobStatus.SUCCEEDED else 1


async def run_project_analysis(project_id: str, *, task: str) -> int:
    settings = get_settings()
    owner = await _ensure_owner(settings.app_owner_email, settings.app_owner_display_name)
    reserve = Decimal(
        str(
            settings.screening_request_reserve_cny
            if task == "screening"
            else settings.research_request_reserve_cny
        )
    )
    async with SessionFactory() as session:
        await recover_stale_jobs(session)
        creation, job = await _load_runnable_job(
            session,
            owner_id=owner.id,
            project_id=project_id,
            job_type=JobType.RESEARCH,
            job_name=task,
            estimated_cost_cny=reserve,
        )
        if job.status == JobStatus.SUCCEEDED:
            print(json.dumps({"reused": True, "job_id": job.id, "result": job.result}, ensure_ascii=False))
            return 0
        if job.status != JobStatus.QUEUED:
            print(json.dumps({"job_id": job.id, "status": job.status.value}, ensure_ascii=False))
            return 0

        # 只有确定要执行新的付费 Job 时才校验 Provider 配置。
        # 这样查看已完成的幂等结果不会被当前 Key 状态阻塞。
        provider = create_llm_provider(settings, task=task)
        github_client = None
        try:
            if task == "screening":
                async def analysis_call():
                    return await screen_project(
                        session,
                        owner_id=owner.id,
                        project_id=project_id,
                        job_id=job.id,
                        provider=provider,
                        timeout_seconds=settings.llm_request_timeout_seconds,
                        max_retries=settings.llm_max_retries,
                    )
            else:
                github_client = GitHubClient(
                    token=settings.github_token,
                    api_base_url=settings.github_api_base_url,
                    api_version=settings.github_api_version,
                    timeout_seconds=settings.github_request_timeout_seconds,
                    max_retries=settings.github_max_retries,
                )

                async def analysis_call():
                    return await research_project(
                        session,
                        owner_id=owner.id,
                        project_id=project_id,
                        job_id=job.id,
                        llm_provider=provider,
                        github_provider=github_client,
                        timeout_seconds=settings.llm_request_timeout_seconds,
                        max_retries=settings.llm_max_retries,
                    )

            job = await execute_paid_analysis_job(
                session,
                job=job,
                analysis_call=analysis_call,
                reserved_cny=reserve,
                daily_limit_cny=Decimal(str(settings.daily_ai_budget_cny)),
                lease_seconds=settings.job_lease_timeout_seconds,
            )
        finally:
            if github_client is not None:
                await github_client.close()
            await provider.close()

        print(
            json.dumps(
                {
                    "reused": not creation.created,
                    "job_id": job.id,
                    "status": job.status.value,
                    "result": job.result,
                    "error": job.error_message,
                },
                ensure_ascii=False,
            )
        )
        return 0 if job.status == JobStatus.SUCCEEDED else 1


async def queue_telegram_digest() -> int:
    settings = get_settings()
    if not settings.telegram_allowed_chat_id:
        raise ProviderConfigurationError("TELEGRAM_ALLOWED_CHAT_ID is not configured")
    owner = await _ensure_owner(settings.app_owner_email, settings.app_owner_display_name)
    async with SessionFactory() as session:
        result = await ensure_daily_digest(
            session,
            owner_id=owner.id,
            chat_id=settings.telegram_allowed_chat_id,
        )
    print(
        json.dumps(
            {
                "created": result.created,
                "digest_id": result.digest.id,
                "project_count": len(result.digest.project_ids),
                "outbox_id": result.outbox.id,
            },
            ensure_ascii=False,
        )
    )
    return 0


async def send_telegram_outbox(limit: int) -> int:
    settings = get_settings()
    if not settings.telegram_bot_token:
        raise ProviderConfigurationError("TELEGRAM_BOT_TOKEN is not configured")
    if not 1 <= limit <= 100:
        raise ValueError("--limit must be between 1 and 100")
    async with TelegramBotClient(
        token=settings.telegram_bot_token,
        api_base_url=settings.telegram_api_base_url,
        timeout_seconds=settings.telegram_request_timeout_seconds,
        max_retries=settings.telegram_max_retries,
    ) as client:
        async with SessionFactory() as session:
            summary = await dispatch_pending_outbox(session, client=client, limit=limit)
    print(json.dumps(summary.__dict__, ensure_ascii=False))
    return 0 if summary.failed == 0 else 1


async def poll_telegram_once(limit: int) -> int:
    settings = get_settings()
    if not settings.telegram_bot_token or not settings.telegram_allowed_chat_id:
        raise ProviderConfigurationError("Telegram polling is not configured")
    if not 1 <= limit <= 100:
        raise ValueError("--limit must be between 1 and 100")
    owner = await _ensure_owner(settings.app_owner_email, settings.app_owner_display_name)
    async with TelegramBotClient(token=settings.telegram_bot_token, api_base_url=settings.telegram_api_base_url, timeout_seconds=settings.telegram_request_timeout_seconds, max_retries=settings.telegram_max_retries) as client:
        async with SessionFactory() as session:
            summary = await poll_once(session, owner_id=owner.id, owner_email=owner.email, owner_display_name=owner.display_name, chat_id=settings.telegram_allowed_chat_id, client=client, daily_budget_cny=Decimal(str(settings.daily_ai_budget_cny)), research_reserve_cny=Decimal(str(settings.research_request_reserve_cny)), limit=limit)
    print(json.dumps(summary.__dict__, ensure_ascii=False))
    return 0


async def set_telegram_webhook(url: str) -> int:
    settings = get_settings()
    if not settings.telegram_bot_token:
        raise ProviderConfigurationError("TELEGRAM_BOT_TOKEN is not configured")
    if not settings.telegram_webhook_secret:
        raise ProviderConfigurationError("TELEGRAM_WEBHOOK_SECRET is not configured")
    async with TelegramBotClient(
        token=settings.telegram_bot_token,
        api_base_url=settings.telegram_api_base_url,
        timeout_seconds=settings.telegram_request_timeout_seconds,
        max_retries=settings.telegram_max_retries,
    ) as client:
        await client.set_webhook(url=url, secret_token=settings.telegram_webhook_secret)
    print(json.dumps({"status": "CONFIGURED", "url": url}, ensure_ascii=False))
    return 0


async def process_telegram_research(limit: int) -> int:
    settings = get_settings()
    if not 1 <= limit <= 100:
        raise ValueError("--limit must be between 1 and 100")
    async with GitHubClient(
        token=settings.github_token,
        api_base_url=settings.github_api_base_url,
        api_version=settings.github_api_version,
        timeout_seconds=settings.github_request_timeout_seconds,
        max_retries=settings.github_max_retries,
    ) as client:
        async with SessionFactory() as session:
            summary = await process_telegram_research_jobs(
                session,
                settings=settings,
                github_client=client,
                limit=limit,
            )
    print(json.dumps(summary.__dict__, ensure_ascii=False))
    return 0 if summary.failed == 0 else 1


async def queue_l1(project_id: str) -> int:
    settings = get_settings()
    owner = await _ensure_owner(settings.app_owner_email, settings.app_owner_display_name)
    async with SessionFactory() as session:
        creation = await queue_l1_verification(
            session,
            owner_id=owner.id,
            project_id=project_id,
            requested_by="CLI",
        )
    print(
        json.dumps(
            {
                "created": creation.created,
                "job_id": creation.job.id,
                "status": creation.job.status.value,
                "code_executed": False,
            },
            ensure_ascii=False,
        )
    )
    return 0


async def process_l1(limit: int) -> int:
    if not 1 <= limit <= 100:
        raise ValueError("--limit must be between 1 and 100")
    settings = get_settings()
    async with GitHubClient(
        token=settings.github_token,
        api_base_url=settings.github_api_base_url,
        api_version=settings.github_api_version,
        timeout_seconds=settings.github_request_timeout_seconds,
        max_retries=settings.github_max_retries,
    ) as client:
        async with SessionFactory() as session:
            summary = await process_l1_jobs(
                session,
                settings=settings,
                github_client=client,
                limit=limit,
            )
    print(json.dumps(summary.__dict__, ensure_ascii=False))
    return 0 if summary.failed == 0 else 1


async def queue_l2(l1_test_run_id: str) -> int:
    settings = get_settings()
    owner = await _ensure_owner(settings.app_owner_email, settings.app_owner_display_name)
    async with SessionFactory() as session:
        creation = await queue_l2_verification(
            session,
            owner_id=owner.id,
            l1_test_run_id=l1_test_run_id,
            requested_by="CLI",
            settings=settings,
        )
    print(
        json.dumps(
            {
                "created": creation.created,
                "job_id": creation.job.id,
                "status": creation.job.status.value,
                "test_level": "L2",
            },
            ensure_ascii=False,
        )
    )
    return 0


async def process_l2(limit: int) -> int:
    if not 1 <= limit <= 20:
        raise ValueError("--limit must be between 1 and 20")
    settings = get_settings()
    async with GitHubClient(
        token=settings.github_token,
        api_base_url=settings.github_api_base_url,
        api_version=settings.github_api_version,
        timeout_seconds=settings.github_request_timeout_seconds,
        max_retries=settings.github_max_retries,
    ) as client:
        async with SessionFactory() as session:
            summary = await process_l2_jobs(
                session,
                settings=settings,
                github_client=client,
                sandbox_runner=DockerSandboxRunner(
                    docker_binary=settings.test_sandbox_docker_binary
                ),
                limit=limit,
            )
    print(json.dumps(summary.__dict__, ensure_ascii=False))
    return 0 if summary.failed == 0 else 1


async def queue_content(project_id: str, channel: str) -> int:
    settings = get_settings()
    owner = await _ensure_owner(settings.app_owner_email, settings.app_owner_display_name)
    async with SessionFactory() as session:
        creation = await queue_content_draft(
            session,
            owner_id=owner.id,
            project_id=project_id,
            channel=ContentChannel(channel),
            requested_by="CLI",
            settings=settings,
        )
    print(json.dumps({
        "created": creation.created,
        "job_id": creation.job.id,
        "status": creation.job.status.value,
        "channel": channel,
    }, ensure_ascii=False))
    return 0


async def process_content(limit: int) -> int:
    if not 1 <= limit <= 20:
        raise ValueError("--limit must be between 1 and 20")
    settings = get_settings()
    provider = create_llm_provider(settings, task="writing")
    try:
        async with SessionFactory() as session:
            summary = await process_content_jobs(
                session,
                settings=settings,
                provider=provider,
                limit=limit,
            )
    finally:
        close = getattr(provider, "close", None)
        if close is not None:
            await close()
    print(json.dumps(summary.__dict__, ensure_ascii=False))
    return 0 if summary.failed == 0 else 1


async def process_images(limit: int) -> int:
    if not 1 <= limit <= 20:
        raise ValueError("--limit must be between 1 and 20")
    settings = get_settings()
    provider = create_image_provider(settings)
    storage = None
    storage_client = None
    try:
        # 对象存储完全未启用时保持原有图片 Worker 行为；一旦显式填写 Provider，
        # 其余配置必须完整，否则应安全失败，不能悄悄跳过永久归档。
        if settings.object_storage_provider:
            storage = create_object_storage_provider(settings)
            storage_client = httpx.AsyncClient(
                timeout=settings.object_storage_request_timeout_seconds,
                follow_redirects=False,
            )
        async with SessionFactory() as session:
            summary = await process_image_jobs(
                session,
                provider=provider,
                timeout_seconds=settings.runninghub_request_timeout_seconds,
                limit=limit,
                storage=storage,
                client=storage_client,
                allowed_hosts=settings.object_storage_allowed_host_list,
                max_bytes=settings.object_storage_max_object_bytes,
            )
    finally:
        if storage_client is not None:
            await storage_client.aclose()
        close = getattr(provider, "close", None)
        if close is not None:
            await close()
    print(json.dumps(summary.__dict__, ensure_ascii=False))
    return 0 if (
        summary.failed == 0
        and summary.submit_unknown == 0
        and summary.archive_failed == 0
    ) else 1


async def archive_assets(limit: int) -> int:
    """处理成功图片的永久归档；无白名单或存储配置时不发起网络请求。"""

    if not 1 <= limit <= 100:
        raise ValueError("--limit must be between 1 and 100")
    settings = get_settings()
    allowed_hosts = settings.object_storage_allowed_host_list
    if not allowed_hosts:
        raise ProviderConfigurationError(
            "OBJECT_STORAGE_ALLOWED_HOSTS is not configured; refusing all image downloads"
        )
    storage = create_object_storage_provider(settings)
    try:
        async with httpx.AsyncClient(
            timeout=settings.object_storage_request_timeout_seconds,
            follow_redirects=False,
        ) as client:
            async with SessionFactory() as session:
                summary = await process_pending_asset_archives(
                    session,
                    storage=storage,
                    allowed_hosts=allowed_hosts,
                    max_bytes=settings.object_storage_max_object_bytes,
                    client=client,
                    limit=limit,
                )
    finally:
        # boto3 当前是同步客户端；若未来适配器提供异步 close，也尽量安全释放。
        close = getattr(storage, "close", None)
        if close is not None:
            result = close()
            if hasattr(result, "__await__"):
                await result
    print(json.dumps(summary.__dict__, ensure_ascii=False))
    return 0 if summary.failed == 0 else 1


async def phase11_readiness() -> int:
    report = collect_readiness(get_settings())
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["status"] == "READY" else 1


async def deployment_readiness() -> int:
    report = collect_deployment_readiness(get_settings())
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["core_ready"] else 1


async def _run_scheduler_cycle(*, process_limit: int, process_jobs: bool = True) -> tuple[dict, int]:
    if not 1 <= process_limit <= 100:
        raise ValueError("--process-limit must be between 1 and 100")
    settings = get_settings()
    owner = await _ensure_owner(settings.app_owner_email, settings.app_owner_display_name)
    async with SessionFactory() as session:
        await ensure_discovery_schedules(
            session,
            owner_id=owner.id,
            settings=settings,
        )
        tick = await enqueue_due_schedules(
            session,
            owner_id=owner.id,
            settings=settings,
        )
        worker = None
        if process_jobs:
            worker = await process_discovery_jobs(
                session,
                settings=settings,
                limit=process_limit,
            )
        telegram_daily_digest = await run_daily_telegram_digest(
            session,
            owner_id=owner.id,
            settings=settings,
        )
    summary = {
        "scheduler": tick.__dict__,
        "worker": worker.__dict__ if worker is not None else None,
        "telegram_daily_digest": telegram_daily_digest.__dict__,
    }
    return summary, 0 if tick.failed_count == 0 else 1


async def scheduler_tick(*, process_limit: int, process_jobs: bool = True) -> int:
    summary, exit_code = await _run_scheduler_cycle(
        process_limit=process_limit,
        process_jobs=process_jobs,
    )
    print(json.dumps(summary, ensure_ascii=False))
    return exit_code


async def scheduler_serve(*, process_limit: int) -> int:
    settings = get_settings()
    owner = await _ensure_owner(settings.app_owner_email, settings.app_owner_display_name)
    instance_id = str(uuid4())
    try:
        async with SessionFactory() as session:
            await claim_scheduler_runtime(
                session,
                owner_id=owner.id,
                instance_id=instance_id,
                stale_after_seconds=max(30, settings.scheduler_poll_seconds * 3),
            )
    except SchedulerAlreadyRunning as exc:
        print(json.dumps({"status": "ALREADY_RUNNING", "error": str(exc)}, ensure_ascii=False))
        return 2

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signame in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signame, stop_event.set)
        except NotImplementedError:
            pass
    try:
        while not stop_event.is_set():
            summary, _ = await _run_scheduler_cycle(process_limit=process_limit)
            print(json.dumps(summary, ensure_ascii=False))
            async with SessionFactory() as session:
                heartbeat_ok = await heartbeat_scheduler_runtime(
                    session,
                    owner_id=owner.id,
                    instance_id=instance_id,
                    summary=summary,
                )
            if not heartbeat_ok:
                raise SchedulerAlreadyRunning("Scheduler runtime lease was lost")
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=settings.scheduler_poll_seconds)
            except asyncio.TimeoutError:
                continue
    finally:
        async with SessionFactory() as session:
            await stop_scheduler_runtime(
                session,
                owner_id=owner.id,
                instance_id=instance_id,
            )
    return 0


async def async_main() -> int:
    args = build_parser().parse_args()
    if args.command == "local-stack":
        if args.action == "status":
            print("本地运行状态：" + ("已记录" if local_stack_status()["managed_record_present"] else "未启动"))
            return 0
        if args.action == "start":
            database = local_database_readiness()
            if not database["database_configured"]:
                print("本地服务未启动：请先配置数据库。")
                return 2
            if not database["database_reachable"]:
                print("本地服务未启动：数据库无法连接，请检查本机 .env 中的地址、用户和密码。")
                return 2
            if not database["schema_at_head"]:
                print("本地服务未启动：数据库迁移未到最新版本。")
                return 2
            try:
                start_all(worktree=os.getcwd())
            except OSError:
                print("本地服务未启动：3040 或 8040 端口已被占用。")
                return 2
            except RuntimeError as exc:
                if "already managed" in str(exc):
                    print("本地服务已有受管记录；请先查看 status 或安全 stop。")
                else:
                    print("本地服务未启动：API 或网页未通过健康检查。")
                return 2
            print("本地服务已启动：http://localhost:3040")
            return 0
        if args.action == "doctor":
            checks = local_stack_doctor()
            labels = {
                "runtime_state_readable": "运行状态可读",
                "docker_binary_present": "Docker 已安装",
                "database_configured": "数据库已配置",
                "database_reachable": "数据库可连接",
                "schema_at_head": "数据库迁移已最新",
                "api_reachable": "API 可访问",
                "web_reachable": "网页可访问",
                "phase30_observation_running": "Phase 30 正在观察",
                "phase30_not_managed": "Phase 30 不归本运行器管理",
            }
            print("本地自检：" + "；".join(f"{labels[key]}={'通过' if value else '未通过'}" for key, value in checks.items()))
            return 0
        if args.action == "stop":
            record = load_record()
            if record is None:
                print("本地服务未启动。")
                return 0
            if not isinstance(record, StackRecord) or not safe_stop_stack(record):
                print("本地服务身份无法确认；未停止任何进程。")
                return 2
            print("本地服务已安全停止。")
            return 0
        print("该操作尚未完成安全实现。")
        return 2
    if args.command == "discover-github":
        return await discover_github(args.query, args.max_results)
    if args.command == "screen-project":
        return await run_project_analysis(args.project_id, task="screening")
    if args.command == "research-project":
        return await run_project_analysis(args.project_id, task="research")
    if args.command == "telegram-digest":
        return await queue_telegram_digest()
    if args.command == "telegram-send-outbox":
        return await send_telegram_outbox(args.limit)
    if args.command == "telegram-poll-once":
        return await poll_telegram_once(args.limit)
    if args.command == "telegram-set-webhook":
        return await set_telegram_webhook(args.url)
    if args.command == "telegram-process-research":
        return await process_telegram_research(args.limit)
    if args.command == "test-lab-queue-l1":
        return await queue_l1(args.project_id)
    if args.command == "test-lab-process-l1":
        return await process_l1(args.limit)
    if args.command == "test-lab-queue-l2":
        return await queue_l2(args.l1_test_run_id)
    if args.command == "test-lab-process-l2":
        return await process_l2(args.limit)
    if args.command == "content-queue-draft":
        return await queue_content(args.project_id, args.channel)
    if args.command == "content-process-drafts":
        return await process_content(args.limit)
    if args.command == "image-process-assets":
        return await process_images(args.limit)
    if args.command == "archive-assets":
        return await archive_assets(args.limit)
    if args.command == "phase11-readiness":
        return await phase11_readiness()
    if args.command == "deployment-readiness":
        return await deployment_readiness()
    if args.command == "scheduler-tick":
        return await scheduler_tick(process_limit=args.process_limit)
    if args.command == "scheduler-serve":
        return await scheduler_serve(process_limit=args.process_limit)
    raise ValueError(f"Unknown command: {args.command}")


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(async_main()))
    except ProviderConfigurationError as exc:
        print(json.dumps({"status": "CONFIGURATION_REQUIRED", "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(2) from None
    except L2GateRejected as exc:
        print(
            json.dumps(
                {
                    "status": "L2_GATE_REJECTED",
                    "code": exc.code,
                    "approval_required": exc.approval_required,
                    "error": str(exc),
                },
                ensure_ascii=False,
            )
        )
        raise SystemExit(2) from None
