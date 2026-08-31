from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import JobStatus, JobType, ProjectStatus, TestLevel
from app.db.models import (
    ClaimVerification,
    Project,
    ProjectScreening,
    SecurityFinding,
    SystemJob,
    TestArtifact,
    TestEvidence,
    TestRun,
)
from app.test_lab.service import test_priority_score


@dataclass(frozen=True)
class ProjectCandidate:
    project: Project
    priority_score: float | None


@dataclass(frozen=True)
class QueueRecord:
    job: SystemJob
    project_id: str
    project_title: str
    test_level: TestLevel


@dataclass(frozen=True)
class RunRecord:
    run: TestRun
    project_title: str


@dataclass(frozen=True)
class TestLabSnapshot:
    projects: list[ProjectCandidate]
    queue: list[QueueRecord]
    runs: list[RunRecord]


@dataclass(frozen=True)
class TestRunBundle:
    run: TestRun
    project_title: str
    findings: list[SecurityFinding]
    artifacts: list[TestArtifact]
    evidence: list[TestEvidence]
    claim_verifications: list[ClaimVerification]


async def load_test_lab_snapshot(
    session: AsyncSession,
    *,
    owner_id: str,
) -> TestLabSnapshot:
    projects = list(
        await session.scalars(
            select(Project)
            .where(
                Project.owner_id == owner_id,
                Project.status.notin_([ProjectStatus.IGNORED, ProjectStatus.REJECTED]),
            )
            .order_by(Project.updated_at.desc())
            .limit(100)
        )
    )
    project_by_id = {project.id: project for project in projects}
    runs = list(
        await session.scalars(
            select(TestRun)
            .where(TestRun.owner_id == owner_id)
            .order_by(TestRun.created_at.desc())
            .limit(50)
        )
    )
    for run in runs:
        if run.project_id not in project_by_id:
            project = await session.get(Project, run.project_id)
            if project is not None:
                project_by_id[project.id] = project

    jobs = list(
        await session.scalars(
            select(SystemJob)
            .where(SystemJob.owner_id == owner_id, SystemJob.job_type == JobType.TEST)
            .order_by(SystemJob.created_at.desc())
            .limit(50)
        )
    )
    queue: list[QueueRecord] = []
    for job in jobs:
        kind = job.payload.get("kind")
        if kind not in {"L1_STATIC_VERIFICATION", "L2_SANDBOX_RUNTIME"} or job.status == JobStatus.SUCCEEDED:
            continue
        project_id = str(job.payload.get("project_id") or "")
        project = project_by_id.get(project_id) or await session.get(Project, project_id)
        queue.append(
            QueueRecord(
                job=job,
                project_id=project_id,
                project_title=project.title if project else "项目已不存在",
                test_level=(TestLevel.L2 if kind == "L2_SANDBOX_RUNTIME" else TestLevel.L1),
            )
        )

    candidates: list[ProjectCandidate] = []
    for project in projects:
        if not project.canonical_url.startswith("https://github.com/"):
            continue
        screening = await session.scalar(
            select(ProjectScreening)
            .where(ProjectScreening.project_id == project.id)
            .order_by(ProjectScreening.created_at.desc())
            .limit(1)
        )
        candidates.append(
            ProjectCandidate(project=project, priority_score=test_priority_score(screening))
        )
    candidates.sort(
        key=lambda item: item.priority_score if item.priority_score is not None else -1,
        reverse=True,
    )
    run_records = [
        RunRecord(run=run, project_title=project_by_id[run.project_id].title)
        for run in runs
        if run.project_id in project_by_id
    ]
    return TestLabSnapshot(projects=candidates, queue=queue, runs=run_records)


async def load_test_run_bundle(
    session: AsyncSession,
    *,
    owner_id: str,
    test_run_id: str,
) -> TestRunBundle | None:
    run = await session.get(TestRun, test_run_id)
    if run is None or run.owner_id != owner_id:
        return None
    project = await session.get(Project, run.project_id)
    findings = list(
        await session.scalars(
            select(SecurityFinding)
            .where(SecurityFinding.test_run_id == run.id)
            .order_by(SecurityFinding.created_at.asc())
        )
    )
    artifacts = list(
        await session.scalars(
            select(TestArtifact)
            .where(TestArtifact.test_run_id == run.id)
            .order_by(TestArtifact.category.asc(), TestArtifact.path.asc())
        )
    )
    evidence = list(
        await session.scalars(
            select(TestEvidence)
            .where(TestEvidence.test_run_id == run.id)
            .order_by(TestEvidence.created_at.asc())
        )
    )
    claim_verifications = list(
        await session.scalars(
            select(ClaimVerification)
            .where(ClaimVerification.test_run_id == run.id)
            .order_by(ClaimVerification.created_at.asc())
        )
    )
    return TestRunBundle(
        run=run,
        project_title=project.title if project else "项目已不存在",
        findings=findings,
        artifacts=artifacts,
        evidence=evidence,
        claim_verifications=claim_verifications,
    )
