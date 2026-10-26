import threading
from typing import BinaryIO

from minio import Minio
from minio.error import S3Error

from services.rtl_service.apps.errors import ArtifactObjectMissing, StorageFailure
from services.rtl_service.apps.ports import ArtifactStorage
from services.rtl_service.settings import (
    MINIO_ACCESS_KEY,
    MINIO_BUCKET,
    MINIO_ENDPOINT,
    MINIO_SECRET_KEY,
    MINIO_SECURE,
)

_BUCKET_EXISTS_CODES = {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}
_MISSING_OBJECT_CODES = {"NoSuchKey", "NoSuchBucket"}


class MinioArtifactStorage:
    """MinIO-backed artifact storage."""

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

    def put(
        self, key: str, data: BinaryIO, length: int, content_type: str
    ) -> None:
        try:
            self._ensure_bucket()
            self._client.put_object(
                self._bucket, key, data, length, content_type=content_type
            )
        except S3Error as error:
            raise StorageFailure from error

    def open(self, key: str) -> BinaryIO:
        try:
            return self._client.get_object(self._bucket, key)
        except S3Error as error:
            if error.code in _MISSING_OBJECT_CODES:
                raise ArtifactObjectMissing from error
            raise StorageFailure from error

    def remove(self, key: str) -> None:
        try:
            self._client.remove_object(self._bucket, key)
        except S3Error:
            pass


_storage: MinioArtifactStorage | None = None


def get_artifact_storage() -> ArtifactStorage:
    """Return the process-wide MinIO storage adapter, creating it on first use."""
    global _storage
    if _storage is None:
        _storage = MinioArtifactStorage()
    return _storage
