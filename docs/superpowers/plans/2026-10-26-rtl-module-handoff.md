# RTL Module Management and RTL-to-DV Handoff Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the issue #9 vertical slice: projects, RTL modules, immutable sealed revisions, MinIO artifacts, and an authorized RTL-to-DV handoff workflow with a dashboard UI.

**Architecture:** Three DDD/hexagonal services alongside the existing auth service. `project_service` owns projects, `rtl_service` owns modules/revisions/artifacts, `workflow_service` owns handoffs/events, and `auth_service` exposes user lookups. Services share no tables and make no synchronous cross-service calls; cross-service IDs are opaque UUIDs resolved by the browser.

**Tech Stack:** Python 3.13, uv, FastAPI, SQLAlchemy 2.x async, asyncpg, Alembic, MinIO Python SDK, pytest; React 19, TypeScript, react-router-dom 7, Webpack, plain CSS.

**Spec:** `docs/superpowers/specs/2026-10-26-rtl-module-handoff-design.md`

## Global Constraints

- Use `uv add` / `uv run`; never `pip`. Python `>=3.13`.
- Every endpoint is under `/api/v1` and requires `Authorization: Bearer <jwt>`.
- JWT contract: HS256, `sub` = user UUID string, `exp` required. Secret from `AUTH_SECRET_KEY`; default literal `dev-only-change-me-please-use-a-secure-key` in every service.
- Postgres schemas: `project`, `rtl`, `workflow`. One Alembic environment and version table per service (`alembic_version_project_service`, `alembic_version_rtl_service`, `alembic_version_workflow_service`).
- No foreign keys across schemas and no synchronous cross-service HTTP calls.
- Status columns are `varchar(16)` with explicit `CHECK` constraints; Python `StrEnum` is the source of truth.
- Artifact limit `MAX_ARTIFACT_BYTES = 104857600` (100 MiB). Object keys are server-generated (`rtl/artifacts/{artifact_id}`) and never exposed.
- No pagination. List endpoints return plain JSON arrays ordered newest-first unless stated otherwise.
- API errors use `{"detail": "<message>"}`; validation errors use FastAPI's 422 body.
- Backend line length is 100 and `ruff check .` must pass.
- Frontend: no new dependencies, hand-written CSS, `npm run lint` and `npm run build` must pass.
- Tests use fake repositories and `dependency_overrides`; integration tests are marked `integration` and skipped unless `RUN_INTEGRATION=1`.
- Create the feature branch before Task 1: `git switch -c rtl-module-handoff`.

## Review Focus

1. **Concurrent handoff decisions** — two accepts on the same SUBMITTED handoff must produce one 200 and one 409, with exactly one ACCEPTED event. Covered by Task 10's integration test and Task 9's fake-repo test.
2. **Oversized or empty uploads** — a 0-byte upload is 400; an upload over `MAX_ARTIFACT_BYTES` is 413 with no artifact row and no retained object. Covered by Task 4's use-case tests and Task 7's HTTP tests.
3. **Sealed revision mutation** — artifact upload to a SEALED revision is 409, a second seal is 409, and no endpoint can return a revision to OPEN. Covered by Task 4 and Task 6 tests.
4. **Malformed or expired JWTs** — missing `sub`, non-UUID `sub`, bad signature, and expired tokens are always 401, never 500, in every service. Covered by Task 1, Task 2, Task 6, and Task 9 contract tests.
5. **Dangling cross-service references** — a module with an unknown `project_id` and a handoff with an unknown `revision_id` or receiver are accepted and render as unavailable in the UI rather than crashing. Covered by Task 6 and Task 9 tests plus Task 16's manual walkthrough.

---

### Task 1: Auth service — strict JWT verification and user lookups

**Files:**
- Modify: `api/services/auth_service/security.py`
- Create: `api/services/auth_service/interfaces/http/dependencies.py`
- Modify: `api/services/auth_service/interfaces/http/router.py`
- Modify: `api/services/auth_service/apps/ports.py`
- Modify: `api/services/auth_service/infras/repository.py`
- Test: `api/tests/test_auth.py`

**Interfaces:**
- Produces: `get_current_user_id(credentials: HTTPAuthorizationCredentials | None) -> UUID`, `CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]`.
- Produces: `UserRepository.get_by_ids(user_ids: list[UUID]) -> list[User]`.
- Produces: `GET /api/v1/auth/users/{user_id}` → `UserResponse`; `GET /api/v1/auth/users/lookup?email=` → `UserResponse`; `GET /api/v1/auth/users?ids=` → `list[UserResponse]`.
- Consumes: existing `decode_access_token`, `UserRepository.get_by_email`/`get_by_id`.

- [ ] **Step 1: Write the failing tests**

Extend `FakeUserRepository` in `api/tests/test_auth.py` with:

```python
async def get_by_ids(self, user_ids: list[UUID]) -> list[User]:
    by_id = {user.id: user for user in self.users.values()}
    return [by_id[user_id] for user_id in user_ids if user_id in by_id]
```

Add these tests:

```python
import jwt
from datetime import UTC, datetime, timedelta

from services.auth_service.security import ALGORITHM, SECRET_KEY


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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd api && uv run pytest tests/test_auth.py -q`
Expected: FAIL — `AttributeError: 'FakeUserRepository' object has no attribute ...` or 404/500 for the new routes.

- [ ] **Step 3: Implement strict decoding and the lookups**

In `security.py`, change the decode call to:

```python
payload = jwt.decode(
    token,
    SECRET_KEY,
    algorithms=[ALGORITHM],
    options={"require": ["exp", "sub"]},
)
return UUID(payload["sub"])
```

Create `interfaces/http/dependencies.py`:

```python
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from services.auth_service.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user_id(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(bearer_scheme)
    ],
) -> UUID:
    """Return the authenticated user id or raise 401."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )
    try:
        return decode_access_token(credentials.credentials)
    except (jwt.InvalidTokenError, KeyError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        ) from error


CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]
```

Refactor `/me` in `router.py` to take `user_id: CurrentUserId` and keep the `get_by_id` existence check. Add, in this order:

```python
@router.get("/users/lookup", response_model=UserResponse)
async def lookup_user_by_email(
    repository: UserRepositoryDep,
    current_user_id: CurrentUserId,
    email: EmailStr,
) -> UserResponse:
    """Return the user with the exact email, or 404."""
    user = await repository.get_by_email(email.strip().lower())
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return UserResponse(id=user.id, email=user.email)


@router.get("/users", response_model=list[UserResponse])
async def lookup_users(
    repository: UserRepositoryDep,
    current_user_id: CurrentUserId,
    ids: Annotated[list[UUID], Query()] = [],
) -> list[UserResponse]:
    """Return the requested users in request order, omitting unknown ids."""
    if not 1 <= len(ids) <= 100:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide between 1 and 100 ids",
        )
    users = {user.id: user for user in await repository.get_by_ids(ids)}
    return [
        UserResponse(id=user.id, email=user.email)
        for user_id in ids
        if (user := users.get(user_id)) is not None
    ]


@router.get("/users/{user_id}", response_model=UserResponse)
async def lookup_user(
    repository: UserRepositoryDep,
    current_user_id: CurrentUserId,
    user_id: UUID,
) -> UserResponse:
    """Return the user with the id, or 404."""
    user = await repository.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return UserResponse(id=user.id, email=user.email)
```

Add `get_by_ids` to the port and the SQLAlchemy repository:

```python
async def get_by_ids(self, user_ids: list[UUID]) -> list[User]:
    models = await self._session.scalars(
        select(UserModel).where(UserModel.id.in_(user_ids))
    )
    return [_to_domain(model) for model in models]
```

Import `Query`, `EmailStr`, and `CurrentUserId` as needed; remove the now-unused bearer handling from `router.py`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd api && uv run pytest tests/test_auth.py -q`
Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add api/services/auth_service api/tests/test_auth.py
git commit -m "feat(auth): verify JWT claims strictly and add user lookups"
```

---

### Task 2: project_service — domain, use cases, and HTTP API

**Files:**
- Create: `api/services/project_service/settings.py`
- Create: `api/services/project_service/domains/project.py`
- Create: `api/services/project_service/apps/ports.py`
- Create: `api/services/project_service/apps/errors.py`
- Create: `api/services/project_service/apps/projects.py`
- Create: `api/services/project_service/infras/database.py`
- Create: `api/services/project_service/interfaces/http/dependencies.py`
- Modify: `api/services/project_service/interfaces/http/schemas.py`
- Modify: `api/services/project_service/interfaces/http/router.py`
- Test: `api/tests/test_projects_api.py`

**Interfaces:**
- Produces: `Project(id, name, description, created_by_user_id, created_at)` frozen dataclass.
- Produces: `ProjectRepository` Protocol with `add(name, description, created_by_user_id) -> Project`, `list_all() -> list[Project]`, `get_by_id(project_id) -> Project | None`, `get_by_name(name) -> Project | None`.
- Produces: `create_project(repository, name, description, created_by_user_id) -> Project`, `list_projects(repository) -> list[Project]`, `get_project(repository, project_id) -> Project` raising `ProjectNotFound`.
- Produces: `get_project_repository` FastAPI dependency and `ProjectRepositoryDep`.
- Produces: `POST /api/v1/projects` (201), `GET /api/v1/projects`, `GET /api/v1/projects/{project_id}`.

- [ ] **Step 1: Write the failing HTTP tests**

Create `api/tests/test_projects_api.py` with a fake repository and these cases:

```python
def test_create_project_uses_token_subject(client, headers) -> None:
    response = client.post(
        "/api/v1/projects",
        json={"name": "  Aurora  ", "description": "First chip"},
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Aurora"
    assert body["created_by_user_id"] == USER_ID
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
```

