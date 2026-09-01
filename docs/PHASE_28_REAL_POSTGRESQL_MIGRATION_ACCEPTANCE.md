# Phase 28 真实 PostgreSQL 迁移验收报告

执行日期：2026-09-01

## 1. 授权与数据边界

- 开始时只读检查本机 PostgreSQL，确认服务版本为 `16.15 (Homebrew)`，只监听 `localhost:5432`。
- 现有 `pupubox` 数据库由 `pupu` 拥有，与本项目无关；本阶段没有连入、修改、备份、删除或覆盖它。
- 用户明确授权后，创建一个受限测试角色 `project_intelligence_test`：可登录，但不是超级用户，不能建库、建角色或做复制。
- 本机 PostgreSQL 当前仅对 localhost 使用 `trust` 认证，所以本次没有创建、保存或输出数据库密码。这是现有本机配置，不等于可用于生产的认证策略。
- 正向验收库 `project_intelligence_migration_test` 与降级库 `project_intelligence_downgrade_test` 完全分离。两库都只保存明确标记的合成测试数据。
- Phase 26/27 SQLite 文件没有导入 PostgreSQL，也没有被改写；SQLite 试航数据和 PostgreSQL 验收数据保持严格分离。

## 2. 正向迁移结果

- Alembic 迁移链为 13 个线性 revision，从 `20260831_0001` 到 `20260901_0013`。
- `project_intelligence_migration_test` 以 `project_intelligence_test` 身份从 base 完整升级到 `20260901_0013 (head)`。
- PostgreSQL 确认使用事务型 DDL。升级后共有 31 张 public 表、119 条约束和 96 个索引。
- 31 张表全部由受限角色 `project_intelligence_test` 拥有；无效索引为 0，未验证约束为 0。
- 关键约束已在真实 PostgreSQL 中回验：Project owner + canonical URL、Source owner + 来源 ID、Job request/dedupe key、Content Version 版本号/幂等键、Generated Asset owner + request、Scheduler owner + task key、Scheduler runtime owner 和最小 300 秒间隔。
- 数据库实际拒绝了无效 owner 外键、同 owner 重复 canonical URL 和 `299` 秒的调度间隔。

## 3. 真实 PostgreSQL 暴露的 Schema 漂移

首次执行 `alembic check` 时发现：

- `20260901_0011` 迁移已在 `scheduled_tasks` 上创建 `ck_scheduled_tasks_interval`；
- SQLAlchemy `ScheduledTask` 模型却没有声明同一条约束；
- Alembic 因此误以为数据库多了一条应删除的约束。

修复方式是把现有安全约束补回 ORM metadata，而不是删除数据库约束。同时增加回归测试防止再次漂移。修复后 `alembic check` 返回 `No new upgrade operations detected`。

## 4. 存量数据升级和降级验证

降级测试只在 `project_intelligence_downgrade_test` 执行：

1. 从 base 升级到 `20260831_0008`。
2. 写入一条合成的旧 `READY` 草稿，原稿和返修稿不同。
3. 升级到 head 后，`0009` 正确回填 `AI_ORIGINAL v1 + AI_REVISED v2`，`current / quality / ready` 三个游标都绑定 v2。
4. 从 head 完整降级到 base；降级后业务表为 0，只保留空的 `alembic_version` 管理表。
5. 再从 base 升级到 head，恢复 31 张表，无效索引为 0，`alembic check` 通过。

正向验收库没有执行降级，因此其已确认数据没有被破坏。

## 5. owner 隔离与最小业务闭环

在正向验收库中创建两个合成 owner，并使用真实 FastAPI / SQLAlchemy / PostgreSQL 路径执行：

- owner A 的 GitHub + Hacker News 合成 Candidate 按 canonical URL 合并为 1 个 Project / 2 个 Source。
- owner B 使用相同 canonical URL 仍建立自己的 Project，证明项目唯一性按 owner 分区。
- owner A 的重复 Job 请求复用原 Job，没有重复创建。
- `/ready` 返回 200；Project 收藏后状态为 `SAVED`，Dashboard 看到当日 2 条 Candidate 和 1 个已完成 Job。
- owner A 请求 owner B 的 Project 和 Job 均返回 404，不泄露对方对象。
- 验收结束时正向库保留 2 个 owner、2 个 Project、3 个 Source 和 2 个 Job，均为可识别的 Phase 28 合成数据。

本阶段验证的是应用查询和 API 层的 owner 隔离。当前没有 PostgreSQL Row-Level Security，也没有宣称已完成公开多租户安全架构。

## 6. 工程验证

- 后端全量测试：`166 passed`。
- 前端 Lint：通过。
- 前端 Vinext 生产构建：通过。
- 真实 PostgreSQL `alembic check`：正向库和重升级后的降级库均通过。
- `.env` / `.dev.vars`、SQLite 库、生成图片、`.wrangler` 和 `node_modules` 都在 Git 忽略边界内。
- 没有输出、新建或提交任何 Secret。

## 7. 结论与未验证边界

本阶段已证明：当前 13 个 Alembic revision 可在真实 PostgreSQL 16.15 中正向升级、带存量草稿回填、完整降级并重新升级；主要表、约束、索引、幂等和应用层 owner 隔离可在真实 PostgreSQL 上工作。

仍未验证：

- 这是本机独立测试库，不是生产或 Supabase 部署验收。
- 没有导入 Phase 27 SQLite 真实试航数据，也没有执行 SQLite 到 PostgreSQL 数据搬迁。
- 没有验证 PostgreSQL 备份、恢复、故障切换、并发压力、网络 TLS、生产密码或最小权限 `pg_hba.conf`。
- 没有执行 Docker L2、L3、Reddit OAuth、Telegram、S3/R2、自动发布或 3–7 天 Scheduler 连续运行。
