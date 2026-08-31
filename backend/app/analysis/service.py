from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import EvidenceType, ScreeningDecision, SourceType
from app.db.models import (
    Project,
    ProjectMetricSnapshot,
    ProjectScreening,
    ProjectSource,
    ProviderUsage,
    ResearchEvidence,
    ResearchReport,
)
from app.prompts.initial_screening import (
    PROMPT_VERSION as SCREENING_PROMPT_VERSION,
    InitialScreeningOutput,
    build_request as build_screening_request,
)
from app.prompts.research import (
    PROMPT_VERSION as RESEARCH_PROMPT_VERSION,
    ResearchEvidenceType,
    ResearchOutput,
    build_request as build_research_request,
)
from app.providers.interfaces import LLMProvider, ProviderUsageResult


DISCOVERY_PROFILE = {
    "primary": [
        "AI 视频",
        "AI 动画",
        "AI 影视制作",
        "3D",
        "Blender",
        "Agent",
        "Coding Agent",
        "Codex",
        "MCP",
        "自动化",
        "AI 创作工作流",
    ],
    "secondary": ["新型互联网产品", "开发工具", "效率工具", "AI 产品", "商业价值", "实用新模型"],
    "low_priority": ["纯论文", "纯 Benchmark", "无真实用途的概念 Demo"],
    "preferences": [
        "实际可用 > 概念炫技",
        "改善真实生产效率 > Demo 好看",
        "明确应用场景 > 声称什么都能做",
        "能快速验证 > 部署异常复杂",
    ],
}


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


class AnalysisOutputError(ValueError):
    def __init__(self, message: str, *, usage: ProviderUsageResult | None = None) -> None:
        super().__init__(message)
        self.usage = usage


class GitHubResearchProvider(Protocol):
    async def get_readme(self, full_name: str, *, max_characters: int = 24000) -> dict[str, str] | None: ...

    async def list_open_issues(
        self, full_name: str, *, max_items: int = 5
    ) -> list[dict[str, Any]]: ...


@dataclass(frozen=True)
class AnalysisResult:
    record_id: str
    project_id: str
    usage: ProviderUsageResult
    summary: dict[str, Any]


async def _owned_project(session: AsyncSession, owner_id: str, project_id: str) -> Project:
    project = await session.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise ValueError("Project does not exist for this owner")
    return project


async def _latest_metric(
    session: AsyncSession, project_id: str
) -> ProjectMetricSnapshot | None:
    return await session.scalar(
        select(ProjectMetricSnapshot)
        .where(ProjectMetricSnapshot.project_id == project_id)
        .order_by(ProjectMetricSnapshot.captured_at.desc())
        .limit(1)
    )


def _usage_record(
    *,
    owner_id: str,
    job_id: str,
    usage: ProviderUsageResult,
    reference_type: str,
) -> ProviderUsage:
    return ProviderUsage(
        user_id=owner_id,
        provider=usage.provider,
        model=usage.model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        request_count=usage.request_count,
        estimated_cost_cny=usage.estimated_cost_cny,
        actual_cost_cny=usage.actual_cost_cny,
        reference_type=reference_type,
        reference_id=job_id,
    )


