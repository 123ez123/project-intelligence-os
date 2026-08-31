from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from app.core.enums import JobStatus, JobType
from app.db.models import DiscoveryCandidate, Project, ProjectMetricSnapshot
from app.discovery.github import GitHubRateLimitError, GitHubRepository, GitHubSearchResult
from app.discovery.runner import execute_github_discovery_job
from app.jobs.service import create_job, retry_failed


def repository(**overrides) -> GitHubRepository:
    payload = {
        "id": 123,
        "name": "ai-animation",
        "full_name": "example/ai-animation",
        "html_url": "https://github.com/example/ai-animation",
        "description": "AI animation workflow",
        "owner": {"login": "example"},
        "stargazers_count": 42,
        "forks_count": 5,
        "open_issues_count": 3,
        "watchers_count": 42,
        "topics": ["ai", "animation"],
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-08-30T00:00:00Z",
        "pushed_at": "2026-08-30T00:00:00Z",
    }
    payload.update(overrides)
    return GitHubRepository.model_validate(payload)


class FakeGitHubClient:
    def __init__(self) -> None:
        self.release_requests: list[str] = []

    async def search_repositories(self, query: str, *, per_page: int, page: int) -> GitHubSearchResult:
        return GitHubSearchResult(
            repositories=[repository(), repository(id=456, full_name="example/fork", fork=True)],
            total_count=2,
            incomplete_results=False,
            rate_limit_remaining=57,
            rate_limit_reset_at=datetime(2026, 8, 31, tzinfo=timezone.utc),
        )

    async def get_latest_release(self, full_name: str):
        self.release_requests.append(full_name)
        return {"tag_name": "v1.0.0"}


class RateLimitedGitHubClient:
    async def search_repositories(self, query: str, *, per_page: int, page: int):
        raise GitHubRateLimitError("limited", retry_after_seconds=60)

    async def get_latest_release(self, full_name: str):
        raise AssertionError("must not be called")


class ReleaseRateLimitedGitHubClient:
    def __init__(self, *, fail_release: bool) -> None:
        self.fail_release = fail_release

    async def search_repositories(self, query: str, *, per_page: int, page: int) -> GitHubSearchResult:
        return GitHubSearchResult(
            repositories=[repository()],
            total_count=1,
            incomplete_results=False,
            rate_limit_remaining=5,
            rate_limit_reset_at=None,
        )

    async def get_latest_release(self, full_name: str):
        if self.fail_release:
            raise GitHubRateLimitError("limited", retry_after_seconds=60)
        return {"tag_name": "v1.0.0"}


async def make_job(session, owner, suffix: str):
    return (
        await create_job(
            session,
            job_type=JobType.DISCOVERY,
            request_id=f"request-{suffix}",
            dedupe_key=f"discovery-{suffix}",
            owner_id=owner.id,
        )
    ).job


@pytest.mark.asyncio
async def test_discovery_job_persists_project_filter_reason_and_summary(session, owner):
    job = await make_job(session, owner, "success")
    client = FakeGitHubClient()

    job = await execute_github_discovery_job(
        session,
        job=job,
        client=client,
        query="animation",
        max_results=10,
        inactive_days=730,
        lease_seconds=60,
    )

    assert job.status == JobStatus.SUCCEEDED
    assert job.result["discovered_count"] == 2
    assert job.result["persisted_count"] == 1
    assert job.result["filtered_count"] == 1
    assert job.result["filter_reason_counts"] == {"FILTERED_FORK": 1}
    assert client.release_requests == ["example/ai-animation"]
    assert await session.scalar(select(func.count(Project.id))) == 1
    assert await session.scalar(select(func.count(DiscoveryCandidate.id))) == 2
    assert await session.scalar(select(func.count(ProjectMetricSnapshot.id))) == 1


@pytest.mark.asyncio
async def test_rate_limit_failure_is_persisted_for_safe_retry(session, owner):
    job = await make_job(session, owner, "limited")

    job = await execute_github_discovery_job(
        session,
        job=job,
        client=RateLimitedGitHubClient(),
        query="animation",
        max_results=10,
        inactive_days=730,
        lease_seconds=60,
    )

    assert job.status == JobStatus.FAILED
    assert job.error_code == "GITHUB_RATE_LIMITED"
    assert "60 seconds" in job.error_message


@pytest.mark.asyncio
async def test_partial_release_failure_and_job_retry_do_not_duplicate_snapshot(session, owner):
    job = await make_job(session, owner, "partial")
    job = await execute_github_discovery_job(
        session,
        job=job,
        client=ReleaseRateLimitedGitHubClient(fail_release=True),
        query="animation",
        max_results=10,
        inactive_days=730,
        lease_seconds=60,
    )

    assert job.status == JobStatus.FAILED
    assert await session.scalar(select(func.count(Project.id))) == 1
    assert await session.scalar(select(func.count(ProjectMetricSnapshot.id))) == 1

    job = await retry_failed(session, job)
    job = await execute_github_discovery_job(
        session,
        job=job,
        client=ReleaseRateLimitedGitHubClient(fail_release=False),
        query="animation",
        max_results=10,
        inactive_days=730,
        lease_seconds=60,
    )

    assert job.status == JobStatus.SUCCEEDED
    assert await session.scalar(select(func.count(Project.id))) == 1
    assert await session.scalar(select(func.count(ProjectMetricSnapshot.id))) == 1
