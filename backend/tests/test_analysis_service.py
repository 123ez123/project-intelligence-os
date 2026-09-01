from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.analysis.runner import execute_paid_analysis_job
from app.analysis.service import research_project, screen_project
from app.core.enums import EvidenceType, JobStatus, JobType, ScreeningDecision, SourceType
from app.db.models import (
    Project,
    ProjectMetricSnapshot,
    ProjectScreening,
    ProjectSource,
    ProviderUsage,
    ResearchEvidence,
    ResearchReport,
)
from app.jobs.service import create_job
from app.providers.interfaces import LLMResponse, ProviderUsageResult


NOW = datetime(2026, 8, 31, tzinfo=timezone.utc)


class FakeLLM:
    def __init__(self, output: dict) -> None:
        self.output = output
        self.requests = []

    async def request(self, request):
        self.requests.append(request)
        return LLMResponse(
            output_data=self.output,
            usage=ProviderUsageResult(
                provider="fake",
                model="fake-model",
                input_tokens=100,
                output_tokens=50,
                estimated_cost_cny=Decimal("0.20"),
            ),
        )

    def normalize_error(self, error: Exception) -> str:
        return str(error)


class FakeGitHubResearch:
    async def get_readme(self, full_name: str, *, max_characters: int = 24000):
        assert full_name == "example/repo"
        return {
            "url": "https://github.com/example/repo#readme",
            "content": "Official install: uv run app",
        }

    async def list_open_issues(self, full_name: str, *, max_items: int = 5):
        assert full_name == "example/repo"
        return [
            {
                "number": 7,
                "title": "GPU memory problem",
                "url": "https://github.com/example/repo/issues/7",
                "body": "A user reports high GPU memory use.",
                "comments": 3,
            }
        ]


async def project_record(session, owner) -> Project:
    project = Project(
        owner_id=owner.id,
        canonical_url="https://github.com/example/repo",
        title="example/repo",
        description="AI animation workflow",
        primary_language="Python",
        license_spdx="MIT",
        topics=["ai", "animation"],
        repository_created_at=NOW,
        repository_updated_at=NOW,
        last_commit_at=NOW,
    )
    session.add(project)
    await session.flush()
    session.add(
        ProjectSource(
            owner_id=owner.id,
            project_id=project.id,
            source=SourceType.GITHUB,
            source_external_id="123",
            source_url=project.canonical_url,
            author="example",
            discovered_at=NOW,
            last_seen_at=NOW,
            raw_metadata={"full_name": "example/repo", "stargazers_count": 42},
        )
    )
    session.add(
        ProjectMetricSnapshot(
            project_id=project.id,
            captured_at=NOW,
            stars=42,
            forks=5,
            open_issues=3,
            mentions_count=1,
            sources_count=1,
            raw_metrics={},
        )
    )
    await session.commit()
    return project


def screening_output() -> dict:
    return {
        "is_relevant": True,
        "categories": ["AI 动画", "自动化"],
        "novelty_score": 76,
        "practicality_score": 82,
        "trend_score": 70,
        "personal_relevance_score": 91,
        "content_potential_score": 80,
        "test_worthiness_score": 88,
        "decision": "RESEARCH",
        "reason": "与 AI 动画工作流高度相关，且有明确的可用项目。",
    }


def research_output() -> dict:
    return {
        "executive_summary": "该项目是 AI 动画工作流工具，值得进行隔离测试。",
        "what_it_is": "官方仓库将其描述为 AI 动画工作流。",
        "problem_solved": "试图缩短动画生产流程。",
        "why_now": "仅从现有材料无法确认市场时点。",
        "genuine_novelty": "尚无足够证据证明其独特性。",
        "architecture": "README 提供了命令入口，其余架构尚无足够证据。",
        "maturity": "Issue 显示仍有资源占用问题，成熟度需测试。",
        "install_and_use": "官方 README 给出 uv run app；未实际执行。",
        "deployment_and_hardware": "用户 Issue 提及 GPU 内存问题，具体需求不确定。",
        "pricing_and_license": "仓库元数据标记 MIT，商业条款仍需核对原文。",
        "risks": ["GPU 资源需求不明"],
        "alternatives": ["尚无外部证据支持竞品比较"],
        "test_recommendation": "在隔离环境用最小样例测试安装与 GPU 占用。",
        "personal_relevance": "与 AI 动画和自动化偏好相关。",
        "evidence": [
            {
                "evidence_type": "OFFICIAL_CLAIM",
                "statement": "README 给出 uv run app 命令。",
                "source_key": "github_readme",
            },
            {
                "evidence_type": "EXTERNAL_EVIDENCE",
                "statement": "Issue #7 有用户报告 GPU 内存问题。",
                "source_key": "github_issue_7",
            },
            {
                "evidence_type": "SYSTEM_INFERENCE",
                "statement": "需要隔离测试才能确认成熟度。",
                "source_key": None,
            },
        ],
    }


