from app.core.config import Settings
from app.infra.readiness import collect_readiness


def test_phase11_readiness_never_exposes_provider_secret(monkeypatch):
    monkeypatch.setattr("app.infra.readiness.shutil.which", lambda _: None)
    report = collect_readiness(
        Settings(
            _env_file=None,
            database_url="sqlite+aiosqlite://",
            runninghub_api_key="real-looking-secret-value",
            runninghub_workflow_id="workflow-1",
            runninghub_prompt_node_id="6",
        )
    )
    assert report["status"] == "NOT_READY"
    serialized = str(report)
    assert "real-looking-secret-value" not in serialized
    assert report["safe_to_run_real_calls"] is False


def test_phase11_readiness_reports_configured_runninghub_without_value(monkeypatch):
    monkeypatch.setattr(
        "app.infra.readiness.shutil.which",
        lambda binary: "/usr/local/bin/psql" if binary == "psql" else None,
    )
    report = collect_readiness(
        Settings(
            _env_file=None,
            database_url="sqlite+aiosqlite://",
            runninghub_api_key="secret",
            runninghub_workflow_id="workflow-1",
            runninghub_prompt_node_id="6",
        )
    )
    runninghub = next(item for item in report["checks"] if item["key"] == "runninghub_configuration")
    assert runninghub["ready"] is True
    assert "secret" not in runninghub["detail"]
