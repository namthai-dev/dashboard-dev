from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from services.auth_service.security import create_access_token
from services.sta_service.bootstrap import create_app
from services.sta_service.domains.entities import RunStatus
from services.sta_service.interfaces.http.dependencies import (
    get_sta_run_repository,
)
from tests.conftest import auth_headers
from tests.sta_fakes import FakeStaRunRepository

USER_ID = UUID("00000000-0000-0000-0000-000000000034")
_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def repository() -> FakeStaRunRepository:
    return FakeStaRunRepository()


@pytest.fixture
def client(repository: FakeStaRunRepository) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_sta_run_repository] = lambda: repository
    return TestClient(app)


def create_payload() -> dict:
    return {
        "project_id": str(uuid4()),
        "handoff_id": str(uuid4()),
        "deliverable_id": str(uuid4()),
        "netlist_artifact_id": str(uuid4()),
        "constraints_artifact_id": str(uuid4()),
        "corner": "tt_025C_1v80",
    }


def test_create_run_is_queued(client, repository) -> None:
    payload = create_payload()

    response = client.post(
        "/api/v1/sta/runs", json=payload, headers=auth_headers()
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "QUEUED"
    assert body["version"] == 1
    assert body["corner"] == "tt_025C_1v80"
    assert body["netlist_artifact_id"] == payload["netlist_artifact_id"]
    assert body["metrics"] is None
    assert repository.runs


def test_create_run_requires_corner(client) -> None:
    payload = create_payload()
    payload["corner"] = "  "

    response = client.post(
        "/api/v1/sta/runs", json=payload, headers=auth_headers()
    )

    assert response.status_code == 422


def test_get_and_list_runs(client, repository) -> None:
    project_id = uuid4()
    first = repository.seed_run(project_id=project_id)
    second = repository.seed_run(project_id=project_id)
    repository.seed_run()

    fetched = client.get(f"/api/v1/sta/runs/{first.id}", headers=auth_headers())
    listed = client.get(
        f"/api/v1/sta/runs?project_id={project_id}", headers=auth_headers()
    )

    assert fetched.status_code == 200
    assert fetched.json()["id"] == str(first.id)
    assert [item["id"] for item in listed.json()] == [
        str(second.id),
        str(first.id),
    ]


def test_get_missing_run_is_404(client) -> None:
    response = client.get(f"/api/v1/sta/runs/{uuid4()}", headers=auth_headers())

    assert response.status_code == 404


def test_cancel_queued_run(client, repository) -> None:
    run = repository.seed_run()

    response = client.post(
        f"/api/v1/sta/runs/{run.id}/cancel", headers=auth_headers()
    )

    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"
    assert response.json()["version"] == 2


@pytest.mark.parametrize(
    "run_status",
    [
        RunStatus.RUNNING,
        RunStatus.SUCCEEDED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    ],
)
def test_cancel_non_queued_run_is_409(client, repository, run_status) -> None:
    run = repository.seed_run(status=run_status)

    response = client.post(
        f"/api/v1/sta/runs/{run.id}/cancel", headers=auth_headers()
    )

    assert response.status_code == 409


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/api/v1/sta/runs"),
        ("get", "/api/v1/sta/runs"),
        ("get", "/api/v1/sta/runs/00000000-0000-0000-0000-000000000001"),
        (
            "post",
            "/api/v1/sta/runs/00000000-0000-0000-0000-000000000001/cancel",
        ),
    ],
)
def test_endpoints_require_token(client, method, path) -> None:
    response = getattr(client, method)(path)

    assert response.status_code == 401


def test_token_minted_by_auth_service_is_accepted(client) -> None:
    response = client.get(
        "/api/v1/sta/runs",
        params={"project_id": str(uuid4())},
        headers={"Authorization": f"Bearer {create_access_token(USER_ID)}"},
    )

    assert response.status_code == 200
