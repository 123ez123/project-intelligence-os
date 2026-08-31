from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import JobStatus, JobType
from app.db.models import SystemJob
from app.discovery.github import GitHubClient
from app.discovery.hacker_news import HackerNewsClient
from app.discovery.reddit import RedditAPIError, RedditClient
from app.discovery.runner import (
    execute_community_discovery_job,
    execute_github_discovery_job,
)
from app.jobs.service import InvalidJobTransition, mark_failed, recover_stale_jobs


@dataclass(frozen=True)
class DiscoveryWorkerSummary:
    processed: int
    succeeded: int
    failed: int
    skipped: int


async def process_discovery_jobs(
    session: AsyncSession,
    *,
    settings,
    limit: int = 10,
) -> DiscoveryWorkerSummary:
    """顺序处理来源任务；一个 Provider 失败不会阻断其他来源。"""

    await recover_stale_jobs(session)
    jobs = list(
        await session.scalars(
            select(SystemJob)
            .where(SystemJob.job_type == JobType.DISCOVERY, SystemJob.status == JobStatus.QUEUED)
            .order_by(SystemJob.created_at.asc())
            .limit(limit)
        )
    )
    processed = succeeded = failed = skipped = 0
    for job in jobs:
        source = str(job.payload.get("source") or job.payload.get("provider") or "")
        try:
            if source == "github":
                async with GitHubClient(
                    token=settings.github_token,
                    api_base_url=settings.github_api_base_url,
                    api_version=settings.github_api_version,
                    timeout_seconds=settings.github_request_timeout_seconds,
                    max_retries=settings.github_max_retries,
                ) as client:
                    result = await execute_github_discovery_job(
                        session,
                        job=job,
                        client=client,
                        query=str(job.payload.get("query") or settings.github_discovery_query),
                        max_results=int(job.payload.get("max_results") or settings.github_discovery_max_results),
                        inactive_days=settings.github_inactive_days,
                        lease_seconds=settings.job_lease_timeout_seconds,
                    )
            elif source == "hacker_news":
                async with HackerNewsClient(
                    base_url=settings.hacker_news_api_base_url,
                    timeout_seconds=settings.hacker_news_request_timeout_seconds,
                    max_retries=settings.hacker_news_max_retries,
                ) as client:
                    result = await execute_community_discovery_job(
                        session,
                        job=job,
                        source=source,
                        client=client,
                        hn_feed=str(job.payload.get("feed") or settings.hacker_news_feed),
                        max_results=int(job.payload.get("max_results") or settings.hacker_news_discovery_max_results),
                        lease_seconds=settings.job_lease_timeout_seconds,
                    )
            elif source == "reddit":
                try:
                    client = RedditClient(
                        client_id=settings.reddit_client_id or "",
                        client_secret=settings.reddit_client_secret or "",
                        user_agent=settings.reddit_user_agent,
                        oauth_base_url=settings.reddit_oauth_base_url,
                        token_url=settings.reddit_token_url,
                        timeout_seconds=settings.reddit_request_timeout_seconds,
                        max_retries=settings.reddit_max_retries,
                    )
                except RedditAPIError as exc:
                    result = await mark_failed(
                        session,
                        job,
                        error_code="REDDIT_CONFIGURATION_REQUIRED",
                        error_message=str(exc),
                    )
                else:
                    async with client:
                        result = await execute_community_discovery_job(
                            session,
                            job=job,
                            source=source,
                            client=client,
                            reddit_subreddits=tuple(
                                job.payload.get("subreddits") or settings.reddit_subreddit_list
                            ),
                            max_results=int(job.payload.get("max_results") or settings.reddit_discovery_max_results),
                            lease_seconds=settings.job_lease_timeout_seconds,
                        )
            else:
                result = await mark_failed(
                    session,
                    job,
                    error_code="DISCOVERY_SOURCE_UNSUPPORTED",
                    error_message=f"Unsupported discovery source: {source or 'missing'}",
                )
        except InvalidJobTransition:
            skipped += 1
            continue
        processed += 1
        if result.status == JobStatus.SUCCEEDED:
            succeeded += 1
        else:
            failed += 1
    return DiscoveryWorkerSummary(
        processed=processed,
        succeeded=succeeded,
        failed=failed,
        skipped=skipped,
    )