async def screen_project(
    session: AsyncSession,
    *,
    owner_id: str,
    project_id: str,
    job_id: str,
    provider: LLMProvider,
    timeout_seconds: int,
    max_retries: int,
) -> AnalysisResult:
    project = await _owned_project(session, owner_id, project_id)
    metric = await _latest_metric(session, project_id)
    input_data = {
        "discovery_profile": DISCOVERY_PROFILE,
        "project": {
            "title": project.title,
            "description": project.description,
            "canonical_url": project.canonical_url,
            "language": project.primary_language,
            "license": project.license_spdx,
            "topics": project.topics,
            "repository_created_at": _iso(project.repository_created_at),
            "repository_updated_at": _iso(project.repository_updated_at),
            "last_commit_at": _iso(project.last_commit_at),
            "latest_release": project.latest_release,
        },
        "latest_metrics": {
            "stars": metric.stars if metric else None,
            "forks": metric.forks if metric else None,
            "open_issues": metric.open_issues if metric else None,
            "mentions_count": metric.mentions_count if metric else 0,
            "sources_count": metric.sources_count if metric else 0,
        },
    }
    response = await provider.request(
        build_screening_request(
            input_data,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
    )
    try:
        output = InitialScreeningOutput.model_validate(response.output_data)
    except ValidationError as exc:
        raise AnalysisOutputError(
            "Initial screening output failed schema validation",
            usage=response.usage,
        ) from exc

    record = ProjectScreening(
        project_id=project.id,
        job_id=job_id,
        prompt_version=SCREENING_PROMPT_VERSION,
        provider=response.usage.provider,
        model=response.usage.model,
        is_relevant=output.is_relevant,
        categories=output.categories,
        novelty_score=output.novelty_score,
        practicality_score=output.practicality_score,
        trend_score=output.trend_score,
        personal_relevance_score=output.personal_relevance_score,
        content_potential_score=output.content_potential_score,
        test_worthiness_score=output.test_worthiness_score,
        decision=ScreeningDecision(output.decision),
        reason=output.reason,
        raw_output=output.model_dump(mode="json"),
    )
    session.add(record)
    session.add(
        _usage_record(
            owner_id=owner_id,
            job_id=job_id,
            usage=response.usage,
            reference_type="SCREENING",
        )
    )
    await session.flush()
    return AnalysisResult(
        record_id=record.id,
        project_id=project.id,
        usage=response.usage,
        summary={
            "screening_id": record.id,
            "project_id": project.id,
            "decision": record.decision.value,
            "personal_relevance_score": record.personal_relevance_score,
            "reason": record.reason,
        },
    )


async def research_project(
    session: AsyncSession,
    *,
    owner_id: str,
    project_id: str,
    job_id: str,
    llm_provider: LLMProvider,
    github_provider: GitHubResearchProvider,
    timeout_seconds: int,
    max_retries: int,
) -> AnalysisResult:
    project = await _owned_project(session, owner_id, project_id)
    source = await session.scalar(
        select(ProjectSource).where(
            ProjectSource.project_id == project.id,
            ProjectSource.source == SourceType.GITHUB,
        )
    )
    if source is None:
        raise ValueError("Phase 2 research currently requires a GitHub source")

    full_name = str(source.raw_metadata.get("full_name") or project.title)
    readme = await github_provider.get_readme(full_name)
    issues = await github_provider.list_open_issues(full_name, max_items=5)

    source_catalog: dict[str, dict[str, Any]] = {
        "github_repository": {
            "evidence_type": EvidenceType.OFFICIAL_CLAIM.value,
            "title": f"GitHub repository: {full_name}",
            "url": source.source_url,
            "content": source.raw_metadata,
        }
    }
    if project.latest_release:
        source_catalog["github_latest_release"] = {
            "evidence_type": EvidenceType.OFFICIAL_CLAIM.value,
            "title": f"Latest release: {project.latest_release.get('tag_name', 'unknown')}",
            "url": project.latest_release.get("html_url") or source.source_url,
            "content": project.latest_release,
        }
    if readme:
        source_catalog["github_readme"] = {
            "evidence_type": EvidenceType.OFFICIAL_CLAIM.value,
            "title": f"README: {full_name}",
            "url": readme["url"],
            "content": readme["content"],
        }
    for issue in issues:
        source_catalog[f"github_issue_{issue['number']}"] = {
            "evidence_type": EvidenceType.EXTERNAL_EVIDENCE.value,
            "title": f"Issue #{issue['number']}: {issue['title']}",
            "url": issue["url"],
            "content": {"body": issue["body"], "comments": issue["comments"]},
        }

    latest_screening = await session.scalar(
        select(ProjectScreening)
        .where(ProjectScreening.project_id == project.id)
        .order_by(ProjectScreening.created_at.desc())
        .limit(1)
    )
    input_data = {
        "discovery_profile": DISCOVERY_PROFILE,
        "project": {
            "title": project.title,
            "description": project.description,
            "canonical_url": project.canonical_url,
            "language": project.primary_language,
            "license": project.license_spdx,
            "topics": project.topics,
        },
        "initial_screening": latest_screening.raw_output if latest_screening else None,
        "source_catalog": source_catalog,
    }
    response = await llm_provider.request(
        build_research_request(
            input_data,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
    )
    try:
        output = ResearchOutput.model_validate(response.output_data)
    except ValidationError as exc:
        raise AnalysisOutputError(
            "Research output failed schema validation",
            usage=response.usage,
        ) from exc

    for item in output.evidence:
        if item.evidence_type == ResearchEvidenceType.SYSTEM_INFERENCE:
            continue
        source_item = source_catalog.get(str(item.source_key))
        if source_item is None or source_item["evidence_type"] != item.evidence_type.value:
            raise AnalysisOutputError(
                f"Research evidence references an invalid source boundary: {item.source_key}",
                usage=response.usage,
            )

    report_payload = output.model_dump(mode="json")
    record = ResearchReport(
        project_id=project.id,
        job_id=job_id,
        prompt_version=RESEARCH_PROMPT_VERSION,
        provider=response.usage.provider,
        model=response.usage.model,
        executive_summary=output.executive_summary,
        test_recommendation=output.test_recommendation,
        report={"analysis": report_payload, "source_catalog": source_catalog},
    )
    session.add(record)
    await session.flush()
    for item in output.evidence:
        source_item = source_catalog.get(str(item.source_key)) if item.source_key else None
        session.add(
            ResearchEvidence(
                report_id=record.id,
                evidence_type=EvidenceType(item.evidence_type.value),
                statement=item.statement,
                source_key=item.source_key,
                source_title=source_item["title"] if source_item else None,
                source_url=source_item["url"] if source_item else None,
            )
        )
    session.add(
        _usage_record(
            owner_id=owner_id,
            job_id=job_id,
            usage=response.usage,
            reference_type="RESEARCH",
        )
    )
    await session.flush()
    return AnalysisResult(
        record_id=record.id,
        project_id=project.id,
        usage=response.usage,
        summary={
            "research_report_id": record.id,
            "project_id": project.id,
            "executive_summary": record.executive_summary,
            "test_recommendation": record.test_recommendation,
            "evidence_count": len(output.evidence),
        },
    )
