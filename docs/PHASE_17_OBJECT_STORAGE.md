# Phase 17 — Generated Asset 对象存储与永久副本

Phase 9 保存的是供应商返回的 `result_url`。它只能作为结果线索，不能证明图片已经长期可取。Phase 17 为图片资产补上可替换的对象存储合同，并把永久副本的完整性状态放进已有的 Generated Asset 详情中。

## 已实现的代码边界

- `ObjectStorageProvider` 只定义 `put_object` 合同，业务层不依赖 S3 SDK。
- `S3ObjectStorageProvider` 兼容 S3 / R2 一类的 `PutObject` 接口。
- 归档服务只处理 `SUCCEEDED` 且有 `result_url` 的资产；已归档资产不会重复上传。
- 下载源必须是 HTTPS 且命中调用方提供的允许域名；拒绝跳转、非 PNG/JPEG/WebP 和超过大小上限的响应。
- 上传前计算 SHA-256，并把摘要同时写入对象校验字段、对象 metadata 和 `GeneratedAsset.content_sha256`。
- 对象键按 `generated-assets/{owner_id}/{asset_id}/{sha256}.{extension}` 生成，避免用临时 URL 充当永久路径。
- 单个资产最多尝试 3 次；失败只保存脱敏后的错误码和简短信息，不把原始供应商/存储异常写入 API。
- 数据库迁移 `20260901_0013_asset_storage` 增加尝试次数、存储错误、内容摘要、MIME 类型和大小字段。

## API 详情输出

`GET /api/v1/assets/{asset_id}` 和 Content 草稿详情中的 `generated_assets[]` 继续使用原有结构，不增加主列表按钮或新的主导航。每个资产现在额外返回：

| 字段 | 含义 |
| --- | --- |
| `storage_path` | 永久副本路径；未复制成功时必须为 `null` |
| `storage_attempt_count` | 已进行的归档尝试次数 |
| `storage_error_code` / `storage_error_message` | 最近一次归档失败的受控错误信息 |
| `content_sha256` | 永久副本内容摘要；只有上传成功后填写 |
| `content_type` / `size_bytes` | 永久副本的 MIME 类型和字节大小 |

`result_url` 与 `storage_path` 必须同时保留：前者是供应商结果线索，后者才是项目自有存储的归档证据。`storage_path` 为空时，前端不得把图片标记为“已永久保存”。

## 调用与安全边界

归档服务的调用方应在独立 Worker 中提供对象存储实例、允许的供应商域名、大小上限和 HTTP 客户端。归档不是用户请求里的同步长任务，也不应绕过现有的图片审批、成本和内容版本闸门。

归档失败可以有限重试；达到 3 次后保留失败状态，等待人工或运维处理。上传成功后以内容摘要为依据记录证据，不根据 HTTP 200 或临时 URL 的存在推断永久保存成功。

## 验证状态与未完成项

已完成的是合同、模型字段、迁移、下载校验和受控 Provider 代码路径；这些不等于真实对象存储验收。

当前仍未宣称：

- 已连接用户授权的 S3/R2 bucket；
- 已执行真实图片下载、上传、读取回验或账单核对；
- 供应商真实 RunningHub 图片任务已经产生永久副本；
- 3–7 天生产 Scheduler 已持续执行归档；
- 对象存储已经满足生产备份、生命周期、权限和跨区域可用性要求。

在对象存储配置和真实受控试航完成前，部署预检仍应把 object storage 报告为未就绪；没有配置时 `storage_path` 保持 `null`，不能用测试替身结果冒充真实存储证据。

## 后续验收顺序

1. 配置最小权限 bucket、endpoint 和密钥，并通过部署预检（密钥值不输出）。
2. 使用受控的 HTTPS 图片源执行一次上传，再用内容 SHA-256 与对象 metadata 回验。
3. 验证错误类型、重定向、大小上限、重复归档和 3 次失败收敛。
4. 再把归档加入独立 Worker 的生产调度，并观察连续运行记录。
