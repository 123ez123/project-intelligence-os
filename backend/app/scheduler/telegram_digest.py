"""Scheduler 的每日 Telegram Top 5 最小闭环。

这里只协调已存在的 Digest 与 Outbox 服务；不读取其他 Provider，也不扩展
Discovery 的调度任务，因此默认关闭时不会产生任何外部请求。
"""

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.telegram_bot.digest import ensure_daily_digest
from app.telegram_bot.dispatcher import dispatch_pending_outbox
from app.telegram_bot.provider import TelegramBotClient


SHANGHAI = ZoneInfo("Asia/Shanghai")


@dataclass(frozen=True)
class DailyTelegramDigestSummary:
    status: str
    digest_created: int = 0
    sent: int = 0
    failed: int = 0
    deferred: int = 0


def _scheduled_time_reached(now: datetime, configured_time: str) -> bool:
    """仅比较上海本地时分；配置格式由 Settings 在启动时校验。"""

    hour, minute = (int(part) for part in configured_time.split(":"))
    local_now = now.astimezone(SHANGHAI)
    return (local_now.hour, local_now.minute) >= (hour, minute)


async def run_daily_telegram_digest(
    session: AsyncSession,
    *,
    owner_id: str,
    settings,
    client: TelegramBotClient | None = None,
    now: datetime | None = None,
) -> DailyTelegramDigestSummary:
    """到点后确保当天日报存在，并只尝试发送这一条 Outbox。

    返回值只保留计数和受控状态，可安全写入 Scheduler 的心跳摘要。
    """

    if not settings.telegram_daily_digest_enabled:
        return DailyTelegramDigestSummary(status="DISABLED")
    if not settings.telegram_bot_token or not settings.telegram_allowed_chat_id:
        return DailyTelegramDigestSummary(status="NOT_CONFIGURED")

    current = now or datetime.now(SHANGHAI)
    if not _scheduled_time_reached(current, settings.telegram_daily_digest_time):
        return DailyTelegramDigestSummary(status="BEFORE_SCHEDULE")

    local_now = current.astimezone(SHANGHAI)
    result = await ensure_daily_digest(
        session,
        owner_id=owner_id,
        chat_id=settings.telegram_allowed_chat_id,
        digest_date=local_now.date(),
    )

    # 测试可注入 Fake Provider；实际运行只在已通过三项配置闸门后创建客户端。
    if client is None:
        client = TelegramBotClient(
            token=settings.telegram_bot_token,
            api_base_url=settings.telegram_api_base_url,
            timeout_seconds=settings.telegram_request_timeout_seconds,
            max_retries=settings.telegram_max_retries,
        )
        async with client:
            dispatch = await dispatch_pending_outbox(
                session,
                client=client,
                max_attempts=3,
                limit=1,
                outbox_ids={result.outbox.id},
            )
    else:
        dispatch = await dispatch_pending_outbox(
            session,
            client=client,
            max_attempts=3,
            limit=1,
            outbox_ids={result.outbox.id},
        )
    return DailyTelegramDigestSummary(
        status="PROCESSED",
        digest_created=int(result.created),
        sent=dispatch.sent,
        failed=dispatch.failed,
        deferred=dispatch.deferred,
    )
