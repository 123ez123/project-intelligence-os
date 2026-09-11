# ARCHITECTURE.md — 系统架构

> 任何涉及架构、数据模型、Provider、Job、安全或部署的任务开始前，必须先读 `PROJECT_MEMORY.md` 和本文档。

## 1. Current Repository Assessment

- 初始状态：**Empty Greenfield Project**。
- 初始无历史代码、无 Git 仓库、无数据、无旧架构或兼容性负担。
- 现有方向：React/Vinext 前端工作台 + FastAPI 业务 API + PostgreSQL，Docker 用于开发依赖和未来隔离测试。
- Phase 9 已增加 RunningHub ImageProvider、异步 Generated Asset、GPU 批准闸门和成本追踪；Phase 17/18 又增加了可选对象存储归档、数据库租约和独立补偿命令；Phase 25 提供本地原子存储与 owner 隔离安全预览。Phase 29 已在 Docker 29.7.2 与固定 Python 基础镜像中完成一次真实项目 L2；官方测试失败仍作为失败证据保存，不以流程 Job 成功冒充测试通过。
- Phase 12 已增加 HN/Reddit 官方 API Adapter、跨来源 URL 去重和数据库持久化 Scheduler；真实连续运行仍待 Phase 13 取证。
- Phase 28 已在本机 PostgreSQL 16.15 的两个独立测试库完成 base/head 升级、存量草稿回填、完整降级/重升级、Schema 对齐、约束/索引和应用层 owner 隔离验收；它不等于生产/Supabase 或 3–7 天运行验收。
- Phase 30 已用固定 detached Worktree、独立 PostgreSQL 库和独立 LaunchAgent 完成 7 天真实 Scheduler 观察；它只执行 GitHub/HN/Reddit Discovery，不启动 HTTP 端口，也不配置 LLM、RunningHub、L2 或发布能力。GitHub/HN 连续成功，Reddit 因未配置 OAuth 连续明确失败；完整证据见 `docs/PHASE_30_FINAL_OBSERVATION_ACCEPTANCE.md`。

## 2. Proposed Architecture

```text
Telegram Bot                 Web Workspace (React / Vinext)
     |                                  |
     +------------------ HTTP API ------+
                                        |
                               FastAPI Application
                                        |
       +----------------+---------------+------------------+
       |                |               |                  |
  Discovery         Research         Test Lab           Content
  Engine            Engine           Orchestrator       Engine
       |                |               |                  |
       +----------- Domain Services / Policy -------------+
                        |        |        |
                  Job System  Budget   Provider Routers
                        |        |        |
                        +--- PostgreSQL -+
                                 |
             Scheduler / Worker Processes / Sandbox Worker
                                 |
                       Object/Evidence Storage
```

### 边界原则

1. **UI 不保存核心状态**：Project、Job、批准、成本、测试证据以后端为准。
2. **Route 不承载业务逻辑**：API Route 做验证、授权/所有权、调用 Service 和输出 Schema。
3. **耗时行为全部 Job 化**：Discovery、Research、Test、Content、Image 不在请求内长时阻塞。
4. **Provider 可替换**：业务只调用统一接口，不直接调用 OpenAI、RunningHub 等 SDK。
5. **安全和成本是闸门**：评分只能提高候选优先级，不能越过 Security Policy、Cost Check 和 Approval。
6. **n8n 不是核心依赖**：未来如用，只做外部服务胶水。

## 3. 代码分区

```text
/
├─ app/                     # Web 路由与页面
├─ components/              # UI primitive 与产品组件
├─ lib/                     # 前端小型共享逻辑
├─ backend/
│  ├─ app/
│  │  ├─ api/             # FastAPI routes
│  │  ├─ core/            # config / logging / enums
│  │  ├─ db/              # session / models / migrations support
│  │  ├─ jobs/            # job service / recovery / worker contracts
│  │  ├─ providers/       # LLM/Image 合同、Router 与适配器
│  │  ├─ prompts/         # 版本化 Prompt + 严格 schema
│  │  ├─ analysis/        # 初筛、研究与付费 Job 执行器
│  │  ├─ test_lab/        # L1/L2、安全策略、沙箱合同、证据与 Worker
│  │  ├─ content/         # 草稿入队、证据快照、质量门、Review Inbox 与 Worker
│  │  ├─ budget/          # 事前预留、释放与结算
│  │  ├─ storage/         # 对象存储合同、S3/R2 适配和图片归档服务
│  │  └─ main.py
│  ├─ alembic/                 # PostgreSQL 迁移
│  └─ tests/
├─ docs/                    # 阶段计划与运行说明
├─ PROJECT_MEMORY.md
├─ DESIGN.md
└─ ARCHITECTURE.md
```

## 4. 子系统边界

### Frontend

- 负责：扫描、比较、批准、查看证据、内容审核和 Persona Suggestion 确认。
- 不负责：定时调度、付费幂等、测试执行、真实安全判断。

### Backend / Domain Services

- 负责核心状态机、业务规则、预算安全、幂等、事实分层与可追踪性。
- 单用户 V0.1 也在核心实体保留 `owner_id/user_id`；暂不开发注册、公开登录和 RBAC。

### Database

- 生产目标 PostgreSQL，保持 Supabase 兼容。
- 所有重要状态有时间戳；状态用 Enum/受控值，禁止散落 Magic String。
- JSON 只存原始元数据、非稳定 Provider 细节或报告扩展；高频查询和约束字段用正式列。

### Scheduler / Job System

- Scheduler 只“提交 Job”，不在 Scheduler 回调中堆业务。
- Job 状态：`QUEUED / RUNNING / WAITING_APPROVAL / SUCCEEDED / FAILED / CANCELLED`。
- 每个付费/耗时请求有 `request_id` 和 `dedupe_key`；数据库唯一约束防止重复付费。
- 重试上限是 Job 配置，不能无限循环。Provider timeout 、错误归一化和成本记录是统一责任。
- 服务重启时，对超过 lease 的 `RUNNING` Job 执行可追踪恢复：未超重试上限则回到 `QUEUED`，否则 `FAILED`。

### Provider Architecture

`LLMProvider` 统一：`request`、timeout、retry limit、usage、estimated cost、error normalization。任务级 Router 将 Cheap / Reasoning / Writing 任务映射到 Provider + Model，业务不知道供应商 SDK。

