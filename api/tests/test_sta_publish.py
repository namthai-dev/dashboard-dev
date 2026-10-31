import hashlib
import io
import zipfile
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.sta_service.bootstrap import create_app
from services.sta_service.domains.entities import (
    ArtifactKind,
    RunStatus,
    StaRunArtifact,
)
from services.sta_service.interfaces.http.dependencies import (
    get_sta_run_repository,
    get_sta_storage,
)
from tests.conftest import auth_headers
from tests.sta_fakes import FakeStaRunRepository, FakeStaStorage

BUNDLE_KEY = "deliverables/dft/bundle.zip"
SDC = b"create_clock -name clk -period 10 [get_ports clk]\n"
UPSTREAM = {
    "project.yaml": b"name: counter\n",
    "src/rtl/counter.v": b"module counter; endmodule\n",
    "src/constraints.sdc": SDC,
    "synthesis/netlist.json": b'{"modules": {}}',
    "deliverable.json": b"{}",
    "SHA256SUMS": b"",
}


def recorded_inputs() -> dict:
    return {
        "netlist": {
            "path": "synthesis/netlist.json",
            "sha256": hashlib.sha256(UPSTREAM["synthesis/netlist.json"]).hexdigest(),
        },
        "constraints": {
            "path": "src/constraints.sdc",
            "sha256": hashlib.sha256(SDC).hexdigest(),
        },
    }
METRICS = {
    "wns": -0.52,
    "tns": -0.52,
    "violating_paths": 1,
    "clock_period": 10.0,
}


def build_zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def seed_publishable(repository: FakeStaRunRepository, storage: FakeStaStorage):
    data = build_zip(UPSTREAM)
    storage.seed_object(BUNDLE_KEY, data)
    run = repository.seed_run(status=RunStatus.SUCCEEDED)
    run = replace(
        run,
        inputs=recorded_inputs(),
        metrics=METRICS,
        bundle_key=BUNDLE_KEY,
        bundle_sha256=hashlib.sha256(data).hexdigest(),
        bundle_size_bytes=len(data),
    )
    repository.runs[run.id] = run

    for kind, filename, payload in (
        (ArtifactKind.LOG, "sta.log", b"timing log\n"),
        (ArtifactKind.REPORT, "timing.rpt", b"slack (VIOLATED) -0.520\n"),
        (ArtifactKind.SCRIPT, "sta.tcl", b"read_liberty lib\n"),
    ):
        artifact_id = uuid4()
        key = f"sta/runs/{run.id}/artifacts/{artifact_id}/{filename}"
        storage.seed_object(key, payload)
        repository.artifacts[artifact_id] = StaRunArtifact(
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
def repository() -> FakeStaRunRepository:
    return FakeStaRunRepository()


@pytest.fixture
def storage() -> FakeStaStorage:
    return FakeStaStorage()


@pytest.fixture
def client(
    repository: FakeStaRunRepository, storage: FakeStaStorage
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_sta_run_repository] = lambda: repository
    app.dependency_overrides[get_sta_storage] = lambda: storage
    return TestClient(app)


def publish(client: TestClient, run_id, expected: int = 201) -> dict:
    response = client.post(
        f"/api/v1/sta/runs/{run_id}/publish", headers=auth_headers()
    )
    assert response.status_code == expected, response.text
    return response.json()


def test_publish_records_sta_result(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)

    envelope = publish(client, run.id)

    assert envelope["deliverable_kind"] == "STA_RESULT"
    assert envelope["produced_by_stage"] == "STA"
    assert envelope["produced_by_service"] == "sta_service"
    assert envelope["evidence"]["metrics"] == METRICS
    assert envelope["evidence"]["inputs"] == recorded_inputs()
    assert envelope["evidence"]["run"]["corner"] == "tt_025C_1v80"
    assert len(envelope["evidence"]["artifacts"]) == 3

    stored = storage.objects[envelope["bundle"]["object_key"]]
    assert envelope["bundle"]["sha256"] == hashlib.sha256(stored).hexdigest()
    with zipfile.ZipFile(io.BytesIO(stored)) as archive:
        names = set(archive.namelist())
        inner = archive.read("deliverable.json").decode()
        metrics = archive.read("sta/metrics.json").decode()

    assert {"project.yaml", "src/rtl/counter.v", "synthesis/netlist.json"} <= names
    assert {"deliverable.json", "SHA256SUMS", "sta/metrics.json"} <= names
    assert any(name.startswith("artifacts/STA/") for name in names)
    assert '"STA_RESULT"' in inner
    assert '"wns": -0.52' in metrics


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


def test_run_without_metrics_cannot_be_published(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    repository.runs[run.id] = replace(repository.runs[run.id], metrics=None)

    body = publish(client, run.id, expected=409)

    assert "metrics" in body["detail"]


def test_missing_upstream_bundle_blocks_publish(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    del storage.objects[BUNDLE_KEY]

    publish(client, run.id, expected=409)


def test_get_release_returns_envelope(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)
    envelope = publish(client, run.id)

    response = client.get(
        f"/api/v1/sta/runs/{run.id}/release", headers=auth_headers()
    )

    assert response.status_code == 200
    assert response.json()["deliverable_id"] == envelope["deliverable_id"]


def test_list_artifacts_returns_rows(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)

    response = client.get(
        f"/api/v1/sta/runs/{run.id}/artifacts", headers=auth_headers()
    )

    assert response.status_code == 200
    assert {item["kind"] for item in response.json()} == {
        "LOG",
        "REPORT",
        "SCRIPT",
    }


def test_publish_rejects_a_tampered_input_hash(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    inputs = recorded_inputs()
    inputs["netlist"] = {**inputs["netlist"], "sha256": "0" * 64}
    repository.runs[run.id] = replace(run, inputs=inputs)

    body = publish(client, run.id, expected=409)

    assert "recorded SHA-256" in body["detail"]


def test_publish_rejects_a_run_without_recorded_inputs(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    repository.runs[run.id] = replace(run, inputs=None)

    body = publish(client, run.id, expected=409)

    assert "no recorded inputs" in body["detail"]
