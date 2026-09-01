# Phase 29 — 真实 Docker L2 受控执行验收记录

执行日期：2026-09-01。

## 已查证事实

- 开始时只读检查确认 Docker Client/Server 均为 `29.7.2`，Daemon 可响应；没有安装或修改 Docker。
- 本机原先没有可用基础镜像。只读取 Docker Hub 官方 `python:3.12-slim` 清单后，预拉取固定 digest `sha256:e5c9fa26ffb76e11e0f054f30dc2523a2f9693f0c36c0cf1e39b27e152d899fc`；没有使用 `latest`。
- 为避免改动 Phase 28 的 owner 样本，在 `project_intelligence_migration_test` 这个专用 PostgreSQL 验收库中创建了明确标记的 Phase 29 owner。该库当时已是 revision `20260901_0013`。
- 只选择一个公开、小型、无依赖清单的 Python 项目 `anacamilly/UnittestPython`。L1 真实固定 commit 为 `7fe1ab9ee70a8588fe6cdc48d09f2ca71036f31d`，结论 `ELIGIBLE_FOR_L2`、安全分 100、`manifest_paths=[]`、`declared_count=0`，并发现 `tests/`。L1 没有执行代码。
- L2 队列使用项目既有 Security → Cost → Sandbox 顺序：成本为 ¥0，启用的 sandbox 配置为固定镜像、`0.5` CPU、`128 MiB` 内存、`32` PID、`30` 秒和 `8 KiB` 保留日志；运行命令仍由系统固定为 `python -m unittest discover -s tests -v`。

## 首次阻塞与后续真实容器执行

首次两条明确记录的 L2 Job 都在 GitHub 固定 commit 的逐 blob 物化阶段失败，尚未创建容器：

1. 初始 L2 Job：`bebda11c-e5d2-458c-8534-6675cb59c436`。
2. 在只读确认额度后进行的一次人工验收重试：`09f7aa52-cff4-4a7f-842c-9c03058a5233`。

两次错误均为 GitHub `core` API 公开额度耗尽。随后直接读取同一 tree endpoint 得到 `403`、`x-ratelimit-remaining: 0`，重置时间 `2026-09-02 00:12:15 CST`。系统没有 clone、下载仓库压缩包、改用宿主执行、使用未知安装脚本或自动重试绕过限制。失败记录保留在 PostgreSQL；`docker ps -a --filter name=^/pios-l2-` 没有残留容器。

## 本次代码收紧

`DockerSandboxRunner` 现在在等待超时时显式 `docker stop --time 0`，再收集日志和 finally 清理，不再只依赖最终 `rm --force`。创建容器时增加 Docker `local` 日志驱动、单文件和与配置相匹配的最大保留大小，避免只在 Python 读取后才截断日志。仍保持：无宿主挂载、无 Docker Socket、`--network none`、只读根文件系统、非 root、全部 capability 丢弃、`no-new-privileges`、CPU/内存/PID/tmpfs 限制和系统白名单命令。

## 验收状态

| 项目 | 状态 | 证据边界 |
| --- | --- | --- |
| Security / Cost / Sandbox 拒绝路径 | CONTROLLED_VERIFIED | 自动测试覆盖；本次真实 L1 也实际通过 Security 门。 |
| 固定 digest、最小权限和资源参数 | CONTROLLED_VERIFIED | 固定镜像已真实预加载；参数由自动测试覆盖。尚无实际容器 inspect 证据。 |
| 合法真实项目在断网容器执行 | NOT_VERIFIED | GitHub 限流在容器创建前阻断。 |
| 超时、内存、进程、输出、宿主敏感路径、公网阻断 | CONTROLLED_VERIFIED | 代码/自动测试和 Docker 参数合同已覆盖；尚无真实容器试验。 |
| L2 运行日志、证据、Claim 保存 PostgreSQL | NOT_VERIFIED | L1 与失败 L2 Job 已真实写入 PostgreSQL；L2 runtime evidence 需成功容器执行。 |
| Dashboard / Test Lab 不误报通过 | CONTROLLED_VERIFIED | 两条 L2 均为 `FAILED`，没有成功运行结论或 Claim。真实 UI 回验待成功 L2 后一并执行。 |

## 明确未做

没有执行 L3、恶意代码、敏感测试、Docker privileged、Docker Socket、宿主网络、宿主敏感目录挂载、外部依赖安装、未知安装脚本、DeepSeek/RunningHub 付费调用或自动发布。

用户随后配置 GitHub 只读 Token。系统只确认 Token 存在，不读取或输出其值。受控物化随即通过；第一次真实容器启动暴露 Docker `local` 日志驱动的配置兼容问题：`max-file=1` 必须显式设置 `compress=false`。修复后用相同固定镜像、最小权限参数和系统 Python 命令做诊断启动成功，并立即清理。

第三条人工验收重试 Job `3ac69bb1-a077-42e6-a7a9-306f102b950c` 随后完成真实 L2。它物化了同一固定 commit 的 30 个文件（52,965 字节），在无网络、只读、非 root、0.5 CPU、128 MiB、32 PID、30 秒限制的容器内运行系统固定命令。容器耗时 1.271 秒并被确认清理；PostgreSQL 保存 3 条 L2 Evidence（stdout、stderr、资源采样）。

该项目的官方测试退出码为 1，`official_test_result=FAILED`。这是真实测试结果，不是沙箱失败；系统 Job 只表示执行流程完成，Test Run 和 Dashboard/Test Lab 必须继续显示官方测试失败。没有 Research Claim，因此写入 0 条 Claim Verification，更没有把失败写成通过。

## 真实本机 UI 回验

- 使用 Codex 内置浏览器访问只监听本机的 `http://localhost:3019`；前端经本机 `127.0.0.1:8019` 代理读取同一 PostgreSQL Phase 29 owner 数据。
- Dashboard 不显示“测试通过”；Test Lab 首层明确显示 `L2 已执行 · 官方测试失败`、B 级、30 分。Drawer 显示 L2/B 级证据、官方测试 `FAILED`、耗时 `1.271s`、得分 30 与无网络/只读/非 root 的边界。
- 运行日志和 Claim 核对保持折叠，符合 **Complex system, simple surface**。公开 Test Lab API 和页面回验未发现 GitHub Token、`DATABASE_URL` 或绝对路径。
- 截图只作为本次本机验收会话证据，不纳入 Git。

结论：Phase 29 已完成“真实 Docker L2 受控执行、证据落 PostgreSQL、失败结果不伪装通过”的最小验收。首次 GitHub 限流与日志驱动配置失败记录仍保留，说明失败路径不会绕过安全边界。超时、内存、进程和超输出的 Docker 参数及拒绝路径已由受控测试验证；本轮为遵守“只选择一个真实项目”限制，没有额外运行刻意耗尽资源的项目代码，因此这些资源极限的真实触发仍需后续专门授权验收。
