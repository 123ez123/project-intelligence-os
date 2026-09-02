import secrets
from dataclasses import dataclass
from datetime import timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    JobType,
    JobStatus,
    ProjectStatus,
    TelegramIntent,
    TelegramUpdateStatus,
)
from app.db.models import Project, TelegramDigest, TelegramUpdate, TestRun
from app.jobs.service import create_job
from app.telegram_bot.digest import ensure_daily_digest
from app.telegram_bot.intents import ParsedIntent, parse_intent
from app.telegram_bot.outbox import queue_outbox
from app.telegram_bot.schemas import TelegramUpdatePayload
from app.test_lab.service import queue_l1_verification
from app.users.service import ensure_owner
from app.core.config import get_settings
from app.system_health.service import get_system_health


class TelegramWebhookUnauthorized(ValueError):
    pass


@dataclass(frozen=True)
class TelegramIngestResult:
    update_record_id: str
    reused: bool
    intent: TelegramIntent | None


def _format_status_time(value) -> str:
    if value is None:
        return "暂无活动"
    normalized = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return normalized.strftime("%Y-%m-%d %H:%M UTC")


def _source_label(source: str) -> str:
    return {"GITHUB": "GitHub", "HACKER_NEWS": "Hacker News", "REDDIT": "Reddit"}.get(source, source)


def verify_webhook_secret(received: str | None, expected: str) -> None:
    if not received or not secrets.compare_digest(received, expected):
        raise TelegramWebhookUnauthorized("Telegram webhook secret is invalid")


async def _latest_digest_project(
    session: AsyncSession,
    *,
    owner_id: str,
    chat_id: str,
    ordinal: int,
) -> Project | None:
    digest = await session.scalar(
        select(TelegramDigest)
        .where(TelegramDigest.owner_id == owner_id, TelegramDigest.chat_id == chat_id)
        .order_by(TelegramDigest.digest_date.desc(), TelegramDigest.created_at.desc())
        .limit(1)
    )
    if digest is None or ordinal < 1 or ordinal > len(digest.project_ids):
        return None
    return await session.get(Project, digest.project_ids[ordinal - 1])


async def _reply(
    session: AsyncSession,
    *,
    owner_id: str,
    chat_id: str,
    update: TelegramUpdate,
    text: str,
) -> str:
    outbox = await queue_outbox(
        session,
        owner_id=owner_id,
        chat_id=chat_id,
        update_record_id=update.id,
        dedupe_key=f"telegram:update:{update.update_id}:reply",
        text=text,
    )
    return outbox.id


