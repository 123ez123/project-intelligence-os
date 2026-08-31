from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Project
from app.discovery.filters import FilterPolicy, evaluate_candidate
from app.discovery.github import GitHubSearchResult, repository_to_candidate
from app.discovery.persistence import persist_candidate
from app.discovery.candidates import Candidate


class GitHubDiscoveryProvider(Protocol):
    async def search_repositories(
        self, query: str, *, per_page: int = 30, page: int = 1
    ) -> GitHubSearchResult: ...

    async def get_latest_release(self, full_name: str) -> dict[str, Any] | None: ...


@dataclass(frozen=True)
class DiscoverySummary:
    source: str
    query: str
    discovered_count: int
    filtered_count: int
    persisted_count: int
    projects_created: int
    sources_created: int
    deduplicated_count: int
    filter_reason_counts: dict[str, int]
    provider_total_count: int
    provider_incomplete_results: bool
    provider_rate_limit_remaining: int | None
    provider_rate_limit_reset_at: datetime | None

    def to_dict(self) -> dict[str, Any]:
        """转换为数据库 JSON 可安全保存的结果。"""

        return {
            "source": self.source,
            "query": self.query,
            "discovered_count": self.discovered_count,
            "filtered_count": self.filtered_count,
            "persisted_count": self.persisted_count,
            "projects_created": self.projects_created,
            "sources_created": self.sources_created,
            "deduplicated_count": self.deduplicated_count,
            "filter_reason_counts": self.filter_reason_counts,
            "provider_total_count": self.provider_total_count,
            "provider_incomplete_results": self.provider_incomplete_results,
            "provider_rate_limit_remaining": self.provider_rate_limit_remaining,
            "provider_rate_limit_reset_at": (
                self.provider_rate_limit_reset_at.isoformat()
                if self.provider_rate_limit_reset_at is not None
                else None
            ),
        }


async def discover_github_repositories(
    session: AsyncSession,
    *,
    owner_id: str,
    provider: GitHubDiscoveryProvider,
    query: str,
    max_results: int,
    collection_job_id: str,
    filter_policy: FilterPolicy | None = None,
    captured_at: datetime | None = None,
) -> DiscoverySummary:
    """执行一页 GitHub 发现，并把每条候选的结论和依据保存下来。"""

    current = captured_at or datetime.now(timezone.utc)
    search_result = await provider.search_repositories(query, per_page=max_results, page=1)
    reason_counts: Counter[str] = Counter()
    filtered_count = 0
    persisted_count = 0
    projects_created = 0
    sources_created = 0
    deduplicated_count = 0
    accepted_candidates = []

    # 先保存整页候选，避免后续 Release 限流时丢失已获取的搜索结果。
    for repository in search_result.repositories:
        candidate = repository_to_candidate(repository, discovered_at=current)
        decision = evaluate_candidate(candidate, policy=filter_policy, now=current)
        reason_counts.update(reason.value for reason in decision.reasons)

        result = await persist_candidate(
            session,
            owner_id=owner_id,
            candidate=candidate,
            decision=decision,
            captured_at=current,
            collection_job_id=collection_job_id,
        )
        if result.filtered:
            filtered_count += 1
            continue

        persisted_count += 1
        projects_created += int(result.created_project)
        sources_created += int(result.created_source)
        deduplicated_count += int(result.deduplicated_by is not None)
        if result.project_id is not None:
            accepted_candidates.append((repository.full_name, result.project_id))

    # GitHub 官方建议串行请求。只对通过规则的项目补充 Release，不浪费限额。
    for full_name, project_id in accepted_candidates:
        latest_release = await provider.get_latest_release(full_name)
        if latest_release is None:
            continue
        project = await session.get(Project, project_id)
        if project is not None:
            project.latest_release = latest_release
            await session.commit()

    return DiscoverySummary(
        source="github",
        query=query,
        discovered_count=len(search_result.repositories),
        filtered_count=filtered_count,
        persisted_count=persisted_count,
        projects_created=projects_created,
        sources_created=sources_created,
        deduplicated_count=deduplicated_count,
        filter_reason_counts=dict(sorted(reason_counts.items())),
        provider_total_count=search_result.total_count,
        provider_incomplete_results=search_result.incomplete_results,
        provider_rate_limit_remaining=search_result.rate_limit_remaining,
        provider_rate_limit_reset_at=search_result.rate_limit_reset_at,
    )


async def discover_source_candidates(
    session: AsyncSession,
    *,
    owner_id: str,
    source: str,
    candidates: list[Candidate],
    collection_job_id: str,
    filter_policy: FilterPolicy | None = None,
    captured_at: datetime | None = None,
) -> DiscoverySummary:
    """保存非 GitHub 来源；与 GitHub 共用规则、Project 和去重合同。"""

    current = captured_at or datetime.now(timezone.utc)
    reason_counts: Counter[str] = Counter()
    filtered_count = persisted_count = projects_created = sources_created = 0
    deduplicated_count = 0
    for candidate in candidates:
        decision = evaluate_candidate(candidate, policy=filter_policy, now=current)
        reason_counts.update(reason.value for reason in decision.reasons)
        result = await persist_candidate(
            session,
            owner_id=owner_id,
            candidate=candidate,
            decision=decision,
            captured_at=current,
            collection_job_id=collection_job_id,
        )
        if result.filtered:
            filtered_count += 1
            continue
        persisted_count += 1
        projects_created += int(result.created_project)
        sources_created += int(result.created_source)
        deduplicated_count += int(result.deduplicated_by is not None)

    return DiscoverySummary(
        source=source,
        query=source,
        discovered_count=len(candidates),
        filtered_count=filtered_count,
        persisted_count=persisted_count,
        projects_created=projects_created,
        sources_created=sources_created,
        deduplicated_count=deduplicated_count,
        filter_reason_counts=dict(sorted(reason_counts.items())),
        provider_total_count=len(candidates),
        provider_incomplete_results=False,
        provider_rate_limit_remaining=None,
        provider_rate_limit_reset_at=None,
    )
