from datetime import datetime, timezone
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.content.service import queue_content_draft
from app.content.queries import load_content_workspace
from app.content.worker import process_content_jobs
from app.core.config import Settings
from app.core.enums import (
    ContentChannel,
    ContentQualityStatus,
    ClaimVerificationStatus,
    EvidenceType,
    JobStatus,
    JobType,
    SecurityDecision,
    TestConfidence as ConfidenceGrade,
    TestLevel as Level,
)
from app.db.models import (
    ClaimVerification,
    ContentDraft,
    Project,
    ResearchEvidence,
    ResearchReport,
    TestRun as DbTestRun,
    User,
)
from app.jobs.service import create_job
from app.persona.service import initialize_workspace
from app.providers.interfaces import LLMRequest, LLMResponse, ProviderUsageResult


class FakeContentProvider:
    def __init__(self, *, unsafe_initial: bool = True) -> None:
        self.unsafe_initial = unsafe_initial
        self.calls: list[str] = []
        self.client_request_ids: list[str | None] = []
        self.inputs: list[dict] = []
        self.reasoning_efforts: list[str | None] = []

    async def request(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request.prompt_version)
        self.client_request_ids.append(request.client_request_id)
        self.inputs.append(request.input_data)
        self.reasoning_efforts.append(request.reasoning_effort)
        evidence_key = next(iter(request.input_data["evidence_catalog"]))
        if request.prompt_version == "content-quality-v1":
            output = {"passed": True, "issues": [], "revision_instructions": []}
        else:
            unsafe = self.unsafe_initial and request.prompt_version == "content-generation-v1"
            output = {
                "title": "一个项目判断",
                "body": "我实测了这个项目。" if unsafe else "我做了 L1 静态核验，运行效果仍待验证。",
                "claims": [{"statement": "这是一个有官方证据的项目。", "evidence_key": evidence_key}],
                "evidence_keys_used": [evidence_key],
            }
        return LLMResponse(
            output_data=output,
            usage=ProviderUsageResult(
                provider="fake",
                model="fake-content",
                input_tokens=10,
                output_tokens=10,
                estimated_cost_cny=Decimal("0.1"),
            ),
        )

    def normalize_error(self, error: Exception) -> str:
        return str(error)


async def content_fixture(session, owner):
    project = Project(
        owner_id=owner.id,
        canonical_url="https://github.com/example/content",
        title="example/content",
        topics=["AI 工具"],
    )
    session.add(project)
    await session.flush()
    research_job = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id="content-research",
            dedupe_key="content-research",
            owner_id=owner.id,
        )
    ).job
    report = ResearchReport(
        project_id=project.id,
        job_id=research_job.id,
        prompt_version="research-v1",
        provider="fake",
        model="fake",
        executive_summary="这是一个测试项目。",
        test_recommendation="先静态核验。",
        report={"analysis": {"what_it_is": "测试项目"}},
    )
    session.add(report)
    await session.flush()
    session.add(
        ResearchEvidence(
            report_id=report.id,
            evidence_type=EvidenceType.OFFICIAL_CLAIM,
            statement="官方仓库存在。",
            source_key="repo",
            source_title="GitHub",
            source_url=project.canonical_url,
        )
    )
    test_job = (
        await create_job(
            session,
            job_type=JobType.TEST,
            request_id="content-test",
            dedupe_key="content-test",
            owner_id=owner.id,
        )
    ).job
    run = DbTestRun(
        owner_id=owner.id,
        project_id=project.id,
        job_id=test_job.id,
        test_level=Level.L1,
        status=JobStatus.SUCCEEDED,
        confidence=ConfidenceGrade.C,
        security_decision=SecurityDecision.ELIGIBLE_FOR_L2,
        policy_version="security-policy-v1",
        conclusion="只完成静态核验。",
        completed_at=datetime.now(timezone.utc),
    )
    session.add(run)
    await initialize_workspace(session, owner_id=owner.id)
    await session.commit()
    return project


@pytest.mark.asyncio
async def test_content_pipeline_revises_fabricated_l1_test_wording_only_once(session, owner):
    project = await content_fixture(session, owner)
    settings = Settings(
        _env_file=None,
        database_url="sqlite+aiosqlite://",
        content_request_reserve_cny=1,
        daily_ai_budget_cny=10,
    )
    creation = await queue_content_draft(
        session,
        owner_id=owner.id,
        project_id=project.id,
        channel=ContentChannel.XIAOHONGSHU,
        requested_by="TEST",
        settings=settings,
    )
    repeated = await queue_content_draft(
        session,
        owner_id=owner.id,
        project_id=project.id,
        channel=ContentChannel.XIAOHONGSHU,
        requested_by="TEST",
        settings=settings,
    )
    provider = FakeContentProvider(unsafe_initial=True)
    summary = await process_content_jobs(session, settings=settings, provider=provider)
    draft = await session.scalar(select(ContentDraft).where(ContentDraft.job_id == creation.job.id))

    assert repeated.created is False
    assert len(creation.job.request_id) <= 200
    assert len(creation.job.dedupe_key) <= 200
    assert summary.succeeded == 1
    assert draft is not None and draft.revision_count == 1
    assert draft.quality_status == ContentQualityStatus.PASSED
    assert "我实测" in draft.original_body
    assert "我实测" not in draft.body
    assert draft.test_level == Level.L1 and draft.test_confidence == ConfidenceGrade.C
    assert provider.calls == [
        "content-generation-v1",
        "content-quality-v1",
        "content-revision-v1",
        "content-quality-v1",
    ]
    assert len(set(provider.client_request_ids)) == 4
    assert all(item and creation.job.id in item for item in provider.client_request_ids)
    assert provider.reasoning_efforts == ["none"] * 4


