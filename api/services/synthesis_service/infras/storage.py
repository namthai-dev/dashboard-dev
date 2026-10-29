import threading
from typing import BinaryIO

from minio import Minio
from minio.error import S3Error

from services.synthesis_service.domains.errors import BundleIntegrityError
from services.synthesis_service.settings import (
    MINIO_ACCESS_KEY,
    MINIO_BUCKET,
    MINIO_ENDPOINT,
    MINIO_SECRET_KEY,
    MINIO_SECURE,
)

_BUCKET_EXISTS_CODES = {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}


class MinioSynthesisStorage:
    """MinIO access to deliverable bundles and run artifacts."""

    def __init__(self) -> None:
        self._client = Minio(
            MINIO_ENDPOINT,
            access_key=MINIO_ACCESS_KEY,
            secret_key=MINIO_SECRET_KEY,
            secure=MINIO_SECURE,
        )
        self._bucket = MINIO_BUCKET
        self._bucket_ready = False
        self._lock = threading.Lock()

    def _ensure_bucket(self) -> None:
        if self._bucket_ready:
            return
        with self._lock:
            if self._bucket_ready:
                return
            if not self._client.bucket_exists(self._bucket):
                try:
                    self._client.make_bucket(self._bucket)
                except S3Error as error:
                    if error.code not in _BUCKET_EXISTS_CODES:
                        raise
            self._bucket_ready = True

    def open(self, key: str) -> BinaryIO:
        try:
            return self._client.get_object(self._bucket, key)
        except S3Error as error:
            raise BundleIntegrityError(f"Bundle {key} is unavailable") from error

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None:
        try:
            self._ensure_bucket()
            self._client.put_object(
                self._bucket, key, data, length, content_type=content_type
            )
        except S3Error as error:
            raise BundleIntegrityError(f"Could not store {key}") from error


_storage: MinioSynthesisStorage | None = None


def get_synthesis_storage() -> MinioSynthesisStorage:
    """Return the process-wide MinIO adapter, creating it on first use."""
    global _storage
    if _storage is None:
        _storage = MinioSynthesisStorage()
    return _storage
