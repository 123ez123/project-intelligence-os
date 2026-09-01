import pytest

from app.cli import build_parser
from app.core.config import Settings
from app.infra.deployment_readiness import collect_deployment_readiness
from app.providers.factory import ProviderConfigurationError, create_object_storage_provider
from app.storage.local import LocalObjectStorageProvider


def _storage_settings(**overrides):
    values = {
        "_env_file": None,
        "object_storage_provider": "s3",
        "object_storage_bucket": "assets",
        "object_storage_region": "us-east-1",
        "object_storage_endpoint_url": "https://s3.example.test",
        "object_storage_access_key_id": "access-key",
        "object_storage_secret_access_key": "secret-key",
        "object_storage_allowed_hosts": " CDN.Example.test, runninghub.example.test ",
    }
    values.update(overrides)
    return Settings(**values)


def test_allowed_hosts_are_normalized_and_empty_is_safe():
    settings = _storage_settings()
    assert settings.object_storage_allowed_host_list == (
        "cdn.example.test",
        "runninghub.example.test",
    )
    assert Settings(_env_file=None).object_storage_allowed_host_list == ()


def test_object_storage_factory_fails_closed_without_configuration():
    with pytest.raises(ProviderConfigurationError, match="OBJECT_STORAGE_PROVIDER"):
        create_object_storage_provider(Settings(_env_file=None))
    with pytest.raises(ProviderConfigurationError, match="OBJECT_STORAGE_SECRET_ACCESS_KEY"):
        create_object_storage_provider(_storage_settings(object_storage_secret_access_key=""))
    with pytest.raises(ProviderConfigurationError, match="ENDPOINT_URL"):
        create_object_storage_provider(
            _storage_settings(object_storage_provider="r2", object_storage_endpoint_url=None)
        )


def test_object_storage_factory_builds_s3_provider(monkeypatch):
    fake_client = object()
    calls = {}

    def fake_boto_client(*args, **kwargs):
        calls["args"] = args
        calls["kwargs"] = kwargs
        return fake_client

    monkeypatch.setattr("app.storage.s3.boto3.client", fake_boto_client)
    provider = create_object_storage_provider(_storage_settings())
    assert provider.bucket == "assets"
    assert provider._client is fake_client
    assert calls["args"] == ("s3",)
    assert calls["kwargs"]["endpoint_url"] == "https://s3.example.test"


def test_object_storage_factory_builds_local_provider(tmp_path):
    provider = create_object_storage_provider(
        Settings(
            _env_file=None,
            object_storage_provider="local",
            object_storage_local_path=str(tmp_path / "assets"),
            object_storage_allowed_hosts="cdn.example.test",
        )
    )

    assert isinstance(provider, LocalObjectStorageProvider)
    assert provider.root == (tmp_path / "assets").resolve()


def test_local_storage_still_requires_source_allowlist(tmp_path):
    with pytest.raises(ProviderConfigurationError, match="OBJECT_STORAGE_ALLOWED_HOSTS"):
        create_object_storage_provider(
            Settings(
                _env_file=None,
                object_storage_provider="local",
                object_storage_local_path=str(tmp_path / "assets"),
            )
        )


def test_deployment_readiness_reports_storage_without_secrets():
    report = collect_deployment_readiness(
        _storage_settings(
            app_env="production",
            database_url="postgresql+asyncpg://owner:password@db.example.test/project",
            api_access_token="a" * 40,
            web_origin="https://app.example.test",
        )
    )
    check = next(item for item in report["checks"] if item["key"] == "object_storage")
    assert check["ready"] is True
    serialized = str(report)
    assert "password" not in serialized
    assert "secret-key" not in serialized


def test_archive_assets_cli_is_available():
    args = build_parser().parse_args(["archive-assets", "--limit", "7"])
    assert args.command == "archive-assets"
    assert args.limit == 7
