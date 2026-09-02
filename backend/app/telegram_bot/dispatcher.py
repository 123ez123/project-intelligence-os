from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import TelegramOutboxStatus
from app.db.models import TelegramOutbox
from app.telegram_bot.provider import (
    TelegramBotClient,
    TelegramProviderError,
    TelegramRateLimitError,
)


@dataclass(frozen=True)
class DispatchSummary:
    sent: int
    failed: int
    deferred: int


async def dispatch_pending_outbox(
    session: AsyncSession,
    *,
    client: TelegramBotClient,
    limit: int = 20,
    max_attempts: int = 3,
    outbox_ids: Collection[str] | None = None,
) -> DispatchSummary:
    query = select(TelegramOutbox).where(TelegramOutbox.status == TelegramOutboxStatus.PENDING)
    # Scheduler 只能触碰自己刚确认的日报，绝不顺手发送其他待发消息。
    if outbox_ids is not None:
        if not outbox_ids:
            return DispatchSummary(sent=0, failed=0, deferred=0)
        query = query.where(TelegramOutbox.id.in_(outbox_ids))
    records = list(
        await session.scalars(
            query.order_by(TelegramOutbox.created_at.asc())
            .limit(limit)
        )
    )
    sent = failed = deferred = 0
    for record in records:
        if record.attempt_count >= max_attempts:
            record.status = TelegramOutboxStatus.FAILED
            record.last_error = "Telegram outbox retry limit reached"
            await session.commit()
            failed += 1
            continue
        record.attempt_count += 1
        await session.commit()
        try:
            result = await client.send_message(
                chat_id=record.chat_id,
                text=record.text,
                reply_markup=record.reply_markup,
            )
        except TelegramRateLimitError as exc:
            record.last_error = "Telegram rate limited"
            if exc.retry_after_seconds is not None:
                record.last_error += f"; retry after {exc.retry_after_seconds} seconds"
            if record.attempt_count >= max_attempts:
                record.status = TelegramOutboxStatus.FAILED
                failed += 1
            else:
                deferred += 1
            await session.commit()
            # 限流是全局信号，当次停止，不继续冲击后续消息。
            break
        except TelegramProviderError:
            record.last_error = "Telegram provider request failed"
            if record.attempt_count >= max_attempts:
                record.status = TelegramOutboxStatus.FAILED
                failed += 1
            else:
                deferred += 1
            await session.commit()
            continue

        record.status = TelegramOutboxStatus.SENT
        record.provider_message_id = result.message_id
        record.sent_at = datetime.now(timezone.utc)
        record.last_error = None
        await session.commit()
        sent += 1
    return DispatchSummary(sent=sent, failed=failed, deferred=deferred)
