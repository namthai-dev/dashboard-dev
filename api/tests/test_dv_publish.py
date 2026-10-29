import hashlib
import io
import zipfile
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.dv_service.bootstrap import create_app
from services.dv_service.domains.entities import (
    ArtifactKind,
    DvRunArtifact,
    DvTestStatus,
    RunStatus,
)
from services.dv_service.interfaces.http.dependencies import (
    get_dv_run_repository,
    get_dv_storage,
)
from tests.conftest import auth_headers
from tests.dv_fakes import FakeDvRunRepository, FakeDvStorage

BUNDLE_KEY = "deliverables/upstream/bundle.zip"
SOURCES = {
    "project.yaml": b"name: counter\n",
    "src/rtl/counter.v": b"module counter; endmodule\n",
    "src/tb/counter_tb.sv": b"module counter_tb; endmodule\n",
}


def build_bundle(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def seed_publishable(
    repository: FakeDvRunRepository, storage: FakeDvStorage
):
    """Seed a succeeded run with passing tests and their artifacts."""
    data = build_bundle(SOURCES)
    storage.seed_object(BUNDLE_KEY, data)
    run = repository.seed_run(status=RunStatus.SUCCEEDED)
    run = replace(
        run,
        bundle_key=BUNDLE_KEY,
        bundle_sha256=hashlib.sha256(data).hexdigest(),
        bundle_size_bytes=len(data),
    )
    repository.runs[run.id] = run

    test = repository.seed_tests(run.id, ["counter_tb"])[0]
    log_id, vcd_id = uuid4(), uuid4()
    for artifact_id, kind, filename, payload in (
        (log_id, ArtifactKind.LOG, "counter_tb-log.txt", b"passed\n"),
        (vcd_id, ArtifactKind.VCD, "counter_tb-wave.vcd", b"$end$\n"),
    ):
        key = f"dv/runs/{run.id}/artifacts/{artifact_id}/{filename}"
        storage.seed_object(key, payload)
        repository.artifacts[artifact_id] = DvRunArtifact(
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
    repository.tests_by_run[run.id] = [
        replace(
            test,
            status=DvTestStatus.PASS,
            exit_code=0,
            log_artifact_id=log_id,
            vcd_artifact_id=vcd_id,
        )
    ]
    return run


@pytest.fixture
def repository() -> FakeDvRunRepository:
    return FakeDvRunRepository()


@pytest.fixture
def storage() -> FakeDvStorage:
    return FakeDvStorage()


@pytest.fixture
def client(
    repository: FakeDvRunRepository, storage: FakeDvStorage
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_dv_run_repository] = lambda: repository
    app.dependency_overrides[get_dv_storage] = lambda: storage
    return TestClient(app)


def publish(client: TestClient, run_id, expected_status: int = 201) -> dict:
    response = client.post(
        f"/api/v1/dv/runs/{run_id}/publish", headers=auth_headers()
    )
    assert response.status_code == expected_status, response.text
    return response.json()


def test_publish_records_dv_result_envelope(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)

    envelope = publish(client, run.id)

    assert envelope["contract_version"] == 1
    assert envelope["deliverable_kind"] == "DV_RESULT"
    assert envelope["produced_by_stage"] == "DV"
    assert envelope["produced_by_service"] == "dv_service"
    assert envelope["project_id"] == str(run.project_id)
    assert envelope["source_revision_id"] == str(run.deliverable_id)
    assert envelope["evidence"]["counts"] == {
        "total": 1,
        "passed": 1,
        "failed": 0,
    }
    assert envelope["evidence"]["tests"][0]["name"] == "counter_tb"
    assert envelope["evidence"]["tests"][0]["status"] == "PASS"

    stored = storage.objects[envelope["bundle"]["object_key"]]
    assert envelope["bundle"]["sha256"] == hashlib.sha256(stored).hexdigest()
    assert envelope["bundle"]["size_bytes"] == len(stored)

    with zipfile.ZipFile(io.BytesIO(stored)) as archive:
        names = set(archive.namelist())
        results = archive.read("dv/results.json").decode()
        inner = archive.read("deliverable.json").decode()

    assert {"deliverable.json", "SHA256SUMS", "dv/results.json"} <= names
    assert {"project.yaml", "src/rtl/counter.v", "src/tb/counter_tb.sv"} <= names
    assert any(name.startswith("artifacts/counter_tb/") for name in names)
    assert '"counts"' in results
    assert '"DV_RESULT"' in inner


def test_publish_is_idempotent(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)

    first = publish(client, run.id)
    uploads = len(storage.objects)
    second = publish(client, run.id, expected_status=200)

    assert second["deliverable_id"] == first["deliverable_id"]
    assert len(storage.objects) == uploads
    assert len(repository.releases) == 1


def test_failed_run_cannot_be_published(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)
    repository.runs[run.id] = replace(run, status=RunStatus.FAILED)

    body = publish(client, run.id, expected_status=409)

    assert "succeeded" in body["detail"]


def test_run_without_tests_cannot_be_published(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    repository.tests_by_run[run.id] = []

    body = publish(client, run.id, expected_status=409)

    assert "no test results" in body["detail"]


def test_run_with_a_failing_test_cannot_be_published(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    repository.tests_by_run[run.id] = [
        replace(repository.tests_by_run[run.id][0], status=DvTestStatus.FAIL)
    ]

    body = publish(client, run.id, expected_status=409)

    assert "Every testcase must pass" in body["detail"]


def test_missing_upstream_bundle_cannot_be_published(
    client, repository, storage
) -> None:
    run = seed_publishable(repository, storage)
    del storage.objects[BUNDLE_KEY]

    publish(client, run.id, expected_status=409)


def test_publish_missing_run_is_404(client) -> None:
    response = client.post(
        f"/api/v1/dv/runs/{uuid4()}/publish", headers=auth_headers()
    )

    assert response.status_code == 404


def test_get_release_returns_envelope(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)
    envelope = publish(client, run.id)

    response = client.get(
        f"/api/v1/dv/runs/{run.id}/release", headers=auth_headers()
    )

    assert response.status_code == 200
    assert response.json()["deliverable_id"] == envelope["deliverable_id"]


def test_get_release_before_publish_is_409(client, repository, storage) -> None:
    run = seed_publishable(repository, storage)

    response = client.get(
        f"/api/v1/dv/runs/{run.id}/release", headers=auth_headers()
    )

    assert response.status_code == 409