async def _handle_intent(
    session: AsyncSession,
    *,
    owner_id: str,
    chat_id: str,
    update: TelegramUpdate,
    parsed: ParsedIntent,
    daily_budget_cny: Decimal,
    research_reserve_cny: Decimal,
) -> dict:
    if parsed.intent == TelegramIntent.TODAY_DIGEST:
        digest = await ensure_daily_digest(session, owner_id=owner_id, chat_id=chat_id)
        outbox_id = digest.outbox.id
        if not digest.created:
            outbox_id = await _reply(
                session,
                owner_id=owner_id,
                chat_id=chat_id,
                update=update,
                text=digest.digest.digest_text,
            )
        return {"digest_id": digest.digest.id, "outbox_id": outbox_id}

    if parsed.intent == TelegramIntent.SYSTEM_STATUS:
        health = await get_system_health(session, settings=get_settings(), owner_id=owner_id)
        source_text = "、".join(f"{_source_label(item.source)} {'正常' if item.status == 'HEALTHY' else '失败' if item.status == 'FAILED' else '暂无数据'}" for item in health.sources) or "暂无数据"
        text = (f"系统状态：{health.reason}\n最近活动：{_format_status_time(health.last_activity_at)}\n来源：{source_text}\n"
                f"卡住 Job：{health.stuck_jobs} · 失败 Job：{health.failed_jobs}\n"
                f"待批准：{health.waiting_approval} · 待审核：{health.pending_review}\n今日 AI 成本：¥{health.today_ai_cost_cny}")
        return {
            "outbox_id": await _reply(
                session,
                owner_id=owner_id,
                chat_id=chat_id,
                update=update,
                text=text,
            )
        }

    if parsed.intent == TelegramIntent.URL_RESEARCH and parsed.url:
        job = await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id=f"telegram-update-{update.update_id}",
            dedupe_key=f"telegram:url-research:{update.update_id}",
            payload={
                "kind": "TELEGRAM_URL_RESEARCH",
                "url": parsed.url,
                "chat_id": chat_id,
                "telegram_update_id": update.update_id,
            },
            owner_id=owner_id,
            estimated_cost_cny=research_reserve_cny,
        )
        text = "已收到 GitHub 项目链接，已进入受控研究队列。"
        return {
            "job_id": job.job.id,
            "outbox_id": await _reply(
                session,
                owner_id=owner_id,
                chat_id=chat_id,
                update=update,
                text=text,
            ),
        }

    if parsed.ordinal is not None:
        project = await _latest_digest_project(
            session,
            owner_id=owner_id,
            chat_id=chat_id,
            ordinal=parsed.ordinal,
        )
        if project is None:
            text = "找不到这个序号。请先发“今天有什么值得看的？”"
            return {
                "outbox_id": await _reply(
                    session,
                    owner_id=owner_id,
                    chat_id=chat_id,
                    update=update,
                    text=text,
                )
            }

        if parsed.intent == TelegramIntent.SAVE_ORDINAL:
            project.status = ProjectStatus.SAVED
            project.favorite = True
            text = f"已收藏：{project.title}"
        elif parsed.intent == TelegramIntent.IGNORE_ORDINAL:
            project.status = ProjectStatus.IGNORED
            project.favorite = False
            text = f"已忽略：{project.title}"
        elif parsed.intent == TelegramIntent.RESEARCH_ORDINAL:
            job = await create_job(
                session,
                job_type=JobType.RESEARCH,
                request_id=f"telegram-research-{update.update_id}",
                dedupe_key=f"telegram:project-research:{update.update_id}",
                payload={
                    "kind": "TELEGRAM_PROJECT_RESEARCH",
                    "project_id": project.id,
                    "chat_id": chat_id,
                    "telegram_update_id": update.update_id,
                },
                owner_id=owner_id,
                estimated_cost_cny=research_reserve_cny,
            )
            text = f"已将 {project.title} 加入研究队列。"
            return {
                "project_id": project.id,
                "job_id": job.job.id,
                "outbox_id": await _reply(
                    session,
                    owner_id=owner_id,
                    chat_id=chat_id,
                    update=update,
                    text=text,
                ),
            }
        elif parsed.intent == TelegramIntent.TEST_ORDINAL:
            creation = await queue_l1_verification(
                session,
                owner_id=owner_id,
                project_id=project.id,
                requested_by="TELEGRAM",
                request_suffix=f"telegram-{update.update_id}",
                context={"chat_id": chat_id, "telegram_update_id": update.update_id},
            )
            if creation.job.status == JobStatus.SUCCEEDED:
                run = await session.scalar(select(TestRun).where(TestRun.job_id == creation.job.id))
                text = (
                    f"{project.title} 已有 L1 静态核验结果："
                    f"{run.conclusion if run else '报告已完成'}\n"
                    "可信度 C；没有安装或运行任何项目代码。"
                )
            else:
                text = (
                    f"已将 {project.title} 加入 L1 静态核验队列。"
                    "本阶段只读取公开仓库文件，不安装或运行任何项目代码。"
                )
            return {
                "project_id": project.id,
                "job_id": creation.job.id,
                "job_reused": not creation.created,
                "outbox_id": await _reply(
                    session,
                    owner_id=owner_id,
                    chat_id=chat_id,
                    update=update,
                    text=text,
                ),
            }
        else:
            text = "内容生成尚未开放，本次没有生成或发布内容。"
        return {
            "project_id": project.id,
            "outbox_id": await _reply(
                session,
                owner_id=owner_id,
                chat_id=chat_id,
                update=update,
                text=text,
            ),
        }

    help_text = (
        "常用命令：\n"
        "/top5：查看今日推荐\n"
        "/status：查看系统状态\n"
        "收藏/忽略/深扒第N个\n"
        "发送 GitHub URL：进入研究队列\n\n"
        "需要测试或内容能力时，直接说明你的需求。"
    )
    return {
        "outbox_id": await _reply(
            session,
            owner_id=owner_id,
            chat_id=chat_id,
            update=update,
            text=help_text,
        )
    }


async def ingest_update(
    session: AsyncSession,
    *,
    payload: TelegramUpdatePayload,
    raw_payload: dict,
    allowed_chat_id: str,
    owner_email: str,
    owner_display_name: str,
    daily_budget_cny: Decimal,
    research_reserve_cny: Decimal,
) -> TelegramIngestResult:
    message = payload.message
    if message is None or str(message.chat.id) != allowed_chat_id:
        raise TelegramWebhookUnauthorized("Telegram chat is not allowed")

    existing = await session.scalar(
        select(TelegramUpdate).where(TelegramUpdate.update_id == payload.update_id)
    )
    if existing is not None:
        return TelegramIngestResult(
            update_record_id=existing.id,
            reused=True,
            intent=TelegramIntent(existing.intent) if existing.intent else None,
        )

    owner = await ensure_owner(session, email=owner_email, display_name=owner_display_name)
    update = TelegramUpdate(
        update_id=payload.update_id,
        owner_id=owner.id,
        chat_id=allowed_chat_id,
        sender_id=str(message.from_user.id) if message.from_user else None,
        message_text=message.text,
        raw_payload=raw_payload,
    )
    session.add(update)
    try:
        await session.commit()
    except IntegrityError:
        # Telegram 会重试 webhook，并发请求最后由数据库唯一键收敛。
        await session.rollback()
        existing = await session.scalar(
            select(TelegramUpdate).where(TelegramUpdate.update_id == payload.update_id)
        )
        if existing is None:
            raise
        return TelegramIngestResult(
            update_record_id=existing.id,
            reused=True,
            intent=TelegramIntent(existing.intent) if existing.intent else None,
        )
    await session.refresh(update)

    parsed = parse_intent(message.text)
    update.intent = parsed.intent.value
    try:
        update.result = await _handle_intent(
            session,
            owner_id=owner.id,
            chat_id=allowed_chat_id,
            update=update,
            parsed=parsed,
            daily_budget_cny=daily_budget_cny,
            research_reserve_cny=research_reserve_cny,
        )
        update.status = TelegramUpdateStatus.PROCESSED
        await session.commit()
    except Exception as exc:
        await session.rollback()
        saved = await session.get(TelegramUpdate, update.id)
        if saved is not None:
            saved.status = TelegramUpdateStatus.FAILED
            saved.error_message = "Telegram update processing failed; inspect server logs"
            await session.commit()
        raise

    return TelegramIngestResult(
        update_record_id=update.id,
        reused=False,
        intent=parsed.intent,
    )
