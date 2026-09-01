from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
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
    SandboxRunResult,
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


_MEMORY_AMOUNT = re.compile(r"^([0-9]+(?:\.[0-9]+)?)\s*([KMGT]?i?B)$", re.IGNORECASE)


def _memory_bytes(value: object) -> int | None:
    """把 Docker 的 `12MiB / 128MiB` 左侧转为字节；未知格式保持未知。"""
    if not isinstance(value, str):
        return None
    match = _MEMORY_AMOUNT.fullmatch(value.split("/", 1)[0].strip())
    if match is None:
        return None
    amount = float(match.group(1))
    unit = match.group(2).lower()
    powers = {"b": 0, "kb": 1, "mb": 2, "gb": 3, "tb": 4, "kib": 1, "mib": 2, "gib": 3, "tib": 4}
    power = powers.get(unit)
    if power is None:
        return None
    base = 1024 if "i" in unit else 1000
    return int(amount * (base**power))


def _percentage(value: object) -> float | None:
    if not isinstance(value, str) or not value.endswith("%"):
        return None
    try:
        return float(value[:-1].strip())
    except ValueError:
        return None


def _integer(value: object) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _maximum(values: list[int | float | None]) -> int | float | None:
    known = [value for value in values if value is not None]
    return max(known) if known else None


def _observed_bool(source: dict[str, object], key: str) -> bool | None:
    """Docker 未返回字段时保留未知，不能把“没读到”伪装成 false。"""
    value = source.get(key)
    return value if isinstance(value, bool) else None


def build_resource_evidence(result: SandboxRunResult) -> dict[str, object]:
    """把原始 Docker 观察压缩为稳定证据，不把“未观察到”误写成零使用量。"""
    samples = list(result.resource_samples)
    peak_cpu = _maximum([_percentage(sample.get("CPUPerc")) for sample in samples])
    peak_memory = _maximum([_memory_bytes(sample.get("MemUsage")) for sample in samples])
    peak_pids = _maximum([_integer(sample.get("PIDs")) for sample in samples])
    state = result.container_state or {}
    limits = result.container_limits or {}
    return {
        "sampling": {
            "sample_count": len(samples),
            "peak_cpu_percent": peak_cpu,
            "peak_memory_bytes": peak_memory,
            "peak_pids": peak_pids,
            "observed_samples": samples,
        },
        "observed_exit": {
            "timed_out": result.timed_out,
            "exit_code": result.exit_code,
            "oom_killed": _observed_bool(state, "OOMKilled"),
            "error_present": (
                bool(state["Error"]) if isinstance(state.get("Error"), str) else None
            ),
        },
        "actual_limits": {
            "nano_cpus": limits.get("NanoCpus"),
            "memory_bytes": limits.get("Memory"),
            "pids_limit": limits.get("PidsLimit"),
            "network_mode": limits.get("NetworkMode"),
            "readonly_rootfs": limits.get("ReadonlyRootfs"),
            "cap_drop": limits.get("CapDrop"),
            "security_opt": limits.get("SecurityOpt"),
        },
    }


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
    resource_evidence = build_resource_evidence(result)
    # sort_keys 让同样的 Docker 观察得到稳定摘要和摘要哈希，便于人工复核。
    resource_content = json.dumps(resource_evidence, ensure_ascii=False, sort_keys=True)
    session.add(
        TestEvidence(
            test_run_id=run.id,
            evidence_key="runtime-resource-sample",
            evidence_type=TestEvidenceType.METRIC,
            title="沙箱运行期资源与限制证据",
            content_text=resource_content,
            content_sha256=_evidence_digest(resource_content),
            metadata_json=resource_evidence,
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
        "cpu_usage": resource_evidence["sampling"]["peak_cpu_percent"],
        "ram_usage": resource_evidence["sampling"]["peak_memory_bytes"],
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
            "resource_evidence": resource_evidence,
        },
        "conclusion": run.conclusion,
    }
    run.status = JobStatus.SUCCEEDED
    run.completed_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(run)
    return L2ExecutionResult(test_run=run, reused=False)
