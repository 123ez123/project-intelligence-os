import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import JobStatus, JobType, TestConfidence, TestLevel
from app.db.models import Project, ProjectScreening, SecurityFinding, SystemJob, TestArtifact, TestRun
from app.discovery.github import GitHubAPIError, GitHubClient, GitHubRateLimitError, GitHubTreeEntry
from app.jobs.service import JobCreationResult, create_job
from app.test_lab.policy import POLICY_VERSION, StaticSource, assess_security


MAX_ARTIFACTS = 250
MAX_INSPECTED_FILES = 20


@dataclass(frozen=True)
class L1ExecutionResult:
    test_run: TestRun
    reused: bool


def test_priority_score(screening: ProjectScreening | None) -> float | None:
    if screening is None:
        return None
    # 权重来自用户确认的 V0.1 正式需求；L1 是免费静态读取，当前成本惩罚为 0。
    return round(
        screening.personal_relevance_score * 0.30
        + screening.trend_score * 0.25
        + screening.content_potential_score * 0.20
        + screening.practicality_score * 0.15
        + screening.novelty_score * 0.10,
        1,
    )


def github_full_name(canonical_url: str) -> str:
    parsed = urlsplit(canonical_url)
    segments = [segment for segment in parsed.path.split("/") if segment]
    if parsed.hostname not in {"github.com", "www.github.com"} or len(segments) != 2:
        raise ValueError("L1 static verification currently supports one public GitHub repository")
    return f"{segments[0]}/{segments[1].removesuffix('.git')}"


def _category_for_path(path: str) -> str | None:
    normalized = path.lower()
    basename = normalized.rsplit("/", 1)[-1]
    depth = normalized.count("/")
    if basename in {".env", ".env.production", "id_rsa", "id_ed25519"} or normalized.endswith(
        (".pem", ".p12", ".pfx", ".key")
    ):
        return "SENSITIVE_PATH"
    if basename.startswith("readme"):
        return "README"
    if basename.startswith(("license", "copying")):
        return "LICENSE"
    if basename in {
        "package.json", "pyproject.toml", "requirements.txt", "setup.py", "setup.cfg",
        "poetry.lock", "uv.lock", "pdm.lock", "pipfile", "cargo.toml", "go.mod",
        "gemfile", "composer.json", "pom.xml", "build.gradle", "build.gradle.kts",
    } or basename.startswith("requirements-"):
        return "DEPENDENCIES"
    if basename.startswith("dockerfile") or basename in {
        "compose.yml", "compose.yaml", "docker-compose.yml", "docker-compose.yaml",
        ".dockerignore",
    }:
        return "CONTAINER"
    if normalized.startswith(".github/workflows/") and normalized.endswith((".yml", ".yaml")):
        return "WORKFLOW"
    if basename in {"makefile", "justfile", "taskfile.yml", "taskfile.yaml"}:
        return "SCRIPT"
    if depth <= 3 and normalized.endswith((".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd")):
        return "SCRIPT"
    if any(part in {"test", "tests", "spec", "specs"} for part in normalized.split("/")):
        if depth <= 4:
            return "TEST"
    if any(part in {"demo", "demos", "example", "examples"} for part in normalized.split("/")):
        if depth <= 3:
            return "DEMO"
    return None


def _artifact_priority(category: str) -> int:
    return {
        "SENSITIVE_PATH": 0,
        "CONTAINER": 1,
        "WORKFLOW": 2,
        "SCRIPT": 3,
        "DEPENDENCIES": 4,
        "README": 5,
        "LICENSE": 6,
        "TEST": 7,
        "DEMO": 8,
    }.get(category, 99)


def _select_artifacts(tree: list[GitHubTreeEntry]) -> list[tuple[GitHubTreeEntry, str]]:
    selected = [
        (entry, category)
        for entry in tree
        if entry.type == "blob" and (category := _category_for_path(entry.path)) is not None
    ]
    selected.sort(key=lambda item: (_artifact_priority(item[1]), item[0].path.lower()))
    return selected[:MAX_ARTIFACTS]


def _coverage(paths: list[str], project: Project, inspected: dict[str, dict]) -> dict[str, bool]:
    lowered = [path.lower() for path in paths]
    package_scripts = False
    for path, item in inspected.items():
        if path.lower().endswith("package.json") and isinstance(item.get("content"), str):
            try:
                scripts = json.loads(item["content"]).get("scripts", {})
                package_scripts = isinstance(scripts, dict) and any("test" in key.lower() for key in scripts)
            except (json.JSONDecodeError, AttributeError):
                pass
    return {
        "readme": any(path.rsplit("/", 1)[-1].startswith("readme") for path in lowered),
        "license": bool(project.license_spdx) or any(
            path.rsplit("/", 1)[-1].startswith(("license", "copying")) for path in lowered
        ),
        "dependencies": any(_category_for_path(path) == "DEPENDENCIES" for path in paths),
        "dockerfile_or_compose": any(_category_for_path(path) == "CONTAINER" for path in paths),
        "package_json": any(path.endswith("package.json") for path in lowered),
        "requirements": any(path.rsplit("/", 1)[-1].startswith("requirements") for path in lowered),
        "pyproject": any(path.endswith("pyproject.toml") for path in lowered),
        "project_structure": bool(paths),
        "release": bool(project.latest_release),
        "issues": True,
        "official_test_script": package_scripts or any(
            any(part in {"test", "tests", "spec", "specs"} for part in path.split("/"))
            for path in lowered
        ),
        "demo": any(
            any(part in {"demo", "demos", "example", "examples"} for part in path.split("/"))
            for path in lowered
        ),
        "activity": project.last_commit_at is not None,
    }


