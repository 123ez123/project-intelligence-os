import argparse
import asyncio
import hashlib
import json
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select

from app.core.config import get_settings
from app.core.enums import JobStatus, JobType
from app.db.models import User
from app.db.session import SessionFactory
from app.discovery.github import GitHubClient
from app.discovery.runner import execute_github_discovery_job
from app.jobs.service import InvalidJobTransition, create_job, recover_stale_jobs, retry_failed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Project Intelligence OS maintenance commands")
    commands = parser.add_subparsers(dest="command", required=True)
    discover = commands.add_parser(
        "discover-github",
        help="Search public GitHub repositories and persist candidates",
    )
    discover.add_argument("--query", required=True, help="GitHub repository search query")
    discover.add_argument("--max-results", type=int, default=None, help="1-100, defaults to settings")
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


async def async_main() -> int:
    args = build_parser().parse_args()
    if args.command == "discover-github":
        return await discover_github(args.query, args.max_results)
    raise ValueError(f"Unknown command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(asyncio.run(async_main()))
