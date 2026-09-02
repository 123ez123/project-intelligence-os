from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.enums import JobType
from app.core.enums import TelegramOutboxStatus
from app.db.models import ScheduledTask, SystemJob, TelegramDigest, TelegramOutbox, User
from app.scheduler.service import ensure_discovery_schedules, enqueue_due_schedules
from app.scheduler.telegram_digest import run_daily_telegram_digest
from app.telegram_bot.provider import SentTelegramMessage


NOW = datetime(2026, 9, 1, 8, tzinfo=timezone.utc)


def test_scheduler_interval_constraint_stays_in_model_metadata():
    """防止 ORM 模型与已落地的 PostgreSQL 迁移再次漂移。"""

    constraint_names = {constraint.name for constraint in ScheduledTask.__table__.constraints}

    assert "ck_scheduled_tasks_interval" in constraint_names


def settings() -> Settings:
    return Settings(
        _env_file=None,
        discovery_schedule_interval_seconds=86400,
        github_discovery_max_results=5,
        hacker_news_discovery_max_results=6,
        reddit_discovery_max_results=7,
    )


def telegram_settings(**overrides) -> Settings:
    values = {
        "_env_file": None,
        "telegram_daily_digest_enabled": True,
        "telegram_bot_token": "test-bot-token",
        "telegram_allowed_chat_id": "123",
        "telegram_daily_digest_time": "09:00",
    }
    values.update(overrides)
    return Settings(**values)


class FakeTelegramClient:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[str, str]] = []

    async def send_message(self, *, chat_id: str, text: str, reply_markup=None):
        self.calls.append((chat_id, text))
        if self.fail:
            from app.telegram_bot.provider import TelegramProviderError

            raise TelegramProviderError("test provider failure")
        return SentTelegramMessage(message_id=str(len(self.calls)), chat_id=chat_id)


AFTER_SHANGHAI_TIME = datetime(2026, 9, 2, 1, 5, tzinfo=timezone.utc)
BEFORE_SHANGHAI_TIME = datetime(2026, 9, 2, 0, 59, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_daily_telegram_digest_is_disabled_by_default(session, owner):
    client = FakeTelegramClient()

    summary = await run_daily_telegram_digest(
        session, owner_id=owner.id, settings=Settings(_env_file=None), client=client, now=AFTER_SHANGHAI_TIME
    )

    assert summary.status == "DISABLED"
    assert client.calls == []
    assert await session.scalar(select(func.count(TelegramDigest.id))) == 0


@pytest.mark.asyncio
async def test_daily_telegram_digest_skips_missing_configuration_and_before_time(session, owner):
    client = FakeTelegramClient()
    missing = telegram_settings(telegram_bot_token=None)
    absent = await run_daily_telegram_digest(
        session, owner_id=owner.id, settings=missing, client=client, now=AFTER_SHANGHAI_TIME
    )
    early = await run_daily_telegram_digest(
        session, owner_id=owner.id, settings=telegram_settings(), client=client, now=BEFORE_SHANGHAI_TIME
    )

    assert absent.status == "NOT_CONFIGURED"
    assert early.status == "BEFORE_SCHEDULE"
    assert client.calls == []
    assert await session.scalar(select(func.count(TelegramDigest.id))) == 0


@pytest.mark.asyncio
async def test_daily_telegram_digest_creates_once_and_is_restart_safe(session, owner):
    client = FakeTelegramClient()
    first = await run_daily_telegram_digest(
        session, owner_id=owner.id, settings=telegram_settings(), client=client, now=AFTER_SHANGHAI_TIME
    )
    # 模拟进程重启后的新 tick：同日唯一日报和 Outbox 状态都应阻止重复发送。
    second = await run_daily_telegram_digest(
        session, owner_id=owner.id, settings=telegram_settings(), client=client, now=AFTER_SHANGHAI_TIME
    )

    assert first.status == "PROCESSED" and first.digest_created == 1 and first.sent == 1
    assert second.status == "PROCESSED" and second.digest_created == 0 and second.sent == 0
    assert len(client.calls) == 1
    assert await session.scalar(select(func.count(TelegramDigest.id))) == 1
    assert await session.scalar(select(func.count(TelegramOutbox.id))) == 1


@pytest.mark.asyncio
async def test_daily_telegram_digest_only_sends_its_own_owner_outbox(session, owner):
    other = User(email="other@example.com", display_name="Other")
    session.add(other)
    await session.flush()
    unrelated = TelegramOutbox(
        owner_id=other.id,
        chat_id="999",
        dedupe_key="unrelated-pending",
        text="must not send",
    )
    session.add(unrelated)
    await session.commit()
    client = FakeTelegramClient()

    summary = await run_daily_telegram_digest(
        session, owner_id=owner.id, settings=telegram_settings(), client=client, now=AFTER_SHANGHAI_TIME
    )
    await session.refresh(unrelated)

    assert summary.sent == 1
    assert client.calls[0][0] == "123"
    assert unrelated.status == TelegramOutboxStatus.PENDING
    assert len(client.calls) == 1


@pytest.mark.asyncio
async def test_daily_telegram_digest_provider_failures_are_finite_and_safe(session, owner):
    client = FakeTelegramClient(fail=True)
    config = telegram_settings(telegram_bot_token="secret-token-never-output")
    summaries = [
        await run_daily_telegram_digest(
            session, owner_id=owner.id, settings=config, client=client, now=AFTER_SHANGHAI_TIME
        )
        for _ in range(4)
    ]
    outbox = await session.scalar(select(TelegramOutbox))

    assert outbox is not None
    assert len(client.calls) == 3
    assert outbox.status == TelegramOutboxStatus.FAILED
    assert outbox.attempt_count == 3
    assert [summary.failed for summary in summaries] == [0, 0, 1, 0]
    assert "secret-token-never-output" not in str([summary.__dict__ for summary in summaries])
    assert "secret-token-never-output" not in (outbox.last_error or "")


@pytest.mark.asyncio
async def test_scheduler_persists_three_sources_and_deduplicates_same_tick(session, owner):
    config = settings()
    await ensure_discovery_schedules(
        session,
        owner_id=owner.id,
        settings=config,
        now=NOW,
    )
    first = await enqueue_due_schedules(
        session,
        owner_id=owner.id,
        settings=config,
        now=NOW,
    )
    second = await enqueue_due_schedules(
        session,
        owner_id=owner.id,
        settings=config,
        now=NOW,
    )

    assert first.enqueued_count == 3
    assert second.due_count == 0
    assert await session.scalar(select(func.count(ScheduledTask.id))) == 3
    assert await session.scalar(select(func.count(SystemJob.id))) == 3
    assert set(await session.scalars(select(SystemJob.job_type))) == {JobType.DISCOVERY}


@pytest.mark.asyncio
async def test_scheduler_restart_catches_up_once_not_every_missed_interval(session, owner):
    config = settings()
    tasks = await ensure_discovery_schedules(
        session,
        owner_id=owner.id,
        settings=config,
        now=NOW - timedelta(days=5),
    )
    for task in tasks:
        task.next_run_at = NOW - timedelta(days=5)
    await session.commit()

    summary = await enqueue_due_schedules(
        session,
        owner_id=owner.id,
        settings=config,
        now=NOW,
    )
    refreshed = list(await session.scalars(select(ScheduledTask)))

    assert summary.enqueued_count == 3
    assert await session.scalar(select(func.count(SystemJob.id))) == 3
    assert all(
        (task.next_run_at.replace(tzinfo=timezone.utc) if task.next_run_at.tzinfo is None else task.next_run_at) > NOW
        for task in refreshed
    )
