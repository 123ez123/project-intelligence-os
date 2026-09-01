# Phase 31 — L2 资源证据强化

执行日期：2026-09-02

## 目标与隔离边界

本阶段补齐 Phase 29 尚未覆盖的一个事实缺口：原实现只会在 `docker wait` 返回后尝试一次 `docker stats`，无法把 Docker 实际配置、运行期观察值和退出原因放在同一份证据中。

- 开发只在 Worktree `自动采集agent-phase31-l2-resource-evidence` 与分支 `codex/phase31-l2-resource-evidence` 完成。
- 新建独立开发库 `project_intelligence_phase31_dev`，以当前本机用户 `ez` 运行 base → head 和 `alembic check`；得到 31 张表且无 Schema 漂移。
- 没有连接、读取或修改 Phase 30 的数据库、端口、日志、LaunchAgent 或运行目录。
- 没有调用 DeepSeek、RunningHub、Telegram、Reddit 或 GitHub；自动测试使用 Fake GitHub / Fake Sandbox Provider，不提交真实外部任务，也不发布内容。
- 不修改 Scheduler 的表、租约、心跳、CLI、端口或运行合同；不新增迁移、不执行 L3。

## 已实现的受控能力

1. Docker 容器启动后立即采样，并在 `docker wait` 等待期间按有界间隔继续采样；每项记录只含 Docker stats 字段和相对运行秒数。
2. 容器删除前读取 Docker `State` 和 `HostConfig`。报告只保存必要字段：OOM 标志、退出码存在性，以及 CPU、内存、PID、网络、只读根、capability 和 `no-new-privileges` 配置。
3. L2 Runtime Report 和 `runtime-resource-sample` Evidence 使用稳定 JSON：采样数、CPU/内存/PID 峰值、原始受控 samples、超时/OOM 观察和实际限制。Docker 输出为空或格式异常时保留 `null`，绝不伪造零资源使用。
4. 流程 Job 成功仍只表示 L2 执行流程完成；`official_test_result` 继续独立记录，失败不冒充通过，官方 Claim 继续为 `NOT_TESTED`。

## 验证结果

- 新增/调整 Test Lab 定向测试：9 passed。
- 后端全量：169 passed。
- `python3 -m compileall -q app tests`：通过。
- 独立 PostgreSQL 开发库：base → `20260901_0013`、`alembic check` 通过，31 张 public 表。

## 未验证边界

本机 Docker Daemon 可响应，但 Phase 29 使用的固定 `python:3.12-slim` digest 在本机不再预加载。为避免在未授权情况下拉取镜像或运行额外容器，本阶段没有进行真实 Docker 正常、超时、OOM、PID 或超输出触发试验。

因此，Phase 31 当前是 **CONTROLLED_VERIFIED**：采样、解析、降级、结构化保存和现有 L2 路径回归已由受控测试验证；“资源限制真实触发”仍是后续需要单独授权、固定镜像预加载和独立数据库的验收项。不得把本阶段写成真实 OOM/PID/超时已验证。
