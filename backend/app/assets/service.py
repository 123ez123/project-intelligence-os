from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlparse

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.budget.service import release_budget, settle_budget
from app.core.enums import (
    BudgetEventType,
    GeneratedAssetStatus,
    GeneratedAssetType,
    JobStatus,
    JobType,
)
from app.db.models import (
    BudgetEvent,
    ContentDraft,
    ContentVersion,
    GeneratedAsset,
    ProviderUsage,
    SystemJob,
)
from app.providers.interfaces import ImageProvider, ImageSubmitRequest
from app.providers.runninghub import (
    ImageProviderError,
    ImageProviderSubmitUnknown,
    ImageProviderTaskFailed,
)


MAX_ASSET_CANDIDATES_PER_VERSION = 2
MAX_POLL_PROVIDER_ERRORS = 3


@dataclass(frozen=True)
class AssetCreationResult:
    asset: GeneratedAsset
    created: bool


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


async def create_asset_request(
    session: AsyncSession,
    *,
    owner_id: str,
    draft_id: str,
    expected_version_number: int,
    asset_type: GeneratedAssetType,
    prompt: str,
    request_id: str,
    provider: str,
    workflow: str | None,
    estimated_cost_cny: Decimal,
    max_retries: int = 0,
) -> AssetCreationResult:
    """只登记申请，不调用 Provider。

    生图属于 GPU/付费行为，即使供应商估价暂时为 0，也不能绕过人工批准，
    所以新资产与 Job 都直接进入 WAITING_APPROVAL。
    """

    clean_prompt = prompt.strip()
    if not clean_prompt:
        raise ValueError("Image prompt is required")
    if len(clean_prompt) > 20_000:
        raise ValueError("Image prompt is too long")
    if estimated_cost_cny < 0:
        raise ValueError("Estimated image cost cannot be negative")

    existing = await session.scalar(
        select(GeneratedAsset).where(
            GeneratedAsset.owner_id == owner_id,
            GeneratedAsset.request_id == request_id,
        )
    )
    if existing is not None:
        if (
            existing.content_draft_id != draft_id
            or existing.source_version_number != expected_version_number
            or existing.asset_type != asset_type
            or existing.prompt != clean_prompt
        ):
            raise ValueError("Image request id was reused with different input")
        return AssetCreationResult(asset=existing, created=False)

    # PostgreSQL 上锁草稿行，把版本检查和“最多 2 个候选”计数放在同一临界区。
    draft = await session.scalar(
        select(ContentDraft)
        .where(ContentDraft.id == draft_id, ContentDraft.owner_id == owner_id)
        .with_for_update()
    )
    if draft is None:
        raise ValueError("Content draft does not exist")
    if draft.current_version_number != expected_version_number:
        raise ValueError("内容版本已更新，请刷新后再生成图片")
    version = await session.scalar(
        select(ContentVersion).where(
            ContentVersion.draft_id == draft.id,
            ContentVersion.version_number == expected_version_number,
        )
    )
    if version is None:
        raise ValueError("Content version does not exist")
    count = await session.scalar(
        select(func.count(GeneratedAsset.id)).where(
            GeneratedAsset.content_draft_id == draft.id,
            GeneratedAsset.source_version_number == expected_version_number,
        )
    )
    if int(count or 0) >= MAX_ASSET_CANDIDATES_PER_VERSION:
        raise ValueError("同一内容版本最多保留 2 个图片候选")

    job = SystemJob(
        owner_id=owner_id,
        job_type=JobType.IMAGE,
        status=JobStatus.WAITING_APPROVAL,
        request_id=request_id,
        dedupe_key=f"image:{draft.id}:v{expected_version_number}:{request_id}",
        payload={
            "content_draft_id": draft.id,
            "content_version_id": version.id,
            "source_version_number": expected_version_number,
            "asset_type": asset_type.value,
        },
        max_retries=max_retries,
        estimated_cost_cny=estimated_cost_cny,
        error_code="GPU_APPROVAL_REQUIRED",
        error_message="GPU automatic budget is ¥0; explicit approval is required.",
    )
    # 先 flush Job 取得数据库主键，再把它写进资产；两者仍在同一事务中提交。
    # 否则没有 ORM relationship 时，asset.job_id 可能在 SQLite 上保持 NULL。
    session.add(job)
    await session.flush()
    asset = GeneratedAsset(
        owner_id=owner_id,
        project_id=draft.project_id,
        content_draft_id=draft.id,
        content_version_id=version.id,
        job_id=job.id,
        source_version_number=expected_version_number,
        asset_type=asset_type,
        provider=provider,
        workflow=workflow,
        request_id=request_id,
        prompt=clean_prompt,
        status=GeneratedAssetStatus.WAITING_APPROVAL,
        estimated_cost_cny=estimated_cost_cny,
    )
    session.add(asset)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(
            select(GeneratedAsset).where(
                GeneratedAsset.owner_id == owner_id,
                GeneratedAsset.request_id == request_id,
            )
        )
        if existing is None:
            raise
        return AssetCreationResult(asset=existing, created=False)
    await session.refresh(asset)
    return AssetCreationResult(asset=asset, created=True)


