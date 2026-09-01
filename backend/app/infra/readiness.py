from dataclasses import asdict, dataclass
import shutil
from typing import Any

from app.core.config import Settings


@dataclass(frozen=True)
class ReadinessCheck:
    key: str
    ready: bool
    detail: str


def collect_readiness(settings: Settings) -> dict[str, Any]:
    """收集 Phase 11 的只读条件，不读取或输出任何 Secret 值。"""

    try:
        allowed_hosts = settings.object_storage_allowed_host_list
    except ValueError:
        allowed_hosts = ()
    storage_provider = (settings.object_storage_provider or "").strip().lower()
    local_storage_ready = bool(
        storage_provider == "local"
        and (settings.object_storage_local_path or "").strip()
        and allowed_hosts
    )
    remote_storage_ready = bool(
        storage_provider in {"s3", "r2"}
        and (settings.object_storage_bucket or "").strip()
        and (settings.object_storage_region or "").strip()
        and (settings.object_storage_access_key_id or "").strip()
        and (settings.object_storage_secret_access_key or "").strip()
        and (storage_provider != "r2" or (settings.object_storage_endpoint_url or "").strip())
        and allowed_hosts
    )
    storage_ready = local_storage_ready or remote_storage_ready
    runninghub_mode = settings.runninghub_submit_mode.strip().lower()
    runninghub_ready = bool(
        settings.runninghub_api_key
        and (
            runninghub_mode == "model_api"
            or (
                runninghub_mode == "workflow"
                and settings.runninghub_workflow_id
                and settings.runninghub_prompt_node_id
            )
        )
    )

    checks = [
        ReadinessCheck(
            key="postgresql_client",
            ready=shutil.which("psql") is not None,
            detail="发现 psql 客户端" if shutil.which("psql") else "未发现 psql 客户端",
        ),
        ReadinessCheck(
            key="docker_runtime",
            ready=shutil.which(settings.test_sandbox_docker_binary) is not None,
            detail=(
                f"发现 {settings.test_sandbox_docker_binary}"
                if shutil.which(settings.test_sandbox_docker_binary)
                else f"未发现 {settings.test_sandbox_docker_binary}，不执行 L2"
            ),
        ),
        ReadinessCheck(
            key="runninghub_configuration",
            ready=runninghub_ready,
            detail=(
                "RunningHub Key 与默认直接模型参数已设置（值不输出）"
                if runninghub_ready and runninghub_mode == "model_api"
                else (
                    "RunningHub Key、工作流和 Prompt 节点映射已设置（值不输出）"
                    if runninghub_ready
                    else "RunningHub 提交配置不完整；不发起真实 GPU 请求"
                )
            ),
        ),
        ReadinessCheck(
            key="object_storage",
            ready=storage_ready,
            detail=(
                "本地永久图片目录和来源白名单已配置（路径不输出）"
                if local_storage_ready
                else (
                    "S3/R2 永久存储已配置（凭据不输出）"
                    if remote_storage_ready
                    else "未完整配置永久存储或来源白名单；图片不会伪装成已归档"
                )
            ),
        ),
    ]
    return {
        "status": "READY" if all(item.ready for item in checks) else "NOT_READY",
        "checks": [asdict(item) for item in checks],
        "safe_to_run_real_calls": all(item.ready for item in checks),
    }
