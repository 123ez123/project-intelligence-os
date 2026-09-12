# Project Intelligence OS — 项目长期记忆

> 本文档是项目最高优先级的 Source of Truth。任何 Codex、Claude Code、子 Agent、新会话、功能开发、Bug 修复或架构调整开始前，必须先阅读本文档。
>
> 工作名“Project Intelligence OS”是 Phase 0 的描述性名称，不是已确认品牌名。

## IMPORTANT — 长期目标锁定

The current milestone must never replace, narrow, or redefine the long-term product vision.

Temporary V0.x implementation choices must preserve a reasonable architectural path toward the long-term goal.

The Long-Term Product Vision may only be changed when the user explicitly approves a product-direction change.

Routine implementation work must never rewrite the long-term goal.

如果未来需求与长期目标明显冲突，必须先指出冲突，并等待用户确认是否属于产品方向调整。

# 1. Long-Term Product Vision

打造一个可以长期自动运行的：

**AI Project Intelligence + Test + Content Operating System**

它同时是用户长期的 AI 项目情报研究员、项目测试员和内容编辑。完整闭环是：

互联网持续自动发现 → 收集 → 去重 → 规则初筛 → AI 初筛 → 深度研究 → 判断是否值得测试 → 安全范围内自动测试 → 高成本/高风险人工批准 → 保存真实证据 → 进入私人项目知识库 → 根据 Persona 生成内容 → AI 味检查 → 事实核验 → 人工审核 → 发布 → 记录用户修改 → 学习用户表达与真实偏好 → 下一轮越来越懂用户。

产品不是 AI 导航站、GitHub Trending 镜像、AI 新闻搬运站、README 翻译器、普通书签工具或无审核的社媒自动生成器。真正价值是：发现得早、筛选得准、研究得真实、测试有证据、内容有个人判断、可长期检索、越用越懂用户。

# 2. Core Product Principles

1. **发现得准**：不以抓取数量为成功，而以真正值得看为成功。
2. **分析得真实**：明确区分 Official Claim、External Evidence、System Inference 和 Test Evidence。
3. **测试有证据**：任何“实测”都必须有安装、运行、日志、截图或结构化报告佐证。
4. **内容像真人**：有事实、有判断、有实用价值；禁止虚构经历、虚构测试和把推断写成事实。
5. **越来越懂用户**：行为先记录为 Learning Event；长期 Persona 只能在多次证据形成 Suggestion 且用户批准后更新。
6. **长期成本可控**：先规则后 LLM，Provider 使用可追踪，预算有硬上限，重试有限且付费请求幂等。

长期不可违反的安全底线：陌生代码一律视为 **UNTRUSTED CODE**；安全策略与成本检查永远高于项目评分；GPU、付费 API、真实账号、私人 Token、敏感权限和生产环境默认必须人工批准。

长期 UI 原则：**Complex system, simple surface.** 功能复杂度留在系统内部，界面复杂度不暴露给用户；每页有明确焦点和最多一个区域主操作，先给结论，再按需展开细节。

# 3. Long-Term Target Experience

用户不需要每天打开系统点击“开始”。系统应长期在后台持续发现、过滤、研究、判断、安全测试、保存证据，并通过 Telegram 和 Web 把真正值得关注的内容告诉用户。

- Telegram 是主要遥控器：看 Top 5、深扒、收藏、忽略、发起/批准测试、生成内容、看系统状态，也能直接发 URL 或自然语言。
- Web 是深度工作台：Dashboard、Projects、Test Lab、Content、Persona、Settings。
- 用户主要负责：最终判断，批准高成本/高风险行为，修改内容，决定是否发布。
- 核心感受：**“越用越懂我。”**

# 4. Current Version Goal

V0.1 目标是验证从自动发现到人工审核内容的可信闭环。

- 数据源仅：GitHub、Hacker News、Reddit。
- 统一 Candidate，Project 与 Source/Mention 分离，同一项目多源聚合。
- 先程序规则过滤，再用便宜模型初筛，高分项目才深度研究。
- 默认每日 Telegram Top 5；数据库可保存更多项目。
- Test Lab 支持 L1 静态核验和至少一个安全小型开源项目的 L2 Docker 沙箱实测；L3 必须人工批准。
- 输出小红书草稿和 X 草稿，只进 Review / Publish Inbox，不自动发布。
- AI 生图默认通过可替换 ImageProvider 的 RunningHubProvider；数据/文字信息卡用 HTML/React/Template Renderer。
- Daily AI Budget 默认不超过 ¥10；GPU 自动预算为 ¥0。

**当前实现里程碑：Phase 30 已完成固定环境中的 7 天真实 Discovery Scheduler 观察：GitHub/HN 各连续成功 7 次，Reddit 因未配置 OAuth 连续明确失败；没有非 Discovery Job、Provider 用量或成本。Phase 31 已受控补强 L2 运行期资源采样、退出状态和实际 Docker 限制的结构化证据；Phase 29 已完成一次真实 Docker L2 受控执行与 PostgreSQL 证据保存，但该项目官方测试失败，不能冒充通过。资源限制的真实触发仍待单独验收。**

完整可信闭环之上，已补齐 Hacker News、Reddit、跨来源去重、数据库持久化 Scheduler、生成图片的本地永久归档路径，以及能区分未配置、连接失败和真实无数据的工作台空状态。Phase 27 已在独立 SQLite 试航库贯通一次真实端到端闭环；Phase 28 又在两个独立 PostgreSQL 测试库验证了 13 个 Alembic revision、31 张表、约束/索引、存量草稿回填、完整降级和应用层 owner 隔离；Phase 29 已补真实 Docker L2，Phase 30 已补 7 天 Discovery Scheduler 观察。当前仍没有生产/Supabase PostgreSQL 部署、真实 S3/R2、Reddit OAuth 成功采集或生产级高可用/备份恢复证据。S3/R2 只作为未来线上部署选项，不是当前本地运行前置条件。

# 5. Current State

