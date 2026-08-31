from dataclasses import asdict, dataclass
import shutil
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from app.core.config import Settings


@dataclass(frozen=True)
class DeploymentCheck:
    key: str
    ready: bool
    required_for_core: bool
    detail: str


def _database_check(settings: Settings) -> DeploymentCheck:
    try:
        url = make_url(settings.database_url)
        postgresql = url.drivername.startswith("postgresql")
        placeholder = any(
            "change_me" in str(value or "").lower()
            for value in (url.username, url.password, url.database)
        )
        ready = postgresql and not placeholder and bool(url.host and url.database)
    except Exception:
        ready = False
    return DeploymentCheck(
        key="postgresql_target",
        ready=ready,
        required_for_core=True,
        detail=(
            "已配置非占位 PostgreSQL 目标（地址和凭据不输出）"
            if ready
            else "需要非占位 PostgreSQL DATABASE_URL；SQLite/默认示例不能用于连续运行"
        ),
    )


def collect_deployment_readiness(settings: Settings) -> dict[str, Any]:
    """只读检查真实部署条件；不连接数据库，不打印任何 Secret。"""

    api_token_ready = bool(settings.api_access_token and len(settings.api_access_token) >= 32)
    web_origin_ready = urlsplit(settings.web_origin).scheme == "https"
    timing_ready = settings.discovery_schedule_interval_seconds >= settings.scheduler_poll_seconds * 2
    reddit_ready = bool(settings.reddit_client_id and settings.reddit_client_secret)
    telegram_ready = bool(
        settings.telegram_bot_token
        and settings.telegram_allowed_chat_id
        and settings.telegram_webhook_secret
    )
    llm_ready = bool(
        settings.llm_cheap_provider
        and settings.llm_cheap_model
        and settings.openai_api_key
    )
    runninghub_ready = bool(
        settings.runninghub_api_key
        and settings.runninghub_workflow_id
        and settings.runninghub_prompt_node_id
    )
    docker_ready = bool(
        settings.test_sandbox_enabled
        and shutil.which(settings.test_sandbox_docker_binary)
        and settings.test_sandbox_python_image
        and "@sha256:" in settings.test_sandbox_python_image
    )

    checks = [
        DeploymentCheck(
            key="production_mode",
            ready=not settings.is_development,
            required_for_core=True,
            detail="APP_ENV 已设为生产" if not settings.is_development else "APP_ENV 仍是 development",
        ),
        _database_check(settings),
        DeploymentCheck(
            key="private_api_token",
            ready=api_token_ready,
            required_for_core=True,
            detail=(
                "API 私有 Token 已配置且长度合格（值不输出）"
                if api_token_ready
                else "需要至少 32 字符的 API_ACCESS_TOKEN"
            ),
        ),
        DeploymentCheck(
            key="https_web_origin",
            ready=web_origin_ready,
            required_for_core=True,
            detail="WEB_ORIGIN 使用 HTTPS" if web_origin_ready else "生产 WEB_ORIGIN 必须使用 HTTPS",
        ),
        DeploymentCheck(
            key="scheduler_timing",
            ready=timing_ready,
            required_for_core=True,
            detail=(
                "Scheduler 轮询和发现间隔关系有效"
                if timing_ready
                else "发现间隔必须至少是轮询间隔的 2 倍"
            ),
        ),
        DeploymentCheck(
            key="reddit_oauth",
            ready=reddit_ready,
            required_for_core=False,
            detail="Reddit OAuth 已配置（值不输出）" if reddit_ready else "缺少 Reddit OAuth，Reddit 来源将单独失败",
        ),
        DeploymentCheck(
            key="telegram",
            ready=telegram_ready,
            required_for_core=False,
            detail="Telegram 三项配置已设置（值不输出）" if telegram_ready else "Telegram Top 5 尚不能真实发送",
        ),
        DeploymentCheck(
            key="llm",
            ready=llm_ready,
            required_for_core=False,
            detail="低成本 LLM 路由已配置（值不输出）" if llm_ready else "AI 初筛/研究仍缺真实 LLM 配置",
        ),
        DeploymentCheck(
            key="runninghub",
            ready=runninghub_ready,
            required_for_core=False,
            detail="RunningHub 已配置（值不输出）" if runninghub_ready else "RunningHub 真实 GPU 仍不可用",
        ),
        DeploymentCheck(
            key="docker_l2",
            ready=docker_ready,
            required_for_core=False,
            detail="Docker L2 与固定 Python 镜像已配置" if docker_ready else "Docker L2 条件仍不完整",
        ),
        DeploymentCheck(
            key="object_storage",
            ready=False,
            required_for_core=False,
            detail="当前没有对象存储 Provider，图片永久副本仍待实现",
        ),
    ]
    core_ready = all(item.ready for item in checks if item.required_for_core)
    return {
        "status": "READY_FOR_CORE_PILOT" if core_ready else "NOT_READY",
        "core_ready": core_ready,
        "full_v0_1_external_ready": all(item.ready for item in checks),
        "checks": [asdict(item) for item in checks],
    }
