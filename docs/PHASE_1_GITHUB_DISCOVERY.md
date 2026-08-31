# Phase 1 — GitHub Discovery 基础闭环

## 交付边界

- GitHub 公开仓库搜索与 latest release 补充。
- Candidate 统一化，Project / ProjectSource 确定性去重。
- Fork、Archived、Disabled、不活跃、低信号、无关和 Spam 规则过滤。
- 过滤原因与原始 Provider 元数据保存。
- 指标快照、Job 幂等、有限重试与重启恢复。

## 当前执行方式

Phase 1 只提供手动 CLI，尚未接 Scheduler。执行前需要 PostgreSQL 已启动且 Alembic 已升级到 head。

```bash
uv run --project backend python -m app.cli discover-github \
  --query 'animation in:name,description fork:false archived:false pushed:>=2026-08-01' \
  --max-results 10
```

`GITHUB_TOKEN` 可选。不认证请求也可搜索公开仓库，但可用限额更低。程序会遵循 `Retry-After` / `X-RateLimit-Reset`，对 403/429 不做紧密重试。

## 规则阈值的证据边界

关注词来自用户已确认的 `DISCOVERY_PROFILE.md`。不活跃天数、star 和新项目宽限阈值是 Phase 1 为了建立可测试闭环采用的初始假设，尚无用户标注数据证明其最优。被过滤 Candidate 会保留，后续可用真实错杀数据调整。

## 官方依据

- [GitHub REST API 限额](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
- [GitHub REST API 最佳实践](https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api)
- [GitHub Repositories REST API](https://docs.github.com/en/rest/repos/repos?apiVersion=latest)

## 已验证

- 23 项后端自动测试通过。
- Alembic 在临时 SQLite 验证库中从 base 升级到 head，再完整回退到 base 通过。
- PostgreSQL 方言的 upgrade 离线 DDL 编译通过；当前主机无 Docker，未能在真实 PostgreSQL 实例执行本阶段迁移。
- Python 编译检查和 `git diff --check` 通过。
- 2026-08-31 用未认证客户端完成一次真实只读 GitHub Search 冒烟测试，成功解析仓库 ID、列表字段、总数和限流响应头。

## 尚未实现

- 定时调度和每日自动运行。
- Hacker News / Reddit 数据源。
- AI Initial Screening / Research Engine。
- Dashboard / Projects 真实数据接入。