async def approve_asset(
    session: AsyncSession,
    *,
    owner_id: str,
    asset_id: str,
    approval_request_id: str,
) -> GeneratedAsset:
    if not approval_request_id.strip():
        raise ValueError("Approval request id is required")
    asset = await _owned_asset(session, owner_id=owner_id, asset_id=asset_id, lock=True)
    if asset.status == GeneratedAssetStatus.QUEUED:
        if asset.approval_request_id == approval_request_id:
            return asset
        raise ValueError("Asset was already approved by another request")
    if asset.status != GeneratedAssetStatus.WAITING_APPROVAL:
        raise ValueError(f"Asset in {asset.status.value} cannot be approved")
    job = await session.get(SystemJob, asset.job_id)
    if job is None or job.status != JobStatus.WAITING_APPROVAL:
        raise ValueError("Image job is not waiting for approval")
    reused = await session.scalar(
        select(GeneratedAsset.id).where(
            GeneratedAsset.owner_id == owner_id,
            GeneratedAsset.approval_request_id == approval_request_id,
            GeneratedAsset.id != asset.id,
        )
    )
    if reused is not None:
        raise ValueError("Approval request id was already used for another asset")
    asset.status = GeneratedAssetStatus.QUEUED
    asset.approval_request_id = approval_request_id
    asset.approved_at = utc_now()
    job.status = JobStatus.QUEUED
    job.payload = {**job.payload, "approval_request_id": approval_request_id}
    job.error_code = None
    job.error_message = None
    await session.commit()
    await session.refresh(asset)
    return asset


