from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.auth_service.security import create_access_token
from services.hdl_service.bootstrap import create_app
from services.hdl_service.interfaces.http.dependencies import get_hdl_repository
from tests.hdl_fakes import FakeHdlRepository


@pytest.fixture
def repository():
    return FakeHdlRepository()


@pytest.fixture
def client(repository):
    app = create_app()
    app.dependency_overrides[get_hdl_repository] = lambda: repository
    return TestClient(app)


def auth_headers() -> dict[str, str]:
    token = create_access_token(uuid4())
    return {"Authorization": f"Bearer {token}"}


def test_create_and_list_workspaces(client):
    project_id = uuid4()
    created = client.post(
        f"/api/v1/projects/{project_id}/workspaces",
        json={"name": "cpu", "description": "Core"},
        headers=auth_headers(),
    )
    assert created.status_code == 201
    assert created.json()["project_id"] == str(project_id)

    listed = client.get(
        f"/api/v1/projects/{project_id}/workspaces", headers=auth_headers()
    )
    assert listed.status_code == 200
    assert [item["name"] for item in listed.json()] == ["cpu"]


def test_duplicate_name_conflicts(client):
    project_id = uuid4()
    headers = auth_headers()
    url = f"/api/v1/projects/{project_id}/workspaces"
    assert client.post(url, json={"name": "cpu"}, headers=headers).status_code == 201
    assert client.post(url, json={"name": "cpu"}, headers=headers).status_code == 409


def test_get_and_patch_workspace(client):
    project_id = uuid4()
    headers = auth_headers()
    created = client.post(
        f"/api/v1/projects/{project_id}/workspaces",
        json={"name": "cpu"},
        headers=headers,
    ).json()
    workspace_id = created["id"]

    patched = client.patch(
        f"/api/v1/workspaces/{workspace_id}",
        json={"top_module": "cpu_top", "simulation_top_module": "cpu_tb"},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["top_module"] == "cpu_top"
    assert patched.json()["latest_revision"] is None


def test_requires_auth(client):
    response = client.get(f"/api/v1/projects/{uuid4()}/workspaces")
    assert response.status_code == 401


def test_rejects_bad_signature(client):
    response = client.get(
        f"/api/v1/projects/{uuid4()}/workspaces",
        headers={"Authorization": "Bearer not-a-token"},
    )
    assert response.status_code == 401


def test_rejects_invalid_top_module(client):
    project_id = uuid4()
    headers = auth_headers()
    workspace_id = client.post(
        f"/api/v1/projects/{project_id}/workspaces",
        json={"name": "cpu"},
        headers=headers,
    ).json()["id"]
    response = client.patch(
        f"/api/v1/workspaces/{workspace_id}",
        json={"top_module": "not a module"},
        headers=headers,
    )
    assert response.status_code == 422
