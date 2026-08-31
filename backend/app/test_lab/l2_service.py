from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.enums import (
    ClaimVerificationStatus,
    EvidenceType,
    JobStatus,
    JobType,
    TestConfidence,
    TestEvidenceType,
    TestLevel,
)
from app.db.models import (
    ClaimVerification,
    Project,
    ResearchEvidence,
    ResearchReport,
    SystemJob,
    TestEvidence,
    TestRun,
)
from app.discovery.github import GitHubClient
from app.jobs.service import JobCreationResult, create_job
from app.test_lab.policy import POLICY_VERSION, redact_evidence_text
from app.test_lab.sandbox import (
    SANDBOX_POLICY_VERSION,
    SandboxPlan,
    SandboxRunner,
    build_l2_plan,
    materialize_pinned_source,
)


@dataclass(frozen=True)
class L2ExecutionResult:
    test_run: TestRun
    reused: bool


def _plan_payload(plan: SandboxPlan) -> dict[str, object]:
    payload = asdict(plan)
    payload["command"] = list(plan.command)
    return payload


async def queue_l2_verification(
    session: AsyncSession,
    *,
    owner_id: str,
    l1_test_run_id: str,
    requested_by: str,
    settings: Settings,
    check_runtime: bool = True,
    context: dict | None = None,
) -> JobCreationResult:
    l1_run = await session.get(TestRun, l1_test_run_id)
    if l1_run is None or l1_run.owner_id != owner_id:
        raise ValueError("L1 test run does not exist")
    project = await session.get(Project, l1_run.project_id)
    if project is None:
        raise ValueError("Project does not exist")
    plan = build_l2_plan(l1_run, project, settings, check_runtime=check_runtime)
    commit_sha = str(l1_run.source_commit_sha)
    return await create_job(
        session,
        job_type=JobType.TEST,
        request_id=f"l2:{l1_run.id}:{commit_sha}:{SANDBOX_POLICY_VERSION}",
        dedupe_key=f"l2-runtime:{project.id}:{commit_sha}:{SANDBOX_POLICY_VERSION}",
        payload={
            "kind": "L2_SANDBOX_RUNTIME",
            "project_id": project.id,
            "l1_test_run_id": l1_run.id,
            "source_commit_sha": commit_sha,
            "requested_by": requested_by,
            "security_policy_version": POLICY_VERSION,
            "sandbox_policy_version": SANDBOX_POLICY_VERSION,
            "plan": _plan_payload(plan),
            **(context or {}),
        },
        owner_id=owner_id,
        max_retries=0,
        estimated_cost_cny=Decimal(str(plan.estimated_cost_cny)),
    )


def _evidence_digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


async def _save_text_evidence(
    session: AsyncSession,
    *,
    run: TestRun,
    key: str,
    title: str,
    content: str,
    metadata: dict[str, object] | None = None,
) -> TestEvidence:
    redacted = redact_evidence_text(content)
    evidence = TestEvidence(
        test_run_id=run.id,
        evidence_key=key,
        evidence_type=TestEvidenceType.LOG,
        title=title,
        content_text=redacted,
        content_sha256=_evidence_digest(redacted),
        metadata_json=metadata or {},
    )
    session.add(evidence)
    await session.flush()
    return evidence


async def _save_claim_boundaries(session: AsyncSession, *, run: TestRun) -> int:
    """保存官方 Claim，但不因为“测试通过”就把所有宣传都标成已验证。

    比如“5 分钟部署”和“性能提升 10 倍”都需要各自的测量方法。
    当前官方 tests 只能证明 tests 自身的结果，所以其他 Claim 保守标记 NOT_TESTED。
    """
    claims = list(
        await session.scalars(
            select(ResearchEvidence)
            .join(ResearchReport, ResearchReport.id == ResearchEvidence.report_id)
            .where(
                ResearchReport.project_id == run.project_id,
                ResearchEvidence.evidence_type == EvidenceType.OFFICIAL_CLAIM,
            )
            .order_by(ResearchEvidence.created_at.desc())
            .limit(20)
        )
    )
    seen: set[str] = set()
    for evidence in claims:
        claim_key = hashlib.sha256(evidence.statement.strip().encode("utf-8")).hexdigest()
        if claim_key in seen:
            continue
        seen.add(claim_key)
        session.add(
            ClaimVerification(
                test_run_id=run.id,
                claim_key=claim_key,
                claim=evidence.statement.strip(),
                source_url=evidence.source_url,
                status=ClaimVerificationStatus.NOT_TESTED,
                result="本次只运行官方测试，没有为该 Claim 定义独立可重复测量，不作已验证结论。",
            )
        )
    return len(seen)


