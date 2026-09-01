import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import time
from typing import Protocol
from uuid import uuid4

from app.core.config import Settings
from app.core.enums import JobStatus, SecurityDecision
from app.db.models import Project, TestRun
from app.discovery.github import GitHubClient
from app.test_lab.service import github_full_name


SANDBOX_POLICY_VERSION = "sandbox-policy-v1"
_PINNED_IMAGE = re.compile(r"^[A-Za-z0-9./:_-]+@sha256:[0-9a-f]{64}$")


class L2GateRejected(ValueError):
    def __init__(self, code: str, message: str, *, approval_required: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.approval_required = approval_required


class SandboxExecutionError(RuntimeError):
    pass


@dataclass(frozen=True)
class SandboxPlan:
    language: str
    image: str
    command: tuple[str, ...]
    timeout_seconds: int
    cpus: float
    memory_mb: int
    pids_limit: int
    max_files: int
    max_source_bytes: int
    max_log_characters: int
    estimated_cost_cny: float = 0


@dataclass(frozen=True)
class MaterializedSource:
    file_count: int
    total_bytes: int
    tree_sha: str


@dataclass(frozen=True)
class SandboxRunResult:
    exit_code: int | None
    timed_out: bool
    duration_seconds: float
    stdout: str
    stderr: str
    resource_sample: dict[str, object] | None
    cleanup_succeeded: bool
    container_name: str
    image_reference: str


class SandboxRunner(Protocol):
    async def run(self, *, source_dir: Path, plan: SandboxPlan, run_id: str) -> SandboxRunResult:
        pass


def _pinned_image(value: str | None, *, expected_repository: str) -> str:
    if value is None or not _PINNED_IMAGE.fullmatch(value):
        raise L2GateRejected(
            "SANDBOX_IMAGE_NOT_PINNED",
            "L2 沙箱镜像未按 sha256 固定，不允许执行。",
        )
    repository_and_tag = value.split("@", 1)[0]
    # 不能只检查最后一段名称，否则 evil.example/python 也会被误认成官方镜像。
    # V0.1 只接受 Docker Hub 的官方 library 镜像及其简写。
    official_reference = re.compile(
        rf"^(?:(?:docker\.io/)?library/)?{re.escape(expected_repository)}"
        r"(?::[A-Za-z0-9_.-]+)?$"
    )
    if not official_reference.fullmatch(repository_and_tag):
        raise L2GateRejected(
            "SANDBOX_IMAGE_REPOSITORY_MISMATCH",
            f"沙箱镜像必须来自预期的 {expected_repository} 官方仓库。",
        )
    return value


def build_l2_plan(
    l1_run: TestRun,
    project: Project,
    settings: Settings,
    *,
    check_runtime: bool = True,
) -> SandboxPlan:
    """三道闸门：Security -> Cost -> Sandbox。

    项目评分只决定优先级，这里不读取、也不执行仓库里提供的命令。
    V0.1 自动 L2 只支持无外部依赖、有明确测试目录的 Python/Node 小项目。
    """
    if (
        l1_run.test_level.value != "L1"
        or l1_run.status != JobStatus.SUCCEEDED
        or l1_run.security_decision != SecurityDecision.ELIGIBLE_FOR_L2
        or not l1_run.source_commit_sha
    ):
        raise L2GateRejected(
            "L1_SECURITY_GATE_FAILED",
            "最新 L1 没有通过安全闸门，不允许进入 L2。",
        )

    estimated_cost = 0.0
    if estimated_cost > settings.test_l2_auto_cost_limit_cny:
        raise L2GateRejected(
            "L2_COST_APPROVAL_REQUIRED",
            "L2 预估成本超过自动额度，需要人工批准。",
            approval_required=True,
        )

    if not settings.test_sandbox_enabled:
        raise L2GateRejected("SANDBOX_DISABLED", "L2 沙箱尚未启用。")
    if check_runtime and shutil.which(settings.test_sandbox_docker_binary) is None:
        raise L2GateRejected("SANDBOX_RUNTIME_UNAVAILABLE", "当前主机没有可用的 Docker 运行时。")

    report = l1_run.static_report or {}
    dependencies = report.get("dependencies") if isinstance(report.get("dependencies"), dict) else {}
    manifests = dependencies.get("manifest_paths") if isinstance(dependencies, dict) else []
    declared_count = dependencies.get("declared_count") if isinstance(dependencies, dict) else None
    if manifests or declared_count not in {None, 0}:
        raise L2GateRejected(
            "DEPENDENCY_INSTALL_NOT_AUTOMATED",
            "项目需要安装外部依赖；V0.1 受控网络尚不允许自动安装。",
            approval_required=True,
        )
    test_assets = report.get("test_assets") if isinstance(report.get("test_assets"), list) else []
    if not test_assets:
        raise L2GateRejected("NO_OFFICIAL_TEST_ASSET", "L1 没有找到可核对的官方测试。")

    language = (project.primary_language or "").strip().lower()
    if language == "python":
        image = _pinned_image(
            settings.test_sandbox_python_image,
            expected_repository="python",
        )
        command = ("python", "-m", "unittest", "discover", "-s", "tests", "-v")
    elif language in {"javascript", "typescript"}:
        image = _pinned_image(
            settings.test_sandbox_node_image,
            expected_repository="node",
        )
        command = ("node", "--test")
    else:
        raise L2GateRejected(
            "UNSUPPORTED_SAFE_RUNTIME",
            f"当前受控 L2 还不支持 {project.primary_language or '未知'} 语言。",
        )

    return SandboxPlan(
        language=language,
        image=image,
        command=command,
        timeout_seconds=settings.test_sandbox_timeout_seconds,
        cpus=settings.test_sandbox_cpus,
        memory_mb=settings.test_sandbox_memory_mb,
        pids_limit=settings.test_sandbox_pids_limit,
        max_files=settings.test_sandbox_max_files,
        max_source_bytes=settings.test_sandbox_max_source_bytes,
        max_log_characters=settings.test_sandbox_max_log_characters,
        estimated_cost_cny=estimated_cost,
    )


def _safe_relative_path(raw_path: str) -> Path:
    path = PurePosixPath(raw_path)
    if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        raise SandboxExecutionError(f"Unsafe repository path: {raw_path!r}")
    if path.parts[0] == ".git":
        raise SandboxExecutionError("Repository metadata paths are not materialized")
    return Path(*path.parts)


async def materialize_pinned_source(
    *,
    github_client: GitHubClient,
    project: Project,
    commit_sha: str,
    destination: Path,
    plan: SandboxPlan,
) -> MaterializedSource:
    full_name = github_full_name(project.canonical_url)
    tree = await github_client.get_tree(full_name, commit_sha)
    if tree.truncated:
        raise SandboxExecutionError("GitHub tree is truncated; source evidence is incomplete")
    blobs = [entry for entry in tree.tree if entry.type == "blob"]
    if len(blobs) > plan.max_files:
        raise SandboxExecutionError("Repository exceeds the sandbox file-count limit")
    if any(entry.mode not in {"100644", "100755"} for entry in blobs):
        raise SandboxExecutionError("Symlinks, submodules, and special files are not allowed")
    declared_size = sum(entry.size or 0 for entry in blobs)
    if declared_size > plan.max_source_bytes:
        raise SandboxExecutionError("Repository exceeds the sandbox source-size limit")

    destination.mkdir(parents=True, mode=0o700, exist_ok=False)
    actual_size = 0
    for entry in blobs:
        if not entry.sha:
            raise SandboxExecutionError("Repository tree contains a blob without a SHA")
        relative_path = _safe_relative_path(entry.path)
        remaining = plan.max_source_bytes - actual_size
        content = await github_client.get_blob(full_name, entry.sha, max_bytes=remaining)
        actual_size += len(content)
        if actual_size > plan.max_source_bytes:
            raise SandboxExecutionError("Decoded repository source exceeds the size limit")
        target = destination / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise SandboxExecutionError("Repository contains a colliding file path")
        target.write_bytes(content)
        # 忽略仓库中的可执行位：运行入口由系统命令决定，不直接运行脚本。
        target.chmod(0o644)
    return MaterializedSource(file_count=len(blobs), total_bytes=actual_size, tree_sha=tree.sha)


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


async def _execute(argv: list[str], *, timeout: float | None = None) -> CommandResult:
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except TimeoutError:
        process.kill()
        await process.communicate()
        raise
    return CommandResult(
        returncode=process.returncode or 0,
        stdout=stdout.decode("utf-8", errors="replace"),
        stderr=stderr.decode("utf-8", errors="replace"),
    )


async def _best_effort(argv: list[str]) -> bool:
    try:
        result = await _execute(argv, timeout=30)
    except (OSError, TimeoutError):
        return False
    return result.returncode == 0


def docker_create_command(
    *,
    docker_binary: str,
    container_name: str,
    image_tag: str,
    plan: SandboxPlan,
) -> list[str]:
    """只从受控 SandboxPlan 生成 argv，不使用 shell，也不接受 README 命令。"""
    command = [
        docker_binary,
        "create",
        "--name", container_name,
        "--network", "none",
        "--read-only",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges=true",
        "--user", "65532:65532",
        "--cpus", str(plan.cpus),
        "--memory", f"{plan.memory_mb}m",
        "--memory-swap", f"{plan.memory_mb}m",
        "--pids-limit", str(plan.pids_limit),
        # Docker daemon 侧也要限制保留日志，不能只在 Python 进程取回后截断。
        # 这样陌生代码即使持续写 stdout/stderr，也不会无限占用宿主的容器日志磁盘。
        "--log-driver", "local",
        "--log-opt", f"max-size={max(1, (plan.max_log_characters + 1023) // 1024)}k",
        "--log-opt", "max-file=1",
        # Docker local driver 默认开启压缩；单文件保留时两者不兼容，
        # 必须显式关闭，否则容器会在任何项目代码执行前就启动失败。
        "--log-opt", "compress=false",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m,uid=65532,gid=65532",
        "--workdir", "/workspace",
        "--init",
        "--env", "HOME=/tmp",
    ]
    if plan.language == "python":
        command += ["--env", "PYTHONDONTWRITEBYTECODE=1"]
    return command + [image_tag, *plan.command]


class DockerSandboxRunner:
    def __init__(self, *, docker_binary: str = "docker") -> None:
        self.docker_binary = docker_binary

    async def run(self, *, source_dir: Path, plan: SandboxPlan, run_id: str) -> SandboxRunResult:
        suffix = re.sub(r"[^a-z0-9]", "", run_id.lower())[:12] or uuid4().hex[:12]
        container_name = f"pios-l2-{suffix}"
        image_tag = f"pios-l2-source:{suffix}"
        context_dir = source_dir.parent
        dockerfile = context_dir / "Dockerfile.sandbox"
        dockerfile.write_text(
            "\n".join(
                [
                    f"FROM {plan.image}",
                    "WORKDIR /workspace",
                    "COPY --chown=65532:65532 source/ /workspace/",
                    "USER 65532:65532",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        started = time.monotonic()
        stdout_parts: list[str] = []
        stderr_parts: list[str] = []
        timed_out = False
        exit_code: int | None = None
        resource_sample: dict[str, object] | None = None
        cleanup_succeeded = True
        image_built = False
        container_created = False
        try:
            inspect = await _execute([self.docker_binary, "image", "inspect", plan.image], timeout=20)
            if inspect.returncode != 0:
                raise SandboxExecutionError("Pinned sandbox image is not preloaded")
            build = await _execute(
                [
                    self.docker_binary, "build",
                    "--network", "none",
                    "--pull=false",
                    "--no-cache",
                    "--tag", image_tag,
                    "--file", str(dockerfile),
                    str(context_dir),
                ],
                timeout=120,
            )
            stdout_parts.append(build.stdout)
            stderr_parts.append(build.stderr)
            if build.returncode != 0:
                raise SandboxExecutionError("Controlled sandbox image build failed")
            image_built = True

            created = await _execute(
                docker_create_command(
                    docker_binary=self.docker_binary,
                    container_name=container_name,
                    image_tag=image_tag,
                    plan=plan,
                ),
                timeout=30,
            )
            if created.returncode != 0:
                raise SandboxExecutionError("Sandbox container creation failed")
            container_created = True
            started_container = await _execute(
                [self.docker_binary, "start", container_name], timeout=30
            )
            if started_container.returncode != 0:
                raise SandboxExecutionError("Sandbox container start failed")
            try:
                waited = await _execute(
                    [self.docker_binary, "wait", container_name],
                    timeout=plan.timeout_seconds,
                )
                if waited.returncode != 0:
                    raise SandboxExecutionError("Could not read sandbox exit status")
                exit_code = int(waited.stdout.strip().splitlines()[-1])
            except TimeoutError:
                timed_out = True
                stderr_parts.append("Sandbox execution timed out.")
                # 先显式停止，再收集日志和做 finally 清理。不能把“等待超时”
                # 误写成容器已经终止，也不能让陌生进程继续运行到清理阶段。
                stopped = await _execute(
                    [self.docker_binary, "stop", "--time", "0", container_name], timeout=30
                )
                if stopped.returncode != 0:
                    stderr_parts.append("Sandbox timeout stop command failed.")

            logs = await _execute(
                [self.docker_binary, "logs", container_name], timeout=30
            )
            stdout_parts.append(logs.stdout)
            stderr_parts.append(logs.stderr)

            stats = await _execute(
                [self.docker_binary, "stats", "--no-stream", "--format", "{{json .}}", container_name],
                timeout=20,
            )
            if stats.returncode == 0 and stats.stdout.strip():
                try:
                    resource_sample = json.loads(stats.stdout.strip().splitlines()[-1])
                except json.JSONDecodeError:
                    resource_sample = {"raw": stats.stdout.strip()[:2000]}
        finally:
            removed_container = (
                await _best_effort([self.docker_binary, "rm", "--force", container_name])
                if container_created
                else True
            )
            removed_image = (
                await _best_effort([self.docker_binary, "image", "rm", "--force", image_tag])
                if image_built
                else True
            )
            cleanup_succeeded = removed_container and removed_image

        duration = round(time.monotonic() - started, 3)
        return SandboxRunResult(
            exit_code=exit_code,
            timed_out=timed_out,
            duration_seconds=duration,
            stdout="".join(stdout_parts)[-plan.max_log_characters :],
            stderr="".join(stderr_parts)[-plan.max_log_characters :],
            resource_sample=resource_sample,
            cleanup_succeeded=cleanup_succeeded,
            container_name=container_name,
            image_reference=plan.image,
        )