@pytest.mark.asyncio
async def test_content_queries_do_not_pin_another_owners_report_or_test_run(session, owner):
    project = await content_fixture(session, owner)
    owner_run = await session.scalar(
        select(DbTestRun).where(DbTestRun.project_id == project.id, DbTestRun.owner_id == owner.id)
    )
    owner_report = await session.scalar(
        select(ResearchReport).where(ResearchReport.project_id == project.id)
    )
    assert owner_run is not None and owner_report is not None

    other = User(email="content-other@example.com", display_name="Other Owner")
    session.add(other)
    await session.commit()
    await session.refresh(other)
    other_research_job = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id="content-other-research",
            dedupe_key="content-other-research",
            owner_id=other.id,
        )
    ).job
    other_test_job = (
        await create_job(
            session,
            job_type=JobType.TEST,
            request_id="content-other-test",
            dedupe_key="content-other-test",
            owner_id=other.id,
        )
    ).job
    newer = datetime.now(timezone.utc) + timedelta(seconds=1)
    session.add(
        ResearchReport(
            project_id=project.id,
            job_id=other_research_job.id,
            prompt_version="research-other",
            provider="other",
            model="other",
            executive_summary="不应进入当前 owner 的内容输入。",
            test_recommendation="不应进入当前 owner 的内容输入。",
            report={"analysis": {"owner": "other"}},
            created_at=newer,
        )
    )
    other_run = DbTestRun(
        owner_id=other.id,
        project_id=project.id,
        job_id=other_test_job.id,
        test_level=Level.L2,
        status=JobStatus.SUCCEEDED,
        confidence=ConfidenceGrade.A,
        security_decision=SecurityDecision.ELIGIBLE_FOR_L2,
        policy_version="security-policy-other",
        conclusion="不应进入当前 owner 的内容输入。",
        completed_at=newer,
    )
    session.add(other_run)
    await session.commit()

    snapshot = await load_content_workspace(session, owner_id=owner.id)
    assert snapshot.projects[0].test_run.id == owner_run.id

    settings = Settings(
        _env_file=None,
        database_url="sqlite+aiosqlite://",
        content_request_reserve_cny=1,
        daily_ai_budget_cny=10,
    )
    creation = await queue_content_draft(
        session,
        owner_id=owner.id,
        project_id=project.id,
        channel=ContentChannel.X,
        requested_by="TEST",
        settings=settings,
    )
    assert creation.job.payload["test_run_id"] == owner_run.id
    assert creation.job.payload["research_report_id"] == owner_report.id


@pytest.mark.asyncio
async def test_content_pipeline_keeps_clean_draft_without_self_rewrite_loop(session, owner):
    project = await content_fixture(session, owner)
    settings = Settings(
        _env_file=None,
        database_url="sqlite+aiosqlite://",
        content_request_reserve_cny=1,
        daily_ai_budget_cny=10,
    )
    creation = await queue_content_draft(
        session,
        owner_id=owner.id,
        project_id=project.id,
        channel=ContentChannel.X,
        requested_by="TEST",
        settings=settings,
    )
    provider = FakeContentProvider(unsafe_initial=False)
    await process_content_jobs(session, settings=settings, provider=provider)
    draft = await session.scalar(select(ContentDraft).where(ContentDraft.job_id == creation.job.id))

    assert draft is not None and draft.revision_count == 0
    assert provider.calls == ["content-generation-v1", "content-quality-v1"]


@pytest.mark.asyncio
async def test_unverified_claim_is_a_boundary_not_citable_evidence(session, owner):
    project = await content_fixture(session, owner)
    run = await session.scalar(select(DbTestRun).where(DbTestRun.project_id == project.id))
    session.add_all([
        ClaimVerification(
            test_run_id=run.id,
            claim_key="verified",
            claim="仓库存在",
            status=ClaimVerificationStatus.VERIFIED,
            result="已由静态证据核验",
        ),
        ClaimVerification(
            test_run_id=run.id,
            claim_key="not-tested",
            claim="运行效果很好",
            status=ClaimVerificationStatus.NOT_TESTED,
            result="没有运行证据",
        ),
    ])
    await session.commit()
    settings = Settings(
        _env_file=None,
        database_url="sqlite+aiosqlite://",
        content_request_reserve_cny=1,
        daily_ai_budget_cny=10,
    )
    await queue_content_draft(
        session,
        owner_id=owner.id,
        project_id=project.id,
        channel=ContentChannel.X,
        requested_by="TEST",
        settings=settings,
    )
    provider = FakeContentProvider(unsafe_initial=False)

    await process_content_jobs(session, settings=settings, provider=provider)

    generation_input = provider.inputs[0]
    citable_claims = list(generation_input["evidence_catalog"].values())
    assert any(item.get("status") == "VERIFIED" for item in citable_claims)
    assert not any(item.get("status") == "NOT_TESTED" for item in citable_claims)
    assert generation_input["claim_boundaries"][0]["status"] == "NOT_TESTED"
    assert generation_input["test"]["research_test_version_alignment"] == "UNVERIFIED"
