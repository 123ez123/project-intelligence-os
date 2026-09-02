# Phase 41 — System Health Acceptance

## 已实现

- 新增 owner 隔离只读 `GET /api/v1/system-health`，Settings 响应同时包含摘要。
- 首层仅返回总状态、最近活动时间和受控短原因；详情返回来源状态、卡住/失败 Job 数、今日 AI 成本和 Telegram 结论。
- 不返回 Secret、Token、数据库地址、原始 `result`/`error`、PID、marker、绝对路径或 Phase 30 信息。
- Settings UI 使用“先结论、后折叠详情”，桌面/手机保持单一主信息层级。

## 测试证据

- 后端全量：`186 passed`。
- 前端：`npm run lint`、`npm run build` 通过。
- Phase 41 定向测试：owner 隔离、正常、停止、过期、来源部分失败、无数据、Job 心跳、成本聚合和脱敏通过。
- 独立 PostgreSQL `project_intelligence_phase41_dev` 使用受限测试角色完成 `upgrade head` 与 `alembic check`，无 Schema 漂移。
- 本机 API/Web 真实返回独立 PostgreSQL 数据；Settings 在桌面与 `390×844` 手机视口完成浏览器回验。首层只显示结论、短原因和最近活动，来源、Job、成本与 Telegram 保持折叠。

## 未验证

- 没有调用真实 Telegram 或 Provider；页面验收数据为独立 PostgreSQL 中的合成数据。
- 没有连接或修改 Phase 30 运行环境；Phase 30 最终连续运行结论仍须等待观察窗口结束。
