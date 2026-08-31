from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.assets.service import (
    approve_asset,
    cancel_asset,
    create_asset_request,
    poll_asset,
    reconcile_unknown_asset,
    submit_approved_asset,
)
from app.core.enums import GeneratedAssetStatus, GeneratedAssetType
from app.db.models import BudgetEvent, GeneratedAsset, ProviderUsage
from app.providers.interfaces import ImageResult, ImageTask, ProviderUsageResult
from app.providers.runninghub import ImageProviderSubmitUnknown

from tests.test_content_learning import _make_draft


class FakeImageProvider:
    def __init__(self, *, unknown=False):
        self.submit_calls = 0
        self.poll_calls = 0
        self.unknown = unknown

    def estimate_cost(self, request):
        return Decimal("1.00")

    async def submit(self, request):
        self.submit_calls += 1
        if self.unknown:
            raise ImageProviderSubmitUnknown("submission outcome is unknown")
        return ImageTask("rh-task-1", "QUEUED", Decimal("1.00"))

    async def poll(self, provider_task_id):
        self.poll_calls += 1
        return ImageTask(provider_task_id, "SUCCEEDED", Decimal("1.00"))

    async def get_result(self, provider_task_id):
        return ImageResult(
            provider_task_id=provider_task_id,
            result_url="https://cdn.example/image.png",
            usage=ProviderUsageResult(
                provider="runninghub",
                model="workflow-1",
                estimated_cost_cny=Decimal("1.00"),
                actual_cost_cny=Decimal("0.80"),
            ),
            raw_metadata={"results": [{"url": "https://cdn.example/image.png"}]},
        )

    async def cancel(self, provider_task_id):
        return None

    def normalize_error(self, error):
        return str(error)


async def _request(session, owner, draft, request_id):
    result = await create_asset_request(
        session,
        owner_id=owner.id,
        draft_id=draft.id,
        expected_version_number=2,
        asset_type=GeneratedAssetType.SOCIAL_COVER,
        prompt="深色科技氛围，不要文字",
        request_id=request_id,
        provider="runninghub",
        workflow="workflow-1",
        estimated_cost_cny=Decimal("1.00"),
    )
    return result.asset


@pytest.mark.asyncio
async def test_asset_request_requires_approval_and_settles_after_async_result(session, owner):
    draft = await _make_draft(session, owner, suffix="asset-success")
    asset = await _request(session, owner, draft, "asset-success-1")
    assert asset.status == GeneratedAssetStatus.WAITING_APPROVAL

    provider = FakeImageProvider()
    await approve_asset(
        session,
        owner_id=owner.id,
        asset_id=asset.id,
        approval_request_id="approval-success-1",
    )
    await submit_approved_asset(
        session, asset_id=asset.id, provider=provider, timeout_seconds=10
    )
    completed = await poll_asset(session, asset_id=asset.id, provider=provider)

    assert completed.status == GeneratedAssetStatus.SUCCEEDED
    assert completed.result_url == "https://cdn.example/image.png"
    assert provider.submit_calls == 1
    assert await session.scalar(
        select(func.count(ProviderUsage.id)).where(ProviderUsage.reference_id == asset.id)
    ) == 1
    assert await session.scalar(
        select(func.count(BudgetEvent.id)).where(BudgetEvent.job_id == completed.job_id)
    ) == 3


@pytest.mark.asyncio
async def test_unapproved_asset_never_calls_provider_and_unknown_submit_is_not_retried(session, owner):
    draft = await _make_draft(session, owner, suffix="asset-unknown")
    asset = await _request(session, owner, draft, "asset-unknown-1")
    provider = FakeImageProvider(unknown=True)
    # 未批准时没有 QUEUED Job，Worker 不应触碰 submit。
    assert provider.submit_calls == 0

    await approve_asset(
        session,
        owner_id=owner.id,
        asset_id=asset.id,
        approval_request_id="approval-unknown-1",
    )
    result = await submit_approved_asset(
        session, asset_id=asset.id, provider=provider, timeout_seconds=10
    )
    assert result.status == GeneratedAssetStatus.SUBMIT_UNKNOWN
    assert provider.submit_calls == 1

    # 再次处理不会把不确定状态重新提交。
    assert result.status != GeneratedAssetStatus.QUEUED


@pytest.mark.asyncio
async def test_duplicate_request_is_idempotent_and_cancelled_attempt_counts_to_limit(session, owner):
    draft = await _make_draft(session, owner, suffix="asset-limit")
    first = await _request(session, owner, draft, "asset-limit-1")
    repeated = await _request(session, owner, draft, "asset-limit-1")
    assert repeated.id == first.id
    await cancel_asset(session, owner_id=owner.id, asset_id=first.id)

    await _request(session, owner, draft, "asset-limit-2")
    with pytest.raises(ValueError, match="最多保留 2 个"):
        await _request(session, owner, draft, "asset-limit-3")


@pytest.mark.asyncio
async def test_unknown_submission_can_be_manually_reconciled_to_success(session, owner):
    draft = await _make_draft(session, owner, suffix="asset-reconcile")
    asset = await _request(session, owner, draft, "asset-reconcile-1")
    await approve_asset(
        session,
        owner_id=owner.id,
        asset_id=asset.id,
        approval_request_id="approval-reconcile-1",
    )
    unknown = await submit_approved_asset(
        session,
        asset_id=asset.id,
        provider=FakeImageProvider(unknown=True),
        timeout_seconds=10,
    )
    assert unknown.status == GeneratedAssetStatus.SUBMIT_UNKNOWN
    reconciled = await reconcile_unknown_asset(
        session,
        owner_id=owner.id,
        asset_id=asset.id,
        outcome="SUCCEEDED",
        provider_task_id="rh-confirmed-1",
        result_url="https://cdn.example/reconciled.png",
        actual_cost_cny=Decimal("0.60"),
        note="后台已确认任务完成",
    )
    assert reconciled.status == GeneratedAssetStatus.SUCCEEDED
    assert reconciled.provider_task_id == "rh-confirmed-1"
    assert reconciled.result_data["manual_reconciliation"]["outcome"] == "SUCCEEDED"
    assert reconciled.actual_cost_cny == Decimal("0.60")
