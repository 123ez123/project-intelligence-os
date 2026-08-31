from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.enums import (
    JobType,
    ProjectStatus,
    ScreeningDecision,
    TelegramIntent,
    TelegramOutboxStatus,
)
from app.db.models import (
    Project,
    ProjectMetricSnapshot,
    ProjectScreening,
    SystemJob,
    TelegramDigest,
    TelegramOutbox,
    TelegramUpdate,
    TestRun as DbTestRun,
)
from app.jobs.service import create_job
from app.telegram_bot.digest import ensure_daily_digest
from app.telegram_bot.dispatcher import dispatch_pending_outbox
from app.telegram_bot.provider import SentTelegramMessage
from app.telegram_bot.schemas import TelegramUpdatePayload
from app.telegram_bot.service import (
    TelegramWebhookUnauthorized,
    ingest_update,
    verify_webhook_secret,
)


def update_payload(update_id: int, text: str, *, chat_id: int = 123) -> TelegramUpdatePayload:
    return TelegramUpdatePayload.model_validate(
        {
            "update_id": update_id,
            "message": {
                "message_id": update_id,
                "chat": {"id": chat_id},
                "from": {"id": 456},
                "text": text,
            },
        }
    )


def test_webhook_secret_requires_exact_match():
    verify_webhook_secret("correct_secret", "correct_secret")
    with pytest.raises(TelegramWebhookUnauthorized):
        verify_webhook_secret("wrong", "correct_secret")


async def add_screened_project(session, owner, *, index: int, relevant: bool = True) -> Project:
    project = Project(
        owner_id=owner.id,
        canonical_url=f"https://github.com/example/repo-{index}",
        title=f"example/repo-{index}",
        description=f"Project {index}",
    )
    session.add(project)
    await session.flush()
    session.add(
        ProjectMetricSnapshot(
            project_id=project.id,
            captured_at=datetime.now(timezone.utc),
            stars=index * 10,
            forks=1,
            open_issues=0,
            mentions_count=1,
            sources_count=1,
            raw_metrics={},
        )
    )
    await session.commit()
    job = (
        await create_job(
            session,
            job_type=JobType.RESEARCH,
            request_id=f"digest-screen-{index}",
            dedupe_key=f"digest-screen-{index}",
            owner_id=owner.id,
        )
    ).job
    session.add(
        ProjectScreening(
            project_id=project.id,
            job_id=job.id,
            prompt_version="test-v1",
            provider="fake",
            model="fake",
            is_relevant=relevant,
            categories=["AI"],
            novelty_score=50,
            practicality_score=50,
            trend_score=index,
            personal_relevance_score=index * 10,
            content_potential_score=50,
            test_worthiness_score=50,
            decision=ScreeningDecision.RESEARCH if relevant else ScreeningDecision.IGNORE,
            reason=f"Reason {index}",
            raw_output={},
        )
    )
    await session.commit()
    return project


@pytest.mark.asyncio
async def test_digest_only_uses_screened_relevant_projects_and_keeps_top_five(session, owner):
    for index in range(1, 7):
        await add_screened_project(session, owner, index=index, relevant=index != 6)

    result = await ensure_daily_digest(
        session,
        owner_id=owner.id,
        chat_id="123",
        digest_date=date(2026, 8, 31),
    )

    assert result.created is True
    assert len(result.digest.project_ids) == 5
    assert "example/repo-5" in result.digest.digest_text
    assert "example/repo-6" not in result.digest.digest_text
    assert "example/repo-1" in result.digest.digest_text
    assert result.outbox.status == TelegramOutboxStatus.PENDING


@pytest.mark.asyncio
async def test_repeated_webhook_does_not_duplicate_update_job_or_reply(session, owner):
    payload = update_payload(1001, "研究 https://github.com/Example/Repo.git")
    kwargs = {
        "payload": payload,
        "raw_payload": payload.model_dump(mode="json"),
        "allowed_chat_id": "123",
        "owner_email": owner.email,
        "owner_display_name": owner.display_name,
        "daily_budget_cny": Decimal("10"),
        "research_reserve_cny": Decimal("1.5"),
    }

    first = await ingest_update(session, **kwargs)
    second = await ingest_update(session, **kwargs)

    assert first.reused is False
    assert second.reused is True
    assert first.intent == TelegramIntent.URL_RESEARCH
    assert await session.scalar(select(func.count(TelegramUpdate.id))) == 1
    assert await session.scalar(select(func.count(TelegramOutbox.id))) == 1
    assert await session.scalar(select(func.count(SystemJob.id))) == 1
    job = await session.scalar(select(SystemJob))
    assert job is not None
    assert job.payload["url"] == "https://github.com/example/repo"


