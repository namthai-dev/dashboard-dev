from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from fastapi.testclient import TestClient

from services.auth_service.apps.errors import EmailAlreadyRegistered
from services.auth_service.bootstrap import create_app
from services.auth_service.domains.user import User
from services.auth_service.interfaces.http.dependencies import get_user_repository
from services.auth_service.security import ALGORITHM, SECRET_KEY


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

    async def get_by_ids(self, user_ids: list[UUID]) -> list[User]:
        by_id = {user.id: user for user in self.users.values()}
        return [by_id[user_id] for user_id in user_ids if user_id in by_id]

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


def auth_headers(client: TestClient) -> dict[str, str]:
    token = register(client).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_malformed_sub_is_rejected() -> None:
    client, _ = create_client()
    token = jwt.encode(
        {"sub": "not-a-uuid", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        SECRET_KEY,
        algorithm=ALGORITHM,
    )
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401


def test_missing_sub_is_rejected() -> None:
    client, _ = create_client()
    token = jwt.encode(
        {"exp": datetime.now(UTC) + timedelta(minutes=5)},
        SECRET_KEY,
        algorithm=ALGORITHM,
    )
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401


def test_lookup_user_by_id() -> None:
    client, _ = create_client()
    headers = auth_headers(client)
    user_id = client.get("/api/v1/auth/me", headers=headers).json()["id"]

    response = client.get(f"/api/v1/auth/users/{user_id}", headers=headers)

    assert response.status_code == 200
    assert response.json() == {"id": user_id, "email": "ada@example.com"}


def test_lookup_user_by_email_is_case_insensitive() -> None:
    client, _ = create_client()
    headers = auth_headers(client)

    response = client.get(
        "/api/v1/auth/users/lookup",
        params={"email": "ADA@Example.com"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["email"] == "ada@example.com"


def test_batch_lookup_preserves_request_order_and_omits_unknown() -> None:
    client, _ = create_client()
    first = auth_headers(client)
    second_token = register(client, email="grace@example.com").json()["access_token"]
    second = {"Authorization": f"Bearer {second_token}"}
    first_id = client.get("/api/v1/auth/me", headers=first).json()["id"]
    second_id = client.get("/api/v1/auth/me", headers=second).json()["id"]

    response = client.get(
        "/api/v1/auth/users",
        params=[("ids", second_id), ("ids", first_id), ("ids", str(uuid4()))],
        headers=first,
    )

    assert response.status_code == 200
    assert [user["id"] for user in response.json()] == [second_id, first_id]


def test_user_lookups_require_a_token() -> None:
    client, _ = create_client()

    assert client.get(f"/api/v1/auth/users/{uuid4()}").status_code == 401
    assert client.get("/api/v1/auth/users/lookup", params={"email": "a@b.co"}).status_code == 401
