# Phase 43 — 每日 Telegram Top 5 最小可靠闭环验收

## 实现范围

- 新增默认关闭的 `TELEGRAM_DAILY_DIGEST_ENABLED=false`；只有它、Telegram bot token 和 allowed chat id 同时存在时，Scheduler 才处理自动日报。
- `TELEGRAM_DAILY_DIGEST_TIME` 采用 `HH:MM` 格式，固定按 `Asia/Shanghai` 解释，默认 `09:00`。
- 到点后复用既有 `ensure_daily_digest`、`TelegramDigest` 每日唯一约束和 `dispatch_pending_outbox`。发送范围明确限制为该日报关联的单条 Outbox。
- Digest 创建采用 savepoint + 唯一键竞争回读；并发 Scheduler、同日重复 tick 和进程重启不会创建第二份日报或重复发送已标记 `SENT` 的消息。
- Provider 失败沿用 Outbox 最多三次尝试；第三次后标为 `FAILED`，后续 tick 不再发请求。
- Scheduler 心跳摘要仅含 `DISABLED`、`NOT_CONFIGURED`、`BEFORE_SCHEDULE`、`PROCESSED` 等受控状态及计数；不输出 Token、chat id、数据库 URL、原始错误、PID 或绝对路径。
- Settings 的既有 Telegram 折叠详情增加只读自动日报结论，不增加主页面按钮：关闭、缺配置、待处理、已发送或停止重试。

## 自动测试证据

- `uv run --project backend pytest backend/tests -q`：`196 passed`
- `npm run lint`：通过
- `npm run build`：通过
- `backend/tests/test_scheduler.py` 覆盖默认关闭、缺配置、上海时间点前/后、同日重复 tick/模拟重启、owner 隔离、只发送目标 Outbox，以及 Fake Provider 连续失败三次后的停止重试和无 Secret 泄漏。
- `backend/tests/test_telegram_service.py` 模拟并发 Scheduler 触发数据库日报唯一键竞争，验证落后一方会回读已存在的 Digest/Outbox。
- `backend/tests/test_system_health.py` 覆盖 Settings 的自动日报安全状态输出，不返回 token 或 chat id。

## 数据库验收

- 本阶段不修改 ORM 表或 Alembic revision；复用已有 `telegram_digests` 的 `(owner_id, chat_id, digest_date)` 唯一约束及 `telegram_outbox` 的 dedupe key。
- 独立 `project_intelligence_phase43_test` 已实际执行 `upgrade head` 至 `20260902_0014`，随后 `alembic check` 报告 `No new upgrade operations detected.`；未触碰 Phase 30 的观察库、LaunchAgent、日志、端口或 Worktree。

## 未验证边界

- 未调用真实 Telegram、DeepSeek、RunningHub、GitHub 或其他外部服务。
- Telegram `sendMessage` 没有业务幂等键；若远端已成功但本地写入 `SENT` 前进程崩溃，仍存在 Telegram 已知的极端重复送达边界。
- Phase 30 固定观察环境未被读取、修改或管理；它仍只允许 Discovery。
