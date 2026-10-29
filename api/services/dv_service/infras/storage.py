from minio import Minio
from minio.error import S3Error

from services.dv_service.domains.errors import BundleIntegrityError
from services.dv_service.settings import (
    MINIO_ACCESS_KEY,
    MINIO_BUCKET,
    MINIO_ENDPOINT,
    MINIO_SECRET_KEY,
    MINIO_SECURE,
)


class MinioDvStorage:
    """Read-only MinIO access to deliverable bundles."""

    def __init__(self) -> None:
        self._client = Minio(
            MINIO_ENDPOINT,
            access_key=MINIO_ACCESS_KEY,
            secret_key=MINIO_SECRET_KEY,
            secure=MINIO_SECURE,
        )
        self._bucket = MINIO_BUCKET

    def open(self, key: str):
        try:
            return self._client.get_object(self._bucket, key)
        except S3Error as error:
            raise BundleIntegrityError(f"Bundle {key} is unavailable") from error


_storage: MinioDvStorage | None = None


def get_dv_storage() -> MinioDvStorage:
    """Return the process-wide MinIO adapter, creating it on first use."""
    global _storage
    if _storage is None:
        _storage = MinioDvStorage()
    return _storage