async def execute_l2_verification(
    session: AsyncSession,
    *,
    job: SystemJob,
    settings: Settings,
    github_client: GitHubClient,
    sandbox_runner: SandboxRunner,
) -> L2ExecutionResult:
    existing = await session.scalar(select(TestRun).where(TestRun.job_id == job.id))
    if existing is not None and existing.status == JobStatus.SUCCEEDED:
        return L2ExecutionResult(test_run=existing, reused=True)

    l1_run = await session.get(TestRun, str(job.payload.get("l1_test_run_id")))
    project = await session.get(Project, str(job.payload.get("project_id")))
    if l1_run is None or project is None or project.owner_id != job.owner_id:
        raise ValueError("L2 source project or L1 evidence does not exist")
    if str(job.payload.get("source_commit_sha")) != l1_run.source_commit_sha:
        raise ValueError("L2 job commit does not match the approved L1 evidence")
    plan = build_l2_plan(l1_run, project, settings, check_runtime=True)
    started_at = datetime.now(timezone.utc)
    run = existing or TestRun(
        owner_id=str(job.owner_id),
        project_id=project.id,
        job_id=job.id,
        parent_test_run_id=l1_run.id,
        test_level=TestLevel.L2,
        status=JobStatus.RUNNING,
        confidence=TestConfidence.B,
        policy_version=f"{POLICY_VERSION}+{SANDBOX_POLICY_VERSION}",
        source_ref=l1_run.source_ref,
        source_commit_sha=l1_run.source_commit_sha,
        security_decision=l1_run.security_decision,
        safety_score=l1_run.safety_score,
        requires_approval=False,
        started_at=started_at,
        environment={
            "mode": "DOCKER_L2_DISPOSABLE",
            "trust_boundary": "UNTRUSTED_CODE",
            "image": plan.image,
            "network": "none",
            "read_only_root": True,
            "user": "65532:65532",
            "capabilities": "ALL_DROPPED",
            "no_new_privileges": True,
            "host_mounts": [],
            "host_credentials": False,
            "resource_limits": {
                "cpus": plan.cpus,
                "memory_mb": plan.memory_mb,
                "pids": plan.pids_limit,
                "timeout_seconds": plan.timeout_seconds,
            },
        },
    )
    if existing is None:
        session.add(run)
        await session.flush()
    else:
        run.status = JobStatus.RUNNING
        run.started_at = started_at
        run.completed_at = None
        run.error_message = None
    await session.commit()

    with TemporaryDirectory(prefix="pios-l2-") as temporary_root:
        source_dir = Path(temporary_root) / "source"
        materialized = await materialize_pinned_source(
            github_client=github_client,
            project=project,
            commit_sha=str(l1_run.source_commit_sha),
            destination=source_dir,
            plan=plan,
        )
        result = await sandbox_runner.run(source_dir=source_dir, plan=plan, run_id=run.id)

    stdout_evidence = await _save_text_evidence(
        session,
        run=run,
        key="official-test-stdout",
        title="官方测试标准输出",
        content=result.stdout,
        metadata={"exit_code": result.exit_code, "timed_out": result.timed_out},
    )
    if result.stderr:
        await _save_text_evidence(
            session,
            run=run,
            key="official-test-stderr",
            title="官方测试错误输出",
            content=result.stderr,
            metadata={"exit_code": result.exit_code, "timed_out": result.timed_out},
        )
    redacted_stderr = redact_evidence_text(result.stderr) if result.stderr else ""
    resource_content = str(result.resource_sample or {})
    session.add(
        TestEvidence(
            test_run_id=run.id,
            evidence_key="runtime-resource-sample",
            evidence_type=TestEvidenceType.METRIC,
            title="沙箱资源采样",
            content_text=resource_content,
            content_sha256=_evidence_digest(resource_content),
            metadata_json=result.resource_sample or {"available": False},
        )
    )
    claim_count = await _save_claim_boundaries(session, run=run)
    passed = result.exit_code == 0 and not result.timed_out
    official_result = "PASSED" if passed else "FAILED"
    run.score = 85 if passed else 30
    run.conclusion = (
        "L2 官方测试在最小权限、无网络沙箱中通过。"
        if passed
        else "L2 沙箱已完成并保存证据，但官方测试未通过。"
    )
    run.runtime_report = {
        "project_id": project.id,
        "test_level": "L2",
        "environment": run.environment,
        "started_at": started_at.isoformat(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "installation_success": None,
        "installation_duration": 0,
        "installation_mode": "NOT_REQUIRED_NO_EXTERNAL_DEPENDENCIES",
        "build_result": "NOT_REQUIRED",
        "official_test_result": official_result,
        "demo_result": "NOT_RUN",
        "runtime_result": official_result,
        "cpu_usage": (result.resource_sample or {}).get("CPUPerc"),
        "ram_usage": (result.resource_sample or {}).get("MemUsage"),
        "gpu_usage": None,
        "errors": [redacted_stderr] if redacted_stderr and not passed else [],
        "warnings": ([] if result.cleanup_succeeded else ["Sandbox cleanup could not be confirmed"]),
        "screenshots": [],
        "logs": [stdout_evidence.id],
        "claims_verified": 0,
        "claims_total": claim_count,
        "score": run.score,
        "source": {
            "commit_sha": l1_run.source_commit_sha,
            "tree_sha": materialized.tree_sha,
            "file_count": materialized.file_count,
            "total_bytes": materialized.total_bytes,
        },
        "sandbox": {
            "policy_version": SANDBOX_POLICY_VERSION,
            "command": list(plan.command),
            "duration_seconds": result.duration_seconds,
            "timed_out": result.timed_out,
            "exit_code": result.exit_code,
            "cleanup_succeeded": result.cleanup_succeeded,
            "container_name": result.container_name,
        },
        "conclusion": run.conclusion,
    }
    run.status = JobStatus.SUCCEEDED
    run.completed_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(run)
    return L2ExecutionResult(test_run=run, reused=False)
