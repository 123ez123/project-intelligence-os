# Phase 42 — Telegram Control Acceptance

## 已验证

- `/status` 使用系统健康 domain 聚合结果，来源显示为 `GitHub / Hacker News / Reddit` 的可读状态，时间标明 UTC。
- owner 隔离、重复 update/reply 收敛、待批准数量、失败来源与其他来源正常状态均有真实 `ingest_update` 服务测试。
- HELP 保留 `/top5`、`/status`、收藏/忽略/深扒和 GitHub URL 等常用入口，测试限制短文案长度。
- 旧 Route 三引号实现已删除；API 只负责 domain → response 映射。
- Settings API 与 Telegram 都会保留共享聚合产生的待批准、待审核计数，不以默认 0 掩盖真实状态。

## 测试证据

- `uv run --project backend pytest backend/tests -q`：`189 passed`
- `npm run lint`：通过
- `npm run build`：通过
- 独立 PostgreSQL `project_intelligence_phase42_dev`：base → `20260902_0014` 通过，`alembic check` 无漂移
- Secret/边界扫描：通过；未发现摘要输出 Secret、Token、路径、原始错误、PID 或 marker。

## 未验证

- 未调用真实 Telegram、Provider、GitHub 或 Phase 30 环境。
