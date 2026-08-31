from datetime import datetime, timezone

import httpx
import pytest

from app.api import routes
from app.core.config import Settings
from app.core.enums import (
    JobStatus,
    JobType,
    SecurityDecision,
    TestConfidence as ConfidenceGrade,
    TestLevel as Level,
)
from app.db.models import Project, TestRun as DbTestRun
from app.db.session import get_session
from app.discovery.github import GitHubCommit, GitHubRepository, GitHubTreeEntry, GitHubTreePayload
from app.main import app
from app.jobs.service import create_job
from app.test_lab.worker import process_l1_jobs


class FakeGitHubForAPI:
    async def get_repository(self, full_name: str) -> GitHubRepository:
        return GitHubRepository.model_validate(
            {
                "id": 1,
                "name": "api-project",
                "full_name": full_name,
                "html_url": f"https://github.com/{full_name}",
                "owner": {"login": "example"},
                "default_branch": "main",
                "pushed_at": "2026-08-31T00:00:00Z",
            }
        )

    async def get_commit(self, full_name: str, ref: str) -> GitHubCommit:
        return GitHubCommit(sha="api-commit", html_url=f"https://github.com/{full_name}/commit/api-commit")

    async def get_tree(self, full_name: str, ref: str) -> GitHubTreePayload:
        return GitHubTreePayload(
            sha="api-tree",
            tree=[
                GitHubTreeEntry(path="README.md", mode="100644", type="blob", sha="readme", size=20)
            ],
        )

    async def get_file_text(self, full_name: str, path: str, *, ref: str, **_):
        return {
            "path": path,
            "sha": "readme",
            "size": 20,
            "url": f"https://github.com/{full_name}/blob/{ref}/{path}",
            "content": "pip install example",
            "truncated": False,
        }


@pytest.mark.asyncio
async def test_test_lab_api_queues_idempotently_and_returns_static_report(session, owner, monkeypatch):
    project = Project(
        owner_id=owner.id,
        canonical_url="https://github.com/example/api-project",
        title="example/api-project",
        description="API fixture",
        last_commit_at=datetime(2026, 8, 31, tzinfo=timezone.utc),
    )
    session.add(project)
    await session.commit()
    await session.refresh(project)
    settings = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        app_owner_display_name=owner.display_name,
        database_url="sqlite+aiosqlite://",
    )
    monkeypatch.setattr(routes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            first = await client.post(f"/api/v1/projects/{project.id}/l1-verification")
            repeated = await client.post(f"/api/v1/projects/{project.id}/l1-verification")
            queued = await client.get("/api/v1/test-lab")

        assert first.status_code == 202
        assert first.json()["created"] is True
        assert repeated.json()["created"] is False
        assert len(queued.json()["queue"]) == 1

        summary = await process_l1_jobs(
            session,
            settings=settings,
            github_client=FakeGitHubForAPI(),
        )
        assert summary.succeeded == 1

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            lab = await client.get("/api/v1/test-lab")
            run_id = lab.json()["runs"][0]["id"]
            detail = await client.get(f"/api/v1/test-lab/{run_id}")
    finally:
        app.dependency_overrides.clear()

    assert lab.json()["queue"] == []
    assert lab.json()["runs"][0]["confidence"] == "C"
    assert detail.status_code == 200
    assert detail.json()["environment"]["code_executed"] is False
    assert detail.json()["static_report"]["runtime"]["official_test_result"] == "NOT_RUN"


@pytest.mark.asyncio
async def test_l2_api_reports_sandbox_gate_instead_of_executing(session, owner, monkeypatch):
    project = Project(
        owner_id=owner.id,
        canonical_url="https://github.com/example/safe",
        title="safe",
        primary_language="Python",
    )
    session.add(project)
    await session.flush()
    job = (
        await create_job(
            session,
            job_type=JobType.TEST,
            request_id="l1-api-source",
            dedupe_key="l1-api-source",
            owner_id=owner.id,
        )
    ).job
    run = DbTestRun(
        owner_id=owner.id,
        project_id=project.id,
        job_id=job.id,
        test_level=Level.L1,
        status=JobStatus.SUCCEEDED,
        confidence=ConfidenceGrade.C,
        security_decision=SecurityDecision.ELIGIBLE_FOR_L2,
        policy_version="security-policy-v1",
        source_commit_sha="safe-commit",
        static_report={
            "dependencies": {"manifest_paths": [], "declared_count": 0},
            "test_assets": ["tests/test_app.py"],
        },
    )
    session.add(run)
    await session.commit()
    settings = Settings(
        _env_file=None,
        app_owner_email=owner.email,
        database_url="sqlite+aiosqlite://",
        test_sandbox_enabled=False,
    )
    monkeypatch.setattr(routes, "get_settings", lambda: settings)

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(f"/api/v1/test-lab/{run.id}/l2-verification")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "SANDBOX_DISABLED"
    assert response.json()["detail"]["approval_required"] is False
