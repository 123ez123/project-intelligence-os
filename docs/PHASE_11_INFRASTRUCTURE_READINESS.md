# Phase 11 — 真实基础设施验收预检

Phase 11 先提供只读预检，避免在没有授权或运行时的情况下误发起真实付费请求。

运行：

```bash
uv run --project backend python -m app.cli phase11-readiness
```

预检只输出每项是否就绪和简短原因，不输出 API Key、Token 或连接串；返回 `NOT_READY` 时退出码为 1，并不会连接 RunningHub、PostgreSQL、Docker 或对象存储。

2026-08-31 本机实测：发现 `psql` 客户端；未发现 Docker/Podman；没有 RunningHub 配置；项目尚未配置对象存储。因此当前不能执行真实 GPU、Docker L2 或对象存储验收。PostgreSQL 客户端存在不等于 PostgreSQL 实例可连接，仍需用户授权和实例地址后再做只读迁移验收。