def _declared_dependency_count(inspected: dict[str, dict]) -> int:
    count = 0
    for path, item in inspected.items():
        content = item.get("content")
        if not isinstance(content, str):
            continue
        lowered = path.lower()
        if lowered.endswith("package.json"):
            try:
                payload = json.loads(content)
                for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                    values = payload.get(key, {})
                    if isinstance(values, dict):
                        count += len(values)
            except (json.JSONDecodeError, AttributeError):
                continue
        elif path.rsplit("/", 1)[-1].lower().startswith("requirements"):
            count += sum(
                1 for line in content.splitlines()
                if line.strip() and not line.lstrip().startswith(("#", "-r", "--"))
            )
    return count


def _installation_hints(inspected: dict[str, dict]) -> list[str]:
    hints: list[str] = []
    signatures = (
        (re.compile(r"\bnpm\s+(?:ci|install)\b", re.I), "npm install"),
        (re.compile(r"\bpnpm\s+install\b", re.I), "pnpm install"),
        (re.compile(r"\byarn\s+install\b", re.I), "yarn install"),
        (re.compile(r"\bpip(?:3)?\s+install\b", re.I), "pip install"),
        (re.compile(r"\buv\s+sync\b", re.I), "uv sync"),
        (re.compile(r"\bpoetry\s+install\b", re.I), "poetry install"),
        (re.compile(r"\bdocker\s+(?:compose\s+)?build\b", re.I), "Docker build"),
    )
    for item in inspected.values():
        content = item.get("content")
        if not isinstance(content, str):
            continue
        for pattern, label in signatures:
            if pattern.search(content) and label not in hints:
                hints.append(label)
    return hints


async def queue_l1_verification(
    session: AsyncSession,
    *,
    owner_id: str,
    project_id: str,
    requested_by: str,
    request_suffix: str | None = None,
    context: dict | None = None,
) -> JobCreationResult:
    project = await session.get(Project, project_id)
    if project is None or project.owner_id != owner_id:
        raise ValueError("Project does not exist")
    github_full_name(project.canonical_url)
    revision_hint = (
        project.last_commit_at.isoformat()
        if project.last_commit_at is not None
        else project.updated_at.isoformat()
    )
    suffix = request_suffix or revision_hint
    creation = await create_job(
        session,
        job_type=JobType.TEST,
        request_id=f"l1:{project.id}:{suffix}",
        dedupe_key=f"l1-static:{project.id}:{revision_hint}:{POLICY_VERSION}",
        payload={
            "kind": "L1_STATIC_VERIFICATION",
            "project_id": project.id,
            "requested_by": requested_by,
            "policy_version": POLICY_VERSION,
            **(context or {}),
        },
        owner_id=owner_id,
        estimated_cost_cny=0,
    )
    if context and any(creation.job.payload.get(key) != value for key, value in context.items()):
        # 同一仓库版本可能先从 Web、后从 Telegram 请求。复用核验 Job，
        # 但补上 Telegram 回执上下文，避免为了通知而重复扫描。
        creation.job.payload = {**creation.job.payload, **context}
        await session.commit()
        await session.refresh(creation.job)
    return creation