- 2026-08-31 确认为 Empty Greenfield Project，无历史代码、无 Git 仓库、无旧数据。
- Phase 0 已完成：长期文档、Web Shell、FastAPI、PostgreSQL/Alembic 基础、可持久 Job 状态机、Provider 合同和自动测试已建立。
- Phase 1 已完成：GitHub REST Provider、Candidate 规则过滤、Project/ProjectSource 归一化、指标快照和发现 Job 执行入口已建立。
- Phase 2 已完成：严格初筛 Schema、证据研究、OpenAI Responses Provider、用量/预算记账和真实 Dashboard / Projects 已建立。
- Phase 3 已完成：Telegram webhook、Daily Top 5、序号遥控、Outbox 和 GitHub URL Research 已建立。
- Phase 4 已完成：Test Lab L1、Security Policy、测试报告 Drawer 和 Telegram L1 入队已建立。
- Phase 5 实现已完成：L2 闸门、沙箱合同、Evidence/Claim 模型和 Test Lab 渐进详情已建立；真实 Docker 验收待补。
- Phase 6 已完成：Persona 三层记忆、Voice、Rules、Examples、Suggestion 多证据与人工审批边界已建立。
- Phase 7 已完成：X / 小红书草稿 Job、固定证据与 Persona 输入、独立 AI Taste / Fact Gate、一次返修上限和 Review Inbox 已建立。
- Phase 8 已实现：不可变 Content Version、结构化 Diff、幂等 Learning Event、Recent Taste、多草稿 Suggestion 闸门和版本绑定 Ready 已建立。
- Phase 9 已实现：RunningHubProvider、异步 Generated Asset、GPU ¥0 批准闸门、V2 查询、未知提交保护、取消核对和成本追踪已建立。
- Phase 12 已实现：HN/Reddit 官方 API Adapter、统一 Candidate、跨来源 Project/Source 去重、持久化日程和重启补跑已建立。
- Dashboard 和 Projects 只读真实 API；未连接、空数据和未配置 LLM 都显示真实状态，不使用演示数据。
- Phase 17 已完成 ObjectStorageProvider、S3/R2 兼容 PutObject 适配器、HTTPS 允许域名/类型/大小校验、内容 SHA-256、五分钟归档租约和最多三次失败收敛；`archive-assets` CLI 可受控补偿。合同、迁移和受控替身已验证，但没有真实 S3/R2 bucket、图片下载/上传回验或账单验收。
- Phase 18 已把归档接入图片 Worker 的可选后处理，并保留独立 `archive-assets` 补偿命令；归档成功/失败单独统计，归档失败不会把已成功生图改成失败。当前后端测试总数为 137 项，SQLite 升降级、PostgreSQL 离线 DDL 和前端生产构建均已通过。
- Phase 19 已统一 Projects、Test Lab、Content、Persona 的证据感知空状态：未配置、连接失败、缺少前置证据和筛选无结果使用不同短文案；每个空状态最多一个下一步入口，不填充演示数据。
- Phase 20 已把 Settings 从占位页变成只读归档状态页：区分未配置、已配置待验证和需要关注，并展示互不误导的待处理、有效租约、可重试、停止重试和已归档计数，不返回 Secret、临时 URL 或错误原文。
- Phase 21 已在 Dashboard 查询阶段排除 `IGNORED` / `REJECTED` 项目，避免用户明确否定的项目重新进入“今天最值得看”。
- Phase 22 已让通用 Jobs API 在写入和读取时绑定配置 owner，跨 owner 幂等冲突不返回既有任务；Dashboard 最近任务摘要不再返回原始 Provider result 或临时签名 URL。当前后端测试总数为 145 项，前端 Lint 和生产构建通过。
- Phase 23 已约束内容流水线只读取当前 owner 的 Research Report、Test Run、Draft 和 Project 关联，并从 Generated Asset 公共响应移除供应商临时 `result_url`。当前后端测试总数为 146 项，前端 Lint 和生产构建通过；安全对象存储读取合同尚未实现，因此图片成功态暂不提供浏览器预览。
- Phase 24 已增加 DeepSeek Responses API Provider，初筛、研究和写作可以分别选择 `deepseek`；严格 JSON Schema、独立用量/成本身份、缺 Key 或价格安全失败和 OpenAI 回归均已验证。Phase 26 已补三类真实小额样本，但精确账单仍只以供应商后台为准。
- Phase 25 已新增 `LocalObjectStorageProvider`：图片通过既有来源/类型/大小校验后原子写入 Git 忽略目录，数据库只保存 `local://` 逻辑路径；浏览器通过 owner 隔离 API 读取并重新校验 SHA-256，不接收绝对路径或供应商临时 URL。Phase 26 已补一张真实 RunningHub 本地归档与安全预览样本。
- Phase 26 已真实调用 `deepseek-v4-flash`：初筛 584/125、研究 1071/771、写作 644/230 输入/输出 Token，三次 Schema 均通过，高峰保守费用合计 ¥0.017031。首次默认思考初筛曾返回 `incomplete` 且 usage 未保留，按 ¥0.25 预留上限保守计入；后续经用户再次授权显式关闭思考并成功，不能把未知费用冒充精确账单。
- RunningHub 海外版唯一提交一张 GPT-Image-2.0 低价渠道图片，请求 2K、16:9；供应商返回费用 ¥0.0150，真实文件为 PNG `2048 × 1152`、2,479,675 字节。结果域名已精确加入本机白名单，图片已本地归档并通过 owner 隔离 API 返回 200；一个样本不代表供应商以后保证 2K。
- Phase 27 真实采集 HN `showstories` 40 条和 GitHub 定向结果 5 条，`glukicov/slideops` 实际跨源去重为一个 Project/两个 Source。DeepSeek 六次共 31,481 输入 / 6,374 输出 Token，可确认估算 ¥0.1518；RunningHub 一次实际费用 ¥0.0150，本次可确认合计 ¥0.1668。
- Phase 27 的 SlideOps L1 固定 commit 为 `a6951fb51fa2a86fdd60ff8dde38a44ef204ee1b`，结论固定 `L1 / C / L1_STATIC_ONLY`，官方测试 `NOT_RUN`；草稿为 `DRAFT / PASSED`，发布 Job 为 0，Dashboard 和 Review Inbox 真实网页已回验。
- Phase 27 收尾时后端 165 项自动测试、前端 Lint 和生产构建通过；真实试航库、`.env`/`.dev.vars` 和图片文件均保持 Git 忽略。
- Phase 28 在用户授权后创建受限本机测试 role `project_intelligence_test`、正向库 `project_intelligence_migration_test` 和独立降级库 `project_intelligence_downgrade_test`；没有触碰无关 `pupubox` 数据库。
- Phase 28 完成 PostgreSQL 16.15 的 base → head、带旧 `READY` 草稿的 `0008 → 0009` 回填、head → base → head；验证 31 张表、119 条约束、96 个索引，无效索引和未验证约束均为 0。
- 真实 PostgreSQL `alembic check` 暴露 `ScheduledTask` ORM 遗漏 `ck_scheduled_tasks_interval` 的 Schema 漂移；已保留数据库安全约束并补齐模型/回归测试。最小业务闭环验证两个 owner 的 Project/Job 互不可见，后端全量 `166 passed`，前端 Lint/生产构建通过。
- Phase 31 未触碰 Scheduler 合同，在独立 Worktree 与独立开发 PostgreSQL 库中补强 L2 的运行期多次采样、Docker `State` / `HostConfig` 回验和稳定 Evidence；后端全量测试为 `169 passed`。固定基础镜像未预加载，所以没有把真实 OOM、PID、超时或超输出触发写成已验证。
- Phase 42 在独立 Worktree 收口 Telegram 遥控：新增 `/top5`，`/status` 与 Settings API 共用只读系统健康聚合，HELP 改为常用命令短文案，并保留待批准/待审核真实计数；后端全量 `189 passed`，独立 PostgreSQL 从 base 升级至 head 且 `alembic check` 无漂移。真实 Telegram、外部 Provider 和 Phase 30 运行实例均未连接。
- Phase 43 已补齐默认关闭的每日 Telegram Top 5 Scheduler 闭环：仅在显式开关、bot token 和 allowed chat id 都存在、且到达可配置的上海时间后，才复用每日 Digest 唯一约束和受限 Outbox 发送当天日报。重复 tick、重启与并发竞争都由每日 Digest/Outbox 唯一键和事务回读收敛；Scheduler 只发送目标 Outbox，不会误发其他待发消息。Settings 的 Telegram 折叠详情只显示安全状态，不显示 Secret、chat id、数据库 URL、原始错误、PID 或路径。自动测试使用 Fake Provider/时钟，后端全量 `196 passed`；未调用真实 Telegram、DeepSeek、RunningHub、GitHub 或 Phase 30。
- Phase 44 第一轮前端体验升级已建立克制的页面进入、状态呼吸、列表反馈和加载骨架动效，顶部不再用永远绿色的圆点冒充系统健康；手机增加五项核心底部导航，Projects/Test Lab/Content/Persona 详情在手机端改为全宽、桌面保持受限右侧 Drawer。真实内容数据库副本下完成 `1440×900` 与 `390×844` 浏览器回验：手机导航触控区 `76×48px`、无横向溢出，手机 Drawer `390px`、桌面 Content Drawer `672px`。收藏成功/失败新增可访问反馈。后端 `196 passed`，前端 Lint/生产构建通过；未连接 Phase 30 或调用外部 Provider。
- Phase 45 已补齐 Dashboard → Project Drawer → Test Lab 的上下文连续性：项目链接使用 owner 列表中已存在的 project id 深链接，Projects 首次加载只会在当前 owner 数据中匹配并打开详情，关闭 Drawer 会清理 URL；“在 Test Lab 查看”作为次要链接传递同一项目，Test Lab 只预选而不自动执行 L1/L2。真实数据副本浏览器回验通过，未触发测试、付费 Provider 或发布行为。

