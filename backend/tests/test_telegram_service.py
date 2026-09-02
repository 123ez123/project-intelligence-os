from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.enums import (
    JobType,
    JobStatus,
    ProjectStatus,
    ScreeningDecision,
    TelegramIntent,
    TelegramOutboxStatus,
)
from app.core.config import Settings
from app.db.models import (
    Project,
    ProjectMetricSnapshot,
    ProjectScreening,
    SystemJob,
    TelegramDigest,
    TelegramOutbox,
    TelegramUpdate,
    ProviderUsage,
    ScheduledTask,
    SchedulerRuntime,
    TestRun as DbTestRun,
    User,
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
async def test_daily_digest_recovers_from_concurrent_unique_conflict(session, owner, monkeypatch):
    """模拟另一个 Scheduler 先提交同日日报后的数据库唯一键竞争。"""

    target_date = date(2026, 8, 31)
    winner_outbox = TelegramOutbox(
        owner_id=owner.id,
        chat_id="123",
        dedupe_key=f"telegram:digest:{owner.id}:123:{target_date.isoformat()}",
        text="winner",
    )
    session.add(winner_outbox)
    await session.flush()
    winner = TelegramDigest(
        owner_id=owner.id,
        chat_id="123",
        digest_date=target_date,
        project_ids=[],
        digest_text="winner",
        outbox_id=winner_outbox.id,
    )
    session.add(winner)
    await session.commit()

    original_scalar = session.scalar
    scalar_calls = 0

    async def scalar_after_race(statement, *args, **kwargs):
        nonlocal scalar_calls
        scalar_calls += 1
        # 第一个读取模拟两方都还没看到对方提交；随后回读真正赢家。
        if scalar_calls == 1:
            return None
        return await original_scalar(statement, *args, **kwargs)

    async def unique_conflict(*args, **kwargs):
        raise IntegrityError("INSERT telegram_digests", {}, RuntimeError("unique conflict"))

    monkeypatch.setattr(session, "scalar", scalar_after_race)
    monkeypatch.setattr(session, "flush", unique_conflict)

    result = await ensure_daily_digest(
        session,
        owner_id=owner.id,
        chat_id="123",
        digest_date=target_date,
    )

    assert result.created is False
    assert result.digest.id == winner.id
    assert result.outbox.id == winner_outbox.id
    assert await session.scalar(select(func.count(TelegramDigest.id))) == 1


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


@pytest.mark.asyncio
async def test_status_is_real_owner_scoped_summary_and_duplicate_safe(session, owner, monkeypatch):
    now = datetime.now(timezone.utc)
    session.add_all([
        ScheduledTask(owner_id=owner.id, task_key=source.lower(), source=source, interval_seconds=86400, next_run_at=now)
        for source in ("GITHUB", "HACKER_NEWS", "REDDIT")
    ])
    session.add(SchedulerRuntime(owner_id=owner.id, instance_id="phase42-test", started_at=now, last_heartbeat_at=now))
    for source, status in (("GITHUB", JobStatus.SUCCEEDED), ("HACKER_NEWS", JobStatus.SUCCEEDED), ("REDDIT", JobStatus.FAILED)):
        session.add(SystemJob(owner_id=owner.id, job_type=JobType.DISCOVERY, status=status, request_id=f"status-{source}", dedupe_key=f"status-{source}", payload={"source": source}, completed_at=now))
    session.add(SystemJob(owner_id=owner.id, job_type=JobType.RESEARCH, status=JobStatus.WAITING_APPROVAL, request_id="status-wait", dedupe_key="status-wait", payload={}))
    session.add(ProviderUsage(user_id=owner.id, provider="fake", model="fake", estimated_cost_cny=Decimal("0.12"), created_at=now))
    other = User(email="status-other@example.com", display_name="Other")
    session.add(other)
    await session.flush()
    session.add_all([
        ProviderUsage(user_id=other.id, provider="fake", estimated_cost_cny=Decimal("99"), created_at=now),
        SystemJob(owner_id=other.id, job_type=JobType.RESEARCH, status=JobStatus.FAILED, request_id="other-status", dedupe_key="other-status", payload={"secret": "private-token"}, error_message="raw/path"),
    ])
    await session.commit()
    monkeypatch.setattr("app.telegram_bot.service.get_settings", lambda: Settings(_env_file=None, app_owner_email=owner.email, telegram_bot_token="configured", telegram_allowed_chat_id="123"))
    kwargs = {"payload": update_payload(2001, "/status"), "raw_payload": {"token": "private-token", "path": "/Users/private"}, "allowed_chat_id": "123", "owner_email": owner.email, "owner_display_name": owner.display_name, "daily_budget_cny": Decimal("10"), "research_reserve_cny": Decimal("1.5")}
    first = await ingest_update(session, **kwargs)
    second = await ingest_update(session, **kwargs)
    reply = await session.scalar(select(TelegramOutbox).where(TelegramOutbox.update_record_id == first.update_record_id))
    assert second.reused is True and reply is not None
    assert "GitHub 正常" in reply.text and "Hacker News 正常" in reply.text and "Reddit 失败" in reply.text
    assert "UTC" in reply.text and "GITHUB HEALTHY" not in reply.text
    assert "private-token" not in reply.text and "/Users/private" not in reply.text and "raw/path" not in reply.text
    assert await session.scalar(select(func.count(TelegramUpdate.id))) == 1
    assert await session.scalar(select(func.count(TelegramOutbox.id))) == 1
    assert "待批准：1" in reply.text


@pytest.mark.asyncio
async def test_help_is_short_and_keeps_common_commands(session, owner):
    result = await ingest_update(session, payload=update_payload(2002, "/help"), raw_payload={}, allowed_chat_id="123", owner_email=owner.email, owner_display_name=owner.display_name, daily_budget_cny=Decimal("10"), research_reserve_cny=Decimal("1.5"))
    reply = await session.scalar(select(TelegramOutbox).where(TelegramOutbox.update_record_id == result.update_record_id))
    assert reply is not None
    assert "/top5" in reply.text and "/status" in reply.text and "发送 GitHub URL" in reply.text
    assert len(reply.text) < 300 and "按钮" not in reply.text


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
