# Phase 15 — API / Scheduler 运行部署契约

## 两个独立进程

生产环境至少需要两个进程，共用同一个 PostgreSQL 和同一套服务端 Secret：

```bash
# Web API
uv run uvicorn app.main:app --host 0.0.0.0 --port "$APP_PORT"

# 常驻调度与 Discovery Worker
uv run python -m app.cli scheduler-serve --process-limit 10
```

发布前先执行 `uv run alembic upgrade head`。平台应分别对两个进程设置自动重启；不能只启动 API 后就把页面上的“已排程”当成后台正在运行。

## 持久心跳和单实例

- `scheduler_runtimes` 保存 instance ID、启动时间、最近心跳、停止时间和最近一轮摘要。
- 第二个常驻 Scheduler 发现现有新鲜心跳时返回 `ALREADY_RUNNING`，避免双实例重复扫队列。
- 心跳超过 `3 × SCHEDULER_POLL_SECONDS` 可由新实例接管；旧实例随后不能再写心跳。
- 收到 `SIGINT/SIGTERM` 时写入 `stopped_at`，Dashboard 能区分 `RUNNING / STOPPED / STALE / NOT_STARTED`。
- 一次性的 `scheduler-tick` 不写常驻心跳，因此不会被界面误报成后台长期运行。

## 真实受控验证

2026-09-01 使用一次性 SQLite 数据库运行真实常驻进程：

- 第一轮提交 3 个来源，GitHub/HN 成功，未配置 Reddit 单独失败；
- 5 秒轮询下后续空轮保持心跳；
- 同数据库第二实例被确定性拒绝并返回退出码 2；
- 向第一实例发送中断后，数据库写入 `STOPPED`，`stopped_at` 与最后心跳一致。

该验证证明进程合同、单实例和优雅退出；它仍不等于生产 PostgreSQL 上 3–7 天连续稳定性验收。

## 部署边界

- Sites 只托管前端，不运行 Python API/Scheduler。
- `API_ACCESS_TOKEN`、数据库密码、Provider Key 只放部署 Secret，不进 Git 或浏览器环境变量。
- API 可以由平台健康检查 `/health` 和 `/ready`；Scheduler 健康以数据库心跳为准。
- V0.1 不引入 Redis；现有数据库 Job、lease、dedupe 和 Scheduler runtime 足以支撑当前单用户规模。
