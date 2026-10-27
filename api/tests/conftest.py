from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.auth_service.security import create_access_token
from services.hdl_service.bootstrap import create_app
from services.hdl_service.infras.storage import get_hdl_storage
from services.hdl_service.interfaces.http.dependencies import (
    get_hdl_repository,
    get_job_queue,
)
from tests.hdl_fakes import FakeHdlRepository, FakeHdlStorage, FakeJobQueue


@pytest.fixture
def repository():
    return FakeHdlRepository()


@pytest.fixture
def storage():
    return FakeHdlStorage()


@pytest.fixture
def queue():
    return FakeJobQueue()


@pytest.fixture
def client(repository, storage, queue):
    app = create_app()
    app.dependency_overrides[get_hdl_repository] = lambda: repository
    app.dependency_overrides[get_hdl_storage] = lambda: storage
    app.dependency_overrides[get_job_queue] = lambda: queue
    return TestClient(app)


def auth_headers() -> dict[str, str]:
    """Return an Authorization header for a fresh signed-in user."""
    token = create_access_token(uuid4())
    return {"Authorization": f"Bearer {token}"}


def create_workspace(client: TestClient, name: str = "cpu") -> str:
    """Create a workspace through the API and return its id."""
    response = client.post(
        f"/api/v1/projects/{uuid4()}/workspaces",
        json={"name": name},
        headers=auth_headers(),
    )
    assert response.status_code == 201
    return response.json()["id"]
