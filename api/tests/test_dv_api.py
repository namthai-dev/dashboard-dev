from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from services.auth_service.security import create_access_token
from services.dv_service.bootstrap import create_app
from services.dv_service.domains.entities import DvRun, RunStatus
from services.dv_service.interfaces.http.dependencies import get_dv_run_repository
from tests.conftest import auth_headers

USER_ID = UUID("00000000-0000-0000-0000-000000000020")
_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


class FakeDvRunRepository:
    """In-memory DV run repository implementing the port."""

    def __init__(self) -> None:
        self.runs: dict[UUID, DvRun] = {}
        self._tick = 0

    def _now(self) -> datetime:
        self._tick += 1
        return _EPOCH + timedelta(seconds=self._tick)

    def seed_run(
        self,
        status: RunStatus = RunStatus.QUEUED,
        project_id: UUID | None = None,
    ) -> DvRun:
        """Insert a run directly and return it."""
        now = self._now()
        run = DvRun(
            id=uuid4(),
            project_id=project_id or uuid4(),
            handoff_id=uuid4(),
            deliverable_id=uuid4(),
            status=status,
            error_message=None,
            version=1,
            created_by_user_id=USER_ID,
            created_at=now,
            updated_at=now,
        )
        self.runs[run.id] = run
        return run

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        created_by_user_id: UUID,
    ) -> DvRun:
        now = self._now()
        run = DvRun(
            id=run_id,
            project_id=project_id,
            handoff_id=handoff_id,
            deliverable_id=deliverable_id,
            status=RunStatus.QUEUED,
            error_message=None,
            version=1,
            created_by_user_id=created_by_user_id,
            created_at=now,
            updated_at=now,
        )
        self.runs[run_id] = run
        return run

    async def get(self, run_id: UUID) -> DvRun | None:
        return self.runs.get(run_id)

    async def list_for_project(self, project_id: UUID) -> list[DvRun]:
        selected = [
            run for run in self.runs.values() if run.project_id == project_id
        ]
        return sorted(
            selected, key=lambda run: (run.created_at, run.id), reverse=True
        )

    async def cancel_queued(self, run_id: UUID) -> DvRun | None:
        run = self.runs.get(run_id)
        if run is None or run.status is not RunStatus.QUEUED:
            return None
        cancelled = replace(
            run,
            status=RunStatus.CANCELLED,
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = cancelled
        return cancelled


@pytest.fixture
def repository() -> FakeDvRunRepository:
    return FakeDvRunRepository()


@pytest.fixture
def client(repository: FakeDvRunRepository) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_dv_run_repository] = lambda: repository
    return TestClient(app)


def test_create_run_is_queued(client, repository) -> None:
    project_id = uuid4()
    handoff_id = uuid4()
    deliverable_id = uuid4()

    response = client.post(
        "/api/v1/dv/runs",
        json={
            "project_id": str(project_id),
            "handoff_id": str(handoff_id),
            "deliverable_id": str(deliverable_id),
        },
        headers=auth_headers(),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "QUEUED"
    assert body["version"] == 1
    assert body["project_id"] == str(project_id)
    assert body["handoff_id"] == str(handoff_id)
    assert body["deliverable_id"] == str(deliverable_id)
    assert body["error_message"] is None
    assert repository.runs


def test_get_run_returns_it(client, repository) -> None:
    run = repository.seed_run()

    response = client.get(f"/api/v1/dv/runs/{run.id}", headers=auth_headers())

    assert response.status_code == 200
    assert response.json()["id"] == str(run.id)


def test_get_missing_run_is_404(client) -> None:
    response = client.get(f"/api/v1/dv/runs/{uuid4()}", headers=auth_headers())

    assert response.status_code == 404


def test_list_runs_scopes_to_project(client, repository) -> None:
    project_id = uuid4()
    first = repository.seed_run(project_id=project_id)
    second = repository.seed_run(project_id=project_id)
    repository.seed_run()

    response = client.get(
        f"/api/v1/dv/runs?project_id={project_id}", headers=auth_headers()
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [
        str(second.id),
        str(first.id),
    ]


def test_cancel_queued_run(client, repository) -> None:
    run = repository.seed_run()

    response = client.post(
        f"/api/v1/dv/runs/{run.id}/cancel", headers=auth_headers()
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
        f"/api/v1/dv/runs/{run.id}/cancel", headers=auth_headers()
    )

    assert response.status_code == 409


def test_cancel_missing_run_is_404(client) -> None:
    response = client.post(
        f"/api/v1/dv/runs/{uuid4()}/cancel", headers=auth_headers()
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/api/v1/dv/runs"),
        ("get", "/api/v1/dv/runs"),
        ("get", "/api/v1/dv/runs/00000000-0000-0000-0000-000000000001"),
        (
            "post",
            "/api/v1/dv/runs/00000000-0000-0000-0000-000000000001/cancel",
        ),
    ],
)
def test_endpoints_require_token(client, method, path) -> None:
    response = getattr(client, method)(path)

    assert response.status_code == 401


def test_token_minted_by_auth_service_is_accepted(client) -> None:
    response = client.get(
        "/api/v1/dv/runs",
        params={"project_id": str(uuid4())},
        headers={"Authorization": f"Bearer {create_access_token(USER_ID)}"},
    )

    assert response.status_code == 200


@pytest.mark.parametrize("run_status", list(RunStatus))
def test_only_queued_runs_can_be_cancelled(run_status) -> None:
    run = DvRun(
        id=uuid4(),
        project_id=uuid4(),
        handoff_id=uuid4(),
        deliverable_id=uuid4(),
        status=run_status,
        error_message=None,
        version=1,
        created_by_user_id=USER_ID,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    assert run.can_cancel is (run_status is RunStatus.QUEUED)
