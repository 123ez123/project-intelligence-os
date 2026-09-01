from app.core.config import Settings
from app.infra.deployment_readiness import collect_deployment_readiness


def test_deployment_readiness_fails_closed_without_exposing_secrets(monkeypatch):
    monkeypatch.setattr("app.infra.deployment_readiness.shutil.which", lambda _: None)
    report = collect_deployment_readiness(
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+asyncpg://owner:super-secret@db.example.com/project",
            api_access_token="x" * 40,
            web_origin="https://private.example.com",
            reddit_client_secret="reddit-secret",
            runninghub_api_key="runninghub-secret",
        )
    )

    serialized = str(report)
    assert report["status"] == "READY_FOR_CORE_PILOT"
    assert report["full_v0_1_external_ready"] is False
    assert "super-secret" not in serialized
    assert "reddit-secret" not in serialized
    assert "runninghub-secret" not in serialized


def test_default_development_configuration_is_not_deployment_ready():
    report = collect_deployment_readiness(Settings(_env_file=None))
    failed_core = {
        item["key"] for item in report["checks"] if item["required_for_core"] and not item["ready"]
    }

    assert report["status"] == "NOT_READY"
    assert {"production_mode", "postgresql_target", "private_api_token", "https_web_origin"} <= failed_core


def test_deployment_readiness_recognizes_deepseek_as_configured_llm():
    report = collect_deployment_readiness(
        Settings(
            _env_file=None,
            llm_cheap_provider="deepseek",
            llm_cheap_model="deepseek-test-model",
            deepseek_api_key="deepseek-test-secret",
            deepseek_input_cost_cny_per_million=1,
            deepseek_output_cost_cny_per_million=4,
        )
    )

    llm_check = next(item for item in report["checks"] if item["key"] == "llm")
    assert llm_check["ready"] is True
