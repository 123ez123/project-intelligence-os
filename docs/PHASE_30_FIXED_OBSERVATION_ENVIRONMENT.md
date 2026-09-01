# Phase 30 固定观察环境

## 目的与边界

本环境用于取得 7 天的真实、可追溯 Discovery Scheduler 运行证据。它只运行 GitHub、Hacker News（HN）和 Reddit Discovery；不启动前端/API 服务，因此没有监听端口，也不会把本机服务暴露到局域网或公网。

以下内容是已经执行并可由本机命令查证的事实；“观察完成”必须等结束时间到达后再根据数据库心跳、任务和日志确认，不能提前声称完成。

| 项目 | 固定值 |
| --- | --- |
| 固定 commit | `5c863eac3c652284a3303b67319122a70915fa69` |
| Worktree | `/Users/ez/codex/自动采集agent-phase30-observation`（detached HEAD，已 `git worktree lock`） |
| PostgreSQL 数据库 | `project_intelligence_phase30_observation` |
| 数据库 owner | `project_intelligence_test` |
| LaunchAgent label | `com.projectintelligence.phase30.discovery` |
| LaunchAgent 文件 | `/Users/ez/Library/LaunchAgents/com.projectintelligence.phase30.discovery.plist` |
| 运行脚本 | `/Users/ez/Library/Application Support/Project Intelligence OS/phase30/phase30-observation.sh`（位于 Worktree 外，不进入 Git） |
| 标准输出日志 | `/Users/ez/Library/Application Support/Project Intelligence OS/phase30/logs/scheduler.stdout.log`（位于 Worktree 外，不进入 Git） |
| 标准错误日志 | `/Users/ez/Library/Application Support/Project Intelligence OS/phase30/logs/scheduler.stderr.log`（位于 Worktree 外，不进入 Git） |
| 端口 | 无。该环境只运行 Scheduler，不启动 HTTP 服务。 |
| 观察开始 | `2026-09-02 00:12:47 CST` |
| 计划结束 | `2026-09-09 00:12:47 CST` |

## 隔离与禁止项

- Worktree 固定在 detached commit，不跟踪分支；运行脚本不含 `git pull`、`git fetch` 或任何从 `main` 更新代码的命令。
- 数据库名称独立，不读取或写入 Phase 28/29 的测试库。
- LaunchAgent 使用独立 label、脚本和日志目录；后续其他 Worktree 的代码变更不会改变已运行进程所使用的固定文件。
- 环境变量将 `LLM_CHEAP_PROVIDER`、`LLM_REASONING_PROVIDER`、`LLM_WRITING_PROVIDER` 和 `RUNNINGHUB_API_KEY` 置空，并将 `TEST_SANDBOX_ENABLED=false`。Scheduler 本身仅建立/执行 Discovery Job。
- 仅从 Git 忽略的本机 `.env` 读取必要 Discovery 凭据；该文件权限为 owner-only。报告、日志、Git 和公开 API 均不记录 Token 值。
- Reddit OAuth 未配置时，任务应以 `REDDIT_CONFIGURATION_REQUIRED` 失败，不绕过配置，不改用未知来源或匿名安装。

## 启动时的真实基线

Scheduler 在 `2026-09-02 00:14:52 CST` 写入单实例运行记录，并建立三条每日任务：`discovery-github`、`discovery-hacker-news`、`discovery-reddit`，下一次执行时间均为 `2026-09-03 00:14:52 CST` 左右。

首轮补跑结果：GitHub `SUCCEEDED`（持久化 30 条）、HN `SUCCEEDED`（持久化 3 条，过滤 27 条）、Reddit `FAILED`，错误码为 `REDDIT_CONFIGURATION_REQUIRED`。当时 `provider_usage` 为 0 行；这证明首轮没有产生 DeepSeek 或 RunningHub Provider 用量，但不代表后续 7 天已经完成。

## 日常状态检查（只读）

```zsh
launchctl print "gui/$(id -u)/com.projectintelligence.phase30.discovery"

psql -d project_intelligence_phase30_observation -P pager=off -c \
  "SELECT instance_id, started_at, last_heartbeat_at, stopped_at, last_summary FROM scheduler_runtimes;"

psql -d project_intelligence_phase30_observation -P pager=off -c \
  "SELECT task_key, source, enabled, last_enqueued_at, next_run_at, last_error FROM scheduled_tasks ORDER BY task_key;"

psql -d project_intelligence_phase30_observation -P pager=off -c \
  "SELECT job_type, status, count(*) FROM system_jobs GROUP BY job_type, status ORDER BY job_type, status;"

psql -d project_intelligence_phase30_observation -P pager=off -c \
  "SELECT provider, model, count(*) FROM provider_usage GROUP BY provider, model ORDER BY provider, model;"

tail -n 100 "/Users/ez/Library/Application Support/Project Intelligence OS/phase30/logs/scheduler.stderr.log"
```

`provider_usage` 非 0 或出现非 `DISCOVERY` 的 `system_jobs`，都应视为边界异常并立即停止观察。

## 安全停止

以下命令只停止本 Phase 30 Agent，不删除数据库、日志或 Worktree，便于保留证据：

```zsh
launchctl bootout "gui/$(id -u)/com.projectintelligence.phase30.discovery"
```

停止后，用上面的 `scheduler_runtimes` 查询确认 `stopped_at` 已写入，再归档证据。不要使用 `git worktree remove`、`DROP DATABASE` 或递归删除日志目录。

## 完成判定

结束时间到达后，确认 Agent 已自行退出、`stopped_at` 已保存、7 天内的三源 Job 状态可追溯、没有非 Discovery Job/Provider 用量，并明确报告 Reddit 未配置造成的真实失败。只有满足这些证据，才能把 Phase 30 的连续运行部分标为真实完成。
