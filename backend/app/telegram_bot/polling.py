"""一次性、本地 Telegram 轮询；不替代线上 webhook。"""
from dataclasses import dataclass
from decimal import Decimal
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.models import TelegramPollingCursor
from app.telegram_bot.schemas import TelegramUpdatePayload
from app.telegram_bot.service import TelegramWebhookUnauthorized, ingest_update

@dataclass(frozen=True)
class PollSummary:
    received: int = 0
    accepted: int = 0
    forbidden: int = 0

async def poll_once(session: AsyncSession, *, owner_id: str, owner_email: str, owner_display_name: str, chat_id: str, client, daily_budget_cny: Decimal, research_reserve_cny: Decimal, limit: int = 10) -> PollSummary:
    info = await client.get_webhook_info()
    if info.get("url"):
        raise ValueError("Polling is disabled while Telegram webhook is configured")
    cursor = await session.get(TelegramPollingCursor, owner_id)
    if cursor is None:
        cursor = TelegramPollingCursor(owner_id=owner_id, next_offset=None)
        session.add(cursor)
        await session.flush()
    updates = await client.get_updates(offset=cursor.next_offset, timeout_seconds=0, limit=limit)
    accepted = forbidden = 0
    for raw in updates:
        update_id = raw.get("update_id")
        if not isinstance(update_id, int):
            continue
        cursor.next_offset = update_id + 1
        try:
            result = await ingest_update(session, payload=TelegramUpdatePayload.model_validate(raw), raw_payload=raw, allowed_chat_id=chat_id, owner_email=owner_email, owner_display_name=owner_display_name, daily_budget_cny=daily_budget_cny, research_reserve_cny=research_reserve_cny)
            accepted += int(not result.reused)
        except TelegramWebhookUnauthorized:
            forbidden += 1
    await session.commit()
    return PollSummary(received=len(updates), accepted=accepted, forbidden=forbidden)
