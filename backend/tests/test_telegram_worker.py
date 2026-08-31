from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.enums import JobStatus
from app.db.models import Project, SystemJob, TelegramOutbox
from app.discovery.github import GitHubRepository
from app.telegram_bot.schemas import TelegramUpdatePayload
from app.telegram_bot.service import ingest_update
from app.telegram_bot.worker import process_telegram_research_jobs


class FakeGitHub:
    async def get_repository(self, full_name: str) -> GitHubRepository:
        assert full_name == "example/repo"
        return GitHubRepository.model_validate(
            {
                "id": 123,
                "name": "repo",
                "full_name": "example/repo",
                "html_url": "https://github.com/example/repo",
                "description": "AI animation workflow",
                "owner": {"login": "example"},
                "fork": False,
                "archived": False,
                "disabled": False,
                "stargazers_count": 42,
                "forks_count": 3,
                "open_issues_count": 1,
                "watchers_count": 42,
                "language": "Python",
                "license": {"spdx_id": "MIT"},
                "topics": ["ai", "animation"],
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-08-31T00:00:00Z",
                "pushed_at": "2026-08-31T00:00:00Z",
            }
        )

    async def get_latest_release(self, full_name: str):
        assert full_name == "example/repo"
        return None


@pytest.mark.asyncio
async def test_url_worker_persists_real_project_without_calling_unconfigured_llm(session, owner):
    payload = TelegramUpdatePayload.model_validate(
        {
            "update_id": 2001,
            "message": {
                "message_id": 1,
                "chat": {"id": 123},
                "from": {"id": 456},
                "text": "https://github.com/example/repo",
            },
        }
    )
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
    settings = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        database_url="sqlite+aiosqlite://",
        llm_cheap_provider=None,
        llm_cheap_model=None,
        llm_reasoning_provider=None,
        llm_reasoning_model=None,
        openai_api_key=None,
    )

    summary = await process_telegram_research_jobs(
        session,
        settings=settings,
        github_client=FakeGitHub(),
    )

    project = await session.scalar(select(Project))
    job = await session.scalar(select(SystemJob))
    assert summary.processed == 1
    assert summary.configuration_required == 1
    assert project is not None
    assert project.title == "example/repo"
    # SQLite 测试方言不保留 tzinfo，这里核对 Provider 时间值本身。
    assert project.last_commit_at is not None
    assert project.last_commit_at.replace(tzinfo=timezone.utc) == datetime(
        2026, 8, 31, tzinfo=timezone.utc
    )
    assert job is not None
    assert job.status == JobStatus.SUCCEEDED
    assert job.result["status"] == "PROVIDER_CONFIGURATION_REQUIRED"
    assert await session.scalar(select(func.count(TelegramOutbox.id))) == 2
