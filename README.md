# Project Intelligence OS

一个长期自动运行的 **AI 项目情报 + 深度研究 + 安全实测 + 私人知识库 + Persona 内容生产系统**。

> Phase 1 已完成：已建立可执行的 GitHub 发现基础闭环。当前 Web 界面仍是标明清楚的演示数据，真实数据接入界面属于 Phase 2。

## 开始前必读

1. 任何开发先读 [`PROJECT_MEMORY.md`](./PROJECT_MEMORY.md)。
2. UI 任务再读 [`DESIGN.md`](./DESIGN.md)。
3. 架构/数据任务再读 [`ARCHITECTURE.md`](./ARCHITECTURE.md)。

筛选、Persona 和内容任务分别参考 `DISCOVERY_PROFILE.md`、`PERSONA.md`、`VOICE.md` 和 `CONTENT_RULES.md`。

## 当前可用内容

- 高信息密度深色 Dashboard Shell。
- Dashboard / Projects / Test Lab / Content / Persona / Settings 信息架构。
- FastAPI 应用骨架、健康与就绪检查。
- PostgreSQL/Supabase 兼容数据模型起点与 Alembic 迁移。
- 持久 Job 的幂等创建、有限重试和重启恢复逻辑。
- GitHub 公开仓库搜索、统一 Candidate、确定性去重与指标快照。
- Fork / Archived / Disabled / 不活跃 / 低信号 / 无关 / Spam 规则过滤及原因保存。

还不可用：自动定时调度、HN/Reddit 采集、LLM 研究、Telegram、Docker 实测、Persona 学习、内容生成、RunningHub 生图。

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

## 执行一次 GitHub 发现

先启动 PostgreSQL 并升级数据库，然后执行：

```bash
uv run --project backend python -m app.cli discover-github \
  --query 'animation in:name,description fork:false archived:false pushed:>=2026-08-01' \
  --max-results 10
```

命令会输出 Job ID、成功/失败状态、发现数、过滤数、新建项目数和去重数。同一用户、日期、查询和数量的重复命令会复用同一 Job，不重复采集。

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

- 当前：Phase 1 GitHub Discovery 基础闭环已完成。
- 下一步：Phase 2 AI Initial Screening、Research Engine 和真实 Dashboard / Projects 数据。
- 完整路线与禁止范围以 [`PROJECT_MEMORY.md`](./PROJECT_MEMORY.md) 为准。
