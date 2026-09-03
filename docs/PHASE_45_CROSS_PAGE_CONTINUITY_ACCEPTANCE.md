# Phase 45 — 跨页面连续性验收

## 实现结论

- Dashboard 项目行链接到 `/projects?project=<id>`，Projects 页面自动打开对应详情，不再要求用户重新寻找同一项目。
- Projects 只在服务端已按当前 owner 加载的项目列表中匹配深链接 id；无效或其他 owner 的 id 不会触发详情请求。
- 打开列表项目时 URL 同步为可定位的项目链接；关闭 Drawer 时清除参数，刷新后不会意外重开。
- Project Drawer 底部增加低强调“在 Test Lab 查看”，收藏仍是唯一 Primary Action。
- Test Lab 接收 project 参数时只预选同一项目，不自动提交 L1、L2 或任何代码执行任务。

## 真实浏览器证据

- 从 Dashboard 点击 `glukicov/slideops` 后，URL 包含其真实 project id，Drawer 标题与项目一致。
- Drawer 的 Test Lab 链接可见；进入后项目下拉框的 value 与文本都仍为 `glukicov/slideops`。
- 关闭 Project Drawer 后 URL 实际恢复为 `/projects`，页面中 dialog 数量为 0。
- 验收只使用 Phase 33 真实数据副本和本机 API，没有修改原始验收库或 Phase 30。

## 边界

- Test Lab 的预选不是批准，也不会自动执行陌生代码。
- 本阶段没有调用 DeepSeek、RunningHub、Telegram、GitHub 或发布接口。
- 仍遵守 **Complex system, simple surface**：只增加一个低强调的上下文下一步，没有平铺更多按钮。

## 自动验证

- 后端全量：`196 passed`
- 前端：`npm run lint` 与 `npm run build` 通过
- `npm ci`：`0 vulnerabilities`