Phase 2 第一个适配器使用 OpenAI Responses API 的 strict JSON Schema，并设置 `store=false`。业务必须再用 Pydantic 验证，不把 Provider 返回当成可信数据。模型名与当前价格全部由环境配置注入；价格未配置时按预留额保守结算。

`ImageProvider` 统一：`submit / poll / cancel / get_result / normalize_error / estimate_cost`。V0.1 第一实现是 `RunningHubProvider`，但业务不写死。

RunningHub 工作流提交使用官方 `/task/openapi/create`，状态/结果优先使用 `/openapi/v2/query`；供应商没有被官方确认的提交幂等键，因此本地 request_id、唯一约束和原子状态转换高于 Provider 重试。提交结果不确定时进入 `SUBMIT_UNKNOWN`，取消请求未被查询确认时保持 `CANCEL_REQUESTED`。

### Discovery

- GitHub/HN/Reddit adapter 产生统一 Candidate，并把来源信息存入 ProjectSource/Mention。
- 去重顺序：GitHub repo ID → canonical URL → normalized repository URL → domain → 有必要才用标题相似度。
- 多源重复不丢弃，聚合为 `mentions_count / sources_count / recent_mentions` 趋势信号。
- 程序规则过滤必须保存明确原因，然后才进 AI Initial Screening。
- Phase 1 GitHub adapter 使用官方 REST Search，携带版本头，串行请求。公开仓库可不带 Token，但必须读取限流响应头并在 403/429 时停止紧密重试。
- 搜索页的 Candidate 先全部落库，再对通过规则的项目串行补充 latest release；即使 Release 限流，已获得的搜索结果也不丢失。

### Research

- 输出结构化报告，不是 README 翻译。
- 每条关键结论带事实层：`OFFICIAL_CLAIM / EXTERNAL_EVIDENCE / SYSTEM_INFERENCE / TEST_EVIDENCE`。
- Prompt 与输入/输出 Schema 放在 `backend/app/prompts/`，版本化，不散落于 Route。
- Phase 2 输入目录只接受 GitHub 官方仓库/README/Release 与公开 Issue；报告中的每条官方/外部证据都必须指向已存在且类型匹配的 `source_key`。
- `SYSTEM_INFERENCE` 不得伪装来源；Phase 2 Schema 不包含 `TEST_EVIDENCE`，防止未运行代码却声称实测。

### Test Lab

- L1：静态核验，可自动。
- L2：只在高分 + Security Policy + Cost Check 通过时，由最小权限 Docker sandbox 执行；完成后销毁。
- L3：GPU、付费 API、真实账号/凭据、生产、敏感权限默认必须人工批准。
- 明确禁止/默认批准：privileged Docker、Docker Socket、宿主敏感目录、sudo、SSH key、浏览器 Cookie、私人文件/API key、真实数据库/账号、不必要局域网和异常系统权限。
- 测试可信度 A/B/C/D 与测试层级分开记录；D 级绝不能写“我实测”。
- Phase 4 L1 只调用 GitHub commit/tree/content 只读接口；先固定 commit，再读取最多 20 份关键文本和保存最多 250 个文件索引。
- 静态报告固定为 C 级，运行时字段为 `NOT_RUN`；GitHub tree 截断或关键文本完全不可读时必须返回证据不足。
- 安全分是版本化启发式，不是安全认证；高优先度只影响排队，不能改变 `BLOCKED / APPROVAL_REQUIRED` 决策。
- Phase 5 自动 L2 只支持无外部依赖的 Python `unittest` 和 Node `--test`；命令由系统固定，不运行 README/package script/Makefile/Dockerfile 指令。
- Source 按 L1 commit 的 GitHub tree/blob SHA 逐文件物化；拒绝 tree 截断、symlink、submodule、特殊文件、路径穿越和超限项目。
- 容器必须使用 sha256 固定且已预加载的基础镜像；运行时无网络、只读、非 root、丢弃全部 capabilities，限 CPU/RAM/PID/时间，无宿主挂载和凭据。
- 官方 test suite 通过不等于所有官方 Claim 已验证；没有独立可重复测量时保守记录 `NOT_TESTED`。

### Persona Learning

- 三层记忆：Long-Term Persona（审批更新）、Style Memory（缓慢学习）、Recent Taste（可衰减）；以后增加 Audience Learning。
- AI 原稿、用户最终稿、Diff 和 Learning Event 全部保留。
- 单次修改只能改变近期上下文；长期规则需要多次证据 → Suggestion → 用户接受。
- Phase 8 对每次用户编辑追加 `ContentVersion` 和 `PersonaLearningEvent`；文本变化存为结构化 Diff，完整前后稿由版本保留。
- Recent Taste 当前保留最近 20 条修改信号并写入 30 天到期标记；它不是 Long-Term Persona。
- 自动长期建议只从确定性白名单信号产生，且同一信号至少来自两个不同草稿；建议只能先进 `PENDING`。

### Content

- 输入必须是 Research + Test + Evidence + Persona + Voice + Rules + 相似优秀样本，不接受“一个 URL 直接写帖子”。
- 初稿后单独 AI Taste/Fact Gate，最多自动返修一次，禁止无限 self-rewrite。
- V0.1 只生成 X/小红书草稿到 Review Inbox。
- Phase 7 Job 在入队时锁定 Research Report、Test Run 和 Persona 版本；确定性 dedupe key 同时包含渠道与当前 Prompt 版本，避免重复付费。
- 草稿的关键事实必须引用已保存的 `evidence_key`；未知证据键和不符合测试等级的“实测”措辞由业务层确定性拦截，不只依靠 LLM。
- L1/C 只能表述为静态核验。只有 L2/A-B 且保存的官方测试结果为 `PASSED` 时，才允许第一人称运行测试措辞。
- 质量门通过后只能人工标记 `READY`；当前没有发布端点或发布 Provider，不会自动进入 `PUBLISHED`。
- AI 质量结论和 Ready 状态都绑定具体版本号；用户改动 Ready 版本后草稿回到 `DRAFT`。
- `PUBLISHED` 是不可直接编辑的终态边界。当前尚无把内容转为 `PUBLISHED` 的 API，不宣称已实现发布。

### Telegram

