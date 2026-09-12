#!/usr/bin/env python3
"""Hermes 调用 Project Intelligence OS 的本机只读桥。

本脚本只有 GET 请求，且不会打印 Token、请求头或服务器原始错误。它应由
Hermes Skill 调用，而不是作为给用户的通用 Shell 工具。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


# 让从 `backend/scripts` 直接运行时也能导入项目配置。
BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402


def _request(path: str) -> dict:
    settings = Settings()
    token = settings.hermes_access_token
    if not token:
        raise RuntimeError("Hermes 只读桥尚未配置。请在本机 .env.hermes 填写 HERMES_ACCESS_TOKEN。")

    base_url = settings.hermes_api_base_url.rstrip("/")
    request = Request(
        f"{base_url}{path}",
        headers={"X-Hermes-Access-Token": token, "Accept": "application/json"},
        method="GET",
    )
    try:
        with urlopen(request, timeout=10) as response:  # noqa: S310 - URL only comes from local configuration.
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        # 只向聊天层提供稳定错误码，避免把服务内部信息或凭据带回微信。
        raise RuntimeError(f"Project Intelligence OS 查询失败（HTTP {exc.code}）。") from exc
    except URLError as exc:
        raise RuntimeError("Project Intelligence OS 当前未启动或本机连接不可用。") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Hermes 项目情报只读查询")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("brief", help="查询今日摘要、待处理事项与 Top 5")
    search = commands.add_parser("search", help="按项目名称或简介搜索")
    search.add_argument("query", help="用户给出的项目关键词")
    search.add_argument("--limit", type=int, default=5, choices=range(1, 6))
    args = parser.parse_args()

    try:
        if args.command == "brief":
            result = _request("/api/v1/hermes/brief")
        else:
            result = _request(
                f"/api/v1/hermes/projects?query={quote(args.query)}&limit={args.limit}"
            )
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
