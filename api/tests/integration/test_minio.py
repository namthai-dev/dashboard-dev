import io
import os
from uuid import uuid4

import pytest

from services.rtl_service.apps.errors import ArtifactObjectMissing
from services.rtl_service.infras.storage import MinioArtifactStorage

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("RUN_INTEGRATION") != "1",
        reason="requires MinIO; set RUN_INTEGRATION=1",
    ),
]


def test_minio_put_open_remove_round_trip() -> None:
    storage = MinioArtifactStorage()
    key = f"rtl/artifacts/{uuid4()}"

    storage.put(key, io.BytesIO(b"hello"), 5, "application/zip")

    stream = storage.open(key)
    try:
        assert stream.read() == b"hello"
    finally:
        stream.close()
        stream.release_conn()

    storage.remove(key)

    with pytest.raises(ArtifactObjectMissing):
        storage.open(key)
