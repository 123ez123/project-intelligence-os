# Phase 11 — 真实基础设施验收预检

Phase 11 先提供只读预检，避免在没有授权或运行时的情况下误发起真实付费请求。

运行：

```bash
uv run --project backend python -m app.cli phase11-readiness
```

预检只输出每项是否就绪和简短原因，不输出 API Key、Token 或连接串；返回 `NOT_READY` 时退出码为 1，并不会连接 RunningHub、PostgreSQL、Docker 或对象存储。

2026-08-31 本机实测：发现 `psql` 客户端，`localhost:5432` 服务可接受连接，但项目默认的 `project_intelligence` role 不存在，现有数据库列表没有目标业务库；未发现 Docker/Podman；没有 RunningHub 配置；项目尚未配置对象存储。因此当前不能执行真实迁移、GPU、Docker L2 或对象存储验收。PostgreSQL 服务监听不等于项目数据库可用，仍需用户授权和目标 role/database 后再做迁移验收。
