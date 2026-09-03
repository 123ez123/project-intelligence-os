"""Phase 40 本机 Web/API 运行管理；绝不管理 Scheduler 或未知进程。"""
from __future__ import annotations
import json, os, signal, subprocess, hashlib, sys
import socket, time
from urllib.parse import unquote, urlparse
from urllib.request import urlopen
from dataclasses import asdict, dataclass
from pathlib import Path

from app.core.config import get_settings

MARKER = "project-intelligence-local-stack"

@dataclass(frozen=True)
class ProcessRecord:
    pid: int
    marker: str
    worktree: str
    started_at: str
    port: int | None = None

@dataclass(frozen=True)
class StackRecord:
    api: ProcessRecord
    web: ProcessRecord

def state_path() -> Path:
    return Path.home() / "Library/Application Support/Project Intelligence OS/local-stack.json"

def load_record() -> ProcessRecord | StackRecord | None:
    try:
        data = json.loads(state_path().read_text())
        if "api" in data and "web" in data:
            return StackRecord(api=ProcessRecord(**data["api"]), web=ProcessRecord(**data["web"]))
        return ProcessRecord(**data)
    except (OSError, ValueError, TypeError):
        return None

def save_record(record: ProcessRecord | StackRecord) -> None:
    path = state_path(); path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(asdict(record))); os.chmod(temporary, 0o600)
    os.replace(temporary, path)

def safe_stop(record: ProcessRecord, command_line: str) -> bool:
    """只有 PID、marker 与 worktree 全部匹配时才允许停止。"""
    if record.marker != MARKER or record.worktree not in command_line or MARKER not in command_line:
        return False
    try: os.kill(record.pid, signal.SIGTERM)
    except ProcessLookupError: return False
    return True

def safe_stop_stack(stack: StackRecord, commands: tuple[str, str] | None = None) -> bool:
    """先验证两个身份和独立进程组，再反序停止整个受管进程树。"""
    observed = commands or (process_command_line(stack.api.pid), process_command_line(stack.web.pid))
    expected = ((stack.api, "api"), (stack.web, "web"))
    if not all(isinstance(command, str) and f"app.local_runtime_child {kind}" in command and item.marker in command and item.worktree in command for (item, kind), command in zip(expected, observed)):
        return False
    try:
        process_groups = {item.pid: os.getpgid(item.pid) for item, _ in expected}
    except ProcessLookupError:
        return False
    # start_new_session=True 保证受管包装器是组长。若事实不符就拒绝操作，
    # 不能冒险把同组的未知宿主进程一起停止。
    if any(process_groups[item.pid] != item.pid for item, _ in expected):
        return False
    for item in (stack.web, stack.api):
        try: os.killpg(process_groups[item.pid], signal.SIGTERM)
        except ProcessLookupError: continue
    for item in (stack.web, stack.api):
        for _ in range(20):
            if process_command_line(item.pid) is None: break
            time.sleep(0.1)
        else:
            # 仅此前已验证过身份的 PID 才允许升级信号。
            os.killpg(process_groups[item.pid], signal.SIGKILL)
            time.sleep(0.1)
            if process_command_line(item.pid) is not None: return False
    # npm 包装器退出后，开发服务器仍可能用几十到几百毫秒释放监听端口。
    # 等端口真实可绑定后才清理状态，保证紧接着 start 不会撞上旧监听。
    ports = (stack.api.port or 8040, stack.web.port or 3040)
    if not wait_for_ports_released(ports):
        return False
    clear_record()
    return True

def process_command_line(pid: int) -> str | None:
    """macOS 只读读取 argv；进程不存在时返回空。"""
    result = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, check=False)
    value = result.stdout.strip()
    return value or None

def port_available(port: int) -> bool:
    """只尝试绑定 loopback，用于启动前拒绝端口冲突。"""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))
    return True

def wait_for_ports_released(
    ports: tuple[int, ...] = (8040, 3040),
    *,
    attempts: int = 30,
    interval_seconds: float = 0.1,
) -> bool:
    """有界等待受管端口释放；只做 loopback bind，不扫描其他进程。"""
    for _ in range(attempts):
        released = True
        for port in ports:
            try:
                port_available(port)
            except OSError:
                released = False
                break
        if released:
            return True
        time.sleep(interval_seconds)
    return False

def status() -> dict[str, bool]:
    """只报告本运行器的状态文件是否存在，不探测或操作其他服务。"""
    return {"managed_record_present": load_record() is not None}

def clear_record() -> None:
    try: state_path().unlink()
    except FileNotFoundError: pass

