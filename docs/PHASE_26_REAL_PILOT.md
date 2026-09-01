# Phase 26 — DeepSeek / RunningHub 真实小额试航

执行日期：2026-09-01

## 授权与安全边界

- 用户授权本次真实外部 API 总费用不超过人民币 10 元。
- DeepSeek 对初筛、研究、内容写作分别做一次最小结构化调用。
- RunningHub 海外版只提交一张 GPT-Image-2.0 低价渠道图片，请求 `2k`、`16:9`。
- 图片只保存到本地，不使用 S3/R2；没有发布端点，也没有自动发布行为。
- RunningHub 提交没有自动重试；轮询只是读取既有任务状态。

预检确认 `.env` 存在且被 Git 忽略；DeepSeek / RunningHub Key 已配置但未输出；RunningHub 生效地址为 `https://www.runninghub.ai`；公共 Generated Asset API 的脱敏回归测试通过。

## DeepSeek 结果

DeepSeek 官方价格页在本次执行时给出的 `deepseek-v4-flash` 高峰价格为输入 ¥3/百万 Token、输出 ¥9/百万 Token。项目本机价格使用这组较高费率保守估算；实际缓存命中与供应商最终扣费没有通过 API 返回，因此下表是可确认的 Token 与高峰上限估算，不冒充账单实扣。

| 任务 | 结果 | 输入 Token | 输出 Token | 高峰保守费用 |
| --- | --- | ---: | ---: | ---: |
| 初筛 | 成功，Schema 校验通过 | 584 | 125 | ¥0.002877 |
| 研究 | 成功，Schema 校验通过 | 1,071 | 771 | ¥0.010152 |
| 内容写作 | 成功，Schema 校验通过 | 644 | 230 | ¥0.004002 |
| 合计 | 3 次成功 | 2,299 | 1,126 | ¥0.017031 |

首次初筛曾在 DeepSeek 默认高强度思考模式下返回 `incomplete`。该次没有自动重试，且一次性脚本未保留异常 usage，因此 Token 与实扣不可确认；预算按初筛预留上限 ¥0.25 保守计入。随后经用户再次明确授权，增加可选 `reasoning_effort=none` 请求合同并人工重新发起，三类打点均成功。

官方依据：

- `deepseek-v4-flash`、Responses API 与价格：<https://api-docs.deepseek.com/zh-cn/quick_start/pricing/>
- Responses API 的 `reasoning.effort=none`：<https://api-docs.deepseek.com/zh-cn/api/create-response/>

## RunningHub 与本地归档结果

- 唯一一次提交：成功返回任务 ID，之后只读轮询 6 次后成功。
- 请求：GPT-Image-2.0 低价渠道，`2k`、`16:9`。
- RunningHub 返回费用字段：¥0.0150。
- 真实结果域名：`rh-hk-images-1252422369.cos.ap-hongkong.myqcloud.com`。
- 域名已作为精确裸域名写入 Git 忽略的本机 `.env`；没有通配符、协议或路径。
- 本地逻辑路径：`local://generated-assets/6326995a-d45b-4626-9dc5-cd63de8ed598/b2012a6f-2771-4279-8194-2e95029f5a8c/ce60a8adead71fb9fc4acfc4faa4a9bfcc4695d67372c3b54a7ca053a79f5340.png`。
- SHA-256：`ce60a8adead71fb9fc4acfc4faa4a9bfcc4695d67372c3b54a7ca053a79f5340`。
- 文件类型与大小：PNG，2,479,675 字节。
- 实际像素：`2048 × 1152`，比例为 16:9。本次样本实际达到该尺寸，但不能由一个样本推导供应商以后都保证 2K。
- 安全预览：`GET /api/v1/assets/{asset_id}/content` 返回 200，字节与本地归档一致；公共元数据没有 `result_url`、`storage_path` 或绝对磁盘路径。

RunningHub 官方低价渠道仍明确提示多数结果可能只有 1K，因此系统继续分别记录“请求分辨率”和“实际像素”：<https://pre.runninghub.ai/runninghub-api-doc-en/api-448184541>

## 费用结论

- 可确认的三次 DeepSeek 高峰保守估算：¥0.017031。
- 可确认的 RunningHub 返回费用：¥0.0150。
- 首次 DeepSeek incomplete 按预留上限保守计入：¥0.25。
- 本次可确认费用加保守预留上界：¥0.282031，低于用户授权的 ¥10。

这不是供应商账单对账：DeepSeek 首次 incomplete 的实际 Token/扣费未知，DeepSeek 成功调用也可能因缓存/时段低于高峰估算。后续如需精确实扣，仍应在供应商账单后台核对。

## 仍未扩大范围

- 没有 S3/R2 上传。
- 没有第二张图片或重复生图。
- 没有自动发布或发布 Provider。
- 真实业务 PostgreSQL 仍不可用；本次图片证据使用独立 Git 忽略的 SQLite 试航库，真实本地文件与安全预览合同均已回验。