# 6. Completed

- Phase 41 已增加 owner 隔离的只读系统状态摘要 API 与 Settings 状态折叠详情：可区分未启动、正常心跳、停止、过期心跳、来源失败和无数据，并聚合安全的 Job/今日成本/Telegram 状态；不返回 Secret、原始错误或运行环境细节。独立 PostgreSQL Schema 与桌面/手机真实页面已回验，后端 `186 passed`；没有连接 Phase 30 或调用外部 Provider。验收报告见 `docs/PHASE_41_SYSTEM_HEALTH_ACCEPTANCE.md`。

- 长期愿景、原则、目标体验、V0.1 边界和后续 Agent 入口规则已沉淀。
- `DESIGN.md` 已锁定高密度专业工作台和 **Complex system, simple surface** 原则。
- Dashboard / Projects 真实数据工作台和 Test Lab / Content / Persona / Settings 后续阶段入口已建立。
- FastAPI 健康/就绪端点、PostgreSQL/Supabase 兼容模型和 Alembic 首次迁移已建立。
- Job 幂等创建、状态转移、有限重试和重启恢复已有 4 个自动测试。
- LLMProvider/ImageProvider 的可替换合同已建立；LLM 第一个适配器是 OpenAI Responses，ImageProvider 第一实现是 RunningHubProvider。
- 数据库迁移已实际完成一次升级与回退验证；前端构建、Lint、Python 编译和依赖安全审计已通过。
- GitHub 搜索、必需请求头、Release 补充、限流处理和有限 Provider 重试已实现。
- 被过滤 Candidate 也会保存原因；重复仓库不重复建 Project，但会记录 `FILTERED_DUPLICATE` 及命中的去重键。
- 同一发现 Job 重试会更新同一份指标快照，新 Job 才生成新快照。
- Phase 1 后端自动测试已增至 23 项；Alembic 升级/回退和一次未认证 GitHub 真实只读请求已通过。
- 初筛完整记录相关性、类别、6 项评分、决策、理由、Provider / Model 和 Prompt 版本。
- 研究报告保存 source catalog 快照；官方/外部证据必须引用类型匹配的存在来源，系统推断不伪装外部依据。
- 付费 Job 已实现请求前预留、超预算转待批准、成功结算和异常输出保守记账；Provider 和 Job 重试都有硬上限。
- Phase 2 后端自动测试已增至 35 项；前端 Lint/生产构建、SQLite 升降级、PostgreSQL 离线 DDL 和公开 GitHub 真实数据端到端读取已通过。
- Telegram 验签、allowlist、update/outbox/digest 幂等和 Provider 有限重试已实现；测试/内容指令在对应安全能力建立前明确拒绝执行。
- Phase 3 后端自动测试已增至 57 项；真实本地 webhook 重复投递和公开 GitHub URL 收录已通过。
- Phase 4 后端自动测试已增至 66 项；真实公开 GitHub commit 静态核验、浏览器交互、迁移和不执行代码边界已通过。
- Phase 5 后端自动测试已增至 74 项；三道闸门、固定镜像、无网络/无宿主挂载/限资源参数、source 路径与大小拒绝、日志脱敏和 Claim `NOT_TESTED` 边界已通过受控替身验证。
- Phase 6 后端自动测试已增至 77 项；初始化幂等、空学习层、多证据建议、接受前后版本边界和 Example API 已验证。
- Phase 7 后端自动测试已增至 82 项；真实空状态、必需输入拒绝、幂等入队、原子领取、不可引用 Claim 边界、L1/C 伪“实测”表述拦截、最多一次返修和干净草稿不循环改写已通过受控 Fake Provider 验证。
- Phase 8 后端自动测试已增至 87 项；不可变 AI / 用户版本、幂等编辑、过期写入拦截、事实边界、多草稿 Suggestion 闸门和接受前不改长期规则已通过受控测试。
- Phase 8 当时已通过前端 Lint/构建、SQLite 升降级、`0008 -> 0009` 回填和 PostgreSQL 离线 DDL；Phase 28 已在真实 PostgreSQL 16.15 补齐带存量 `READY` 草稿的回填证据。
- Phase 9 当时已通过自动测试、SQLite 升降级和 PostgreSQL 离线 DDL；Phase 26 已补 RunningHub/本地存储真实样本，Phase 28 已补真实 PostgreSQL 测试库迁移；真实 S3/R2 仍未执行。
- Phase 10 后端自动测试已增至 103 项；Discovery → Research → Test → Save → Content → Review 的身份、内容版本、图片资产、提交未知、人工核对、取消竞态和 Worker 重启边界已通过受控回归；没有新增自动发布能力。
- Phase 11 已增加只读 `phase11-readiness` 预检和两项测试；2026-08-31 本机发现 `psql` 客户端和 PostgreSQL 监听，但默认项目 role/database 不存在，且无 Docker/Podman、RunningHub 配置或对象存储，因此没有发起真实调用。
- Phase 12 后端自动测试增至 111 项；26 项验收已逐条建立证据矩阵，不把模拟 Provider 测试冒充真实外部验收。
- Phase 13 已用一次性数据库真实只读试航：GitHub/HN 成功、Reddit 未配置时单独失败；真实 HN 错杀样本推动相关词和社区高互动边界修正。
- Phase 14 已增加生产 API fail-closed Bearer、Sites 同源服务端代理和 Telegram webhook 独立验签边界；后端测试总数增至 115 项。
- Phase 15 已增加 Scheduler 单实例租约、持久心跳、优雅停止和 Dashboard runner state；真实受控运行验证了双实例拒绝与停止落库，后端测试总数增至 117 项。
- Phase 16 已增加无 Secret 泄露的部署预检；当前实测因 development、占位 PostgreSQL、缺 API Token 和非 HTTPS WEB_ORIGIN 为 `NOT_READY`，后端测试总数增至 119 项。
- Phase 17/18 对象存储合同、归档租约、受控 CLI 和图片 Worker 后处理已完成；后端自动测试总数增至 137 项，SQLite 升降级、PostgreSQL 离线 DDL 和前端生产构建均通过，但真实 S3/R2 上传仍未验收。

