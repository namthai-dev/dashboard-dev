from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.dv_service.bootstrap import create_app
from services.dv_service.domains.entities import (
    ArtifactKind,
    DvRunArtifact,
    DvTestStatus,
)
from services.dv_service.interfaces.http.dependencies import (
    get_dv_run_repository,
    get_dv_storage,
)
from tests.conftest import auth_headers
from tests.dv_fakes import FakeDvRunRepository, FakeDvStorage

VCD = b"$timescale 1ns $end\n$var reg 1 ! clk $end\n$enddefinitions $end\n#0\n0!\n"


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


def test_list_tests_returns_recorded_results(client, repository) -> None:
    run = repository.seed_run()
    tests = repository.seed_tests(run.id, ["counter_tb"])

    response = client.get(
        f"/api/v1/dv/runs/{run.id}/tests", headers=auth_headers()
    )

    assert response.status_code == 200
    body = response.json()
    assert [test["name"] for test in body] == ["counter_tb"]
    assert body[0]["status"] == DvTestStatus.PENDING.value
    assert body[0]["id"] == str(tests[0].id)


def test_list_tests_for_missing_run_is_404(client) -> None:
    response = client.get(
        f"/api/v1/dv/runs/{uuid4()}/tests", headers=auth_headers()
    )

    assert response.status_code == 404


def test_download_artifact_streams_content(client, repository, storage) -> None:
    run = repository.seed_run()
    artifact_key = f"dv/runs/{run.id}/artifacts/x/log.txt"
    storage.seed_object(artifact_key, b"test output\n")
    artifact = storage_artifact(repository, run.id, ArtifactKind.LOG, artifact_key)

    response = client.get(
        f"/api/v1/dv/run-artifacts/{artifact.id}/download",
        headers=auth_headers(),
    )

    assert response.status_code == 200
    assert response.content == b"test output\n"


def test_waveform_endpoint_parses_vcd(client, repository, storage) -> None:
    run = repository.seed_run()
    artifact_key = f"dv/runs/{run.id}/artifacts/x/wave.vcd"
    storage.seed_object(artifact_key, VCD)
    artifact = storage_artifact(repository, run.id, ArtifactKind.VCD, artifact_key)

    response = client.get(
        f"/api/v1/dv/run-artifacts/{artifact.id}/waveform",
        headers=auth_headers(),
    )

    assert response.status_code == 200
    assert response.json()["signals"][0]["name"] == "clk"


def test_waveform_endpoint_rejects_logs(client, repository, storage) -> None:
    run = repository.seed_run()
    artifact_key = f"dv/runs/{run.id}/artifacts/x/log.txt"
    storage.seed_object(artifact_key, b"log")
    artifact = storage_artifact(repository, run.id, ArtifactKind.LOG, artifact_key)

    response = client.get(
        f"/api/v1/dv/run-artifacts/{artifact.id}/waveform",
        headers=auth_headers(),
    )

    assert response.status_code == 415


def storage_artifact(
    repository: FakeDvRunRepository, run_id, kind, object_key: str
):
    """Insert an artifact row directly for endpoint tests."""
    artifact = DvRunArtifact(
        id=uuid4(),
        run_id=run_id,
        kind=kind,
        filename=object_key.rsplit("/", 1)[-1],
        content_type="text/plain",
        size_bytes=1,
        sha256="a" * 64,
        object_key=object_key,
        created_at=repository._now(),
    )
    repository.artifacts[artifact.id] = artifact
    return artifact
