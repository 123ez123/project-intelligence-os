from dataclasses import dataclass, replace
from decimal import Decimal
import hashlib
import re
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.service import AnalysisOutputError, AnalysisResult
from app.core.config import Settings
from app.core.enums import (
    ContentChannel,
    ContentDraftStatus,
    ContentQualityStatus,
    ClaimVerificationStatus,
    JobStatus,
    JobType,
    PersonaExampleType,
    TestConfidence,
    TestLevel,
)
from app.db.models import (
    ClaimVerification,
    ContentDraft,
    ContentRule,
    PersonaExample,
    PersonaProfile,
    Project,
    ProviderUsage,
    ResearchEvidence,
    ResearchReport,
    SystemJob,
    TestEvidence,
    TestRun,
    VoicePreference,
)
from app.jobs.service import JobCreationResult, create_job
from app.prompts.content import (
    GENERATION_PROMPT_VERSION,
    QUALITY_PROMPT_VERSION,
    REVISION_PROMPT_VERSION,
    ContentGenerationOutput,
    ContentQualityOutput,
    build_generation_request,
    build_quality_request,
    build_revision_request,
)
from app.providers.interfaces import LLMProvider, ProviderUsageResult
from app.providers.openai_responses import LLMProviderError
from app.content.learning import initialize_draft_versions


TEST_EXPERIENCE_PATTERN = re.compile(
    r"(我(?!们).{0,6}(?:实测|亲测|测试|试过|跑过|运行过|安装过|体验过|上手)|"
    r"实际(?:运行|测试|体验)|亲自(?:测试|运行|体验)|上手跑|跑了一遍|"
    r"\bI\s+(?:tested|tried|ran|installed|used)\b|\bhands[- ]on\b)",
    re.IGNORECASE,
)
POSITIVE_EXAMPLE_TYPES = {
    PersonaExampleType.SATISFIED,
    PersonaExampleType.USER_FINAL,
    PersonaExampleType.PERFORMING,
}


@dataclass(frozen=True)
class PinnedContentInput:
    project: Project
    report: ResearchReport
    test_run: TestRun
    profile: PersonaProfile


def _usage_sum(usages: list[ProviderUsageResult]) -> ProviderUsageResult:
    if not usages:
        return ProviderUsageResult(provider="unknown", model=None)
    return ProviderUsageResult(
        provider=usages[0].provider,
        model=usages[0].model,
        input_tokens=sum(item.input_tokens or 0 for item in usages),
        output_tokens=sum(item.output_tokens or 0 for item in usages),
        estimated_cost_cny=sum((item.estimated_cost_cny for item in usages), Decimal("0")),
        actual_cost_cny=(
            sum((item.actual_cost_cny or item.estimated_cost_cny for item in usages), Decimal("0"))
            if any(item.actual_cost_cny is not None for item in usages)
            else None
        ),
        request_count=sum(item.request_count for item in usages),
    )


async def _pinned_inputs(
    session: AsyncSession,
    *,
    owner_id: str,
    project_id: str,
    report_id: str | None = None,
    test_run_id: str | None = None,
    persona_version: int | None = None,
) -> PinnedContentInput:
    project = await session.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise ValueError("Project does not exist for this owner")
    # ResearchReport 没有直接的 owner_id，必须通过创建它的 Job 做 owner 约束。
    # 只按 project_id 查询会把异常跨 owner 关联的报告带入当前用户的内容输入。
    report_query = (
        select(ResearchReport)
        .join(SystemJob, SystemJob.id == ResearchReport.job_id)
        .where(
            ResearchReport.project_id == project.id,
            SystemJob.owner_id == owner_id,
        )
    )
    report = await session.scalar(
        (report_query.where(ResearchReport.id == report_id) if report_id else report_query)
        .order_by(ResearchReport.created_at.desc())
        .limit(1)
    )
    test_query = select(TestRun).where(
        TestRun.project_id == project.id,
        TestRun.owner_id == owner_id,
        TestRun.status == JobStatus.SUCCEEDED,
    )
    test_run = await session.scalar(
        (test_query.where(TestRun.id == test_run_id) if test_run_id else test_query)
        .order_by(TestRun.completed_at.desc(), TestRun.created_at.desc())
        .limit(1)
    )
    profile = await session.scalar(
        select(PersonaProfile).where(PersonaProfile.owner_id == owner_id)
    )
    if report is None:
        raise ValueError("内容生成前必须先有 Research Report。")
    if test_run is None:
        raise ValueError("内容生成前必须先有 Test Report。")
    if profile is None:
        raise ValueError("内容生成前必须先初始化 Persona。")
    if persona_version is not None and profile.version != persona_version:
        raise ValueError("Persona version changed after this content job was queued")
    return PinnedContentInput(project=project, report=report, test_run=test_run, profile=profile)


