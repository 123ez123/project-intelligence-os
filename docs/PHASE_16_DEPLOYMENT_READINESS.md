# Phase 16 — 真实部署条件预检

## 命令

```bash
cd backend
uv run python -m app.cli deployment-readiness
```

这是只读预检：不连接数据库、不调用 Provider、不创建账号、不打印 URL 中的密码或任何 Token。

## 核心试航条件

只有以下项目全部通过，状态才是 `READY_FOR_CORE_PILOT`：

- `APP_ENV` 不是 development；
- `DATABASE_URL` 是非占位 PostgreSQL 目标；
- `API_ACCESS_TOKEN` 至少 32 字符；
- `WEB_ORIGIN` 使用 HTTPS；
- 发现间隔至少是 Scheduler 轮询间隔的 2 倍。

Reddit、Telegram、LLM、RunningHub、Docker L2 和对象存储单独报告。它们不阻止 GitHub/HN 核心试航，但会阻止完整 V0.1 外部验收。

## 当前主机实测

2026-09-01 运行结果为 `NOT_READY`：

- 阻塞核心试航：仍是 development、默认 PostgreSQL 占位连接、未配置 API Token、WEB_ORIGIN 不是 HTTPS；
- 已通过：Scheduler 时间参数；
- 外部能力未就绪：Reddit、Telegram、LLM、RunningHub、Docker L2、对象存储。

因此本阶段没有擅自启动生产常驻，也没有把本地临时 SQLite 试航写成生产部署成功。
