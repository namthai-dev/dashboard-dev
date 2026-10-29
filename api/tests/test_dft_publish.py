import hashlib
import io
import zipfile
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.dft_service.bootstrap import create_app
from services.dft_service.domains.entities import DftArtifact, RunStatus
from services.dft_service.interfaces.http.dependencies import (
    get_dft_repository,
    get_dft_storage,
)
from tests.conftest import auth_headers
from tests.dft_fakes import FakeDftRepository, FakeDftStorage

BUNDLE_KEY = "deliverables/synthesis/bundle.zip"
UPSTREAM = {
    "project.yaml": b"name: counter\n",
    "src/rtl/counter.v": b"module counter; endmodule\n",
    "synthesis/netlist.json": b'{"modules": {}}',
    "deliverable.json": b"{}",
    "SHA256SUMS": b"",
}
SUMMARY = {
    "scan_chains": 4,
    "coverage": 0.98,
    "patterns": 1200,
    "tool": "Tessent 2024.1",
}


def build_zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def seed_publishable(
    repository: FakeDftRepository, storage: FakeDftStorage
):
    """Seed a succeeded run with a complete summary, artifacts, and upstream bundle."""
    data = build_zip(UPSTREAM)
    storage.seed_object(BUNDLE_KEY, data)
    run = repository.seed_run(status=RunStatus.SUCCEEDED, summary=SUMMARY)
    run = replace(
        run,
        bundle_key=BUNDLE_KEY,
        bundle_sha256=hashlib.sha256(data).hexdigest(),
        bundle_size_bytes=len(data),
    )
    repository.runs[run.id] = run

    artifact_id = uuid4()
    key = f"dft/runs/{run.id}/artifacts/{artifact_id}/scan.rpt"
    storage.seed_object(key, b"scan chain report\n")
    repository.artifacts[artifact_id] = DftArtifact(
        id=artifact_id,
        run_id=run.id,
        kind="SCAN_REPORT",
        filename="scan.rpt",
        content_type="text/plain",
        size_bytes=18,
        sha256=hashlib.sha256(b"scan chain report\n").hexdigest(),
        object_key=key,
        uploaded_by_user_id=run.created_by_user_id,
        created_at=datetime.now(UTC),
    )
    return run


@pytest.fixture
def repository() -> FakeDftRepository:
    return FakeDftRepository()


@pytest.fixture
def storage() -> FakeDftStorage:
    return FakeDftStorage()


@pytest.fixture
def client(
    repository: FakeDftRepository, storage: FakeDftStorage
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_dft_repository] = lambda: repository
    app.dependency_overrides[get_dft_storage] = lambda: storage
    return TestClient(app)


def synthesis_envelope(run) -> dict:
    data = build_zip(UPSTREAM)
    return {
        "deliverable_kind": "SYNTHESIS_RESULT",
        "deliverable_id": str(run.deliverable_id),
        "bundle": {
            "object_key": BUNDLE_KEY,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
        },
    }


def publish(client: TestClient, run_id, expected: int = 201) -> dict:
    response = client.post(
        f"/api/v1/dft/runs/{run_id}/publish", headers=auth_headers()
    )
    assert response.status_code == expected, response.text
    return response.json()


def test_prepare_records_upstream_bundle(client, repository, storage) -> None:
    run = repository.seed_run()

    response = client.post(
        f"/api/v1/dft/runs/{run.id}/prepare",
        json={"deliverable": synthesis_envelope(run)},
        headers=auth_headers(),
    )

    assert response.status_code == 200
    assert response.json()["bundle_key"] == BUNDLE_KEY
    assert repository.runs[run.id].bundle_key == BUNDLE_KEY


def test_prepare_rejects_wrong_kind(client, repository) -> None:
    run = repository.seed_run()
    payload = synthesis_envelope(run)
    payload["deliverable_kind"] = "DV_RESULT"

    response = client.post(
        f"/api/v1/dft/runs/{run.id}/prepare",
        json={"deliverable": payload},
        headers=auth_headers(),
    )

    assert response.status_code == 422


def test_publish_records_dft_result(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)

    envelope = publish(client, run.id)

    assert envelope["deliverable_kind"] == "DFT_RESULT"
    assert envelope["produced_by_stage"] == "DFT"
    assert envelope["produced_by_service"] == "dft_service"
    assert envelope["project_id"] == str(run.project_id)
    assert envelope["evidence"]["summary"] == SUMMARY
    assert len(envelope["evidence"]["artifacts"]) == 1

    stored = storage.objects[envelope["bundle"]["object_key"]]
    assert envelope["bundle"]["sha256"] == hashlib.sha256(stored).hexdigest()
    with zipfile.ZipFile(io.BytesIO(stored)) as archive:
        names = set(archive.namelist())
        inner = archive.read("deliverable.json").decode()
        summary = archive.read("dft/summary.json").decode()

    assert {"project.yaml", "src/rtl/counter.v", "synthesis/netlist.json"} <= names
    assert {"deliverable.json", "SHA256SUMS", "dft/summary.json"} <= names
    assert any(name.startswith("artifacts/DFT/") for name in names)
    assert '"DFT_RESULT"' in inner
    assert '"scan_chains": 4' in summary


def test_publish_is_idempotent(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)

    first = publish(client, run.id)
    uploads = len(storage.objects)
    second = publish(client, run.id, expected=200)

    assert second["deliverable_id"] == first["deliverable_id"]
    assert len(storage.objects) == uploads
    assert len(repository.releases) == 1


def test_unfinished_run_cannot_be_published(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)
    repository.runs[run.id] = replace(run, status=RunStatus.RUNNING)

    body = publish(client, run.id, expected=409)

    assert "succeeded" in body["detail"]


def test_incomplete_summary_blocks_publish(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)
    repository.runs[run.id] = replace(
        repository.runs[run.id], summary={"scan_chains": 4}
    )

    body = publish(client, run.id, expected=409)

    assert "coverage" in body["detail"]


def test_missing_evidence_blocks_publish(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)
    repository.artifacts.clear()

    body = publish(client, run.id, expected=409)

    assert "no evidence artifacts" in body["detail"]


def test_missing_upstream_bundle_blocks_publish(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    del storage.objects[BUNDLE_KEY]

    publish(client, run.id, expected=409)
