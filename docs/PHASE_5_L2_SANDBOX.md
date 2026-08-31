# Phase 5 — L2 Docker Sandbox、Evidence 与 Claim Verification

## 本阶段结论

L2 的代码路径、数据模型、安全闸门、最小权限 Docker 参数、证据持久化和 Claim 边界已经实现。

当前开发主机没有 Docker/Podman/Colima，因此**没有执行真实陌生项目，也不能把本阶段的受控替身测试称为 L2 实测**。真实 V0.1 验收项“至少一个安全小型开源项目完成 L2”仍待具备 Docker 的主机验证。

## 三道闸门

执行顺序固定为：

1. `Security Policy Check`：只接受成功、固定 commit 且结论为 `ELIGIBLE_FOR_L2` 的 L1。
2. `Cost Check`：普通 CPU 路径估算为 0；超过自动额度必须人工批准。GPU 自动预算仍为 0。
3. `Sandbox Policy`：只支持系统生成的命令、sha256 固定镜像、受支持语言和无外部依赖的小型项目。

项目评分只能影响排队优先度，不能修改上述结论。

## V0.1 自动 L2 范围

- Python：系统固定执行 `python -m unittest discover -s tests -v`。
- JavaScript / TypeScript：系统固定执行 `node --test`。
- 不读取或执行 README、package script、Makefile、Dockerfile 中的运行命令。
- 有依赖清单、外部依赖、未知语言或没有官方测试目录时，不自动运行。
- GitHub tree 必须完整；逐个按 blob SHA 取回普通文件，限制文件数与总字节数。
- symlink、submodule、特殊文件、路径穿越和大小超限直接拒绝。

这种范围刻意较窄：当前 Docker CLI 本身不能提供依赖下载域名白名单。为了不把普通 bridge 网络冒充“受控网络”，V0.1 自动 L2 运行阶段使用 `--network none`，不自动安装外部依赖。

## Docker 最小权限合同

系统生成的容器参数包括：

- `--network none`
- `--read-only`
- `--user 65532:65532`
- `--cap-drop ALL`
- `--security-opt no-new-privileges=true`
- CPU、RAM、PID 和超时硬限制
- 只提供受限 `/tmp` tmpfs
- 不挂载宿主目录、Docker Socket、SSH、Cookie、Token 或数据库
- 执行后强制删除容器和临时镜像

Docker 官方说明 `--network none` 只保留 loopback；官方 CLI 文档也明确提示 privileged 容器不是安全沙箱，并提供只读、用户、资源和 `no-new-privileges` 等参数依据：

- [Docker none network driver](https://docs.docker.com/engine/network/drivers/none/)
- [docker container run reference](https://docs.docker.com/reference/cli/docker/container/run)
- [docker container stats reference](https://docs.docker.com/reference/cli/docker/container/stats/)

Docker 仍不是对内核漏洞的绝对隔离证明；本策略只是在当前 V0.1 范围内减少能力和暴露面。

## Evidence 与 Claim

新增：

- `test_evidence`：脱敏日志、资源采样、报告与未来截图索引。
- `claim_verifications`：`VERIFIED / PARTIALLY_VERIFIED / NOT_VERIFIED / FAILED / NOT_TESTED`。
- `test_runs.runtime_report`：结构化安装、构建、官方测试、Demo、资源、错误、警告、清理和结论。
- `test_runs.parent_test_run_id`：L2 回溯到实际放行它的 L1。

官方 Claim 从已保存的 `OFFICIAL_CLAIM` 证据提取。当前只运行官方 test suite，不会据此把“5 分钟部署”“性能提升”等不同 Claim 一起标为已验证；没有独立测量方法时固定为 `NOT_TESTED`。

## 配置与命令

默认关闭 L2。启用前必须预先拉取受信任基础镜像，并把完整 RepoDigest 写入环境变量，不能使用 `latest` 或浮动 tag。

```bash
TEST_SANDBOX_ENABLED=true
TEST_SANDBOX_PYTHON_IMAGE=python:3.12-slim@sha256:<64位完整摘要>
TEST_SANDBOX_NODE_IMAGE=node:22-slim@sha256:<64位完整摘要>
```

```bash
uv run --project backend python -m app.cli test-lab-queue-l2 --l1-test-run-id <l1_run_id>
uv run --project backend python -m app.cli test-lab-process-l2 --limit 3
```

Web API：

- `POST /api/v1/test-lab/{l1_test_run_id}/l2-verification`
- `GET /api/v1/test-lab/{test_run_id}` 返回 runtime evidence 与 Claim 状态。

## 已验证与未验证

已验证：

- 74 项后端自动测试通过。
- 前端 Lint 与生产构建通过。
- SQLite 从 base 升到 head 再回退成功。
- PostgreSQL 方言离线 DDL 编译成功。
- 受控替身覆盖三道闸门、固定镜像、无宿主挂载、无网络、资源参数、source 路径/大小/symlink 拒绝、日志脱敏、Evidence 和 Claim `NOT_TESTED` 边界。

未验证：

- 当前主机没有 Docker，所以没有真实容器、真实资源采样或真实开源项目 L2 结果。
- 尚未启用带 Playwright 的浏览器 Demo profile，因此没有真实 L2 截图。
- 有外部依赖的项目尚无域名级 egress allowlist，不自动安装。
- L3 的 GPU、付费 API、真实账号或私人凭据仍必须人工批准，当前不执行。
