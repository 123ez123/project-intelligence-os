# Phase 27 真实端到端闭环试运行记录

日期：2026-09-01

## 1. 授权与安全边界

- 用户授权本次真实 API 总费用不超过人民币 `¥10`。
- 仅确认 DeepSeek 和 RunningHub Key 已配置，未输出 Key；`.env` 被 Git 忽略。
- RunningHub 使用海外版 `https://www.runninghub.ai`、`gpt-image-2.0-low-price`、请求 `2k / 16:9`，只允许一次提交。
- 本机无 Docker/Podman，PostgreSQL 业务库不可用；因此本次只用 GitHub REST 做 L1 静态读取，并使用 Git 忽略的独立 SQLite 试航库。
- GitHub Token 未配置，使用官方未授权公开额度；未遭遇限流，没有绕过限制。
- 未 clone、安装、构建或运行外部仓库代码，未执行 L2/L3，未发布任何内容。

## 2. 真实采集与跨来源去重

### Hacker News

- 来源：Hacker News 官方 Firebase v0 `showstories`。
- 真实读取 40 条；程序规则过滤 34 条，保留 6 条。
- 保留项中包含 [SlideOps 的 Show HN 讨论](https://news.ycombinator.com/item?id=49508735)，采集时记录为 21 分、5 条评论。

### GitHub

- 为节省未授权额度，根据 HN 真实候选执行小范围查询：`slideops in:name fork:false archived:false`，最多取 5 条。
- 官方 API 返回 5 条，3 条被规则过滤，2 条入库；查询后搜索额度剩余值为 9。
- `glukicov/slideops` 命中已有 HN Project：未重复创建 Project，新增 GitHub Source，实际 `deduplicated_count=1`。

### 选择结果

本次只选择 [glukicov/slideops](https://github.com/glukicov/slideops)，依据是：

1. 它是本批唯一同时保存 `HACKER_NEWS + GITHUB` 两个来源的项目，跨源证据最完整。
2. GitHub 官方元数据包含 MIT 许可证、主题标签、34 stars、3 forks 和最新 `v1.1.1` Release；不是只有社区文案。
3. 主题涉及 Agent Skills、开发工具、文档和演示文稿，与 Discovery Profile 的 Agent/工作流方向有交集。

## 3. DeepSeek 真实调用

DeepSeek 每个请求都使用严格 JSON Schema、`max_retries=0` 和结构化任务的 `reasoning_effort=none`。价格是根据本地已配置模型费率与供应商返回 Token 计算的可确认估算；Provider 未返回实扣金额，不冒充账单实扣。

| 环节 | 调用 | 输入 Token | 输出 Token | 可确认估算费用 |
|---|---:|---:|---:|---:|
| 初筛 | 1 | 2,067 | 129 | ¥0.0074 |
| 深度研究 | 1 | 6,586 | 1,830 | ¥0.0362 |
| 内容生成 | 1 | 4,257 | 1,840 | ¥0.0293 |
| 首次事实 / AI 味检查 | 1 | 5,991 | 692 | ¥0.0242 |
| 唯一一次自动返修 | 1 | 6,578 | 1,851 | ¥0.0364 |
| 最终事实 / AI 味复检 | 1 | 6,002 | 32 | ¥0.0183 |
| **合计** | **6** | **31,481** | **6,374** | **¥0.1518** |

关键结果：

- 初筛成功，决策为 `WATCH`，个人相关度 75；理由是与 Agent/开发工具有关，但不是 AI 视频/3D 核心方向。
- 深度研究成功，保存 11 条证据：9 条官方声明和 2 条明确的系统推断。
- 小红书草稿经过生成、独立质量门、一次返修和最终复检；最终为 `DRAFT / PASSED`，引用 12 个证据键。

## 4. L1 静态核验，不是 L2

- 真实读取固定 commit `a6951fb51fa2a86fdd60ff8dde38a44ef204ee1b`。
- 报告固定为 `L1 / C / L1_STATIC_ONLY`；`build_result=NOT_RUN`、`official_test_result=NOT_RUN`。
- 未 clone 仓库，未安装依赖，未运行官方测试或 Demo。
- 静态规则在 GitHub Actions 文件中命中 `ELEVATED_PRIVILEGE` 和 `PRIVATE_CREDENTIAL_REQUIRED`，因此结论为 `APPROVAL_REQUIRED`、启发式安全分 60。这是静态风险信号，不是漏洞证明或安全认证。

## 5. RunningHub 与本地归档

- 提交调用：1 次；返回明确 task ID，未出现 `SUBMIT_UNKNOWN`，没有重复提交。
- 模型：`gpt-image-2.0-low-price`；请求：`2k / 16:9`。
- 实际文件：PNG，`2048 × 1152`，2,362,283 字节。本次实际像素符合 2K/16:9，但单个样本不证明低价渠道长期保证 2K。
- 供应商返回实际费用：`¥0.0150`。
- 真实结果域名：`rh-hk-images-1252422369.cos.ap-hongkong.myqcloud.com`；已作为裸域名精确加入 Git 忽略的本机白名单，不使用通配符。
- 图片已写入 Git 忽略的本地目录，数据库仅保存 `local://` 逻辑路径；文件 SHA-256、MIME 和大小回验通过。

## 6. Review Inbox 与 Dashboard

- 草稿状态保持 `DRAFT`，质量状态为 `PASSED`，发布 Job 数量为 0。
- Dashboard 真实显示 `glukicov/slideops` 为第 1 优先项目、相关度 75、待审核内容 1 和 AI 成本 `¥0.17`。
- Content 页明确显示“只进审核箱”和“不会自动发布”，并标记 `L1 / C`。
- 页面中图片只使用同源 `/api/backend/api/v1/assets/{asset_id}/content` 预览；浏览器直接打开该受保护端点时识别为 `2048×1152`，没有暴露供应商临时 URL 或绝对磁盘路径。

## 7. 费用和闭环结论

- DeepSeek：6 次，可确认估算 `¥0.1518`。
- RunningHub：1 次生图提交，供应商返回实际费用 `¥0.0150`。
- 本次可确认合计：`¥0.1668`，低于 `¥10`上限。

本次在“真实 GitHub/HN 采集 → 跨源去重 → 单项目选择 → DeepSeek 初筛/研究 → L1 静态核验 → 带证据草稿 → 事实/AI 味质量门 → 单张配图 → 本地安全预览 → 人工审核箱 → Dashboard”上成功闭环。

仍未验证：真实 PostgreSQL、Docker L2、L3、Reddit OAuth、Telegram、S3/R2、自动发布、3–7 天连续运行、用户真实编辑和 Persona 学习。

## 8. 下一阶段建议

最值得先做的不是增加更多 Provider，而是补真实基础设施证据：

1. 优先恢复真实 PostgreSQL 业务库，在同一 owner 边界下重放这条闭环。
2. 在 Docker/Podman 可用后，选择安全小项目补一个受控 L2；本次 `slideops` 的 L1 结论为 `APPROVAL_REQUIRED`，不应自动升级。
3. 再做 3–7 天 Scheduler 连续运行，验证额度、积压、重启和不重复付费。
