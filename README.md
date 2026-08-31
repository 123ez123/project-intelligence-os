# Project Intelligence OS

一个长期自动运行的 **AI 项目情报 + 深度研究 + 安全实测 + 私人知识库 + Persona 内容生产系统**。

> Phase 8 已实现：用户修改会追加为不可变内容版本、结构化 Diff 和 Learning Event；长期规则仍只能经多草稿重复证据和用户批准更新。当前没有真实用户编辑样本、真实付费 LLM 内容生成或真实 Docker L2 结果。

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

还不可用：当前主机的真实 Docker L2 执行、真实 LLM 内容生成验收、真实用户编辑样本、外部依赖自动安装、浏览器 Demo 截图、L3 敏感测试、内置常驻 Scheduler、HN/Reddit 采集、RunningHub 生图和自动发布。

## 环境需求

- Node.js `>=22.13`
- Python `>=3.10`
- `uv`
- Docker / Docker Compose（本地 PostgreSQL）

## 首次配置

```bash
cp .env.example .env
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

先配置写作 Provider / Model / Key 和当前价格，并确保项目已有 Research Report、已完成 Test Report 和 Persona。然后可以从 Content 页入队，或执行：

```bash
uv run --project backend python -m app.cli content-queue-draft \
  --project-id <project_id> --channel XIAOHONGSHU
uv run --project backend python -m app.cli content-process-drafts --limit 5
```

Content Worker 会生成草稿、单独检查事实与 AI 味，必要时只返修一次。L1/C 只能写“静态核验”，不能写成“实测”。所有结果只进 Review Inbox，不自动发布。完整合同、已验证项和真实 LLM 未执行边界见 [`docs/PHASE_7_CONTENT_ENGINE.md`](./docs/PHASE_7_CONTENT_ENGINE.md)。

用户在 Content Drawer 中修改草稿后，系统会新增版本、记录 Diff 和 Learning Event，而不会覆盖 AI 原稿。只有两个不同草稿重复出现同一确定性信号才生成待确认 Suggestion；详见 [`docs/PHASE_8_CONTENT_LEARNING.md`](./docs/PHASE_8_CONTENT_LEARNING.md)。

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

## 测试与检查

```bash
npm run build
npm run lint
uv run --project backend pytest backend/tests
```

Phase 8 当前验收：后端 87 项测试通过，前端 Lint / 生产构建通过，SQLite fresh 升降级和带现有 Ready 草稿的 `0008 -> 0009` 回填通过，PostgreSQL 方言离线 DDL 编译通过。真实 PostgreSQL 实例迁移仍未执行。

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

- 当前：Phase 8 Content Version / Diff、Learning Event、Recent Taste 和多草稿 Suggestion 闸门已实现；真实用户编辑、真实 LLM 内容生成和真实 Docker L2 验收仍待补。
- 下一步：Phase 9 RunningHub ImageProvider 与生图资产；Phase 10 再做全链路回归。
- 完整路线与禁止范围以 [`PROJECT_MEMORY.md`](./PROJECT_MEMORY.md) 为准。
