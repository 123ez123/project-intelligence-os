import asyncio
from hashlib import sha256
import os
from pathlib import Path, PurePosixPath
import tempfile

from app.providers.interfaces import StoredObject


class LocalObjectStorageProvider:
    """单机阶段的本地永久文件存储。

    数据库只保存 ``local://`` 逻辑路径，不保存绝对磁盘路径。所有 key 都必须
    留在配置根目录内；写入使用同目录临时文件 + 原子替换，避免进程中断留下
    被误认为完整图片的半文件。
    """

    scheme = "local://"

    def __init__(self, *, root_path: str) -> None:
        value = root_path.strip()
        if not value:
            raise ValueError("Local object storage path is required")
        self.root = Path(value).expanduser().resolve(strict=False)

    def _target_for_key(self, key: str) -> Path:
        logical = PurePosixPath(key)
        if (
            not key
            or logical.is_absolute()
            or "\\" in key
            or any(part in {"", ".", ".."} for part in logical.parts)
        ):
            raise ValueError("Invalid local object key")
        target = self.root.joinpath(*logical.parts).resolve(strict=False)
        if not target.is_relative_to(self.root):
            raise ValueError("Local object key escapes storage root")
        return target

    def _target_for_storage_path(self, storage_path: str) -> Path:
        if not storage_path.startswith(self.scheme):
            raise ValueError("Storage path is not a local object")
        return self._target_for_key(storage_path[len(self.scheme) :])

    @staticmethod
    def _verify_payload(data: bytes, content_sha256: str) -> None:
        if sha256(data).hexdigest() != content_sha256:
            raise ValueError("Object content SHA256 does not match payload")

    def _write_atomic(self, target: Path, data: bytes, content_sha256: str) -> None:
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # resolve 会跟随已存在的符号链接；若父目录被替换到根目录之外则拒绝。
        if not target.parent.resolve().is_relative_to(self.root):
            raise ValueError("Local object parent escapes storage root")
        if target.exists():
            existing = target.read_bytes()
            self._verify_payload(existing, content_sha256)
            return

        descriptor, temporary_name = tempfile.mkstemp(prefix=".asset-", dir=target.parent)
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, target)
            target.chmod(0o600)
        except Exception:
            try:
                os.close(descriptor)
            except OSError:
                pass
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass
            raise

    async def put_object(
        self,
        *,
        key: str,
        data: bytes,
        content_type: str,
        content_sha256: str,
    ) -> StoredObject:
        self._verify_payload(data, content_sha256)
        target = self._target_for_key(key)
        await asyncio.to_thread(self._write_atomic, target, data, content_sha256)
        return StoredObject(
            storage_path=f"{self.scheme}{key}",
            content_sha256=content_sha256,
            size_bytes=len(data),
            content_type=content_type,
            raw_metadata={"storage": "local"},
        )

    async def read_object(
        self,
        *,
        storage_path: str,
        expected_sha256: str,
        max_bytes: int,
    ) -> bytes:
        target = self._target_for_storage_path(storage_path)

        def read_and_verify() -> bytes:
            if not target.is_file() or target.is_symlink():
                raise FileNotFoundError("Local object does not exist")
            if target.stat().st_size > max_bytes:
                raise ValueError("Local object exceeds configured size limit")
            data = target.read_bytes()
            self._verify_payload(data, expected_sha256)
            return data

        return await asyncio.to_thread(read_and_verify)
