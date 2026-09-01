# Phase 24 — DeepSeek 语言模型 Provider

## 本阶段完成

- 增加 `DeepSeekResponsesProvider`，支持当前初筛、深度研究和内容写作共用的 `LLMProvider` 合同。
- 使用 DeepSeek 官方 Responses API 的 JSON Schema 结构化输出，不要求视觉模型，也不发送图片。
- DeepSeek 的请求、Token 和估算成本以 `provider=deepseek` 独立记录，不冒充 OpenAI。
- Provider Router 支持 `openai` 与 `deepseek` 按任务选择；没有匹配供应商 Key 时安全失败，不会降级到其他 Key。
- Dashboard 和部署预检使用统一的任务配置判断，能够正确识别 DeepSeek。

## 配置

```env
LLM_CHEAP_PROVIDER=deepseek
LLM_CHEAP_MODEL=<用户选择的 DeepSeek 文本模型>
LLM_REASONING_PROVIDER=deepseek
LLM_REASONING_MODEL=<用户选择的 DeepSeek 推理模型>
LLM_WRITING_PROVIDER=deepseek
LLM_WRITING_MODEL=<用户选择的 DeepSeek 写作模型>

DEEPSEEK_API_KEY=
DEEPSEEK_API_BASE_URL=https://api.deepseek.com
DEEPSEEK_INPUT_COST_CNY_PER_MILLION=0
DEEPSEEK_OUTPUT_COST_CNY_PER_MILLION=0
```

价格不写死在代码中，因为供应商价格和汇率会变化。若三个任务混用不同价位模型，V0.1 应填写其中最高费率，避免低估成本；费率为 0 时配置会安全失败，未知价格不会被当成免费。真实调用前仍受每类请求预留额和每日 AI 预算约束。

## 已验证

- `/responses` 请求、`store=false` 与严格 JSON Schema 参数。
- DeepSeek 独立用量身份、Token 读取和人民币估算成本。
- 工厂按任务选择 DeepSeek，并在缺 Key 时拒绝创建 Provider。
- 原 OpenAI Provider 回归保持通过。
- 后端全量 152 项测试、前端 Lint、生产构建和 Python 编译通过。

## Phase 26 真实验证

- `deepseek-v4-flash` 已分别完成一次初筛、研究和写作结构化请求，Schema 均通过；可确认 Token 和高峰保守费用见 [`PHASE_26_REAL_PILOT.md`](./PHASE_26_REAL_PILOT.md)。
- 首次默认思考请求曾返回 `incomplete`，因此请求合同增加可选 `reasoning_effort`；低成本结构化打点显式使用 `none`，未设置时仍保持供应商默认行为。
- 价格已按执行时官方高峰价格配置，但 API 估算不等于供应商账单实扣；缓存和首次 incomplete 的精确费用仍需控制台对账。
- 当前语言模型链路是纯文本；图片质检属于未来独立的视觉 Provider，不应增加每次文字任务的成本。
