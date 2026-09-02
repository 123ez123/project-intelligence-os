# Phase 41 — System Health Acceptance

## 已实现

- 新增 owner 隔离只读 `GET /api/v1/system-health`，Settings 响应同时包含摘要。
- 首层仅返回总状态、最近活动时间和受控短原因；详情返回来源状态、卡住/失败 Job 数、今日 AI 成本和 Telegram 结论。
- 不返回 Secret、Token、数据库地址、原始 `result`/`error`、PID、marker、绝对路径或 Phase 30 信息。
- Settings UI 使用“先结论、后折叠详情”，桌面/手机保持单一主信息层级。

## 测试证据

- 后端全量：`182 passed`。
- 前端：`npm run lint`、`npm run build` 通过。
- Phase 41 定向测试：owner 隔离、未启动、失败任务、成本聚合和脱敏通过。

## 未验证

- 未连接真实 PostgreSQL、Telegram、Provider 或 Phase 30 运行环境；仅使用项目测试夹具/Fake 数据。