- Webhook 使用 Telegram update ID 作 dedupe key，重复 webhook 不重复创建付费 Job。
- Bot action 只提交后端 Service/Job，不自己复制业务逻辑。
- Webhook 必须同时通过 `X-Telegram-Bot-Api-Secret-Token` 和单 chat allowlist；未授权 chat 在落库前拒绝。
- Webhook 只做快速解析、状态更新和入队；GitHub 读取、AI 研究和 Telegram 发送由独立 Worker/Outbox 执行。
- Daily Digest 只选已初筛且相关的项目，保存当日项目顺序，让“收藏第二个”能确定映射。
- `TEST_ORDINAL` 在 Phase 4 只提交幂等 L1 静态核验；运行时测试和内容指令仍不提前越权。

### Cost Guard

- 请求前核对任务估算与当日预算；预算不足进 `WAITING_APPROVAL` 或被阻止，不先调用后记账。
- 请求后记录 provider/model/tokens/request count/estimated cost/actual cost/timestamp/reference。
- 供应商重试次数和 Job 重试次数分开，但两者都必须有硬上限。
- 当日已占用金额按 `RESERVED - RELEASED + CONSUMED + ADJUSTED` 计算；超预算的 Job 直接进 `WAITING_APPROVAL`。输出格式错误时 Provider 已可能产生费用，会保守记账而不当作免费失败。

### Object / Evidence Storage

- `ObjectStorageProvider` 是可替换合同；业务层不直接依赖 S3 SDK，当前适配器兼容 S3/R2 的 `PutObject`。
- Generated Asset 的 `result_url` 只是供应商结果线索；成功归档后才写入 `storage_path` 和内容完整性字段，未配置时保持为空。
- 归档 Worker 先用数据库条件更新领取五分钟租约，再执行下载/上传；允许域名、HTTPS、图片类型和大小上限在下载层强制执行。
- 归档失败最多三次并保存脱敏错误；归档属于生图成功后的后处理，不得把 `SUCCEEDED` 覆盖为 `FAILED`。

## 5. Database Proposal

### Phase 0 建表

| 表 | 用途 | 关键约束 |
| --- | --- | --- |
| `users` | 单用户所有权起点 | email 唯一；V0.1 无公开注册 |
| `projects` | 归一化项目 | owner_id；canonical_url；受控状态 |
| `project_sources` | 源和 Mention | `(source, source_external_id)` 唯一 |
| `project_metric_snapshots` | 趋势快照 | project_id + captured_at |
| `system_jobs` | 耗时任务状态 | request_id 唯一；dedupe_key 部分/条件唯一概念 |
| `provider_usage` | Provider 用量和成本 | provider/model/tokens/cost/reference |
| `budget_events` | 预算预留/消耗/释放/调整 | user_id + event time |

### Phase 1 增量

| 表 / 字段 | 用途 | 关键约束 |
| --- | --- | --- |
| `discovery_candidates` | 保存过滤前 Candidate 及原因 | `(owner_id, source, source_external_id)` 唯一 |
| `projects` repository metadata | 语言、License、Topics、仓库时间、latest release | 仍以 owner + canonical URL 唯一 |
| `project_sources` seen fields | 最近发现时间与来源计数 | 确定性 source external ID 唯一 |
| `project_metric_snapshots.collection_job_id` | 防止 Job 重试重复快照 | `(project_id, collection_job_id)` 唯一 |

### Phase 2 增量

| 表 | 用途 | 关键约束 |
| --- | --- | --- |
| `project_screenings` | 严格初筛评分、决策与提示版本 | job_id 唯一，防止重复结果 |
| `research_reports` | 结构化研究与 source catalog 快照 | job_id 唯一 |
| `research_evidence` | 报告结论的事实层和来源 | report_id + evidence_type 索引 |

### Phase 3 增量

| 表 | 用途 | 关键约束 |
| --- | --- | --- |
| `telegram_updates` | 原始/归一化 update、意图和处理结果 | update_id 唯一 |
| `telegram_outbox` | 待发回复、有限尝试和 Provider message id | dedupe_key 唯一 |
| `telegram_digests` | 每日 Top 5 文本和序号到 Project 的映射 | owner + chat + date 唯一 |

### Phase 4 增量

| 表 | 用途 | 关键约束 |
| --- | --- | --- |
| `test_runs` | L1/L2/L3、可信度、安全决策和结构化报告 | job_id 唯一 |
| `test_artifacts` | 固定 commit 的文件证据索引 | test_run + path 唯一 |
| `security_findings` | 逐行风险、严重度与策略动作 | run + code + path + line 唯一 |

### Phase 5 增量

| 表 / 字段 | 用途 | 关键约束 |
| --- | --- | --- |
| `test_runs.parent_test_run_id / runtime_report / score` | L2 溯源、结构化运行报告和分数 | L2 固定关联放行它的 L1 |
| `test_evidence` | 脱敏日志、资源采样、报告和未来截图索引 | run + evidence_key 唯一 |
| `claim_verifications` | 官方 Claim 与独立验证状态 | run + claim hash 唯一 |

### Phase 6 增量

| 表 | 用途 | 关键约束 |
| --- | --- | --- |
| `persona_profiles` | Long-Term / Style / Recent 三层记忆和版本 | owner 唯一 |
| `voice_preferences` | 稳定 Voice 偏好 | owner + preference key 唯一 |
| `content_rules` | 内容软规则与硬底线 | owner + rule key 唯一 |
| `persona_examples` | 五类真实内容样本 | owner + type + created 索引 |
| `persona_suggestions` | 带证据的长期规则候选与审批状态 | owner + status + created 索引 |

### Phase 7 增量

| 表 | 用途 | 关键约束 |
| --- | --- | --- |
| `content_drafts` | X / 小红书原稿、一次返修结果、质量/证据/输入快照与 Review 状态 | job_id 唯一；owner + status + updated 和 project + channel 索引 |

### Phase 8 增量

| 表 / 字段 | 用途 | 关键约束 |
| --- | --- | --- |
| `content_versions` | AI 原稿、AI 返修和用户修改的追加式版本 | draft + version number 唯一；owner + idempotency key 唯一；父版本限制删除 |
| `persona_learning_events` | 用户修改的前后版本、Diff 和确定性信号 | owner + idempotency key 唯一；to version 唯一 |
| `content_drafts` version cursors | 当前版本、质量检查版本和 Ready 版本 | 过期编辑和过期 Ready 决定会被拒绝 |

### 后续按 Phase 建表

- 用户知识库：`saved_projects`、`user_notes`、`discovery_profiles`。
- `published_content` 只能在未来实现明确的人工发布流程时再建，V0.1 不做自动发布。

### Phase 9 增量

