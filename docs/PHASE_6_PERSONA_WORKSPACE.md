# Phase 6 — Persona Workspace

## 这一阶段解决什么

Persona 不再只是三份静态 Markdown。系统现在可以持久保存：

- Long-Term Persona：长期稳定，只能由用户批准后更新。
- Style Memory：缓慢学习；没有真实修改证据时保持空白。
- Recent Taste：近期偏好，可衰减；没有近期信号时保持空白。
- Voice Preferences：稳定表达偏好与禁用倾向。
- Content Rules：事实、证据和审核底线。
- Example Library：满意内容、最终修改版、表现良好内容、AI 原稿和反例。
- Persona Suggestions：带证据的待确认规则变化。

## 不会偷偷改变长期 Persona

系统没有“直接修改长期 Persona”的 API。长期规则变化必须依次经过：

1. 至少两条独立证据；
2. 形成 `PENDING` Suggestion；
3. 用户明确接受；
4. 在同一数据库事务中更新稳定规则和 Persona 版本。

拒绝建议不会改写稳定规则；已处理建议不能重复接受或拒绝。

## API

- `GET /api/v1/persona`：读取真实 Persona 工作区。
- `POST /api/v1/persona/initialize`：幂等写入已确认的基线，未知信息保持空白。
- `POST /api/v1/persona/examples`：保存真实内容样本。
- `POST /api/v1/persona/suggestions`：提交至少两条证据支持的建议。
- `PATCH /api/v1/persona/suggestions/{id}`：接受或拒绝建议。

## UI 原则

Persona 页面首屏只突出待确认建议和三层记忆状态。Voice、Content Rules、未知信息默认折叠；样本正文与建议证据进入 Drawer，遵守 **Complex system, simple surface**。

## 当前事实边界

- 当前基线来自用户已确认的 `PERSONA.md`、`VOICE.md` 和 `CONTENT_RULES.md`。
- 用户尚未提供真实历史内容样本，因此系统不会预填演示样本。
- Phase 6 已建立 Suggestions 的存储与人工审批合同，但从内容版本 Diff 自动发现模式、生成 Learning Event 和 Suggestion 属于 Phase 8。
- Phase 7 内容生成只能读取已保存、已接受的 Persona 输入，不得把待处理建议当成稳定规则。

## 已验证

- Persona 初始化幂等。
- Style Memory / Recent Taste 不伪造学习结果。
- 少于两条证据不能形成长期建议。
- 建议接受前稳定规则和 Persona 版本不变。
- 接受后更新稳定规则；重复处理被拒绝。
- Example Library 保存真实类型与去重后的主题。
- SQLite 升级/回退、PostgreSQL 离线 DDL、后端测试、前端 Lint 和生产构建通过。
