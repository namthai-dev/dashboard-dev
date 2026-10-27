from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from services.auth_service.security import create_access_token
from services.project_service.apps.errors import ProjectNameAlreadyExists
from services.project_service.bootstrap import create_app
from services.project_service.domains.project import Project
from services.project_service.interfaces.http.dependencies import get_project_repository
from services.project_service.settings import AUTH_ALGORITHM, AUTH_SECRET_KEY

USER_ID = uuid4()


class FakeProjectRepository:
    """In-memory project repository for API tests."""

    def __init__(self) -> None:
        self.projects: list[Project] = []

    async def add(
        self, name: str, description: str | None, created_by_user_id: UUID
    ) -> Project:
        if await self.get_by_name(name) is not None:
            raise ProjectNameAlreadyExists

        project = Project(
            id=uuid4(),
            name=name,
            description=description,
            created_by_user_id=created_by_user_id,
            created_at=datetime.now(UTC),
        )
        self.projects.append(project)
        return project

    async def list_all(self) -> list[Project]:
        return list(self.projects)

    async def get_by_id(self, project_id: UUID) -> Project | None:
        return next(
            (project for project in self.projects if project.id == project_id), None
        )

    async def get_by_name(self, name: str) -> Project | None:
        return next(
            (project for project in self.projects if project.name == name), None
        )


@pytest.fixture
def fake_repository() -> FakeProjectRepository:
    return FakeProjectRepository()


@pytest.fixture
def client(fake_repository: FakeProjectRepository) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_project_repository] = lambda: fake_repository
    return TestClient(app)


@pytest.fixture
def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(USER_ID)}"}


def test_create_project_uses_token_subject(client, headers) -> None:
    response = client.post(
        "/api/v1/projects",
        json={"name": "  Aurora  ", "description": "First chip"},
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Aurora"
    assert body["created_by_user_id"] == str(USER_ID)
    assert body["description"] == "First chip"


def test_duplicate_project_name_is_409(client, headers) -> None:
    client.post("/api/v1/projects", json={"name": "Aurora"}, headers=headers)
    response = client.post("/api/v1/projects", json={"name": "Aurora"}, headers=headers)
    assert response.status_code == 409


def test_list_and_get_project(client, headers) -> None:
    created = client.post("/api/v1/projects", json={"name": "Aurora"}, headers=headers)
    project_id = created.json()["id"]

    assert client.get("/api/v1/projects", headers=headers).json()[0]["id"] == project_id
    assert client.get(f"/api/v1/projects/{project_id}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/projects/{uuid4()}", headers=headers).status_code == 404


def test_projects_require_jwt(client) -> None:
    assert client.get("/api/v1/projects").status_code == 401
    assert client.post("/api/v1/projects", json={"name": "Aurora"}).status_code == 401


def test_blank_project_name_is_422(client, headers) -> None:
    response = client.post(
        "/api/v1/projects", json={"name": "   "}, headers=headers
    )
    assert response.status_code == 422


def test_token_minted_by_auth_service_is_accepted(client) -> None:
    token = create_access_token(USER_ID)

    response = client.get(
        "/api/v1/projects", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200


def test_projects_reject_bad_signature(client) -> None:
    token = jwt.encode(
        {
            "sub": str(USER_ID),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        "not-the-shared-secret-but-long-enough",
        algorithm=AUTH_ALGORITHM,
    )

    response = client.get(
        "/api/v1/projects", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401


def test_projects_reject_expired_token(client) -> None:
    token = jwt.encode(
        {
            "sub": str(USER_ID),
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        AUTH_SECRET_KEY,
        algorithm=AUTH_ALGORITHM,
    )

    response = client.get(
        "/api/v1/projects", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"exp": datetime.now(UTC) + timedelta(minutes=5)},
        {"sub": "not-a-uuid", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        {"sub": 123, "exp": datetime.now(UTC) + timedelta(minutes=5)},
    ],
    ids=["missing-sub", "malformed-sub", "numeric-sub"],
)
def test_projects_reject_tokens_with_invalid_subject(client, payload) -> None:
    token = jwt.encode(payload, AUTH_SECRET_KEY, algorithm=AUTH_ALGORITHM)

    response = client.get(
        "/api/v1/projects", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401
