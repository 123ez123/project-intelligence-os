# Phase 14 — 单用户私有 API 边界

## 目标

V0.1 仍是单用户产品，不开发注册、公开登录或 RBAC；但 FastAPI 不能因“暂时单用户”而无保护暴露公网。

## 已实现

- 生产环境的 `/api/v1/*` 默认关闭：没有 `API_ACCESS_TOKEN` 返回 `503`，不会静默降级成公开 API。
- 配置后只接受 `Authorization: Bearer <token>`，错误或缺失返回 `401`。
- `/health` 和 `/ready` 保持平台探测可用，不泄露数据库异常细节。
- `/api/v1/telegram/webhook` 不要求工作台 Bearer，因为 Telegram 无法携带该私有密钥；它继续使用自己的 Telegram Secret Header + chat allowlist。
- Sites 页面读数据时在服务端附加 Token；浏览器写操作走同源 `/api/backend/*` 代理，真实后端地址和 Token 不进入客户端环境变量。
- 代理只允许 `GET/POST/PATCH` 的 `/api/v1/*`，明确排除 Telegram webhook 和路径穿越。

## 配置

后端和 Sites 服务端必须配置同一个高强度随机 `API_ACCESS_TOKEN`。`API_BASE_URL` 也只作为服务端变量，不再使用 `NEXT_PUBLIC_API_BASE_URL`。真实值不能提交 Git。

开发环境未配置 Token 时允许本机调试；只要 `APP_ENV=production`，缺失 Token 就会安全失败。

## 边界

这是 V0.1 的单用户访问门，不是完整账号系统。它不提供公开注册、多用户会话、密码找回、RBAC 或共享链接；这些仍明确不在 V0.1。
