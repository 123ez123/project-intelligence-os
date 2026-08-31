# Phase 18 — 图片归档 Worker 与独立补偿

更新日期：2026-09-01

Phase 17 建立了对象存储合同和永久副本字段。Phase 18 把它接入图片 Worker，但保持“生图”和“归档”两个状态边界：图片已经由 RunningHub 确认成功，不应因为后续存储暂时失败而被改写成生图失败。

## 已实现

- `process_image_jobs` 接受可选 `ObjectStorageProvider`、HTTP 客户端、允许域名和大小上限。
- 对象存储配置完整时，图片 Worker 在提交/轮询本批图片后处理 `SUCCEEDED` 且尚未归档的资产。
- 没有对象存储配置时，跳过归档，不创建下载客户端，也不改变原有生图提交、轮询和计数行为。
- `archive-assets --limit N` 是独立补偿命令，只扫描成功但尚未永久归档的图片；它不会提交、轮询或重试 RunningHub 任务。
- 归档成功和归档失败分别返回 `archived`、`archive_failed`；图片 Worker 的生图 `failed` 计数不吸收归档失败。
- 归档服务通过数据库旧值条件更新领取五分钟租约。租约有效时其他 Worker 跳过；进程崩溃后租约过期，资产可再次尝试，最多三次。
- 归档失败写入受控错误码和脱敏消息，保留 `GeneratedAssetStatus.SUCCEEDED`；达到三次后所有自动入口都会停止，等待人工诊断并明确重置。

## 一次归档的顺序

1. 只选择状态为 `SUCCEEDED`、存在 `result_url`、没有 `storage_path` 且尝试次数小于 3 的资产。
2. 通过原子条件更新领取归档租约并递增尝试次数；领取失败的 Worker 不访问外部 URL。
3. 提交租约后再下载临时图片，下载只接受 HTTPS 允许域名、PNG/JPEG/WebP 和大小上限，并拒绝重定向。
4. 对下载字节计算 SHA-256，按 `generated-assets/{owner_id}/{asset_id}/{sha256}.{extension}` 生成稳定对象键。
5. 通过 `ObjectStorageProvider.put_object` 写入永久副本，同时传递内容类型、大小和 SHA-256 校验信息。
6. 成功才填写 `storage_path`、摘要、类型、大小和对象元数据；失败只记录归档错误，不覆盖生图成功。

## CLI 与调度边界

```bash
python -m app.cli image-process-assets --limit 10
python -m app.cli archive-assets --limit 10
```

`image-process-assets` 仍是已批准图片任务的提交/轮询入口，只有显式配置对象存储、归档 HTTP 客户端和允许域名时才附带归档。`archive-assets` 用于补偿已完成图片，适合单独调度或在临时存储 URL 即将过期前运行。

## 验证结果

- 后端自动测试总数：137 项。
- 覆盖对象存储合同、租约领取、CAS 旧快照拒绝、来源/类型/大小限制、上传失败三次收敛、错误脱敏、S3 checksum/metadata、Worker 可选归档、独立补偿以及“归档失败不覆盖生图成功”。
- SQLite fresh 升级/回退通过。
- PostgreSQL 离线 DDL 编译通过；尚未在真实 PostgreSQL 实例执行。
- 前端 Lint/生产构建通过。

上述是代码和受控替身证据，不等于真实外部验收。当前没有用户授权的 S3/R2 bucket、真实图片上传/读取回验、RunningHub 生图结果或对象存储账单证据，因此不能宣称真实上传已完成。

## 下一步

有最小权限 S3/R2 endpoint、bucket 和密钥后，先做一次低风险受控试航：上传一张允许来源图片，读取回验 SHA-256 与 metadata，再记录结果。没有凭据时继续运行 Scheduler 和归档可观测性，观察待归档数量、失败次数、租约接管和错误类型，不用测试替身冒充真实永久副本。
