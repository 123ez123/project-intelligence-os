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
            ready=all(
                (
                    settings.runninghub_api_key,
                    settings.runninghub_workflow_id,
                    settings.runninghub_prompt_node_id,
                )
            ),
            detail=(
                "RunningHub Key、工作流和 Prompt 节点映射已设置（值不输出）"
                if all(
                    (
                        settings.runninghub_api_key,
                        settings.runninghub_workflow_id,
                        settings.runninghub_prompt_node_id,
                    )
                )
                else "缺少 RunningHub Key、工作流或 Prompt 节点映射；不发起真实 GPU 请求"
            ),
        ),
        ReadinessCheck(
            key="object_storage",
            ready=False,
            detail="当前项目未配置对象存储；GeneratedAsset.storage_path 保持为空",
        ),
    ]
    return {
        "status": "READY" if all(item.ready for item in checks) else "NOT_READY",
        "checks": [asdict(item) for item in checks],
        "safe_to_run_real_calls": all(item.ready for item in checks),
    }
