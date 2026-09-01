# Phase 39 — Telegram Settings 验收

- 独立 Phase 38 PostgreSQL owner 数据下，Settings API 真实返回 200。
- 桌面首层显示“本地轮询已验证”，仅一个折叠诊断入口；展开后显示本地轮询与 webhook 未验证，不冒充 webhook 或 `/status` 成功。
- 390×844 窄屏保持归档与 Telegram 两张清晰卡片，无按钮墙。
- 页面和 DOM 未出现 Token、Chat ID、Secret、消息正文、原始错误、临时 URL、数据库 URL 或绝对路径。
- 临时服务和本地配置已清理，截图未进入 Git；Phase 30 未触碰。