async def queue_content_draft(
    session: AsyncSession,
    *,
    owner_id: str,
    project_id: str,
    channel: ContentChannel,
    requested_by: str,
    settings: Settings,
) -> JobCreationResult:
    pinned = await _pinned_inputs(session, owner_id=owner_id, project_id=project_id)
    example_revision = await _example_revision(session, owner_id=owner_id)
    identity = (
        f"{project_id}:{channel.value}:{pinned.report.id}:{pinned.test_run.id}:"
        f"persona-v{pinned.profile.version}:examples-{example_revision}:"
        f"{GENERATION_PROMPT_VERSION}:{QUALITY_PROMPT_VERSION}:{REVISION_PROMPT_VERSION}"
    )
    # PostgreSQL 的 request_id / dedupe_key 上限为 200 字符；UUID 拼接会超过它。
    # 用固定摘要保留同一输入必定复用 Job 的幂等语义，完整可读身份仍在 payload 快照中。
    identity_digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    creation = await create_job(
        session,
        job_type=JobType.CONTENT,
        request_id=f"content:{identity_digest}",
        dedupe_key=f"content-draft:{identity_digest}",
        owner_id=owner_id,
        payload={
            "kind": "CONTENT_DRAFT",
            "project_id": project_id,
            "channel": channel.value,
            "research_report_id": pinned.report.id,
            "test_run_id": pinned.test_run.id,
            "persona_version": pinned.profile.version,
            "example_revision": example_revision,
            "requested_by": requested_by,
        },
        # 内容流水线可能包含多次付费请求。外部结果不明确时不自动重放，避免重复计费。
        max_retries=0,
        estimated_cost_cny=Decimal(str(settings.content_request_reserve_cny)),
    )
    return creation


def _test_allows_experience_wording(run: TestRun) -> bool:
    return (
        run.test_level == TestLevel.L2
        and run.confidence in {TestConfidence.A, TestConfidence.B}
        and run.runtime_report.get("official_test_result") == "PASSED"
    )


async def _example_revision(session: AsyncSession, *, owner_id: str) -> str:
    rows = list(
        await session.execute(
            select(PersonaExample.id, PersonaExample.updated_at)
            .where(PersonaExample.owner_id == owner_id)
            .order_by(PersonaExample.id.asc())
        )
    )
    payload = "|".join(f"{row[0]}:{row[1].isoformat()}" for row in rows)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _deterministic_issues(
    output: ContentGenerationOutput,
    *,
    evidence_keys: set[str],
    test_allows_experience: bool,
) -> list[dict[str, str | None]]:
    issues: list[dict[str, str | None]] = []
    used = set(output.evidence_keys_used)
    unknown = sorted(used - evidence_keys)
    if unknown:
        issues.append({
            "issue_type": "FACT_ERROR",
            "detail": f"草稿引用了不存在的证据：{', '.join(unknown)}",
            "evidence_key": None,
        })
    if not test_allows_experience and TEST_EXPERIENCE_PATTERN.search(f"{output.title}\n{output.body}"):
        issues.append({
            "issue_type": "FABRICATED_TEST",
            "detail": "当前测试证据不允许使用“我实测/我跑过/实际运行”等措辞。",
            "evidence_key": None,
        })
    return issues


