# Project Intelligence OS

一个长期自动运行的 **AI 项目情报 + 深度研究 + 安全实测 + 私人知识库 + Persona 内容生产系统**。

> Phase 5 实现已完成：Test Lab 已增加 L2 三道闸门、最小权限 Docker 合同、运行证据和 Claim Verification。当前主机无 Docker，真实 L2 验收仍待执行。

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

还不可用：当前主机的真实 Docker L2 执行、外部依赖自动安装、浏览器 Demo 截图、L3 敏感测试、内置常驻 Scheduler、HN/Reddit 采集、Persona 学习、内容生成、RunningHub 生图。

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

- 当前：Phase 5 L2 实现已完成；真实 Docker 验收因主机无运行时待补。
- 下一步：Phase 6 Persona、Voice、Rules 与 Examples。
- 完整路线与禁止范围以 [`PROJECT_MEMORY.md`](./PROJECT_MEMORY.md) 为准。
