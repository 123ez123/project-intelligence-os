from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.budget.service import get_daily_committed_cost
from app.core.enums import ContentDraftStatus, JobStatus, JobType, ProjectStatus
from app.db.models import (
    DiscoveryCandidate,
    ContentDraft,
    Project,
    ProjectMetricSnapshot,
    ProjectScreening,
    ProjectSource,
    ResearchEvidence,
    ResearchReport,
    ScheduledTask,
    SchedulerRuntime,
    SystemJob,
    TestRun,
)


@dataclass(frozen=True)
class ProjectView:
    project: Project
    latest_metric: ProjectMetricSnapshot | None
    previous_metric: ProjectMetricSnapshot | None
    latest_screening: ProjectScreening | None
    latest_research: ResearchReport | None
    latest_test: TestRun | None
    source_names: list[str]

    @property
    def trend_percent(self) -> float | None:
        if (
            self.latest_metric is None
            or self.previous_metric is None
            or not self.previous_metric.stars
            or self.latest_metric.stars is None
        ):
            return None
        return round(
            (self.latest_metric.stars - self.previous_metric.stars)
            / self.previous_metric.stars
            * 100,
            1,
        )


async def build_project_view(session: AsyncSession, project: Project) -> ProjectView:
    metrics = list(
        await session.scalars(
            select(ProjectMetricSnapshot)
            .where(ProjectMetricSnapshot.project_id == project.id)
            .order_by(ProjectMetricSnapshot.captured_at.desc())
            .limit(2)
        )
    )
    latest_screening = await session.scalar(
        select(ProjectScreening)
        .where(ProjectScreening.project_id == project.id)
        .order_by(ProjectScreening.created_at.desc())
        .limit(1)
    )
    latest_research = await session.scalar(
        select(ResearchReport)
        .where(ResearchReport.project_id == project.id)
        .order_by(ResearchReport.created_at.desc())
        .limit(1)
    )
    latest_test = await session.scalar(
        select(TestRun)
        .where(TestRun.project_id == project.id)
        .order_by(TestRun.created_at.desc())
        .limit(1)
    )
    source_names = [
        source.value
        for source in await session.scalars(
            select(ProjectSource.source)
            .where(ProjectSource.project_id == project.id)
            .distinct()
        )
    ]
    return ProjectView(
        project=project,
        latest_metric=metrics[0] if metrics else None,
        previous_metric=metrics[1] if len(metrics) > 1 else None,
        latest_screening=latest_screening,
        latest_research=latest_research,
        latest_test=latest_test,
        source_names=source_names,
    )


async def list_project_views(
    session: AsyncSession,
    *,
    owner_id: str,
    status: ProjectStatus | None = None,
    favorite: bool | None = None,
    query: str | None = None,
    exclude_statuses: tuple[ProjectStatus, ...] = (),
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ProjectView], int]:
    conditions = [Project.owner_id == owner_id]
    if status is not None:
        conditions.append(Project.status == status)
    if exclude_statuses:
        conditions.append(Project.status.not_in(exclude_statuses))
    if favorite is not None:
        conditions.append(Project.favorite.is_(favorite))
    if query:
        pattern = f"%{query.strip()}%"
        conditions.append(or_(Project.title.ilike(pattern), Project.description.ilike(pattern)))

    total = int(
        await session.scalar(select(func.count(Project.id)).where(*conditions)) or 0
    )
    projects = list(
        await session.scalars(
            select(Project)
            .where(*conditions)
            .order_by(Project.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    views = [await build_project_view(session, project) for project in projects]
    return views, total


async def dashboard_counts(
    session: AsyncSession,
    *,
    owner_id: str,
    daily_budget_cny: Decimal,
) -> dict:
    now = datetime.now(timezone.utc)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    discovered_today = int(
        await session.scalar(
            select(func.count(DiscoveryCandidate.id)).where(
                DiscoveryCandidate.owner_id == owner_id,
                DiscoveryCandidate.discovered_at >= start,
                DiscoveryCandidate.discovered_at < end,
            )
        )
        or 0
    )
    waiting_approval = int(
        await session.scalar(
            select(func.count(SystemJob.id)).where(
                SystemJob.owner_id == owner_id,
                SystemJob.status == JobStatus.WAITING_APPROVAL,
            )
        )
        or 0
    )
    pending_content_review = int(
        await session.scalar(
            select(func.count(ContentDraft.id)).where(
                ContentDraft.owner_id == owner_id,
                ContentDraft.status == ContentDraftStatus.DRAFT,
            )
        )
        or 0
    )
    completed_today = int(
        await session.scalar(
            select(func.count(SystemJob.id)).where(
                SystemJob.owner_id == owner_id,
                SystemJob.status == JobStatus.SUCCEEDED,
                SystemJob.completed_at >= start,
                SystemJob.completed_at < end,
            )
        )
        or 0
    )
    latest_job = await session.scalar(
        select(SystemJob)
        .where(SystemJob.owner_id == owner_id, SystemJob.status == JobStatus.SUCCEEDED)
        .order_by(SystemJob.completed_at.desc())
        .limit(1)
    )
    scheduled_tasks = list(
        await session.scalars(
            select(ScheduledTask)
            .where(ScheduledTask.owner_id == owner_id, ScheduledTask.enabled.is_(True))
            .order_by(ScheduledTask.next_run_at.asc())
        )
    )
    latest_discovery_job = await session.scalar(
        select(SystemJob)
        .where(SystemJob.owner_id == owner_id, SystemJob.job_type == JobType.DISCOVERY)
        .order_by(SystemJob.created_at.desc())
        .limit(1)
    )
    scheduler_runtime = await session.scalar(
        select(SchedulerRuntime).where(SchedulerRuntime.owner_id == owner_id)
    )
    daily_cost = await get_daily_committed_cost(session, user_id=owner_id, now=now)
    return {
        "discovered_today": discovered_today,
        "waiting_approval": waiting_approval,
        "pending_content_review": pending_content_review,
        "completed_today": completed_today,
        "daily_cost_cny": daily_cost,
        "daily_budget_cny": daily_budget_cny,
        "latest_job": latest_job,
        "scheduled_tasks": scheduled_tasks,
        "latest_discovery_job": latest_discovery_job,
        "scheduler_runtime": scheduler_runtime,
    }


async def latest_research_evidence(
    session: AsyncSession, report_id: str
) -> list[ResearchEvidence]:
    return list(
        await session.scalars(
            select(ResearchEvidence)
            .where(ResearchEvidence.report_id == report_id)
            .order_by(ResearchEvidence.created_at.asc())
        )
    )
