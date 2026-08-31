from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import JobStatus, JobType
from app.db.models import SystemJob
from app.discovery.filters import FilterPolicy
from app.discovery.github import GitHubAPIError, GitHubClient, GitHubRateLimitError
from app.discovery.service import discover_github_repositories
from app.discovery.service import discover_source_candidates
from app.discovery.hacker_news import HackerNewsAPIError, HackerNewsClient
from app.discovery.reddit import RedditAPIError, RedditClient
from app.jobs.service import mark_failed, mark_running, mark_succeeded


async def execute_github_discovery_job(
    session: AsyncSession,
    *,
    job: SystemJob,
    client: GitHubClient,
    query: str,
    max_results: int,
    inactive_days: int,
    lease_seconds: int,
) -> SystemJob:
    """执行一个已持久化的 GitHub Discovery Job。"""

    if job.job_type != JobType.DISCOVERY:
        raise ValueError("Only DISCOVERY jobs can run GitHub discovery")
    if job.owner_id is None:
        raise ValueError("Discovery job requires an owner")
    if job.status != JobStatus.QUEUED:
        raise ValueError(f"Discovery job must be QUEUED, got {job.status}")

    await mark_running(session, job, lease_seconds=lease_seconds)
    try:
        summary = await discover_github_repositories(
            session,
            owner_id=job.owner_id,
            provider=client,
            query=query,
            max_results=max_results,
            collection_job_id=job.id,
            filter_policy=FilterPolicy(inactive_days=inactive_days),
            captured_at=job.started_at,
        )
    except GitHubRateLimitError as exc:
        message = "GitHub rate limit reached"
        if exc.retry_after_seconds is not None:
            message += f"; retry after {exc.retry_after_seconds} seconds"
        return await mark_failed(
            session,
            job,
            error_code="GITHUB_RATE_LIMITED",
            error_message=message,
        )
    except GitHubAPIError as exc:
        return await mark_failed(
            session,
            job,
            error_code="GITHUB_API_ERROR",
            error_message=str(exc),
        )
    except Exception:
        # 未预料错误也先落库，但继续抛出，避免把程序缺陷伪装成普通 Provider 失败。
        await mark_failed(
            session,
            job,
            error_code="DISCOVERY_INTERNAL_ERROR",
            error_message="Unexpected discovery error; inspect server logs",
        )
        raise

    return await mark_succeeded(session, job, result=summary.to_dict())


async def execute_community_discovery_job(
    session: AsyncSession,
    *,
    job: SystemJob,
    source: str,
    client: HackerNewsClient | RedditClient,
    max_results: int,
    lease_seconds: int,
    hn_feed: str = "newstories",
    reddit_subreddits: tuple[str, ...] = (),
) -> SystemJob:
    """执行 HN/Reddit Job；任一来源失败只收敛自己的 Job。"""

    if job.job_type != JobType.DISCOVERY or job.owner_id is None:
        raise ValueError("Community discovery requires an owned DISCOVERY job")
    if job.status != JobStatus.QUEUED:
        raise ValueError(f"Discovery job must be QUEUED, got {job.status}")
    await mark_running(session, job, lease_seconds=lease_seconds)
    try:
        if source == "hacker_news":
            candidates = await client.list_candidates(  # type: ignore[union-attr]
                feed=hn_feed,
                max_results=max_results,
                discovered_at=job.started_at,
            )
        elif source == "reddit":
            candidates = await client.list_candidates(  # type: ignore[union-attr]
                subreddits=reddit_subreddits,
                max_results=max_results,
                discovered_at=job.started_at,
            )
        else:
            raise ValueError(f"Unsupported discovery source: {source}")
        summary = await discover_source_candidates(
            session,
            owner_id=job.owner_id,
            source=source,
            candidates=candidates,
            collection_job_id=job.id,
            captured_at=job.started_at,
        )
    except (HackerNewsAPIError, RedditAPIError) as exc:
        return await mark_failed(
            session,
            job,
            error_code=f"{source.upper()}_API_ERROR",
            error_message=str(exc),
        )
    except Exception:
        await mark_failed(
            session,
            job,
            error_code="DISCOVERY_INTERNAL_ERROR",
            error_message="Unexpected discovery error; inspect server logs",
        )
        raise
    return await mark_succeeded(session, job, result=summary.to_dict())
