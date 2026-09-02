from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from app.api import routes
from app.core.config import Settings
from app.core.enums import JobStatus, JobType, SourceType
from app.db.models import ProviderUsage, ScheduledTask, SchedulerRuntime, SystemJob, TelegramPollingCursor, User


async def _runtime_case(session, owner, monkeypatch, *, heartbeat, stopped_at=None, latest_status=JobStatus.SUCCEEDED, second_source=True, second_source_status=None):
    now = datetime.now(timezone.utc)
    session.add(ScheduledTask(owner_id=owner.id, task_key="github", source=SourceType.GITHUB, interval_seconds=86400, next_run_at=now))
    if second_source:
        session.add(ScheduledTask(owner_id=owner.id, task_key="hn", source=SourceType.HACKER_NEWS, interval_seconds=86400, next_run_at=now))
    session.add(SchedulerRuntime(owner_id=owner.id, instance_id="case", started_at=now, last_heartbeat_at=heartbeat, stopped_at=stopped_at))
    session.add(SystemJob(owner_id=owner.id, job_type=JobType.DISCOVERY, status=latest_status, request_id=f"r-{latest_status}-{heartbeat}", dedupe_key=f"d-{latest_status}-{heartbeat}", payload={"source": "GITHUB"}, completed_at=now))
    if second_source_status is not None:
        session.add(SystemJob(owner_id=owner.id, job_type=JobType.DISCOVERY, status=second_source_status, request_id=f"r-hn-{second_source_status}-{heartbeat}", dedupe_key=f"d-hn-{second_source_status}-{heartbeat}", payload={"source": "hacker_news"}, completed_at=now))
    await session.commit()
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(_env_file=None, app_owner_email=owner.email, scheduler_poll_seconds=30))
    return await routes.get_system_health(session)


@pytest.mark.asyncio
async def test_system_health_is_owner_scoped_and_redacted(session, owner, monkeypatch):
    now = datetime.now(timezone.utc)
    session.add(ScheduledTask(owner_id=owner.id, task_key="github", source=SourceType.GITHUB, interval_seconds=86400, next_run_at=now))
    session.add(SchedulerRuntime(owner_id=owner.id, instance_id="private", started_at=now, last_heartbeat_at=now, last_summary={"secret": "never"}))
    session.add_all([
        SystemJob(owner_id=owner.id, job_type=JobType.DISCOVERY, status=JobStatus.SUCCEEDED, request_id="r1", dedupe_key="d1", payload={"source": "GITHUB", "token": "hidden"}, completed_at=now),
        SystemJob(owner_id=owner.id, job_type=JobType.RESEARCH, status=JobStatus.FAILED, request_id="r2", dedupe_key="d2", error_message="raw secret error", created_at=now - timedelta(days=1)),
        SystemJob(owner_id=owner.id, job_type=JobType.RESEARCH, status=JobStatus.WAITING_APPROVAL, request_id="r3", dedupe_key="d3", created_at=now),
        ProviderUsage(user_id=owner.id, provider="fake", model="fake", estimated_cost_cny=Decimal("0.12"), created_at=now),
    ])
    other = User(email="other-health@example.com", display_name="Other")
    session.add(other)
    await session.flush()
    session.add(ProviderUsage(user_id=other.id, provider="fake", model="fake", estimated_cost_cny=Decimal("99"), created_at=now))
    session.add(TelegramPollingCursor(owner_id=other.id, next_offset=42))
    await session.commit()
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(_env_file=None, app_owner_email=owner.email, scheduler_poll_seconds=30))

    result = await routes.get_system_health(session)
    body = result.model_dump_json()
    assert result.status == "HEALTHY"
    assert result.failed_jobs == 1
    assert result.waiting_approval == 1
    assert result.today_ai_cost_cny == Decimal("0.12")
    assert result.telegram_status == "NOT_CONFIGURED"
    assert "raw secret error" not in body
    assert "hidden" not in body
    assert "private" not in body


@pytest.mark.asyncio
async def test_system_health_distinguishes_not_started(session, monkeypatch):
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(_env_file=None, app_owner_email="missing@example.com"))
    result = await routes.get_system_health(session)
    assert result.status == "NOT_STARTED"
    assert result.reason == "系统尚未启动"


@pytest.mark.asyncio
async def test_settings_exposes_safe_daily_digest_configuration_state(session, owner, monkeypatch):
    configured = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        telegram_daily_digest_enabled=True,
        telegram_bot_token="settings-secret-must-not-leak",
        telegram_allowed_chat_id="123",
        telegram_daily_digest_time="08:30",
    )
    monkeypatch.setattr(routes, "get_settings", lambda: configured)

    result = await routes.get_settings_workspace(session)
    body = result.model_dump_json()

    assert result.telegram.daily_digest_status == "SCHEDULED"
    assert "上海时间 08:30" in result.telegram.daily_digest_message
    assert "settings-secret-must-not-leak" not in body
    assert '"123"' not in body


@pytest.mark.asyncio
async def test_system_health_healthy_and_no_data_source(session, owner, monkeypatch):
    result = await _runtime_case(session, owner, monkeypatch, heartbeat=datetime.now(timezone.utc))
    assert result.status == "HEALTHY"
    assert {item.source: item.status for item in result.sources} == {"GITHUB": "HEALTHY", "HACKER_NEWS": "NO_DATA"}


@pytest.mark.asyncio
async def test_system_health_stopped_and_stale(session, owner, monkeypatch):
    now = datetime.now(timezone.utc)
    stopped = await _runtime_case(session, owner, monkeypatch, heartbeat=now, stopped_at=now)
    assert stopped.status == "STOPPED"
    # 使用新的 owner，避免同一测试库的 runtime 唯一约束冲突。
    other = User(email="stale@example.com", display_name="Stale")
    session.add(other)
    await session.commit()
    stale = await _runtime_case(session, other, monkeypatch, heartbeat=now - timedelta(minutes=5), second_source=False)
    assert stale.status == "ATTENTION"
    assert stale.reason == "系统心跳已过期"


@pytest.mark.asyncio
async def test_latest_source_failure_only_and_other_owner_data_is_excluded(session, owner, monkeypatch):
    now = datetime.now(timezone.utc)
    result = await _runtime_case(
        session,
        owner,
        monkeypatch,
        heartbeat=now,
        latest_status=JobStatus.FAILED,
        second_source_status=JobStatus.SUCCEEDED,
    )
    assert result.status == "ATTENTION"
    assert {item.source: item.status for item in result.sources} == {
        "GITHUB": "FAILED",
        "HACKER_NEWS": "HEALTHY",
    }
    assert result.today_ai_cost_cny == Decimal("0")
    assert result.telegram_status == "NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_fresh_running_job_heartbeat_is_not_marked_stuck(session, owner, monkeypatch):
    now = datetime.now(timezone.utc)
    result = await _runtime_case(session, owner, monkeypatch, heartbeat=now, second_source=False)
    session.add(SystemJob(
        owner_id=owner.id,
        job_type=JobType.RESEARCH,
        status=JobStatus.RUNNING,
        request_id="fresh-running",
        dedupe_key="fresh-running",
        created_at=now - timedelta(hours=1),
        started_at=now - timedelta(hours=1),
        heartbeat_at=now,
    ))
    await session.commit()
    result = await routes.get_system_health(session)
    assert result.stuck_jobs == 0
