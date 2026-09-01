# Project Intelligence OS

一个长期自动运行的 **AI 项目情报 + 深度研究 + 安全实测 + 私人知识库 + Persona 内容生产系统**。

> Phase 28 已完成本机 PostgreSQL 16.15 真实迁移验收：正向升级、存量草稿回填、独立降级/重升级、Schema 对齐、约束/索引和 owner 隔离均已回验。完整证据见 [`docs/PHASE_28_REAL_POSTGRESQL_MIGRATION_ACCEPTANCE.md`](./docs/PHASE_28_REAL_POSTGRESQL_MIGRATION_ACCEPTANCE.md)。

## 开始前必读

1. 任何开发先读 [`PROJECT_MEMORY.md`](./PROJECT_MEMORY.md)。
2. UI 任务再读 [`DESIGN.md`](./DESIGN.md)。
3. 架构/数据任务再读 [`ARCHITECTURE.md`](./ARCHITECTURE.md)。

筛选、Persona 和内容任务分别参考 `DISCOVERY_PROFILE.md`、`PERSONA.md`、`VOICE.md` 和 `CONTENT_RULES.md`。

## 当前可用内容

- 简洁深色 Dashboard，只聚焦今日值得看、待处理、已完成和成本。
- Dashboard / Projects / Test Lab / Content / Persona / Settings 信息架构。
- FastAPI 应用骨架、健康与就绪检查。
- PostgreSQL/Supabase 兼容数据模型起点与 Alembic 迁移。
- 持久 Job 的幂等创建、有限重试和重启恢复逻辑。
- GitHub 公开仓库搜索、统一 Candidate、确定性去重与指标快照。
- Fork / Archived / Disabled / 不活跃 / 低信号 / 无关 / Spam 规则过滤及原因保存。
- 严格 Schema 的 AI 初筛和证据约束研究。
- OpenAI Responses Provider 适配、有限重试、用量记录和每日 ¥10 预算闸门。
- 读取真实 FastAPI 数据的 Dashboard / Projects / 详情 Drawer。
- Telegram webhook 验签、单 chat allowlist、重复 update 幂等和 Outbox。
- 只推荐已完成初筛项目的每日 Top 5 Digest。
- Telegram 自然语言序号操作和公开 GitHub URL 受控研究入口。
- GitHub commit 固定的 L1 静态核验、C 级可信度、风险证据和安全决策。
- 真实 Test Lab 列表与报告 Drawer；项目列表首层显示最新测试状态。
- L2 安全 / 成本 / 沙箱三道闸门，固定镜像、无网络、非 root 和资源限制。
- 脱敏运行日志、资源采样、Claim Verification 状态与 L1 溯源。
- 可持久的 Long-Term Persona / Style Memory / Recent Taste 三层记忆。
- Voice、Content Rules、真实 Example Library 和 Persona Suggestion 人工确认流程。
- X / 小红书草稿 Job、Research / Test / Evidence / Persona 固定输入和写作 Provider 成本闸门。
- 独立 AI Taste / Fact Gate、确定性事实检查、最多一次自动返修和真实 Review Inbox。
- L1/C 静态核验不得写成“我实测”；质量门通过后也只能人工标记 `READY`，不会自动发布。
- AI 原稿、AI 返修和用户修改的不可变 Content Version，并发编辑和幂等保存。
- 结构化 Diff、Learning Event 和 30 天 Recent Taste 信号；一次修改不会改长期 Persona。
- 同一白名单信号至少来自两个不同草稿才会生成 `PENDING` Suggestion，接受前不改长期规则。
- Ready 决定绑定具体版本；编辑 Ready 草稿会回到 Draft，`PUBLISHED` 内容不允许直接编辑。
- RunningHub 图片请求只在草稿 Drawer 内渐进展开；每个内容版本最多 2 次尝试，GPU 自动预算为 ¥0，批准前不调用 Provider。
- 结果状态、完整结果数组、费用元数据和未知提交状态均可追踪；评分卡和数据卡仍由 HTML/React 生成。
- Generated Asset 详情现在同时记录永久副本路径、归档尝试/失败信息、内容 SHA-256、MIME 类型和大小；临时 `result_url` 不会被冒充为永久证据。

还不可用：当前主机的真实 Docker L2 执行、真实用户编辑样本、真实 S3/R2 云存储上传/回验、未配置 OAuth 的 Reddit 真实采集、3–7 天 Scheduler 连续运行证据、外部依赖自动安装、L3 敏感测试和自动发布。DeepSeek 与 RunningHub 已完成一次小额样本验收，不代表连续生产稳定性或供应商长期分辨率保证。

