from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """统一读取环境变量。

    复杂配置不要散落在 route/service 里，否则后续切换部署环境时
    很容易出现“某个功能仍然使用旧配置”的问题。
    """

    model_config = SettingsConfigDict(
        # `.env.hermes` 是本机 Hermes 只读桥的独立凭据文件，后加载以便
        # 不把低权限 Token 混进主 `.env`。两者都由 Git 忽略。
        env_file=(".env", ".env.hermes"),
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
    # 生产环境未配置时，受保护 API 会安全失败；开发环境允许本机无 Token 调试。
    api_access_token: str | None = None
    # Hermes 只能使用这枚独立 Token 调用 `/api/v1/hermes/*` 的只读接口，
    # 不接受工作台 Bearer Token，避免聊天入口意外获得完整 API 权限。
    hermes_access_token: str | None = None
    hermes_api_base_url: str = "http://127.0.0.1:8040"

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
    github_discovery_query: str = (
        "(AI OR agent OR animation OR workflow) in:name,description "
        "fork:false archived:false"
    )

    hacker_news_api_base_url: str = "https://hacker-news.firebaseio.com/v0"
    hacker_news_feed: str = "newstories"
    hacker_news_discovery_max_results: int = Field(default=30, ge=1, le=100)
    hacker_news_request_timeout_seconds: int = Field(default=15, ge=1, le=120)
    hacker_news_max_retries: int = Field(default=1, ge=0, le=3)

    reddit_client_id: str | None = None
    reddit_client_secret: str | None = None
    reddit_user_agent: str = "project-intelligence-os/0.1 by configured-owner"
    reddit_oauth_base_url: str = "https://oauth.reddit.com"
    reddit_token_url: str = "https://www.reddit.com/api/v1/access_token"
    reddit_subreddits: str = "LocalLLaMA,artificial,MachineLearning,StableDiffusion,opensource"
    reddit_discovery_max_results: int = Field(default=30, ge=1, le=100)
    reddit_request_timeout_seconds: int = Field(default=15, ge=1, le=120)
    reddit_max_retries: int = Field(default=1, ge=0, le=3)

    discovery_schedule_interval_seconds: int = Field(default=86400, ge=300, le=604800)
    scheduler_poll_seconds: int = Field(default=30, ge=5, le=300)

    llm_cheap_provider: str | None = None
    llm_cheap_model: str | None = None
    llm_reasoning_provider: str | None = None
    llm_reasoning_model: str | None = None
    llm_writing_provider: str | None = None
    llm_writing_model: str | None = None
    llm_request_timeout_seconds: int = Field(default=60, ge=5, le=300)
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    screening_request_reserve_cny: float = Field(default=0.25, ge=0)
    research_request_reserve_cny: float = Field(default=1.50, ge=0)
    content_request_reserve_cny: float = Field(default=2.50, gt=0)

    openai_api_key: str | None = None
    openai_api_base_url: str = "https://api.openai.com/v1"
    openai_input_cost_cny_per_million: float = Field(default=0, ge=0)
    openai_output_cost_cny_per_million: float = Field(default=0, ge=0)

    # DeepSeek 通过独立 Provider 身份调用，不能复用或覆盖 OPENAI_API_KEY。
    # 若不同任务使用不同价位模型，V0.1 应填写最高费率，避免低估预算。
    deepseek_api_key: str | None = None
    deepseek_api_base_url: str = "https://api.deepseek.com"
    deepseek_input_cost_cny_per_million: float = Field(default=0, ge=0)
    deepseek_output_cost_cny_per_million: float = Field(default=0, ge=0)

    # 图片任务默认走 RunningHub，但业务层只依赖 ImageProvider 合同。
    # GPU 自动预算保持 0；estimated_cost 只是提交前的保守预留值，不冒充供应商报价。
    image_provider: str = "runninghub"
    runninghub_api_key: str | None = None
    # 使用 RunningHub 海外版 API；中国站 .cn 不作为本项目默认入口。
    runninghub_base_url: str = "https://www.runninghub.ai"
    # 默认直接调用 GPT-Image-2.0 低价渠道版；workflow 保留给自定义 ComfyUI 工作流。
    runninghub_submit_mode: Literal["model_api", "workflow"] = "model_api"
    runninghub_image_model: Literal["gpt-image-2.0-low-price"] = (
        "gpt-image-2.0-low-price"
    )
    runninghub_aspect_ratio: Literal[
        "1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3"
    ] = "16:9"
    runninghub_resolution: Literal["1k", "2k", "4k"] = "2k"
    runninghub_workflow_id: str | None = None
    runninghub_prompt_node_id: str | None = None
    runninghub_prompt_field_name: str = "text"
    runninghub_estimated_cost_cny: float = Field(default=1.0, gt=0)
    runninghub_request_timeout_seconds: int = Field(default=30, ge=5, le=180)
    runninghub_poll_max_retries: int = Field(default=1, ge=0, le=3)
    runninghub_max_images_per_content: int = Field(default=2, ge=1, le=2)

    # 对象存储只负责永久副本；没有完整配置时，工厂必须拒绝创建 Provider。
    # endpoint_url 既可指 AWS S3，也可指 Cloudflare R2 的 S3 兼容端点。
    object_storage_provider: str | None = None
    # 相对路径按后端进程工作目录解析；数据库只保存 local:// 逻辑路径。
    object_storage_local_path: str = "data/generated-assets"
    object_storage_bucket: str | None = None
    # AWS S3 通常是 us-east-1 等明确区域；R2 可填写 auto，但也必须显式设置。
    object_storage_region: str | None = None
    object_storage_endpoint_url: str | None = None
    object_storage_access_key_id: str | None = None
    object_storage_secret_access_key: str | None = None
    object_storage_expected_bucket_owner: str | None = None
    # 这是“临时结果 URL”的来源白名单，不是浏览器 CORS 白名单。
    object_storage_allowed_hosts: str = ""
    object_storage_max_object_bytes: int = Field(default=10_000_000, ge=1024, le=100_000_000)
    object_storage_request_timeout_seconds: int = Field(default=30, ge=1, le=180)

    telegram_bot_token: str | None = None
    telegram_allowed_chat_id: str | None = None
    telegram_webhook_secret: str | None = None
    telegram_api_base_url: str = "https://api.telegram.org"
    telegram_request_timeout_seconds: int = Field(default=15, ge=1, le=120)
    telegram_max_retries: int = Field(default=1, ge=0, le=3)
    # 默认关闭：只有三项条件都明确满足时，Scheduler 才会创建并发送日报。
    # 时间固定按 Asia/Shanghai 解释，避免服务器 UTC 日期与用户当天不一致。
    telegram_daily_digest_enabled: bool = False
    telegram_daily_digest_time: str = Field(default="09:00", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")

    # L2 默认关闭浮动镜像：只有显式配置了 sha256 镜像时才能运行。
    # 这样不会因为一个 tag 在远端被替换，就悄悄改变沙箱环境。
    test_sandbox_enabled: bool = False
    test_sandbox_docker_binary: str = "docker"
    test_sandbox_python_image: str | None = None
    test_sandbox_node_image: str | None = None
    test_sandbox_timeout_seconds: int = Field(default=120, ge=10, le=1800)
    test_sandbox_cpus: float = Field(default=1.0, gt=0, le=4)
    test_sandbox_memory_mb: int = Field(default=512, ge=128, le=4096)
    test_sandbox_pids_limit: int = Field(default=128, ge=32, le=512)
    test_sandbox_max_files: int = Field(default=120, ge=1, le=1000)
    test_sandbox_max_source_bytes: int = Field(default=2_000_000, ge=1024, le=50_000_000)
    test_sandbox_max_log_characters: int = Field(default=80_000, ge=1000, le=500_000)
    # 运行期采样只用于证明容器实际观察到的资源使用量；它不改变任何调度周期。
    test_sandbox_resource_sample_interval_seconds: int = Field(default=2, ge=1, le=30)
    test_l2_auto_cost_limit_cny: float = Field(default=0, ge=0)

    @property
    def is_development(self) -> bool:
        return self.app_env.lower() == "development"

    def llm_api_key(self, provider_name: str | None) -> str | None:
        """按 Provider 返回对应凭据，未知供应商保持未配置。"""

        provider = (provider_name or "").strip().lower()
        if provider == "openai":
            return self.openai_api_key
        if provider == "deepseek":
            return self.deepseek_api_key
        return None

    def llm_task_configured(self, task: str) -> bool:
        """统一判断任务配置，避免 Dashboard 与 Worker 对“已配置”口径不一致。"""

        if task == "screening":
            provider, model = self.llm_cheap_provider, self.llm_cheap_model
        elif task == "research":
            provider, model = self.llm_reasoning_provider, self.llm_reasoning_model
        elif task == "writing":
            provider, model = self.llm_writing_provider, self.llm_writing_model
        else:
            return False
        normalized_provider = (provider or "").strip().lower()
        if normalized_provider == "openai":
            pricing_ready = (
                self.openai_input_cost_cny_per_million > 0
                and self.openai_output_cost_cny_per_million > 0
            )
        elif normalized_provider == "deepseek":
            pricing_ready = (
                self.deepseek_input_cost_cny_per_million > 0
                and self.deepseek_output_cost_cny_per_million > 0
            )
        else:
            pricing_ready = False
        return bool(provider and model and self.llm_api_key(provider) and pricing_ready)

    @property
    def reddit_subreddit_list(self) -> tuple[str, ...]:
        return tuple(value.strip() for value in self.reddit_subreddits.split(",") if value.strip())

    @property
    def object_storage_allowed_host_list(self) -> tuple[str, ...]:
        """返回规范化域名列表；空列表意味着拒绝所有外部图片下载。

        白名单只接受裸域名，避免把 URL、路径或通配符误当成安全边界。
        """

        hosts = tuple(
            value.strip().lower()
            for value in self.object_storage_allowed_hosts.split(",")
            if value.strip()
        )
        invalid = [
            value
            for value in hosts
            if any(char in value for char in ("://", "/", "\\", "*", "@", "?", "#", ":"))
        ]
        if invalid:
            raise ValueError("OBJECT_STORAGE_ALLOWED_HOSTS must contain bare hostnames only")
        return hosts


@lru_cache
def get_settings() -> Settings:
    return Settings()
