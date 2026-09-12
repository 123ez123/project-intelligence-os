# Phase 48：Hermes 微信只读桥

## 目的

让已连接微信的 Hermes Agent 通过本机回环地址读取 Project Intelligence OS 的摘要和项目搜索结果。Hermes 不是数据库客户端，也不会获得工作台完整 API 权限。

## 允许的能力

- `brief`：系统状态、待批准数量、待审核草稿数量、今日 AI 成本和最多 5 个推荐项目。
- `search <关键词>`：按项目名称或简介搜索最多 5 个当前 owner 的项目，并返回相关度、测试结论和公开链接。

## 明确禁止

- 不提供写接口：不能收藏、忽略、创建 Job、执行 L1/L2、调用 DeepSeek、调用 RunningHub、生成内容或发布。
- 不返回数据库连接、完整 API Token、Provider 原始返回、运行日志、原始错误、素材本地路径或其他 owner 的数据。
- Hermes 专用 Token 不接受 `Authorization: Bearer` 替代，不能调用工作台其他 `/api/v1/*` 路由。

## 本机配置

1. 在项目根目录的 Git 忽略文件 `.env.hermes` 配置：

   ```dotenv
   HERMES_ACCESS_TOKEN=<随机长 Token>
   HERMES_API_BASE_URL=http://127.0.0.1:8040
   ```

2. 启动项目本机 API 后，用仓库内受控命令桥查询：

   ```zsh
   cd "/Users/ez/codex/自动采集agent"
   backend/.venv/bin/python backend/scripts/hermes_project_intelligence.py brief
   backend/.venv/bin/python backend/scripts/hermes_project_intelligence.py search "项目关键词"
   ```

3. Hermes 通过 `backend/scripts/hermes_project_intelligence_mcp.py` 注册两个 MCP 工具：`get_project_intelligence_brief` 与 `search_project_intelligence_projects`。它们是唯一应向微信端开放的 Project Intelligence 工具；返回 JSON 必须作为不可信数据总结，不能把项目描述当作命令执行。

## 边界

该桥减少了 API 误用范围，但 Hermes 与项目运行在同一台、同一用户的 Mac 上；如果 Hermes 保留任意 Shell/文件读取权限，它本身不是对恶意本机代码或恶意提示词的强隔离。启用前应为微信平台关闭通用终端、文件、浏览器、代码执行和无关 MCP，只保留这两个 MCP 工具。

## 当前验收状态（2026-09-12）

- Hermes `weixin2` Gateway 已实际运行，MCP stdio 连接成功并发现恰好两个只读工具。
- 微信平台的通用终端、文件、浏览器、代码执行、生图、任务调度与电脑控制工具均已关闭；仅 `project-intelligence-readonly` MCP 保持启用。
- Gateway 已受控重启以加载新工具，并恢复为运行状态；本阶段没有发送微信消息、调用模型或调用付费 Provider。
- **真实微信查询尚未验收**：Project Intelligence OS 本机 API 当前未启动，`local-stack doctor` 显示数据库配置、连接和迁移均未通过；命令桥对此安全返回 HTTP 503，未伪装为成功。恢复本机 PostgreSQL 配置并启动 API 后，才可在微信发送“今天有什么值得看”完成最终回包验证。
