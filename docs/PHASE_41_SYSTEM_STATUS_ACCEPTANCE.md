# Phase 41：系统运行状态中心

## 已实现

- Settings API 增加 owner 隔离的只读 `system_status` 摘要。
- 首层状态严格区分尚未启动、正常、需要关注和已停止；详情提供来源状态、失败/卡住 Job 计数和今日 AI 成本。
- API 不返回 Secret、Token、数据库地址、Provider 原始结果/错误、PID、marker、绝对路径或 Phase 30 信息。
- Settings UI 首层仅显示总状态、最近活动时间和短原因，细节使用折叠区域。

## 验证

- 后端全量：`180 passed`
- 前端 lint：通过
- 前端生产构建：通过
- 未执行真实 Provider、Telegram 或 Phase 30 运行环境。
- 独立 PostgreSQL Schema 检查未执行：本任务未提供可安全使用的独立数据库连接，避免触碰 Phase 30。
