# Phase 10 — 完整闭环回归

Phase 10 用受控替身把 Discovery → Research → Test → Save → Content → Review 串起来，检查跨模块身份、版本和人工批准边界。它是回归验收，不是对真实外部服务可用性的宣称。

## 本阶段已验证

- Discovery Candidate、Metric Snapshot、ResearchReport、TestRun、ContentVersion 和 GeneratedAsset 始终指向同一 Project；图片资产绑定具体内容版本。
- 内容版本更新后，旧版本图片申请被拒绝，已批准的旧版本也不能触发付费 Provider。
- RunningHub 提交结果不明时只进入 `SUBMIT_UNKNOWN`，不自动重试，不释放预算预留，也不伪造 ProviderUsage。
- 供应商返回 task ID 但未知状态、轮询短暂失败、取消与完成并发时，状态不会被旧 Worker 覆盖；连续 Provider 错误达到上限才失败收敛。
- Worker 重启留下的 `SUBMITTING` 任务会收敛到人工核对状态，不会再次提交 GPU 任务。
- 旧内容版本的排队任务会失败收敛；人工核对端点可以补录远端 task ID、结果 URL、实际成本并恢复轮询或结算。
- 前端主列表只显示判断所需信息，详细研究、证据和图片候选进入 Drawer / 折叠区域；没有新增自动发布入口。

## 验收证据

- 后端自动测试：103 项通过（包含 Phase 10 跨模块回归、成本 0 边界和人工核对）。
- 前端 `npm run lint` 和 `npm run build` 通过。
- SQLite fresh upgrade/downgrade、PostgreSQL 离线 DDL、Python 编译、Secret 扫描和 `git diff --check` 通过。

## 仍未验证

- 没有真实 GitHub / LLM / RunningHub GPU 或对象存储调用；所有外部 Provider 仍使用受控替身或只读合同测试。
- 没有真实 PostgreSQL 实例、真实 Docker L2、真实用户编辑样本或自动 Scheduler 长时间运行。
- `READY` 仍只是人工审核完成，不代表已发布；系统没有自动发布能力。
