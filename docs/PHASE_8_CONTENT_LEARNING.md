# Phase 8 — Content Version / Diff / Persona Learning

Phase 8 把“用户改了什么”变成可追踪的真实证据，但不会因一次修改就擅自改写长期 Persona。

## 已实现闭环

```text
AI 原稿 / AI 返修稿
        ↓ 追加为不可变 ContentVersion
用户修改当前草稿
        ↓
新 USER_EDIT 版本 + 结构化 Diff + LearningEvent
        ↓
Recent Taste（30 天到期标记，最近 20 条）
        ↓
至少两个不同草稿出现同一白名单信号
        ↓
PENDING Persona Suggestion
        ↓ 只有用户接受
长期 Voice / Persona 更新
```

### 1. 不覆盖的内容版本

- `content_versions` 保存 `AI_ORIGINAL / AI_REVISED / USER_EDIT` 三种版本。
- 每个版本有单调递增的 `version_number`、父版本、内容哈希和幂等键。
- `content_drafts.title/body` 是便于列表查询的当前投影；历史真相以追加式 `ContentVersion` 为准。
- Phase 7 已有草稿在真实执行迁移时回填 AI 基线；离线 PostgreSQL DDL 只编译结构，不伪装执行过数据回填。

### 2. 结构化 Diff 与 Learning Event

- `persona_learning_events` 固定关联修改前、修改后两个内容版本。
- Diff v1 保存前后哈希、改动字段、标题字符级操作、正文行级操作和事实边界风险。完整内容仍保留在前后版本中。
- 学习信号只从可确定的文本变化产生，当前白名单包括：精简标题、精简正文、减少机械转折、删除已知套话。系统不会把语义猜测写成用户事实。
- `edit_request_id` 防止重复请求创建重复版本或重复 Learning Event。
- `base_version_number` 和条件更新共同拦截过期编辑，避免两个页面相互覆盖。

### 3. Recent Taste 与长期学习闸门

- 每次真实用户修改只追加到 `Recent Taste`，当前保留最近 20 条并写入 30 天到期时间。
- 一次修改不改 `Long-Term Persona`，也不直接改 `Style Memory`。
- 只有同一白名单信号在至少两个不同草稿的 Learning Event 中重复出现，系统才创建 `PENDING` Suggestion。同一草稿多次编辑不会伪造独立证据。
- 已存在同一目标的待确认 Suggestion 时会复用，不制造重复审批项。
- Suggestion 接受前不会改长期规则；接受后仍沿用 Phase 6 的人工确认事务。

### 4. Review / Ready / Published 边界

- AI 质量检查和 `READY` 都绑定到具体版本号，不会把旧版本的通过结论偷渡给新版本。
- 用户修改一份 `READY` 草稿后，状态回到 `DRAFT`，并清除 `ready_version_number`。
- 标记 Ready 需携带当前版本号，同时再检查事实边界。L1/C 草稿中用户写入“我亲测”类措辞可先保存，但不能进入 Ready。
- `PUBLISHED` 内容不允许直接改写，必须新建草稿。当前仍没有发布端点、发布 Provider 或自动发布行为。

## API 与界面

- `PATCH /api/v1/content/drafts/{draft_id}`：以幂等请求保存一个用户版本、Diff 和 Learning Event。
- `GET /api/v1/content/drafts/{draft_id}`：返回当前投影、版本历史和该草稿的 Learning Event。
- `PATCH /api/v1/content/drafts/{draft_id}/ready`：将 Ready 决定绑到用户看到的版本。
- Content Drawer 将“修改草稿”作为当前上下文中的主动作，版本历史和修改记录默认折叠。
- Persona 首层仍突出待确认 Suggestion；近期修改收在折叠区域，避免把学习内部细节暴露为按钮墙。

## 数据库变更

Alembic `20260831_0009_content_learning` 新增：

- `content_versions`
- `persona_learning_events`
- `content_drafts.current_version_number`
- `content_drafts.quality_checked_version_number`
- `content_drafts.ready_version_number`

## 验证状态

- 后端 `87 passed`，覆盖 AI 基线版本、幂等用户编辑、无变化 / 过期写入、事实边界、两个不同草稿建议闸门和接受前不改长期规则。
- 前端 Lint 和生产构建通过。
- SQLite fresh upgrade / downgrade 通过。
- SQLite 从 `0008` 带现有 `READY` 草稿升级到 `0009` 的真实回填通过：生成 `AI_ORIGINAL + AI_REVISED`，`current / quality / ready` 都绑定 v2。
- PostgreSQL 方言离线 DDL 编译通过，共 646 行。这不等于在真实 PostgreSQL 实例上执行迁移。

## 事实边界

- 当前没有用户真实内容编辑；自动测试只使用受控样例验证合同。
- 因此 Recent Taste 和自动 Suggestion 的持久化路径已实现，但不宣称系统已经学会了用户的真实偏好。
- 当前信号是可解释、版本化的确定性规则，不是被数据证明为最优的个人化算法。
- Phase 9 RunningHub ImageProvider、生图资产、发布 Provider 和自动发布均未在本阶段实现。
