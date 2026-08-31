# Phase 3 — Telegram Daily Digest 与 URL Research

## 交付边界

- Telegram webhook 使用官方 Secret Token Header 验签。
- 只允许 `TELEGRAM_ALLOWED_CHAT_ID` 指定的单一聊天，其他 chat 在落库前拒绝。
- Telegram `update_id` 数据库唯一；重复 webhook 不重复建 Job、收藏/忽略或排队回复。
- Top 5 Digest 只选已初筛、相关且未忽略的项目；不用未筛选项目凑数。
- 支持简单自然语言：今日推荐、系统状态、深扒/收藏/忽略第 N 个。
- 支持直接发公开 GitHub 仓库 URL：Webhook 只入队，Worker 再取真实仓库并进入初筛/研究。
- 回复先写入 Outbox，由独立命令调用 Telegram Bot API，不让 webhook 被外部发送阻塞。

## 安全配置

`.env` 中填写：

```dotenv
TELEGRAM_BOT_TOKEN=<BotFather 生成的私密 Token>
TELEGRAM_ALLOWED_CHAT_ID=<只允许你的 chat id>
TELEGRAM_WEBHOOK_SECRET=<自行生成的长随机字符串>
```

Token 和 Secret 只放本地/部署环境，不提交。Webhook URL 必须是可被 Telegram 访问的 HTTPS 后端地址：

```bash
uv run --project backend python -m app.cli telegram-set-webhook \
  --url 'https://<你的受保护后端>/api/v1/telegram/webhook'
```

这条命令会修改 Bot 的真实 webhook，只应在确认部署地址后由用户执行。Phase 14 已保护其他工作台 API；Telegram webhook 仍必须独立通过 Secret Header 和 chat allowlist。

## 运行命令

```bash
# 生成/复用今日 Top 5，写入 Outbox
uv run --project backend python -m app.cli telegram-digest

# 处理 Telegram 发来的 GitHub URL 或“深扒第 N 个”
uv run --project backend python -m app.cli telegram-process-research --limit 10

# 发送待发 Outbox
uv run --project backend python -m app.cli telegram-send-outbox --limit 20
```

生产环境由 cron / Scheduler 定时调用 Digest、Research Worker 和 Outbox 命令。当前仓库已提供幂等的单次执行入口，未引入 Redis 或常驻队列系统。

## 指令边界

- “今天有什么值得看的？” → 今日 Digest。
- “收藏第二个” / “忽略第一个” → 使用最近 Digest 的固定项目顺序。
- “深扒第三个” → 建立研究 Job，仍受 AI 每日预算闸门限制。
- “测试第二个” → 明确告知 Phase 4 安全闸门尚未建立，本次不执行代码。
- “做成小红书” → 明确告知内容引擎尚未开放，不生成/发布伪内容。
- 其他网页 URL → 当前如实告知未支持；Phase 3 只完成验收标准要求的 GitHub URL 研究。

## 官方依据

- [Telegram Bot API：Webhook Secret Token 与 sendMessage](https://core.telegram.org/bots/api/)
- [Telegram Webhook 官方说明](https://core.telegram.org/bots/webhooks)

## 已验证

- 57 项后端自动测试通过；其中覆盖 webhook 验签、chat allowlist、重复 update、自然语言意图、Top 5、序号动作、未授权测试拦截、Outbox、Provider 有限重试/限流和 URL Worker。
- Alembic 在临时 SQLite 完整升级/回退，PostgreSQL 方言离线 DDL 生成通过。
- 前端 Lint 和生产构建继续通过。
- 2026-08-31 使用本地假 Telegram Secret/chat 完成真实 webhook 重复投递，数据库只保存 1 个 Update 和 1 个 Job。
- 同一次端到端验证从公开 GitHub API 收录 `openai/openai-python`；因未配置 LLM，系统如实返回“Provider 配置所需”，没有发起付费请求。

## 尚未验证

- 用户未提供 Telegram Token/chat id/公网 webhook，因此未向真实 Telegram 账号发送消息，也未修改真实 Bot webhook。
- Telegram `sendMessage` 没有业务幂等键；系统能防止重复 update 重复排队，但如果进程恰好在 Telegram 成功接收后、本地标记 `SENT` 前崩溃，仍有极小概率重复发送。
