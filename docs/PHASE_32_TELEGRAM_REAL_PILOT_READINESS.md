# Phase 32 — Telegram 真实收发验收准备

执行日期：2026-09-02

## 已完成的受控验收

- 独立 Worktree：`自动采集agent-phase32-telegram-pilot`；分支：`codex/phase32-telegram-pilot`。
- 独立 PostgreSQL 开发库：`project_intelligence_phase32_dev`。只运行 base → head 与 `alembic check`，未连接 Phase 30 数据库或进程。
- Telegram Fake Provider / Webhook / Outbox 定向测试：`12 passed`。
- 覆盖：`sendMessage` 请求合同、有限 5xx 重试、429 不紧密重试、Webhook Secret、单 chat allowlist、重复 update 幂等、Digest 映射和 L1 仅入队边界。
- 没有调用真实 Telegram、GitHub、DeepSeek、RunningHub 或发布接口；没有新增自动发布能力。

## 真实验收前必须由用户提供/确认

1. `TELEGRAM_BOT_TOKEN`：通过安全环境变量或本机 Git 忽略 `.env` 提供，绝不粘贴到聊天、日志或 Git。
2. `TELEGRAM_ALLOWED_CHAT_ID`：只允许接收和发送到这个单一私有 chat；请提供数字 ID。
3. 可从互联网访问的 HTTPS Webhook URL，例如 `https://<your-domain>/api/v1/telegram/webhook`。它必须反向代理到**独立 Phase 32 API 端口**，不能使用或改动 Phase 30 端口和 LaunchAgent。
4. 可在本机安全生成的 `TELEGRAM_WEBHOOK_SECRET`。系统会用 Telegram 官方 Header 校验它，不输出该值。
5. 明确授权范围：只做一次 `/status` 往返和一次 `telegram-digest` → `telegram-send-outbox --limit 1`；不自动研究 URL、不执行 L2/L3、不调用付费 Provider、不发布内容。

## 获得授权后的安全步骤

1. 在独立 Phase 32 数据库与端口启动 API；先访问 `/health` 和 `/ready`，不启动 Scheduler。
2. 仅执行 `telegram-set-webhook --url <HTTPS URL>`。该命令会改变 Bot 的真实 Webhook，因此必须在用户确认 URL 后才执行。
3. 用户从 allowlist chat 发送 `/status`；验证 webhook 只写一条 update 和一条 pending outbox。
4. 执行一次 `telegram-send-outbox --limit 1`，验证 Telegram 返回 message id、Outbox 标为 SENT，且消息内容不包含 Secret、数据库 URL、绝对路径或供应商结果 URL。
5. 执行一次 Digest 收发；重复投递同一 update，确认不会重复排队或收费。
6. 把实际时间、message id（可脱敏）、数据库行数和 API/UI 截图写入独立报告；不导入或合并 Phase 30 运行数据。

## 明确边界

真实 Token、Chat ID 和公网 HTTPS URL 尚未由用户提供，因此 Phase 32 当前仅为 `CONTROLLED_VERIFIED`，不是真实 Telegram 收发验收。草稿继续只进入 Review Inbox；本阶段不会建立或调用发布 Provider。
