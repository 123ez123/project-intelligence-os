# V0.1 26 项验收矩阵

更新日期：2026-09-11

状态含义：

- `REAL_VERIFIED`：已用真实公开数据或真实本地运行结果验证。
- `CONTROLLED_VERIFIED`：实现和边界已通过自动测试或受控替身验证，但尚无用户凭据/真实付费调用。
- `IMPLEMENTED_PENDING_REAL`：实现已完成，仍需连续运行或真实基础设施验收。
- `BLOCKED_EXTERNAL`：缺少用户授权、凭据或本机基础设施，不能安全代替。

当前实现里程碑：Phase 28 真实 PostgreSQL 迁移验收已完成；Phase 29 已用 Docker 29.7.2、固定 Python 镜像和 GitHub 只读 Token 完成一个真实项目的 L1→L2 与 PostgreSQL 证据保存。该项目官方测试失败，系统没有将流程 Job 成功冒充测试通过。Phase 30 已完成固定 commit、独立 PostgreSQL、独立日志和 LaunchAgent 的 7 天 Discovery 观察：GitHub/HN 连续成功，Reddit 因未配置 OAuth 连续明确失败；没有任何 Provider 用量或非 Discovery Job。生产/Supabase 部署与 Reddit OAuth 成功采集仍未验收。

