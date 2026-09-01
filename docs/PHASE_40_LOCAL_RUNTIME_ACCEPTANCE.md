# Phase 40 本机运行器验收

日期：2026-09-02

## 结论

Phase 40 已实现并真实验收 `local-stack start|status|doctor|stop`。它只管理当前 Worktree 启动的本机 Web/API，不管理 Scheduler，也不会停止身份无法确认的进程。

## 已验证

- 使用独立数据库 `project_intelligence_phase40_local_runtime`，迁移到 `20260902_0014`。
- API 仅监听本机回环端口 8040，`/health` 返回 200。
- Web 仅监听本机回环端口 3040，首页返回 200。
- `status` 能识别受管状态；`doctor` 只输出布尔结论，不输出数据库 URL、Secret、PID、marker 或本机路径。
- `doctor` 的数据库连接、自检 Schema、API、Web、Docker 与 Phase 30 只读状态均通过。
- `stop` 按 Web → API 顺序停止，并校验 PID、wrapper 类型、marker 与 Worktree 摘要。
- 停止后 8040/3040 无监听、无受管子进程、无状态文件残留。
- API 健康失败和 Web 启动失败均不会写入成功状态；陈旧状态或 PID 复用会拒绝停止，不会误杀未知进程。
- Phase 30 LaunchAgent、数据库、日志、Worktree 和运行进程未被修改或停止。

## 实测发现并修复

首次真实启动时，vinext 在 M1 macOS 上首次预热时间超过原等待窗口，且实际监听 IPv6 loopback。运行器因此诚实失败并完成回滚。修复后健康检查同时支持 IPv4/IPv6 回环，并为 Web 保留受限的预热时间。

数据库自检原先没有把 `DATABASE_URL` 指向的数据库传给 `psql`。现已解析为仅供子进程使用的 `PG*` 环境变量，避免把可能含密码的 URL 放进命令行参数。

## 自动验证

- 后端：`180 passed`
- Phase 40 定向测试：`10 passed`
- 前端 Lint：通过
- 前端生产构建：通过
- `git diff --check`：通过
- 仓库 Secret 模式扫描：未发现真实 Token

## 边界

- 本阶段没有调用 DeepSeek、RunningHub 或其他付费 Provider。
- 本阶段没有自动发布内容。
- 本阶段没有把本地运行器安装为开机常驻服务；是否常驻应由后续明确需求决定。
