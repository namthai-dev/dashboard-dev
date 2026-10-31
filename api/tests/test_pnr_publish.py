import hashlib
import io
import zipfile
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.pnr_service.bootstrap import create_app
from services.pnr_service.domains.entities import (
    ArtifactKind,
    PnrRunArtifact,
    RunStatus,
)
from services.pnr_service.interfaces.http.dependencies import (
    get_pnr_run_repository,
    get_pnr_storage,
)
from tests.conftest import auth_headers
from tests.pnr_fakes import FakePnrRunRepository, FakePnrStorage

BUNDLE_KEY = "deliverables/sta/bundle.zip"
SDC = b"create_clock -name clk -period 10 [get_ports clk]\n"
UPSTREAM = {
    "project.yaml": b"name: counter\ntop_module: counter\n",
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
        "top_module": "counter",
    }
METRICS = {
    "die_area": 1234.5,
    "utilization": 32.5,
    "drc_violations": 3,
    "wns": -0.12,
    "tns": -0.12,
    "clock_period": 10.0,
}


def build_zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def seed_publishable(repository: FakePnrRunRepository, storage: FakePnrStorage):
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
        (ArtifactKind.DEF, "pnr.def", b"DEF\n"),
        (ArtifactKind.GDS, "pnr.gds", b"GDS"),
        (ArtifactKind.LOG, "openroad.log", b"flow log\n"),
        (ArtifactKind.REPORT, "timing.rpt", b"slack (VIOLATED) -0.120\n"),
        (ArtifactKind.DRC, "drc.rpt", b"violations = 3\n"),
        (ArtifactKind.SCRIPT, "flow.tcl", b"# flow\n"),
    ):
        artifact_id = uuid4()
        key = f"pnr/runs/{run.id}/artifacts/{artifact_id}/{filename}"
        storage.seed_object(key, payload)
        repository.artifacts[artifact_id] = PnrRunArtifact(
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
def repository() -> FakePnrRunRepository:
    return FakePnrRunRepository()


@pytest.fixture
def storage() -> FakePnrStorage:
    return FakePnrStorage()


@pytest.fixture
def client(
    repository: FakePnrRunRepository, storage: FakePnrStorage
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_pnr_run_repository] = lambda: repository
    app.dependency_overrides[get_pnr_storage] = lambda: storage
    return TestClient(app)


def publish(client: TestClient, run_id, expected: int = 201) -> dict:
    response = client.post(
        f"/api/v1/pnr/runs/{run_id}/publish", headers=auth_headers()
    )
    assert response.status_code == expected, response.text
    return response.json()


def test_publish_records_pnr_result(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)

    envelope = publish(client, run.id)

    assert envelope["deliverable_kind"] == "PNR_RESULT"
    assert envelope["produced_by_stage"] == "PNR"
    assert envelope["produced_by_service"] == "pnr_service"
    assert envelope["evidence"]["metrics"] == METRICS
    assert envelope["evidence"]["inputs"] == recorded_inputs()
    assert len(envelope["evidence"]["artifacts"]) == 6

    stored = storage.objects[envelope["bundle"]["object_key"]]
    assert envelope["bundle"]["sha256"] == hashlib.sha256(stored).hexdigest()
    with zipfile.ZipFile(io.BytesIO(stored)) as archive:
        names = set(archive.namelist())
        inner = archive.read("deliverable.json").decode()
        metrics = archive.read("pnr/metrics.json").decode()

    assert {"project.yaml", "src/rtl/counter.v", "synthesis/netlist.json"} <= names
    assert {"deliverable.json", "SHA256SUMS", "pnr/metrics.json"} <= names
    assert any(name.startswith("artifacts/PNR/") for name in names)
    assert '"PNR_RESULT"' in inner
    assert '"die_area": 1234.5' in metrics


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
        f"/api/v1/pnr/runs/{run.id}/release", headers=auth_headers()
    )

    assert response.status_code == 200
    assert response.json()["deliverable_id"] == envelope["deliverable_id"]


def test_list_artifacts_returns_rows(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)

    response = client.get(
        f"/api/v1/pnr/runs/{run.id}/artifacts", headers=auth_headers()
    )

    assert response.status_code == 200
    assert {item["kind"] for item in response.json()} == {
        "DEF",
        "GDS",
        "LOG",
        "REPORT",
        "DRC",
        "SCRIPT",
    }


def test_publish_rejects_a_top_module_that_does_not_match(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    inputs = recorded_inputs()
    inputs["top_module"] = "other"
    repository.runs[run.id] = replace(run, inputs=inputs)

    body = publish(client, run.id, expected=409)

    assert "top module" in body["detail"]


def test_publish_rejects_a_tampered_input_hash(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    inputs = recorded_inputs()
    inputs["constraints"] = {**inputs["constraints"], "sha256": "0" * 64}
    repository.runs[run.id] = replace(run, inputs=inputs)

    body = publish(client, run.id, expected=409)

    assert "recorded SHA-256" in body["detail"]
