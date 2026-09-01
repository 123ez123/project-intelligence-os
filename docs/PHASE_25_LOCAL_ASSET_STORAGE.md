# Phase 25 — 本地图片永久存储与安全预览

## 本阶段完成

- 新增 `LocalObjectStorageProvider`，本地单机运行不再依赖 Cloudflare R2 或 AWS S3。
- 图片仍经过 HTTPS 精确域名白名单、PNG/JPEG/WebP、最大字节数和 SHA-256 校验后才写入。
- 文件使用内容摘要确定路径，并通过同目录临时文件、`fsync` 和原子替换写入；半文件不会被当成归档成功。
- 数据库只保存 `local://` 逻辑路径，不保存或向浏览器暴露绝对磁盘路径。
- 新增 owner 隔离的 `GET /api/v1/assets/{asset_id}/content`；只读取当前 owner、已成功且完整性元数据齐全的本地永久副本。
- Content Drawer 在本地副本可用时显示一张 64px 判断缩略图，其余状态仍保持短文案和渐进展开。

## 默认配置

```env
OBJECT_STORAGE_PROVIDER=local
OBJECT_STORAGE_LOCAL_PATH=data/generated-assets
OBJECT_STORAGE_ALLOWED_HOSTS=
```

`OBJECT_STORAGE_ALLOWED_HOSTS` 必须填写 RunningHub 真实结果 URL 的准确裸域名，不接受通配符、路径或协议。图片目录已经加入 `.gitignore`，不会上传 GitHub。

## 安全边界

- 拒绝绝对路径、`..`、反斜线和逃出根目录的符号链接父路径。
- 重复写入同一内容时先校验既有文件；摘要不一致立即失败。
- 读取时重新校验文件大小和 SHA-256；篡改、丢失或错误类型统一返回 404，不输出磁盘路径。
- 预览响应使用 `private, no-store` 和 `nosniff`；供应商临时签名 URL 仍不进入浏览器。
- 本地存储适合当前单机阶段，不等于云备份。硬盘损坏或换机时需要复制整个本地图片目录。

## 已验证

- 本地原子写入、逻辑路径、重复读取和篡改检测。
- 路径穿越与根目录逃逸拒绝。
- 供应商临时图片下载到本地、数据库保存完整性元数据、再读取的端到端链路。
- 预览 API 的 owner 隔离、内容类型、安全响应头和绝对路径隐藏。
- 后端全量 162 项测试、前端 Lint、生产构建和 Python 编译通过。

## Phase 26 真实验证

- RunningHub 真实结果域名已确认并精确加入本机白名单：`rh-hk-images-1252422369.cos.ap-hongkong.myqcloud.com`。
- 一张真实 PNG 已下载、SHA-256 校验、原子写入本地，并通过 owner 隔离 API 返回 200；公共响应未暴露临时 URL、逻辑存储路径或绝对磁盘路径。
- 实际像素为 `2048 × 1152`，文件 2,479,675 字节；完整证据见 [`PHASE_26_REAL_PILOT.md`](./PHASE_26_REAL_PILOT.md)。
- 本地目录仍没有异地备份、容量清理和磁盘告警；这些不应被冒充为云端耐久性。