# 7. Known Issues

- GitHub/HN/Reddit 和持久化 Scheduler 已接入；尚未完成 3–7 天真实常驻运行，Reddit 仍需用户 OAuth 凭据。
- 现有规则阈值是可调整的 Phase 1 初始假设，不是行业定论；尚需用户真实标注数据调整。
- 当前未配置用户授权的 OpenAI Key，因此没有执行真实付费初筛/研究；Provider 合同、严格 Schema、错误和成本边界已通过模拟 HTTP 测试。
- V0.1 不做公开登录，但 Phase 14 已增加生产环境单用户 Bearer 边界；缺少 `API_ACCESS_TOKEN` 时受保护 API 安全失败。Sites 读写经服务端 Token/同源代理，Token 不下发浏览器。
- 用户尚未提供 Telegram Token/chat id/公网 webhook，所以未向真实 Telegram 发送消息或修改 Bot 配置。
- Telegram `sendMessage` 无业务幂等键；进程在远端成功但本地标记 `SENT` 前崩溃的极端情况仍可能重复发送。
- Docker 29.7.2 已在本机确认可用，固定 `python:3.12-slim` digest 也已预加载；用户提供 GitHub 只读 Token 后，Phase 29 对真实 `anacamilly/UnittestPython` 完成 L1→L2。L2 的 stdout、stderr 和资源采样已真实保存至 PostgreSQL；官方 tests 返回失败，系统没有冒充通过。资源极限的真实触发仍待单独验收。Phase 28 已补齐本机真实 PostgreSQL 16.15 独立测试库迁移结果，但不等于生产/Supabase 部署、备份恢复、TLS 或连续运行验收。
- L1 静态规则可能误报或漏报，不是安全审计；安全分只是版本化启发式，不能证明仓库安全。
- 当前 L2 只允许无外部依赖的 Python/Node 小项目；没有域名级 egress allowlist 时不自动安装依赖。
- V0.1 验收项“至少一个安全小型开源项目完成 L2”尚未满足；不得宣称已实测。
- V0.1 的 26 项已有逐条状态矩阵；实现层主闭环已覆盖，但真实 L2、连续运行及真实外部 Provider 仍未全部验收。
- 品牌名、最终域名和 Logo 未定，且当前明确不需要决定。
- 用户尚未提供真实历史内容样本；Example Library、Style Memory 和 Recent Taste 的空状态是事实，不用演示数据填充。
- Phase 27 已有一份真实 DeepSeek 小红书草稿和完整质量门样本；仍只是单次试航，没有用户真实编辑、发布或长期文风学习证据。
- 当前没有真实用户草稿修改；Phase 8 的 Version / Diff / Learning / Suggestion 只经过受控测试数据，不得宣称已学会真实用户偏好。
- Recent Taste 当前用固定 30 天到期标记和最近 20 条上限；这是可调整的 V0.1 初始规则，尚无真实行为数据证明其最优。
- `READY` 只表示用户已确认草稿可用，不表示已发布；当前没有发布端点、发布 Provider 或自动发布行为。
- RunningHub 已完成一张真实图片与本地归档样本，但尚无多次稳定性、失败率或供应商长期分辨率证据；不得从单个 `2048 × 1152` 样本推导低价渠道稳定保证 2K。
- Phase 17/18 的云对象存储路径只完成合同、租约、CLI 和受控 Worker 验证；Phase 25 已让本地运行无需 S3/R2。不能把临时 `result_url` 当成永久证据，也不得宣称真实 S3/R2 上传已完成。
- 图片归档虽然可由 `image-process-assets` 可选触发，也可由 `archive-assets` 独立补偿，但它是生图成功后的后处理；归档失败只进入归档错误/计数，不覆盖 `GeneratedAssetStatus.SUCCEEDED`。

# 8. Next Milestone

**Phase 28 已完成；下一重点是 Docker L2 与连续运行证据**

1. 在 Docker/Podman 条件具备后完成一个安全小型开源项目的 L2；不将当前 PostgreSQL 迁移验收扩大为代码执行授权。
2. 生产/Supabase PostgreSQL 部署时另行验证密码/TLS、最小权限、备份恢复和连续运行；Telegram、Reddit 和 3–7 天 Scheduler 继续按各自授权验收。
3. DeepSeek / RunningHub 后续调用继续受每日 ¥10、明确批准、幂等和未知提交停止规则约束；单次试航不等于连续生产稳定性。

