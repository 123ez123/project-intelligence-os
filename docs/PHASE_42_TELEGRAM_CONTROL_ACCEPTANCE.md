# Phase 42 Telegram 遥控收口

- `/top5` 与“今天有什么值得看的”共用 Daily Digest；序号继续绑定最新 Digest 快照。
- `/status` 与 Settings API 共用 `app.system_health.service.get_system_health`，仅输出状态、来源、聚合计数和今日成本。
- Telegram status 按当前 owner 聚合；保留 allowlist、update/outbox 幂等、预算和安全闸门。
- HELP 仅展示 `/top5`、`/status`、序号收藏/忽略/深扒和 GitHub URL。

验证：后端全量 `187 passed`；前端 lint 未运行，因环境缺少 `oxlint`；未连接真实 Telegram、Provider 或 Phase 30 运行实例。
