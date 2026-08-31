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
    app_owner_email: str = "owner@local.project-intelligence"
    app_owner_display_name: str = "Owner"

    job_default_max_retries: int = Field(default=2, ge=0, le=10)
    job_lease_timeout_seconds: int = Field(default=900, ge=30, le=86400)
    daily_ai_budget_cny: float = Field(default=10.0, ge=0)
    daily_gpu_budget_cny: float = Field(default=0.0, ge=0)

    github_token: str | None = None
    github_api_base_url: str = "https://api.github.com"
    github_api_version: str = "2026-03-10"
    github_request_timeout_seconds: int = Field(default=20, ge=1, le=120)
    github_max_retries: int = Field(default=2, ge=0, le=5)
    github_discovery_max_results: int = Field(default=30, ge=1, le=100)
    github_inactive_days: int = Field(default=730, ge=30, le=3650)

    llm_cheap_provider: str | None = None
    llm_cheap_model: str | None = None
    llm_reasoning_provider: str | None = None
    llm_reasoning_model: str | None = None
    llm_request_timeout_seconds: int = Field(default=60, ge=5, le=300)
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    screening_request_reserve_cny: float = Field(default=0.25, ge=0)
    research_request_reserve_cny: float = Field(default=1.50, ge=0)

    openai_api_key: str | None = None
    openai_api_base_url: str = "https://api.openai.com/v1"
    openai_input_cost_cny_per_million: float = Field(default=0, ge=0)
    openai_output_cost_cny_per_million: float = Field(default=0, ge=0)

    telegram_bot_token: str | None = None
    telegram_allowed_chat_id: str | None = None
    telegram_webhook_secret: str | None = None
    telegram_api_base_url: str = "https://api.telegram.org"
    telegram_request_timeout_seconds: int = Field(default=15, ge=1, le=120)
    telegram_max_retries: int = Field(default=1, ge=0, le=3)

    @property
    def is_development(self) -> bool:
        return self.app_env.lower() == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
