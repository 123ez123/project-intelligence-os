from app.local_runtime import MARKER, ProcessRecord, StackRecord, port_available, safe_stop, safe_stop_stack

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
    monkeypatch.setattr("app.local_runtime.os.kill", lambda *_: None)
    monkeypatch.setattr("app.local_runtime.process_command_line", lambda *_: None)
    monkeypatch.setattr("app.local_runtime.clear_record", lambda: None)
    assert safe_stop_stack(stack, ("python -m app.local_runtime_child api --marker project-intelligence-local-stack-x --worktree-id x", "python -m app.local_runtime_child web --marker project-intelligence-local-stack-x --worktree-id x")) is True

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
    monkeypatch.setattr(local_runtime.os, "kill", lambda pid, _: seen.append(pid))
    try: local_runtime.start_all(worktree="/safe")
    except RuntimeError: pass
    else: raise AssertionError("expected web failure")
    assert seen == [11]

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
