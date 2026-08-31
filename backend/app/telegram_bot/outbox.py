from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import TelegramOutbox


async def queue_outbox(
    session: AsyncSession,
    *,
    owner_id: str,
    chat_id: str,
    dedupe_key: str,
    text: str,
    update_record_id: str | None = None,
    reply_markup: dict | None = None,
) -> TelegramOutbox:
    existing = await session.scalar(
        select(TelegramOutbox).where(TelegramOutbox.dedupe_key == dedupe_key)
    )
    if existing is not None:
        return existing
    record = TelegramOutbox(
        owner_id=owner_id,
        update_record_id=update_record_id,
        chat_id=chat_id,
        dedupe_key=dedupe_key,
        text=text,
        reply_markup=reply_markup,
    )
    session.add(record)
    await session.flush()
    return record