Add a JWT contract test that mints with `services.auth_service.security.create_access_token(USER_ID)` and asserts the project route accepts it, plus tests rejecting a bad signature and an expired token. The fixture mints the token with `create_access_token`, so any default-secret drift fails here.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd api && uv run pytest tests/test_projects_api.py -q`
Expected: FAIL — 404 for the routes or missing modules.

- [ ] **Step 3: Implement the domain, use cases, and router**

`settings.py`:

```python
import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+asyncpg://asic:asic@localhost:5432/asic"
)
AUTH_SECRET_KEY = os.environ.get(
    "AUTH_SECRET_KEY", "dev-only-change-me-please-use-a-secure-key"
)
AUTH_ALGORITHM = "HS256"
```

Create a `domains/project.py` frozen dataclass, a `ProjectRepository` Protocol,
`ProjectNotFound` / `ProjectNameAlreadyExists` errors, and the use cases. `create_project`
trims the name, checks `get_by_name`, and maps `IntegrityError` in the repository to
`ProjectNameAlreadyExists`. `list_projects` returns newest-first.

Create `infras/database.py` in this task with the same engine/session pattern as
`auth_service/infras/database.py`. Create `interfaces/http/dependencies.py` with:

```python
SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_project_repository(session: SessionDep) -> ProjectRepository:
    from services.project_service.infras.repository import SqlAlchemyProjectRepository

    return SqlAlchemyProjectRepository(session)


ProjectRepositoryDep = Annotated[ProjectRepository, Depends(get_project_repository)]
```

The import is inside the function so this task's HTTP tests can override
`get_project_repository` with a fake and never touch the repository that Task 3 adds.
Duplicate the `get_current_user_id` / `CurrentUserId` dependency from Task 1 in this
module, importing `AUTH_SECRET_KEY` and `AUTH_ALGORITHM` from the new `settings.py`.

The test module defines `USER_ID = uuid4()`, a `FakeProjectRepository` implementing the
protocol, and a `client` fixture using `project_service.bootstrap.create_app()` with
`app.dependency_overrides[get_project_repository] = lambda: fake`. The `headers` fixture
mints `{"Authorization": f"Bearer {create_access_token(USER_ID)}"}` using
`services.auth_service.security.create_access_token`, which pins the JWT contract.

Router endpoints:

```python
router = APIRouter()

@router.post("/api/v1/projects", status_code=201, response_model=ProjectResponse)
async def create(
    payload: ProjectCreate,
    repository: ProjectRepositoryDep,
    current_user_id: CurrentUserId,
) -> ProjectResponse:
    try:
        project = await create_project(
            repository, payload.name, payload.description, current_user_id
        )
    except ProjectNameAlreadyExists as error:
        raise HTTPException(status_code=409, detail="Project name already exists") from error
    return ProjectResponse.model_validate(project, from_attributes=True)
```

Add `GET /api/v1/projects` and `GET /api/v1/projects/{project_id}` with 404 mapping.
Keep the existing `/health` and `/api/v1/hello` routes unchanged. `ProjectCreate` uses
`Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]`
and `description: str | None = Field(default=None, max_length=2000)`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd api && uv run pytest tests/test_projects_api.py tests/test_hello.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add api/services/project_service api/tests/test_projects_api.py
git commit -m "feat(projects): add project domain, use cases, and API"
```

---

### Task 3: project_service — persistence, migration, and integration test

**Files:**
- Create: `api/services/project_service/infras/models.py`
- Create: `api/services/project_service/infras/repository.py`
- Modify: `api/migrations/project_service/env.py`
- Create: `api/migrations/project_service/versions/0001_create_projects.py`
- Test: `api/tests/integration/test_project_service.py`
- Modify: `api/pyproject.toml`

**Interfaces:**
- Produces: `SqlAlchemyProjectRepository(session)` implementing every `ProjectRepository` method.
- Produces: `ProjectModel` mapped to `project.projects`.
- Consumes: `Project`, `ProjectNameAlreadyExists` from Task 2.

- [ ] **Step 1: Write the failing integration test**

Create `api/tests/integration/test_project_service.py`:

```python
import os
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.project_service.apps.errors import ProjectNameAlreadyExists
from services.project_service.infras.repository import SqlAlchemyProjectRepository

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("RUN_INTEGRATION") != "1",
        reason="requires PostgreSQL; set RUN_INTEGRATION=1",
    ),
]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_duplicate_name_raises_and_rows_are_readable() -> None:
    engine = create_async_engine(
        os.environ.get(
            "DATABASE_URL", "postgresql+asyncpg://asic:asic@localhost:5432/asic"
        ),
        pool_pre_ping=True,
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            repository = SqlAlchemyProjectRepository(session)
            name = f"Project-{uuid4()}"
            project = await repository.add(name, None, uuid4())

            assert await repository.get_by_name(name) == project
            assert project in await repository.list_all()

            with pytest.raises(ProjectNameAlreadyExists):
                await repository.add(name, None, uuid4())
    finally:
        await engine.dispose()
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd api && uv run pytest tests/integration/test_project_service.py -q`
Expected: FAIL — `ModuleNotFoundError` for `infras.repository` (or a missing-table error once imports exist).

- [ ] **Step 3: Implement the models, repository, and migration**

`infras/models.py`:

```python
class Base(DeclarativeBase):
    """Base class for the project service's database models."""


class ProjectModel(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("name", name="uq_project_projects_name"),
        {"schema": "project"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
```

`infras/repository.py` implements the protocol. `add` commits, refreshes the model so
`created_at` is populated, catches `IntegrityError`, rolls back, and raises
`ProjectNameAlreadyExists`. `list_all` orders by
`created_at DESC, id DESC`. `get_by_id` uses `session.get`.

`migrations/project_service/env.py`: import the service `Base` and set
`target_metadata = Base.metadata`. Configure both offline and online contexts with:

```python
def include_name(name, type_, parent_names):
    if type_ == "schema":
        return name in (None, "project", "public")
    if type_ == "table":
        return parent_names.get("schema_name") == "project"
    # Descendants are only reflected for tables that passed the table filter.
    return True
```

and pass `include_schemas=True, include_name=include_name`.

Create `versions/0001_create_projects.py` (revision id `0001_create_projects`,
`down_revision = None`) that runs `CREATE SCHEMA IF NOT EXISTS project`, creates the
table with the column types above, and adds the unique constraint. `downgrade` drops
the table and then `DROP SCHEMA IF EXISTS project`.

Add the pytest marker to `api/pyproject.toml`:

```toml
markers = ["integration: requires PostgreSQL and MinIO (set RUN_INTEGRATION=1)"]
```

- [ ] **Step 4: Apply the migration and run the test**

Run:
```bash
make migrate-up SERVICE=project_service
cd api && RUN_INTEGRATION=1 uv run pytest tests/integration/test_project_service.py -q
```
Expected: PASS, and `\dt project.*` in `psql` shows `project.projects`.

- [ ] **Step 5: Commit**

```bash
git add api/services/project_service/infras api/migrations/project_service api/tests/integration/test_project_service.py api/pyproject.toml
git commit -m "feat(projects): add project persistence and migration"
```

---

### Task 4: rtl_service — domain, ports, and use cases

**Files:**
- Create: `api/services/rtl_service/__init__.py`
- Create: `api/services/rtl_service/settings.py`
- Create: `api/services/rtl_service/domains/__init__.py`
- Create: `api/services/rtl_service/domains/entities.py`
- Create: `api/services/rtl_service/apps/__init__.py`
- Create: `api/services/rtl_service/apps/errors.py`
- Create: `api/services/rtl_service/apps/ports.py`
- Create: `api/services/rtl_service/apps/modules.py`
- Create: `api/services/rtl_service/apps/revisions.py`
- Create: `api/services/rtl_service/apps/artifacts.py`
- Test: `api/tests/test_rtl_use_cases.py`

**Interfaces:**
- Produces enums: `ModuleStatus(ACTIVE, ARCHIVED)`, `RevisionStatus(OPEN, SEALED)`.
- Produces frozen read models: `ModuleSummary`, `RevisionSummary`,
  `RevisionDetail`, `Artifact`, `UploadedFile`.
- Produces `RtlRepository` Protocol and `ArtifactStorage` Protocol (below).
- Produces use cases: `create_module`, `list_modules`, `get_module`, `update_module`
  → `ModuleSummary`; `create_revision`, `get_revision`, `seal_revision` →
  `RevisionDetail`; `list_revisions`, `get_revisions` → `list[RevisionSummary]`;
  `upload_artifact` → `Artifact`; `list_artifacts` → `list[Artifact]`;
  `get_artifact` → `Artifact`; `open_artifact` → `tuple[Artifact, BinaryIO]`.
- Produces errors: `ModuleNotFound`, `RevisionNotFound`, `ArtifactNotFound`,
  `DuplicateModuleName`, `DuplicateCommitId`, `ModuleArchived`, `RevisionSealed`,
  `NotModuleOwner`, `NotSealAuthorized`, `ArtifactTooLarge`, `EmptyArtifact`,
  `StorageFailure`, `ArtifactObjectMissing`.

- [ ] **Step 1: Write the failing use-case tests**

In `api/tests/test_rtl_use_cases.py`, define `FakeRtlRepository` and
`FakeArtifactStorage` implementing the protocols, then:

