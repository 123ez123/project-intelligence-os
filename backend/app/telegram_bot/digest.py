from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.project_queries import ProjectView, list_project_views
from app.core.enums import ProjectStatus, ScreeningDecision
from app.db.models import TelegramDigest, TelegramOutbox
from app.telegram_bot.outbox import queue_outbox


@dataclass(frozen=True)
class DigestResult:
    digest: TelegramDigest
    outbox: TelegramOutbox
    created: bool


def _format_project(index: int, view: ProjectView) -> str:
    screening = view.latest_screening
    score = screening.personal_relevance_score if screening else 0
    reason = screening.reason if screening else "尚未完成初筛"
    return f"{index}. {view.project.title}\n相关度 {score} · {reason}"


async def ensure_daily_digest(
    session: AsyncSession,
    *,
    owner_id: str,
    chat_id: str,
    digest_date: date | None = None,
) -> DigestResult:
    target_date = digest_date or date.today()
    existing = await session.scalar(
        select(TelegramDigest).where(
            TelegramDigest.owner_id == owner_id,
            TelegramDigest.chat_id == chat_id,
            TelegramDigest.digest_date == target_date,
        )
    )
    if existing is not None:
        outbox = await session.get(TelegramOutbox, existing.outbox_id) if existing.outbox_id else None
        if outbox is None:
            outbox = await queue_outbox(
                session,
                owner_id=owner_id,
                chat_id=chat_id,
                dedupe_key=f"telegram:digest:{owner_id}:{chat_id}:{target_date.isoformat()}",
                text=existing.digest_text,
            )
            existing.outbox_id = outbox.id
            await session.commit()
        return DigestResult(digest=existing, outbox=outbox, created=False)

    views, _ = await list_project_views(session, owner_id=owner_id, limit=100)
    eligible = [
        view
        for view in views
        if view.project.status not in {ProjectStatus.IGNORED, ProjectStatus.REJECTED}
        and view.latest_screening is not None
        and view.latest_screening.is_relevant
        and view.latest_screening.decision != ScreeningDecision.IGNORE
    ]
    eligible.sort(
        key=lambda view: (
            view.latest_screening.personal_relevance_score if view.latest_screening else -1,
            view.latest_screening.trend_score if view.latest_screening else -1,
            view.latest_metric.stars if view.latest_metric and view.latest_metric.stars else -1,
        ),
        reverse=True,
    )
    top = eligible[:5]
    if top:
        blocks = [f"今日值得看 · {target_date.isoformat()}"]
        blocks.extend(_format_project(index, view) for index, view in enumerate(top, start=1))
        blocks.append("回复“深扒第二个”、“收藏第一个”或直接发 GitHub 链接。")
        text = "\n\n".join(blocks)
    else:
        text = (
            f"今日值得看 · {target_date.isoformat()}\n\n"
            "今天还没有完成初筛且达到推荐条件的项目。\n"
            "系统不会拿未经判断的项目凑数。"
        )
    digest = TelegramDigest(
        owner_id=owner_id,
        chat_id=chat_id,
        digest_date=target_date,
        project_ids=[view.project.id for view in top],
        digest_text=text,
    )
    try:
        # 用 savepoint 承接 PostgreSQL 的唯一约束竞争：两个 Scheduler 同时到点时，
        # 输的一方回读赢家的日报，而不是重复创建或让外层事务失效。
        async with session.begin_nested():
            session.add(digest)
            await session.flush()
            outbox = await queue_outbox(
                session,
                owner_id=owner_id,
                chat_id=chat_id,
                dedupe_key=f"telegram:digest:{owner_id}:{chat_id}:{target_date.isoformat()}",
                text=text,
            )
            digest.outbox_id = outbox.id
        await session.commit()
        return DigestResult(digest=digest, outbox=outbox, created=True)
    except IntegrityError:
        # 仅恢复本日日报唯一键的并发竞争；其他数据库错误仍应由调用方看到。
        await session.rollback()
        existing = await session.scalar(
            select(TelegramDigest).where(
                TelegramDigest.owner_id == owner_id,
                TelegramDigest.chat_id == chat_id,
                TelegramDigest.digest_date == target_date,
            )
        )
        if existing is None:
            raise
        outbox = await session.get(TelegramOutbox, existing.outbox_id) if existing.outbox_id else None
        if outbox is None:
            outbox = await queue_outbox(
                session,
                owner_id=owner_id,
                chat_id=chat_id,
                dedupe_key=f"telegram:digest:{owner_id}:{chat_id}:{target_date.isoformat()}",
                text=existing.digest_text,
            )
            existing.outbox_id = outbox.id
            await session.commit()
        return DigestResult(digest=existing, outbox=outbox, created=False)