26 项状态见 `docs/V0_1_ACCEPTANCE_MATRIX.md`，Phase 27 真实证据见 `docs/PHASE_27_REAL_E2E_PILOT.md`。

# 9. Future Roadmap

- Phase 1：GitHub Discovery、Project/Source、去重、Metric Snapshot、规则过滤。
- Phase 2：AI Initial Screening、Research Engine、Dashboard 真实数据、Projects。
- Phase 3：Telegram Daily Digest、URL Research、自然语言遥控起点。
- Phase 4：Test Lab L1、Security Policy。
- Phase 5：Docker L2 Sandbox、Claim Verification、Evidence。
- Phase 6：Persona、Voice、Content Rules、Examples。
- Phase 7：Content Engine、X/小红书草稿、AI Taste Check。
- Phase 8：Content Version/Diff、Persona Learning Event/Suggestion。
- Phase 9：RunningHub ImageProvider。
- Phase 10：Discovery → Research → Test → Save → Content → Review 全链路回归。
- Phase 11：真实基础设施验收（按授权和环境条件执行）。
- Phase 12：GitHub/HN/Reddit 统一采集、跨来源去重、持久化 Scheduler。
- Phase 13：真实运行试航、积压/异常可观测性和 3–7 天稳定性证据。
- Phase 14：单用户 API 访问密钥和公网暴露边界，不做公开账号系统。
- Phase 15：API/Scheduler 部署契约、健康/重启策略与连续运行准备。
- Phase 16：真实部署预检和 3–7 天连续运行启动（按环境条件执行）。
- Phase 17：对象存储 Provider、永久副本和资产证据完整性。
- Phase 18：图片 Worker 可选自动归档、独立归档补偿命令和生图/归档状态隔离。
- Phase 19：证据感知空状态与单一下一步引导，避免真实空数据被误解为系统未实现。
- Phase 20：Settings 归档状态结论与待处理、租约、失败、停止重试、已归档计数。
- Phase 21：Dashboard 信任边界修复，已忽略/拒绝项目不回流到今日重点。
- Phase 22：Jobs owner 隔离与 Dashboard Provider 结果脱敏。
- Phase 23：内容证据 owner 隔离与素材临时 URL 脱敏。
- Phase 24：DeepSeek Responses API、严格 JSON Schema、独立用量与成本身份。
- Phase 25：本地图片永久存储、原子写入、SHA-256 回验与 owner 隔离安全预览。
- Phase 26：DeepSeek 真实小额试航与 RunningHub → 本地归档真实样本。
- Phase 27：GitHub/HN 真实跨源发现 → DeepSeek → L1 → 内容质量门 → RunningHub → 本地预览 → Review Inbox 的单次闭环。
- Phase 28：本机真实 PostgreSQL 独立测试库的迁移、存量回填、降级/重升级、Schema 对齐、约束/索引、owner 隔离与最小业务闭环。
- 更远期：Product Hunt、X/即刻/公众号等更多发现源；公众号/即刻/B站/抖音/视频口播；受众学习；pgvector 相似内容召回；审慎的自动发布。

# 10. Explicitly Out of Scope

V0.1 明确不做：

- X / Twitter 自动采集、Product Hunt、即刻、微信公众号采集、大规模 RSS。
- WhatsApp、n8n 核心工作流、复杂 Multi-Agent 或 Workflow 可视化编辑器。
- 自动社媒发布、公众号自动发布。
- 公开注册、公开登录、会员、支付、社区、评论、排行榜、手机 App。
- 复杂推荐算法、本地大模型、自建 GPU 集群、超前的大规模多租户优化。
- 当前仍明确不做：未审批/超预算的付费调用、未授权的 Telegram 调用、绕过 L2 三道闸的代码执行、无受控网络的依赖安装、未批准 L3、Phase 9 前生图、没有用户授权 Key 的真实 LLM 内容生成或任何自动发布。

# 11. Decision Log

## 2026-08-31 — 长期产品目标锁定

- **决定**：以用户确认的“AI Project Intelligence + Test + Content Operating System”为长期目标，日常开发不得缩小或改写。
- **依据**：用户正式需求第 0–5、57–65 节。

## 2026-08-31 — 采用“前端工作台 + Python 业务 API”边界

- **决定**：前端使用 React/Vinext 的 Sites-compatible Shell；核心业务使用 FastAPI/Python；持久数据目标为 PostgreSQL/Supabase 兼容。
- **原因**：保持高密度 Web 交互体验，同时让采集、AI、Scheduler、测试 Worker 留在 Python 生态。前端预览的托管存储不成为业务 Source of Truth。

## 2026-08-31 — Phase 0 表有意简化

- **决定**：Phase 0 只建用户所有权占位、Project/Source/Metric、SystemJob、ProviderUsage 和 BudgetEvent 这些底座表；研究、测试、Persona、内容和素材表在进入对应 Phase 时根据真实查询需求建立。
- **原因**：避免为“看起来专业”而建立大量无查询、无行为的空表，同时保留 `owner_id/user_id` 与后续多用户路径。

## 2026-08-31 — 不在 Phase 0 引入 Redis

- **决定**：用 PostgreSQL 保存 Job 状态和幂等键，调度器/执行器保持小而可替换。
- **原因**：V0.1 优先降低运维复杂度；真实并发量证明有需要时再引入 Redis/正式队列。

## 2026-08-31 — 锁定 Complex system, simple surface

- **决定**：每页只保留明确焦点，每区最多一个 Primary Action；低频信息和次要操作进更多菜单、Drawer 或二级页，统一先给结论再展开细节。
- **依据**：用户在 Phase 0 开发中补充并明确要求写入 `DESIGN.md` 的正式 UI / UX 原则。

## 2026-08-31 — Phase 1 确定性去重与规则初值

- **决定**：GitHub repo ID 优先去重，其次是归一化 canonical URL；重复 Candidate 会合并到既有 Project，同时保存 `FILTERED_DUPLICATE` 和实际命中键，不丢失可追踪性。
- **决定**：同一 Discovery Job 的指标快照以 `(project_id, collection_job_id)` 幂等；Job 重试不制造假趋势。
- **决定**：Phase 1 初始规则为 fork / archived / disabled 直接过滤，730 天未推送视为不活跃；无关且低于 25 stars 过滤；超过 14 天、低于 2 stars、0 fork 且无描述视为低信号。
- **边界**：上述阈值是根据已确认 Discovery Profile 建立的可测试初始假设，尚没有用户标注数据证明其最优；后续必须根据错杀/放过数据调整。

## 2026-08-31 — Phase 2 事实边界与成本闸门

