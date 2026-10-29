import hashlib
import io
import zipfile
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.synthesis_service.bootstrap import create_app
from services.synthesis_service.domains.entities import (
    ArtifactKind,
    RunStatus,
    SynthesisRunArtifact,
)
from services.synthesis_service.interfaces.http.dependencies import (
    get_synthesis_run_repository,
    get_synthesis_storage,
)
from tests.conftest import auth_headers
from tests.synthesis_fakes import (
    FakeSynthesisRunRepository,
    FakeSynthesisStorage,
)

BUNDLE_KEY = "deliverables/upstream/bundle.zip"
SOURCES = {
    "project.yaml": b"name: counter\n",
    "src/rtl/counter.v": b"module counter; endmodule\n",
}
METRICS = {"cells": 10, "wires": 12, "area": 34.56, "warnings": 1}


def build_bundle(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def seed_publishable(
    repository: FakeSynthesisRunRepository, storage: FakeSynthesisStorage
):
    """Seed a succeeded run with metrics and its artifacts."""
    data = build_bundle(SOURCES)
    storage.seed_object(BUNDLE_KEY, data)
    run = repository.seed_run(status=RunStatus.SUCCEEDED)
    run = replace(
        run,
        metrics=METRICS,
        bundle_key=BUNDLE_KEY,
        bundle_sha256=hashlib.sha256(data).hexdigest(),
        bundle_size_bytes=len(data),
    )
    repository.runs[run.id] = run

    for kind, filename, payload in (
        (ArtifactKind.LOG, "yosys.log", b"synthesis log\n"),
        (ArtifactKind.NETLIST, "netlist.json", b'{"modules": {}}'),
        (ArtifactKind.SCHEMATIC, "schematic.svg", b"<svg></svg>"),
    ):
        artifact_id = uuid4()
        key = f"synthesis/runs/{run.id}/artifacts/{artifact_id}/{filename}"
        storage.seed_object(key, payload)
        repository.artifacts[artifact_id] = SynthesisRunArtifact(
            id=artifact_id,
            run_id=run.id,
            kind=kind,
            filename=filename,
            content_type="text/plain",
            size_bytes=len(payload),
            sha256=hashlib.sha256(payload).hexdigest(),
            object_key=key,
            created_at=datetime.now(UTC),
        )
    return run


@pytest.fixture
def repository() -> FakeSynthesisRunRepository:
    return FakeSynthesisRunRepository()


@pytest.fixture
def storage() -> FakeSynthesisStorage:
    return FakeSynthesisStorage()


@pytest.fixture
def client(
    repository: FakeSynthesisRunRepository, storage: FakeSynthesisStorage
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_synthesis_run_repository] = lambda: repository
    app.dependency_overrides[get_synthesis_storage] = lambda: storage
    return TestClient(app)


def publish(client: TestClient, run_id, expected: int = 201) -> dict:
    response = client.post(
        f"/api/v1/synthesis/runs/{run_id}/publish", headers=auth_headers()
    )
    assert response.status_code == expected, response.text
    return response.json()


def test_publish_records_synthesis_result(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)

    envelope = publish(client, run.id)

    assert envelope["deliverable_kind"] == "SYNTHESIS_RESULT"
    assert envelope["produced_by_stage"] == "SYNTHESIS"
    assert envelope["produced_by_service"] == "synthesis_service"
    assert envelope["project_id"] == str(run.project_id)
    assert envelope["source_revision_id"] == str(run.deliverable_id)
    assert envelope["evidence"]["metrics"] == METRICS
    assert envelope["evidence"]["run"]["top_module"] == "counter"
    assert len(envelope["evidence"]["artifacts"]) == 3

    stored = storage.objects[envelope["bundle"]["object_key"]]
    assert envelope["bundle"]["sha256"] == hashlib.sha256(stored).hexdigest()
    with zipfile.ZipFile(io.BytesIO(stored)) as archive:
        names = set(archive.namelist())
        inner = archive.read("deliverable.json").decode()
        metrics = archive.read("synthesis/metrics.json").decode()

    assert {"project.yaml", "src/rtl/counter.v"} <= names
    assert {"deliverable.json", "SHA256SUMS", "synthesis/metrics.json"} <= names
    assert any(name.startswith("artifacts/SYNTHESIS/") for name in names)
    assert '"SYNTHESIS_RESULT"' in inner
    assert '"cells": 10' in metrics


def test_publish_is_idempotent(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)

    first = publish(client, run.id)
    uploads = len(storage.objects)
    second = publish(client, run.id, expected=200)

    assert second["deliverable_id"] == first["deliverable_id"]
    assert len(storage.objects) == uploads
    assert len(repository.releases) == 1


def test_failed_run_cannot_be_published(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)
    repository.runs[run.id] = replace(run, status=RunStatus.FAILED)

    body = publish(client, run.id, expected=409)

    assert "succeeded" in body["detail"]


def test_run_without_metrics_cannot_be_published(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    repository.runs[run.id] = replace(repository.runs[run.id], metrics=None)

    body = publish(client, run.id, expected=409)

    assert "metrics" in body["detail"]


def test_missing_upstream_bundle_cannot_be_published(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    del storage.objects[BUNDLE_KEY]

    publish(client, run.id, expected=409)


def test_get_release_returns_envelope(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)
    envelope = publish(client, run.id)

    response = client.get(
        f"/api/v1/synthesis/runs/{run.id}/release", headers=auth_headers()
    )

    assert response.status_code == 200
    assert response.json()["deliverable_id"] == envelope["deliverable_id"]


def test_download_artifact_streams_content(client, repository, storage) -> None:
    seed_publishable(repository, storage)
    artifact = next(
        artifact
        for artifact in repository.artifacts.values()
        if artifact.kind is ArtifactKind.NETLIST
    )

    response = client.get(
        f"/api/v1/synthesis/run-artifacts/{artifact.id}/download",
        headers=auth_headers(),
    )

    assert response.status_code == 200
    assert response.content == b'{"modules": {}}'


def test_list_artifacts_returns_rows(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)

    response = client.get(
        f"/api/v1/synthesis/runs/{run.id}/artifacts", headers=auth_headers()
    )

    assert response.status_code == 200
    assert {item["kind"] for item in response.json()} == {
        "LOG",
        "NETLIST",
        "SCHEMATIC",
    }


def test_download_missing_artifact_is_404(client) -> None:
    response = client.get(
        f"/api/v1/synthesis/run-artifacts/{uuid4()}/download",
        headers=auth_headers(),
    )

    assert response.status_code == 404
