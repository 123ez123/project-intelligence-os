# Phase 9 — RunningHub ImageProvider 与 Generated Asset

Phase 9 只把生图任务接入一个可替换的异步 Provider 合同，不把业务层写死在供应商接口上，也不在未批准时消耗 GPU 预算。2026-09-01 更新后，默认提交方式改为 RunningHub 海外版的 GPT-Image-2.0 文生图低价渠道版；旧 ComfyUI 工作流模式继续保留。

## 已实现闭环

```text
内容版本 + 图片 Prompt
        ↓ 本地保存请求（不调用 Provider）
WAITING_APPROVAL（GPU 自动预算 ¥0）
        ↓ 用户明确批准
QUEUED → SUBMITTING → RUNNING
        ↓
V2 查询 → SUCCEEDED / FAILED
```

- 每个内容版本最多保留 2 次图片生成尝试，取消的尝试也计入上限。
- 资产固定关联 `project_id`、`content_draft_id`、`content_version_id` 和 `source_version_number`，不会随草稿后续编辑漂移。
- `request_id`、Job 唯一键和数据库状态条件更新共同防止重复提交；RunningHub 没有被官方确认的提交幂等键。
- 提交超时、服务端错误、非 JSON 或缺少 `taskId` 都进入 `SUBMIT_UNKNOWN`，禁止自动重试，必须先人工核对供应商任务与费用。
- 取消只记录 `CANCEL_REQUESTED`，收到取消 ACK 不等于已退款或已终止；后续查询确认后才收敛，已提交任务的费用未知时按预留额保守结算。

## RunningHub 官方合同边界

本阶段根据 2026-09-01 查到的 RunningHub 海外版官方资料实现，API Base URL 固定为 `https://www.runninghub.ai`；当前只完成本地配置与受控替身测试，未调用真实外部接口或付费任务：

- 工作流提交：`POST /task/openapi/create`，返回 `taskId` 和任务状态；详见 [RunningHub 海外版 API 文档](https://pre.runninghub.ai/runninghub-api-doc-en/) 的 ComfyUI Workflows。
- 状态与结果查询：[`POST /openapi/v2/query`](https://pre.runninghub.ai/runninghub-api-doc-en/api-425767807)。旧状态接口已停止维护，旧结果接口已标记废弃。
- ComfyUI 取消：[`POST /task/openapi/cancel`](https://pre.runninghub.ai/runninghub-api-doc-en/api-425761095)。官方没有确认所有标准模型任务都支持取消。
- 错误分类参考[官方错误码表](https://pre.runninghub.ai/runninghub-api-doc-en/doc-8287467)；项目只保存脱敏后的错误码和简短信息。
- 官方费用字段可能出现在 `usage.consumeMoney` 和 `usage.thirdPartyConsumeMoney`；原始 `usage/results` 会保存到 `result_data`，实际费用缺失时按预留额保守记账。
- 官方没有公开通用提交幂等键、结果 URL 长期有效期或跨区域复用保证；本项目不做这些假设。

## 当前默认模型

- 提交模式：`model_api`
- 模型身份：`gpt-image-2.0-low-price`
- 官方接口：`POST /openapi/v2/rhart-image-g-2/text-to-image`
- 请求比例：`16:9`
- 请求分辨率：`2k`
- API Base URL：`https://www.runninghub.ai`
- 官方资料：[`GPT-Image-2.0 文生图低价渠道版`](https://pre.runninghub.ai/runninghub-api-doc-en/api-448184541)

低价渠道版支持请求 1K/2K/4K，但 RunningHub 官方明确说明它不保证精准输出 2K/4K，多数情况下仍可能返回 1K。系统因此只记录“请求 2K”，不会把结果冒充为已验证 2K。若把 `RUNNINGHUB_SUBMIT_MODE` 改成 `workflow`，才重新要求工作流 ID 和 Prompt 节点 ID。

## API / Worker

- `POST /api/v1/content/drafts/{draft_id}/assets`：登记图片请求，要求当前内容版本和本地请求 ID；未配置 Provider 或版本过期时拒绝。
- `POST /api/v1/assets/{asset_id}/approve`：批准一次 GPU 请求，才把 Job 放入队列。
- `GET /api/v1/assets/{asset_id}`：读取单个资产状态。
- `POST /api/v1/assets/{asset_id}/cancel`：取消待处理或已提交任务；已提交任务采用 best-effort 状态核对。
- `POST /api/v1/assets/{asset_id}/reconcile`：人工核对 `SUBMIT_UNKNOWN`，可补录远端 task ID、结果 URL、实际费用，并恢复轮询或结算。
- `image-process-assets --limit N`：一次提交/轮询已批准任务；不会把不确定提交重新排队。

## 界面边界

Content 主列表不增加按钮墙。图片能力在草稿详情 Drawer 的折叠区域内：首层只显示当前版本的 0–2 个候选、状态和一个主要动作；历史版本、Provider 任务细节和成本信息按需展开。成功结果才显示图片，`SUBMIT_UNKNOWN` 明确提示不要重试。

## 验证与事实边界

- 自动测试使用受控 Fake HTTP/Provider，覆盖成功、V2 轮询、完整结果数组、费用字段、限流、未知提交、HTTPS URL、审批、幂等、候选上限和 API 状态。
- 默认模型回归验证了低价版端点、Bearer Header、`2k`、`16:9` 请求体和旧工作流兼容路径；当前后端总测试数为 164 项。
- Phase 26 已唯一提交一张真实 GPT-Image-2.0 低价渠道图片；RunningHub 返回费用 ¥0.0150，下载文件实际为 PNG `2048 × 1152`。这只证明本次样本，不改变官方“不保证精准 2K”的边界。
- `result_url` 只是供应商结果线索；Phase 25 已接入本地永久归档，但只有真实下载、校验和写入成功后才填写 `storage_path`。
- 评分卡、数据表、性能图和文字信息卡继续由 HTML/React/Template Renderer 生成，不调用 AI 生图。

真实调用、域名、本地归档与安全预览证据见 [`PHASE_26_REAL_PILOT.md`](./PHASE_26_REAL_PILOT.md)。
