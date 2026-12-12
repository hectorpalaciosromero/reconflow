from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.config import Settings
from app.errors import DomainError


class StorageError(DomainError):
    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=502,
            error_type="https://reconflow.dev/errors/storage-error",
            title="Object Storage Failure",
            detail=detail,
        )


class StoragePort(Protocol):
    def put_object(self, key: str, data: bytes, content_type: str) -> str: ...
    def get_object(self, uri: str) -> bytes: ...
    def exists(self, uri: str) -> bool: ...


class LocalStorageAdapter:
    def __init__(self, base_dir: str) -> None:
        self.base_path = Path(base_dir).resolve()
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, relative_key: str) -> Path:
        clean_key = relative_key.lstrip("/\\")
        target = (self.base_path / clean_key).resolve()
        if not target.is_relative_to(self.base_path):
            raise StorageError("Invalid storage key path traversal attempt")
        return target

    def put_object(self, key: str, data: bytes, content_type: str) -> str:
        target = self._safe_resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return f"local://{key.lstrip('/\\')}"

    def get_object(self, uri: str) -> bytes:
        parsed = urlparse(uri)
        if parsed.scheme != "local":
            raise StorageError(f"Unsupported URI scheme for LocalStorageAdapter: {parsed.scheme}")
        key = f"{parsed.netloc}{parsed.path}".lstrip("/")
        target = self._safe_resolve(key)
        if not target.is_file():
            raise StorageError(f"Stored object not found: {uri}")
        return target.read_bytes()

    def exists(self, uri: str) -> bool:
        parsed = urlparse(uri)
        if parsed.scheme != "local":
            return False
        key = f"{parsed.netloc}{parsed.path}".lstrip("/")
        target = self._safe_resolve(key)
        return target.is_file()


class S3StorageAdapter:
    def __init__(
        self,
        *,
        endpoint_url: str,
        access_key: str,
        secret_key: str,
        bucket: str,
        region: str,
    ) -> None:
        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
        )

    def put_object(self, key: str, data: bytes, content_type: str) -> str:
        clean_key = key.lstrip("/")
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=clean_key,
                Body=data,
                ContentType=content_type,
            )
            return f"s3://{self.bucket}/{clean_key}"
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"Failed writing object to S3: {exc}") from exc

    def get_object(self, uri: str) -> bytes:
        parsed = urlparse(uri)
        if parsed.scheme != "s3":
            raise StorageError(f"Unsupported URI scheme for S3StorageAdapter: {parsed.scheme}")
        bucket = parsed.netloc or self.bucket
        key = parsed.path.lstrip("/")
        try:
            response = self.client.get_object(Bucket=bucket, Key=key)
            return response["Body"].read()
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"Failed reading object from S3: {exc}") from exc

    def exists(self, uri: str) -> bool:
        parsed = urlparse(uri)
        if parsed.scheme != "s3":
            return False
        bucket = parsed.netloc or self.bucket
        key = parsed.path.lstrip("/")
        try:
            self.client.head_object(Bucket=bucket, Key=key)
            return True
        except (BotoCoreError, ClientError):
            return False


def build_storage_port(settings: Settings) -> StoragePort:
    if settings.storage_backend == "s3":
        return S3StorageAdapter(
            endpoint_url=settings.s3_endpoint_url,
            access_key=settings.s3_access_key,
            secret_key=settings.s3_secret_key,
            bucket=settings.s3_bucket,
            region=settings.s3_region,
        )
    return LocalStorageAdapter(settings.local_storage_path)
