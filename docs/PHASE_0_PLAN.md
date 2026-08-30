# Phase 0 实施计划

## 当前仓库评估

2026-08-31 确认为 **Empty Greenfield Project**。无旧代码、无数据迁移、无兼容性约束。

## Phase 0 交付

- 长期产品记忆、设计系统、架构边界、开发说明和环境变量示例。
- 可运行的高密度深色 Web 工作台 Shell。
- FastAPI + PostgreSQL/Supabase 兼容数据起点。
- SystemJob 的幂等、有限重试、状态转移和重启恢复起点。
- 构建、测试、Secret 和改动边界检查。

## 本阶段不做

真实采集、LLM 调用、Telegram、陌生项目执行、内容生成、Persona 更新和 RunningHub 调用。

## 验收

1. 五份必要项目文档存在且边界一致。
2. Web 构建成功，Dashboard 首屏能识别产品目的。
3. API 健康/就绪端点结构明确。
4. 首次数据库迁移可供 PostgreSQL 使用。
5. Job 幂等、有限重试和恢复有自动化测试。
6. 仓库无真实 Secret，无 Phase 0 范围外的真实外部调用。

