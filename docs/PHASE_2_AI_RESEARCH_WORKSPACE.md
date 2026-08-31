# Phase 2 — AI 初筛、证据研究与真实工作台

## 交付边界

- 便宜模型初筛：严格输出相关性、6 项评分、决策和一句理由。
- 深度研究：读取官方仓库元数据、README、Release 和公开 Issue，输出结构化报告。
- 事实边界：分开 `OFFICIAL_CLAIM / EXTERNAL_EVIDENCE / SYSTEM_INFERENCE`；本阶段禁止生成 `TEST_EVIDENCE`。
- OpenAI Responses API 适配器、任务级 Provider Router、有限重试、错误归一化和 token/成本记录。
- 付费 Job 在请求前预留预算，超过每日上限则进入 `WAITING_APPROVAL`，不调用 Provider。
- Dashboard 和 Projects 已改读真实 API；详细报告和证据在右侧 Drawer 按需展开。

## 配置 Provider

本阶段第一个实现是 OpenAI，但业务层只依赖 `LLMProvider`，模型名不写死。在 `.env` 中按实际账号填写：

```dotenv
LLM_CHEAP_PROVIDER=openai
LLM_CHEAP_MODEL=<你选定的便宜模型>
LLM_REASONING_PROVIDER=openai
LLM_REASONING_MODEL=<你选定的推理模型>
OPENAI_API_KEY=<只放在本地 .env>
OPENAI_INPUT_COST_CNY_PER_MILLION=<根据当前模型价格换算>
OPENAI_OUTPUT_COST_CNY_PER_MILLION=<根据当前模型价格换算>
```

价格为 `0` 代表未配置价格，不代表请求免费。此时 Job 会保守地把事前预留额记为已消耗，避免实际付费请求被当成零成本。

## 手动执行

先运行 Discovery 并从 Projects API 或数据库取得 `project_id`：

```bash
uv run --project backend python -m app.cli screen-project --project-id <project_id>
uv run --project backend python -m app.cli research-project --project-id <project_id>
```

初筛和研究都以“用户 + 项目 + 日期 + Prompt 版本”幂等。已成功的同日任务直接返回已有结果，不重复付费。

## API 与 UI

- `GET /api/v1/dashboard`：今日发现、待批准、完成 Job、当日 AI 成本和 Top Projects。
- `GET /api/v1/projects`：真实项目列表。
- `GET /api/v1/projects/{id}`：项目元数据、完整研究和分层证据。
- `POST /api/v1/projects/{id}/actions`：`SAVE / WATCH / IGNORE / RESTORE`。

当 API 未连接、数据为空或 LLM 未配置时，界面显示真实状态，不回退到演示数据。该阶段当时尚无登录鉴权；现已由 Phase 14 的单用户私有 API 边界补齐。

## 官方依据

- [OpenAI Responses API 创建请求](https://developers.openai.com/api/reference/cli/resources/responses/methods/create)
- [GitHub Repository Contents API](https://docs.github.com/en/rest/repos/contents)
- [GitHub Issues REST API](https://docs.github.com/en/rest/issues/issues?apiVersion=latest)

## 已验证

- 35 项后端自动测试通过，包含 Provider 结构化请求、有限重试、限流、异常输出记账、预算拦截、事实边界和禁止假实测。
- 前端 Lint 和 Vinext 生产构建通过。
- Alembic 在临时 SQLite 库中从 base 升级到 head 并完整回退；PostgreSQL 方言离线 DDL 生成通过。
- 2026-08-31 用公开 GitHub API 真实采集 5 个仓库，Dashboard / Projects / Detail / Save API 和前端 SSR 端到端读取通过。

## 未验证边界

- 本机没有用户授权的 OpenAI Key，因此没有发起真实付费 LLM 请求；已用模拟 HTTP Provider 验证合同和数据边界。
- 当前主机无 Docker，本阶段迁移尚未在真实 PostgreSQL 实例执行。
- Scheduler、Telegram、陌生代码测试和内容生成不属于 Phase 2。
