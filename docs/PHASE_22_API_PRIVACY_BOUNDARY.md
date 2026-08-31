# Phase 22 — API 所有权与摘要隐私边界

## 本阶段完成

- 通用 Jobs API 创建任务时绑定配置中的单一 owner。
- 读取 Job 时同时校验 `job_id` 与当前 owner；其他 owner 和历史无 owner 任务统一返回 404。
- 跨 owner 复用当前全局唯一的幂等键时返回 409，不返回既有任务内容。
- Dashboard 的最近完成任务只返回 `id`、`job_type`、`completed_at`，不再返回原始 Provider result。

## 为什么要这样做

Dashboard 是决策入口，不是调试数据面板。供应商返回值可能包含临时签名 URL、查询参数或低频调试信息，不应穿过首页摘要边界。Jobs API 虽然当前是单用户 V0.1，也必须在数据库查询阶段绑定 owner，不能依赖前端隐藏。

## 已验证

- 当前 owner 创建和读取 Job。
- 其他 owner 与历史无 owner Job 均不可读取。
- 跨 owner 幂等键冲突不会泄露已有 Job。
- Dashboard 响应不包含嵌套 Provider payload 或签名 URL。
- 后端全量 145 项测试、前端 Lint 和生产构建通过。

## 边界

- 当前数据库的 `request_id` / `dedupe_key` 仍是全局唯一，符合单用户 V0.1。未来若正式支持多用户，需要通过迁移改成 owner 维度的唯一约束；本阶段不提前扩建多租户系统。
- Generated Asset 详情中的临时预览地址不属于 Dashboard 摘要，本阶段没有改变。永久证据仍以对象存储归档成功后的 `storage_path` 和 SHA-256 为准。
- 这些自动测试证明实现边界，不等于真实 S3/R2、RunningHub 或生产部署验收。
