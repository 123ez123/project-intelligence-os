from datetime import datetime, timezone
import sys

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.enums import (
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
    Project,
    ResearchEvidence,
    ResearchReport,
    SystemJob,
    TestEvidence as DbTestEvidence,
    TestRun as DbTestRun,
)
from app.discovery.github import GitHubTreeEntry, GitHubTreePayload
from app.jobs.service import create_job
from app.test_lab.l2_service import build_resource_evidence, queue_l2_verification
from app.test_lab.l2_worker import process_l2_jobs
from app.test_lab.sandbox import SandboxRunResult


PINNED_IMAGE = "python:3.12-slim@sha256:" + "b" * 64


class FakeL2GitHub:
    async def get_tree(self, full_name: str, ref: str) -> GitHubTreePayload:
        return GitHubTreePayload(
            sha="tree-l2",
            tree=[
                GitHubTreeEntry(path="app.py", mode="100644", type="blob", sha="app", size=6),
                GitHubTreeEntry(path="tests/test_app.py", mode="100644", type="blob", sha="test", size=10),
            ],
        )

    async def get_blob(self, full_name: str, sha: str, *, max_bytes: int) -> bytes:
        return {"app": b"x = 1\n", "test": b"# official\n"}[sha]


class FakeSandboxRunner:
    async def run(self, *, source_dir, plan, run_id):
        assert (source_dir / "app.py").exists()
        assert plan.command[0] == "python"
        return SandboxRunResult(
            exit_code=0,
            timed_out=False,
            duration_seconds=1.25,
            stdout="Ran 1 test\nOK\nOPENAI_API_KEY=must-not-persist",
            stderr="",
            resource_sample={"CPUPerc": "1.00%", "MemUsage": "12MiB / 512MiB"},
            cleanup_succeeded=True,
            container_name=f"pios-l2-{run_id[:8]}",
            image_reference=plan.image,
            resource_samples=(
                {"CPUPerc": "1.00%", "MemUsage": "12MiB / 128MiB", "PIDs": "2"},
                {"CPUPerc": "3.50%", "MemUsage": "16MiB / 128MiB", "PIDs": "3"},
            ),
            container_state={"OOMKilled": False, "ExitCode": 0},
            container_limits={
                "NanoCpus": 500_000_000,
                "Memory": 134_217_728,
                "PidsLimit": 32,
                "NetworkMode": "none",
                "ReadonlyRootfs": True,
                "CapDrop": ["ALL"],
                "SecurityOpt": ["no-new-privileges=true"],
            },
        )