@pytest.mark.asyncio
async def test_screening_job_persists_strict_scores_usage_and_cost(session, owner):
    project = await project_record(session, owner)
    job = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id="screening-request",
            dedupe_key="screening:example:2026-08-31",
            owner_id=owner.id,
        )
    ).job
    provider = FakeLLM(screening_output())

    async def analyze():
        return await screen_project(
            session,
            owner_id=owner.id,
            project_id=project.id,
            job_id=job.id,
            provider=provider,
            timeout_seconds=5,
            max_retries=0,
        )

    finished = await execute_paid_analysis_job(
        session,
        job=job,
        analysis_call=analyze,
        reserved_cny=Decimal("0.25"),
        daily_limit_cny=Decimal("10"),
        lease_seconds=60,
    )

    screening = await session.scalar(select(ProjectScreening))
    assert finished.status == JobStatus.SUCCEEDED
    assert finished.actual_cost_cny == Decimal("0.20")
    assert screening is not None
    assert screening.decision == ScreeningDecision.RESEARCH
    assert screening.personal_relevance_score == 91
    assert await session.scalar(select(func.count(ProviderUsage.id))) == 1
    assert provider.requests[0].output_schema_name == "initial_screening"
    assert provider.requests[0].reasoning_effort == "none"


@pytest.mark.asyncio
async def test_invalid_screening_rolls_back_partial_result_and_fails_safely(session, owner):
    project = await project_record(session, owner)
    job = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id="invalid-screening-request",
            dedupe_key="screening:invalid",
            owner_id=owner.id,
        )
    ).job
    invalid = screening_output()
    invalid["personal_relevance_score"] = 101
    provider = FakeLLM(invalid)

    async def analyze():
        return await screen_project(
            session,
            owner_id=owner.id,
            project_id=project.id,
            job_id=job.id,
            provider=provider,
            timeout_seconds=5,
            max_retries=0,
        )

    finished = await execute_paid_analysis_job(
        session,
        job=job,
        analysis_call=analyze,
        reserved_cny=Decimal("0.25"),
        daily_limit_cny=Decimal("10"),
        lease_seconds=60,
    )

    assert finished.status == JobStatus.FAILED
    assert finished.error_code == "LLM_MALFORMED_RESPONSE"
    assert await session.scalar(select(func.count(ProjectScreening.id))) == 0
    # Provider 已经返回并消耗 token，失败也必须记账。
    assert await session.scalar(select(func.count(ProviderUsage.id))) == 1


@pytest.mark.asyncio
async def test_research_persists_separated_evidence_and_never_test_evidence(session, owner):
    project = await project_record(session, owner)
    job = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id="research-request",
            dedupe_key="research:example:2026-08-31",
            owner_id=owner.id,
        )
    ).job
    provider = FakeLLM(research_output())

    async def analyze():
        return await research_project(
            session,
            owner_id=owner.id,
            project_id=project.id,
            job_id=job.id,
            llm_provider=provider,
            github_provider=FakeGitHubResearch(),
            timeout_seconds=5,
            max_retries=0,
        )

    finished = await execute_paid_analysis_job(
        session,
        job=job,
        analysis_call=analyze,
        reserved_cny=Decimal("1.50"),
        daily_limit_cny=Decimal("10"),
        lease_seconds=60,
    )

    report = await session.scalar(select(ResearchReport))
    evidence = list(await session.scalars(select(ResearchEvidence)))
    assert finished.status == JobStatus.SUCCEEDED
    assert report is not None
    assert len(evidence) == 3
    assert {item.evidence_type for item in evidence} == {
        EvidenceType.OFFICIAL_CLAIM,
        EvidenceType.EXTERNAL_EVIDENCE,
        EvidenceType.SYSTEM_INFERENCE,
    }
    assert all(item.evidence_type != EvidenceType.TEST_EVIDENCE for item in evidence)
    assert evidence[0].source_url == "https://github.com/example/repo#readme"
    assert provider.requests[0].reasoning_effort == "none"


@pytest.mark.asyncio
async def test_research_rejects_crossed_source_boundary(session, owner):
    project = await project_record(session, owner)
    job = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id="crossed-evidence-request",
            dedupe_key="research:crossed-evidence",
            owner_id=owner.id,
        )
    ).job
    invalid = research_output()
    invalid["evidence"][0]["evidence_type"] = "EXTERNAL_EVIDENCE"
    provider = FakeLLM(invalid)

    async def analyze():
        return await research_project(
            session,
            owner_id=owner.id,
            project_id=project.id,
            job_id=job.id,
            llm_provider=provider,
            github_provider=FakeGitHubResearch(),
            timeout_seconds=5,
            max_retries=0,
        )

    finished = await execute_paid_analysis_job(
        session,
        job=job,
        analysis_call=analyze,
        reserved_cny=Decimal("1.50"),
        daily_limit_cny=Decimal("10"),
        lease_seconds=60,
    )

    assert finished.status == JobStatus.FAILED
    assert finished.error_code == "LLM_MALFORMED_RESPONSE"
    assert await session.scalar(select(func.count(ResearchReport.id))) == 0
