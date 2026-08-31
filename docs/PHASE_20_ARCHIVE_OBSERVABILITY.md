# Phase 20 — 图片归档可观测性

Settings 现在只展示一个“图片永久归档”结论，低频计数按需展开。状态来自当前用户的真实数据库，不用 0 代替接口未知，也不返回 Secret、临时图片 URL、存储路径或 Provider 错误原文。

- `pending`：尚未尝试且没有有效租约。
- `active_lease`：正在处理。
- `failed_retryable`：尝试 1–2 次、租约已失效。
- `exhausted`：至少 3 次且没有有效租约。
- `archived`：成功图片已有永久路径。

配置字段完整只表示 `CONFIGURED_UNVERIFIED`。真实上传与读取回验完成前，界面不会宣称对象存储运行正常。