| 表 | 用途 | 关键约束 |
| --- | --- | --- |
| `generated_assets` | 绑定草稿具体版本的图片尝试、Provider 任务、结果、成本和状态 | owner + request_id、job_id、provider + task_id 唯一；每版本最多 2 次由服务层保证 |
| `scheduled_tasks` | 保存三个发现源的调度游标、参数、lease 和最近错误 | owner + task_key 唯一；重启补一个周期后推进到未来 |
| `scheduler_runtimes` | 常驻 Scheduler 单实例租约、心跳、停止状态与最近摘要 | owner 唯一；新鲜心跳拒绝第二实例 |

不在 Phase 0 创建上述空表；到真实功能开发时，先从实际查询、约束和状态机反推 Schema。

### Phase 17/18 增量

| 表 / 字段 | 用途 | 关键约束 |
| --- | --- | --- |
| `generated_assets.storage_attempt_count / storage_lease_expires_at` | 归档尝试次数与跨 Worker 租约 | 最多 3 次；旧尝试计数条件更新，避免重复外部 I/O |
| `generated_assets.storage_path` | 项目自有永久副本路径 | 只有对象存储返回成功后填写；临时 `result_url` 不替代它 |
| `generated_assets.content_sha256 / content_type / size_bytes` | 永久副本完整性元数据 | SHA-256 必须由下载字节计算，并传给对象存储校验字段/metadata |
| `generated_assets.storage_error_code / storage_error_message` | 受控归档错误观察 | 只保存脱敏错误；归档失败不改写生图 `SUCCEEDED` |

Phase 18 不新增图片主状态。`image-process-assets` 在对象存储配置完整时可执行成功图片归档；`archive-assets` 是不提交/轮询生图任务的独立补偿入口。

### Phase 28 真实 PostgreSQL 验收状态

- 13 个 Alembic revision 在 PostgreSQL 16.15 从 base 升级到 `20260901_0013`，得到 31 张表、119 条约束和 96 个索引。
- 旧 `READY` 草稿的 `0008 → 0009` 在 PostgreSQL 上正确回填 `AI_ORIGINAL + AI_REVISED` 及版本游标。
- 降级只在专用降级库中执行，head → base → head 成功；正向验收库的合成证据未被破坏。
- `ScheduledTask` ORM metadata 曾遗漏迁移中已存在的 `ck_scheduled_tasks_interval`；已保留安全约束并补齐模型与回归测试，`alembic check` 无漂移。
- 当前 owner 隔离由应用查询/API 强制，真实 PostgreSQL 闭环已验证跨 owner Project/Job 返回 404；尚未引入 PostgreSQL RLS。

### Phase 30 固定 Scheduler 观察边界

- 观察实例必须使用 detached 的明确 commit；运行脚本不得包含自动 `git pull`、`git fetch` 或对 `main` 的同步。
- Scheduler 的数据库、LaunchAgent label 和日志目录必须独立；后续开发只能在其他 Worktree 进行，不得重写观察 Worktree 中已启动的代码或运行配置。
- 此观察实例只允许 `DISCOVERY` Job，并只安排 GitHub/HN/Reddit 三源。任何非 Discovery Job 或任何 `provider_usage` 记录都是边界异常。
- 不启动 FastAPI 或前端，因此不需要也不应监听 HTTP 端口；没有本机以外的网络暴露。
- Reddit 未配置 OAuth 时保持受控配置失败，不把失败伪装为采集成功。连续运行结论须等观察窗口结束后基于数据库心跳、任务和日志给出。

## 6. API 起点

- `GET /health`：进程健康，不隐藏错误。
- `GET /ready`：依赖就绪检查（Phase 0 先检数据库）。
- `GET /api/v1/system/overview`：Web Shell 的可扩展摘要合同（后续接真实数据）。
- `POST /api/v1/jobs`：内部/受控创建 Job，必须带 request_id/dedupe_key。
- `GET /api/v1/jobs/{id}`：查看持久 Job 状态。
- `python -m app.cli discover-github --query ...`：Phase 1 受控手动执行入口；同用户/日期/查询/数量共用幂等 Job。
- `python -m app.cli screen-project --project-id ...`：低成本初筛，事前预算闸门。
- `python -m app.cli research-project --project-id ...`：证据约束研究，事前预算闸门。
- `GET /api/v1/dashboard`、`GET /api/v1/projects`、`GET /api/v1/projects/{id}` 和项目 action：Phase 2 真实 Web 数据合同。
- `POST /api/v1/telegram/webhook`：Phase 3 Telegram 验签、allowlist 和 update 幂等入口。
- `telegram-digest / telegram-process-research / telegram-send-outbox / telegram-set-webhook`：Phase 3 可调度的单次执行入口。
- `POST /api/v1/projects/{id}/l1-verification`、`GET /api/v1/test-lab` 和详情：Phase 4 静态核验合同。
- `test-lab-queue-l1 / test-lab-process-l1`：Phase 4 可调度的 L1 单次执行入口。
- `POST /api/v1/test-lab/{l1_run_id}/l2-verification`：只在三道闸门通过后创建幂等 L2 Job。
- `test-lab-queue-l2 / test-lab-process-l2`：Phase 5 受控 L2 入队和单次 Worker 入口。
- `GET /api/v1/persona`、初始化、Example 和 Suggestion 决策端点：Phase 6 个人编辑系统合同。
- `GET /api/v1/content`、草稿入队/详情/标记 Ready 端点：Phase 7 真实 Review Inbox 合同。
- `content-queue-draft / content-process-drafts`：Phase 7 幂等入队和经预算闸门的单次 Worker 入口。
- `PATCH /api/v1/content/drafts/{id}`：Phase 8 基于当前版本的幂等编辑、Version / Diff / Learning Event 合同。
- `GET /api/v1/content/drafts/{id}` 同时返回版本历史和该草稿 Learning Event；Ready 端点要求客户端传入期望版本号。
- `POST /api/v1/content/drafts/{id}/assets`、`POST /api/v1/assets/{id}/approve`、`GET /api/v1/assets/{id}`、取消和人工核对端点：Phase 9 Generated Asset 合同。
- `image-process-assets`：Phase 9 已批准图片任务的单次提交/轮询 Worker 入口。
- `archive-assets`：Phase 17/18 受控处理成功但尚未永久归档的图片；不发起 RunningHub 请求。

Phase 14 已增加单用户访问边界：生产 `/api/v1/*` 必须带 Bearer，未配置 Token 时 fail closed；Telegram webhook 使用独立 Secret + allowlist，健康/就绪端点仅供平台探测。

