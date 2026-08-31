from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import CandidateStatus, FilterReason, ProjectStatus
from app.db.models import (
    DiscoveryCandidate,
    Project,
    ProjectMetricSnapshot,
    ProjectSource,
)
from app.discovery.candidates import Candidate
from app.discovery.filters import FilterDecision


@dataclass(frozen=True)
class PersistenceResult:
    candidate_id: str
    project_id: str | None
    filtered: bool
    created_project: bool = False
    created_source: bool = False
    deduplicated_by: str | None = None


def normalize_repository_url(url: str) -> str:
    """GitHub URL 归一化：去掉 query/fragment/`.git`/尾斜线，并忽略大小写。"""

    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if host not in {"github.com", "www.github.com"}:
        raise ValueError(f"Unsupported repository host: {host or 'missing'}")
    path = parts.path.rstrip("/")
    if path.lower().endswith(".git"):
        path = path[:-4]
    segments = [segment for segment in path.split("/") if segment]
    if len(segments) != 2:
        raise ValueError("GitHub repository URL must contain owner and repository")
    normalized_path = "/" + "/".join(segment.lower() for segment in segments)
    return urlunsplit(("https", "github.com", normalized_path, "", ""))


async def _upsert_candidate_record(
    session: AsyncSession,
    *,
    owner_id: str,
    candidate: Candidate,
    canonical_url: str,
    decision: FilterDecision,
) -> DiscoveryCandidate:
    record = await session.scalar(
        select(DiscoveryCandidate).where(
            DiscoveryCandidate.owner_id == owner_id,
            DiscoveryCandidate.source == candidate.source,
            DiscoveryCandidate.source_external_id == candidate.source_external_id,
        )
    )
    if record is None:
        record = DiscoveryCandidate(
            owner_id=owner_id,
            source=candidate.source,
            source_external_id=candidate.source_external_id,
            canonical_url=canonical_url,
            title=candidate.title,
            description=candidate.description,
            author=candidate.author,
            published_at=candidate.published_at,
            discovered_at=candidate.discovered_at,
            status=CandidateStatus.DISCOVERED,
            raw_metadata=candidate.raw_metadata,
        )
        session.add(record)
    else:
        record.canonical_url = canonical_url
        record.title = candidate.title
        record.description = candidate.description
        record.author = candidate.author
        record.published_at = candidate.published_at
        record.discovered_at = candidate.discovered_at
        record.raw_metadata = candidate.raw_metadata

    record.filter_reasons = [reason.value for reason in decision.reasons]
    record.filter_version = decision.version
    record.filter_detail = decision.detail
    record.status = CandidateStatus.ACCEPTED if decision.accepted else CandidateStatus.FILTERED
    await session.flush()
    return record


def _update_project(project: Project, candidate: Candidate, canonical_url: str) -> None:
    project.canonical_url = canonical_url
    project.title = candidate.title
    project.description = candidate.description
    project.primary_language = candidate.primary_language
    project.license_spdx = candidate.license_spdx
    project.topics = list(candidate.topics)
    project.repository_created_at = candidate.repository_created_at
    project.repository_updated_at = candidate.repository_updated_at
    project.last_commit_at = candidate.last_commit_at
    project.latest_release = candidate.latest_release


async def persist_candidate(
    session: AsyncSession,
    *,
    owner_id: str,
    candidate: Candidate,
    decision: FilterDecision,
    captured_at: datetime | None = None,
    collection_job_id: str | None = None,
) -> PersistenceResult:
    canonical_url = normalize_repository_url(candidate.canonical_url)
    candidate_record = await _upsert_candidate_record(
        session,
        owner_id=owner_id,
        candidate=candidate,
        canonical_url=canonical_url,
        decision=decision,
    )

    if not decision.accepted:
        await session.commit()
        return PersistenceResult(
            candidate_id=candidate_record.id,
            project_id=candidate_record.project_id,
            filtered=True,
        )

    source = await session.scalar(
        select(ProjectSource).where(
            ProjectSource.owner_id == owner_id,
            ProjectSource.source == candidate.source,
            ProjectSource.source_external_id == candidate.source_external_id,
        )
    )
    project: Project | None = None
    created_source = False
    created_project = False
    deduplicated_by: str | None = None

    if source is not None:
        project = await session.get(Project, source.project_id)
        deduplicated_by = "source_external_id"

    if project is None:
        project = await session.scalar(
            select(Project).where(
                Project.owner_id == owner_id,
                Project.canonical_url == canonical_url,
            )
        )
        if project is not None:
            deduplicated_by = "canonical_url"

    if project is None:
        project = Project(
            owner_id=owner_id,
            canonical_url=canonical_url,
            title=candidate.title,
            description=candidate.description,
            status=ProjectStatus.NEW,
        )
        session.add(project)
        await session.flush()
        created_project = True

    _update_project(project, candidate, canonical_url)

    seen_at = captured_at or candidate.discovered_at or datetime.now(timezone.utc)
    if source is None:
        source = ProjectSource(
            owner_id=owner_id,
            project_id=project.id,
            source=candidate.source,
            source_external_id=candidate.source_external_id,
            source_url=candidate.canonical_url,
            author=candidate.author,
            published_at=candidate.published_at,
            discovered_at=candidate.discovered_at,
            last_seen_at=seen_at,
            mention_count=1,
            raw_metadata=candidate.raw_metadata,
        )
        session.add(source)
        created_source = True
    else:
        source.source_url = candidate.canonical_url
        source.author = candidate.author
        source.published_at = candidate.published_at
        source.last_seen_at = seen_at
        source.raw_metadata = candidate.raw_metadata

    await session.flush()

    mentions_count = await session.scalar(
        select(func.coalesce(func.sum(ProjectSource.mention_count), 0)).where(
            ProjectSource.project_id == project.id
        )
    )
    sources_count = await session.scalar(
        select(func.count(ProjectSource.id)).where(ProjectSource.project_id == project.id)
    )
    snapshot: ProjectMetricSnapshot | None = None
    if collection_job_id is not None:
        snapshot = await session.scalar(
            select(ProjectMetricSnapshot).where(
                ProjectMetricSnapshot.project_id == project.id,
                ProjectMetricSnapshot.collection_job_id == collection_job_id,
            )
        )
    if snapshot is None:
        snapshot = ProjectMetricSnapshot(
            project_id=project.id,
            collection_job_id=collection_job_id,
            captured_at=seen_at,
        )
        session.add(snapshot)
    # 同一 Job 重试时更新同一快照；新 Job 仍会生成新快照。
    snapshot.captured_at = seen_at
    snapshot.stars = candidate.stars
    snapshot.forks = candidate.forks
    snapshot.open_issues = candidate.open_issues
    snapshot.mentions_count = int(mentions_count or 0)
    snapshot.sources_count = int(sources_count or 0)
    snapshot.raw_metrics = {"watchers": candidate.watchers}

    candidate_record.project_id = project.id
    candidate_record.status = CandidateStatus.PERSISTED
    if deduplicated_by:
        candidate_record.filter_reasons = list(
            dict.fromkeys(
                [*candidate_record.filter_reasons, FilterReason.FILTERED_DUPLICATE.value]
            )
        )
        candidate_record.filter_detail = {
            **candidate_record.filter_detail,
            "deduplicated_by": deduplicated_by,
        }
    await session.commit()

    return PersistenceResult(
        candidate_id=candidate_record.id,
        project_id=project.id,
        filtered=False,
        created_project=created_project,
        created_source=created_source,
        deduplicated_by=deduplicated_by,
    )
