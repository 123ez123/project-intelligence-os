from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """统一读取环境变量。

    复杂配置不要散落在 route/service 里，否则后续切换部署环境时
    很容易出现“某个功能仍然使用旧配置”的问题。
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Project Intelligence OS"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    log_level: str = "INFO"
    web_origin: str = "http://localhost:3000"
    database_url: str = "postgresql+asyncpg://project_intelligence:change_me_for_local_development@localhost:5432/project_intelligence"

    job_default_max_retries: int = Field(default=2, ge=0, le=10)
    job_lease_timeout_seconds: int = Field(default=900, ge=30, le=86400)
    daily_ai_budget_cny: float = Field(default=10.0, ge=0)
    daily_gpu_budget_cny: float = Field(default=0.0, ge=0)

    @property
    def is_development(self) -> bool:
        return self.app_env.lower() == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()

