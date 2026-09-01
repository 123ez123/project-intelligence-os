from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ContentDraftStatus, ContentQualityStatus, JobStatus, JobType
from app.db.models import (
    ContentDraft,
    ContentVersion,
    GeneratedAsset,
    PersonaLearningEvent,
    PersonaProfile,
    Project,
    ResearchReport,
    SystemJob,
    TestRun,
)
from app.content.learning import assert_current_version_fact_boundary


@dataclass(frozen=True)
class ContentProjectOption:
    project: Project
    test_run: TestRun


@dataclass(frozen=True)
class ContentQueueItem:
    job: SystemJob
    project_title: str
    evidence_saved: bool


@dataclass(frozen=True)
class ContentDraftItem:
    draft: ContentDraft
    project_title: str


@dataclass(frozen=True)
class ContentDraftDetailItem:
    draft: ContentDraft
    project_title: str
    versions: list[ContentVersion]
    learning_events: list[PersonaLearningEvent]
    generated_assets: list[GeneratedAsset]


@dataclass(frozen=True)
class ContentWorkspaceSnapshot:
    initialized: bool
    projects: list[ContentProjectOption]
    queue: list[ContentQueueItem]
    drafts: list[ContentDraftItem]


async def load_content_workspace(
    session: AsyncSession, *, owner_id: str
) -> ContentWorkspaceSnapshot:
    initialized = await session.scalar(
        select(PersonaProfile.id).where(PersonaProfile.owner_id == owner_id)
    )
    projects = list(
        await session.scalars(
            select(Project).where(Project.owner_id == owner_id).order_by(Project.updated_at.desc()).limit(100)
        )
    )
    options: list[ContentProjectOption] = []
    project_by_id = {item.id: item for item in projects}
    for project in projects:
        report_id = await session.scalar(
            select(ResearchReport.id)
            .join(SystemJob, SystemJob.id == ResearchReport.job_id)
            .where(
                ResearchReport.project_id == project.id,
                SystemJob.owner_id == owner_id,
            )
            .order_by(ResearchReport.created_at.desc())
            .limit(1)
        )
        test_run = await session.scalar(
            select(TestRun).where(
                TestRun.project_id == project.id,
                TestRun.owner_id == owner_id,
                TestRun.status == JobStatus.SUCCEEDED,
            )
            .order_by(TestRun.completed_at.desc(), TestRun.created_at.desc())
            .limit(1)
        )
        if report_id is not None and test_run is not None and initialized is not None:
            options.append(ContentProjectOption(project=project, test_run=test_run))

    jobs = list(
        await session.scalars(
            select(SystemJob)
            .where(
                SystemJob.owner_id == owner_id,
                SystemJob.job_type == JobType.CONTENT,
                SystemJob.status.in_([
                    JobStatus.QUEUED,
                    JobStatus.RUNNING,
                    JobStatus.WAITING_APPROVAL,
                    JobStatus.FAILED,
                ]),
            )
            .order_by(SystemJob.created_at.desc())
            .limit(50)
        )
    )
    draft_job_ids = (
        set(
            await session.scalars(
                select(ContentDraft.job_id).where(
                    ContentDraft.job_id.in_([item.id for item in jobs])
                )
            )
        )
        if jobs
        else set()
    )
    queue = [
        ContentQueueItem(
            job=job,
            project_title=project_by_id.get(str(job.payload.get("project_id"))).title
            if project_by_id.get(str(job.payload.get("project_id")))
            else "项目已不存在",
            evidence_saved=job.id in draft_job_ids,
        )
        for job in jobs
        if job.payload.get("kind") == "CONTENT_DRAFT"
    ]
    draft_rows = list(
        await session.execute(
            select(ContentDraft, Project.title)
            .join(Project, Project.id == ContentDraft.project_id)
            .where(ContentDraft.owner_id == owner_id, Project.owner_id == owner_id)
            .order_by(ContentDraft.updated_at.desc())
            .limit(100)
        )
    )
    return ContentWorkspaceSnapshot(
        initialized=initialized is not None,
        projects=options,
        queue=queue,
        drafts=[ContentDraftItem(draft=row[0], project_title=row[1]) for row in draft_rows],
    )


async def load_owned_draft(
    session: AsyncSession, *, owner_id: str, draft_id: str
) -> ContentDraftItem | None:
    row = (
        await session.execute(
            select(ContentDraft, Project.title)
            .join(Project, Project.id == ContentDraft.project_id)
            .where(
                ContentDraft.id == draft_id,
                ContentDraft.owner_id == owner_id,
                Project.owner_id == owner_id,
            )
        )
    ).first()
    return ContentDraftItem(draft=row[0], project_title=row[1]) if row else None


async def load_owned_draft_detail(
    session: AsyncSession, *, owner_id: str, draft_id: str
) -> ContentDraftDetailItem | None:
    item = await load_owned_draft(session, owner_id=owner_id, draft_id=draft_id)
    if item is None:
        return None
    versions = list(
        await session.scalars(
            select(ContentVersion)
            .where(ContentVersion.draft_id == draft_id, ContentVersion.owner_id == owner_id)
            .order_by(ContentVersion.version_number.asc())
        )
    )
    events = list(
        await session.scalars(
            select(PersonaLearningEvent)
            .where(
                PersonaLearningEvent.draft_id == draft_id,
                PersonaLearningEvent.owner_id == owner_id,
            )
            .order_by(PersonaLearningEvent.created_at.asc())
        )
    )
    assets = list(
        await session.scalars(
            select(GeneratedAsset)
            .where(
                GeneratedAsset.content_draft_id == draft_id,
                GeneratedAsset.owner_id == owner_id,
            )
            .order_by(GeneratedAsset.created_at.desc())
        )
    )
    return ContentDraftDetailItem(
        draft=item.draft,
        project_title=item.project_title,
        versions=versions,
        learning_events=events,
        generated_assets=assets,
    )


async def mark_draft_ready(
    session: AsyncSession, *, owner_id: str, draft_id: str, expected_version_number: int
) -> ContentDraft:
    draft = await session.scalar(
        select(ContentDraft)
        .where(ContentDraft.id == draft_id, ContentDraft.owner_id == owner_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if draft is None:
        raise ValueError("Content draft does not exist")
    if draft.current_version_number != expected_version_number:
        raise ValueError("草稿已有新版本，请重新读取后再确认。")
    if draft.quality_status != ContentQualityStatus.PASSED:
        raise ValueError("质量门未通过的草稿不能标记为 Ready")
    if draft.status == ContentDraftStatus.PUBLISHED:
        raise ValueError("Published content cannot return to the review inbox")
    await assert_current_version_fact_boundary(
        session,
        owner_id=owner_id,
        draft_id=draft_id,
    )
    draft.status = ContentDraftStatus.READY
    draft.ready_version_number = draft.current_version_number
    await session.commit()
    await session.refresh(draft)
    return draft