async def execute_l1_verification(
    session: AsyncSession,
    *,
    job: SystemJob,
    github_client: GitHubClient,
) -> L1ExecutionResult:
    existing = await session.scalar(select(TestRun).where(TestRun.job_id == job.id))
    if existing is not None and existing.status == JobStatus.SUCCEEDED:
        return L1ExecutionResult(test_run=existing, reused=True)

    project = await session.get(Project, str(job.payload.get("project_id")))
    if project is None or project.owner_id != job.owner_id:
        raise ValueError("L1 project does not exist")
    full_name = github_full_name(project.canonical_url)
    started_at = datetime.now(timezone.utc)
    run = existing or TestRun(
        owner_id=str(job.owner_id),
        project_id=project.id,
        job_id=job.id,
        test_level=TestLevel.L1,
        status=JobStatus.RUNNING,
        confidence=TestConfidence.C,
        policy_version=POLICY_VERSION,
        environment={
            "mode": "GITHUB_API_STATIC_ONLY",
            "code_executed": False,
            "repository_cloned": False,
            "host_access": False,
            "network_access": "GitHub REST read-only",
        },
        started_at=started_at,
    )
    if existing is None:
        session.add(run)
        await session.flush()
    else:
        run.status = JobStatus.RUNNING
        run.started_at = started_at
        run.completed_at = None
        run.error_message = None
    # 先保存“正在核验”，即使 GitHub 读取失败，Test Lab 也能留下真实失败记录。
    await session.commit()

    repository = await github_client.get_repository(full_name)
    commit = await github_client.get_commit(full_name, repository.default_branch)
    tree = await github_client.get_tree(full_name, commit.sha)
    paths = [entry.path for entry in tree.tree]
    selected = _select_artifacts(tree.tree)
    inspected: dict[str, dict] = {}
    sources: list[StaticSource] = []
    inspection_attempts = 0

    for entry, category in selected:
        source_url = f"https://github.com/{full_name}/blob/{commit.sha}/{entry.path}"
        content_result: dict | None = None
        metadata: dict = {}
        # 敏感路径本身已经是充分的风险信号；不读取内容，避免把可能的密钥复制进系统。
        should_inspect = category != "SENSITIVE_PATH" and inspection_attempts < MAX_INSPECTED_FILES
        if should_inspect:
            inspection_attempts += 1
            try:
                content_result = await github_client.get_file_text(
                    full_name,
                    entry.path,
                    ref=commit.sha,
                )
            except GitHubRateLimitError:
                raise
            except GitHubAPIError:
                metadata["read_error"] = "GitHub content could not be read"
            if content_result is not None:
                inspected[entry.path] = content_result
                source_url = str(content_result.get("url") or source_url)
        sources.append(
            StaticSource(
                path=entry.path,
                source_url=source_url,
                content=(content_result or {}).get("content"),
            )
        )
        session.add(
            TestArtifact(
                test_run_id=run.id,
                category=category,
                path=entry.path,
                source_url=source_url,
                object_sha=entry.sha,
                size_bytes=entry.size,
                inspected=content_result is not None,
                content_truncated=bool((content_result or {}).get("truncated")),
                metadata_json=metadata,
            )
        )

    assessment = assess_security(
        sources,
        tree_truncated=tree.truncated,
        inspected_file_count=len(inspected),
    )
    for finding in assessment.findings:
        session.add(
            SecurityFinding(
                test_run_id=run.id,
                code=finding.code,
                severity=finding.severity,
                policy_action=finding.action,
                title=finding.title,
                detail=finding.detail,
                source_path=finding.source_path,
                source_url=finding.source_url,
                line_number=finding.line_number,
                evidence_excerpt=finding.evidence_excerpt,
            )
        )

    top_directories = sorted({path.split("/", 1)[0] for path in paths if "/" in path})[:40]
    coverage = _coverage(paths, project, inspected)
    run.source_ref = repository.default_branch
    run.source_commit_sha = commit.sha
    run.security_decision = assessment.decision
    run.safety_score = assessment.safety_score
    run.requires_approval = assessment.requires_approval
    run.conclusion = assessment.conclusion
    run.static_report = {
        "trust_boundary": "UNTRUSTED_CODE",
        "verification_level": "L1_STATIC_ONLY",
        "confidence": "C",
        "repository": {
            "full_name": full_name,
            "default_branch": repository.default_branch,
            "commit_sha": commit.sha,
            "tree_sha": tree.sha,
            "tree_truncated": tree.truncated,
            "total_entries": len(tree.tree),
            "selected_artifacts": len(selected),
            "inspected_files": len(inspected),
            "top_directories": top_directories,
        },
        "coverage": coverage,
        "dependencies": {
            "manifest_paths": [path for path in paths if _category_for_path(path) == "DEPENDENCIES"][:40],
            "declared_count": _declared_dependency_count(inspected),
        },
        "installation_hints": _installation_hints(inspected),
        "test_assets": [path for path in paths if any(part in {"test", "tests", "spec", "specs"} for part in path.lower().split("/"))][:40],
        "demo_assets": [path for path in paths if any(part in {"demo", "demos", "example", "examples"} for part in path.lower().split("/"))][:40],
        "activity": {
            "last_commit_at": repository.pushed_at.isoformat() if repository.pushed_at else None,
            "open_issues": repository.open_issues_count,
            "latest_release": project.latest_release,
        },
        "security": {
            "policy_version": POLICY_VERSION,
            "decision": assessment.decision.value,
            "finding_count": len(assessment.findings),
            "safety_score": assessment.safety_score,
            "l2_constraints": [
                "Security Policy Check",
                "Cost Check",
                "minimum-privilege disposable sandbox",
                "no host credentials or sensitive mounts",
            ],
        },
        "runtime": {
            "installation_success": None,
            "build_result": "NOT_RUN",
            "official_test_result": "NOT_RUN",
            "demo_result": "NOT_RUN",
            "screenshots": [],
            "logs": [],
            "cpu_usage": None,
            "ram_usage": None,
            "gpu_usage": None,
        },
    }
    run.status = JobStatus.SUCCEEDED
    run.completed_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(run)
    return L1ExecutionResult(test_run=run, reused=False)
