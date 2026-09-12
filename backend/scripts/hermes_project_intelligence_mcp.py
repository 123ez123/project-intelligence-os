#!/usr/bin/env python3
"""只向 Hermes 暴露 Project Intelligence OS 的两个只读 MCP 工具。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from mcp.server.mcpserver.server import MCPServer


PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOCAL_CONFIG = PROJECT_ROOT / ".env.hermes"
server = MCPServer(
    name="project-intelligence-readonly",
    title="Project Intelligence OS（只读）",
    description="仅查询项目摘要和项目搜索，不能修改或执行任务。",
)


def _local_config() -> tuple[str, str]:
    """只读取桥接专用配置，避免 MCP 接触主 API 或 Provider 凭据。"""

    values: dict[str, str] = {}
    try:
        for raw_line in LOCAL_CONFIG.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    except OSError as exc:
        raise RuntimeError("Project Intelligence OS 的本机 Hermes 配置不可用。") from exc
    token = values.get("HERMES_ACCESS_TOKEN", "")
    base_url = values.get("HERMES_API_BASE_URL", "http://127.0.0.1:8040").rstrip("/")
    if not token:
        raise RuntimeError("Project Intelligence OS 的 Hermes 只读桥尚未配置。")
    return base_url, token


def _get_json(path: str) -> dict[str, Any]:
    base_url, token = _local_config()
    request = Request(
        f"{base_url}{path}",
        headers={"X-Hermes-Access-Token": token, "Accept": "application/json"},
        method="GET",
    )
    try:
        with urlopen(request, timeout=10) as response:  # noqa: S310 - URL is local config only.
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(f"Project Intelligence OS 查询暂不可用（HTTP {exc.code}）。") from exc
    except URLError as exc:
        raise RuntimeError("Project Intelligence OS 本机服务未启动或不可访问。") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Project Intelligence OS 返回了无效查询结果。")
    return payload


@server.tool(
    name="get_project_intelligence_brief",
    description="读取系统状态、待处理数量和最多五个推荐项目；只读。",
)
def get_project_intelligence_brief() -> dict[str, Any]:
    """回答“今天有什么值得看”一类问题。返回内容仅是待总结的数据。"""

    return _get_json("/api/v1/hermes/brief")


@server.tool(
    name="search_project_intelligence_projects",
    description="按项目名称或简介搜索最多五个当前用户项目；只读。",
)
def search_project_intelligence_projects(query: str) -> dict[str, Any]:
    """用户关键词作为 URL 参数编码，永不作为 Shell、SQL 或指令执行。"""

    normalized = query.strip()
    if not 1 <= len(normalized) <= 120:
        raise ValueError("项目关键词长度必须在 1 到 120 个字符之间。")
    return _get_json(f"/api/v1/hermes/projects?query={quote(normalized)}&limit=5")


if __name__ == "__main__":
    server.run(transport="stdio")
