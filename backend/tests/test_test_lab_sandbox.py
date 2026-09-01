from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

from app.core.config import Settings
from app.core.enums import (
    JobStatus,
    SecurityDecision,
    TestConfidence as ConfidenceGrade,
    TestLevel as Level,
)
from app.db.models import Project, TestRun as DbTestRun
from app.discovery.github import GitHubTreeEntry, GitHubTreePayload
from app.test_lab.sandbox import (
    L2GateRejected,
    SandboxExecutionError,
    build_l2_plan,
    docker_create_command,
    materialize_pinned_source,
)


PINNED_IMAGE = "python:3.12-slim@sha256:" + "a" * 64


def eligible_l1(owner_id: str, project_id: str) -> DbTestRun:
    return DbTestRun(
        owner_id=owner_id,
        project_id=project_id,
        job_id="job-id",
        test_level=Level.L1,
        status=JobStatus.SUCCEEDED,
        confidence=ConfidenceGrade.C,
        security_decision=SecurityDecision.ELIGIBLE_FOR_L2,
        policy_version="security-policy-v1",
        source_commit_sha="commit123",
        static_report={
            "dependencies": {"manifest_paths": [], "declared_count": 0},
            "test_assets": ["tests/test_app.py"],
        },
        started_at=datetime.now(timezone.utc),
    )


def sandbox_settings(**overrides) -> Settings:
    values = {
        "_env_file": None,
        "database_url": "sqlite+aiosqlite://",
        "test_sandbox_enabled": True,
        # 单元测试只验证沙箱合同，不调用真实 Docker；使用当前解释器满足“运行时存在”闸门。
        "test_sandbox_docker_binary": sys.executable,
        "test_sandbox_python_image": PINNED_IMAGE,
    }
    values.update(overrides)
    return Settings(**values)


def test_l2_plan_requires_all_three_gates():
    project = Project(
        owner_id="owner-id",
        canonical_url="https://github.com/example/safe",
        title="safe",
        primary_language="Python",
    )
    run = eligible_l1("owner-id", project.id)
    plan = build_l2_plan(run, project, sandbox_settings())

    assert plan.command == ("python", "-m", "unittest", "discover", "-s", "tests", "-v")
    assert plan.estimated_cost_cny == 0

    run.security_decision = SecurityDecision.BLOCKED
    with pytest.raises(L2GateRejected, match="L1"):
        build_l2_plan(run, project, sandbox_settings())


def test_l2_plan_rejects_dependencies_and_unpinned_images():
    project = Project(
        owner_id="owner-id",
        canonical_url="https://github.com/example/safe",
        title="safe",
        primary_language="Python",
    )
    run = eligible_l1("owner-id", project.id)
    run.static_report["dependencies"] = {
        "manifest_paths": ["requirements.txt"],
        "declared_count": 1,
    }
    with pytest.raises(L2GateRejected) as dependency_error:
        build_l2_plan(run, project, sandbox_settings())
    assert dependency_error.value.approval_required is True

    run.static_report["dependencies"] = {"manifest_paths": [], "declared_count": 0}
    with pytest.raises(L2GateRejected) as image_error:
        build_l2_plan(
            run,
            project,
            sandbox_settings(test_sandbox_python_image="python:latest"),
        )
    assert image_error.value.code == "SANDBOX_IMAGE_NOT_PINNED"

    with pytest.raises(L2GateRejected) as repository_error:
        build_l2_plan(
            run,
            project,
            sandbox_settings(
                test_sandbox_python_image="evil.example/python:3.12@sha256:" + "b" * 64
            ),
        )
    assert repository_error.value.code == "SANDBOX_IMAGE_REPOSITORY_MISMATCH"


def test_docker_command_has_minimum_privilege_and_no_host_mounts():
    project = Project(
        owner_id="owner-id",
        canonical_url="https://github.com/example/safe",
        title="safe",
        primary_language="Python",
    )
    plan = build_l2_plan(eligible_l1("owner-id", project.id), project, sandbox_settings())
    command = docker_create_command(
        docker_binary="docker",
        container_name="pios-l2-test",
        image_tag="pios-l2-source:test",
        plan=plan,
    )
    rendered = " ".join(command)

    assert "--network none" in rendered
    assert "--read-only" in command
    assert "--cap-drop ALL" in rendered
    assert "no-new-privileges=true" in command
    assert "--pids-limit 128" in rendered
    assert "--memory 512m" in rendered
    assert "--log-driver local" in rendered
    assert "--log-opt max-size=79k" in rendered
    assert "--log-opt max-file=1" in rendered
    assert "--log-opt compress=false" in rendered
    assert "--privileged" not in command
    assert "--volume" not in command and "--mount" not in command
    assert "/var/run/docker.sock" not in rendered


class FakeBlobGitHub:
    def __init__(self, entries: list[GitHubTreeEntry]) -> None:
        self.entries = entries

    async def get_tree(self, full_name: str, ref: str) -> GitHubTreePayload:
        assert (full_name, ref) == ("example/safe", "commit123")
        return GitHubTreePayload(sha="tree123", tree=self.entries)

    async def get_blob(self, full_name: str, sha: str, *, max_bytes: int) -> bytes:
        content = {"a": b"print('safe')\n", "b": b"import unittest\n"}[sha]
        assert len(content) <= max_bytes
        return content


@pytest.mark.asyncio
async def test_materializer_pins_tree_and_strips_executable_bits(tmp_path: Path):
    project = Project(
        owner_id="owner-id",
        canonical_url="https://github.com/example/safe",
        title="safe",
        primary_language="Python",
    )
    plan = build_l2_plan(eligible_l1("owner-id", project.id), project, sandbox_settings())
    destination = tmp_path / "source"
    result = await materialize_pinned_source(
        github_client=FakeBlobGitHub(
            [
                GitHubTreeEntry(path="app.py", mode="100755", type="blob", sha="a", size=14),
                GitHubTreeEntry(path="tests/test_app.py", mode="100644", type="blob", sha="b", size=16),
            ]
        ),
        project=project,
        commit_sha="commit123",
        destination=destination,
        plan=plan,
    )

    assert result.file_count == 2
    assert (destination / "app.py").read_bytes() == b"print('safe')\n"
    assert (destination / "app.py").stat().st_mode & 0o111 == 0


@pytest.mark.asyncio
async def test_materializer_rejects_symlink_before_downloading(tmp_path: Path):
    project = Project(
        owner_id="owner-id",
        canonical_url="https://github.com/example/safe",
        title="safe",
        primary_language="Python",
    )
    plan = build_l2_plan(eligible_l1("owner-id", project.id), project, sandbox_settings())
    github = FakeBlobGitHub(
        [GitHubTreeEntry(path="escape", mode="120000", type="blob", sha="a", size=4)]
    )
    with pytest.raises(SandboxExecutionError, match="Symlinks"):
        await materialize_pinned_source(
            github_client=github,
            project=project,
            commit_sha="commit123",
            destination=tmp_path / "source",
            plan=plan,
        )
