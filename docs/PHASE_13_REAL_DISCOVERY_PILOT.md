# Phase 13 — 真实只读发现试航

日期：2026-09-01

## 实际执行结果

本次使用一次性 SQLite 数据库，不连接生产库，不调用付费 API，也不使用未授权 Reddit：

| 来源 | 真实结果 | 数据结果 |
|---|---|---|
| GitHub | `SUCCEEDED` | 真实读取 3 条，3 条通过规则并保存 |
| Hacker News | `SUCCEEDED` | 真实读取 5 条，全部保存 Candidate，首轮均因主题无关被过滤 |
| Reddit | `FAILED`（预期） | `REDDIT_CONFIGURATION_REQUIRED`；未回退匿名抓取 |

Scheduler 一次提交 3 个持久 Job，Worker 结果为 `processed=3 / succeeded=2 / failed=1`。这证明一个来源配置缺失不会拖垮另外两个来源。

## 真实数据推动的规则修正

首轮 HN 中出现 “Run local embedder for 0.24% of the OpenAI price”，旧规则因缺少 `openai/embedding/inference` 术语而错杀。修正后：

- 加入 `openai`、`embedding`、`inference`、`text-to-video`、`image-to-video`；
- 社区帖子不能仅凭高互动绕过主题相关性；GitHub 高 stars 的既有例外只保留给仓库；
- 真实再次读取 HN 10 条，其中 2 条基于 `openai` / `llm` 证据通过；新增回归测试锁定这两个边界。

## 证据边界

- HN 路径和 item 字段依据 [Y Combinator 官方 Hacker News API](https://github.com/HackerNews/API)。
- Reddit 必须带 Access Info/OAuth identity 和 User-Agent 的边界依据 [Reddit Data API Terms](https://redditinc.com/policies/data-api-terms) 与 [Reddit API 文档](https://www.reddit.com/dev/api/)。
- 本次只证明一次真实公开读取和来源隔离，不等于 3–7 天稳定性验收。
- 试航数据库位于系统临时目录，不作为长期业务数据或用户知识库。
