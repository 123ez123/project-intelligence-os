"""Phase 10 跨模块回归：用受控替身检查完整链路的身份和状态边界。"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.assets.service import (
    approve_asset,
    create_asset_request,
    submit_approved_asset,
)
from app.assets.worker import process_image_jobs
from app.core.enums import (
    BudgetEventType,
    CandidateStatus,
    GeneratedAssetStatus,
    GeneratedAssetType,
    JobStatus,
    JobType,
    SourceType,
)
from app.db.models import (
    BudgetEvent,
    ContentVersion,
    DiscoveryCandidate,
    GeneratedAsset,
    ProjectMetricSnapshot,
    ProviderUsage,
    ResearchReport,
    SystemJob,
)
from app.discovery.candidates import Candidate
from app.discovery.filters import FilterDecision
from app.discovery.persistence import persist_candidate
from app.jobs.service import create_job
from app.providers.interfaces import ImageSubmitRequest
from app.providers.runninghub import ImageProviderSubmitUnknown
from app.content.learning import save_user_edit

from tests.test_content_learning import _make_draft


NOW = datetime(2026, 8, 31, tzinfo=timezone.utc)


def _discovered_candidate(suffix: str) -> Candidate:
    return Candidate(
        source=SourceType.GITHUB,
        source_external_id=f"phase10-{suffix}",
        # 与 _make_draft 的固定项目 URL 对齐，验证的是跨模块身份传递，
        # 而不是让 URL 差异误触发第二个 Project。
        canonical_url=f"https://github.com/example/{suffix}",
        title=f"example/{suffix}",
        description="Phase 10 regression fixture",
        author="phase10",
        published_at=NOW,
        discovered_at=NOW,
        raw_metadata={"full_name": f"example/{suffix}"},
        stars=100,
        forks=8,
        open_issues=1,
        primary_language="Python",
        topics=("ai", "automation"),
        repository_created_at=NOW,
        repository_updated_at=NOW,
        last_commit_at=NOW,
    )


class UnknownImageProvider:
    """模拟提交请求已发出但结果不确定；测试禁止自动重试和错误释放预算。"""

    def __init__(self) -> None:
        self.submit_calls = 0

    async def submit(self, request: ImageSubmitRequest):
        self.submit_calls += 1
        raise ImageProviderSubmitUnknown("controlled submit timeout")

    def normalize_error(self, error: Exception) -> str:
        return str(error)


class NoCallProvider:
    """过期 SUBMITTING 任务不应再次触碰 Provider。"""

    async def submit(self, request):  # pragma: no cover - 被调用即说明回归失败
        raise AssertionError("stale SUBMITTING task must never be resubmitted")

    async def poll(self, provider_task_id):  # pragma: no cover
        raise AssertionError("stale SUBMITTING task must await manual reconciliation")


async def _image_request(session, owner, draft, request_id: str):
    result = await create_asset_request(
        session,
        owner_id=owner.id,
        draft_id=draft.id,
        expected_version_number=2,
        asset_type=GeneratedAssetType.SOCIAL_COVER,
        prompt="简洁的科技项目封面，不要文字",
        request_id=request_id,
        provider="runninghub",
        workflow="workflow-phase10",
        estimated_cost_cny=Decimal("1.00"),
    )
    return result.asset


@pytest.mark.asyncio
async def test_discovery_to_image_keeps_project_and_content_version_identity(
    session, owner
):
    """发现、研究、测试、内容和图片必须始终指向同一个项目与具体版本。"""

    draft = await _make_draft(session, owner, suffix="closed-loop")
    discovery_job = (
        await create_job(
            session,
            job_type=JobType.DISCOVERY,
            request_id="phase10-discovery-request",
            dedupe_key="phase10-discovery-dedupe",
            owner_id=owner.id,
        )
    ).job
    persisted = await persist_candidate(
        session,
        owner_id=owner.id,
        candidate=_discovered_candidate("closed-loop"),
        decision=FilterDecision(accepted=True),
        collection_job_id=discovery_job.id,
    )

    assert persisted.project_id == draft.project_id
    candidate = await session.scalar(select(DiscoveryCandidate))
    snapshot = await session.scalar(select(ProjectMetricSnapshot))
    report = await session.scalar(
        select(ResearchReport).where(ResearchReport.project_id == draft.project_id)
    )
    version = await session.scalar(
        select(ContentVersion).where(
            ContentVersion.draft_id == draft.id,
            ContentVersion.version_number == 2,
        )
    )
    asset = await _image_request(session, owner, draft, "phase10-identity-request")

    assert candidate is not None and candidate.status == CandidateStatus.PERSISTED
    assert snapshot is not None and snapshot.collection_job_id == discovery_job.id
    assert report is not None and report.project_id == draft.project_id
    assert version is not None
    assert asset.project_id == draft.project_id
    assert asset.content_draft_id == draft.id
    assert asset.content_version_id == version.id
    assert asset.source_version_number == version.version_number == 2

    # 内容一旦产生新版本，旧图片请求只能停在数据库里，不能再触发付费 Provider。
    await save_user_edit(
        session,
        owner_id=owner.id,
        draft_id=draft.id,
        title="更简洁的标题",
        body="只保留有证据的结论。",
        edit_request_id="phase10-edit-request",
        base_version_number=2,
    )
    with pytest.raises(ValueError, match="内容版本已更新"):
        await create_asset_request(
            session,
            owner_id=owner.id,
            draft_id=draft.id,
            expected_version_number=2,
            asset_type=GeneratedAssetType.PROJECT_HEADER,
            prompt="旧版本项目头图",
            request_id="phase10-stale-request",
            provider="runninghub",
            workflow="workflow-phase10",
            estimated_cost_cny=Decimal("1.00"),
        )

    await approve_asset(
        session,
        owner_id=owner.id,
        asset_id=asset.id,
        approval_request_id="phase10-approval-after-edit",
    )
    stale = await submit_approved_asset(
        session,
        asset_id=asset.id,
        provider=UnknownImageProvider(),
        timeout_seconds=10,
    )

    await session.refresh(asset)
    assert stale.status == GeneratedAssetStatus.FAILED
    assert asset.status == GeneratedAssetStatus.FAILED
    assert asset.error_code == "STALE_CONTENT_VERSION"


@pytest.mark.asyncio
async def test_approved_unknown_image_submission_keeps_reservation_and_is_not_retried(
    session, owner
):
    draft = await _make_draft(session, owner, suffix="unknown-budget")
    asset = await _image_request(session, owner, draft, "phase10-unknown-request")
    await approve_asset(
        session,
        owner_id=owner.id,
        asset_id=asset.id,
        approval_request_id="phase10-unknown-approval",
    )

    provider = UnknownImageProvider()
    submitted = await submit_approved_asset(
        session, asset_id=asset.id, provider=provider, timeout_seconds=10
    )
    repeated = await process_image_jobs(
        session,
        provider=provider,
        timeout_seconds=10,
    )
    events = list(
        await session.scalars(
            select(BudgetEvent)
            .where(BudgetEvent.job_id == submitted.job_id)
            .order_by(BudgetEvent.created_at)
        )
    )

    assert submitted.status == GeneratedAssetStatus.SUBMIT_UNKNOWN
    assert provider.submit_calls == 1
    assert repeated.submitted == 0
    assert repeated.submit_unknown == 0
    # 提交结果不明时保留 RESERVED，避免把可能已经产生的 GPU 费用释放掉。
    assert [event.event_type for event in events] == [BudgetEventType.RESERVED]
    assert await session.scalar(
        select(ProviderUsage.id).where(ProviderUsage.reference_id == submitted.id)
    ) is None


@pytest.mark.asyncio
async def test_worker_converges_stale_submitting_to_manual_reconciliation(session, owner):
    """Worker 重启发现残留 SUBMITTING 时只能转未知，不得二次付费。"""

    draft = await _make_draft(session, owner, suffix="stale-submit")
    asset = await _image_request(session, owner, draft, "phase10-stale-submit-request")
    await approve_asset(
        session,
        owner_id=owner.id,
        asset_id=asset.id,
        approval_request_id="phase10-stale-submit-approval",
    )
    job = await session.get(SystemJob, asset.job_id)
    assert job is not None

    # 直接构造“进程在提交阶段崩溃”的持久状态，避免真实网络调用。
    asset.status = GeneratedAssetStatus.SUBMITTING
    asset.provider_task_id = None
    asset.updated_at = datetime.now(timezone.utc) - timedelta(hours=1)
    job.status = JobStatus.RUNNING
    await session.commit()

    summary = await process_image_jobs(
        session,
        provider=NoCallProvider(),
        timeout_seconds=10,
        stale_submit_seconds=60,
    )
    await session.refresh(asset)
    await session.refresh(job)

    assert summary.submit_unknown == 1
    assert asset.status == GeneratedAssetStatus.SUBMIT_UNKNOWN
    assert job.status == JobStatus.FAILED
    assert job.error_code == "SUBMIT_UNKNOWN"
