# V0.1 26 项验收矩阵

更新日期：2026-09-01

状态含义：

- `REAL_VERIFIED`：已用真实公开数据或真实本地运行结果验证。
- `CONTROLLED_VERIFIED`：实现和边界已通过自动测试或受控替身验证，但尚无用户凭据/真实付费调用。
- `IMPLEMENTED_PENDING_REAL`：实现已完成，仍需连续运行或真实基础设施验收。
- `BLOCKED_EXTERNAL`：缺少用户授权、凭据或本机基础设施，不能安全代替。

当前实现里程碑：Phase 24 已完成。DeepSeek 文本 Provider 已接入初筛、研究与写作路由；真实 DeepSeek 调用、S3/R2 上传、安全读取回验、账单和连续生产运行仍未验收。

| # | 正式成功标准 | 当前状态 | 可追溯证据 / 剩余缺口 |
|---:|---|---|---|
| 1 | 每天无人值守自动发现项目 | IMPLEMENTED_PENDING_REAL | 持久化 Scheduler、重启补跑、单实例心跳和常驻入口已实现并完成短运行；仍需生产环境 3–7 天记录。 |
| 2 | GitHub / HN / Reddit 进入统一 Candidate | CONTROLLED_VERIFIED | 三个 Adapter 共用 `Candidate`；GitHub/HN 已真实公开读取，Reddit OAuth/Schema 通过模拟 HTTP，仍缺用户 OAuth 凭据。 |
| 3 | 同一项目正确去重 | CONTROLLED_VERIFIED | GitHub repo URL 跨 HN/Reddit 合并测试通过，原帖仍作为独立 Source/Mention 保存。 |
| 4 | 程序规则先过滤 | CONTROLLED_VERIFIED | 规则在持久化/AI 前执行，被过滤 Candidate 和原因仍保存。 |
| 5 | AI Initial Screening 工作 | CONTROLLED_VERIFIED | OpenAI/DeepSeek strict schema、预算与错误边界已测；缺真实用户 Provider Key。 |
| 6 | 高分项目生成 Research Report | CONTROLLED_VERIFIED | DeepSeek 已接入研究路由，证据目录和事实分层已测；真实付费研究待授权。 |
| 7 | 用户收藏项目 | REAL_VERIFIED | Project action API 和真实数据库读写链路已验收。 |
| 8 | Telegram 收到 Top 5 | IMPLEMENTED_PENDING_REAL | Digest/Outbox 幂等已测；缺真实 Bot Token、chat id 和公网 webhook。 |
| 9 | Telegram 发送 GitHub URL 直接研究 | IMPLEMENTED_PENDING_REAL | 本地 webhook 重复投递与公开 GitHub URL 入库已验收；未向真实 Telegram 发送。 |
| 10 | 一个安全小型项目完成 L2 Docker Sandbox Test | BLOCKED_EXTERNAL | 当前主机无 Docker/Podman；不得称为实测。 |
| 11 | 保存测试日志和证据 | CONTROLLED_VERIFIED | 日志脱敏、Evidence/Artifact/Report 持久化测试通过；真实 L2 样本待 #10。 |
| 12 | 官方 Claim 与测试结果对照 | CONTROLLED_VERIFIED | Claim Verification 模型与保守 `NOT_TESTED` 边界已测；真实 L2 对照待 #10。 |
| 13 | 生成小红书草稿 | CONTROLLED_VERIFIED | DeepSeek 已接入写作路由，证据约束、质量门和 Review Inbox 已测；真实草稿待授权。 |
| 14 | 生成 X 草稿 | CONTROLLED_VERIFIED | 同上。 |
| 15 | 内容知道测试可信度 | CONTROLLED_VERIFIED | 内容输入固定 Test Level/Confidence；L1/C 伪“实测”措辞会被确定性拦截。 |
| 16 | RunningHub 生成封面/头图 | IMPLEMENTED_PENDING_REAL | Provider、批准、提交未知和成本合同已测；供应商临时 URL 不再下发浏览器，安全预览需等待真实对象存储读取合同；仍缺真实 RunningHub Key/工作流/GPU 和 S3/R2 上传回验。 |
| 17 | 保存 AI 原稿、最终稿、Diff | CONTROLLED_VERIFIED | 不可变 Content Version 和结构化 Diff 自动测试通过；尚无用户真实编辑样本。 |
| 18 | 记录 Persona Learning Event | CONTROLLED_VERIFIED | 幂等 Learning Event 测试通过；真实行为样本待积累。 |
| 19 | 形成 Persona Suggestion | CONTROLLED_VERIFIED | 两个不同草稿同信号才生成 Suggestion 的闸门已测。 |
| 20 | 未批准不改长期 Persona | CONTROLLED_VERIFIED | 接受前后版本边界已测。 |
| 21 | GPU / 昂贵任务需批准 | CONTROLLED_VERIFIED | GPU 自动预算 ¥0，图片请求先 `WAITING_APPROVAL`。 |
| 22 | 高风险代码不因高分直接执行 | CONTROLLED_VERIFIED | Security Policy 高于评分，L2 三道闸门测试通过。 |
| 23 | 每日 AI 成本硬上限 | CONTROLLED_VERIFIED | 请求前预留、超限等待批准、异常保守记账已测。 |
| 24 | 重启后关键 Job 状态不丢失 | CONTROLLED_VERIFIED | DB Job、lease 恢复、Scheduler 游标、错过周期单次补跑、心跳接管和优雅停止测试通过；Jobs API 读取同时绑定配置 owner。 |
| 25 | 重复请求不重复高额付费 | CONTROLLED_VERIFIED | request/dedupe 唯一约束、原子领取与图片未知提交边界已测；跨 owner 幂等冲突不会返回既有任务。 |
| 26 | 核心页面遵守 DESIGN.md | CONTROLLED_VERIFIED | 列表只保留判断字段，详情进 Drawer；空状态区分真实原因；归档低频信息只进 Settings；已忽略/拒绝项目不进入 Dashboard 今日重点；前端 Lint/生产构建已通过。 |

## 当前结论

实现层面的主闭环已经建立，Phase 12 补上了无人值守入口和三来源统一采集，Phase 17/18 补上图片永久归档合同，Phase 22/23 收紧数据边界，Phase 24 增加 DeepSeek 文本 Provider。当前后端自动测试为 152 项，SQLite 升降级、PostgreSQL 离线 DDL和前端生产构建已通过；这些是实现/受控证据，不是外部生产验收。V0.1 仍不能宣布最终完成：真实 DeepSeek、Docker、连续运行、Telegram、RunningHub 和 S3/R2 都依赖用户授权或基础设施。下一步应在用户填入 Key 后进行小额真实调用，再推进对象存储安全读取合同。
