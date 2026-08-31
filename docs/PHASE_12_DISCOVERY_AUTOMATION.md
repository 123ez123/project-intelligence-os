# Phase 12 — 三来源自动发现与持久化调度

## 本阶段交付

- Hacker News：使用官方 Firebase v0 的 story list + item API，只读获取公开故事。
- Reddit：只使用带 OAuth 身份和明确 User-Agent 的官方 Data API，不用匿名页面抓取绕过规则。
- 统一 Candidate：`canonical_url` 表示被讨论项目，`source_url` 保存社区原帖；同一个 GitHub 项目可跨 HN/Reddit 合并，同时保留每条来源证据。
- 持久化 Scheduler：三个来源的 `next_run_at`、payload、lease 和最近错误保存在数据库；重启后补一个错过周期并把游标推进到未来，不制造补跑风暴。
- 来源隔离：Scheduler 只提交 Job；Discovery Worker 顺序执行。Reddit 未配置或一个来源失败时，只失败该 Job，不阻断其他来源。
- Dashboard：只显示“自动采集正常 / 待首次运行 / 需要查看”和来源数，详细 Job 仍留在系统内部。

## 使用边界

一次调度并处理当前队列：

```bash
cd backend
uv run python -m app.cli scheduler-tick
```

常驻运行：

```bash
cd backend
uv run python -m app.cli scheduler-serve
```

Reddit 没有 OAuth 配置时，其 Job 会明确记录 `REDDIT_CONFIGURATION_REQUIRED`；系统不会回退到匿名抓取。真实生产常驻仍需要进程管理器或平台 Worker 保持该命令运行。

## 依据与未验证项

- HN API 路径和字段依据 Y Combinator 官方 `HackerNews/API` 文档。
- Reddit 列表、OAuth Access Info 和 User-Agent 边界依据 Reddit 官方 API 文档与 Data API Terms。
- 本阶段使用模拟 HTTP 验证 HN/Reddit Schema、认证头和错误边界；没有伪称已用用户 Reddit 凭据完成真实采集。
- 真实无人值守稳定性需要后续 3–7 天运行记录；当前测试只证明确定性状态机和重启补跑行为。