@pytest.mark.asyncio
async def test_l2_worker_persists_real_boundary_evidence_and_not_tested_claims(session, owner):
    project = Project(
        owner_id=owner.id,
        canonical_url="https://github.com/example/safe",
        title="example/safe",
        primary_language="Python",
    )
    session.add(project)
    await session.flush()
    l1_job = (
        await create_job(
            session,
            job_type=JobType.TEST,
            request_id="l1-source",
            dedupe_key="l1-source",
            owner_id=owner.id,
        )
    ).job
    l1 = DbTestRun(
        owner_id=owner.id,
        project_id=project.id,
        job_id=l1_job.id,
        test_level=Level.L1,
        status=JobStatus.SUCCEEDED,
        confidence=ConfidenceGrade.C,
        security_decision=SecurityDecision.ELIGIBLE_FOR_L2,
        policy_version="security-policy-v1",
        source_ref="main",
        source_commit_sha="commit-l2",
        static_report={
            "dependencies": {"manifest_paths": [], "declared_count": 0},
            "test_assets": ["tests/test_app.py"],
        },
        started_at=datetime.now(timezone.utc),
        completed_at=datetime.now(timezone.utc),
    )
    session.add(l1)
    research_job = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id="research-source",
            dedupe_key="research-source",
            owner_id=owner.id,
        )
    ).job
    report = ResearchReport(
        project_id=project.id,
        job_id=research_job.id,
        prompt_version="test",
        provider="fake",
        model="fake",
        executive_summary="summary",
        test_recommendation="test",
        report={},
    )
    session.add(report)
    await session.flush()
    session.add(
        ResearchEvidence(
            report_id=report.id,
            evidence_type=EvidenceType.OFFICIAL_CLAIM,
            statement="5 分钟部署",
            source_url="https://github.com/example/safe#readme",
        )
    )
    await session.commit()
    settings = Settings(
        _env_file=None,
        database_url="sqlite+aiosqlite://",
        test_sandbox_enabled=True,
        # FakeSandboxRunner 负责受控替身执行；这里只需让运行时存在性检查通过。
        test_sandbox_docker_binary=sys.executable,
        test_sandbox_python_image=PINNED_IMAGE,
    )
    creation = await queue_l2_verification(
        session,
        owner_id=owner.id,
        l1_test_run_id=l1.id,
        requested_by="TEST",
        settings=settings,
    )

    summary = await process_l2_jobs(
        session,
        settings=settings,
        github_client=FakeL2GitHub(),
        sandbox_runner=FakeSandboxRunner(),
    )

    job = await session.get(SystemJob, creation.job.id)
    run = await session.scalar(select(DbTestRun).where(DbTestRun.job_id == creation.job.id))
    logs = list(
        await session.scalars(select(DbTestEvidence).where(DbTestEvidence.test_run_id == run.id))
    )
    claim = await session.scalar(
        select(ClaimVerification).where(ClaimVerification.test_run_id == run.id)
    )
    assert summary.succeeded == 1
    assert job is not None and job.status == JobStatus.SUCCEEDED
    assert run is not None and run.test_level == Level.L2
    assert run.confidence == ConfidenceGrade.B
    assert run.runtime_report["official_test_result"] == "PASSED"
    resource_evidence = run.runtime_report["sandbox"]["resource_evidence"]
    assert resource_evidence["sampling"]["sample_count"] == 2
    assert resource_evidence["sampling"]["peak_cpu_percent"] == 3.5
    assert resource_evidence["sampling"]["peak_memory_bytes"] == 16 * 1024 * 1024
    assert resource_evidence["actual_limits"]["network_mode"] == "none"
    assert run.environment["network"] == "none"
    assert run.environment["host_mounts"] == []
    assert "must-not-persist" not in "\n".join(item.content_text or "" for item in logs)
    assert claim is not None and claim.status == ClaimVerificationStatus.NOT_TESTED


def test_resource_evidence_keeps_unknown_values_unknown_and_records_oom():
    result = SandboxRunResult(
        exit_code=137,
        timed_out=False,
        duration_seconds=0.8,
        stdout="",
        stderr="",
        resource_sample=None,
        cleanup_succeeded=True,
        container_name="pios-l2-test",
        image_reference=PINNED_IMAGE,
        resource_samples=({"CPUPerc": "bad", "MemUsage": "unknown", "PIDs": "?"},),
        container_state={"OOMKilled": True},
        container_limits={"Memory": 134_217_728, "PidsLimit": 32},
    )

    evidence = build_resource_evidence(result)

    assert evidence["sampling"]["sample_count"] == 1
    assert evidence["sampling"]["peak_cpu_percent"] is None
    assert evidence["sampling"]["peak_memory_bytes"] is None
    assert evidence["sampling"]["peak_pids"] is None
    assert evidence["observed_exit"]["oom_killed"] is True
    assert evidence["actual_limits"]["memory_bytes"] == 134_217_728

    unknown = build_resource_evidence(
        SandboxRunResult(
            exit_code=None, timed_out=False, duration_seconds=0, stdout="", stderr="",
            resource_sample=None, cleanup_succeeded=True, container_name="pios-l2-test",
            image_reference=PINNED_IMAGE,
        )
    )
    assert unknown["observed_exit"]["oom_killed"] is None
    assert unknown["observed_exit"]["error_present"] is None