## 7. Phase Breakdown

| Phase | 主要交付 | 验收重点 |
| --- | --- | --- |
| 0 | 文档、工程骨架、UI Shell、基础 DB、Job 起点 | 可运行、可迁移、幂等/重试/恢复有测试 |
| 1 | GitHub Discovery / 去重 / 快照 / 规则 | 统一 Candidate、重复不重复项目、原因可追踪 |
| 2 | AI 初筛 / Research / 真实 Dashboard | 严格 Schema、事实分层、Provider 异常/超时 |
| 3 | Telegram / Digest / URL Research | Top 5、重复 webhook 幂等 |
| 4 | L1 / Security Policy | 静态核验证据、安全闸门 |
| 5 | L2 Sandbox / Claim | 最小权限、日志/截图/资源、Claim 验证 |
| 6 | Persona/Voice/Rules/Examples | 稳定记忆与召回边界 |
| 7 | X/小红书内容 / Quality Gate | 证据级别、AI 味、只返修一次 |
| 8 | Version/Diff/Learning/Suggestion | 原稿/最终稿/Diff，长期 Persona 需批准 |
| 9 | RunningHub ImageProvider | 异步提交/轮询/取结果/成本 |
| 10 | 端到端回归 | 完整闭环 + 26 项 V0.1 成功标准 |
| 11 | 真实基础设施验收 | PostgreSQL / Docker L2 / RunningHub / 对象存储（按授权执行） |
| 12 | HN / Reddit / Persistent Scheduler | 三来源统一 Candidate、跨来源去重、重启补跑、来源失败隔离 |
| 13 | 真实运行试航 | GitHub/HN 真实只读运行、积压/异常摘要、3–7 天稳定性证据 |
| 14 | 单用户 API 访问边界 | 私有工作台鉴权、健康检查和 Telegram webhook 最小暴露 |
| 15 | 运行部署契约 | API/Scheduler 双进程、健康检查、重启策略和连续运行准备 |
| 16 | 真实部署预检 | PostgreSQL/API/Secret/进程托管条件检查与连续运行启动 |
| 17 | ObjectStorage Provider | 图片结果复制、内容哈希、永久路径与失败边界 |
| 18 | 图片归档 Worker | 可选自动归档、独立补偿命令、生图/归档状态隔离 |
| 19 | 真实试航 / 可观测性 | 有凭据时低风险 S3/R2 上传回验；无凭据时继续记录运行指标 |
| 27 | 真实端到端试航 | GitHub/HN → DeepSeek → L1 → Content → RunningHub → Review Inbox |
| 28 | 真实 PostgreSQL 迁移验收 | 双测试库、存量回填、降级保护、Schema/owner 边界 |

## 8. Main Risks

| 风险 | 影响 | 当前策略 |
| --- | --- | --- |
| 陌生代码执行 | 宿主泄密/被攻击 | 默认不执行；L2 之前建立安全/成本/沙箱三道闸 |
| API 成本失控 | 重复付费/超预算 | DB 幂等键、硬预算、有限重试、使用追踪 |
| 研究与实测混淆 | 信任资产受损 | 事实分层 + A–D 可信度 + Claim Verification |
| 去重过度/不足 | 丢趋势或重复项目 | Project/Source 分离，确定性 ID 优先，多源作趋势信号 |
| Persona 漂移 | “越用越不像我” | 三层记忆，长期变更必须 Suggestion + 批准 |
| Provider 锁定 | 成本/质量无法调整 | 统一 LLMProvider/ImageProvider + Router |
| 单用户写死 | 未来多用户需推倒 | 核心实体保留 owner_id/user_id，但不提前做 RBAC |
| Phase 0 过度建设 | 延迟核心闭环 | 只建真实底座表/合同，其他随 Phase 演进 |

## 9. Phase 0 Implementation Plan

1. 建立五份必要项目文档和长期记忆规则。
2. 建立前端工程和符合 `DESIGN.md` 的 Dashboard Shell，所有数据标明为演示。
3. 建立 FastAPI 应用、健康/就绪检查、统一配置与异常输出起点。
4. 建立 PostgreSQL SQLAlchemy 模型与 Alembic 首次迁移。
5. 建立 Job 幂等创建、状态转移、有限重试与重启恢复服务。
6. 测试 Job 幂等、重试和恢复；构建前端；扫描 Secret 与无关修改。

## 10. Phase 1 Implemented Boundary

1. GitHub Search / latest release Provider，请求头、timeout、有限重试和限流归一化。
2. 统一 Candidate 与可版本化的规则 FilterDecision。
3. Project / ProjectSource 按 repo ID 和 canonical URL 去重，被过滤 Candidate 仍保存。
4. 指标快照与 Discovery Job 关联，防止重试制造重复趋势。
5. CLI 是当前手动入口；Scheduler、真实 Web 列表、HN/Reddit 和 AI 初筛不在本阶段内。

## 11. Phase 2 Implemented Boundary

1. 初筛和研究 Prompt 有版本和严格 Schema；业务层再次校验 Provider 输出。
2. 研究只使用已保存的 GitHub 项目元数据与当次取得的 README / Issue；未做实测不产生实测证据。
3. 付费 Job 先预留预算、后调用、再结算；限流、Provider 失败、格式错误和未知异常分别收敛。
4. Dashboard / Projects 只显示真实 API 数据；列表保持简洁，详细报告和证据进右侧 Drawer。
5. Scheduler、Telegram、真实代码测试、Persona 和内容生成仍不在本阶段。

## 12. Phase 3 Implemented Boundary

1. Telegram update 验签 + allowlist + 数据库唯一键共同防止伪造和重复执行。
2. Digest 不拿未初筛项目凑 Top 5；序号动作基于保存的 Digest 快照。
3. GitHub URL 先入队，Worker 取官方 API 真实数据再进 AI 子 Job；付费子 Job 仍经过 Phase 2 预算闸门。
4. 回复先入 Outbox，Provider 发送限流时当次停止，单条消息最多尝试 3 次。
5. 普通网页 URL、真实测试、内容生成和内置常驻 Scheduler 不在本阶段。

## 13. Phase 4 Implemented Boundary

