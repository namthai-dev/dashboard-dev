from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from services.auth_service.apps.errors import EmailAlreadyRegistered
from services.auth_service.bootstrap import create_app
from services.auth_service.domains.user import User
from services.auth_service.interfaces.http.dependencies import get_user_repository


class FakeUserRepository:
    """In-memory user repository for API tests."""

    def __init__(self) -> None:
        self.users: dict[str, User] = {}

    async def get_by_email(self, email: str) -> User | None:
        return self.users.get(email)

    async def get_by_id(self, user_id: UUID) -> User | None:
        return next(
            (user for user in self.users.values() if user.id == user_id), None
        )

    async def add(self, email: str, password_hash: str) -> User:
        if email in self.users:
            raise EmailAlreadyRegistered

        user = User(
            id=uuid4(),
            email=email,
            password_hash=password_hash,
            created_at=datetime.now(UTC),
        )
        self.users[email] = user
        return user


def create_client() -> tuple[TestClient, FakeUserRepository]:
    repository = FakeUserRepository()
    app = create_app()
    app.dependency_overrides[get_user_repository] = lambda: repository
    return TestClient(app), repository


def register(
    client: TestClient, email: str = "ada@example.com", password: str = "correct horse"
) -> dict:
    return client.post(
        "/api/v1/auth/register", json={"email": email, "password": password}
    )


def test_register_hashes_password() -> None:
    client, repository = create_client()

    response = register(client, email="Ada@Example.com")

    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == "ada@example.com"
    assert "password_hash" not in body["user"]

    stored = repository.users["ada@example.com"]
    assert stored.password_hash != "correct horse"
    assert stored.password_hash.startswith("$argon2id$")


def test_register_rejects_duplicate_email() -> None:
    client, _ = create_client()
    register(client)

    response = register(client)

    assert response.status_code == 409


def test_login_and_me() -> None:
    client, _ = create_client()
    register(client)

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "ada@example.com", "password": "correct horse"},
    )

    assert login.status_code == 200
    token = login.json()["access_token"]

    me = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )

    assert me.status_code == 200
    assert me.json()["email"] == "ada@example.com"


def test_login_rejects_wrong_password() -> None:
    client, _ = create_client()
    register(client)

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "ada@example.com", "password": "wrong password"},
    )

    assert response.status_code == 401


def test_login_rejects_unknown_email() -> None:
    client, _ = create_client()

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "correct horse"},
    )

    assert response.status_code == 401


def test_me_requires_token() -> None:
    client, _ = create_client()

    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401


def test_me_rejects_invalid_token() -> None:
    client, _ = create_client()

    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-token"}
    )

    assert response.status_code == 401
