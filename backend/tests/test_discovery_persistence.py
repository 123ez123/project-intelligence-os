from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from app.core.enums import CandidateStatus, FilterReason, JobType, SourceType
from app.db.models import DiscoveryCandidate, Project, ProjectMetricSnapshot, ProjectSource
from app.discovery.candidates import Candidate
from app.discovery.filters import FilterDecision
from app.discovery.persistence import normalize_canonical_url, normalize_repository_url, persist_candidate
from app.jobs.service import create_job


NOW = datetime(2026, 8, 31, tzinfo=timezone.utc)


def candidate(*, external_id: str = "123", url: str = "https://github.com/Example/Repo.git") -> Candidate:
    return Candidate(
        source=SourceType.GITHUB,
        source_external_id=external_id,
        canonical_url=url,
        title="Example/Repo",
        description="AI animation workflow",
        author="Example",
        published_at=NOW,
        discovered_at=NOW,
        raw_metadata={"id": external_id},
        stars=42,
        forks=5,
        open_issues=3,
        watchers=42,
        primary_language="Python",
        topics=("animation", "ai"),
        repository_created_at=NOW,
        repository_updated_at=NOW,
        last_commit_at=NOW,
    )


async def discovery_job_id(session, owner_id: str) -> str:
    result = await create_job(
        session,
        job_type=JobType.DISCOVERY,
        request_id=f"request-{owner_id}",
        dedupe_key=f"discovery-{owner_id}",
        owner_id=owner_id,
    )
    return result.job.id


def test_normalize_repository_url():
    assert (
        normalize_repository_url("https://WWW.GitHub.com/Example/Repo.git?tab=readme#top")
        == "https://github.com/example/repo"
    )


def test_normalize_cross_source_target_removes_tracking_without_merging_domain():
    assert (
        normalize_canonical_url("https://Example.com/tools/agent/?utm_source=reddit&edition=pro#demo")
        == "https://example.com/tools/agent?edition=pro"
    )


@pytest.mark.asyncio
async def test_same_source_and_job_are_idempotent(session, owner):
    job_id = await discovery_job_id(session, owner.id)
    decision = FilterDecision(accepted=True)

    first = await persist_candidate(
        session,
        owner_id=owner.id,
        candidate=candidate(),
        decision=decision,
        collection_job_id=job_id,
    )
    second = await persist_candidate(
        session,
        owner_id=owner.id,
        candidate=candidate(),
        decision=decision,
        collection_job_id=job_id,
    )

    assert first.created_project is True
    assert second.deduplicated_by == "source_external_id"
    assert await session.scalar(select(func.count(Project.id))) == 1
    assert await session.scalar(select(func.count(ProjectSource.id))) == 1
    assert await session.scalar(select(func.count(ProjectMetricSnapshot.id))) == 1
    source = await session.scalar(select(ProjectSource))
    assert source is not None
    assert source.mention_count == 1
    record = await session.scalar(select(DiscoveryCandidate))
    assert record is not None
    assert FilterReason.FILTERED_DUPLICATE.value in record.filter_reasons


@pytest.mark.asyncio
async def test_canonical_url_merges_different_source_records(session, owner):
    decision = FilterDecision(accepted=True)
    await persist_candidate(
        session,
        owner_id=owner.id,
        candidate=candidate(external_id="123"),
        decision=decision,
    )
    result = await persist_candidate(
        session,
        owner_id=owner.id,
        candidate=candidate(external_id="456", url="https://github.com/example/repo/"),
        decision=decision,
    )

    assert result.deduplicated_by == "canonical_url"
    assert await session.scalar(select(func.count(Project.id))) == 1
    assert await session.scalar(select(func.count(ProjectSource.id))) == 2


@pytest.mark.asyncio
async def test_hn_and_reddit_mentions_merge_into_github_project_without_overwriting_repository(session, owner):
    decision = FilterDecision(accepted=True)
    await persist_candidate(
        session,
        owner_id=owner.id,
        candidate=candidate(),
        decision=decision,
    )
    for source, external_id, source_url in (
        (SourceType.HACKER_NEWS, "101", "https://news.ycombinator.com/item?id=101"),
        (SourceType.REDDIT, "t3_abc", "https://www.reddit.com/r/opensource/comments/abc/project/"),
    ):
        social = Candidate(
            source=source,
            source_external_id=external_id,
            canonical_url="https://github.com/example/repo?utm_source=community",
            source_url=source_url,
            title="Community post title",
            description="Community discussion",
            author="member",
            published_at=NOW,
            discovered_at=NOW,
            raw_metadata={},
            engagement_score=20,
        )
        result = await persist_candidate(
            session,
            owner_id=owner.id,
            candidate=social,
            decision=decision,
        )
        assert result.deduplicated_by == "canonical_url"

    project = await session.scalar(select(Project))
    sources = list(await session.scalars(select(ProjectSource)))
    assert project is not None
    assert project.title == "Example/Repo"
    assert {source.source for source in sources} == {
        SourceType.GITHUB,
        SourceType.HACKER_NEWS,
        SourceType.REDDIT,
    }
    assert await session.scalar(select(func.count(Project.id))) == 1


@pytest.mark.asyncio
async def test_filtered_candidate_keeps_reason_without_project(session, owner):
    decision = FilterDecision(
        accepted=False,
        reasons=(),
        detail={"rule": "test"},
    )
    result = await persist_candidate(
        session,
        owner_id=owner.id,
        candidate=candidate(),
        decision=decision,
    )

    record = await session.scalar(select(DiscoveryCandidate))
    assert result.filtered is True
    assert record is not None
    assert record.status == CandidateStatus.FILTERED
    assert record.filter_detail == {"rule": "test"}
    assert await session.scalar(select(func.count(Project.id))) == 0
