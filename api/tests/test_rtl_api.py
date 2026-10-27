from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from services.auth_service.security import create_access_token
from services.rtl_service.bootstrap import create_app
from services.rtl_service.interfaces.http.dependencies import get_rtl_repository
from services.rtl_service.settings import AUTH_ALGORITHM, AUTH_SECRET_KEY
from tests.fakes import FakeRtlRepository

USER_ID = uuid4()


@pytest.fixture
def fake_repository() -> FakeRtlRepository:
    return FakeRtlRepository()


@pytest.fixture
def client(fake_repository: FakeRtlRepository) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_rtl_repository] = lambda: fake_repository
    return TestClient(app)


@pytest.fixture
def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(USER_ID)}"}


def create_module(
    client: TestClient,
    headers: dict[str, str],
    project_id=None,
    name: str = "alu",
    description: str | None = None,
) -> dict:
    response = client.post(
        f"/api/v1/projects/{project_id or uuid4()}/modules",
        json={"name": name, "description": description},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


def create_revision(
    client: TestClient,
    headers: dict[str, str],
    module_id: str,
    commit_id: str = "abc123",
) -> dict:
    response = client.post(
        f"/api/v1/modules/{module_id}/revisions",
        json={"commit_id": commit_id, "branch": "main", "source_files": ["rtl/alu.sv"]},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


def other_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(uuid4())}"}


def test_create_module_uses_token_subject(client, headers, fake_repository) -> None:
    response = client.post(
        f"/api/v1/projects/{uuid4()}/modules",
        json={"name": "alu"},
        headers=headers,
    )
    assert response.status_code == 201
    assert response.json()["owner_user_id"] == str(USER_ID)


def test_create_module_accepts_unknown_project_and_trims_name(client, headers) -> None:
    project_id = uuid4()

    response = client.post(
        f"/api/v1/projects/{project_id}/modules",
        json={"name": "  alu  ", "description": "Arithmetic unit"},
        headers=headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "alu"
    assert body["project_id"] == str(project_id)
    assert body["status"] == "ACTIVE"


def test_duplicate_module_name_is_409(client, headers) -> None:
    project_id = uuid4()
    create_module(client, headers, project_id)

    response = client.post(
        f"/api/v1/projects/{project_id}/modules",
        json={"name": "alu"},
        headers=headers,
    )

    assert response.status_code == 409


def test_list_modules_newest_first_and_unknown_project_is_empty(client, headers) -> None:
    project_id = uuid4()
    first = create_module(client, headers, project_id, name="first")
    second = create_module(client, headers, project_id, name="second")

    response = client.get(
        f"/api/v1/projects/{project_id}/modules", headers=headers
    )

    assert response.status_code == 200
    assert [module["id"] for module in response.json()] == [second["id"], first["id"]]
    assert client.get(
        f"/api/v1/projects/{uuid4()}/modules", headers=headers
    ).json() == []


def test_get_module_returns_200_or_404(client, headers) -> None:
    module = create_module(client, headers)

    assert (
        client.get(f"/api/v1/modules/{module['id']}", headers=headers).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/modules/{uuid4()}", headers=headers).status_code == 404
    )


def test_patch_by_owner_preserves_omitted_fields(client, headers) -> None:
    module = create_module(client, headers, description="old")

    response = client.patch(
        f"/api/v1/modules/{module['id']}",
        json={"status": "ARCHIVED"},
        headers=headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ARCHIVED"
    assert body["description"] == "old"


def test_patch_description_only_preserves_status(client, headers) -> None:
    module = create_module(client, headers, description="old")

    response = client.patch(
        f"/api/v1/modules/{module['id']}",
        json={"description": "new"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["description"] == "new"
    assert response.json()["status"] == "ACTIVE"


def test_patch_empty_body_returns_current_module(client, headers) -> None:
    module = create_module(client, headers, description="old")

    response = client.patch(
        f"/api/v1/modules/{module['id']}", json={}, headers=headers
    )

    assert response.status_code == 200
    assert response.json()["description"] == "old"
    assert response.json()["status"] == "ACTIVE"


def test_patch_by_non_owner_is_403(client, headers) -> None:
    module = create_module(client, headers)

    response = client.patch(
        f"/api/v1/modules/{module['id']}",
        json={"description": "hijacked"},
        headers=other_headers(),
    )

    assert response.status_code == 403


def test_patch_unknown_module_is_404(client, headers) -> None:
    response = client.patch(
        f"/api/v1/modules/{uuid4()}",
        json={"description": "x"},
        headers=headers,
    )

    assert response.status_code == 404


def test_archived_module_rejects_new_revision(client, headers) -> None:
    module = create_module(client, headers)
    client.patch(
        f"/api/v1/modules/{module['id']}",
        json={"status": "ARCHIVED"},
        headers=headers,
    )

    response = client.post(
        f"/api/v1/modules/{module['id']}/revisions",
        json={"commit_id": "abc123", "branch": "main"},
        headers=headers,
    )

    assert response.status_code == 409


def test_create_revision_returns_detail(client, headers) -> None:
    module = create_module(client, headers)

    response = client.post(
        f"/api/v1/modules/{module['id']}/revisions",
        json={
            "commit_id": "abc123",
            "branch": "main",
            "source_files": ["rtl/alu.sv"],
            "notes": "first cut",
        },
        headers=headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["module_id"] == module["id"]
    assert body["status"] == "OPEN"
    assert body["source_files"] == ["rtl/alu.sv"]
    assert body["notes"] == "first cut"
    assert body["created_by_user_id"] == str(USER_ID)


def test_duplicate_commit_is_409(client, headers) -> None:
    module = create_module(client, headers)
    create_revision(client, headers, module["id"], commit_id="abc123")

    response = client.post(
        f"/api/v1/modules/{module['id']}/revisions",
        json={"commit_id": "abc123", "branch": "main"},
        headers=headers,
    )

    assert response.status_code == 409


def test_create_revision_unknown_module_is_404(client, headers) -> None:
    response = client.post(
        f"/api/v1/modules/{uuid4()}/revisions",
        json={"commit_id": "abc123", "branch": "main"},
        headers=headers,
    )

    assert response.status_code == 404


def test_list_revisions_newest_first(client, headers) -> None:
    module = create_module(client, headers)
    first = create_revision(client, headers, module["id"], commit_id="first")
    second = create_revision(client, headers, module["id"], commit_id="second")

    response = client.get(
        f"/api/v1/modules/{module['id']}/revisions", headers=headers
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [second["id"], first["id"]]


def test_get_revision_returns_200_or_404(client, headers) -> None:
    module = create_module(client, headers)
    revision = create_revision(client, headers, module["id"])

    assert (
        client.get(
            f"/api/v1/revisions/{revision['id']}", headers=headers
        ).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/revisions/{uuid4()}", headers=headers).status_code == 404
    )


def test_batch_revisions_preserve_order_and_omit_unknown(
    client, headers, fake_repository
) -> None:
    ids = fake_repository.seed_revisions(3)
    response = client.get(
        "/api/v1/revisions",
        params=[("ids", str(ids[2])), ("ids", str(ids[0])), ("ids", str(uuid4()))],
        headers=headers,
    )
    assert [item["id"] for item in response.json()] == [str(ids[2]), str(ids[0])]


def test_batch_revisions_rejects_bad_id_counts(client, headers) -> None:
    too_many = [("ids", str(uuid4())) for _ in range(101)]

    assert client.get("/api/v1/revisions", headers=headers).status_code == 422
    assert (
        client.get(
            "/api/v1/revisions", params=too_many, headers=headers
        ).status_code
        == 422
    )


def test_seal_by_creator_returns_sealed(client, headers) -> None:
    module = create_module(client, headers)
    revision = create_revision(client, headers, module["id"])

    response = client.post(
        f"/api/v1/revisions/{revision['id']}/seal", headers=headers
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "SEALED"
    assert body["sealed_at"] is not None
    assert body["sealed_by_user_id"] == str(USER_ID)


def test_second_seal_is_409(client, headers) -> None:
    module = create_module(client, headers)
    revision = create_revision(client, headers, module["id"])
    client.post(f"/api/v1/revisions/{revision['id']}/seal", headers=headers)

    response = client.post(
        f"/api/v1/revisions/{revision['id']}/seal", headers=headers
    )

    assert response.status_code == 409


def test_seal_by_stranger_is_403(client, headers) -> None:
    other = other_headers()
    module = create_module(client, other)
    revision = create_revision(client, other, module["id"])

    response = client.post(
        f"/api/v1/revisions/{revision['id']}/seal", headers=headers
    )

    assert response.status_code == 403


def test_seal_unknown_revision_is_404(client, headers) -> None:
    response = client.post(f"/api/v1/revisions/{uuid4()}/seal", headers=headers)

    assert response.status_code == 404


def test_rtl_endpoints_require_token(client) -> None:
    assert (
        client.get(f"/api/v1/projects/{uuid4()}/modules").status_code == 401
    )
    assert client.post(
        f"/api/v1/projects/{uuid4()}/modules", json={"name": "alu"}
    ).status_code == 401


def test_bad_signature_is_rejected(client) -> None:
    token = jwt.encode(
        {
            "sub": str(USER_ID),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        "not-the-shared-secret-but-long-enough",
        algorithm=AUTH_ALGORITHM,
    )

    response = client.get(
        f"/api/v1/projects/{uuid4()}/modules",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_expired_token_is_rejected(client) -> None:
    token = jwt.encode(
        {
            "sub": str(USER_ID),
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        AUTH_SECRET_KEY,
        algorithm=AUTH_ALGORITHM,
    )

    response = client.get(
        f"/api/v1/projects/{uuid4()}/modules",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_token_minted_by_auth_service_is_accepted(client) -> None:
    token = create_access_token(USER_ID)

    response = client.get(
        f"/api/v1/projects/{uuid4()}/modules",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200


@pytest.mark.parametrize(
    "payload",
    [
        {"exp": datetime.now(UTC) + timedelta(minutes=5)},
        {"sub": "not-a-uuid", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        {"sub": 123, "exp": datetime.now(UTC) + timedelta(minutes=5)},
    ],
    ids=["missing-sub", "malformed-sub", "numeric-sub"],
)
def test_rtl_rejects_tokens_with_invalid_subject(client, payload) -> None:
    token = jwt.encode(payload, AUTH_SECRET_KEY, algorithm=AUTH_ALGORITHM)

    response = client.get(
        f"/api/v1/modules/{uuid4()}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
