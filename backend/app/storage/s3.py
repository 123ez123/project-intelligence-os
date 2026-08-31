import asyncio
import base64
from hashlib import sha256
from typing import Any

import boto3

from app.providers.interfaces import StoredObject


class S3ObjectStorageProvider:
    """S3 / R2 等兼容 PutObject 的存储适配器。"""

    def __init__(
        self,
        *,
        bucket: str,
        region: str,
        endpoint_url: str | None,
        access_key_id: str,
        secret_access_key: str,
        expected_bucket_owner: str | None = None,
        client: Any | None = None,
    ) -> None:
        self.bucket = bucket
        self.expected_bucket_owner = expected_bucket_owner
        self._client = client or boto3.client(
            "s3",
            region_name=region,
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
        )

    async def put_object(
        self,
        *,
        key: str,
        data: bytes,
        content_type: str,
        content_sha256: str,
    ) -> StoredObject:
        digest_bytes = bytes.fromhex(content_sha256)
        if sha256(data).digest() != digest_bytes:
            raise ValueError("Object content SHA256 does not match payload")
        arguments: dict[str, Any] = {
            "Bucket": self.bucket,
            "Key": key,
            "Body": data,
            "ContentType": content_type,
            "ChecksumSHA256": base64.b64encode(digest_bytes).decode("ascii"),
            "Metadata": {"content-sha256": content_sha256},
        }
        if self.expected_bucket_owner:
            arguments["ExpectedBucketOwner"] = self.expected_bucket_owner
        response = await asyncio.to_thread(self._client.put_object, **arguments)
        return StoredObject(
            storage_path=f"s3://{self.bucket}/{key}",
            content_sha256=content_sha256,
            size_bytes=len(data),
            content_type=content_type,
            raw_metadata={
                "etag": response.get("ETag"),
                "version_id": response.get("VersionId"),
                "checksum_sha256": response.get("ChecksumSHA256"),
            },
        )