def database_readiness() -> dict[str, bool]:
    """只返回数据库布尔结论，不返回 URL、密码或连接错误原文。"""
    # Settings 会安全读取 Git 忽略的 .env；只查 os.environ 会把
    # “.env 已配置”误报为“未配置”。
    database_url = get_settings().database_url.strip()
    # 仓库默认值只是引导占位符，不能被报成“已配置”。
    database_configured = bool(database_url) and "change_me_for_local_development" not in database_url
    database_reachable = False
    if database_configured:
        # 不把可能含密码的数据库 URL 放进 argv；只给 psql 子进程传 PG* 环境。
        parsed = urlparse(database_url.replace("postgresql+asyncpg://", "postgresql://", 1))
        database_env = os.environ.copy()
        if parsed.hostname:
            database_env["PGHOST"] = parsed.hostname
        if parsed.port:
            database_env["PGPORT"] = str(parsed.port)
        if parsed.username:
            database_env["PGUSER"] = unquote(parsed.username)
        if parsed.password:
            database_env["PGPASSWORD"] = unquote(parsed.password)
        if parsed.path.strip("/"):
            database_env["PGDATABASE"] = unquote(parsed.path.strip("/"))
        database_reachable = subprocess.run(["psql", "-c", "SELECT 1"], env=database_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode == 0
    schema_at_head = database_reachable and subprocess.run(["uv", "run", "--project", "backend", "alembic", "-c", "backend/alembic.ini", "check"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode == 0
    return {
        "database_configured": database_configured,
        "database_reachable": database_reachable,
        "schema_at_head": schema_at_head,
    }

def doctor() -> dict[str, bool]:
    """只读、本地布尔检查；不连接 Provider 或输出配置值。"""
    database = database_readiness()
    phase30_running = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/com.projectintelligence.phase30.discovery"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode == 0
    record = load_record()
    api_ok = web_ok = False
    if isinstance(record, StackRecord):
        api_ok = wait_for_health(record.api.port or 8040, path="/health", attempts=1)
        web_ok = wait_for_health(record.web.port or 3040, path="/", attempts=1)
    return {"runtime_state_readable": state_path().parent.exists(), "docker_binary_present": bool(__import__("shutil").which("docker")), **database, "api_reachable": api_ok, "web_reachable": web_ok, "phase30_observation_running": phase30_running, "phase30_not_managed": True}

def start_api(*, worktree: str, port: int = 8040) -> ProcessRecord:
    """只启动本 worktree 的 loopback API；调用方负责后续 health 回验。"""
    port_available(port)
    identity = hashlib.sha256(worktree.encode()).hexdigest()[:16]
    marker = f"{MARKER}-{identity}"
    # 当前 CLI 已运行在 backend 的受控虚拟环境中。直接启动同一 Python，
    # 避免把会退出并转交子进程的 uv 临时启动器 PID 误记为服务身份。
    argv = [sys.executable, "-m", "app.local_runtime_child", "api", "--marker", marker, "--worktree-id", identity, "--port", str(port)]
    process = subprocess.Popen(argv, cwd=worktree, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    record = ProcessRecord(pid=process.pid, marker=marker, worktree=identity, started_at="pending", port=port)
    if not wait_for_health(port):
        process.terminate()
        process.wait(timeout=3)
        raise RuntimeError("Local API health check failed")
    return record

def wait_for_health(port: int, *, path: str = "/health", attempts: int = 20) -> bool:
    for _ in range(attempts):
        # vinext 在 macOS 上即使收到 127.0.0.1，也可能只监听 IPv6 loopback。
        # 两个地址都属于本机回环；绝不探测局域网或公网地址。
        for host in ("127.0.0.1", "[::1]"):
            try:
                with urlopen(f"http://{host}:{port}{path}", timeout=0.3) as response:
                    if response.status == 200:
                        return True
            except OSError:
                continue
        time.sleep(0.15)
    return False

def start_web(*, worktree: str, port: int = 3040) -> ProcessRecord:
    port_available(port)
    identity = hashlib.sha256(worktree.encode()).hexdigest()[:16]
    marker = f"{MARKER}-{identity}"
    argv = [sys.executable, "-m", "app.local_runtime_child", "web", "--marker", marker, "--worktree-id", identity, "--port", str(port)]
    process = subprocess.Popen(argv, cwd=worktree, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    record = ProcessRecord(process.pid, marker, identity, "pending", port)
    # vinext 首次启动需要预热 Workers 运行时，M1 本机实测可能超过 3 秒。
    # 这里只延长健康等待，不放宽端口、进程身份或停止边界。
    if not wait_for_health(port, path="/", attempts=100):
        process.terminate(); process.wait(timeout=3); raise RuntimeError("Local Web health check failed")
    return record

def start_all(*, worktree: str, api_port: int = 8040, web_port: int = 3040) -> StackRecord:
    """先预检两端口；任一步失败只回收本调用创建的 API。"""
    if load_record() is not None:
        raise RuntimeError("Local stack is already managed")
    port_available(api_port); port_available(web_port)
    api = start_api(worktree=worktree, port=api_port)
    try:
        web = start_web(worktree=worktree, port=web_port)
    except Exception:
        # API 是本调用用 start_new_session=True 新建的独立进程组，Web 失败时
        # 必须回收整棵进程树，避免包装器退出后服务仍短暂占用端口。
        os.killpg(api.pid, signal.SIGTERM)
        wait_for_ports_released((api_port,))
        raise
    stack = StackRecord(api=api, web=web)
    save_record(stack)
    return stack
