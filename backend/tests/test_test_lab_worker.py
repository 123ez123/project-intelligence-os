from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.enums import JobStatus, SecurityDecision, TestConfidence as ConfidenceGrade
from app.db.models import (
    Project,
    SecurityFinding,
    SystemJob,
    TestArtifact as DbTestArtifact,
    TestRun as DbTestRun,
)
from app.discovery.github import GitHubCommit, GitHubRepository, GitHubTreeEntry, GitHubTreePayload
from app.test_lab.service import queue_l1_verification
from app.test_lab.worker import process_l1_jobs


class FakeStaticGitHub:
    async def get_repository(self, full_name: str) -> GitHubRepository:
        assert full_name == "example/static-project"
        return GitHubRepository.model_validate(
            {
                "id": 88,
                "name": "static-project",
                "full_name": full_name,
                "html_url": f"https://github.com/{full_name}",
                "description": "Static verification fixture",
                "owner": {"login": "example"},
                "open_issues_count": 2,
                "default_branch": "main",
                "pushed_at": "2026-08-31T00:00:00Z",
            }
        )

    async def get_commit(self, full_name: str, ref: str) -> GitHubCommit:
        assert (full_name, ref) == ("example/static-project", "main")
        return GitHubCommit(sha="commit123", html_url="https://github.com/example/static-project/commit/commit123")

    async def get_tree(self, full_name: str, ref: str) -> GitHubTreePayload:
        assert ref == "commit123"
        return GitHubTreePayload(
            sha="tree123",
            truncated=False,
            tree=[
                GitHubTreeEntry(path="README.md", mode="100644", type="blob", sha="a", size=80),
                GitHubTreeEntry(path="Dockerfile", mode="100644", type="blob", sha="b", size=40),
                GitHubTreeEntry(path="requirements.txt", mode="100644", type="blob", sha="c", size=20),
                GitHubTreeEntry(path="tests/test_app.py", mode="100644", type="blob", sha="d", size=20),
            ],
        )

    async def get_file_text(self, full_name: str, path: str, *, ref: str, **_):
        content = {
            "README.md": "Install with pip install -r requirements.txt\nexport OPENAI_API_KEY=replace-me",
            "Dockerfile": "FROM python:3.12-slim\nUSER 10001",
            "requirements.txt": "httpx==0.28.1\n",
        }.get(path, "")
        return {
            "path": path,
            "sha": path,
            "size": len(content),
            "url": f"https://github.com/{full_name}/blob/{ref}/{path}",
            "content": content,
            "truncated": False,
        }


@pytest.mark.asyncio
async def test_l1_worker_persists_c_grade_static_evidence_without_execution(session, owner):
    project = Project(
        owner_id=owner.id,
        canonical_url="https://github.com/example/static-project",
        title="example/static-project",
        description="Fixture",
        last_commit_at=datetime(2026, 8, 31, tzinfo=timezone.utc),
        latest_release={"tag_name": "v1.0.0"},
    )
    session.add(project)
    await session.commit()
    await session.refresh(project)
    creation = await queue_l1_verification(
        session,
        owner_id=owner.id,
        project_id=project.id,
        requested_by="TEST",
    )
    settings = Settings(_env_file=None, database_url="sqlite+aiosqlite://")

    summary = await process_l1_jobs(
        session,
        settings=settings,
        github_client=FakeStaticGitHub(),
    )

    job = await session.get(SystemJob, creation.job.id)
    run = await session.scalar(select(DbTestRun).where(DbTestRun.job_id == creation.job.id))
    assert summary.succeeded == 1
    assert job is not None and job.status == JobStatus.SUCCEEDED
    assert job.result["code_executed"] is False
    assert run is not None
    assert run.status == JobStatus.SUCCEEDED
    assert run.confidence == ConfidenceGrade.C
    assert run.security_decision == SecurityDecision.APPROVAL_REQUIRED
    assert run.environment["code_executed"] is False
    assert run.static_report["runtime"]["build_result"] == "NOT_RUN"
    assert await session.scalar(select(func.count(DbTestArtifact.id))) == 4
    assert await session.scalar(select(func.count(SecurityFinding.id))) == 1
