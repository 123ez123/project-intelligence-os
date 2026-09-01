from app.local_runtime import MARKER, ProcessRecord, port_available, safe_stop

def test_stop_rejects_unrecognized_process():
    record = ProcessRecord(pid=1, marker=MARKER, worktree="/safe", started_at="now")
    assert safe_stop(record, "python unrelated") is False

def test_port_available_for_ephemeral_port():
    assert port_available(0) is True
