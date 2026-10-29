from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from services.dft_service.bootstrap import create_app
from services.dft_service.domains.entities import RunStatus
from services.dft_service.interfaces.http.dependencies import (
    get_dft_repository,
    get_dft_storage,
    get_max_artifact_bytes,
)
from tests.conftest import auth_headers
from tests.dft_fakes import FakeDftRepository, FakeDftStorage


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


def create_run(client: TestClient, project_id: UUID | None = None) -> dict:
    response = client.post(
        "/api/v1/dft/runs",
        json={
            "project_id": str(project_id or uuid4()),
            "handoff_id": str(uuid4()),
            "deliverable_id": str(uuid4()),
        },
        headers=auth_headers(),
    )
    assert response.status_code == 201
    return response.json()


def patch_run(
    client: TestClient, run_id, body: dict, expected: int = 200
) -> dict:
    response = client.patch(
        f"/api/v1/dft/runs/{run_id}", json=body, headers=auth_headers()
    )
    assert response.status_code == expected, response.text
    return response.json()


def upload(
    client: TestClient,
    run_id,
    kind: str = "SCAN_REPORT",
    data: bytes = b"scan chain report\n",
    filename: str = "scan.rpt",
    expected: int = 201,
) -> dict:
    response = client.post(
        f"/api/v1/dft/runs/{run_id}/artifacts",
        data={"kind": kind},
        files={"file": (filename, data, "text/plain")},
        headers=auth_headers(),
    )
    assert response.status_code == expected, response.text
    return response.json()


def test_create_run_is_draft(client, repository) -> None:
    project_id = uuid4()

    body = create_run(client, project_id)

    assert body["status"] == "DRAFT"
    assert body["version"] == 1
    assert body["summary"] is None
    assert body["project_id"] == str(project_id)
    assert repository.runs


def test_get_and_list_runs(client, repository) -> None:
    project_id = uuid4()
    first = repository.seed_run(project_id=project_id)
    second = repository.seed_run(project_id=project_id)

    fetched = client.get(f"/api/v1/dft/runs/{first.id}", headers=auth_headers())
    listed = client.get(
        f"/api/v1/dft/runs?project_id={project_id}", headers=auth_headers()
    )

    assert fetched.status_code == 200
    assert fetched.json()["id"] == str(first.id)
    assert [item["id"] for item in listed.json()] == [
        str(second.id),
        str(first.id),
    ]


def test_get_missing_run_is_404(client) -> None:
    response = client.get(f"/api/v1/dft/runs/{uuid4()}", headers=auth_headers())

    assert response.status_code == 404


def test_patch_advances_status_and_summary(client) -> None:
    run = create_run(client)

    started = patch_run(client, run["id"], {"status": "RUNNING"})
    assert started["status"] == "RUNNING"
    assert started["version"] == 2

    summary = {
        "scan_chains": 4,
        "coverage": 0.98,
        "patterns": 1200,
        "tool": "Tessent 2024.1",
    }
    finished = patch_run(
        client, run["id"], {"status": "SUCCEEDED", "summary": summary}
    )
    assert finished["status"] == "SUCCEEDED"
    assert finished["summary"] == summary
    assert finished["version"] == 3


@pytest.mark.parametrize(
    "start, target",
    [
        (RunStatus.SUCCEEDED, RunStatus.RUNNING),
        (RunStatus.FAILED, RunStatus.RUNNING),
        (RunStatus.CANCELLED, RunStatus.DRAFT),
        (RunStatus.DRAFT, RunStatus.SUCCEEDED),
    ],
)
def test_patch_rejects_illegal_transitions(client, repository, start, target) -> None:
    run = repository.seed_run(status=start)

    patch_run(client, run.id, {"status": target.value}, expected=409)


def test_patch_requires_a_change(client) -> None:
    run = create_run(client)

    patch_run(client, run["id"], {}, expected=422)


def test_patch_rejects_illegal_status_name(client) -> None:
    run = create_run(client)

    patch_run(client, run["id"], {"status": "DONE"}, expected=422)


def test_cancel_draft_and_running(client) -> None:
    draft = create_run(client)
    cancelled = client.post(
        f"/api/v1/dft/runs/{draft['id']}/cancel", headers=auth_headers()
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"

    running = create_run(client)
    patch_run(client, running["id"], {"status": "RUNNING"})
    cancelled_running = client.post(
        f"/api/v1/dft/runs/{running['id']}/cancel", headers=auth_headers()
    )
    assert cancelled_running.status_code == 200
    assert cancelled_running.json()["status"] == "CANCELLED"


def test_cancel_terminal_run_is_409(client, repository) -> None:
    run = repository.seed_run(status=RunStatus.SUCCEEDED)

    response = client.post(
        f"/api/v1/dft/runs/{run.id}/cancel", headers=auth_headers()
    )

    assert response.status_code == 409


def test_upload_artifact_checksums_and_lists(client, repository, storage) -> None:
    run = create_run(client)

    artifact = upload(client, run["id"])

    assert artifact["kind"] == "SCAN_REPORT"
    assert artifact["filename"] == "scan.rpt"
    assert artifact["size_bytes"] == len(b"scan chain report\n")
    assert artifact["sha256"]

    listed = client.get(
        f"/api/v1/dft/runs/{run['id']}/artifacts", headers=auth_headers()
    )
    assert [item["id"] for item in listed.json()] == [artifact["id"]]

    stored = next(iter(storage.objects.values()))
    assert stored == b"scan chain report\n"


def test_upload_rejects_unknown_kind(client) -> None:
    run = create_run(client)

    upload(client, run["id"], kind="MAGIC", expected=422)


def test_upload_rejects_empty_file(client) -> None:
    run = create_run(client)

    upload(client, run["id"], data=b"", expected=422)


def test_upload_rejects_oversized_file(repository, storage) -> None:
    app = create_app()
    app.dependency_overrides[get_dft_repository] = lambda: repository
    app.dependency_overrides[get_dft_storage] = lambda: storage
    app.dependency_overrides[get_max_artifact_bytes] = lambda: 4
    client = TestClient(app)
    run = create_run(client)

    upload(client, run["id"], data=b"too large", expected=413)


def test_upload_to_terminal_run_is_409(client, repository) -> None:
    run = repository.seed_run(status=RunStatus.SUCCEEDED)

    upload(client, run.id, expected=409)


def test_download_artifact(client) -> None:
    run = create_run(client)
    artifact = upload(client, run["id"], data=b"report body")

    response = client.get(
        f"/api/v1/dft/artifacts/{artifact['id']}/download",
        headers=auth_headers(),
    )

    assert response.status_code == 200
    assert response.content == b"report body"


def test_download_missing_artifact_is_404(client) -> None:
    response = client.get(
        f"/api/v1/dft/artifacts/{uuid4()}/download", headers=auth_headers()
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/api/v1/dft/runs"),
        ("get", "/api/v1/dft/runs"),
        ("get", "/api/v1/dft/runs/00000000-0000-0000-0000-000000000001"),
        ("post", "/api/v1/dft/runs/00000000-0000-0000-0000-000000000001/cancel"),
    ],
)
def test_endpoints_require_token(client, method, path) -> None:
    response = getattr(client, method)(path)

    assert response.status_code == 401
