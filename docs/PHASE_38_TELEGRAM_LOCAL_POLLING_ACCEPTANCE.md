# Phase 38 — Telegram 本地安全轮询验收

- 在独立 PostgreSQL 库中，`getUpdates` 一次性受限轮询已真实读取 1 条 allowlist 更新，并经既有幂等、Outbox 链路真实回包。
- 实际意图为 `HELP`，不是 `/status`；未伪造 `/status`，未发送 Digest。
- webhook 非空时轮询 fail-closed；cursor 按 owner 独立持久化，未授权更新不进入业务记录但会推进 offset。
- 未触碰 Phase 30；本地轮询仅补充本机场景，不能替代未来 HTTPS webhook。
