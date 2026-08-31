# Phase 7 — Content Engine 与 Review Inbox

Phase 7 已建立 X / 小红书草稿的证据约束生成链路、独立 AI Taste / Fact Gate 和真实 Review Inbox。它是“生成待审核草稿”系统，不是自动发布系统。

## 已实现的闭环

1. 只有同时存在 Research Report、已完成 Test Report 和已初始化 Persona 的项目才能入队。
2. Job 在入队时锁定 Research Report、Test Run、Persona 版本、样本库修订和渠道；幂等身份同时包含生成、质量与返修 Prompt 版本，相同输入复用同一 Job，不重复入队。
3. 生成输入由 Research Evidence、Test Evidence / Claim Verification、已接受 Persona、启用中的 Voice / Content Rules 和最多 3 条主题相似的真实正向样本组成。
4. 写作 Provider 返回严格 Schema：标题、正文、关键事实和它们引用的 `evidence_key`。业务层会再次校验 Schema 和证据键。
5. 初稿由分离的 AI Taste / Fact Gate 检查 AI 套话、营销腔、夸张、机械结构、虚构经历、虚构测试、事实错误和 Persona 不一致。
6. 如初稿未通过，系统只允许自动返修一次，然后再检查一次；最终仍未通过就保留为 `FAILED` 草稿，不再自动改写。
7. 草稿不论是 `PASSED` 还是 `FAILED` 都只进 Review Inbox。只有质量门通过的草稿才能由用户标记为 `READY`；`READY` 仍不代表已发布。

## 事实与测试表述边界

- Research 中的 `OFFICIAL_CLAIM / EXTERNAL_EVIDENCE / SYSTEM_INFERENCE` 和 Test 的 `TEST_EVIDENCE` 分开输入，不能互相冒充。
- L1 只是静态核验，可信度固定为 C；L1/C 草稿不得使用“我实测”、“我跑过”、“实际运行”等表述。
- 当前只有 L2、A/B 可信度，且已保存的官方测试结果为 `PASSED` 时，生成器才允许使用第一人称运行测试措辞。
- 这个限制同时存在于 Prompt 和确定性程序检查中；它不依赖写作模型“自觉”遵守。
- 通过官方 test suite 不会自动证明所有官方 Claim；未有 Claim 专属测量时仍保留 `NOT_TESTED`，并且这类 Claim 只作为禁止越界的边界输入，不能作为可引用证据。
- Phase 2 Research 尚未保存代码提交版本，因此 Research / Test 是否同版本会明确标记为 `UNVERIFIED`，不能据此声称已完成同版本验证。

## 数据、API 和执行入口

`content_drafts` 保存原稿、最终草稿、自动返修次数、质量报告、证据/输入快照、Persona 版本、Test Level / Confidence、Prompt 版本和 Provider / Model。`job_id` 唯一，防止 Worker 重试制造多份草稿。

- `GET /api/v1/content`：返回真实可生成项目、处理队列和 Review Inbox。
- `POST /api/v1/projects/{project_id}/content-drafts`：为 X 或小红书创建幂等草稿 Job。
- `GET /api/v1/content/drafts/{draft_id}`：查看草稿、质量报告和证据快照。
- `PATCH /api/v1/content/drafts/{draft_id}/ready`：人工确认质量门已通过的草稿。

```bash
uv run --project backend python -m app.cli content-queue-draft \
  --project-id <project_id> --channel XIAOHONGSHU
uv run --project backend python -m app.cli content-process-drafts --limit 5
```

Content Worker 继续使用现有的付费 Job 预算闸门。请求前预留成本，超出每日预算时进入 `WAITING_APPROVAL`，不先调用 Provider。
领取任务使用数据库条件更新，避免多个 Worker 同时发起付费调用。每一步还会发送稳定的 `X-Client-Request-Id` 便于供应商对账；该请求头是追踪标识，不冒充供应商计费幂等。内容 Job 不自动重试，避免外部结果不明确时重复付费。

## 已验证与未验证

- 2026-08-31：后端 82 项自动测试通过，其中 Phase 7 测试覆盖真实空状态、前置输入拒绝、相同输入幂等、原子领取、请求追踪、不可引用 Claim 边界、L1/C 伪“实测”表述拦截、最多一次返修和干净草稿不自我循环。
- 这些测试使用受控 Fake Provider，用于验证状态机、Schema、证据和成本边界。
- 当前没有配置用户授权的真实 LLM Key，因此尚未执行真实付费内容生成，也没有真实 X / 小红书草稿成果。不应把受控替身测试写成“真实 LLM 已验收”。

## Phase 8 / 9 边界

- Phase 8 才建立 Content Version / Diff、用户编辑结果、Learning Event 和从多次证据生成 Persona Suggestion。Phase 7 保存原稿与一次自动返修结果，但不宣称已完成用户修改学习闭环。
- Phase 9 才实现 RunningHub ImageProvider、生图异步状态、轮询/取回、成本和素材管理。Phase 7 不生图。
- 自动发布不属于 V0.1；`PUBLISHED` 只是为后续状态机保留的受控值，当前没有发布端点或发布 Provider。
