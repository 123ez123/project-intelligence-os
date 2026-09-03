import signal
import sys
from types import SimpleNamespace

from app.local_runtime import MARKER, ProcessRecord, StackRecord, database_readiness, port_available, safe_stop, safe_stop_stack, wait_for_ports_released

def test_stop_rejects_unrecognized_process():
    record = ProcessRecord(pid=1, marker=MARKER, worktree="/safe", started_at="now")
    assert safe_stop(record, "python unrelated") is False

def test_port_available_for_ephemeral_port():
    assert port_available(0) is True

def test_stack_stop_rejects_one_mismatched_child():
    item = ProcessRecord(pid=1, marker=f"{MARKER}-x", worktree="x", started_at="now")
    stack = StackRecord(api=item, web=item)
    assert safe_stop_stack(stack, ("python -m app.local_runtime_child api --marker project-intelligence-local-stack-x --worktree-id x", "python unrelated")) is False

def test_stack_stop_accepts_matching_wrapper_argv(monkeypatch):
    item = ProcessRecord(pid=1, marker=f"{MARKER}-x", worktree="x", started_at="now")
    stack = StackRecord(api=item, web=item)
    killed = []
    monkeypatch.setattr("app.local_runtime.os.getpgid", lambda pid: pid)
    monkeypatch.setattr("app.local_runtime.os.killpg", lambda *args: killed.append(args))
    monkeypatch.setattr("app.local_runtime.process_command_line", lambda *_: None)
    released = []
    monkeypatch.setattr("app.local_runtime.wait_for_ports_released", lambda ports: released.append(ports) or True)
    monkeypatch.setattr("app.local_runtime.clear_record", lambda: None)
    assert safe_stop_stack(stack, ("python -m app.local_runtime_child api --marker project-intelligence-local-stack-x --worktree-id x", "python -m app.local_runtime_child web --marker project-intelligence-local-stack-x --worktree-id x")) is True
    assert killed == [(1, signal.SIGTERM), (1, signal.SIGTERM)]
    assert released == [(8040, 3040)]

def test_stack_stop_rejects_process_that_is_not_group_leader(monkeypatch):
    api = ProcessRecord(pid=11, marker=f"{MARKER}-x", worktree="x", started_at="now")
    web = ProcessRecord(pid=12, marker=f"{MARKER}-x", worktree="x", started_at="now")
    stack = StackRecord(api=api, web=web)
    commands = (
        "python -m app.local_runtime_child api --marker project-intelligence-local-stack-x --worktree-id x",
        "python -m app.local_runtime_child web --marker project-intelligence-local-stack-x --worktree-id x",
    )
    monkeypatch.setattr("app.local_runtime.os.getpgid", lambda pid: 10 if pid == 11 else pid)
    killed = []
    monkeypatch.setattr("app.local_runtime.os.killpg", lambda *args: killed.append(args))

    assert safe_stop_stack(stack, commands) is False
    assert killed == []

def test_wait_for_ports_released_retries_with_a_bound(monkeypatch):
    attempts = {8040: 0, 3040: 0}

    def delayed_release(port):
        attempts[port] += 1
        if port == 8040 and attempts[port] < 3:
            raise OSError("still bound")
        return True

    monkeypatch.setattr("app.local_runtime.port_available", delayed_release)
    monkeypatch.setattr("app.local_runtime.time.sleep", lambda *_: None)

    assert wait_for_ports_released(attempts=3) is True
    assert attempts[8040] == 3
    assert attempts[3040] == 1

def test_start_all_rejects_existing_managed_record(monkeypatch):
    from app import local_runtime
    monkeypatch.setattr(local_runtime, "load_record", lambda: ProcessRecord(1, MARKER, "x", "now"))
    try:
        local_runtime.start_all(worktree="/safe")
    except RuntimeError as exc:
        assert "already managed" in str(exc)
    else:
        raise AssertionError("expected duplicate start rejection")

def test_start_all_rolls_back_api_when_web_fails(monkeypatch):
    from app import local_runtime
    api = ProcessRecord(11, MARKER, "x", "now")
    monkeypatch.setattr(local_runtime, "load_record", lambda: None)
    monkeypatch.setattr(local_runtime, "port_available", lambda *_: True)
    monkeypatch.setattr(local_runtime, "start_api", lambda **_: api)
    monkeypatch.setattr(local_runtime, "start_web", lambda **_: (_ for _ in ()).throw(RuntimeError("web failed")))
    seen = []
    monkeypatch.setattr(local_runtime.os, "killpg", lambda pid, _: seen.append(pid))
    monkeypatch.setattr(local_runtime, "wait_for_ports_released", lambda ports: ports == (8040,))
    try: local_runtime.start_all(worktree="/safe")
    except RuntimeError: pass
    else: raise AssertionError("expected web failure")
    assert seen == [11]

def test_stack_stop_uses_recorded_custom_ports(monkeypatch):
    api = ProcessRecord(11, f"{MARKER}-x", "x", "now", 8146)
    web = ProcessRecord(12, f"{MARKER}-x", "x", "now", 3146)
    stack = StackRecord(api=api, web=web)
    commands = (
        "python -m app.local_runtime_child api --marker project-intelligence-local-stack-x --worktree-id x",
        "python -m app.local_runtime_child web --marker project-intelligence-local-stack-x --worktree-id x",
    )
    monkeypatch.setattr("app.local_runtime.os.getpgid", lambda pid: pid)
    monkeypatch.setattr("app.local_runtime.os.killpg", lambda *_: None)
    monkeypatch.setattr("app.local_runtime.process_command_line", lambda *_: None)
    released = []
    monkeypatch.setattr("app.local_runtime.wait_for_ports_released", lambda ports: released.append(ports) or True)
    monkeypatch.setattr("app.local_runtime.clear_record", lambda: None)

    assert safe_stop_stack(stack, commands) is True
    assert released == [(8146, 3146)]