- **决定**：初筛和研究都使用版本化 Prompt + strict JSON Schema + 业务层二次验证，不盲信 Provider 输出。
- **决定**：研究证据必须引用当次 source catalog 中已存在且类型匹配的来源；本阶段 Schema 不允许 `TEST_EVIDENCE`。
- **决定**：付费请求必须先预留预算；格式错误仍可能已消耗 token，所以保守记账。未配置价格不等于免费。
- **决定**：Dashboard / Projects 不再使用演示数据；首层只显示判断必需信息，完整报告和证据进 Drawer，落实 **Complex system, simple surface**。

## 2026-08-31 — Phase 3 Telegram 遥控的幂等与安全边界

- **决定**：Webhook 必须同时通过 Telegram Secret Header 和单一 chat allowlist；`update_id` 使用数据库唯一键去重，未授权 chat 不落业务记录。
- **决定**：Webhook 只负责验签、解析和入队；GitHub 网络读取、AI 子 Job 和 Telegram 发送都由独立 Worker / Outbox 完成，避免外部服务拖住入口。
- **决定**：Daily Top 5 只从已初筛且值得关注的项目中选择，不用低质量项目凑数；序号操作绑定已保存的 Digest 快照，避免列表变化后误操作。
- **决定**：用户明确发送 GitHub URL 时可绕过“自动发现”的低信号过滤，但官方数据仍需真实读取，付费 AI 子 Job 仍经过预算闸门。
- **边界**：Phase 3 的“测试”和“生成内容”指令只记录意图并明确拒绝执行；没有用户私有 Telegram 配置时，不发送消息也不修改真实 Bot webhook。

## 2026-08-31 — Phase 4 静态核验不是“实测”

- **决定**：L1 只读固定 GitHub commit 的 tree/content，禁止 clone、安装、构建或运行；报告固定为 C 级，并显式保存 `NOT_RUN`。
- **决定**：安全策略先于项目优先度；`ELIGIBLE_FOR_L2` 只允许进入 Phase 5 的 Cost Check 和 Sandbox Policy，不代表代码安全。
- **决定**：可能敏感的文件路径只记录路径、不读取内容；证据摘录对 Token、密码和数据库连接信息脱敏。
- **决定**：安全分按风险类型扣分，逐行证据完整保存；分数是可调 V0.1 启发式，不冒充安全认证。
- **依据**：用户正式需求第 21–26 节，以及 `UNTRUSTED CODE`、L1/L2/L3 和 A–D 可信度规则。

## 2026-08-31 — Phase 5 L2 自动范围刻意收窄

- **决定**：Security -> Cost -> Sandbox 顺序固定；镜像必须 sha256 固定且预加载，运行命令只由系统白名单产生。
- **决定**：无域名级 egress allowlist 时，自动 L2 只支持无外部依赖的 Python `unittest` / Node `--test`，不用普通 bridge 网络冒充受控网络。
- **决定**：通过官方 test suite 不会自动验证其他营销 Claim；没有 Claim 专属测量时保守记录 `NOT_TESTED`。
- **事实边界**：开发主机无 Docker/Podman/Colima，因此当前只验证了代码、迁移、参数合同和受控替身；不宣称真实 L2 已完成。
- **依据**：用户正式需求第 21–27 节与 Docker 官方 none network / container run 文档。

## 2026-08-31 — Phase 6 长期 Persona 只能经建议批准更新

- **决定**：Long-Term Persona、Style Memory、Recent Taste 分层持久化；没有真实证据时后两层保持空白。
- **决定**：长期规则建议至少需要两条独立证据，接受前不改稳定规则；用户接受后才在同一事务写入并增加 Persona 版本。
- **决定**：Phase 6 建立 Example Library 和 Suggestion 审批合同；Diff、Learning Event 与自动建议留到 Phase 8。
- **依据**：用户正式需求第 30–37 节、`PERSONA.md`、`VOICE.md`、`CONTENT_RULES.md`。

## 2026-08-31 — Phase 7 内容只能基于证据进审核箱

- **决定**：内容 Job 锁定 Research Report、Test Run 和 Persona 版本，幂等身份包含渠道与当前 Prompt 版本；每个关键事实引用已保存的证据键。
- **决定**：L1/C 静态核验不得使用“我实测/我跑过”措辞；Prompt 约束外再加确定性程序检查。
- **决定**：写作与 AI Taste / Fact Gate 分离，自动返修上限为一次；所有草稿只进 Review Inbox，`READY` 不等于发布。
- **验证边界**：82 项后端自动测试通过，但 Content 链路使用受控 Fake Provider；真实 LLM 调用尚未执行。
- **阶段边界**：用户修改 Version / Diff、Learning Event 和自动 Suggestion 属于 Phase 8；RunningHub ImageProvider 属于 Phase 9。
- **依据**：用户正式需求的 Content Engine / Review / Persona Learning 分阶段边界，以及 `CONTENT_RULES.md`。

## 2026-08-31 — Phase 8 修改先成为证据，不直接改人设

- **决定**：AI 原稿、AI 返修和用户修改全部追加为不可变版本；当前草稿只是可查询投影。
- **决定**：一次用户修改产生结构化 Diff 和 Learning Event，只进 Recent Taste；长期建议至少需要两个不同草稿的同一白名单信号。
- **决定**：Suggestion 先进 `PENDING`，只有用户接受才更新长期规则；Ready 和 AI 质量结论都绑定具体版本。
- **事实边界**：尚无真实用户编辑；当前信号规则和持久化闭环只经受控测试，不宣称已学会真实用户偏好。
- **依据**：用户正式需求的 Persona Learning、Content Version / Diff、Review Inbox 与人工审批边界。

## 2026-09-01 — Phase 12 调度游标入库，社区来源不覆盖官方元数据

- **决定**：HN 使用官方 Firebase v0；Reddit 只使用 OAuth Data API 和明确 User-Agent，不以匿名抓取绕过平台规则。
- **决定**：`canonical_url` 表示目标项目，`source_url` 表示社区原帖；跨来源合并 Project 时保留每条 Source/Mention，社区帖子不覆盖已有 GitHub 官方仓库信息。
- **决定**：Scheduler 只提交持久化 Job，Worker 执行业务；重启错过多个周期时只补一个 Job，随后把游标推进到未来。
- **决定**：Dashboard 只显示自动采集结论和来源数，详细状态留在 Job/后续详情，继续遵守 **Complex system, simple surface**。
- **事实边界**：HN/Reddit 已通过受控 HTTP 测试，真实 GitHub/HN 试航和 3–7 天常驻记录属于 Phase 13；Reddit 真实读取需要用户 OAuth 授权。