async def _build_input_snapshot(
    session: AsyncSession, *, pinned: PinnedContentInput, channel: ContentChannel
) -> tuple[dict[str, Any], dict[str, Any]]:
    research_evidence = list(
        await session.scalars(
            select(ResearchEvidence).where(ResearchEvidence.report_id == pinned.report.id)
        )
    )
    test_evidence = list(
        await session.scalars(
            select(TestEvidence).where(TestEvidence.test_run_id == pinned.test_run.id)
        )
    )
    claims = list(
        await session.scalars(
            select(ClaimVerification).where(ClaimVerification.test_run_id == pinned.test_run.id)
        )
    )
    voice = list(
        await session.scalars(
            select(VoicePreference).where(
                VoicePreference.owner_id == pinned.profile.owner_id,
                VoicePreference.is_active.is_(True),
            )
        )
    )
    rules = list(
        await session.scalars(
            select(ContentRule)
            .where(ContentRule.owner_id == pinned.profile.owner_id, ContentRule.is_active.is_(True))
            .order_by(ContentRule.sort_order.asc())
        )
    )
    examples = list(
        await session.scalars(
            select(PersonaExample)
            .where(
                PersonaExample.owner_id == pinned.profile.owner_id,
                PersonaExample.example_type.in_(POSITIVE_EXAMPLE_TYPES),
            )
            .order_by(PersonaExample.created_at.desc())
            .limit(50)
        )
    )
    project_terms = {item.lower() for item in pinned.project.topics}
    project_terms.update(part.lower() for part in pinned.project.title.split() if len(part) >= 3)
    similar_examples = [
        item for item in examples
        if project_terms.intersection(topic.lower() for topic in item.topics)
    ][:3]

    catalog: dict[str, Any] = {}
    for item in research_evidence:
        catalog[f"research:{item.id}"] = {
            "type": item.evidence_type.value,
            "statement": item.statement,
            "source_title": item.source_title,
            "source_url": item.source_url,
        }
    catalog[f"test-run:{pinned.test_run.id}"] = {
        "type": "TEST_EVIDENCE",
        "test_level": pinned.test_run.test_level.value,
        "confidence": pinned.test_run.confidence.value,
        "conclusion": pinned.test_run.conclusion,
        "runtime_result": pinned.test_run.runtime_report.get("official_test_result", "NOT_RUN"),
    }
    for item in test_evidence:
        catalog[f"test:{item.id}"] = {
            "type": "TEST_EVIDENCE",
            "title": item.title,
            "content_excerpt": (item.content_text or "")[:2000],
            "metadata": item.metadata_json,
        }
    allowed_claims = {
        ClaimVerificationStatus.VERIFIED,
        ClaimVerificationStatus.PARTIALLY_VERIFIED,
    }
    for item in claims:
        if item.status not in allowed_claims:
            continue
        catalog[f"claim:{item.id}"] = {
            "type": "CLAIM_VERIFICATION",
            "claim": item.claim,
            "status": item.status.value,
            "result": item.result,
            "source_url": item.source_url,
        }
    claim_boundaries = [
        {
            "claim": item.claim,
            "status": item.status.value,
            "result": item.result,
        }
        for item in claims
        if item.status not in allowed_claims
    ]
    snapshot = {
        "channel": channel.value,
        "project": {
            "id": pinned.project.id,
            "title": pinned.project.title,
            "description": pinned.project.description,
            "canonical_url": pinned.project.canonical_url,
            "topics": pinned.project.topics,
        },
        "research": {
            "report_id": pinned.report.id,
            "executive_summary": pinned.report.executive_summary,
            "analysis": pinned.report.report.get("analysis", {}),
        },
        "test": {
            "run_id": pinned.test_run.id,
            "level": pinned.test_run.test_level.value,
            "confidence": pinned.test_run.confidence.value,
            "allows_first_person_test_wording": _test_allows_experience_wording(pinned.test_run),
            # Research 阶段尚未保存代码提交版本，不能把两份报告冒充为同版本验证。
            "research_test_version_alignment": "UNVERIFIED",
        },
        "claim_boundaries": claim_boundaries,
        "persona": {
            "version": pinned.profile.version,
            "long_term": pinned.profile.long_term_persona,
            "style_memory": pinned.profile.style_memory,
            "recent_taste": pinned.profile.recent_taste,
        },
        "voice": [{"category": item.category, "statement": item.statement} for item in voice],
        "content_rules": [
            {"statement": item.statement, "is_hard_rule": item.is_hard_rule} for item in rules
        ],
        "similar_examples": [
            {
                "id": item.id,
                "title": item.title,
                "type": item.example_type.value,
                "topics": item.topics,
                "content_excerpt": item.content[:4000],
            }
            for item in similar_examples
        ],
        "evidence_catalog": catalog,
    }
    return snapshot, catalog


