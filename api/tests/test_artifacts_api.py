import hashlib
import io
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.auth_service.security import create_access_token
from services.rtl_service.apps.errors import StorageFailure
from services.rtl_service.bootstrap import create_app
from services.rtl_service.domains.entities import RevisionStatus
from services.rtl_service.interfaces.http.dependencies import (
    get_artifact_storage,
    get_max_artifact_bytes,
    get_rtl_repository,
)
from tests.fakes import FakeArtifactStorage, FakeRtlRepository

USER_ID = uuid4()


@pytest.fixture
def fake_repository() -> FakeRtlRepository:
    return FakeRtlRepository()


@pytest.fixture
def fake_storage() -> FakeArtifactStorage:
    return FakeArtifactStorage()


@pytest.fixture
def app(
    fake_repository: FakeRtlRepository, fake_storage: FakeArtifactStorage
) -> FastAPI:
    application = create_app()
    application.dependency_overrides[get_rtl_repository] = lambda: fake_repository
    application.dependency_overrides[get_artifact_storage] = lambda: fake_storage
    return application


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


@pytest.fixture
def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(USER_ID)}"}


def upload_url(revision_id) -> str:
    return f"/api/v1/revisions/{revision_id}/artifacts"


def download_url(artifact_id) -> str:
    return f"/api/v1/artifacts/{artifact_id}/download"