async def submit_approved_asset(
    session: AsyncSession,
    *,
    asset_id: str,
    provider: ImageProvider,
    timeout_seconds: int,
) -> GeneratedAsset:
    asset = await session.get(GeneratedAsset, asset_id)
    if asset is None:
        raise ValueError("Generated asset does not exist")
    if asset.provider_task_id:
        return asset
    job = await session.get(SystemJob, asset.job_id)
    if job is None:
        raise ValueError("Image job does not exist")
    if asset.approved_at is None or not asset.approval_request_id:
        raise ValueError("Image request has not been explicitly approved")
    draft = await session.get(ContentDraft, asset.content_draft_id)
    if draft is None or draft.current_version_number != asset.source_version_number:
        # 版本过期后不能继续留在 QUEUED，否则每轮 Worker 都会再次撞到同一个错误。
        # 这里没有做预算预留，因此安全收敛为 FAILED，不触碰 Provider。
        asset.status = GeneratedAssetStatus.FAILED
        asset.error_code = "STALE_CONTENT_VERSION"
        asset.error_message = "内容版本已更新，旧版本图片请求不会提交。"
        asset.completed_at = utc_now()
        job.status = JobStatus.FAILED
        job.error_code = asset.error_code
        job.error_message = asset.error_message
        job.completed_at = asset.completed_at
        await session.commit()
        await session.refresh(asset)
        return asset

    # 条件 UPDATE 是付费幂等的最后一道闸门：多个 worker 同时看到 QUEUED 时，
    # 只有一个能把资产改为 SUBMITTING，失败者绝不能调用远端。
    claimed = await session.execute(
        update(GeneratedAsset)
        .where(
            GeneratedAsset.id == asset.id,
            GeneratedAsset.status == GeneratedAssetStatus.QUEUED,
        )
        .values(status=GeneratedAssetStatus.SUBMITTING)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        await session.rollback()
        return await session.get(GeneratedAsset, asset_id)
    job_claimed = await session.execute(
        update(SystemJob)
        .where(SystemJob.id == job.id, SystemJob.status == JobStatus.QUEUED)
        .values(status=JobStatus.RUNNING, started_at=utc_now())
        .execution_options(synchronize_session=False)
    )
    if job_claimed.rowcount != 1:
        await session.rollback()
        return await session.get(GeneratedAsset, asset_id)
    session.add(
        BudgetEvent(
            user_id=asset.owner_id,
            job_id=job.id,
            event_type=BudgetEventType.RESERVED,
            amount_cny=asset.estimated_cost_cny,
            reason="User approved this exact GPU image request",
        )
    )
    await session.commit()
    asset = await session.get(GeneratedAsset, asset_id, populate_existing=True)
    job = await session.get(SystemJob, asset.job_id, populate_existing=True)

    try:
        task = await provider.submit(
            ImageSubmitRequest(
                prompt=asset.prompt,
                workflow=asset.workflow,
                timeout_seconds=timeout_seconds,
                metadata={},
            )
        )
    except ImageProviderSubmitUnknown as exc:
        asset.status = GeneratedAssetStatus.SUBMIT_UNKNOWN
        asset.error_code = "SUBMIT_UNKNOWN"
        asset.error_message = provider.normalize_error(exc)
        job.status = JobStatus.FAILED
        job.error_code = "SUBMIT_UNKNOWN"
        job.error_message = asset.error_message
        job.completed_at = utc_now()
        # 结果不明时保留预算占用，避免把可能已产生的费用误当免费失败。
        await session.commit()
        return asset
    except Exception as exc:
        asset.status = GeneratedAssetStatus.FAILED
        asset.error_code = _provider_error_code(exc)
        asset.error_message = provider.normalize_error(exc)
        asset.completed_at = utc_now()
        job.status = JobStatus.FAILED
        job.error_code = asset.error_code
        job.error_message = asset.error_message
        job.completed_at = asset.completed_at
        release_budget(
            session,
            user_id=asset.owner_id,
            job_id=job.id,
            reserved_cny=asset.estimated_cost_cny,
            reason="Image submission was definitively rejected",
        )
        await session.commit()
        return asset

    asset.provider_task_id = task.provider_task_id
    if task.status == "SUBMIT_UNKNOWN":
        asset.status = GeneratedAssetStatus.SUBMIT_UNKNOWN
        asset.error_code = "SUBMIT_UNKNOWN"
        asset.error_message = "Provider 已返回任务 ID，但任务状态无法识别；请人工核对。"
        job.status = JobStatus.FAILED
        job.error_code = asset.error_code
        job.error_message = asset.error_message
        job.completed_at = utc_now()
        # 任务 ID 已存在，保留 RESERVED，不把可能已产生的费用释放掉。
        await session.commit()
        await session.refresh(asset)
        return asset
    asset.status = GeneratedAssetStatus.RUNNING
    asset.submitted_at = utc_now()
    asset.error_code = None
    asset.error_message = None
    await session.commit()
    await session.refresh(asset)
    return asset


async def poll_asset(
    session: AsyncSession, *, asset_id: str, provider: ImageProvider
) -> GeneratedAsset:
    asset = await session.get(GeneratedAsset, asset_id)
    if asset is None or not asset.provider_task_id:
        raise ValueError("Asset has no submitted provider task")
    if asset.status not in {
        GeneratedAssetStatus.RUNNING,
        GeneratedAssetStatus.SUBMITTING,
        GeneratedAssetStatus.CANCEL_REQUESTED,
    }:
        return asset
    try:
        task = await provider.poll(asset.provider_task_id)
        if task.status == "SUCCEEDED":
            result = await provider.get_result(asset.provider_task_id)
            return await _complete_asset(session, asset=asset, result=result)
        if task.status == "CANCELLED":
            return await _mark_cancelled(session, asset=asset)
        if asset.status == GeneratedAssetStatus.CANCEL_REQUESTED:
            return asset
        # 只允许把仍然是 RUNNING 的行保持为 RUNNING；如果取消请求已先落库，
        # 条件更新会失败并重新读取，避免旧 poller 覆盖 CANCEL_REQUESTED。
        kept_running = await session.execute(
            update(GeneratedAsset)
            .where(
                GeneratedAsset.id == asset.id,
                GeneratedAsset.status == GeneratedAssetStatus.RUNNING,
            )
            .values(status=GeneratedAssetStatus.RUNNING)
            .execution_options(synchronize_session=False)
        )
        if kept_running.rowcount != 1:
            await session.rollback()
            return await session.get(GeneratedAsset, asset.id, populate_existing=True)
        await session.commit()
        return await session.get(GeneratedAsset, asset.id, populate_existing=True)
    except ImageProviderTaskFailed as exc:
        if asset.status == GeneratedAssetStatus.CANCEL_REQUESTED:
            return await _mark_cancelled(session, asset=asset)
        return await _mark_provider_failed(
            session, asset=asset, provider=provider, error=exc
        )
    except ImageProviderError as exc:
        # 网络/限流/坏响应先保留 RUNNING，累计到上限后才失败收敛；Worker 不因单个任务
        # 的 Provider 异常中断整批。错误计数放在结果元数据，便于人工排查。
        attempts = int((asset.result_data or {}).get("poll_error_count", 0)) + 1
        asset.result_data = {**(asset.result_data or {}), "poll_error_count": attempts}
        asset.error_code = _provider_error_code(exc)
        asset.error_message = provider.normalize_error(exc)
        if attempts >= MAX_POLL_PROVIDER_ERRORS and asset.status != GeneratedAssetStatus.CANCEL_REQUESTED:
            return await _mark_provider_failed(
                session, asset=asset, provider=provider, error=exc
            )
        await session.commit()
        await session.refresh(asset)
        return asset


async def cancel_asset(
    session: AsyncSession,
    *,
    owner_id: str,
    asset_id: str,
    provider: ImageProvider | None = None,
) -> GeneratedAsset:
    asset = await _owned_asset(session, owner_id=owner_id, asset_id=asset_id, lock=True)
    if asset.status == GeneratedAssetStatus.CANCELLED:
        return asset
    if asset.status in {
        GeneratedAssetStatus.WAITING_APPROVAL,
        GeneratedAssetStatus.QUEUED,
        GeneratedAssetStatus.REQUESTED,
    }:
        return await _mark_cancelled(session, asset=asset)
    if asset.status == GeneratedAssetStatus.CANCEL_REQUESTED:
        return asset
    if asset.status != GeneratedAssetStatus.RUNNING or not asset.provider_task_id:
        raise ValueError(f"Asset in {asset.status.value} cannot be cancelled automatically")
    if provider is None:
        raise ValueError("Image provider is required to cancel a submitted task")
    # 先保存取消意图，避免 cancel 与另一个 poller 的终态写入互相覆盖。
    requested = await session.execute(
        update(GeneratedAsset)
        .where(
            GeneratedAsset.id == asset.id,
            GeneratedAsset.status == GeneratedAssetStatus.RUNNING,
        )
        .values(status=GeneratedAssetStatus.CANCEL_REQUESTED)
        .execution_options(synchronize_session=False)
    )
    if requested.rowcount != 1:
        await session.rollback()
        return await session.get(GeneratedAsset, asset.id, populate_existing=True)
    await session.commit()
    asset = await session.get(GeneratedAsset, asset.id, populate_existing=True)
    await provider.cancel(asset.provider_task_id)
    # 官方 V2 状态没有 CANCELLED，ACK 只表示取消请求已接收。保持预算预留，
    # 后续查询 FAILED/NOT_FOUND 才确认取消；若已 SUCCESS 则照常保存结果和成本。
    try:
        checked = await provider.poll(asset.provider_task_id)
    except ImageProviderTaskFailed:
        return await _mark_cancelled(session, asset=asset)
    if checked.status == "SUCCEEDED":
        result = await provider.get_result(asset.provider_task_id)
        return await _complete_asset(session, asset=asset, result=result)
    return asset


async def reconcile_unknown_asset(
    session: AsyncSession,
    *,
    owner_id: str,
    asset_id: str,
    outcome: str,
    provider_task_id: str | None = None,
    result_url: str | None = None,
    actual_cost_cny: Decimal | None = None,
    note: str = "",
) -> GeneratedAsset:
    """保存人工核对结果，解除 SUBMIT_UNKNOWN 的永久悬挂状态。

    只有人工确认过的任务才能进入此入口；RUNNING 会重新交给只读轮询，
    终态则一次性结算预算并写入 ProviderUsage。未知真实账单时按预估成本保守记账。
    """

    if outcome not in {"RUNNING", "SUCCEEDED", "FAILED", "CANCELLED"}:
        raise ValueError("不支持的人工核对结果")
    if actual_cost_cny is not None and actual_cost_cny < 0:
        raise ValueError("实际成本不能为负数")
    asset = await _owned_asset(session, owner_id=owner_id, asset_id=asset_id, lock=True)
    if asset.status != GeneratedAssetStatus.SUBMIT_UNKNOWN:
        raise ValueError("只有 SUBMIT_UNKNOWN 图片任务需要人工核对")
    clean_task_id = (provider_task_id or asset.provider_task_id or "").strip()
    if outcome == "RUNNING" and not clean_task_id:
        raise ValueError("RUNNING 核对结果必须提供 Provider task id")
    if outcome == "SUCCEEDED":
        if not clean_task_id or not result_url:
            raise ValueError("SUCCEEDED 核对结果必须提供 task id 和结果 URL")
        parsed = urlparse(result_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("结果 URL 必须是 HTTPS")
    if clean_task_id:
        asset.provider_task_id = clean_task_id
    reconciliation = {
        "outcome": outcome,
        "note": note.strip()[:2_000],
        "provider_task_id": clean_task_id or None,
        "actual_cost_cny": str(actual_cost_cny) if actual_cost_cny is not None else None,
        "reconciled_at": utc_now().isoformat(),
    }
    asset.result_data = {**(asset.result_data or {}), "manual_reconciliation": reconciliation}
    if outcome == "RUNNING":
        asset.status = GeneratedAssetStatus.RUNNING
        asset.error_code = None
        asset.error_message = None
        job = await session.get(SystemJob, asset.job_id)
        if job is not None:
            job.status = JobStatus.RUNNING
            job.error_code = None
            job.error_message = None
        await session.commit()
        await session.refresh(asset)
        return asset

    asset.status = (
        GeneratedAssetStatus.SUCCEEDED
        if outcome == "SUCCEEDED"
        else GeneratedAssetStatus.CANCELLED
        if outcome == "CANCELLED"
        else GeneratedAssetStatus.FAILED
    )
    asset.result_url = result_url if outcome == "SUCCEEDED" else None
    asset.actual_cost_cny = actual_cost_cny
    asset.completed_at = utc_now()
    asset.error_code = None if outcome in {"SUCCEEDED", "CANCELLED"} else "MANUAL_RECONCILIATION_FAILED"
    asset.error_message = note.strip()[:2_000] or None
    job = await session.get(SystemJob, asset.job_id)
    if job is not None:
        consumed = actual_cost_cny if actual_cost_cny is not None else asset.estimated_cost_cny
        job.status = (
            JobStatus.SUCCEEDED if outcome == "SUCCEEDED" else
            JobStatus.CANCELLED if outcome == "CANCELLED" else JobStatus.FAILED
        )
        job.actual_cost_cny = consumed
        job.completed_at = asset.completed_at
        job.error_code = asset.error_code
        job.error_message = asset.error_message
        if outcome == "SUCCEEDED":
            job.result = {
                "asset_id": asset.id,
                "provider_task_id": asset.provider_task_id,
                "result_url": asset.result_url,
            }
        settle_budget(
            session,
            user_id=asset.owner_id,
            job_id=job.id,
            reserved_cny=asset.estimated_cost_cny,
            consumed_cny=consumed,
        )
        session.add(
            ProviderUsage(
                user_id=asset.owner_id,
                provider=asset.provider,
                model=asset.workflow,
                input_tokens=None,
                output_tokens=None,
                request_count=1,
                estimated_cost_cny=asset.estimated_cost_cny,
                actual_cost_cny=actual_cost_cny,
                reference_type="generated_asset_manual_reconciliation",
                reference_id=asset.id,
            )
        )
    await session.commit()
    await session.refresh(asset)
    return asset


async def _complete_asset(session: AsyncSession, *, asset: GeneratedAsset, result) -> GeneratedAsset:
    now = utc_now()
    actual = result.usage.actual_cost_cny
    consumed = actual if actual is not None else asset.estimated_cost_cny
    claimed = await session.execute(
        update(GeneratedAsset)
        .where(
            GeneratedAsset.id == asset.id,
            GeneratedAsset.status.in_(
                [GeneratedAssetStatus.RUNNING, GeneratedAssetStatus.CANCEL_REQUESTED]
            ),
        )
        .values(status=GeneratedAssetStatus.SUCCEEDED)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        await session.rollback()
        return await session.get(GeneratedAsset, asset.id, populate_existing=True)
    await session.flush()
    asset = await session.get(GeneratedAsset, asset.id, populate_existing=True)
    asset.result_url = result.result_url
    asset.result_data = dict(result.raw_metadata)
    asset.actual_cost_cny = actual
    asset.completed_at = now
    job = await session.get(SystemJob, asset.job_id)
    if job is None:
        raise ValueError("Image job does not exist")
    job.status = JobStatus.SUCCEEDED
    job.result = {
        "asset_id": asset.id,
        "provider_task_id": asset.provider_task_id,
        "result_url": asset.result_url,
    }
    job.actual_cost_cny = consumed
    job.completed_at = now
    session.add(
        ProviderUsage(
            user_id=asset.owner_id,
            provider=result.usage.provider,
            model=result.usage.model,
            input_tokens=None,
            output_tokens=None,
            request_count=result.usage.request_count,
            estimated_cost_cny=result.usage.estimated_cost_cny,
            actual_cost_cny=actual,
            reference_type="generated_asset",
            reference_id=asset.id,
        )
    )
    settle_budget(
        session,
        user_id=asset.owner_id,
        job_id=job.id,
        reserved_cny=asset.estimated_cost_cny,
        consumed_cny=consumed,
    )
    await session.commit()
    await session.refresh(asset)
    return asset


async def _mark_cancelled(session: AsyncSession, *, asset: GeneratedAsset) -> GeneratedAsset:
    prior_status = asset.status
    claimed = await session.execute(
        update(GeneratedAsset)
        .where(
            GeneratedAsset.id == asset.id,
            GeneratedAsset.status.in_(
                [
                    GeneratedAssetStatus.REQUESTED,
                    GeneratedAssetStatus.WAITING_APPROVAL,
                    GeneratedAssetStatus.QUEUED,
                    GeneratedAssetStatus.RUNNING,
                    GeneratedAssetStatus.CANCEL_REQUESTED,
                ]
            ),
        )
        .values(status=GeneratedAssetStatus.CANCELLED, completed_at=utc_now())
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        await session.rollback()
        return await session.get(GeneratedAsset, asset.id, populate_existing=True)
    await session.flush()
    asset = await session.get(GeneratedAsset, asset.id, populate_existing=True)
    asset.completed_at = utc_now()
    job = await session.get(SystemJob, asset.job_id)
    if job is not None:
        if prior_status in {
            GeneratedAssetStatus.RUNNING,
            GeneratedAssetStatus.CANCEL_REQUESTED,
        } and asset.provider_task_id:
            # 已提交到 GPU 后即使取消成功，也可能已产生费用。账单未知时按估价
            # 保守结算，后续拿到真实账单可再用 ADJUSTED 校正。
            settle_budget(
                session,
                user_id=asset.owner_id,
                job_id=job.id,
                reserved_cny=asset.estimated_cost_cny,
                consumed_cny=asset.estimated_cost_cny,
            )
            session.add(
                ProviderUsage(
                    user_id=asset.owner_id,
                    provider=asset.provider,
                    model=asset.workflow,
                    input_tokens=None,
                    output_tokens=None,
                    request_count=1,
                    estimated_cost_cny=asset.estimated_cost_cny,
                    actual_cost_cny=None,
                    reference_type="generated_asset",
                    reference_id=asset.id,
                )
            )
            job.actual_cost_cny = asset.estimated_cost_cny
        job.status = JobStatus.CANCELLED
        job.completed_at = asset.completed_at
        job.error_code = None
        job.error_message = None
    await session.commit()
    await session.refresh(asset)
    return asset


async def _mark_provider_failed(
    session: AsyncSession,
    *,
    asset: GeneratedAsset,
    provider: ImageProvider,
    error: Exception,
) -> GeneratedAsset:
    # 失败也使用条件更新，避免旧 poller 把已经取消或完成的任务改回 FAILED。
    claimed = await session.execute(
        update(GeneratedAsset)
        .where(
            GeneratedAsset.id == asset.id,
            GeneratedAsset.status == GeneratedAssetStatus.RUNNING,
        )
        .values(
            status=GeneratedAssetStatus.FAILED,
            error_code=_provider_error_code(error),
            error_message=provider.normalize_error(error),
            completed_at=utc_now(),
        )
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        await session.rollback()
        current = await session.get(GeneratedAsset, asset.id, populate_existing=True)
        if current is None:
            raise ValueError("Generated asset disappeared while handling provider failure")
        return current
    await session.flush()
    asset = await session.get(GeneratedAsset, asset.id, populate_existing=True)
    job = await session.get(SystemJob, asset.job_id)
    if job is not None:
        job.status = JobStatus.FAILED
        job.error_code = asset.error_code
        job.error_message = asset.error_message
        job.completed_at = asset.completed_at
        # 已提交任务可能产生费用，保留预留等待账单/人工调整，不能假装免费。
    await session.commit()
    await session.refresh(asset)
    return asset


async def _owned_asset(
    session: AsyncSession, *, owner_id: str, asset_id: str, lock: bool
) -> GeneratedAsset:
    query = select(GeneratedAsset).where(
        GeneratedAsset.id == asset_id, GeneratedAsset.owner_id == owner_id
    )
    if lock:
        query = query.with_for_update()
    asset = await session.scalar(query)
    if asset is None:
        raise ValueError("Generated asset does not exist")
    return asset


def _provider_error_code(error: Exception) -> str:
    if isinstance(error, ImageProviderTaskFailed) and error.code:
        return f"PROVIDER_{error.code}"[:120]
    if isinstance(error, ImageProviderError):
        return "IMAGE_PROVIDER_ERROR"
    return "IMAGE_PROVIDER_UNEXPECTED"
