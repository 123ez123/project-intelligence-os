from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import GeneratedAssetStatus
from app.db.models import GeneratedAsset


@dataclass(frozen=True)
class AssetArchiveStatus:
    """单个用户的图片永久归档运行指标。

    这些是数据库中的状态计数，不返回供应商临时 URL、错误原文或凭据。
    ``active_lease`` 是独立的运行中覆盖层，因此它可能与 ``exhausted``
    重叠（例如第三次尝试进程崩溃后，五分钟租约尚未过期）。
    """

    pending: int
    active_lease: int
    failed_retryable: int
    exhausted: int
    archived: int


async def load_asset_archive_status(
    session: AsyncSession,
    *,
    owner_id: str,
    now: datetime | None = None,
) -> AssetArchiveStatus:
    """按真实数据库条件汇总归档状态，避免把内存中的资产列表当作事实。

    pending 表示尚未尝试的成功生图；failed_retryable 表示已消耗 1–2
    次归档尝试且租约已失效；active_lease 不计入 failed_retryable。
    """

    current_time = now or datetime.now(timezone.utc)
    # 调用方若传入 naive 时间，统一按 UTC 处理，避免 SQLite 与 PostgreSQL
    # 对带时区字段产生不同的比较语义。
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    else:
        current_time = current_time.astimezone(timezone.utc)
    eligible = and_(
        GeneratedAsset.owner_id == owner_id,
        GeneratedAsset.status == GeneratedAssetStatus.SUCCEEDED,
        GeneratedAsset.result_url.is_not(None),
        GeneratedAsset.storage_path.is_(None),
    )
    lease_active = and_(
        GeneratedAsset.storage_lease_expires_at.is_not(None),
        GeneratedAsset.storage_lease_expires_at > current_time,
    )
    lease_inactive = or_(
        GeneratedAsset.storage_lease_expires_at.is_(None),
        GeneratedAsset.storage_lease_expires_at <= current_time,
    )

    # 使用条件聚合一次查询完成五项指标；条件由数据库执行，SQLite 与
    # PostgreSQL 都可使用，避免先读取临时 URL 或错误文本再在应用层计数。
    statement = select(
        func.coalesce(
            func.sum(
                case(
                    (and_(eligible, GeneratedAsset.storage_attempt_count == 0, lease_inactive), 1),
                    else_=0,
                )
            ),
            0,
        ).label("pending"),
        func.coalesce(func.sum(case((and_(eligible, lease_active), 1), else_=0)), 0).label(
            "active_lease"
        ),
        func.coalesce(
            func.sum(
                case(
                    (
                        and_(
                            eligible,
                            GeneratedAsset.storage_attempt_count > 0,
                            GeneratedAsset.storage_attempt_count < 3,
                            lease_inactive,
                        ),
                        1,
                    ),
                    else_=0,
                )
            ),
            0,
        ).label("failed_retryable"),
        func.coalesce(
            func.sum(
                case(
                    (
                        and_(
                            eligible,
                            GeneratedAsset.storage_attempt_count >= 3,
                            lease_inactive,
                        ),
                        1,
                    ),
                    else_=0,
                )
            ),
            0,
        ).label("exhausted"),
        func.coalesce(
            func.sum(
                case(
                    (
                        and_(
                            GeneratedAsset.owner_id == owner_id,
                            GeneratedAsset.status == GeneratedAssetStatus.SUCCEEDED,
                            GeneratedAsset.storage_path.is_not(None),
                        ),
                        1,
                    ),
                    else_=0,
                )
            ),
            0,
        ).label("archived"),
    )
    row = (await session.execute(statement)).one()
    return AssetArchiveStatus(
        pending=int(row.pending or 0),
        active_lease=int(row.active_lease or 0),
        failed_retryable=int(row.failed_retryable or 0),
        exhausted=int(row.exhausted or 0),
        archived=int(row.archived or 0),
    )