def test_upload_returns_checksum_and_metadata(
    client, headers, fake_repository, fake_storage
) -> None:
    revision_id = fake_repository.seed_open_revision()
    response = client.post(
        upload_url(revision_id),
        files={"file": ("design.zip", b"hello", "application/zip")},
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["sha256"] == hashlib.sha256(b"hello").hexdigest()
    assert body["size_bytes"] == 5
    assert body["filename"] == "design.zip"
    assert "object_key" not in body
    key, data, length, content_type = fake_storage.puts[0]
    assert key.startswith("rtl/artifacts/")
    assert (data, length, content_type) == (b"hello", 5, "application/zip")


def test_empty_and_oversized_uploads_are_rejected(
    app, client, headers, fake_repository, fake_storage
) -> None:
    app.dependency_overrides[get_max_artifact_bytes] = lambda: 1024
    revision_id = fake_repository.seed_open_revision()
    empty = client.post(
        upload_url(revision_id),
        files={"file": ("empty.bin", b"", "application/octet-stream")},
        headers=headers,
    )
    assert empty.status_code == 400
    oversized = client.post(
        upload_url(revision_id),
        files={"file": ("big.bin", b"x" * 2048, "application/octet-stream")},
        headers=headers,
    )
    assert oversized.status_code == 413
    assert fake_storage.puts == []


def test_sealed_revision_rejects_upload(
    client, headers, fake_repository, fake_storage
) -> None:
    module = fake_repository.seed_module()
    revision = fake_repository.seed_revision(module, status=RevisionStatus.SEALED)

    response = client.post(
        upload_url(revision.id),
        files={"file": ("design.zip", b"hello", "application/zip")},
        headers=headers,
    )

    assert response.status_code == 409
    assert fake_storage.puts == []


def test_upload_unknown_revision_is_404(
    client, headers, fake_repository, fake_storage
) -> None:
    response = client.post(
        upload_url(uuid4()),
        files={"file": ("design.zip", b"hello", "application/zip")},
        headers=headers,
    )

    assert response.status_code == 404
    assert fake_storage.puts == []


def test_storage_failure_is_502_and_leaves_no_row(
    client, headers, fake_repository, fake_storage
) -> None:
    revision_id = fake_repository.seed_open_revision()
    fake_storage.put_error = OSError("disk full")

    response = client.post(
        upload_url(revision_id),
        files={"file": ("design.zip", b"hello", "application/zip")},
        headers=headers,
    )

    assert response.status_code == 502
    assert fake_repository.artifacts == {}


def test_insert_failure_removes_object_and_is_502(
    client, headers, fake_repository, fake_storage
) -> None:
    revision_id = fake_repository.seed_open_revision()
    fake_repository.add_artifact_error = StorageFailure("insert failed")

    response = client.post(
        upload_url(revision_id),
        files={"file": ("design.zip", b"hello", "application/zip")},
        headers=headers,
    )

    assert response.status_code == 502
    assert len(fake_storage.puts) == 1
    assert fake_storage.removes == [fake_storage.puts[0][0]]
    assert fake_storage.objects == {}
    assert fake_repository.artifacts == {}


def test_list_returns_metadata_without_object_key(
    client, headers, fake_repository
) -> None:
    artifact = fake_repository.seed_ready_artifact(b"hello")

    response = client.get(upload_url(artifact.revision_id), headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [str(artifact.id)]
    assert body[0]["filename"] == "design.zip"
    assert "object_key" not in body[0]


def test_list_unknown_revision_is_404(client, headers) -> None:
    response = client.get(upload_url(uuid4()), headers=headers)

    assert response.status_code == 404


def test_download_streams_the_stored_bytes(
    client, headers, fake_repository, fake_storage
) -> None:
    artifact = fake_repository.seed_ready_artifact(b"hello")
    fake_storage.objects[artifact.object_key] = b"hello"

    response = client.get(download_url(artifact.id), headers=headers)

    assert response.status_code == 200
    assert response.content == b"hello"
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == (
        "attachment; filename=\"design.zip\"; filename*=UTF-8''design.zip"
    )


def test_download_unicode_filename_is_rfc5987_encoded(
    client, headers, fake_repository
) -> None:
    revision_id = fake_repository.seed_open_revision()
    uploaded = client.post(
        upload_url(revision_id),
        files={"file": ("设计.zip", b"zipped", "application/zip")},
        headers=headers,
    )
    assert uploaded.status_code == 201
    artifact_id = uploaded.json()["id"]

    response = client.get(download_url(artifact_id), headers=headers)

    assert response.status_code == 200
    assert response.content == b"zipped"
    disposition = response.headers["content-disposition"]
    assert 'filename="' in disposition
    assert "filename*=UTF-8''" in disposition
    assert "%E8%AE%BE%E8%AE%A1.zip" in disposition
    disposition.encode("latin-1")


class FailingStream(io.BytesIO):
    """Stream that yields its content once, then raises on the next read."""

    def __init__(self, data: bytes) -> None:
        super().__init__(data)
        self.reads = 0

    def read(self, size: int = -1) -> bytes:
        self.reads += 1
        if self.reads > 1:
            raise OSError("read failed")
        return super().read(size)


def test_download_closes_stream_when_read_fails(
    client, headers, fake_repository, fake_storage
) -> None:
    artifact = fake_repository.seed_ready_artifact(b"hello")
    stream = FailingStream(b"hello")
    fake_storage.open = lambda key: stream

    with pytest.raises(OSError):
        client.get(download_url(artifact.id), headers=headers)

    assert stream.closed


def test_download_unknown_artifact_is_404(client, headers) -> None:
    response = client.get(download_url(uuid4()), headers=headers)

    assert response.status_code == 404


def test_download_storage_failure_is_502(
    client, headers, fake_repository, fake_storage
) -> None:
    artifact = fake_repository.seed_ready_artifact(b"hello")
    fake_storage.open_error = StorageFailure("bucket unreachable")

    response = client.get(download_url(artifact.id), headers=headers)

    assert response.status_code == 502


def test_artifact_endpoints_require_token(client, fake_repository) -> None:
    artifact = fake_repository.seed_ready_artifact(b"hello")

    assert client.get(upload_url(artifact.revision_id)).status_code == 401
    assert client.post(
        upload_url(artifact.revision_id),
        files={"file": ("design.zip", b"hello", "application/zip")},
    ).status_code == 401
    assert client.get(download_url(artifact.id)).status_code == 401