| # | 正式成功标准 | 当前状态 | 可追溯证据 / 剩余缺口 |
|---:|---|---|---|
| 1 | 每天无人值守自动发现项目 | REAL_VERIFIED | Phase 30 固定环境已完成 7 个每日 Discovery 周期并正常退出：GitHub/HN 各成功 7 次，共保存 45 个 Project；`stopped_at`、21 个终结 Job、零 Provider 用量与零成本均已查证。Reddit OAuth 仍未配置，单独列为 #2 的缺口。见 `docs/PHASE_30_FINAL_OBSERVATION_ACCEPTANCE.md`。 |
| 2 | GitHub / HN / Reddit 进入统一 Candidate | PARTIALLY_REAL_VERIFIED | 三个 Adapter 共用 `Candidate`；Phase 30 已连续 7 天真实运行 GitHub/HN，Reddit 因缺 OAuth 连续以受控配置错误失败。Reddit OAuth/Schema 通过模拟 HTTP，但仍缺真实 OAuth 验收。 |
| 3 | 同一项目正确去重 | REAL_VERIFIED | `glukicov/slideops` 真实从 HN 和 GitHub 进入同一 Project；Phase 28 又在 PostgreSQL 上验证同 owner 跨源合并为 1 Project / 2 Source，不同 owner 可保留各自 Project。 |
| 4 | 程序规则先过滤 | REAL_VERIFIED | HN 真实 40 条中程序规则先过滤 34 条；GitHub 小范围真实查询 5 条过滤 3 条，后续 AI 只处理所选项目。 |
| 5 | AI Initial Screening 工作 | REAL_VERIFIED | `deepseek-v4-flash` 真实闭环初筛返回严格 Schema；2,067 输入 / 129 输出 Token，决策 `WATCH`。 |
| 6 | 高分项目生成 Research Report | REAL_VERIFIED | 按本次“证据最完整+相关度最高”规则唯一选中 SlideOps；DeepSeek 真实研究 6,586/1,830 Token，保存 11 条分层证据。 |
| 7 | 用户收藏项目 | REAL_VERIFIED | Project action API 已在真实 PostgreSQL 上把 owner A 项目更新为 `SAVED`，随后 Detail/Dashboard 读回成功；owner B 项目对 owner A 返回 404。 |
| 8 | Telegram 收到 Top 5 | PARTIALLY_REAL_VERIFIED | 真实 Digest 出站已验证；本地轮询真实 HELP 入站/回包已验证，webhook 与 /status 仍待验收。 |
| 9 | Telegram 发送 GitHub URL 直接研究 | IMPLEMENTED_PENDING_REAL | 本地 webhook 重复投递与公开 GitHub URL 入库已验收；未向真实 Telegram 发送。 |
| 10 | 一个安全小型项目完成 L2 Docker Sandbox Test | REAL_VERIFIED | Docker 29.7.2、固定 digest 与真实 `anacamilly/UnittestPython` L1→L2 已执行。固定 commit 在无网络最小权限容器中运行，但官方 tests 返回 exit code 1；因此 L2 执行和证据为真实，测试结论是 `FAILED`，绝不写成通过。见 `docs/PHASE_29_REAL_DOCKER_L2_ACCEPTANCE.md`。 |
| 11 | 保存测试日志和证据 | REAL_VERIFIED | Phase 29 真实 L2 在 PostgreSQL 保存 stdout、stderr 与资源采样；容器清理成功。Phase 31 已受控补强运行期多次采样、退出状态和实际 Docker 限制的结构化证据；资源极限真实触发仍待单独验收。 |
| 12 | 官方 Claim 与测试结果对照 | CONTROLLED_VERIFIED | Claim Verification 模型与保守 `NOT_TESTED` 边界已测；真实 L2 对照待 #10。 |
| 13 | 生成小红书草稿 | REAL_VERIFIED | SlideOps 小红书草稿经真实 DeepSeek 生成、初检、一次返修和复检，最终 `DRAFT / PASSED`。 |
| 14 | 生成 X 草稿 | REAL_VERIFIED | DeepSeek 真实 X 写作结构化请求通过 Schema；644 输入 / 230 输出 Token。完整 Review 流水线仍有受控测试。 |
| 15 | 内容知道测试可信度 | REAL_VERIFIED | 真实草稿绑定 `L1 / C`，明确写明“静态核验（未执行测试）/并非个人实测”，质量门最终通过。 |
| 16 | RunningHub 生成封面/头图 | REAL_VERIFIED | 唯一一次真实低价版 2K、16:9 提交成功；实际 PNG `2048 × 1152`，费用 ¥0.0150，并完成本地归档和安全预览。 |
| 17 | 保存 AI 原稿、最终稿、Diff | CONTROLLED_VERIFIED | 不可变 Content Version 和结构化 Diff 自动测试通过；Phase 28 已在 PostgreSQL 真实回填旧 `READY` 草稿的 `AI_ORIGINAL v1 + AI_REVISED v2`，但尚无用户真实编辑样本。 |
| 18 | 记录 Persona Learning Event | CONTROLLED_VERIFIED | 幂等 Learning Event 测试通过；真实行为样本待积累。 |
| 19 | 形成 Persona Suggestion | CONTROLLED_VERIFIED | 两个不同草稿同信号才生成 Suggestion 的闸门已测。 |
| 20 | 未批准不改长期 Persona | CONTROLLED_VERIFIED | 接受前后版本边界已测。 |
| 21 | GPU / 昂贵任务需批准 | REAL_VERIFIED | 本次图片先持久化为 `WAITING_APPROVAL`，使用用户明确计费授权转 `QUEUED` 后才提交一次。 |
| 22 | 高风险代码不因高分直接执行 | CONTROLLED_VERIFIED | Security Policy 高于评分，L2 三道闸门测试通过。 |
| 23 | 每日 AI 成本硬上限 | CONTROLLED_VERIFIED | 请求前预留、超限等待批准、异常保守记账已测。 |
| 24 | 重启后关键 Job 状态不丢失 | REAL_VERIFIED | DB Job、lease 恢复、Scheduler 游标、错过周期单次补跑、心跳接管和优雅停止测试通过；Phase 30 又以独立 PostgreSQL 证明 7 天 Discovery 周期、最终 `stopped_at` 与全部终结 Job 可真实读回。该证据不等于生产/Supabase 高可用。 |
| 25 | 重复请求不重复高额付费 | CONTROLLED_VERIFIED | Phase 28 在 PostgreSQL 上确认 request/dedupe 唯一约束和重复 Job 复用原记录；图片未知提交、原子领取和跨 owner 冲突边界继续由受控测试覆盖。 |
| 26 | 核心页面遵守 DESIGN.md | REAL_VERIFIED | 真实试航库下，Dashboard 首位显示 SlideOps、相关度 75、待审核 1 和成本 ¥0.17；Content Drawer 显示 `L1/C`、质量通过、不会自动发布和本地安全图片预览。 |

## 当前结论

真实单次业务闭环已在 Phase 27 贯通，Phase 28 又补齐本机真实 PostgreSQL 迁移、降级保护、Schema 和 owner 隔离证据，Phase 29 已补真实 Docker L2 的失败证据保存，Phase 30 已完成固定环境下 7 天的连续 Discovery Scheduler 观察。这不等于生产/Supabase 部署或完整 V0.1 发布；真实 Telegram 双向交互、Reddit OAuth 成功采集和生产部署仍依赖各自授权或证据。详细证据见 `docs/PHASE_27_REAL_E2E_PILOT.md`、`docs/PHASE_28_REAL_POSTGRESQL_MIGRATION_ACCEPTANCE.md`、`docs/PHASE_29_REAL_DOCKER_L2_ACCEPTANCE.md` 和 `docs/PHASE_30_FINAL_OBSERVATION_ACCEPTANCE.md`。