## 环境需求

- Node.js `>=22.13`
- Python `>=3.10`
- `uv`
- Docker / Docker Compose（本地 PostgreSQL）

## 首次配置

```bash
cp .env.example .env
cp .dev.vars.example .dev.vars
npm install
uv sync --project backend --extra dev
docker compose up -d postgres
uv run --project backend alembic -c backend/alembic.ini upgrade head
```

`.env` 只放本地真实配置，不能提交。GitHub Token 可选；不填也能读公开仓库，但官方限额更低。

AI 初筛/研究的 Provider、模型、Key 和当前模型价格必须显式配置。价格会变化，不在代码中臆测或写死；详见 [`docs/PHASE_2_AI_RESEARCH_WORKSPACE.md`](./docs/PHASE_2_AI_RESEARCH_WORKSPACE.md)。

## 执行一次 GitHub 发现

先启动 PostgreSQL 并升级数据库，然后执行：

```bash
uv run --project backend python -m app.cli discover-github \
  --query 'animation in:name,description fork:false archived:false pushed:>=2026-08-01' \
  --max-results 10
```

命令会输出 Job ID、成功/失败状态、发现数、过滤数、新建项目数和去重数。同一用户、日期、查询和数量的重复命令会复用同一 Job，不重复采集。

## 执行 AI 初筛和研究

Provider 配置完成后，对已发现项目执行：

```bash
uv run --project backend python -m app.cli screen-project --project-id <project_id>
uv run --project backend python -m app.cli research-project --project-id <project_id>
```

系统会先预留成本；超过当日 AI 预算时不调用付费 Provider。

## Telegram 遥控

配置 Bot Token、单一允许的 chat id 和 webhook secret 后，可使用：

```bash
uv run --project backend python -m app.cli telegram-digest
uv run --project backend python -m app.cli telegram-process-research --limit 10
uv run --project backend python -m app.cli telegram-send-outbox --limit 20
```

详细安全配置和 webhook 步骤见 [`docs/PHASE_3_TELEGRAM_REMOTE.md`](./docs/PHASE_3_TELEGRAM_REMOTE.md)。

## L1 静态核验

```bash
uv run --project backend python -m app.cli test-lab-queue-l1 --project-id <project_id>
uv run --project backend python -m app.cli test-lab-process-l1 --limit 10
```

L1 只读取公开 GitHub 文件，不 clone、安装或运行代码。策略、证据边界和真实验证见 [`docs/PHASE_4_TEST_LAB_L1.md`](./docs/PHASE_4_TEST_LAB_L1.md)。

L2 默认关闭，只有固定 commit 的 L1 安全结论、成本和沙箱策略同时通过才能入队。配置、命令和当前验证边界见 [`docs/PHASE_5_L2_SANDBOX.md`](./docs/PHASE_5_L2_SANDBOX.md)。

Persona 工作区会把已确认的长期信息、表达偏好和内容底线持久化；长期规则只有在带多条证据的建议被用户接受后才更新。边界见 [`docs/PHASE_6_PERSONA_WORKSPACE.md`](./docs/PHASE_6_PERSONA_WORKSPACE.md)。

## 生成待审核内容草稿

语言模型可选择 OpenAI 或 DeepSeek。项目示例默认路由到 DeepSeek 文本模型；复制 `.env.example` 后，需要填写 `DEEPSEEK_API_KEY`，并按当时官方价格填写人民币/百万 Token 的输入、输出费率。未知价格不会被当成免费，配置不完整时系统会在发起请求前拒绝执行。完整边界见 [`docs/PHASE_24_DEEPSEEK_PROVIDER.md`](./docs/PHASE_24_DEEPSEEK_PROVIDER.md)。

先配置写作 Provider / Model / Key 和当前价格，并确保项目已有 Research Report、已完成 Test Report 和 Persona。然后可以从 Content 页入队，或执行：

```bash
uv run --project backend python -m app.cli content-queue-draft \
  --project-id <project_id> --channel XIAOHONGSHU
uv run --project backend python -m app.cli content-process-drafts --limit 5
```

Content Worker 会生成草稿、单独检查事实与 AI 味，必要时只返修一次。L1/C 只能写“静态核验”，不能写成“实测”。所有结果只进 Review Inbox，不自动发布。完整合同、已验证项和真实 LLM 未执行边界见 [`docs/PHASE_7_CONTENT_ENGINE.md`](./docs/PHASE_7_CONTENT_ENGINE.md)。