1. 所有仓库是 `UNTRUSTED_CODE`；L1 只读 GitHub API，不 clone、不安装、不运行。
2. 报告保存 commit、覆盖范围、依赖清单、安装提示、测试/Demo 路径、风险和明确的 `NOT_RUN` 字段。
3. `BLOCKED / APPROVAL_REQUIRED / INSUFFICIENT_EVIDENCE` 都不能进入自动 L2；`ELIGIBLE_FOR_L2` 也只代表可进入下一道成本/沙箱评估。
4. 凭据证据摘录必须脱敏；可能敏感的文件只读路径，不读取内容，避免复制 Secret。
5. Docker L2、Claim Verification、运行日志/截图和资源指标属于 Phase 5。

## 14. Phase 5 Implemented Boundary

1. L2 默认关闭；未配置 Docker 和 sha256 固定镜像时，API/CLI 只返回明确闸门错误，不尝试降级到宿主执行。
2. 当前自动 profile 只处理无依赖、有官方 tests 的小型 Python/Node 项目；其他情况保持拒绝或待批准。
3. 日志在入库前脱敏并限长；报告分开 installation/build/test/demo/runtime，不用 Job 成功代替官方测试结果。
4. Claim 默认 `NOT_TESTED`，只有未来定义了 Claim 专属测量和直接证据时才能升级。
5. 当前主机没有 Docker，因此本阶段只完成实现和受控替身验证；真实 L2、真实资源采样和截图仍不得宣称已完成。

## 15. Phase 6 Implemented Boundary

1. 初始化只写入用户已确认的静态基线；未知职业经历和真实样本保持空白。
2. Long-Term Persona、Style Memory、Recent Taste 分层保存，不能把默认规则伪装成学习结果。
3. 长期建议至少需要两条独立证据；接受前不改稳定规则，接受后在同一事务更新并增加 Persona 版本。
4. Example Library 保存真实样本类型和主题，为 Phase 7 的相似样本召回提供输入；当前没有用户样本时显示真实空状态。
5. 自动 Diff、Learning Event 和从行为生成 Suggestion 属于 Phase 8，本阶段没有提前声称系统已经学会用户风格。

## 16. Phase 7 Implemented Boundary

1. 草稿仅从已保存的 Research / Test / Evidence、已接受 Persona / Voice / Rules 和真实正向样本生成；必需输入不完整时拒绝入队。
2. 严格 Schema、证据键校验和测试措辞校验共同维护事实边界；L1/C 不得写成实测。
3. AI Taste / Fact Gate 与写作步骤分离；失败后最多返修一次，二次检查仍失败就留给人工处理。
4. 所有草稿只进 Review Inbox。当前只支持质量门通过后人工标记 `READY`，没有自动发布。
5. 已通过 82 项后端自动测试，但 Content 测试使用受控 Fake Provider。未配置用户授权的真实 LLM Key，不宣称真实内容生成已验收。
6. 该阶段尚未实现 Content Version / Diff、用户修改的 Learning Event / Suggestion；这些合同现已由 Phase 8 补齐。RunningHub 生图和素材管理属于 Phase 9。

## 17. Phase 8 Implemented Boundary

1. AI 原稿、AI 返修稿和每次用户修改都保存为追加式 `ContentVersion`；草稿当前正文只是投影。
2. 用户修改会幂等生成结构化 Diff 和 `PersonaLearningEvent`，过期版本写入会被拒绝。
3. 单次修改只进 Recent Taste；至少两个不同草稿出现同一白名单信号才创建 `PENDING` Suggestion，接受前不改长期规则。
4. 质量检查和 Ready 都绑定版本；用户改动 Ready 版本后回到 Draft，并在再次 Ready 前检查实测措辞边界。
5. `PUBLISHED` 不可直接编辑；当前没有发布 API 或自动发布。RunningHub ImageProvider 和生图资产属于 Phase 9。
6. 当前只有受控测试编辑，没有用户真实修改证据；不宣称系统已经学会用户的真实风格。
7. Phase 8 当时只完成 SQLite 回填和 PostgreSQL 离线 DDL；Phase 28 已在真实 PostgreSQL 16.15 补齐带存量 `READY` 草稿的 `0008 -> 0009` 回填证据。

## 18. Phase 9 Implemented Boundary

1. `RunningHubProvider` 使用异步工作流提交与 V2 查询；未配置 Key、工作流或节点映射时请求在本地拒绝。
2. 图片请求先保存为 `WAITING_APPROVAL`；只有显式批准才进入 `QUEUED`，GPU 自动预算仍为 ¥0。
3. 本地数据库通过 request/approval 唯一键和原子状态更新阻止重复提交；未知结果进入 `SUBMIT_UNKNOWN`，不会自动重试。
4. `generated_assets` 固定关联具体内容版本；每个版本最多 2 次尝试，取消也计入上限。
5. 结果 URL、完整 `results/usage` 元数据和保守成本会保存；未接对象存储时 `storage_path` 为空。
6. Phase 9 当时只完成受控实现；Phase 26 已补一张真实 RunningHub 与本地存储样本，Phase 28 已补本机真实 PostgreSQL 测试库迁移证据；连续生产运行仍未验收。

## 19. Phase 10 Implemented Boundary

1. 通过受控替身回归 Discovery → Research → Test → Save → Content → Review 的跨模块身份链；资产固定关联项目和内容版本。
2. 内容版本更新会阻止旧版本图片申请和付费提交；旧状态不会通过重试绕过版本闸门。
3. `SUBMIT_UNKNOWN`、`SUBMITTING` 重启残留和取消/完成竞态均保持人工核对或条件更新，不自动重复付费。
4. UI 继续遵守 **Complex system, simple surface**：主列表保留判断所需字段，详细研究、证据和图片候选按需进入 Drawer / 折叠区域。
5. Phase 10 当时通过 103 项后端测试和静态/离线迁移检查；Phase 26/27 已补真实外部 Provider 单次试航，Phase 28 已补本机 PostgreSQL 测试库验收。Docker L2、真实 S3/R2 和长时间 Scheduler 仍未验收。

## 20. Phase 11 Readiness Boundary

1. `phase11-readiness` 只读检查本机 `psql`、Docker、RunningHub 配置和对象存储配置，不打印 Secret，也不发起真实外部请求。
2. 2026-08-31 实测发现 `psql` 客户端和本机 PostgreSQL 监听，但默认项目 role/database 不存在；同时没有 Docker/Podman、RunningHub 配置或对象存储。报告为 `NOT_READY`，真实验收保持未执行。Phase 11 预检新增 2 项测试，后端总数为 105 项。
3. `psql` 客户端存在不代表 PostgreSQL 实例可连接；Phase 28 已经授权补齐本机独立测试库的真实迁移验收，但 GPU、L2、对象存储和生产 PostgreSQL 仍需各自单独验收。