## 2026-09-01 — Phase 17 对象存储只建立永久副本合同

- **决定**：Generated Asset 的临时 `result_url` 不能当永久证据；归档必须经过可替换 ObjectStorageProvider，并把 SHA-256、MIME 类型、大小和永久路径写回资产。
- **决定**：下载仅接受 HTTPS 允许域名、PNG/JPEG/WebP 和大小上限；归档尝试使用数据库租约和旧值条件更新，最多三次，失败信息脱敏。
- **事实边界**：S3/R2 适配器、迁移、租约和受控替身已验证，但没有真实 bucket、真实图片上传/回验或账单证据，不宣称真实对象存储已验收。

## 2026-09-01 — Phase 18 图片 Worker 将归档作为可选后处理

- **决定**：图片 Worker 在对象存储配置完整时可自动归档成功图片；没有配置时保持原有生图状态和行为，并提供独立 `archive-assets` 命令供补偿运行。
- **决定**：归档成功与归档失败分别计数；归档失败不能覆盖已确认的 `SUCCEEDED` 生图结果，也不能触发生图费用重试。
- **验证边界**：后端自动测试总数为 137 项；SQLite 升降级、PostgreSQL 离线 DDL 和前端生产构建通过。真实 S3/R2、RunningHub、Docker L2 和连续生产运行仍待授权与环境条件。

## 2026-09-01 — RunningHub 默认使用 GPT-Image-2.0 低价渠道版

- **用户决定**：默认模型采用 GPT-Image-2.0 低价版本，请求 2K、16:9。
- **查证事实**：RunningHub 官方低价渠道文生图端点为 `/openapi/v2/rhart-image-g-2/text-to-image`，支持 `aspectRatio` 和 `resolution` 参数，但明确不保证 2K/4K，且多数情况下可能仍输出 1K。
- **实现决定**：默认使用 `model_api` 直接模型接口，只要求 RunningHub Key；保留 `workflow` 模式作为可选兼容路径。
- **验证边界**：只通过受控 HTTP 检查端点、Header 和请求体；Key 后续已本机配置，但真实画质、分辨率、稳定性、成本与归档仍待小额验收。

## 2026-09-01 — RunningHub 固定使用海外版 API

- **用户决定**：项目需要连接 RunningHub 海外版，不使用中国站 `.cn`。
- **查证事实**：RunningHub 海外版官方 GPT-Image-2.0 接口示例使用 `https://www.runninghub.ai/openapi/v2/rhart-image-g-2/text-to-image`。
- **实现决定**：代码默认值、本地环境和环境变量模板统一使用 `https://www.runninghub.ai`；结果图片域名白名单仍以真实 API 响应为准，不把 API 域名误当成图片 CDN 域名。
- **验证边界**：本次只切换并测试 API 入口，不调用付费任务；真实生图连通性、结果和成本仍需小额验收。
- **后续状态**：Phase 26 已完成唯一一张真实付费生图；Key、精确结果域名白名单和本地存储配置只在 Git 忽略的 `.env` 中保存。

## 2026-09-01 — Phase 26 真实小额试航完成

- **用户授权**：真实外部 API 总费用上限 ¥10；DeepSeek 初筛、研究、写作分别最小测试，RunningHub 只生成一张低价版 2K、16:9 图片，本地保存且禁止自动发布。
- **DeepSeek 事实**：三类结构化请求最终均成功，合计 2,299 输入 Token、1,126 输出 Token，高峰保守估算 ¥0.017031。首次默认思考请求返回 `incomplete`，Token/实扣未知，按 ¥0.25 预留上限保守计入。
- **实现决定**：`LLMRequest` 增加可选 `reasoning_effort`；低成本 DeepSeek 结构化打点可显式使用 `none`，未设置时保持供应商默认，避免无依据改变其他 Provider 行为。
- **RunningHub 事实**：唯一一次提交成功，返回费用 ¥0.0150；实际 PNG 为 `2048 × 1152`。结果域名 `rh-hk-images-1252422369.cos.ap-hongkong.myqcloud.com` 已精确加入 Git 忽略的本机白名单。
- **存储与预览事实**：文件已按 SHA-256 原子归档到 Git 忽略目录；owner 隔离内容 API 返回 200 且字节一致，公共元数据不含临时 URL、逻辑路径或绝对磁盘路径。
- **边界**：真实业务 PostgreSQL 仍不可用，本次使用独立 SQLite 试航库；一个成功图片样本不证明低价渠道长期保证 2K，也不证明连续生产稳定性。详细证据见 `docs/PHASE_26_REAL_PILOT.md`。

## 2026-09-01 — Phase 27 真实端到端闭环完成

- **选择决定**：只处理实际跨 HN/GitHub 合并、官方元数据和近期 Release 证据最完整的 `glukicov/slideops`；初筛为 `WATCH` 不冒充高分核心方向。
- **LLM 决定**：初筛、研究和内容三类结构化 Prompt 正式使用 `reasoning_effort=none`，并在真实请求中使用 `max_retries=0`，避免默认思考占满输出和不明重放费用。
- **安全决定**：SlideOps 只做固定 commit 的 L1/C 静态核验；规则命中高风险工作流信号后保持 `APPROVAL_REQUIRED`，未自动升级 L2。
- **内容决定**：草稿经一次自动返修后通过最终事实/AI 味检查，仍保持 `DRAFT`；没有 Publish Job 或自动发布能力。
- **费用事实**：DeepSeek 6 次共 31,481/6,374 输入/输出 Token，可确认估算 ¥0.1518；RunningHub 只提交 1 次，供应商返回实际费用 ¥0.0150；合计 ¥0.1668。
- **完成边界**：业务闭环在独立 SQLite 试航库完成，Dashboard/Review Inbox/本地图片预览已真实网页回验；真实 PostgreSQL、Docker L2、Reddit、Telegram 和 3–7 天运行仍未验证。详细证据见 `docs/PHASE_27_REAL_E2E_PILOT.md`。

## 2026-09-01 — Phase 28 真实 PostgreSQL 迁移验收完成