```python
import hashlib
import io
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from services.rtl_service.apps.artifacts import upload_artifact
from services.rtl_service.apps.errors import (
    ArtifactTooLarge,
    EmptyArtifact,
    ModuleArchived,
    NotSealAuthorized,
    RevisionSealed,
)
from services.rtl_service.apps.ports import UploadedFile
from services.rtl_service.apps.revisions import create_revision, seal_revision
from services.rtl_service.domains.entities import (
    ModuleStatus,
    ModuleSummary,
    RevisionDetail,
    RevisionStatus,
)


def make_revision(status: RevisionStatus) -> RevisionDetail:
    return RevisionDetail(
        id=uuid4(),
        module_id=uuid4(),
        module_name="alu",
        module_owner_user_id=uuid4(),
        project_id=uuid4(),
        commit_id="abc123",
        branch="main",
        source_files=[],
        notes=None,
        status=status,
        created_by_user_id=uuid4(),
        created_at=datetime.now(UTC),
        sealed_at=datetime.now(UTC) if status is RevisionStatus.SEALED else None,
        sealed_by_user_id=uuid4() if status is RevisionStatus.SEALED else None,
        artifact_count=0,
    )


def make_module(status: ModuleStatus, owner_user_id: UUID | None = None) -> ModuleSummary:
    now = datetime.now(UTC)
    return ModuleSummary(
        id=uuid4(),
        project_id=uuid4(),
        name="alu",
        description=None,
        owner_user_id=owner_user_id or uuid4(),
        status=status,
        revision_count=0,
        created_at=now,
        updated_at=now,
    )


@pytest.mark.anyio
async def test_upload_hashes_content_and_generates_object_key() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    repository = FakeRtlRepository(revision=revision)
    storage = FakeArtifactStorage()
    upload = UploadedFile("design.zip", "application/zip", io.BytesIO(b"hello"))

    artifact = await upload_artifact(
        repository, storage, revision.id, upload, uuid4(), max_bytes=1024
    )

    assert artifact.sha256 == hashlib.sha256(b"hello").hexdigest()
    assert artifact.size_bytes == 5
    assert artifact.filename == "design.zip"
    assert storage.puts == [(f"rtl/artifacts/{artifact.id}", b"hello", 5, "application/zip")]


@pytest.mark.anyio
async def test_upload_rejects_oversized_and_empty_files() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    repository = FakeRtlRepository(revision=revision)
    storage = FakeArtifactStorage()

    with pytest.raises(ArtifactTooLarge):
        await upload_artifact(
            repository,
            storage,
            revision.id,
            UploadedFile("big.bin", "application/octet-stream", io.BytesIO(b"12345")),
            uuid4(),
            max_bytes=4,
        )
    with pytest.raises(EmptyArtifact):
        await upload_artifact(
            repository,
            storage,
            revision.id,
            UploadedFile("empty.bin", "application/octet-stream", io.BytesIO(b"")),
            uuid4(),
            max_bytes=4,
        )


@pytest.mark.anyio
async def test_sealed_revision_rejects_upload() -> None:
    revision = make_revision(RevisionStatus.SEALED)
    with pytest.raises(RevisionSealed):
        await upload_artifact(
            FakeRtlRepository(revision=revision),
            FakeArtifactStorage(),
            revision.id,
            UploadedFile("a.bin", "application/octet-stream", io.BytesIO(b"hello")),
            uuid4(),
            max_bytes=1024,
        )


@pytest.mark.anyio
async def test_seal_requires_creator_or_module_owner() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    with pytest.raises(NotSealAuthorized):
        await seal_revision(
            FakeRtlRepository(revision=revision), revision.id, uuid4()
        )


@pytest.mark.anyio
async def test_module_owner_can_seal() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    sealed = await seal_revision(
        FakeRtlRepository(revision=revision),
        revision.id,
        revision.module_owner_user_id,
    )
    assert sealed.status is RevisionStatus.SEALED


@pytest.mark.anyio
async def test_revision_rejected_on_archived_module() -> None:
    module = make_module(ModuleStatus.ARCHIVED)
    with pytest.raises(ModuleArchived):
        await create_revision(
            FakeRtlRepository(module=module),
            module.id,
            "abc123",
            "main",
            [],
            None,
            uuid4(),
        )
```

Also add tests for: storage failure leaves no artifact row; a repository insert failure
calls `storage.remove` with the generated key; a second seal raises `RevisionSealed`;
a module owner can seal another user's revision.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd api && uv run pytest tests/test_rtl_use_cases.py -q`
Expected: FAIL — modules do not exist.

- [ ] **Step 3: Implement the entities, ports, and use cases**

`settings.py`:

```python
import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+asyncpg://asic:asic@localhost:5432/asic"
)
AUTH_SECRET_KEY = os.environ.get(
    "AUTH_SECRET_KEY", "dev-only-change-me-please-use-a-secure-key"
)
AUTH_ALGORITHM = "HS256"
MINIO_ENDPOINT = os.environ.get("MINIO_ENDPOINT", "localhost:9000")
MINIO_ACCESS_KEY = os.environ.get("MINIO_ACCESS_KEY", "asic")
MINIO_SECRET_KEY = os.environ.get("MINIO_SECRET_KEY", "asic-secret")
MINIO_BUCKET = os.environ.get("MINIO_BUCKET", "asic-artifacts")
MINIO_SECURE = os.environ.get("MINIO_SECURE", "false").lower() == "true"
MAX_ARTIFACT_BYTES = int(os.environ.get("MAX_ARTIFACT_BYTES", "104857600"))
```

`domains/entities.py` defines the two `StrEnum`s and the frozen read models the API
uses. `ModuleSummary` carries every module field plus `revision_count`, `created_at`,
and `updated_at`. `RevisionSummary` carries the revision fields plus `module_name`,
`module_owner_user_id`, `project_id`, `artifact_count`, `created_at`, `sealed_at`, and
`created_by_user_id`. `RevisionDetail` adds `source_files`, `notes`, and
`sealed_by_user_id`. `Artifact` carries the metadata fields plus the internal
`object_key` (the HTTP response schema omits it) and `created_at`.
`UploadedFile(filename, content_type, stream)`. Repository writes return the same read
models as reads, so the API never has to re-fetch to fill timestamps or counts.

`apps/ports.py`:

```python
class RtlRepository(Protocol):
    """Persistence port. List methods return newest-first."""

    async def add_module(self, project_id: UUID, name: str, description: str | None,
                         owner_user_id: UUID) -> ModuleSummary: ...
    async def list_modules(self, project_id: UUID) -> list[ModuleSummary]: ...
    async def get_module(self, module_id: UUID) -> ModuleSummary | None: ...
    async def update_module(self, module_id: UUID, description: str | None,
                            status: ModuleStatus) -> ModuleSummary: ...
    async def add_revision(self, module_id: UUID, commit_id: str, branch: str,
                           source_files: list[str], notes: str | None,
                           created_by_user_id: UUID) -> RevisionDetail: ...
    async def list_revisions(self, module_id: UUID) -> list[RevisionSummary]: ...
    async def get_revision(self, revision_id: UUID) -> RevisionDetail | None: ...
    async def get_revisions(self, revision_ids: list[UUID]) -> list[RevisionSummary]: ...
    async def seal_revision(self, revision_id: UUID,
                            sealed_by_user_id: UUID) -> RevisionDetail: ...
    async def add_artifact(self, artifact_id: UUID, revision_id: UUID, filename: str,
                           content_type: str, size_bytes: int, sha256: str,
                           object_key: str, uploaded_by_user_id: UUID) -> Artifact: ...
    async def list_artifacts(self, revision_id: UUID) -> list[Artifact]: ...
    async def get_artifact(self, artifact_id: UUID) -> Artifact | None: ...


class ArtifactStorage(Protocol):
    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None: ...
    def open(self, key: str) -> BinaryIO: ...
    def remove(self, key: str) -> None: ...
```

Use cases follow these rules:

- `create_module`: delegate to `add_module`; `DuplicateModuleName` comes from the repository.
- `update_module`: load, require `actor_id == module.owner_user_id` else `NotModuleOwner`.
- `create_revision`: load module, reject `ARCHIVED` with `ModuleArchived`, then add.
- `seal_revision`: load the revision detail; allow the revision creator or
  `module_owner_user_id` only; reject an already sealed revision with `RevisionSealed`;
  delegate to `seal_revision` on the repository.
- `upload_artifact`: load revision, reject `SEALED`; run
  `_hash_and_size(upload.stream, max_bytes)` through
  `starlette.concurrency.run_in_threadpool`; reject size 0 with `EmptyArtifact`;
  seek to 0; generate `artifact_id = uuid4()` and
  `key = f"rtl/artifacts/{artifact_id}"`; sanitize the filename to its basename
  (replace `\\` with `/`, take the last segment, truncate to 255, fall back to
  `artifact`); call `storage.put` in the threadpool; call `add_artifact` with the
  generated `artifact_id`; on any
  exception from `add_artifact`, call `storage.remove(key)` best-effort and re-raise.
  Storage exceptions become `StorageFailure`.
- `get_artifact` raises `ArtifactNotFound`; `open_artifact(repository, storage, id)`
  returns `(artifact, storage.open(key))` through the threadpool.