## 21. Phase 12 Discovery Automation Boundary

1. HN 使用官方 Firebase v0；Reddit 只允许 OAuth Data API + 明确 User-Agent，不以匿名抓取规避凭据和平台规则。
2. 社区帖子把目标项目 URL 与讨论原帖 URL 分离；项目可跨来源合并，Mention 证据不丢失，社区标题不覆盖已有 GitHub 官方元数据。
3. Scheduler 只持久化日程并提交 Job；Worker 执行业务。停机错过多个周期时只补一个 Job，避免恢复请求风暴。
4. 一个来源失败只失败自己的 Job；未配置 Reddit 时明确记录配置缺失，不阻断 GitHub/HN。
5. Dashboard 只展示自动采集结论和来源数，保持 **Complex system, simple surface**。

## 22. Phase 13 Real Discovery Pilot Boundary

1. 一次性数据库真实执行三个来源 Job：GitHub/HN 成功，Reddit 配置缺失只失败自己的 Job。
2. 真实 HN 样本暴露 `openai/embedder` 错杀后，规则补入有证据的术语；社区高互动仍不能绕过主题相关性。
3. 本阶段只证明单次公开只读链路，不把它写成 3–7 天稳定运行、真实 Reddit 或生产数据库验收。

## 23. Phase 14 Private API Boundary

1. 生产工作台 API 使用单用户 Bearer；缺失 Token 返回 503，错误 Token 返回 401，开发环境才允许无 Token 本机调试。
2. Sites SSR 直接读 API，浏览器写操作经同源服务端代理；`API_BASE_URL` 和 `API_ACCESS_TOKEN` 都不使用 `NEXT_PUBLIC_` 前缀。
3. `/health`、`/ready` 和 Telegram webhook 采用各自最小暴露边界；Webhook 不依赖工作台 Bearer，避免破坏 Telegram 官方投递。
4. 该边界不是公开登录或 RBAC；单用户 V0.1 不扩建账号系统。

## 24. Phase 15 Runtime Contract Boundary

1. API 与 Scheduler 是两个独立进程，共用数据库；Sites 只运行前端，不能代替 Python Worker。
2. Scheduler runtime 以数据库心跳证明存活，新鲜租约拒绝第二实例，过期租约允许接管，优雅退出写 `stopped_at`。
3. Dashboard 从真实心跳区分 `RUNNING / STOPPED / STALE / NOT_STARTED`，不以“曾经成功过一个 Job”冒充正在常驻。
4. 真实受控短运行验证了心跳、双实例拒绝和优雅停止；3–7 天生产稳定性仍待外部运行条件具备。

## 25. Phase 16 Deployment Readiness Boundary

1. `deployment-readiness` 只检查配置形态和本机能力，不连接数据库、不发起外部请求、不输出 Secret。
2. 核心试航要求 production、非占位 PostgreSQL、至少 32 字符 API Token、HTTPS WEB_ORIGIN 和有效 Scheduler 时间关系。
3. Reddit/Telegram/LLM/RunningHub/Docker/Object Storage 分开报告；核心 GitHub/HN 可用不等于完整 V0.1 外部能力已验收。
4. 当前主机结果为 `NOT_READY`，因此没有启动伪生产常驻。

## 26. Phase 17 Object Storage Boundary

1. `ObjectStorageProvider` 抽象永久副本写入，当前 `S3ObjectStorageProvider` 使用 S3/R2 兼容的 `PutObject`，并发送 SHA-256 checksum 与 metadata。
2. 归档前固定下载源边界：HTTPS、允许域名、PNG/JPEG/WebP 和最大字节数；拒绝重定向、超限和其他类型。
3. 数据库条件更新领取归档租约后才进行外部下载/上传；租约过期可由下一轮补偿，单资产最多 3 次。
4. `storage_path` 为空表示没有永久副本。当前只完成迁移、合同和受控替身验证，真实 S3/R2 bucket、读回验收和账单核对尚未执行。

## 27. Phase 18 Asset Archive Worker Boundary

1. 图片 Worker 将归档作为可选后处理：对象存储、HTTP 客户端和允许域名都具备时自动处理成功图片，否则保持 Phase 9 生图流程不变。
2. `archive-assets` 是独立补偿入口，只扫描 `SUCCEEDED` 且未归档资产，不提交、轮询或重试 RunningHub 生图任务。
3. Worker 返回 `archived` 与 `archive_failed` 独立计数；归档失败只写受控错误并保留 `GeneratedAssetStatus.SUCCEEDED`，不得覆盖生图成功或诱发额外付费。
4. Phase 18 通过 137 项后端自动测试，以及 SQLite 升降级、PostgreSQL 离线 DDL 和前端生产构建；这些结果不等于真实上传或生产连续稳定性。

## 28. Phase 19 Evidence-Aware Empty State Boundary

1. Projects、Test Lab、Content 和 Persona 必须区分：后端未配置、连接失败、真实无数据、筛选无结果或缺少前置证据。
2. 空状态不填充 Demo；短文案先说明当前缺失结论，每个区域最多一个下一步入口。
3. Content 缺 Persona 时引导 Persona，缺研究/测试合格项目时引导 Projects；低频原因不常驻主列表。
4. 这一阶段只改信息表达和导航，不放宽研究、测试、成本、审批或发布边界。

Phase 19 的下一步引导问题已收口；随后进入归档可观测性与 Dashboard 信任边界修复。

## 29. Phase 20 Archive Observability Boundary

1. Settings 只读显示当前 owner 的归档计数；不返回临时 URL、存储地址、Secret 或 Provider 错误原文。
2. `pending`、`active_lease`、`failed_retryable`、`exhausted` 口径互斥；第三次有效租约不能同时显示为已停止重试。
3. 配置完整只标记 `CONFIGURED_UNVERIFIED`；没有真实上传和读取回验前不得显示“运行正常”。
4. 归档是低频运维信息，进入 Settings 并按需展开，不增加 Dashboard 数据大屏。

## 30. Phase 21 Dashboard Trust Guard

1. Dashboard 的“今天最值得看”在数据库查询阶段排除 `IGNORED` 和 `REJECTED`。
2. Projects 仍可按筛选查看完整项目集合；该规则只防止已否定项目回流到推荐焦点。

