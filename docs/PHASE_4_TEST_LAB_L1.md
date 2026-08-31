# Phase 4 — Test Lab L1 与 Security Policy

## 已实现

- 所有 GitHub 项目固定视为 `UNTRUSTED_CODE`。
- L1 只使用 GitHub REST API 读取固定 commit 的仓库树和有限文本，不 `clone`、安装、构建或运行项目代码。
- 保存结构化 `test_runs`、文件级 `test_artifacts` 和逐行 `security_findings`。
- 可信度固定为 C（代码 / 文档 / Issues 静态核验）；运行时字段明确保存 `NOT_RUN`，不能写成“实测”。
- 安全结论分为：`ELIGIBLE_FOR_L2`、`APPROVAL_REQUIRED`、`BLOCKED`、`INSUFFICIENT_EVIDENCE`。
- Telegram 的“测试第 N 个”和 Web Test Lab 都只创建幂等 L1 Job。
- Test Lab 首层只保留“选择项目 → 开始 L1 核验”一个主操作；完整风险与文件证据进入 Drawer，并按风险类型折叠。

## 只读采集边界

每次核验先读取默认分支当前 commit，再以该 commit 固定：

1. 递归仓库树，最多保存 250 个关键文件证据索引。
2. 最多读取 20 份关键文本；单文件最多 256 KB、保存给扫描器的文本最多 40,000 字符。
3. 优先读取 Docker / Compose、Workflow、Shell、依赖清单、README、License、测试和 Demo 入口。
4. `.env`、私钥后缀等可能敏感路径只记录路径，不读取内容。
5. GitHub 返回截断树或关键文本完全无法读取时，结论必须是 `INSUFFICIENT_EVIDENCE`，不能自动放行。

官方接口依据：

- [GitHub REST：Git Trees](https://docs.github.com/en/rest/git/trees)
- [GitHub REST：Repository Contents](https://docs.github.com/en/rest/repos/contents)

## Security Policy v1

直接阻止的静态信号包括：

- privileged Docker
- Docker Socket
- host network / pid / ipc
- 宿主根目录挂载
- 针对根目录的破坏性删除命令

需要人工批准的静态信号包括：

- sudo 或异常系统能力
- curl / wget 管道交给 Shell
- SSH / 浏览器 Cookie 等敏感用户路径
- 私人 Token、API Key、真实数据库配置
- CUDA / NVIDIA / GPU
- production 环境设置
- 可能敏感的证书 / 私钥文件路径

“可能敏感的文件路径”只是风险提示，不能仅凭扩展名断言仓库泄露了真实密钥。安全分按风险类型扣分，逐行证据仍完整保留。这个分数是 V0.1 可调策略，不是安全认证，也不能绕过 Security Policy。

## 运行命令

```bash
uv run --project backend python -m app.cli test-lab-queue-l1 --project-id <project_id>
uv run --project backend python -m app.cli test-lab-process-l1 --limit 10
```

API：

- `POST /api/v1/projects/{project_id}/l1-verification`
- `GET /api/v1/test-lab`
- `GET /api/v1/test-lab/{test_run_id}`

## 已验证事实

- 66 项后端自动测试通过，覆盖静态策略、凭据脱敏、GitHub commit/tree/content、L1 Worker、API 幂等、Telegram 入队和“不运行代码”边界。
- SQLite 从 base 升级到 `20260831_0005` 并完整回退通过；PostgreSQL 方言离线 DDL 编译通过。
- 前端 Lint、生产构建和本地浏览器主页面 / Drawer 交互通过；详情断网会收敛为页面内错误，不再抛出未处理异常。
- 2026-08-31 对公开仓库 `openai/openai-python` 的 commit `b19c2161b1eac80fbf1f6f67a64a50af99c53356` 完成真实只读 L1：2,054 个树条目、20 份关键文本、250 个文件证据索引、37 条逐行风险证据。
- 该样本命中私人 API Key 要求、sudo Workflow 和可能敏感的测试证书路径，因此结论为 `APPROVAL_REQUIRED`、安全分 40；这不是对项目整体安全性的定论。
- 真实报告保存 `code_executed=false`、`repository_cloned=false`、`build_result=NOT_RUN`；没有调用付费 API。

## 尚未实现

- Phase 4 不执行 L2，不产生安装日志、运行日志、截图、CPU/RAM/GPU 数据或 Claim Verification。
- 静态规则可能有误报或漏报，不能替代依赖漏洞扫描、人工代码审计或沙箱实测。
- Phase 5 必须再通过 Cost Check 和最小权限、限时、限资源、受控网络、无宿主凭据的 Docker Sandbox Policy，才能运行一个安全小型项目。