`_hash_and_size` reads 1 MiB chunks, updates SHA-256, and raises `ArtifactTooLarge`
as soon as the cumulative size exceeds `max_bytes`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd api && uv run pytest tests/test_rtl_use_cases.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/services/rtl_service api/tests/test_rtl_use_cases.py
git commit -m "feat(rtl): add module, revision, and artifact use cases"
```

---

### Task 5: rtl_service — persistence, migration, and integration tests

**Files:**
- Create: `api/services/rtl_service/infras/__init__.py`
- Create: `api/services/rtl_service/infras/database.py`
- Create: `api/services/rtl_service/infras/models.py`
- Create: `api/services/rtl_service/infras/repository.py`
- Create: `api/migrations/rtl_service/alembic.ini`
- Create: `api/migrations/rtl_service/env.py`
- Create: `api/migrations/rtl_service/script.py.mako`
- Create: `api/migrations/rtl_service/versions/0001_create_rtl_schema.py`
- Test: `api/tests/integration/test_rtl_service.py`

**Interfaces:**
- Produces: `SqlAlchemyRtlRepository(session)` implementing `RtlRepository`.
- Produces: `rtl.modules`, `rtl.module_revisions`, `rtl.artifacts`.
- Consumes: Task 4 entities and errors.

- [ ] **Step 1: Write the failing integration tests**

`api/tests/integration/test_rtl_service.py` uses the same `integration` and
`RUN_INTEGRATION` skip markers and the anyio fixture as Task 3. Cover:

```python
@pytest.mark.anyio
async def test_module_name_is_unique_per_project() -> None:
    # add_module twice with the same (project_id, name)
    # assert the second raises DuplicateModuleName


@pytest.mark.anyio
async def test_commit_id_is_unique_per_module() -> None:
    # add_revision twice with the same (module_id, commit_id)
    # assert the second raises DuplicateCommitId


@pytest.mark.anyio
async def test_artifact_checks_are_enforced() -> None:
    # add_artifact with size_bytes=0 raises IntegrityError
    # add_artifact with a 63-character sha256 raises IntegrityError


@pytest.mark.anyio
async def test_no_cross_schema_foreign_keys() -> None:
    # query pg_constraint for FKs on rtl.* and assert none reference project.* or auth.*
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd api && uv run pytest tests/integration/test_rtl_service.py -q`
Expected: FAIL — missing module/table.

- [ ] **Step 3: Implement models, repository, and migration**

Copy `api/migrations/project_service/{alembic.ini,env.py,script.py.mako}` to
`api/migrations/rtl_service/`. Set `version_table = alembic_version_rtl_service`,
import the rtl `Base`, and use the same `include_name` filter restricted to `rtl`
(returning `True` for descendant types).
The initial migration runs `CREATE SCHEMA IF NOT EXISTS rtl` and creates:

- `modules`: columns and constraints from the spec; index `(project_id, created_at)`;
  unique `(project_id, name)`; no project FK.
- `module_revisions`: FK to `rtl.modules` `ON DELETE RESTRICT`; unique
  `(module_id, commit_id)`; check `(status = 'SEALED') = (sealed_at IS NOT NULL)`;
  index `(module_id, created_at)`.
- `artifacts`: FK to `rtl.module_revisions` `ON DELETE RESTRICT`; unique `object_key`;
  checks `size_bytes > 0` and `length(sha256) = 64`; index `(revision_id, created_at)`.

The repository maps `IntegrityError` to `DuplicateModuleName` / `DuplicateCommitId`
inside `add_module` / `add_revision`, rolls back, and re-raises. Every write refreshes
the model and returns the matching read model: `add_module`/`update_module` →
`ModuleSummary`, `add_revision`/`seal_revision` → `RevisionDetail`, `add_artifact` →
`Artifact`. Summary queries join `rtl.modules` and use correlated `count(*)` subqueries
for `revision_count` and `artifact_count`. `get_revisions` reorders results to the
requested ID order. `seal_revision` performs a conditional
`UPDATE ... WHERE id = :id AND status = 'OPEN'` and raises `RevisionSealed` when no row
matches, then refreshes and returns `RevisionDetail`.

- [ ] **Step 4: Apply the migration and run the tests**

Run:
```bash
make migrate-up SERVICE=rtl_service
cd api && RUN_INTEGRATION=1 uv run pytest tests/integration/test_rtl_service.py -q
```
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/services/rtl_service/infras api/migrations/rtl_service api/tests/integration/test_rtl_service.py
git commit -m "feat(rtl): add RTL persistence and migration"
```

---

### Task 6: rtl_service — HTTP API for modules and revisions

**Files:**
- Create: `api/services/rtl_service/interfaces/__init__.py`
- Create: `api/services/rtl_service/interfaces/http/__init__.py`
- Create: `api/services/rtl_service/interfaces/http/dependencies.py`
- Create: `api/services/rtl_service/interfaces/http/schemas.py`
- Create: `api/services/rtl_service/interfaces/http/router.py`
- Create: `api/services/rtl_service/bootstrap.py`
- Create: `api/services/rtl_service/main.py`
- Modify: `api/main.py`
- Test: `api/tests/test_rtl_api.py`

**Interfaces:**
- Produces `get_rtl_repository`, `RtlRepositoryDep`, `CurrentUserId`.
- Produces endpoints: `POST|GET /api/v1/projects/{project_id}/modules`,
  `GET|PATCH /api/v1/modules/{module_id}`,
  `POST|GET /api/v1/modules/{module_id}/revisions`,
  `GET /api/v1/revisions/{revision_id}`, `GET /api/v1/revisions?ids=`,
  `POST /api/v1/revisions/{revision_id}/seal`.
- Consumes: Task 4 use cases; Task 7 adds the artifact routes to the same router.

- [ ] **Step 1: Write the failing HTTP tests**

In `api/tests/test_rtl_api.py`, override `get_rtl_repository`. Cover:

- create module → 201, `owner_user_id` = token subject, unknown `project_id` accepted;
- duplicate module name → 409; list → newest first; get → 200/404;
- PATCH by owner → 200; by another user → 403; archived module then create revision → 409;
- create revision → 201; duplicate commit → 409; list → newest first;
- get revision → 200/404; batch `ids` → request order, unknown omitted; > 100 ids → 422;
- seal by creator → 200 `SEALED`; second seal → 409; stranger → 403;
- no token → 401; bad signature → 401; expired → 401; a token minted by
  `create_access_token` verifies.

Use these exact status assertions:

```python
def test_create_module_uses_token_subject(client, headers, fake_repository) -> None:
    response = client.post(
        f"/api/v1/projects/{uuid4()}/modules",
        json={"name": "alu"},
        headers=headers,
    )
    assert response.status_code == 201
    assert response.json()["owner_user_id"] == str(USER_ID)


def test_batch_revisions_preserve_order_and_omit_unknown(client, headers, fake_repository) -> None:
    ids = fake_repository.seed_revisions(3)
    response = client.get(
        "/api/v1/revisions",
        params=[("ids", str(ids[2])), ("ids", str(ids[0])), ("ids", str(uuid4()))],
        headers=headers,
    )
    assert [item["id"] for item in response.json()] == [str(ids[2]), str(ids[0])]
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd api && uv run pytest tests/test_rtl_api.py -q`
Expected: FAIL — 404 or missing modules.

- [ ] **Step 3: Implement dependencies, schemas, and router**

`interfaces/http/dependencies.py` duplicates the Task 1 JWT dependency and adds only the
repository dependency:

```python
SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_rtl_repository(session: SessionDep) -> RtlRepository:
    return SqlAlchemyRtlRepository(session)


RtlRepositoryDep = Annotated[RtlRepository, Depends(get_rtl_repository)]
```

Task 7 adds `ArtifactStorageDep`, `get_artifact_storage`, `MaxArtifactBytesDep`, and
`get_max_artifact_bytes` to this module along with the artifact routes. The router in
this task imports only the repository dependency.

Schemas:

- `ModuleCreate(name, description)`, `ModuleUpdate(description, status)`,
  `ModuleResponse`.
- `RevisionCreate(commit_id, branch, source_files, notes)`,
  `RevisionSummaryResponse`, `RevisionDetailResponse`.

Use `Annotated[str, StringConstraints(strip_whitespace=True, min_length=..., max_length=...)]`
for all names and identifiers. `source_files` defaults to `[]` with at most 1000 items
of at most 500 characters; notes max 4000.

Router prefix `/api/v1`, tag `rtl`. Map domain errors to 403/404/409 as specified.
`GET /api/v1/revisions` validates 1–100 IDs and returns summaries in request order.

`api/main.py` adds:

```python
from services.rtl_service.interfaces.http.router import router as rtl_router
...
app.include_router(rtl_router)
```