用户在 Content Drawer 中修改草稿后，系统会新增版本、记录 Diff 和 Learning Event，而不会覆盖 AI 原稿。只有两个不同草稿重复出现同一确定性信号才生成待确认 Suggestion；详见 [`docs/PHASE_8_CONTENT_LEARNING.md`](./docs/PHASE_8_CONTENT_LEARNING.md)。

图片请求在草稿详情的“AI 图片候选”折叠区完成；先保存待批准请求，再由用户明确批准 GPU 任务。默认通过 RunningHub 海外版 `https://www.runninghub.ai` 调用 GPT-Image-2.0 文生图低价渠道版，请求 `2k`、`16:9`；低价渠道不保证实际返回 2K。异步 Worker 命令为 `image-process-assets --limit 10`，完整边界见 [`docs/PHASE_9_RUNNINGHUB_IMAGE_PROVIDER.md`](./docs/PHASE_9_RUNNINGHUB_IMAGE_PROVIDER.md)。

图片成功后，默认通过 `LocalObjectStorageProvider` 写入 `data/generated-assets`；内部路径不下发浏览器，Content Drawer 通过受保护 API 显示安全缩略图。图片目录不会上传 GitHub。完整边界见 [`docs/PHASE_25_LOCAL_ASSET_STORAGE.md`](./docs/PHASE_25_LOCAL_ASSET_STORAGE.md)。未来云端部署仍可切换 S3/R2。

## 启动

终端 1：

```bash
npm run dev
```

终端 2：

```bash
uv run --project backend uvicorn app.main:app --reload --app-dir backend
```

- Web：以终端中 `Local` URL 为准。
- API：`http://localhost:8000`
- API 文档：`http://localhost:8000/docs` （仅开发环境）。
- Vinext 本地服务端使用 `.dev.vars` 连接 API；只设置 shell 中的 `API_BASE_URL` 不会成为 Cloudflare Worker binding。若页面显示“真实数据暂未连接”，先确认 `.dev.vars` 已从示例复制并重启前端。

## 测试与检查

```bash
npm run build
npm run lint
uv run --project backend pytest backend/tests
```

Phase 10/11 历史验收：闭环回归与基础设施预检已完成；当时未执行的真实 PostgreSQL 迁移已由 Phase 28 在独立本机测试库补齐，Docker L2 和真实 S3/R2 仍未执行。

Phase 12：HN/Reddit Adapter、统一 Candidate、跨来源去重和持久化 Scheduler 已实现。一次运行使用 `cd backend && uv run python -m app.cli scheduler-tick`，常驻使用 `scheduler-serve`。当前自动测试 111 项通过；真实连续运行结论需 Phase 13 取证。

Phase 13/14：GitHub/HN 真实只读试航成功，Reddit 未配置时保持单源失败；真实样本已推动规则修正。生产 API 现为 fail-closed Bearer，Sites 浏览器写操作经同源服务端代理。后端自动测试 115 项通过。

Phase 15：API 与 Scheduler 双进程契约、Scheduler 单实例心跳和优雅停止已实现；Dashboard 现在能识别常驻进程未运行/停止/失联，而不是只看最近 Job。后端自动测试增至 117 项。

Phase 16：`deployment-readiness` 会无 Secret 泄露地检查生产模式、PostgreSQL、API Token、HTTPS、Scheduler 和外部能力。当前环境结果为 `NOT_READY`，未启动伪生产常驻；后端自动测试增至 119 项。

## 目录说明

```text
app/                   Web 页面
components/            Web 组件
backend/app/           FastAPI 与业务底座
backend/alembic/       数据库迁移
backend/tests/         后端测试
PROJECT_MEMORY.md      最高优先级长期产品记忆
DESIGN.md              UI / UX 规则
ARCHITECTURE.md        系统架构与边界
```

## 当前阶段与下一步

- 当前：Phase 27 已完成真实端到端单次闭环；Phase 28 已在两个独立 PostgreSQL 测试库完成迁移、降级保护和 owner 隔离验收。
- 下一步：补 Docker L2、Reddit、Telegram 和 3–7 天连续运行证据；生产/Supabase PostgreSQL 另行验证密码/TLS、备份恢复和最小权限。
- Phase 11 预检：`uv run --project backend python -m app.cli phase11-readiness` 的历史记录保留当时环境事实；后续 PostgreSQL 迁移结果以 [`docs/PHASE_28_REAL_POSTGRESQL_MIGRATION_ACCEPTANCE.md`](./docs/PHASE_28_REAL_POSTGRESQL_MIGRATION_ACCEPTANCE.md) 为准。
- 完整路线与禁止范围以 [`PROJECT_MEMORY.md`](./PROJECT_MEMORY.md) 为准。