## 31. Phase 22 API Privacy Boundary

1. 通用 Jobs API 创建与读取均绑定配置 owner；其他 owner 和历史无 owner Job 在 API 层统一返回 404。
2. 当前幂等键仍受数据库全局唯一约束；跨 owner 冲突返回 409，不复用或暴露其他 owner 的任务。正式多用户化时再用迁移改为 owner 维度唯一约束。
3. Dashboard 最近 Job 只返回首层决策所需的类型和完成时间，不返回原始 Provider result、临时签名 URL或调试 payload。
4. Phase 22 通过 145 项后端自动测试、前端 Lint 和生产构建；真实外部基础设施仍未因此得到验收。

## 32. Phase 23 Content Privacy Boundary

1. 内容输入中的 Research Report 通过其创建 Job 约束 owner；Test Run 直接约束 owner，不能只依赖 project_id。
2. Draft 与 Project 的读取同时验证两侧 owner，异常跨 owner 关联不会泄露标题或进入内容输入。
3. Generated Asset 的供应商临时 `result_url` 仅留在后端轮询与归档链路，公共 API 和浏览器 UI 不接收该字段。
4. 当前没有对象存储安全读取合同，所以成功图片采用无预览的 fail-closed 状态；不能把内部 `storage_path` 或供应商签名 URL 当公开预览地址。
5. Phase 23 通过 146 项后端自动测试、前端 Lint 和生产构建。

## 33. Phase 24 DeepSeek Provider Boundary

1. 当前 LLM 合同只传文字 instructions、结构化 input_data 和 JSON Schema，不要求视觉能力；图片生成继续由 ImageProvider 负责。
2. DeepSeek 使用官方 Responses API 兼容层，复用已经验证的重试和解析逻辑，但以独立 `deepseek` 身份记录 Provider、Token 与估算成本。
3. Provider Router 只允许显式的 `openai` / `deepseek`；Key 必须与所选 Provider 匹配，不能用另一个供应商的 Key 假装配置成功。
4. 供应商价格不硬编码；不同任务使用不同模型时配置最高费率，继续由请求预留和每日预算提供保守上限。
5. Phase 26 已用真实 `deepseek-v4-flash` 分别完成初筛、研究和写作结构化打点；请求合同支持可选 `reasoning_effort`，低成本任务可显式关闭默认思考，未设置时保持供应商默认。Token、费用与首次 incomplete 边界见 `docs/PHASE_26_REAL_PILOT.md`。

## 34. Phase 25 Local Asset Storage Boundary

1. 本地存储实现同一 `ObjectStorageProvider` 写入合同；数据库保存 `local://` 逻辑路径，真实根目录只来自服务端配置。
2. 文件以内容摘要确定身份，写入使用临时文件、同步落盘与原子替换；读取重新检查最大字节数和 SHA-256。
3. 路径解析拒绝绝对路径、父目录、反斜线和根目录逃逸；内部路径不进入公共响应。
4. 图片内容只通过 owner 隔离 API 返回，响应为私有且禁止 MIME 嗅探；供应商临时 URL 继续留在后端归档链路。
5. 下载接口还必须验证素材绑定的 ContentVersion 与草稿当前版本号一致；用户修改产生新版本后，旧素材返回 404，不能混入新的审核文案。
6. Phase 26 已用一张真实 RunningHub PNG 验证下载、SHA-256、本地原子存储与 owner 隔离预览；本地磁盘仍不是异地备份。

Phase 28 已补齐本机真实 PostgreSQL 迁移证据；Phase 29 已补一次真实 Docker L2 执行与证据保存，资源极限的真实触发和 3–7 天连续运行仍待后续验收。

## 37. Phase 31 L2 Resource Evidence Boundary

1. L2 Runner 在容器运行期有限采样 Docker stats，并在删除前读取 State 与 HostConfig；空或异常 stats 保持未知，不能伪造零值。
2. Runtime Report 保存采样数、峰值、超时/OOM 观察与实际限制；它们证明“观察到什么”，不把限制参数或单次样本冒充资源限制真实触发。
3. 本阶段不改 Scheduler、迁移、L2 三道闸门、系统白名单命令、固定 commit 物化或 Job 状态含义。
4. Phase 31 只完成受控实现和独立 PostgreSQL 开发库 Schema 回归；真实超时、OOM、PID、超输出触发仍要求固定镜像预加载和单独授权验收。

## 35. Phase 26 RunningHub Default Model Preflight

1. RunningHub 默认提交模式为直接模型 API，不再要求用户先创建 ComfyUI 工作流；默认模型身份是 `gpt-image-2.0-low-price`。
2. RunningHub API Base URL 固定使用海外版 `https://www.runninghub.ai`；中国站 `.cn` 不作为默认入口。
3. 文生图固定调用官方低价渠道端点，请求参数为 `aspectRatio=16:9`、`resolution=2k`；API Key 只放 Authorization Header，不进入请求元数据或公共响应。
4. `workflow` 模式仍受支持，并继续要求工作流 ID、Prompt 节点 ID 和字段映射；两种模式共享提交未知、人工批准、轮询、成本与归档边界。
5. 官方明确提示低价渠道不保证实际 2K，多数结果可能仍是 1K；系统只能宣称“请求 2K”，真实输出尺寸必须在拿到样本后检查。
6. Phase 26 唯一提交一张真实 GPT-Image-2.0 低价渠道图片：RunningHub 返回费用 ¥0.0150，实际 PNG 为 `2048 × 1152`，并完成本地归档和安全预览。该样本不构成长期 2K 或稳定性保证。

## 36. Phase 28 Real PostgreSQL Migration Boundary

1. 真实迁移只使用用户授权的 `project_intelligence_migration_test` 和 `project_intelligence_downgrade_test`；无关 `pupubox` 库始终不在操作范围。
2. 正向库保留已确认合成数据；完整降级只发生在专用降级库，然后重新升级到 head。
3. SQLite 试航库没有导入 PostgreSQL；本阶段证明 Schema/业务合同，不是 SQLite 生产数据迁移。
4. owner 隔离验收使用两个合成 owner 的真实 API 查询；跨 owner Project/Job 均为 404。当前仍是应用层隔离，没有 PostgreSQL RLS。
5. 本地 `trust` 认证和 localhost 监听是已查证的现状，不应直接复制到生产；生产仍要单独验证密码/TLS、最小权限、备份恢复和连续运行。