`bootstrap.py` and `main.py` follow the auth service pattern.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd api && uv run pytest tests/test_rtl_api.py tests/test_rtl_use_cases.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/services/rtl_service api/main.py api/tests/test_rtl_api.py
git commit -m "feat(rtl): add module and revision HTTP API"
```

---

### Task 7: rtl_service — MinIO storage and artifact endpoints

**Files:**
- Modify: `api/pyproject.toml`, `api/uv.lock` (via `uv add`)
- Create: `api/services/rtl_service/infras/storage.py`
- Modify: `api/services/rtl_service/interfaces/http/dependencies.py`
- Modify: `api/services/rtl_service/interfaces/http/schemas.py`
- Modify: `api/services/rtl_service/interfaces/http/router.py`
- Test: `api/tests/test_artifacts_api.py`
- Test: `api/tests/integration/test_minio.py`

**Interfaces:**
- Produces: `MinioArtifactStorage` implementing `ArtifactStorage`.
- Produces: `get_artifact_storage() -> ArtifactStorage`, `ArtifactStorageDep`,
  `get_max_artifact_bytes() -> int`, `MaxArtifactBytesDep`.
- Produces: `POST /api/v1/revisions/{revision_id}/artifacts` (multipart `file`),
  `GET /api/v1/revisions/{revision_id}/artifacts`,
  `GET /api/v1/artifacts/{artifact_id}/download`.
- Consumes: Task 4 `upload_artifact`, `list_artifacts`, `open_artifact`; errors.

- [ ] **Step 1: Add the dependencies**

Run: `cd api && uv add minio python-multipart`
Expected: `minio>=7.2.20` and `python-multipart>=0.0.32` resolved in `pyproject.toml`.

- [ ] **Step 2: Write the failing tests**

`api/tests/test_artifacts_api.py` uses the Task 6 fake repository plus a
`FakeArtifactStorage` and overrides `get_artifact_storage`. Cover:

```python
def test_upload_returns_checksum_and_metadata(client, headers, fake_repository, fake_storage) -> None:
    revision_id = fake_repository.seed_open_revision()
    response = client.post(
        f"/api/v1/revisions/{revision_id}/artifacts",
        files={"file": ("design.zip", b"hello", "application/zip")},
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["sha256"] == hashlib.sha256(b"hello").hexdigest()
    assert body["size_bytes"] == 5
    assert body["filename"] == "design.zip"
    key, data, length, content_type = fake_storage.puts[0]
    assert key.startswith("rtl/artifacts/")
    assert (data, length, content_type) == (b"hello", 5, "application/zip")


def test_empty_and_oversized_uploads_are_rejected(client, headers, fake_repository, fake_storage) -> None:
    revision_id = fake_repository.seed_open_revision()
    empty = client.post(
        f"/api/v1/revisions/{revision_id}/artifacts",
        files={"file": ("empty.bin", b"", "application/octet-stream")},
        headers=headers,
    )
    assert empty.status_code == 400
    oversized = client.post(
        f"/api/v1/revisions/{revision_id}/artifacts",
        files={"file": ("big.bin", b"x" * 2048, "application/octet-stream")},
        headers=headers,
    )
    assert oversized.status_code == 413


def test_download_streams_the_stored_bytes(client, headers, fake_repository, fake_storage) -> None:
    artifact = fake_repository.seed_ready_artifact(b"hello")
    fake_storage.objects[artifact.object_key] = b"hello"

    response = client.get(f"/api/v1/artifacts/{artifact.id}/download", headers=headers)

    assert response.status_code == 200
    assert response.content == b"hello"
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == 'attachment; filename="design.zip"'
```

Also test: sealed revision → 409; storage `put` failure → 502 and no row; repository
insert failure after a successful put → `storage.remove` called and 502; unknown
artifact → 404; no token → 401. The oversized test overrides `get_max_artifact_bytes`
with `lambda: 1024` in `app.dependency_overrides`.

`api/tests/integration/test_minio.py` (same `integration` and `RUN_INTEGRATION` skip
markers) covers `put`, `open`, `remove`,
and a missing key raising `ArtifactObjectMissing` against the Compose MinIO with the
default `MINIO_*` settings.

- [ ] **Step 3: Run the tests to verify they fail**

Run: `cd api && uv run pytest tests/test_artifacts_api.py -q`
Expected: FAIL — 404 for the artifact routes.

- [ ] **Step 4: Implement the storage adapter and routes**

`infras/storage.py`:

```python
class MinioArtifactStorage:
    """MinIO-backed artifact storage."""

    def __init__(self) -> None:
        self._client = Minio(
            MINIO_ENDPOINT,
            access_key=MINIO_ACCESS_KEY,
            secret_key=MINIO_SECRET_KEY,
            secure=MINIO_SECURE,
        )
        self._bucket = MINIO_BUCKET
        self._bucket_ready = False
        self._lock = threading.Lock()

    def _ensure_bucket(self) -> None:
        if self._bucket_ready:
            return
        with self._lock:
            if self._bucket_ready:
                return
            if not self._client.bucket_exists(self._bucket):
                self._client.make_bucket(self._bucket)
            self._bucket_ready = True

    def put(self, key, data, length, content_type) -> None:
        self._ensure_bucket()
        try:
            self._client.put_object(self._bucket, key, data, length, content_type=content_type)
        except S3Error as error:
            raise StorageFailure from error

    def open(self, key) -> BinaryIO:
        try:
            return self._client.get_object(self._bucket, key)
        except S3Error as error:
            if error.code in {"NoSuchKey", "NoSuchBucket"}:
                raise ArtifactObjectMissing from error
            raise StorageFailure from error

    def remove(self, key) -> None:
        try:
            self._client.remove_object(self._bucket, key)
        except S3Error:
            pass
```

Add `get_artifact_storage()` returning a module-level singleton created lazily. The
MinIO client construction opens no connection, so import remains safe in tests.

Routes:

- Upload adapts `UploadFile` to `UploadedFile(filename=file.filename or "artifact",
  content_type=file.content_type or "application/octet-stream", stream=file.file)` and
  calls `upload_artifact(..., MAX_ARTIFACT_BYTES)`.
- Map `ArtifactTooLarge` → 413, `EmptyArtifact` → 400, `RevisionSealed` → 409,
  `RevisionNotFound` → 404, `StorageFailure` → 502.
- Download calls `open_artifact`, then returns:

```python
return StreamingResponse(
    iterate_in_threadpool(iter(lambda: stream.read(65536), b"")),
    media_type=artifact.content_type,
    headers={
        "Content-Disposition": f'attachment; filename="{safe_name}"',
        "Content-Length": str(artifact.size_bytes),
    },
    background=BackgroundTask(close_stream, stream),
)
```

`close_stream(stream)` calls `stream.close()` and, when the attribute exists,
`stream.release_conn()` so the MinIO connection returns to the pool (test fakes return
`io.BytesIO`, which has no `release_conn`). `safe_name` removes `"`, `\r`, and `\n`
from the stored filename. Map `ArtifactObjectMissing` and `ArtifactNotFound` → 404,
`StorageFailure` → 502.

- [ ] **Step 5: Run the tests and the MinIO integration test**

Run:
```bash
cd api && uv run pytest tests/test_artifacts_api.py -q
RUN_INTEGRATION=1 uv run pytest tests/integration/test_minio.py -q
```
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add api/pyproject.toml api/uv.lock api/services/rtl_service api/tests/test_artifacts_api.py api/tests/integration/test_minio.py
git commit -m "feat(rtl): store artifacts in MinIO"
```

---

### Task 8: workflow_service — handoff domain state machine

**Files:**
- Create: `api/services/workflow_service/__init__.py`
- Create: `api/services/workflow_service/settings.py`
- Create: `api/services/workflow_service/domains/__init__.py`
- Create: `api/services/workflow_service/domains/errors.py`
- Create: `api/services/workflow_service/domains/handoff.py`
- Create: `api/services/workflow_service/apps/__init__.py`
- Create: `api/services/workflow_service/apps/errors.py`
- Test: `api/tests/test_workflow_domain.py`

**Interfaces:**
- Produces `HandoffStatus`, `HandoffAction`, `HandoffEventType` `StrEnum`s.
  `HandoffEventType` includes `CREATED`.
- Produces `Handoff`, `HandoffEvent`, `TransitionResult` frozen dataclasses.
  `Handoff` carries `id`, `revision_id`, `submitter_user_id`, `receiver_user_id`,
  `status`, `note`, `version`, `created_at`, `updated_at`, `submitted_at`, and
  `decided_at`. `HandoffEvent` carries `id`, `handoff_id`, `sequence`, `event_type`,
  `from_status`, `to_status`, `actor_user_id`, `comment`, and `created_at`;
  `from_status` is `HandoffStatus | None` (None for `CREATED`).
- Produces `plan_transition(handoff: Handoff, action: HandoffAction, actor_id: UUID,
  comment: str | None) -> TransitionResult`.
- Produces errors in `domains/errors.py`: `HandoffNotFound`, `HandoffForbidden`,
  `InvalidHandoffTransition`, `HandoffActorNotAllowed`, `SelfHandoff`,
  `CommentRequired`. `apps/errors.py` re-exports them so application and test imports
  stay unchanged, keeping the domain layer free of upward dependencies.

- [ ] **Step 1: Write the failing domain tests**

```python
import pytest

from services.workflow_service.apps.errors import (
    CommentRequired,
    HandoffActorNotAllowed,
    InvalidHandoffTransition,
)
from services.workflow_service.domains.handoff import (
    Handoff,
    HandoffAction,
    HandoffStatus,
    plan_transition,
)


@pytest.mark.parametrize(
    ("status", "action", "actor", "expected"),
    [
        (HandoffStatus.DRAFT, HandoffAction.SUBMIT, "submitter", HandoffStatus.SUBMITTED),
        (HandoffStatus.SUBMITTED, HandoffAction.ACCEPT, "receiver", HandoffStatus.ACCEPTED),
        (HandoffStatus.SUBMITTED, HandoffAction.REJECT, "receiver", HandoffStatus.REJECTED),
        (HandoffStatus.DRAFT, HandoffAction.CANCEL, "submitter", HandoffStatus.CANCELLED),
        (HandoffStatus.SUBMITTED, HandoffAction.CANCEL, "submitter", HandoffStatus.CANCELLED),
    ],
)
def test_legal_transitions(status, action, actor, expected) -> None:
    handoff = make_handoff(status)
    result = plan_transition(handoff, action, actor_id(handoff, actor), "ok")
    assert result.to_status is expected
    assert result.from_status is status


def test_terminal_states_reject_every_action() -> None:
    for status in (HandoffStatus.ACCEPTED, HandoffStatus.REJECTED, HandoffStatus.CANCELLED):
        with pytest.raises(InvalidHandoffTransition):
            plan_transition(make_handoff(status), HandoffAction.ACCEPT, uuid4(), None)


def test_wrong_actor_is_forbidden() -> None:
    handoff = make_handoff(HandoffStatus.SUBMITTED)
    with pytest.raises(HandoffActorNotAllowed):
        plan_transition(handoff, HandoffAction.SUBMIT, handoff.receiver_user_id, None)
    with pytest.raises(HandoffActorNotAllowed):
        plan_transition(handoff, HandoffAction.ACCEPT, handoff.submitter_user_id, None)


def test_reject_requires_a_comment() -> None:
    handoff = make_handoff(HandoffStatus.SUBMITTED)
    with pytest.raises(CommentRequired):
        plan_transition(handoff, HandoffAction.REJECT, handoff.receiver_user_id, "   ")
```

`make_handoff(status)` fills every dataclass field with fixed UUIDs and a `version`.
`actor_id` returns the submitter or receiver id.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd api && uv run pytest tests/test_workflow_domain.py -q`
Expected: FAIL — modules do not exist.

- [ ] **Step 3: Implement the domain**

Define a transition table and actor rules:

```python
TRANSITIONS = {
    (HandoffStatus.DRAFT, HandoffAction.SUBMIT): HandoffStatus.SUBMITTED,
    (HandoffStatus.SUBMITTED, HandoffAction.ACCEPT): HandoffStatus.ACCEPTED,
    (HandoffStatus.SUBMITTED, HandoffAction.REJECT): HandoffStatus.REJECTED,
    (HandoffStatus.DRAFT, HandoffAction.CANCEL): HandoffStatus.CANCELLED,
    (HandoffStatus.SUBMITTED, HandoffAction.CANCEL): HandoffStatus.CANCELLED,
}
```

`plan_transition` validates the actor first (`submit`/`cancel` → submitter;
`accept`/`reject` → receiver), then the transition, then the reject-comment rule.
`TransitionResult` carries `from_status`, `to_status`, `event_type`, `comment`,
`submitted`, and `decided`. The event type is `SUBMITTED`, `ACCEPTED`, `REJECTED`, or
`CANCELLED`; `submitted` is true for submit; `decided` is true for accept, reject, and
cancel.

`settings.py` mirrors the auth settings (`DATABASE_URL`, `AUTH_SECRET_KEY`,
`AUTH_ALGORITHM`).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd api && uv run pytest tests/test_workflow_domain.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/services/workflow_service api/tests/test_workflow_domain.py
git commit -m "feat(workflow): add handoff state machine"
```

---

### Task 9: workflow_service — use cases and HTTP API

**Files:**
- Create: `api/services/workflow_service/apps/ports.py`
- Create: `api/services/workflow_service/apps/handoffs.py`
- Create: `api/services/workflow_service/infras/__init__.py`
- Create: `api/services/workflow_service/infras/database.py`
- Create: `api/services/workflow_service/interfaces/__init__.py`
- Create: `api/services/workflow_service/interfaces/http/__init__.py`
- Create: `api/services/workflow_service/interfaces/http/dependencies.py`
- Create: `api/services/workflow_service/interfaces/http/schemas.py`
- Create: `api/services/workflow_service/interfaces/http/router.py`
- Create: `api/services/workflow_service/bootstrap.py`
- Create: `api/services/workflow_service/main.py`
- Modify: `api/main.py`
- Test: `api/tests/test_workflow_api.py`

**Interfaces:**
- Produces `HandoffRepository` Protocol:

```python
class HandoffRepository(Protocol):
    async def create(self, handoff: Handoff, event: HandoffEvent) -> None: ...
    async def get(self, handoff_id: UUID) -> Handoff | None: ...
    async def events(self, handoff_id: UUID) -> list[HandoffEvent]: ...
    async def list_for(self, user_id: UUID, box: str, status: HandoffStatus | None,
                       revision_id: UUID | None) -> list[Handoff]: ...
    async def apply_transition(self, handoff_id: UUID, expected_status: HandoffStatus,
                               result: TransitionResult, actor_id: UUID,
                               now: datetime) -> Handoff | None: ...
```

- Produces use cases: `create_handoff(repository, revision_id, receiver_user_id, note,
  submitter_user_id) -> tuple[Handoff, list[HandoffEvent]]`, `get_handoff(repository,
  handoff_id, actor_id) -> tuple[Handoff, list[HandoffEvent]]`, `list_handoffs(...)`,
  and `submit_handoff/accept_handoff/reject_handoff/cancel_handoff(repository,
  handoff_id, actor_id, comment) -> tuple[Handoff, list[HandoffEvent]]`.
- Produces endpoints: `POST /api/v1/handoffs`, `GET /api/v1/handoffs`,
  `GET /api/v1/handoffs/{id}`, and the four action endpoints.

- [ ] **Step 1: Write the failing HTTP tests**

Use a `FakeHandoffRepository` that stores handoffs/events and simulates conditional
updates. Cover:

- create → 201 DRAFT, `submitter_user_id` from the token, CREATED event with
  `sequence == 1`; self-receiver → 400;
- submit by submitter → 200 SUBMITTED; by receiver → 403; by a non-party → 404;
- accept → 200 ACCEPTED; accept a DRAFT → 409;
- reject with comment → 200 REJECTED; reject with a blank comment → 422; after reject,
  accept → 409;
- cancel DRAFT and SUBMITTED by submitter → 200; cancel by receiver → 403; cancel
  ACCEPTED → 409;
- resubmission: create a second handoff for the same revision → 201 DRAFT and the first
  remains REJECTED;
- inbox excludes DRAFT, sent includes DRAFT, `box=all&revision_id=` returns only that
  revision's handoffs;
- events are ordered by `sequence` and each transition adds exactly one;
- a fake repository that returns `None` from `apply_transition` (simulated race) →
  409;
- no token/bad signature/expired → 401, and a token minted by `create_access_token`
  verifies.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd api && uv run pytest tests/test_workflow_api.py -q`
Expected: FAIL — 404 for the routes.

- [ ] **Step 3: Implement the use cases and router**

`create_handoff` builds a DRAFT handoff with `version=1`, `created_at=updated_at=now`
(`datetime.now(UTC)`), and a CREATED event with `sequence=1` and
`created_at=now`, calls `repository.create(handoff, event)`, and returns
`(handoff, [event])`. Self-receiver raises `SelfHandoff`.

`get_handoff` returns 404 when the caller is not the submitter or receiver.
`list_handoffs` delegates to `list_for` after validating `box` is one of
`inbox`, `sent`, `all`.

Each action use case loads the handoff, checks party membership, calls
`plan_transition`, then `repository.apply_transition(...)`. A `None` result raises
`InvalidHandoffTransition` (the global race). After the transition, fetch the events.

Router error mapping: `SelfHandoff` → 400; `HandoffForbidden`/`HandoffActorNotAllowed`
→ 403; `HandoffNotFound` → 404; `InvalidHandoffTransition` → 409; `CommentRequired`
→ 422.

Schemas: `HandoffCreate(revision_id, receiver_user_id, note)`,
`HandoffActionRequest(comment)`, `HandoffSummaryResponse`, `HandoffDetailResponse`
(with `events`), `HandoffEventResponse`. Reject uses a schema with
`comment: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
max_length=2000)]`.

`api/main.py` adds the workflow router beside the rtl router.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd api && uv run pytest tests/test_workflow_api.py tests/test_workflow_domain.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/services/workflow_service api/main.py api/tests/test_workflow_api.py
git commit -m "feat(workflow): add handoff use cases and HTTP API"
```

---

### Task 10: workflow_service — persistence, migration, and concurrency

**Files:**
- Create: `api/services/workflow_service/infras/models.py`
- Create: `api/services/workflow_service/infras/repository.py`
- Create: `api/migrations/workflow_service/alembic.ini`
- Create: `api/migrations/workflow_service/env.py`
- Create: `api/migrations/workflow_service/script.py.mako`
- Create: `api/migrations/workflow_service/versions/0001_create_workflow_schema.py`
- Test: `api/tests/integration/test_workflow_service.py`

**Interfaces:**
- Produces `SqlAlchemyHandoffRepository(session)` implementing `HandoffRepository`.
- Produces `workflow.handoffs` and `workflow.handoff_events`.

- [ ] **Step 1: Write the failing integration tests**

Use the same `integration` and `RUN_INTEGRATION` skip markers and the anyio fixture as
Task 3. Cover:

```python
@pytest.mark.anyio
async def test_receiver_must_differ_from_submitter() -> None:
    # creating a handoff with equal ids raises IntegrityError


@pytest.mark.anyio
async def test_only_one_active_submission_per_revision_and_receiver() -> None:
    # submitting a second DRAFT handoff for the same (revision_id,
    # receiver_user_id) while one is SUBMITTED returns None (maps to 409);
    # a DRAFT or REJECTED one does not conflict


@pytest.mark.anyio
async def test_concurrent_accept_has_exactly_one_winner() -> None:
    # create a SUBMITTED handoff
    # two sessions call apply_transition(..., expected=SUBMITTED, ...)
    # one returns a Handoff, the other returns None
    # exactly one ACCEPTED event exists


@pytest.mark.anyio
async def test_event_sequence_is_unique_per_handoff() -> None:
    # inserting two events with the same (handoff_id, sequence) raises IntegrityError


@pytest.mark.anyio
async def test_no_cross_schema_foreign_keys() -> None:
    # pg_constraint shows no workflow FK referencing rtl.* or auth.*
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd api && uv run pytest tests/integration/test_workflow_service.py -q`
Expected: FAIL — missing module/table.

- [ ] **Step 3: Implement models, repository, and migration**

Copy the project_service Alembic files to `api/migrations/workflow_service/`, set
`version_table = alembic_version_workflow_service`, import the workflow `Base`, and
restrict `include_name` to `workflow` (returning `True` for descendant types).

The migration creates `workflow.handoffs` and `workflow.handoff_events` with every
column and constraint from the spec, including the partial unique index:

```sql
CREATE UNIQUE INDEX uq_workflow_handoffs_active_submission
ON workflow.handoffs (revision_id, receiver_user_id)
WHERE status = 'SUBMITTED';
```

`SqlAlchemyHandoffRepository.create` inserts the handoff and its event and commits.
`apply_transition` executes:

```python
stmt = (
    update(HandoffModel)
    .where(
        HandoffModel.id == handoff_id,
        HandoffModel.status == expected_status.value,
    )
    .values(
        status=result.to_status.value,
        version=HandoffModel.version + 1,
        updated_at=now,
        submitted_at=now if result.submitted else HandoffModel.submitted_at,
        decided_at=now if result.decided else HandoffModel.decided_at,
    )
    .returning(HandoffModel.version)
)
try:
    version = await self._session.scalar(stmt)
except IntegrityError:
    # The partial unique index guards against a second active submission.
    await self._session.rollback()
    return None
if version is None:
    await self._session.rollback()
    return None
self._session.add(
    HandoffEventModel(
        handoff_id=handoff_id,
        sequence=version,
        event_type=result.event_type.value,
        from_status=result.from_status.value,
        to_status=result.to_status.value,
        actor_user_id=actor_id,
        comment=result.comment,
        created_at=now,
    )
)
await self._session.commit()
model = await self._session.get(HandoffModel, handoff_id, populate_existing=True)
return _to_domain(model)
```

`list_for` applies the box filters, optional status/revision filters, and orders by
`created_at DESC, id DESC`.

- [ ] **Step 4: Apply the migration and run the tests**

Run:
```bash
make migrate-up SERVICE=workflow_service
cd api && RUN_INTEGRATION=1 uv run pytest tests/integration/test_workflow_service.py -q
```
Expected: PASS, including the concurrency test.

- [ ] **Step 5: Commit**

```bash
git add api/services/workflow_service/infras api/migrations/workflow_service api/tests/integration/test_workflow_service.py
git commit -m "feat(workflow): add handoff persistence and migration"
```

---

### Task 11: Wire-up, Compose, and documentation

**Files:**
- Modify: `api/main.py`
- Modify: `docker-compose.yml`
- Modify: `README.md`

**Interfaces:**
- Consumes: every router from Tasks 2, 6, 7, and 9.
- Produces: a Compose API service with MinIO settings; documented endpoints and migration commands.

- [ ] **Step 1: Verify the router composition**

`api/main.py` must include the project, auth, rtl, and workflow routers:

```python
app.include_router(project_router)
app.include_router(auth_router)
app.include_router(rtl_router)
app.include_router(workflow_router)
```

Keep the root `/health` route. The service `bootstrap.py` apps keep their own `/health`.

- [ ] **Step 2: Add the MinIO environment to Compose**

Under `services.api.environment` add:

```yaml
      MINIO_ENDPOINT: minio:9000
      MINIO_ACCESS_KEY: asic
      MINIO_SECRET_KEY: asic-secret
      MINIO_BUCKET: asic-artifacts
      MINIO_SECURE: "false"
```

Add to `depends_on`:

```yaml
      minio:
        condition: service_started
```

- [ ] **Step 3: Update the README**

Add the endpoint table entries, the three new services, the MinIO variables, the JWT
contract paragraph (including the shared secret requirement), the new migration
commands, and the artifact size limit. Document that cross-service IDs are opaque and
that notifications are deferred. Explicitly list the unauthenticated endpoints
(`/health`, register, login, and the greeting) rather than claiming every endpoint
requires a bearer token.

- [ ] **Step 4: Verify the backend and Compose configuration**

Run:
```bash
make test
make lint
docker compose config >/dev/null
```
Expected: all tests pass, ruff is clean, and Compose parses without errors.

- [ ] **Step 5: Commit**

```bash
git add api/main.py docker-compose.yml README.md
git commit -m "chore: wire services, MinIO config, and docs"
```

---

### Task 12: Frontend foundation — auth gating, app shell, HTTP layer

**Files:**
- Modify: `web/src/types/index.ts`
- Create: `web/src/lib/sessionToken.ts`
- Create: `web/src/services/http.ts`
- Modify: `web/src/services/auth.ts`
- Modify: `web/src/stores/auth.tsx`
- Create: `web/src/hooks/useApiQuery.ts`
- Create: `web/src/components/RequireAuth.tsx`
- Create: `web/src/components/GuestOnly.tsx`
- Create: `web/src/components/AppShell.tsx`
- Create: `web/src/components/PageHeader.tsx`
- Create: `web/src/components/Banner.tsx`
- Create: `web/src/components/LoadingState.tsx`
- Create: `web/src/components/EmptyState.tsx`
- Create: `web/src/components/ErrorState.tsx`
- Create: `web/src/pages/ProjectsPage.tsx` (placeholder replaced in Task 13)
- Create: `web/src/pages/HandoffsPage.tsx` (placeholder replaced in Task 15)
- Modify: `web/src/App.tsx`
- Modify: `web/src/pages/AuthPage.tsx`
- Modify: `web/src/components/AuthForm.tsx`
- Modify: `web/src/components/NavBar.tsx`
- Modify: `web/src/index.css`

**Interfaces:**
- Produces `AuthState` with `status: "loading" | "authenticated" | "anonymous"`.
- Produces `request<T>(path, options)`, `ApiError`, `setUnauthorizedHandler`.
- Produces `useApiQuery<T>(fetcher: () => Promise<T>, deps: unknown[])` with
  `{data, error, loading, reload, setData}`.
- Produces route guards and `AppShell`.
- Produces TypeScript types: `Project`, `Module`, `ModuleSummary`, `Revision`,
  `RevisionSummary`, `Artifact`, `Handoff`, `HandoffEvent`, `HandoffStatus`, and the
  create input types from the spec.

- [ ] **Step 1: Add the types and session-token helpers**

`types/index.ts` keeps `Greeting`, `User`, `AuthResponse` and adds the spec shapes.
All UUIDs and timestamps are `string`.

`lib/sessionToken.ts`:

```ts
const TOKEN_KEY = "asic-flow-token";
export function getAccessToken(): string | null;
export function storeAccessToken(token: string): void;
export function clearAccessToken(): void;
```

- [ ] **Step 2: Implement the HTTP wrapper**

```ts
export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

export interface RequestOptions {
  method?: string;
  json?: unknown;
  form?: FormData;
  auth?: "required" | "none";
  signal?: AbortSignal;
}

export function setUnauthorizedHandler(handler: () => void): () => void;
export function request<T>(path: string, options?: RequestOptions): Promise<T>;
```

Behavior: prefix `/api/v1`; inject the bearer token unless `auth === "none"`; set
`Content-Type: application/json` only for `json`; parse `detail` (string or FastAPI
validation array); on 401 for `auth: "required"` call the handler then throw
`ApiError`; convert network `TypeError` into `ApiError(0, "Cannot reach the server...")`;
never retry.

- [ ] **Step 3: Implement auth state, guards, and the shell**

`AuthProvider` uses `sessionToken` helpers and exposes `status` and `sessionExpired`.
Initial status is `loading` when a token exists, otherwise `anonymous`. On `/me`
success → authenticated; on a 401/403 failure → clear the token, set
`sessionExpired=true`, and set anonymous; on a non-auth failure (network/5xx) → set
anonymous without clearing the token. Register the unauthorized handler in an effect
and call it on 401. `saveSession` and a manual `signOut` clear `sessionExpired`.

`RequireAuth`: loading → `<LoadingState label="Restoring your session…" />`; anonymous
→ `<Navigate to="/signin" replace state={{ from: location.pathname + location.search,
reason: sessionExpired ? "expired" : undefined }} />`; authenticated → `<Outlet />`.
`GuestOnly` mirrors it and sends authenticated users to `/projects`.

`AppShell` renders a sidebar with Projects and Handoffs links, the signed-in email,
a sign-out button, and `<Outlet />`.

`App.tsx` routes:

```tsx
<Routes>
  <Route path="/" element={<HomePage />} />
  <Route element={<GuestOnly />}>
    <Route path="/signin" element={<AuthPage mode="signin" />} />
    <Route path="/signup" element={<AuthPage mode="signup" />} />
  </Route>
  <Route element={<RequireAuth />}>
    <Route element={<AppShell />}>
      <Route path="/projects" element={<ProjectsPage />} />
      <Route path="/handoffs" element={<HandoffsPage />} />
    </Route>
  </Route>
</Routes>
```

`AuthPage` redirects authenticated users to `/projects` and renders an info `Banner`
("Your session expired. Sign in again.") when `location.state.reason === "expired"`.
`AuthForm` navigates to `location.state.from ?? "/projects"` after success. `NavBar`
shows "Open dashboard" for signed-in users.

- [ ] **Step 4: Add the query hook and primitives**

`useApiQuery` runs the fetcher in an effect keyed by `deps` and a reload counter, uses
a generation counter so a stale response cannot overwrite a newer one, ignores results
after unmount, and exposes `reload` and `setData`. It does not abort the network
request; the UI's requests are small and the next run supersedes the previous one.

Create `PageHeader`, `Banner`, `LoadingState`, `EmptyState`, and `ErrorState` using the
existing CSS conventions. Add app-shell, page, card, banner, and skeleton styles to
`index.css`.

The placeholder `ProjectsPage` and `HandoffsPage` render `<PageHeader>` with a loading
state, so the route tree is buildable before Tasks 13 and 15.

- [ ] **Step 5: Verify**

Run:
```bash
cd web && npm run lint && npm run build
```
Expected: both pass. In the browser: signed-out `/projects` redirects to `/signin`;
signing in returns to `/projects`; refreshing `/projects` shows the restoring state and
does not flash the sign-in page; signing out returns to `/signin`.

- [ ] **Step 6: Commit**

```bash
git add web/src
git commit -m "feat(web): add auth gating, app shell, and HTTP layer"
```

---

### Task 13: Frontend — project list, creation, and detail

**Files:**
- Create: `web/src/services/projects.ts`
- Create: `web/src/services/rtl.ts` (module list/create functions; extended in Task 14)
- Modify: `web/src/pages/ProjectsPage.tsx`
- Create: `web/src/pages/ProjectDetailPage.tsx`
- Modify: `web/src/App.tsx`
- Modify: `web/src/index.css`

**Interfaces:**
- Produces `listProjects(): Promise<Project[]>`, `createProject(input): Promise<Project>`,
  `getProject(id): Promise<Project>`.
- Produces `listModules(projectId): Promise<ModuleSummary[]>`,
  `createModule(projectId, input): Promise<Module>`.
- Adds route `/projects/:projectId`.

- [ ] **Step 1: Implement the project and initial RTL services**

Both modules call `request` and return the typed responses.

- [ ] **Step 2: Implement the projects page**

`useApiQuery(listProjects, [])` drives loading, error, and empty states. Include an
inline create form (name, description) that calls `createProject`, resets on success,
refetches, and shows `ApiError.detail` in a `Banner`. Cards link to
`/projects/{id}` and show name, description, and creation date.

- [ ] **Step 3: Implement project detail and the route**

Fetch `getProject(projectId)` and `listModules(projectId)` in parallel. Render
breadcrumbs (Projects / name), the project header, module cards with revision counts
and status, and an inline create-module form. A missing project shows a not-found
state; errors show a retry state. Add the route in `App.tsx`.

- [ ] **Step 4: Verify**

Run: `cd web && npm run lint && npm run build`.
In the browser: create a project, open it, create a module, and confirm both survive a
refresh. Confirm a duplicate project name shows the 409 message.

- [ ] **Step 5: Commit**

```bash
git add web/src
git commit -m "feat(web): add project list, creation, and detail"
```

---

### Task 14: Frontend — module detail, revisions, sealing, and artifacts

**Files:**
- Modify: `web/src/services/rtl.ts`
- Create: `web/src/pages/ModuleDetailPage.tsx`
- Create: `web/src/pages/RevisionDetailPage.tsx`
- Create: `web/src/components/ArtifactUpload.tsx`
- Create: `web/src/components/StatusBadge.tsx`
- Create: `web/src/components/ConfirmDialog.tsx`
- Modify: `web/src/App.tsx`
- Modify: `web/src/index.css`

**Interfaces:**
- Produces `getModule`, `updateModule`, `listRevisions`, `createRevision`, `getRevision`,
  `getRevisions(ids)`, `sealRevision`, `listArtifacts`, `uploadArtifact`,
  `downloadArtifact`.
- Adds routes `/modules/:moduleId` and `/revisions/:revisionId`.

- [ ] **Step 1: Extend the RTL service**

Implement the remaining calls. `uploadArtifact` sends `FormData` with field `file`.
`downloadArtifact(id, filename)` fetches with the bearer token, converts the response to
a blob, creates an object URL, clicks a temporary anchor with the `download` attribute,
and revokes the URL.

- [ ] **Step 2: Implement module detail**

Fetch the module, its revisions, and the owning project (for breadcrumbs) in parallel
after the module resolves. Show owner, status, and a revision list. The owner sees an
Archive/Restore action calling `updateModule`. The inline revision form collects commit
ID, branch, source files (one per line), and notes; on success it refetches.
`StatusBadge` renders OPEN/SEALED text plus a dot.

- [ ] **Step 3: Implement revision detail**

Fetch the revision, the project, and the artifacts in parallel. Show commit, branch,
source files, notes, artifact count, and created date. Show a "Seal revision"
confirmation when the revision is OPEN and the current user is the creator or module
owner. Hide artifact upload when SEALED. `ArtifactUpload` posts the selected file,
shows the pending state, announces success, and refetches. Each artifact row has a
download button and shows size and SHA-256.

`ConfirmDialog` uses a native `<dialog>` with `showModal()`, focuses Cancel, closes on
Escape, and disables both buttons while pending.

- [ ] **Step 4: Add the routes and verify**

Add `/modules/:moduleId` and `/revisions/:revisionId`. Run
`cd web && npm run lint && npm run build`. In the browser: create a revision, upload a
file, verify the checksum appears, download it and compare the bytes, seal the
revision, and confirm upload is no longer offered.

- [ ] **Step 5: Commit**

```bash
git add web/src
git commit -m "feat(web): add revision, sealing, and artifact UI"
```

---

### Task 15: Frontend — handoff inbox, detail, and actions

**Files:**
- Create: `web/src/services/handoffs.ts`
- Create: `web/src/services/users.ts`
- Create: `web/src/pages/HandoffDetailPage.tsx`
- Create: `web/src/pages/NotFoundPage.tsx`
- Create: `web/src/components/HandoffTimeline.tsx`
- Modify: `web/src/pages/HandoffsPage.tsx`
- Modify: `web/src/pages/RevisionDetailPage.tsx`
- Modify: `web/src/App.tsx`
- Modify: `web/src/index.css`

**Interfaces:**
- Produces `listHandoffs({box, status, revisionId})`, `createHandoff(input)`,
  `getHandoff(id)`, `submitHandoff`, `acceptHandoff`, `rejectHandoff`, `cancelHandoff`.
- Produces `lookupUserByEmail(email)` and `getUsers(ids)`.
- Adds routes `/handoffs/:handoffId` and `*`.

- [ ] **Step 1: Implement the services**

`handoffs.ts` maps the box/status/revision filters to query parameters.
`users.ts` caches resolved users by ID for the duration of the page.

- [ ] **Step 2: Implement the handoff list**

`HandoffsPage` reads `box` and `status` from the URL search parameters (default
`inbox`), fetches the handoffs, then batch-fetches revisions and counterpart users in a
second wave. Render Inbox/Sent links with `aria-current`, a status `<select>`, and a
table with status badge, module/commit, counterpart email, and updated date. Missing
revisions show "Revision unavailable"; missing users show "Unknown user". Include
empty, loading, error+retry, and filtered-empty states.

- [ ] **Step 3: Add the handoff section to revision detail**

Below artifacts, list handoffs for the revision (`box=all&revision_id=`). When the
revision is SEALED, show a create-handoff form: receiver email (debounced lookup via
`lookupUserByEmail`, rejecting self), an optional note, and a "Create draft" button.
On success navigate to `/handoffs/{id}`.

- [ ] **Step 4: Implement handoff detail**

Fetch the handoff and its events, then batch-resolve the submitter, receiver, and event
actors; fetch the revision and then the project for breadcrumbs. Render the summary,
`StatusBadge`, `HandoffTimeline` (ordered by `sequence`), and actions per the matrix:

- DRAFT + submitter: Submit (direct), Cancel (confirm).
- SUBMITTED + receiver: Accept (confirm), Reject (confirm with required reason).
- SUBMITTED + submitter: Cancel (confirm).
- REJECTED + submitter: Resubmit (creates a new handoff with the same revision and
  receiver, then navigates to it).
- Other cases: read-only.

On success, update the handoff from the response and refetch events. On 409, refetch
and show "This handoff changed. Review the latest state before acting." On 403, show a
permission message.

- [ ] **Step 5: Add the routes and verify with two users**

Add `/handoffs/:handoffId` and the `*` not-found route. Run
`cd web && npm run lint && npm run build`. Using two browser profiles:

1. User A creates a project, module, revision, uploads an artifact, and seals it.
2. User A creates a handoff to user B, submits it.
3. User B sees it in Inbox, opens it, accepts it.
4. User A sees ACCEPTED in Sent; the timeline shows both events.
5. Repeat with Reject and confirm the rejection reason is required.
6. Confirm user B cannot submit/cancel and user A cannot accept/reject.
7. Confirm a resubmission creates a new DRAFT and leaves the rejected handoff intact.

- [ ] **Step 6: Commit**

```bash
git add web/src
git commit -m "feat(web): add handoff inbox, detail, and actions"
```

---

### Task 16: Final verification

**Files:** none expected; fix anything the verification uncovers.

- [ ] **Step 1: Run the full backend suite**

```bash
cd api
uv run pytest -q
uv run ruff check .
```
Expected: all unit/API tests pass and ruff reports no issues.

- [ ] **Step 2: Run the integration suite**

Ensure PostgreSQL and MinIO are running (`docker compose up -d postgres minio`) and the
three migrations are applied:

```bash
make migrate-up SERVICE=project_service
make migrate-up SERVICE=rtl_service
make migrate-up SERVICE=workflow_service
cd api && RUN_INTEGRATION=1 uv run pytest -m integration -q
```
Expected: all integration tests pass, including concurrent accept and MinIO
round-trip.

- [ ] **Step 3: Verify migrations upgrade and downgrade on a disposable database**

```bash
docker compose exec postgres createdb -U asic asic_migrations_test
export DATABASE_URL=postgresql+asyncpg://asic:asic@localhost:5432/asic_migrations_test
for svc in project_service rtl_service workflow_service; do
  (cd api && uv run alembic -c migrations/$svc/alembic.ini upgrade head)
  (cd api && uv run alembic -c migrations/$svc/alembic.ini downgrade base)
done
docker compose exec postgres dropdb -U asic asic_migrations_test
unset DATABASE_URL
```
Expected: every upgrade and downgrade succeeds; the development database is untouched.

- [ ] **Step 4: Verify the frontend**

```bash
cd web && npm run lint && npm run build
```
Expected: type-check and production build pass.

- [ ] **Step 5: Run the two-user browser walkthrough from Task 15, Step 5**

Also verify: an expired token redirects to sign-in with a session-expired notice; a
dangling handoff revision renders "Revision unavailable"; the mobile layout at 400 px
width keeps forms and tables usable.

- [ ] **Step 6: Commit any fixes**

```bash
git add -A
git commit -m "fix: address final verification findings"
```

If no files changed, skip this commit.