def test_start_all_writes_stack_only_after_both_ready(monkeypatch):
    from app import local_runtime
    api = ProcessRecord(11, MARKER, "x", "now"); web = ProcessRecord(12, MARKER, "x", "now")
    monkeypatch.setattr(local_runtime, "load_record", lambda: None)
    monkeypatch.setattr(local_runtime, "port_available", lambda *_: True)
    monkeypatch.setattr(local_runtime, "start_api", lambda **_: api)
    monkeypatch.setattr(local_runtime, "start_web", lambda **_: web)
    saved = []
    monkeypatch.setattr(local_runtime, "save_record", lambda value: saved.append(value))
    assert local_runtime.start_all(worktree="/safe") == StackRecord(api=api, web=web)
    assert saved == [StackRecord(api=api, web=web)]

def test_doctor_has_only_boolean_values(monkeypatch):
    from app import local_runtime
    monkeypatch.setattr(local_runtime.subprocess, "run", lambda *_, **__: type("R", (), {"returncode": 1})())
    result = local_runtime.doctor()
    assert result and all(isinstance(value, bool) for value in result.values())


def test_database_readiness_uses_dotenv_settings_without_putting_secret_in_argv(monkeypatch):
    from app import local_runtime

    calls = []
    database_url = "postgresql+asyncpg://local-user:test-only-value@localhost/local-db"
    monkeypatch.setattr(local_runtime, "get_settings", lambda: SimpleNamespace(database_url=database_url))

    def completed(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(local_runtime.subprocess, "run", completed)

    assert database_readiness() == {
        "database_configured": True,
        "database_reachable": True,
        "schema_at_head": True,
    }
    assert all(database_url not in " ".join(argv) for argv, _ in calls)
    assert calls[0][1]["env"]["PGPASSWORD"] == "test-only-value"


def test_database_readiness_does_not_treat_placeholder_as_configured(monkeypatch):
    from app import local_runtime

    placeholder = "postgresql+asyncpg://project_intelligence:change_me_for_local_development@localhost/project_intelligence"
    monkeypatch.setattr(local_runtime, "get_settings", lambda: SimpleNamespace(database_url=placeholder))
    calls = []
    monkeypatch.setattr(local_runtime.subprocess, "run", lambda *args, **kwargs: calls.append((args, kwargs)))

    assert database_readiness() == {
        "database_configured": False,
        "database_reachable": False,
        "schema_at_head": False,
    }
    assert calls == []


def test_local_stack_start_stops_before_launch_when_database_is_unreachable(monkeypatch, capsys):
    import asyncio
    from app import cli

    monkeypatch.setattr(sys, "argv", ["project-intelligence", "local-stack", "start"])
    monkeypatch.setattr(
        cli,
        "local_database_readiness",
        lambda: {
            "database_configured": True,
            "database_reachable": False,
            "schema_at_head": False,
        },
    )
    launched = []
    monkeypatch.setattr(cli, "start_all", lambda **kwargs: launched.append(kwargs))

    assert asyncio.run(cli.async_main()) == 2
    assert launched == []
    output = capsys.readouterr().out
    assert "数据库无法连接" in output
    assert "postgresql" not in output


def test_api_health_failure_terminates_child_without_writing_state(monkeypatch):
    from app import local_runtime

    class FailedChild:
        pid = 91

        def __init__(self):
            self.terminated = False
            self.waited = False

        def terminate(self):
            self.terminated = True

        def wait(self, *, timeout):
            assert timeout == 3
            self.waited = True

    child = FailedChild()
    launched = []
    monkeypatch.setattr(local_runtime, "load_record", lambda: None)
    monkeypatch.setattr(local_runtime, "port_available", lambda *_: True)
    monkeypatch.setattr(local_runtime.subprocess, "Popen", lambda argv, **kwargs: launched.append((argv, kwargs)) or child)
    monkeypatch.setattr(local_runtime, "wait_for_health", lambda *_args, **_kwargs: False)
    saved = []
    monkeypatch.setattr(local_runtime, "save_record", lambda value: saved.append(value))

    try:
        local_runtime.start_all(worktree="/safe")
    except RuntimeError as exc:
        assert "API health check failed" in str(exc)
    else:
        raise AssertionError("expected API health failure")

    assert child.terminated is True
    assert child.waited is True
    assert saved == []
    assert launched[0][0][:3] == [sys.executable, "-m", "app.local_runtime_child"]
    assert launched[0][1]["start_new_session"] is True


def test_stale_or_reused_pids_are_refused_without_clearing_state(monkeypatch):
    from app import local_runtime

    api = ProcessRecord(101, f"{MARKER}-x", "x", "now")
    web = ProcessRecord(102, f"{MARKER}-x", "x", "now")
    stack = StackRecord(api=api, web=web)
    cleared = []
    killed = []
    monkeypatch.setattr(local_runtime, "process_command_line", lambda _pid: "python unrelated")
    monkeypatch.setattr(local_runtime, "clear_record", lambda: cleared.append(True))
    monkeypatch.setattr(local_runtime.os, "kill", lambda *args: killed.append(args))

    assert safe_stop_stack(stack) is False
    assert killed == []
    assert cleared == []