- **授权和隔离决定**：先只读确认 PostgreSQL 16.15 及现有无关 `pupubox` 库；经用户明确授权后，只创建 `project_intelligence_test` 受限 role 和两个名称明确的测试库。
- **迁移事实**：13 个 revision 在真实 PostgreSQL 上 base → head 通过；带旧 `READY` 草稿的 `0008 → 0009` 正确回填 v1/v2；独立降级库 head → base → head 通过。
- **Schema 决定**：首次 `alembic check` 发现 ORM 遗漏已在迁移中存在的 `ck_scheduled_tasks_interval`。保留数据库安全约束，补齐 ORM metadata 和回归测试；修复后无 Schema 漂移。
- **owner 事实**：合成两 owner 在同一 PostgreSQL 库的 Project/Job 互不可见，跨 owner API 返回 404；这证明当前应用层隔离，不等于 PostgreSQL RLS 或公开多租户系统。
- **数据边界**：SQLite 试航库未导入 PostgreSQL；正向库保留合成验收数据，降级只在另一个空间执行。本次不是生产/Supabase、备份恢复、TLS、压力或 3–7 天运行验收。详细证据见 `docs/PHASE_28_REAL_POSTGRESQL_MIGRATION_ACCEPTANCE.md`。

## 2026-09-02 — Phase 35 审核箱素材版本关联验收

- **查证事实**：独立 PostgreSQL 开发库的一张既有 RunningHub 素材已完成本地归档；owner、草稿、具体 ContentVersion、版本号、MIME、大小和 SHA-256 均可一致验证。独立 loopback API 返回 `200 image/png`，字节数和摘要与数据库真值一致。
- **修复决定**：素材下载除 owner、成功状态和完整性字段外，必须验证素材版本仍是该草稿的当前版本；用户编辑产生新版本后，旧素材安全返回 404，不能在审核箱混用。
- **安全验证**：非 owner、篡改逻辑路径、篡改 SHA-256、旧版本素材均返回 404；公共元数据和 API 继续不暴露临时 URL、逻辑路径或绝对路径。
- **边界**：本阶段未新建或重试任何 RunningHub 任务，未发布内容，也没有触碰 Phase 30；受控浏览器的前端开发进程被环境回收，无法完成可视 UI 截图，不能把该限制误报为素材/API 失败。详细记录见 `docs/PHASE_35_REVIEW_ASSET_LINKAGE_ACCEPTANCE.md`。
# Phase 40：安全本机运行器（2026-09-02）

- 已实现 `local-stack start|status|doctor|stop`，用于一键启动和安全停止当前 Worktree 的本机 Web/API。
- 真实 PostgreSQL、API 8040、Web 3040 闭环通过；停止后无端口、受管进程或状态文件残留。
- 进程停止前必须匹配 wrapper 类型、marker 与 Worktree 摘要；陈旧状态/PID 复用会拒绝操作。
- `doctor` 只输出布尔值，不泄露数据库 URL、Secret、PID、marker 或绝对路径。
- M1 macOS 下 vinext 可能监听 IPv6 loopback 且首次预热较慢；健康检查已受控兼容 IPv4/IPv6 回环。
- 后端 `180 passed`，前端 Lint 与生产构建通过。完整证据见 `docs/PHASE_40_LOCAL_RUNTIME_ACCEPTANCE.md`。

# Phase 46：本地重启身份与端口释放加固（2026-09-03）

- 真实发现：旧运行器记录了可退出的 `uv` 临时启动器 PID，可导致状态身份过期；修复为直接用当前虚拟环境 Python 启动受管 wrapper。
- 停止决定：只有 wrapper 类型、marker、Worktree 摘要和独立进程组组长全部匹配，才对整个受管进程组发信号；否则失败关闭。
- 重启决定：状态记录实际 API/Web 端口，等端口真实可重绑后才清状态；旧状态仍兼容 8040/3040。
- 验证边界：定向 `13 passed`、后端全量 `199 passed`、前端 Lint/生产构建和 npm 安全审计通过；Codex 命令宿主会回收后台子进程，所以真实跨命令常驻停启仍须在普通 Terminal 补验，不冒充通过。详见 `docs/PHASE_46_LOCAL_RESTART_RACE_ACCEPTANCE.md`。

# Phase 47：启动前数据库诊断（2026-09-03）

- 真实发现：本机 `.env` 的旧 PostgreSQL 角色不可用时，旧 `local-stack start` 只在子进程失败后显示英文堆栈。
- 实现决定：在创建 Web/API 前先验证数据库配置、可达性和迁移 head；占位密码不冒充配置，失败只输出可操作的简短中文结论。
- 安全决定：诊断仍只返回布尔状态；数据库密码不放进 argv，不输出连接串或原始异常。
- 审核事实：2026-09-03 用 `pip-audit` 审核当前 Python 环境，未发现已知依赖漏洞；后端全量 `202 passed`，前端 Lint/生产构建和 npm 安全审计通过。该安全结论只代表当时漏洞库。详见 `docs/PHASE_47_STARTUP_DIAGNOSTICS_ACCEPTANCE.md`。

# Phase 30：7 天 Discovery Scheduler 最终验收（2026-09-11）

- 查证事实：固定 Worktree 的 LaunchAgent 已在计划窗口后以退出码 `0` 自行结束；PostgreSQL 保存了最终心跳和 `stopped_at`，9 月 2 日至 8 日共完成 21 个 Discovery Job。
- 查证事实：GitHub/HN 各成功 7 次，共创建 45 个 Project；Reddit 7 次均以 `REDDIT_CONFIGURATION_REQUIRED` 失败。`provider_usage` 为 0、没有非 Discovery 或未完成 Job、任务成本合计为 0，stderr 日志为 0B。
- 结论：GitHub/HN 的 7 天无人值守 Discovery Scheduler 已 `REAL_VERIFIED`；Reddit 成功采集仍需用户 OAuth，不能因明确失败而冒充完成。
- 证据保留：独立数据库、日志、LaunchAgent 和锁定 Worktree 均保留，不重启或删除。完整报告见 `docs/PHASE_30_FINAL_OBSERVATION_ACCEPTANCE.md`。

# Phase 48：Hermes 微信只读桥（2026-09-12）

- 实现决定：新增独立 `HERMES_ACCESS_TOKEN` 与 `/api/v1/hermes/*` 只读边界；它不接受工作台 Bearer Token，只返回系统简报和 owner 隔离的项目搜索摘要，不提供执行、生成、发布或数据库访问。
- 安全决定：Hermes `weixin2` 配置只启用 `project-intelligence-readonly` MCP 的两个工具；微信端通用终端、文件、浏览器、代码执行、生图、调度和电脑控制工具已关闭，避免聊天入口获得任意本机能力。
- 查证事实：MCP stdio 连接成功并发现恰好两个工具；Gateway 已重启并恢复运行。当前本机项目 API 因数据库配置/连接/迁移未通过而未启动，真实微信回包仍 `BLOCKED_LOCAL_RUNTIME`，不能冒充完成。详见 `docs/PHASE_48_HERMES_READONLY_BRIDGE.md`。
