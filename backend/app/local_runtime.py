"""Phase 40 本机 Web/API 运行管理；绝不管理 Scheduler 或未知进程。"""
from __future__ import annotations
import json, os, signal
import socket
from dataclasses import asdict, dataclass
from pathlib import Path

MARKER = "project-intelligence-local-stack"

@dataclass(frozen=True)
class ProcessRecord:
    pid: int
    marker: str
    worktree: str
    started_at: str

def state_path() -> Path:
    return Path.home() / "Library/Application Support/Project Intelligence OS/local-stack.json"

def load_record() -> ProcessRecord | None:
    try:
        return ProcessRecord(**json.loads(state_path().read_text()))
    except (OSError, ValueError, TypeError):
        return None

def save_record(record: ProcessRecord) -> None:
    path = state_path(); path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(record))); os.chmod(path, 0o600)

def safe_stop(record: ProcessRecord, command_line: str) -> bool:
    """只有 PID、marker 与 worktree 全部匹配时才允许停止。"""
    if record.marker != MARKER or record.worktree not in command_line or MARKER not in command_line:
        return False
    try: os.kill(record.pid, signal.SIGTERM)
    except ProcessLookupError: return False
    return True

def port_available(port: int) -> bool:
    """只尝试绑定 loopback，用于启动前拒绝端口冲突。"""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))
    return True