async def generate_content_draft(
    session: AsyncSession,
    *,
    job: SystemJob,
    provider: LLMProvider,
    settings: Settings,
) -> AnalysisResult:
    if job.owner_id is None or job.payload.get("kind") != "CONTENT_DRAFT":
        raise ValueError("Invalid content draft job")
    existing = await session.scalar(select(ContentDraft).where(ContentDraft.job_id == job.id))
    if existing is not None:
        return AnalysisResult(
            record_id=existing.id,
            project_id=existing.project_id,
            usage=ProviderUsageResult(provider=existing.provider, model=existing.model),
            summary={"content_draft_id": existing.id, "reused": True},
        )
    pinned = await _pinned_inputs(
        session,
        owner_id=job.owner_id,
        project_id=str(job.payload["project_id"]),
        report_id=str(job.payload["research_report_id"]),
        test_run_id=str(job.payload["test_run_id"]),
        persona_version=int(job.payload["persona_version"]),
    )
    channel = ContentChannel(str(job.payload["channel"]))
    current_example_revision = await _example_revision(session, owner_id=job.owner_id)
    if current_example_revision != job.payload.get("example_revision"):
        raise ValueError("Example Library changed after this content job was queued")
    input_snapshot, evidence_catalog = await _build_input_snapshot(
        session, pinned=pinned, channel=channel
    )
    if not evidence_catalog:
        raise ValueError("Content generation requires evidence")

    usages: list[ProviderUsageResult] = []
    usage_steps: list[tuple[str, ProviderUsageResult]] = []

    async def request_and_validate(request, output_type, step: str):
        request = replace(request, client_request_id=f"content-{job.id}-{step.lower()}")
        try:
            response = await provider.request(request)
        except LLMProviderError as exc:
            failed_usage = getattr(exc, "usage", None)
            combined_usages = [*usages, *([failed_usage] if failed_usage is not None else [])]
            if combined_usages:
                raise AnalysisOutputError(
                    f"Content pipeline stopped after a paid {step} call",
                    usage=_usage_sum(combined_usages),
                ) from exc
            raise
        usages.append(response.usage)
        usage_steps.append((step, response.usage))
        used_cost = _usage_sum(usages).actual_cost_cny or _usage_sum(usages).estimated_cost_cny
        if used_cost > Decimal(str(settings.content_request_reserve_cny)):
            raise AnalysisOutputError(
                "Content pipeline reached its authorized cost envelope",
                usage=_usage_sum(usages),
            )
        try:
            return output_type.model_validate(response.output_data)
        except ValidationError as exc:
            raise AnalysisOutputError(
                f"{step} output failed schema validation",
                usage=_usage_sum(usages),
            ) from exc

    draft = await request_and_validate(
        build_generation_request(
            input_snapshot,
            timeout_seconds=settings.llm_request_timeout_seconds,
            max_retries=settings.llm_max_retries,
        ),
        ContentGenerationOutput,
        "CONTENT_GENERATION",
    )
    deterministic = _deterministic_issues(
        draft,
        evidence_keys=set(evidence_catalog),
        test_allows_experience=_test_allows_experience_wording(pinned.test_run),
    )
    quality = await request_and_validate(
        build_quality_request(
            {**input_snapshot, "draft": draft.model_dump(mode="json")},
            timeout_seconds=settings.llm_request_timeout_seconds,
            max_retries=settings.llm_max_retries,
        ),
        ContentQualityOutput,
        "CONTENT_QUALITY_INITIAL",
    )
    merged_issues = [*quality.model_dump(mode="json")["issues"], *deterministic]
    revision_count = 0
    original = draft
    if merged_issues:
        revision_count = 1
        draft = await request_and_validate(
            build_revision_request(
                {
                    **input_snapshot,
                    "draft": original.model_dump(mode="json"),
                    "quality_gate": {
                        "issues": merged_issues,
                        "revision_instructions": quality.revision_instructions,
                    },
                },
                timeout_seconds=settings.llm_request_timeout_seconds,
                max_retries=settings.llm_max_retries,
            ),
            ContentGenerationOutput,
            "CONTENT_REVISION",
        )
        deterministic = _deterministic_issues(
            draft,
            evidence_keys=set(evidence_catalog),
            test_allows_experience=_test_allows_experience_wording(pinned.test_run),
        )
        quality = await request_and_validate(
            build_quality_request(
                {**input_snapshot, "draft": draft.model_dump(mode="json")},
                timeout_seconds=settings.llm_request_timeout_seconds,
                max_retries=settings.llm_max_retries,
            ),
            ContentQualityOutput,
            "CONTENT_QUALITY_FINAL",
        )
        merged_issues = [*quality.model_dump(mode="json")["issues"], *deterministic]

    passed = quality.passed and not merged_issues
    record = ContentDraft(
        owner_id=job.owner_id,
        project_id=pinned.project.id,
        job_id=job.id,
        research_report_id=pinned.report.id,
        test_run_id=pinned.test_run.id,
        channel=channel,
        status=ContentDraftStatus.DRAFT,
        title=draft.title,
        body=draft.body,
        original_title=original.title,
        original_body=original.body,
        revision_count=revision_count,
        quality_status=(ContentQualityStatus.PASSED if passed else ContentQualityStatus.FAILED),
        quality_report={
            "passed": passed,
            "issues": merged_issues,
            "revision_instructions": quality.revision_instructions,
            "automatic_revision_limit": 1,
        },
        evidence_snapshot=evidence_catalog,
        input_snapshot=input_snapshot,
        persona_version=pinned.profile.version,
        test_level=pinned.test_run.test_level,
        test_confidence=pinned.test_run.confidence,
        generation_prompt_version=GENERATION_PROMPT_VERSION,
        quality_prompt_version=QUALITY_PROMPT_VERSION,
        provider=usages[0].provider,
        model=usages[0].model,
    )
    session.add(record)
    await session.flush()
    # Phase 8 起生成结果立即进入不可变版本链，不能等到用户编辑时才补历史。
    await initialize_draft_versions(session, draft=record)
    for step, usage in usage_steps:
        session.add(
            ProviderUsage(
                user_id=job.owner_id,
                provider=usage.provider,
                model=usage.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                request_count=usage.request_count,
                estimated_cost_cny=usage.estimated_cost_cny,
                actual_cost_cny=usage.actual_cost_cny,
                reference_type=step,
                reference_id=record.id,
            )
        )
    await session.flush()
    aggregate = _usage_sum(usages)
    return AnalysisResult(
        record_id=record.id,
        project_id=record.project_id,
        usage=aggregate,
        summary={
            "content_draft_id": record.id,
            "project_id": record.project_id,
            "channel": record.channel.value,
            "quality_status": record.quality_status.value,
            "revision_count": record.revision_count,
            "test_level": record.test_level.value,
            "test_confidence": record.test_confidence.value,
        },
    )
