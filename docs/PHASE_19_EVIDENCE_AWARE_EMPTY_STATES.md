# Phase 19 — 证据感知空状态

用户进入没有草稿的 Content 页面时，无法从旧界面判断“功能没做”还是“真实前置数据尚未形成”。Phase 19 修复的是这个真实 UX 缺口，不用演示数据掩盖空白。

## 实现边界

- Projects、Test Lab、Content、Persona 统一使用简洁空状态组件。
- 后端未配置、连接失败、真实无数据、筛选无结果和缺少前置证据分别表达。
- 每个空状态最多提供一个 Primary Action；详细原因不长期占据主界面。
- Content 缺 Persona 时只引导 Persona；缺 Research/Test 合格项目时只引导 Projects。
- Test Lab 有可核验项目时提示从当前区域开始 L1；没有项目时才引导 Projects。
- 不新增演示项目、假草稿、假测试结果或假学习记录。

## 验证边界

前端 Lint 和生产构建通过。本地预览使用真实公开采集数据，并已保存一次 `openai/codex` L1 静态核验；这不等于 Docker L2 实测、真实 LLM 内容生成或 Persona 已学会用户偏好。

该阶段只改善真实状态的可理解性，不改变任何 Provider、成本、安全、审批或发布规则。
