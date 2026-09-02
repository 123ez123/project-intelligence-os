from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from app.api import routes
from app.core.config import Settings
from app.core.enums import JobStatus, JobType, SourceType
from app.db.models import ProviderUsage, ScheduledTask, SchedulerRuntime, SystemJob, User


@pytest.mark.asyncio
async def test_system_health_is_owner_scoped_and_redacted(session, owner, monkeypatch):
    now = datetime.now(timezone.utc)
    session.add(ScheduledTask(owner_id=owner.id, task_key="github", source=SourceType.GITHUB, interval_seconds=86400, next_run_at=now))
    session.add(SchedulerRuntime(owner_id=owner.id, instance_id="private", started_at=now, last_heartbeat_at=now, last_summary={"secret": "never"}))
    session.add_all([
        SystemJob(owner_id=owner.id, job_type=JobType.DISCOVERY, status=JobStatus.SUCCEEDED, request_id="r1", dedupe_key="d1", payload={"source": "GITHUB", "token": "hidden"}, completed_at=now),
        SystemJob(owner_id=owner.id, job_type=JobType.RESEARCH, status=JobStatus.FAILED, request_id="r2", dedupe_key="d2", error_message="raw secret error", created_at=now - timedelta(days=1)),
        ProviderUsage(user_id=owner.id, provider="fake", model="fake", estimated_cost_cny=Decimal("0.12"), created_at=now),
    ])
    other = User(email="other-health@example.com", display_name="Other")
    session.add(other)
    await session.commit()
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(_env_file=None, app_owner_email=owner.email, scheduler_poll_seconds=30))

    result = await routes.get_system_health(session)
    body = result.model_dump_json()
    assert result.status == "ATTENTION"
    assert result.failed_jobs == 1
    assert result.today_ai_cost_cny == Decimal("0.12")
    assert "raw secret error" not in body
    assert "hidden" not in body
    assert "private" not in body


@pytest.mark.asyncio
async def test_system_health_distinguishes_not_started(session, monkeypatch):
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(_env_file=None, app_owner_email="missing@example.com"))
    result = await routes.get_system_health(session)
    assert result.status == "NOT_STARTED"
    assert result.reason == "系统尚未启动"