@pytest.mark.asyncio
async def test_chat_allowlist_rejects_before_persisting(session, owner):
    payload = update_payload(1002, "/status", chat_id=999)
    with pytest.raises(TelegramWebhookUnauthorized):
        await ingest_update(
            session,
            payload=payload,
            raw_payload=payload.model_dump(mode="json"),
            allowed_chat_id="123",
            owner_email=owner.email,
            owner_display_name=owner.display_name,
            daily_budget_cny=Decimal("10"),
            research_reserve_cny=Decimal("1.5"),
        )
    assert await session.scalar(select(func.count(TelegramUpdate.id))) == 0


@pytest.mark.asyncio
async def test_ordinal_save_uses_latest_digest_mapping(session, owner):
    first = await add_screened_project(session, owner, index=1)
    await add_screened_project(session, owner, index=2)
    digest = await ensure_daily_digest(
        session,
        owner_id=owner.id,
        chat_id="123",
        digest_date=date(2026, 8, 31),
    )
    selected_id = digest.digest.project_ids[1]

    payload = update_payload(1003, "收藏第二个")
    await ingest_update(
        session,
        payload=payload,
        raw_payload=payload.model_dump(mode="json"),
        allowed_chat_id="123",
        owner_email=owner.email,
        owner_display_name=owner.display_name,
        daily_budget_cny=Decimal("10"),
        research_reserve_cny=Decimal("1.5"),
    )

    selected = await session.get(Project, selected_id)
    await session.refresh(first)
    assert selected is not None
    assert selected.status == ProjectStatus.SAVED
    assert selected.favorite is True


@pytest.mark.asyncio
async def test_test_command_queues_l1_without_running_code(session, owner):
    await add_screened_project(session, owner, index=1)
    await ensure_daily_digest(
        session,
        owner_id=owner.id,
        chat_id="123",
        digest_date=date(2026, 8, 31),
    )
    payload = update_payload(1004, "测试第一个")
    await ingest_update(
        session,
        payload=payload,
        raw_payload=payload.model_dump(mode="json"),
        allowed_chat_id="123",
        owner_email=owner.email,
        owner_display_name=owner.display_name,
        daily_budget_cny=Decimal("10"),
        research_reserve_cny=Decimal("1.5"),
    )

    assert await session.scalar(
        select(func.count(SystemJob.id)).where(SystemJob.job_type == JobType.TEST)
    ) == 1
    job = await session.scalar(select(SystemJob).where(SystemJob.job_type == JobType.TEST))
    assert job is not None
    assert job.payload["kind"] == "L1_STATIC_VERIFICATION"
    assert job.status.value == "QUEUED"
    assert await session.scalar(select(func.count(DbTestRun.id))) == 0
    reply = await session.scalar(
        select(TelegramOutbox).where(TelegramOutbox.dedupe_key == "telegram:update:1004:reply")
    )
    assert reply is not None
    assert "不安装或运行任何项目代码" in reply.text


class FakeTelegramClient:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    async def send_message(self, *, chat_id: str, text: str, reply_markup=None):
        self.messages.append((chat_id, text))
        return SentTelegramMessage(message_id=str(len(self.messages)), chat_id=chat_id)


@pytest.mark.asyncio
async def test_outbox_dispatch_marks_message_sent_and_does_not_resend(session, owner):
    record = TelegramOutbox(
        owner_id=owner.id,
        chat_id="123",
        dedupe_key="dispatch-test",
        text="hello",
    )
    session.add(record)
    await session.commit()
    client = FakeTelegramClient()

    first = await dispatch_pending_outbox(session, client=client)
    second = await dispatch_pending_outbox(session, client=client)

    await session.refresh(record)
    assert first.sent == 1
    assert second.sent == 0
    assert record.status == TelegramOutboxStatus.SENT
    assert client.messages == [("123", "hello")]
