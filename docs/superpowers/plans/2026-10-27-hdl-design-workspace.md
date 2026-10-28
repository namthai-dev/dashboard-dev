# HDL Design Workspace Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the complete HDL Design Workspace from issue #11: project-scoped workspaces, hierarchical HDL editing, immutable revisions, ZIP export, asynchronous Icarus/Yosys jobs, in-browser waveforms, and SVG schematics.

**Architecture:** A new DDD/hexagonal `hdl_service` owns schema `hdl` and exposes HTTP routes through the existing FastAPI app. A separate `arq` worker consumes Redis jobs, materializes a revision snapshot into a temp directory, runs pluggable EDA adapters as limited non-root subprocesses, and stores logs and outputs in MinIO. The React app follows the existing plain-CSS page/component conventions.

**Tech Stack:** Python 3.13, uv, FastAPI, SQLAlchemy 2 async, Alembic, PostgreSQL, MinIO, Redis, arq, PyYAML, Icarus Verilog, Yosys, netlistsvg; React 19, TypeScript, Webpack, CodeMirror 6.

**Spec:** `docs/superpowers/specs/2026-10-27-hdl-design-workspace-design.md`

## Global Constraints

- Python 3.13; add packages with `uv add`, never `pip install`.
- All backend commands run from `api/` with `uv run …`.
- All frontend commands run from `web/` with `npm …`.
- New service layout: `services/hdl_service/{domains,apps,infras,interfaces/http,bootstrap.py,main.py,settings.py}`.
- PostgreSQL schema `hdl`; Alembic version table `alembic_version_hdl_service`.
- No imports of another service's internals; no cross-schema tables or foreign keys.
- JWT contract: HS256, `AUTH_SECRET_KEY`, `sub` = user UUID, `exp` required, 401 on any invalid token.
- Job statuses: `QUEUED`, `RUNNING`, `SUCCEEDED`, `FAILED`, `CANCELLED`.
- Job types: `COMPILE`, `SIMULATE`, `SYNTHESIZE`.
- File kinds: `FILE`, `DIR`; languages: `VERILOG`, `SYSTEMVERILOG`, `SDC`, `TCL`, `YOSYS`, `MARKDOWN`, `PLAIN`.
- Artifact kinds: `LOG`, `VCD`, `NETLIST`, `SCHEMATIC`.
- Paths: ≤512 chars, ≤10 segments, each 1–100 chars matching `^[A-Za-z0-9._-]+$`, no `.`/`..`, no absolute paths, no backslash, `project.yaml` reserved at the root.
- Allowed extensions: `.v .sv .vh .svh .sdc .tcl .ys .md .f`.
- Limits: 1 MiB per file, 10 MiB per workspace, 1000 files.
- Worker limits: 300 s timeout and CPU, 512 MiB address space, 50 MiB file size, 64 processes, 256 open files.
- Waveform caps: 50 MiB artifact, 256 signals, 200 000 changes.
- `AUTH_SECRET_KEY` default: `dev-only-change-me-please-use-a-secure-key`.
- Frontend: TypeScript `strict`, plain CSS in `web/src/index.css`, no shadcn/Tailwind, no new test runner.
- `docker-compose.yml` stays at the repository root; no `infra/` directory.
- Every task ends with a commit.

## Review Focus

These are the input classes most likely to break in ways the happy-path tests miss. Each has a named test in the owning task.

1. A stored manifest containing `../` or an absolute path must never write outside the job work directory — Task 8 `test_manifest_path_traversal_rejected`.
2. Two tabs saving the same file must not silently lose an edit; the stale write returns 409 — Task 4 `test_update_file_requires_matching_version`.
3. Two simultaneous snapshot requests must get distinct, contiguous sequences — Task 5 `test_concurrent_snapshots_get_distinct_sequences`.
4. A malformed or enormous VCD must fail fast or truncate, never hang or exhaust memory — Task 6 `test_malformed_vcd_raises` and `test_change_cap_truncates`.
5. Cancelling or timing out a job must kill the tool's whole process group — Task 8 `test_timeout_kills_process_group`.

---

### Task 1: Service skeleton, settings, models, and migration

**Files:**
- Create: `api/services/hdl_service/__init__.py`
- Create: `api/services/hdl_service/domains/__init__.py`
- Create: `api/services/hdl_service/apps/__init__.py`
- Create: `api/services/hdl_service/infras/__init__.py`
- Create: `api/services/hdl_service/interfaces/__init__.py`
- Create: `api/services/hdl_service/interfaces/http/__init__.py`
- Create: `api/services/hdl_service/settings.py`
- Create: `api/services/hdl_service/infras/database.py`
- Create: `api/services/hdl_service/infras/models.py`
- Create: `api/migrations/hdl_service/alembic.ini`
- Create: `api/migrations/hdl_service/env.py`
- Create: `api/migrations/hdl_service/script.py.mako`
- Create: `api/migrations/hdl_service/versions/0001_create_hdl_schema.py`
- Test: `api/tests/test_hdl_models.py`
- Test: `api/tests/integration/test_hdl_service.py`

**Interfaces:**
- Produces: `settings.DATABASE_URL`, `settings.AUTH_SECRET_KEY`, `settings.AUTH_ALGORITHM`, all `MINIO_*` and `HDL_*` constants; `infras.models.Base` and the five model classes; `infras.database.session_factory` and `get_session()`.

- [ ] **Step 1: Write the failing model test**

```python
# api/tests/test_hdl_models.py
from services.hdl_service.infras.models import Base


def test_models_live_in_hdl_schema():
    names = {table.name for table in Base.metadata.sorted_tables}
    assert names == {"workspaces", "files", "workspace_revisions", "jobs", "job_artifacts"}
    assert {table.schema for table in Base.metadata.sorted_tables} == {"hdl"}
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `cd api && uv run pytest tests/test_hdl_models.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement settings, database, models, and migration**

Create `settings.py` with module-level `os.environ.get` constants exactly as named in the spec's §8.2 table, plus the shared `DATABASE_URL`, `AUTH_SECRET_KEY`, `AUTH_ALGORITHM`, and `MINIO_*` values copied from `rtl_service/settings.py`.

Create `infras/database.py` following `project_service/infras/database.py`: module-level `create_async_engine(settings.DATABASE_URL, pool_pre_ping=True)`, `async_sessionmaker(expire_on_commit=False)`, and an async `get_session()` generator.

Create `infras/models.py` with `Base(DeclarativeBase)` and the five tables from spec §5.1–5.5, using `{"schema": "hdl"}` in `__table_args__`, `PostgresUUID(as_uuid=True)`, `DateTime(timezone=True)`, `JSONB`, all named constraints and indexes.

Copy `api/migrations/rtl_service/{alembic.ini,env.py,script.py.mako}` into `api/migrations/hdl_service/`, changing the module path to `services.hdl_service.infras.models`, the schema allowlist to `hdl`, and `version_table` to `alembic_version_hdl_service`.

Write `0001_create_hdl_schema.py` with `op.execute("CREATE SCHEMA IF NOT EXISTS hdl")` first, then the five tables, constraints, and indexes. Downgrade drops in reverse dependency order and then the schema.

- [ ] **Step 4: Run the tests**

Run: `cd api && uv run pytest tests/test_hdl_models.py -v`
Expected: PASS.

Run with a migrated database:
`cd api && RUN_INTEGRATION=1 uv run pytest tests/integration/test_hdl_service.py::test_hdl_migration_upgrade_and_downgrade -v`
Expected: PASS when PostgreSQL is available; otherwise SKIPPED.

- [ ] **Step 5: Commit**

```bash
git add api/services/hdl_service api/migrations/hdl_service api/tests/test_hdl_models.py api/tests/integration/test_hdl_service.py
git commit -m "feat(hdl): add service skeleton, models, and migration"
```

---

### Task 2: Path and identifier rules

**Files:**
- Create: `api/services/hdl_service/domains/paths.py`
- Create: `api/services/hdl_service/domains/entities.py`
- Test: `api/tests/test_hdl_paths.py`

**Interfaces:**
- Produces: `validate_path(path: str, max_length: int = 512) -> str`; `language_for_path(path: str) -> FileLanguage`; `validate_identifier(value: str) -> str`; `InvalidPath(ValueError)`, `UnsupportedExtension(InvalidPath)`, `InvalidIdentifier(ValueError)`; the `FileKind`, `FileLanguage`, `JobType`, `JobStatus`, `ArtifactKind` StrEnums and the frozen dataclasses `Workspace`, `WorkspaceDetail`, `FileSummary`, `FileRecord`, `FileDetail`, `RevisionFile`, `RevisionSummary`, `RevisionDetail`, `Job`, `JobArtifact`, `JobDetail`, `DeleteOutcome`.

- [ ] **Step 1: Write the failing path tests**

```python
# api/tests/test_hdl_paths.py
import pytest

from services.hdl_service.domains.entities import FileLanguage
from services.hdl_service.domains.paths import (
    InvalidIdentifier,
    InvalidPath,
    UnsupportedExtension,
    language_for_path,
    validate_identifier,
    validate_path,
)


@pytest.mark.parametrize(
    "path",
    ["rtl/top.sv", "tb/alu_tb.sv", "a.b/c-d_e/f", "rtl"],
)
def test_accepts_canonical_paths(path):
    assert validate_path(path) == path


@pytest.mark.parametrize(
    "path",
    ["", "/etc/passwd", "../x.sv", "rtl/../tb/x.sv", "rtl//x.sv", "rtl/", "rtl\\x.sv", "rtl/x\x00.sv", "project.yaml"],
)
def test_rejects_unsafe_paths(path):
    with pytest.raises(InvalidPath):
        validate_path(path)


def test_rejects_too_many_segments():
    with pytest.raises(InvalidPath):
        validate_path("/".join(["a"] * 11))


def test_maps_extensions_case_insensitively():
    assert language_for_path("rtl/top.SV") is FileLanguage.SYSTEMVERILOG
    assert language_for_path("rtl/top.vh") is FileLanguage.VERILOG
    assert language_for_path("constraints/design.sdc") is FileLanguage.SDC


def test_rejects_unknown_extension():
    with pytest.raises(UnsupportedExtension):
        language_for_path("rtl/top.vhd")


@pytest.mark.parametrize("name", ["top", "_alu", "a$b9"])
def test_accepts_identifiers(name):
    assert validate_identifier(name) == name


@pytest.mark.parametrize("name", ["", "9top", "a-b", "a b", "a/b"])
def test_rejects_identifiers(name):
    with pytest.raises(InvalidIdentifier):
        validate_identifier(name)
```

- [ ] **Step 2: Run and confirm failure**

Run: `cd api && uv run pytest tests/test_hdl_paths.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement the rules and entities**

`validate_path` splits on `/`, rejects empty/`.`/`..` segments, checks the segment regex, length limits, backslash/NUL, leading `/`, and the root `project.yaml`. `language_for_path` lowercases the suffix and looks it up in the extension table. `validate_identifier` applies `^[A-Za-z_][A-Za-z0-9_$]*$` and the 200-character limit.

Define the StrEnums and frozen dataclasses exactly as in spec §5; `WorkspaceDetail` extends `Workspace` with `file_count`, `revision_count`, `latest_revision: RevisionSummary | None`; `FileRecord` extends `FileSummary` with `content_sha256`; `FileDetail` extends `FileRecord` with `content`; `JobDetail` extends `Job` with `artifacts: list[JobArtifact]`.

- [ ] **Step 4: Run the tests**

Run: `cd api && uv run pytest tests/test_hdl_paths.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/services/hdl_service/domains api/tests/test_hdl_paths.py
git commit -m "feat(hdl): add path rules and domain entities"
```

---

### Task 3: Workspaces — repository, use cases, and HTTP API

**Files:**
- Create: `api/services/hdl_service/apps/errors.py`
- Create: `api/services/hdl_service/apps/ports.py`
- Create: `api/services/hdl_service/apps/workspaces.py`
- Create: `api/services/hdl_service/infras/repository.py`
- Create: `api/services/hdl_service/interfaces/http/dependencies.py`
- Create: `api/services/hdl_service/interfaces/http/schemas.py`
- Create: `api/services/hdl_service/interfaces/http/router.py`
- Create: `api/services/hdl_service/bootstrap.py`
- Create: `api/services/hdl_service/main.py`
- Modify: `api/main.py`
- Create: `api/tests/hdl_fakes.py`
- Test: `api/tests/test_hdl_workspaces_api.py`
- Test: `api/tests/integration/test_hdl_service.py` (extend)

**Interfaces:**
- Consumes: entities and paths from Task 2; models/session from Task 1.
- Produces: `HdlRepository` Protocol with
  `add_workspace(project_id: UUID, name: str, description: str | None, created_by_user_id: UUID) -> Workspace`,
  `list_workspaces(project_id: UUID) -> list[Workspace]`,
  `get_workspace(workspace_id: UUID) -> WorkspaceDetail | None`,
  `update_workspace(workspace_id: UUID, name: str, description: str | None, top_module: str | None, simulation_top_module: str | None) -> WorkspaceDetail | None`;
  `create_workspace`, `list_workspaces`, `get_workspace`, `update_workspace` use cases;
  `create_app()`; dependencies `get_hdl_repository`, `HdlRepositoryDep`, `CurrentUserId`;
  the workspace endpoints.

- [ ] **Step 1: Write the failing HTTP tests**

```python
# api/tests/test_hdl_workspaces_api.py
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
```

- [ ] **Step 2: Run and confirm failure**

Run: `cd api && uv run pytest tests/test_hdl_workspaces_api.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement errors, ports, repository, use cases, and HTTP layer**

`apps/errors.py` defines one bare exception class per failure: `WorkspaceNotFound`, `WorkspaceNameConflict`, `FileNotFound`, `DuplicatePath`, `PathConflict`, `DirectoryNotEmpty`, `DirectoryImmutable`, `FileVersionConflict`, `FileTooLarge`, `WorkspaceTooLarge`, `TooManyFiles`, `EmptyWorkspace`, `RevisionNotFound`, `RevisionSourceMissing`, `TopModuleRequired`, `JobNotFound`, `JobNotCancellable`, `ArtifactNotFound`, `InvalidWaveform`, `WaveformTooLarge`, `QueueUnavailable`, `StorageFailure`.

`apps/ports.py` defines the `HdlRepository` Protocol. This task adds the four workspace methods; later tasks extend the same Protocol. Also define `HdlStorage` (`put`, `open`, `remove`), `JobQueue` (`enqueue`, `abort`), `JobLimits`, `ToolSpec`, `GeneratedFile`, `ToolResult`, `Toolchain`, and the four async tool Protocols from spec §8.3. `JobLimits` fields, in order: `timeout_seconds`, `cpu_seconds`, `memory_bytes`, `fsize_bytes`, `max_procs`, `max_nofile`.

`infras/repository.py` implements `SqlAlchemyHdlRepository(session, max_files: int, max_workspace_bytes: int)`. `add_workspace` translates `IntegrityError` into `WorkspaceNameConflict`. `get_workspace` returns `WorkspaceDetail` with correlated counts and the latest revision summary; return `None` when missing.

`apps/workspaces.py` implements the four async use cases, raising `WorkspaceNotFound`/`WorkspaceNameConflict`.

`interfaces/http/dependencies.py` copies the JWT dependency from `rtl_service/interfaces/http/dependencies.py` and adds `get_hdl_repository(session: SessionDep) -> HdlRepository` and the `Annotated` aliases.

`interfaces/http/schemas.py` mirrors the spec shapes with snake_case field names and `StringConstraints(strip_whitespace=True, min_length=1, max_length=200)` for names. Validate top modules with `validate_identifier` in the router.

`interfaces/http/router.py` uses `APIRouter(prefix="/api/v1", tags=["hdl"])` and maps errors: 404 `WorkspaceNotFound`, 409 `WorkspaceNameConflict`, 401 from the dependency, 422 validation.

`bootstrap.py` returns a FastAPI app with the router and `/health`; `main.py` exports `app = create_app()`. Modify `api/main.py` to import and include the HDL router.

`tests/hdl_fakes.py` starts `FakeHdlRepository` with in-memory workspace storage, deterministic timestamps, and the four implemented methods.

- [ ] **Step 4: Run the tests**

Run: `cd api && uv run pytest tests/test_hdl_workspaces_api.py -v`
Expected: PASS.

Run: `cd api && uv run pytest tests/integration/test_hdl_service.py -v` with `RUN_INTEGRATION=1` and a migrated database; expected PASS for the workspace repository round-trip and unique constraint.

- [ ] **Step 5: Commit**

```bash
git add api/services/hdl_service api/main.py api/tests/hdl_fakes.py api/tests/test_hdl_workspaces_api.py api/tests/integration/test_hdl_service.py
git commit -m "feat(hdl): add workspace domain, persistence, and API"
```

---

### Task 4: Files — working copy, content storage, optimistic concurrency

**Files:**
- Create: `api/services/hdl_service/infras/storage.py`
- Create: `api/services/hdl_service/apps/files.py`
- Modify: `api/services/hdl_service/apps/ports.py`
- Modify: `api/services/hdl_service/infras/repository.py`
- Modify: `api/services/hdl_service/interfaces/http/{dependencies,schemas,router}.py`
- Modify: `api/tests/hdl_fakes.py`
- Create: `api/tests/conftest.py`
- Modify: `api/tests/test_hdl_workspaces_api.py` (move fixtures to conftest)
- Test: `api/tests/test_hdl_files_api.py`
- Test: `api/tests/integration/test_hdl_service.py` (extend)

**Interfaces:**
- Consumes: `validate_path`, `language_for_path`, `FileKind`, `FileLanguage`, `FileRecord`, `FileDetail`, `DeleteOutcome`, `HdlStorage`.
- Produces: `MinioHdlStorage` and `get_hdl_storage()`; `HdlRepository` adds
  `add_file(file_id: UUID, workspace_id: UUID, path: str, kind: FileKind, language: FileLanguage | None, content_sha256: str | None, size_bytes: int, updated_by_user_id: UUID) -> FileRecord`,
  `list_files(workspace_id: UUID) -> list[FileRecord]`,
  `get_file(workspace_id: UUID, file_id: UUID) -> FileRecord | None`,
  `update_file(workspace_id: UUID, file_id: UUID, path: str, content_sha256: str, size_bytes: int, language: FileLanguage, expected_version: int, updated_by_user_id: UUID) -> FileRecord | None`,
  `delete_file(workspace_id: UUID, file_id: UUID) -> DeleteOutcome`;
  use cases `create_file`, `list_files`, `get_file`, `update_file`, `delete_file`;
  file endpoints; `get_hdl_max_source_bytes()`, `get_hdl_limits()`.

- [ ] **Step 1: Write the failing file tests**

```python
# api/tests/test_hdl_files_api.py
# Reuse the client/auth fixtures from test_hdl_workspaces_api.py by putting them
# in api/tests/conftest.py in this task.


def test_create_file_creates_parent_directories(client, repository):
    workspace_id = create_workspace(client)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/alu/alu.sv", "kind": "FILE", "content": "module alu; endmodule"},
        headers=auth_headers(),
    )
    assert response.status_code == 201
    paths = {item["path"] for item in client.get(
        f"/api/v1/workspaces/{workspace_id}/files", headers=auth_headers()
    ).json()}
    assert {"rtl", "rtl/alu", "rtl/alu/alu.sv"} <= paths
    assert response.json()["language"] == "SYSTEMVERILOG"
    assert response.json()["version"] == 1


def test_update_file_requires_matching_version(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    file = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    ).json()

    saved = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{file['id']}",
        json={"content": "module top; wire a; endmodule", "expected_version": 1},
        headers=headers,
    )
    assert saved.status_code == 200
    assert saved.json()["version"] == 2

    stale = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{file['id']}",
        json={"content": "module top; wire b; endmodule", "expected_version": 1},
        headers=headers,
    )
    assert stale.status_code == 409


def test_rejects_oversized_file(client):
    workspace_id = create_workspace(client)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/big.sv", "kind": "FILE", "content": "x" * (1024 * 1024 + 1)},
        headers=auth_headers(),
    )
    assert response.status_code == 413


def test_delete_non_empty_directory_conflicts(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    directory = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl", "kind": "DIR"},
        headers=headers,
    ).json()
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    )
    assert client.delete(
        f"/api/v1/workspaces/{workspace_id}/files/{directory['id']}", headers=headers
    ).status_code == 409


def test_directory_cannot_be_renamed(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    directory = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl", "kind": "DIR"},
        headers=headers,
    ).json()
    response = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{directory['id']}",
        json={"path": "src", "expected_version": 1},
        headers=headers,
    )
    assert response.status_code == 422


def test_cross_workspace_file_is_404(client):
    first = create_workspace(client, name="first")
    second = create_workspace(client, name="second")
    headers = auth_headers()
    file = client.post(
        f"/api/v1/workspaces/{first}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    ).json()
    response = client.get(
        f"/api/v1/workspaces/{second}/files/{file['id']}", headers=headers
    )
    assert response.status_code == 404
```

Add `create_workspace(client, name="cpu")` and the shared fixtures to `api/tests/conftest.py`.

- [ ] **Step 2: Run and confirm failure**

Run: `cd api && uv run pytest tests/test_hdl_files_api.py -v`
Expected: FAIL (404 or `ModuleNotFoundError`).

- [ ] **Step 3: Implement storage, repository methods, use cases, and endpoints**

`infras/storage.py` mirrors `rtl_service/infras/storage.py`: sync MinIO client, lazy bucket creation behind a lock, `S3Error` mapping to `StorageFailure`, and a module-level lazy singleton exposed by `get_hdl_storage()`.

Repository `add_file` runs one transaction: verify the workspace exists, create missing parent `DIR` rows, reject an existing path or a parent that is a `FILE`, enforce `max_files` and `max_workspace_bytes`, insert, commit. `list_files` returns `FileRecord`s (including hashes) so working-copy export never needs a second query. `update_file` loads the row, rejects directories, applies the conditional `version` update, and returns `None` on a version mismatch. `delete_file` returns `DeleteOutcome.NOT_EMPTY` when a directory has children; escape `%` and `_` when matching the path prefix.

`apps/files.py` hashes UTF-8 content, writes `hdl/workspaces/{workspace_id}/blobs/{sha256}` before the row write, reads blobs for `get_file`, and maps repository outcomes to the app errors. Empty content is a zero-byte blob.

Router endpoints: list/get/create/patch/delete as specified, with 413 for `FileTooLarge`, 409 for `DuplicatePath`, `PathConflict`, `FileVersionConflict`, `DirectoryNotEmpty`, and 422 for `DirectoryImmutable`, `InvalidPath`, `UnsupportedExtension`.

Extend `FakeHdlRepository` and add `FakeHdlStorage` to `tests/hdl_fakes.py`.

- [ ] **Step 4: Run the tests**

Run: `cd api && uv run pytest tests/test_hdl_files_api.py tests/test_hdl_paths.py -v`
Expected: PASS.

Run the integration test with `RUN_INTEGRATION=1`; expected PASS for file round-trip, version conflict, and cascade.

- [ ] **Step 5: Commit**

```bash
git add api/services/hdl_service api/tests/hdl_fakes.py api/tests/conftest.py api/tests/test_hdl_files_api.py api/tests/integration/test_hdl_service.py
git commit -m "feat(hdl): add file tree, content storage, and optimistic concurrency"
```

---

### Task 5: Revisions, project.yaml, and ZIP export

**Files:**
- Modify: `api/pyproject.toml` (`uv add pyyaml`)
- Create: `api/services/hdl_service/apps/revisions.py`
- Create: `api/services/hdl_service/apps/exports.py`
- Modify: `api/services/hdl_service/apps/errors.py`
- Modify: `api/services/hdl_service/apps/ports.py`
- Modify: `api/services/hdl_service/infras/repository.py`
- Modify: `api/services/hdl_service/interfaces/http/{schemas,router}.py`
- Modify: `api/tests/hdl_fakes.py`
- Test: `api/tests/test_hdl_revisions_api.py`
- Test: `api/tests/integration/test_hdl_service.py` (extend)

**Interfaces:**
- Consumes: files and storage from Task 4.
- Produces: `HdlRepository` adds
  `create_revision(revision_id: UUID, workspace_id: UUID, message: str | None, created_by_user_id: UUID) -> RevisionDetail`,
  `list_revisions(workspace_id: UUID) -> list[RevisionSummary]`,
  `get_revision(workspace_id: UUID, revision_id: UUID) -> RevisionDetail | None`;
  use cases `create_revision`, `list_revisions`, `get_revision`; `project_yaml(...)`;
  `build_zip(...)`; revision and export endpoints.

- [ ] **Step 1: Add async test support and write the failing revision tests**

Run: `cd api && uv add --dev pytest-asyncio`
Add `asyncio_mode = "auto"` under `[tool.pytest.ini_options]` in `api/pyproject.toml`.

Add this integration test to `api/tests/integration/test_hdl_service.py`, following the
file's existing skip pattern:

```python
@pytest.mark.asyncio
async def test_concurrent_snapshots_get_distinct_sequences(session_factory):
    workspace_id = await seed_workspace_with_file(session_factory)
    first, second = await asyncio.gather(
        snapshot_in_session(session_factory, workspace_id),
        snapshot_in_session(session_factory, workspace_id),
    )
    assert sorted([first.sequence, second.sequence]) == [1, 2]
```

`snapshot_in_session` opens its own session and calls
`SqlAlchemyHdlRepository(session, …).create_revision(uuid4(), workspace_id, None, user_id)`.

```python
# api/tests/test_hdl_revisions_api.py
import io
import zipfile


def test_snapshot_captures_manifest_and_project_yaml(client, repository):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    client.patch(
        f"/api/v1/workspaces/{workspace_id}",
        json={"top_module": "top"},
        headers=headers,
    )
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    )
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions",
        json={"message": "first"},
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["sequence"] == 1
    assert body["top_module"] == "top"
    assert [item["path"] for item in body["files"]] == ["rtl", "rtl/top.sv"]


def test_sequences_increment(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    )
    first = client.post(f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers)
    second = client.post(f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers)
    assert (first.json()["sequence"], second.json()["sequence"]) == (1, 2)


def test_empty_workspace_conflicts(client):
    workspace_id = create_workspace(client)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=auth_headers()
    )
    assert response.status_code == 409


def test_zip_contains_files_directories_and_project_yaml(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/empty", "kind": "DIR"},
        headers=headers,
    )
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    )
    revision_id = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    ).json()["id"]

    response = client.get(
        f"/api/v1/workspaces/{workspace_id}/revisions/{revision_id}/download",
        headers=headers,
    )
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {
            "rtl/",
            "rtl/empty/",
            "rtl/top.sv",
            "project.yaml",
        }
        assert b"module top" in archive.read("rtl/top.sv")
```

- [ ] **Step 2: Run and confirm failure**

Run: `cd api && uv run pytest tests/test_hdl_revisions_api.py -v`
Expected: FAIL with 404.

- [ ] **Step 3: Implement snapshots and export**

Add `pyyaml` with `cd api && uv add pyyaml`.

`apps/exports.py`:

```python
def project_yaml(name: str, top_module: str | None, simulation_top_module: str | None,
                 files: list[RevisionFile]) -> str
def build_zip(storage: HdlStorage, files: list[RevisionFile], manifest_yaml: str) -> BinaryIO
```

`project_yaml` uses `yaml.safe_dump({...}, sort_keys=False)` with the spec's shape. `build_zip` writes a `SpooledTemporaryFile`, adds directory entries with trailing `/`, adds `project.yaml`, and streams each blob by SHA. It validates each path first and raises `InvalidPath` if a stored path is unsafe.

Repository `create_revision` opens one transaction, locks the workspace with `FOR UPDATE`, reads files ordered by path, rejects an empty workspace (`EmptyWorkspace`) and the workspace byte cap (`WorkspaceTooLarge`), computes `MAX(sequence)+1`, inserts the manifest JSONB and top-module values, commits, and returns `RevisionDetail`. `list_revisions` and `get_revision` follow the existing read-model pattern.

`apps/revisions.py` calls the repository, then best-effort uploads `project.yaml` to `hdl/workspaces/{ws}/revisions/{rev}/project.yaml`; a failed upload is logged and does not fail the request. Add working-copy export by constructing `RevisionFile` entries from `FileRecord`s and the workspace's current top modules.

Router: `POST/GET /workspaces/{id}/revisions`, `GET /workspaces/{id}/revisions/{rev}`, `GET .../download`, and `GET /workspaces/{id}/download`. Build the ZIP in `run_in_threadpool` and return `StreamingResponse` with `application/zip` and a sanitized `Content-Disposition`.

- [ ] **Step 4: Run the tests**

Run: `cd api && uv run pytest tests/test_hdl_revisions_api.py -v`
Expected: PASS.

Run the integration tests including `test_concurrent_snapshots_get_distinct_sequences`, which starts two sessions that both call `create_revision` and asserts sequences `{1, 2}`.

- [ ] **Step 5: Commit**

```bash
git add api/pyproject.toml api/uv.lock api/services/hdl_service api/tests/hdl_fakes.py api/tests/test_hdl_revisions_api.py api/tests/integration/test_hdl_service.py
git commit -m "feat(hdl): add immutable revisions and ZIP export"
```

---

### Task 6: VCD parser

**Files:**
- Create: `api/services/hdl_service/apps/waveform.py`
- Modify: `api/services/hdl_service/apps/errors.py`
- Test: `api/tests/test_hdl_waveform.py`

**Interfaces:**
- Produces: `parse_vcd(data: bytes, *, max_signals: int, max_changes: int) -> Waveform`; dataclasses `WaveformSignal(identifier, name, scope, width, changes)` and `Waveform(timescale, end_time, truncated, signals)`; `InvalidWaveform`.

- [ ] **Step 1: Write the failing parser tests**

```python
# api/tests/test_hdl_waveform.py
import pytest

from services.hdl_service.apps.errors import InvalidWaveform
from services.hdl_service.apps.waveform import parse_vcd

SAMPLE = """$timescale 1ns $end
$scope module tb $end
$var wire 1 ! clk $end
$var reg 8 # data [7:0] $end
$upscope $end
$enddefinitions $end
#0
0!
b0 #
#5
1!
b1010 #
#10
0!
"""


def test_parses_scalar_and_vector_signals():
    waveform = parse_vcd(SAMPLE.encode(), max_signals=10, max_changes=100)
    assert waveform.timescale == "1ns"
    assert waveform.end_time == 10
    assert waveform.truncated is False
    clk, data = waveform.signals
    assert (clk.name, clk.scope, clk.width) == ("clk", "tb", 1)
    assert clk.changes == [(0, "0"), (5, "1"), (10, "0")]
    assert data.changes == [(0, "00000000"), (5, "00001010")]


def test_change_cap_truncates():
    waveform = parse_vcd(SAMPLE.encode(), max_signals=10, max_changes=3)
    assert waveform.truncated is True
    assert sum(len(signal.changes) for signal in waveform.signals) == 3


def test_signal_cap_truncates():
    waveform = parse_vcd(SAMPLE.encode(), max_signals=1, max_changes=100)
    assert len(waveform.signals) == 1
    assert waveform.truncated is True


def test_malformed_vcd_raises():
    with pytest.raises(InvalidWaveform):
        parse_vcd(b"$scope module tb $end\n0!", max_signals=10, max_changes=100)
```

- [ ] **Step 2: Run and confirm failure**

Run: `cd api && uv run pytest tests/test_hdl_waveform.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement the parser**

Tokenize line by line. Track the scope stack, `$timescale`, `$var` declarations, and `#<time>` markers. Parse scalar tokens (`0!`, `1!`, `x!`, `z!`) and vector tokens (`b1010 #`), padding vectors to the declared width. Ignore `$comment`, `$date`, `$version`, `real`, and unknown value types. Raise `InvalidWaveform` when `$enddefinitions` is absent, a change references an undeclared identifier, or a change appears before the first `#time`. Stop at `max_signals` and `max_changes`, setting `truncated`; never allocate beyond the caps.

- [ ] **Step 4: Run the tests**

Run: `cd api && uv run pytest tests/test_hdl_waveform.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/services/hdl_service/apps/waveform.py api/services/hdl_service/apps/errors.py api/tests/test_hdl_waveform.py
git commit -m "feat(hdl): add bounded VCD parser"
```

---

### Task 7: Jobs — persistence, queue port, use cases, and HTTP API

**Files:**
- Modify: `api/pyproject.toml` (`uv add arq`)
- Create: `api/services/hdl_service/apps/jobs.py`
- Create: `api/services/hdl_service/infras/queue.py`
- Modify: `api/services/hdl_service/apps/{errors,ports}.py`
- Modify: `api/services/hdl_service/infras/repository.py`
- Modify: `api/services/hdl_service/interfaces/http/{dependencies,schemas,router}.py`
- Modify: `api/services/hdl_service/bootstrap.py`
- Modify: `api/main.py`
- Modify: `api/tests/hdl_fakes.py`
- Test: `api/tests/test_hdl_jobs_api.py`

**Interfaces:**
- Consumes: revisions from Task 5, waveform parser from Task 6, `JobQueue` port from Task 3.
- Produces: `HdlRepository` adds
  `add_job(job_id: UUID, workspace_id: UUID, revision_id: UUID, job_type: JobType, tool_name: str, top_module: str | None, created_by_user_id: UUID) -> Job`,
  `list_jobs(workspace_id: UUID, job_type: JobType | None, status: JobStatus | None, revision_id: UUID | None) -> list[Job]`,
  `get_job(job_id: UUID) -> JobDetail | None`,
  `claim_job(job_id: UUID) -> Job | None`,
  `finish_job(job_id: UUID, status: JobStatus, tool_name: str, tool_version: str | None, command: str | None, exit_code: int | None, error_message: str | None) -> bool`,
  `cancel_queued_job(job_id: UUID) -> Job | None`,
  `mark_stale_jobs_failed(cutoff: datetime) -> int`,
  `add_artifact(artifact_id: UUID, job_id: UUID, kind: ArtifactKind, filename: str, content_type: str, size_bytes: int, sha256: str, object_key: str) -> JobArtifact`,
  `get_artifact(artifact_id: UUID) -> JobArtifact | None`,
  `list_artifacts(job_id: UUID) -> list[JobArtifact]`;
  use cases `create_job`, `list_jobs`, `get_job`, `cancel_job`; `ArqJobQueue`,
  `get_job_queue()`, `close_job_queue()`; job and artifact endpoints.

- [ ] **Step 1: Write the failing job tests**

```python
# api/tests/test_hdl_jobs_api.py
def test_create_compile_job_enqueues(client, repository, queue):
    workspace_id, revision_id = create_workspace_with_revision(client)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        json={"job_type": "COMPILE", "revision_id": revision_id},
        headers=auth_headers(),
    )
    assert response.status_code == 201
    assert response.json()["status"] == "QUEUED"
    assert queue.enqueued == [response.json()["id"]]


def test_synthesis_requires_top_module(client):
    workspace_id, revision_id = create_workspace_with_revision(client, top_module=None)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        json={"job_type": "SYNTHESIZE", "revision_id": revision_id},
        headers=auth_headers(),
    )
    assert response.status_code == 422


def test_rejects_revision_from_other_workspace(client):
    first, _ = create_workspace_with_revision(client, name="first")
    second, _ = create_workspace_with_revision(client, name="second")
    second_revision = repository.list_revisions(second)[0].id
    response = client.post(
        f"/api/v1/workspaces/{first}/jobs",
        json={"job_type": "COMPILE", "revision_id": str(second_revision)},
        headers=auth_headers(),
    )
    assert response.status_code == 404


def test_cancel_queued_job(client, repository):
    workspace_id, revision_id = create_workspace_with_revision(client)
    headers = auth_headers()
    job = client.post(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        json={"job_type": "COMPILE", "revision_id": revision_id},
        headers=headers,
    ).json()
    cancelled = client.post(f"/api/v1/jobs/{job['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"


def test_cancel_terminal_job_conflicts(client, repository):
    workspace_id, revision_id = create_workspace_with_revision(client)
    headers = auth_headers()
    job = client.post(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        json={"job_type": "COMPILE", "revision_id": revision_id},
        headers=headers,
    ).json()
    repository.seed_job_status(job["id"], "SUCCEEDED")
    assert client.post(
        f"/api/v1/jobs/{job['id']}/cancel", headers=headers
    ).status_code == 409


def test_enqueue_failure_marks_job_failed(client, queue):
    queue.fail_enqueue = True
    workspace_id, revision_id = create_workspace_with_revision(client)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        json={"job_type": "COMPILE", "revision_id": revision_id},
        headers=auth_headers(),
    )
    assert response.status_code == 502


def test_waveform_endpoint_rejects_non_vcd(client, repository, storage):
    # Seed a job and a LOG artifact, then call /waveform.
    artifact_id = seed_artifact(repository, storage, kind="LOG", data=b"log")
    response = client.get(
        f"/api/v1/job-artifacts/{artifact_id}/waveform", headers=auth_headers()
    )
    assert response.status_code == 415
```

- [ ] **Step 2: Run and confirm failure**

Run: `cd api && uv run pytest tests/test_hdl_jobs_api.py -v`
Expected: FAIL (404).

- [ ] **Step 3: Implement jobs**

Add `arq` with `cd api && uv add arq`.

Repository methods: insert/select jobs with a join for `revision_sequence`; `claim_job` uses
`UPDATE … SET status='RUNNING', started_at=now() WHERE id=:id AND status='QUEUED' RETURNING …`;
`finish_job` and `cancel_queued_job` use conditional status updates; `mark_stale_jobs_failed`
updates `RUNNING` rows older than the cutoff; artifact inserts follow the existing pattern.

`apps/jobs.py`:
- `create_job` loads the revision scoped to the workspace (`RevisionNotFound` when absent),
  requires at least one `.v`/`.sv` file (`RevisionSourceMissing`), requires a top module for
  `SYNTHESIZE` (`TopModuleRequired`), inserts the row with `tool_name` (`icarus` or `yosys`),
  then calls `queue.enqueue`. On enqueue failure, mark the row `FAILED` with
  `QueueUnavailable` and surface 502.
- `cancel_job` handles `QUEUED` (conditional cancel; 409 if lost), `RUNNING`
  (`queue.abort`; 409 if it returns false), and terminal (409).
- `get_job` and `list_jobs` return read models.

`infras/queue.py` implements `ArqJobQueue` with a lazily created `arq.connections.ArqRedis`
pool. `enqueue` calls `enqueue_job("run_hdl_job", str(job_id), _job_id=str(job_id),
_queue_name=HDL_QUEUE_NAME)` and raises `QueueUnavailable` on `None`. `abort` constructs
`arq.jobs.Job(job_id=str(job_id), redis=pool).abort()` and returns its boolean. Provide
`get_job_queue()` and `close_job_queue()`.

Router: job create/list/get/cancel, artifact download, and artifact waveform. The
waveform endpoint checks `kind == VCD`, checks `size_bytes <= HDL_MAX_WAVEFORM_BYTES`,
reads the blob in a threadpool, and calls `parse_vcd` with the configured caps in a
threadpool.

Add a FastAPI lifespan to `api/main.py` and the HDL bootstrap that awaits
`close_job_queue()` on shutdown.

- [ ] **Step 4: Run the tests**

Run: `cd api && uv run pytest tests/test_hdl_jobs_api.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/pyproject.toml api/uv.lock api/services/hdl_service api/main.py api/tests/hdl_fakes.py api/tests/test_hdl_jobs_api.py
git commit -m "feat(hdl): add job API and Redis queue port"
```

---

### Task 8: Worker job runner — claim, materialize, execute, artifacts

**Files:**
- Create: `api/services/hdl_service/apps/job_runner.py`
- Create: `api/services/hdl_service/infras/eda/__init__.py`
- Create: `api/services/hdl_service/infras/eda/process.py`
- Create: `api/services/hdl_service/infras/eda/toolchain.py`
- Modify: `api/services/hdl_service/apps/{errors,ports}.py`
- Modify: `api/services/hdl_service/settings.py`
- Modify: `api/tests/hdl_fakes.py`
- Test: `api/tests/test_hdl_worker.py`

**Interfaces:**
- Consumes: all repository methods, `HdlStorage`, `Toolchain` types, `JobLimits`.
- Produces: `run_tool(args: list[str], cwd: Path, log_path: Path, limits: JobLimits) -> int`; `run_job(job_id: UUID, repository: HdlRepository, storage: HdlStorage, toolchain: Toolchain, limits: JobLimits) -> None`; `ToolTimeout`; `FakeToolchain`.

- [ ] **Step 1: Write the failing worker tests**

```python
# api/tests/test_hdl_worker.py
import asyncio
from pathlib import Path

import pytest

from services.hdl_service.apps.errors import ToolTimeout
from services.hdl_service.apps.job_runner import run_job
from services.hdl_service.apps.ports import JobLimits, ToolResult
from services.hdl_service.infras.eda.process import run_tool
from tests.hdl_fakes import FakeHdlRepository, FakeHdlStorage, FakeToolchain

LIMITS = JobLimits(
    timeout_seconds=5, cpu_seconds=5, memory_bytes=256 * 1024 * 1024,
    fsize_bytes=1024 * 1024, max_procs=16, max_nofile=64,
)


@pytest.mark.asyncio
async def test_manifest_path_traversal_rejected(tmp_path):
    repository = FakeHdlRepository()
    job = repository.seed_queued_job(manifest_files=[("../../escape.sv", "abc")])
    toolchain = FakeToolchain()
    await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)
    assert repository.jobs[job.id].status.value == "FAILED"
    assert toolchain.specs == []


@pytest.mark.asyncio
async def test_run_job_uploads_log_and_artifacts():
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(result=ToolResult(
        tool_name="icarus", tool_version="12.0", command="iverilog",
        exit_code=0, log="ok\n",
        generated=[],  # or a generated VCD file
    ))
    await run_job(job.id, repository, storage, toolchain, LIMITS)
    assert repository.jobs[job.id].status.value == "SUCCEEDED"
    assert any(item.kind.value == "LOG" for item in repository.artifacts.values())


@pytest.mark.asyncio
async def test_timeout_kills_process_group(tmp_path):
    script = tmp_path / "spawn.sh"
    script.write_text("sleep 30 & echo $! > pid; wait\n")
    log = tmp_path / "log"
    with pytest.raises(ToolTimeout):
        await run_tool(
            ["sh", str(script)], cwd=tmp_path, log_path=log,
            limits=JobLimits(
                timeout_seconds=1, cpu_seconds=5, memory_bytes=256 * 1024 * 1024,
                fsize_bytes=1024 * 1024, max_procs=16, max_nofile=64,
            ),
        )
    pid = int((tmp_path / "pid").read_text())
    with pytest.raises(ProcessLookupError):
        await asyncio.sleep(0.2)
        import os
        os.kill(pid, 0)
```

Add these three tests in the same file:

```python
@pytest.mark.asyncio
async def test_run_job_skips_when_claim_fails():
    repository = FakeHdlRepository()
    job = repository.seed_queued_job()
    repository.seed_job_status(job.id, "RUNNING")
    toolchain = FakeToolchain()
    await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)
    assert toolchain.specs == []


@pytest.mark.asyncio
async def test_cancellation_marks_job_cancelled():
    repository = FakeHdlRepository()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(cancel=True)
    with pytest.raises(asyncio.CancelledError):
        await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)
    assert repository.jobs[job.id].status.value == "CANCELLED"


@pytest.mark.asyncio
async def test_stale_jobs_failed_on_startup():
    repository = FakeHdlRepository()
    job = repository.seed_queued_job()
    repository.seed_job_status(job.id, "RUNNING", started_at=datetime.now(UTC) - timedelta(hours=2))
    await repository.mark_stale_jobs_failed(datetime.now(UTC) - timedelta(hours=1))
    assert repository.jobs[job.id].status.value == "FAILED"
```

`FakeToolchain(cancel=True)` raises `asyncio.CancelledError` from its tool method.
`seed_job_status` accepts an optional `started_at`.

- [ ] **Step 2: Run and confirm failure**

Run: `cd api && uv run pytest tests/test_hdl_worker.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement the runner and process limits**

`ToolTimeout` lives in `apps/errors.py`.

`infras/eda/process.py` uses `asyncio.create_subprocess_exec` with
`start_new_session=True`, stdout/stderr redirected to `log_path`, a scrubbed environment
(`PATH`, `HOME`, `LANG`, `TMPDIR`), and a `preexec_fn` that calls `resource.setrlimit`
for `RLIMIT_CPU`, `RLIMIT_AS`, `RLIMIT_FSIZE`, `RLIMIT_NPROC`, and `RLIMIT_NOFILE`.
`asyncio.wait_for` enforces `limits.timeout_seconds`; on timeout or `CancelledError`,
send `SIGKILL` to `os.getpgid(process.pid)`, await the process, and raise `ToolTimeout`
or re-raise the cancellation.

`apps/job_runner.py`:
1. `claim_job`; return when `None`.
2. Load the revision detail; on missing, finish `FAILED`.
3. `tempfile.mkdtemp(prefix="hdl-job-")`; for every manifest entry, `validate_path`, ensure
   the resolved target is inside the work directory, create directories, and write blobs
   (blob reads and writes run through `run_in_threadpool`).
4. Create `spec.output_dir` and build `ToolSpec` from `.v`/`.sv` sources sorted by path.
5. Choose compiler/simulator/synthesizer by `job.job_type`; for synthesis, run
   `schematic_renderer.render` after a successful netlist. A renderer failure marks the job
   `FAILED` while retaining uploaded artifacts.
6. Upload `result.log` as `LOG` and each generated file; record artifacts. Write
   `"(no output)\n"` when the log is empty and skip zero-byte generated files, because
   `job_artifacts.size_bytes` requires a positive value.
7. `finish_job(SUCCEEDED|FAILED, …)` conditionally.
8. On `ToolTimeout`, finish `FAILED` with `"Timed out after N seconds"`; on
   `CancelledError`, finish `CANCELLED` and re-raise; always remove the work directory in
   `finally`.

`tests/hdl_fakes.py` adds `FakeToolchain` (records specs, returns a configurable
`ToolResult` or raises), `FakeHdlRepository.seed_queued_job` with a manifest, and artifact
helpers.

- [ ] **Step 4: Run the tests**

Run: `cd api && uv run pytest tests/test_hdl_worker.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/services/hdl_service api/tests/hdl_fakes.py api/tests/test_hdl_worker.py
git commit -m "feat(hdl): add worker runner with process limits and cancellation"
```

---

### Task 9: Icarus Verilog adapters

**Files:**
- Create: `api/services/hdl_service/infras/eda/icarus.py`
- Modify: `api/tests/hdl_fakes.py` (if needed)
- Test: `api/tests/test_hdl_adapters.py`

**Interfaces:**
- Consumes: `ToolSpec`, `ToolResult`, `GeneratedFile`, `run_tool`.
- Produces: `IcarusCompiler`, `IcarusSimulator`.

- [ ] **Step 1: Write the failing adapter tests**

```python
# api/tests/test_hdl_adapters.py
import pytest

from services.hdl_service.apps.ports import JobLimits, ToolSpec
from services.hdl_service.infras.eda.icarus import IcarusCompiler, IcarusSimulator

LIMITS = JobLimits(10, 10, 256 * 1024 * 1024, 1024 * 1024, 16, 64)


def fake_tool(tmp_path, name, body):
    path = tmp_path / name
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return path


@pytest.mark.asyncio
async def test_icarus_compile_command(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(bindir, "iverilog", 'echo "Icarus Verilog version 12.0"; exit 0\n')
    monkeypatch.setenv("PATH", f"{bindir}:{tmp_path}")
    (tmp_path / "top.sv").write_text("module top; endmodule")
    result = await IcarusCompiler().compile(
        ToolSpec(tmp_path, ["top.sv"], "top", tmp_path / "build", LIMITS)
    )
    assert result.exit_code == 0
    assert "iverilog -g2012 -o" in result.command
    assert result.tool_name == "icarus"


@pytest.mark.asyncio
async def test_icarus_simulation_discovers_vcd(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(bindir, "iverilog", "exit 0\n")
    fake_tool(bindir, "vvp", 'echo "$time" > wave.vcd; exit 0\n')
    monkeypatch.setenv("PATH", f"{bindir}:{tmp_path}")
    (tmp_path / "top_tb.sv").write_text("module top_tb; endmodule")
    result = await IcarusSimulator().simulate(
        ToolSpec(tmp_path, ["top_tb.sv"], "top_tb", tmp_path / "build", LIMITS)
    )
    assert [item.kind.value for item in result.generated] == ["VCD"]
    assert result.generated[0].path == "wave.vcd"


@pytest.mark.asyncio
async def test_simulation_without_vcd_adds_hint(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(bindir, "iverilog", "exit 0\n")
    fake_tool(bindir, "vvp", "exit 0\n")
    monkeypatch.setenv("PATH", f"{bindir}:{tmp_path}")
    (tmp_path / "top_tb.sv").write_text("module top_tb; endmodule")
    result = await IcarusSimulator().simulate(
        ToolSpec(tmp_path, ["top_tb.sv"], "top_tb", tmp_path / "build", LIMITS)
    )
    assert result.generated == []
    assert "$dumpfile" in result.log
```

- [ ] **Step 2: Run and confirm failure**

Run: `cd api && uv run pytest tests/test_hdl_adapters.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement the adapters**

`IcarusCompiler` builds `["iverilog", "-g2012", "-o", str(output/"compiled.vvp")]`,
optionally `["-s", top]`, then the sources; uses `run_tool`; reads the log file; returns
`ToolResult` whose `tool_version` is the first line of `iverilog -V` output and whose
`command` is `shlex.join(args)`.

`IcarusSimulator` composes an `IcarusCompiler`, compiles, then runs
`["vvp", str(output/"compiled.vvp")]`. It reports every `*.vcd` under the work directory
(sorted, up to 5, each ≤ `limits.fsize_bytes`) as `GeneratedFile(kind=VCD,
path=<relative>, filename=<relative with "/" replaced by "_">, content_type="text/plain")`.
When no VCD exists it appends a note containing `$dumpfile` and `$dumpvars` to the log.

- [ ] **Step 4: Run the tests**

Run: `cd api && uv run pytest tests/test_hdl_adapters.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/services/hdl_service/infras/eda/icarus.py api/tests/test_hdl_adapters.py
git commit -m "feat(hdl): add Icarus compile and simulation adapters"
```

---

### Task 10: Yosys and netlistsvg adapters

**Files:**
- Create: `api/services/hdl_service/infras/eda/yosys.py`
- Create: `api/services/hdl_service/infras/eda/netlistsvg.py`
- Modify: `api/services/hdl_service/infras/eda/toolchain.py`
- Test: `api/tests/test_hdl_adapters.py` (extend)

**Interfaces:**
- Consumes: `run_tool`, `ToolSpec`, `GeneratedFile`.
- Produces: `YosysSynthesizer`, `NetlistsvgRenderer`, `build_toolchain() -> Toolchain`.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_hdl_adapters.py (extend)
from services.hdl_service.infras.eda.netlistsvg import NetlistsvgRenderer
from services.hdl_service.infras.eda.toolchain import build_toolchain
from services.hdl_service.infras.eda.yosys import YosysSynthesizer


@pytest.mark.asyncio
async def test_yosys_synthesis_command_and_netlist(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(bindir, "yosys", 'mkdir -p build; echo "{}" > build/netlist.json; echo "Yosys 0.40"; exit 0\n')
    monkeypatch.setenv("PATH", f"{bindir}:{tmp_path}")
    (tmp_path / "top.sv").write_text("module top; endmodule")
    result = await YosysSynthesizer().synthesize(
        ToolSpec(tmp_path, ["top.sv"], "top", tmp_path / "build", LIMITS)
    )
    assert result.exit_code == 0
    assert "read_verilog -sv" in result.command
    assert "hierarchy -top top" in result.command
    assert [item.kind.value for item in result.generated] == ["NETLIST"]


@pytest.mark.asyncio
async def test_netlistsvg_render(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(bindir, "netlistsvg", 'echo "<svg/>" > build/schematic.svg; exit 0\n')
    monkeypatch.setenv("PATH", f"{bindir}:{tmp_path}")
    (tmp_path / "build").mkdir()
    (tmp_path / "build/netlist.json").write_text("{}")
    result = await NetlistsvgRenderer().render(tmp_path, "build/netlist.json", LIMITS)
    assert result.generated[0].kind.value == "SCHEMATIC"


def test_build_toolchain_wires_adapters():
    toolchain = build_toolchain()
    assert isinstance(toolchain.compiler, IcarusCompiler)
    assert isinstance(toolchain.synthesizer, YosysSynthesizer)
    assert isinstance(toolchain.schematic_renderer, NetlistsvgRenderer)
```

- [ ] **Step 2: Run and confirm failure**

Run: `cd api && uv run pytest tests/test_hdl_adapters.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement Yosys, netlistsvg, and the toolchain factory**

`YosysSynthesizer` runs
`["yosys", "-p", f"read_verilog -sv {' '.join(sources)}; hierarchy -top {top}; synth -top {top}; write_json build/netlist.json"]`
with `top` required. It reports `build/netlist.json` as `NETLIST` (`application/json`).
The version is the first line of `yosys -V`.

`NetlistsvgRenderer.render(workdir, netlist_path, limits)` runs
`["netlistsvg", netlist_path, "-o", "build/schematic.svg"]` and reports the SVG as
`SCHEMATIC` (`image/svg+xml`). Version is `netlistsvg --version` when it exits 0, else
`"unknown"`.

`infras/eda/toolchain.py` implements `build_toolchain() -> Toolchain` using the
`Toolchain` dataclass declared in `apps/ports.py` and returning the four adapters.

- [ ] **Step 4: Run the tests**

Run: `cd api && uv run pytest tests/test_hdl_adapters.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add api/services/hdl_service/infras/eda api/tests/test_hdl_adapters.py
git commit -m "feat(hdl): add Yosys and netlistsvg adapters"
```

---

### Task 11: Worker entry point, Docker image, Compose, and Makefile

**Files:**
- Create: `api/services/hdl_service/worker.py`
- Create: `api/Dockerfile.worker`
- Modify: `docker-compose.yml`
- Modify: `Makefile`
- Create: `api/tests/integration/test_hdl_tools.py`
- Test: `api/tests/test_hdl_worker_settings.py`

**Interfaces:**
- Consumes: `run_job`, `build_toolchain`, `get_job_queue`/pool, repository, storage, settings.
- Produces: `run_hdl_job(ctx, job_id: str)`, `WorkerSettings`, `startup(ctx)`.

- [ ] **Step 1: Write the failing settings test**

```python
# api/tests/test_hdl_worker_settings.py
from services.hdl_service import worker


def test_worker_settings_abort_and_queue():
    assert worker.WorkerSettings.allow_abort_jobs is True
    assert worker.WorkerSettings.retry_jobs is False
    assert worker.WorkerSettings.queue_name == worker.HDL_QUEUE_NAME
    assert worker.WorkerSettings.max_jobs == worker.HDL_WORKER_MAX_JOBS
    assert worker.WorkerSettings.on_startup is worker.startup


def test_worker_registers_one_function():
    functions = worker.WorkerSettings.functions
    assert [item.name for item in functions] == ["run_hdl_job"]
```

- [ ] **Step 2: Run and confirm failure**

Run: `cd api && uv run pytest tests/test_hdl_worker_settings.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement the worker and deployment files**

`worker.py`:
- `run_hdl_job(ctx, job_id: str)` opens a session from `session_factory`, builds
  `SqlAlchemyHdlRepository`, `get_hdl_storage()`, `build_toolchain()`, and `JobLimits` from
  settings, then awaits `run_job(UUID(job_id), …)`.
- `startup(ctx)` marks stale `RUNNING` jobs failed using
  `now - HDL_JOB_STALE_SECONDS` and logs `iverilog -V`, `yosys -V`, and
  `netlistsvg --version` output.
- `WorkerSettings` sets `functions = [func(run_hdl_job, timeout=HDL_JOB_TIMEOUT_SECONDS * 3, max_tries=1)]` (the backstop must exceed two tool invocations plus probes),
  `redis_settings = RedisSettings.from_dsn(REDIS_URL)`, `queue_name = HDL_QUEUE_NAME`,
  `max_jobs = HDL_WORKER_MAX_JOBS`, `allow_abort_jobs = True`, `retry_jobs = False`,
  `on_startup = startup`.

`api/Dockerfile.worker` copies the API Dockerfile, adds
`RUN apt-get update && apt-get install -y --no-install-recommends iverilog yosys nodejs npm ca-certificates && rm -rf /var/lib/apt/lists/*`
and `RUN npm install -g netlistsvg@1.0.2`, creates `appuser`, and ends with
`CMD ["uv", "run", "--no-dev", "python", "-m", "services.hdl_service.worker"]`.

`docker-compose.yml` adds `REDIS_URL: redis://redis:6379` to `api` and a `worker` service
with `build: {context: ./api, dockerfile: Dockerfile.worker}`, the shared `DATABASE_URL`,
`AUTH_SECRET_KEY`, `MINIO_*`, `REDIS_URL`, `HDL_*` overrides if desired, and
`depends_on` Postgres healthy, Redis started, and MinIO started.

`Makefile` adds:

```make
worker:
	cd api && uv run python -m services.hdl_service.worker
```

- [ ] **Step 4: Add the real-tool integration test and run the checks**

Write `api/tests/integration/test_hdl_tools.py`, skipped unless both `RUN_INTEGRATION=1`
and `RUN_EDA=1`, following the skip pattern in `tests/integration/test_rtl_service.py`.
It creates a temp workspace containing a tiny `top.sv` and a testbench with
`$dumpfile`/`$dumpvars`, then asserts:
- `IcarusCompiler().compile(...)` exits 0;
- `IcarusSimulator().simulate(...)` exits 0 and reports at least one `VCD`;
- `YosysSynthesizer().synthesize(...)` exits 0 and reports a `NETLIST`;
- `NetlistsvgRenderer().render(...)` exits 0 and reports a `SCHEMATIC`.

Run: `cd api && uv run pytest tests/test_hdl_worker_settings.py -v`
Expected: PASS.

Run: `docker compose config -q`
Expected: no output, exit 0.

Run: `docker build -f api/Dockerfile.worker -t hdl-worker-test api`
Expected: image builds; `docker run --rm hdl-worker-test iverilog -V` prints a version.

- [ ] **Step 5: Commit**

```bash
git add api/services/hdl_service/worker.py api/Dockerfile.worker docker-compose.yml Makefile api/tests/test_hdl_worker_settings.py
git commit -m "feat(hdl): add worker deployment and toolchain image"
```

---

### Task 12: Frontend types, services, and editor dependency

**Files:**
- Modify: `web/package.json`
- Modify: `web/src/types/index.ts`
- Create: `web/src/services/workspaces.ts`
- Create: `web/src/services/jobs.ts`
- Test: `web` typecheck

**Interfaces:**
- Produces: TypeScript types `Workspace`, `WorkspaceDetail`, `WorkspaceFile`, `WorkspaceFileDetail`, `WorkspaceRevision`, `WorkspaceRevisionFile`, `Job`, `JobDetail`, `JobArtifact`, `Waveform`, `WaveformSignal`, and the input interfaces `CreateWorkspaceInput`, `UpdateWorkspaceInput`, `CreateWorkspaceFileInput`, `UpdateWorkspaceFileInput`, `CreateWorkspaceRevisionInput`, `CreateJobInput`. Names must not collide with the existing RTL `Revision`/`RevisionDetail`/`CreateRevisionInput` types.

- [ ] **Step 1: Add the editor dependency**

Run: `cd web && npm install codemirror @codemirror/state @codemirror/view @codemirror/language @codemirror/commands @codemirror/legacy-modes`
Expected: `package.json` and `package-lock.json` updated.

- [ ] **Step 2: Add the types and services**

In `types/index.ts`, mirror the API shapes with snake_case fields:
`Workspace`, `WorkspaceDetail`, `WorkspaceFileKind`, `WorkspaceFileLanguage`, `WorkspaceFile`, `WorkspaceFileDetail`, `WorkspaceRevisionFile`, `WorkspaceRevision`, `JobType`, `JobStatus`, `Job`, `JobDetail`, `JobArtifact`, `ArtifactKind`, `WaveformSignal`, `Waveform`, and the create/update inputs named in the Interfaces block. Do not reuse the existing RTL `Revision`/`RevisionDetail`/`CreateRevisionInput` names.

`services/workspaces.ts` exports:
`listWorkspaces`, `createWorkspace`, `getWorkspace`, `updateWorkspace`, `listFiles`, `getFile`, `createFile`, `updateFile`, `deleteFile`, `listRevisions`, `createRevision`, `getRevision`, `downloadRevisionZip`, `downloadWorkspaceZip`.

`services/jobs.ts` exports:
`listJobs`, `createJob`, `getJob`, `cancelJob`, `downloadArtifact`, `getWaveform`.

Use `request<T>` and `requestBlob` from `http.ts`; no inline `fetch`.

- [ ] **Step 3: Verify types**

Run: `cd web && npm run lint`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add web/package.json web/package-lock.json web/src/types/index.ts web/src/services/workspaces.ts web/src/services/jobs.ts
git commit -m "feat(web): add HDL workspace types and API services"
```

---

### Task 13: Project workspaces section and workspace page shell

**Files:**
- Create: `web/src/components/FileTree.tsx`
- Create: `web/src/pages/WorkspacePage.tsx`
- Modify: `web/src/pages/ProjectDetailPage.tsx`
- Modify: `web/src/App.tsx`
- Modify: `web/src/index.css`
- Test: typecheck and build

**Interfaces:**
- Consumes: workspace services and types from Task 12.
- Produces: `FileTree({ files, selectedId, onSelect, onCreate, onDelete })`; the `/workspaces/:workspaceId` route; workspace list/create UI on the project page.

- [ ] **Step 1: Add the project section**

In `ProjectDetailPage`, fetch `listWorkspaces(projectId)` in the existing aggregate fetch
and render an "HDL Workspaces" panel: cards linking to `/workspaces/:id`, an inline create
form (name, description), and the standard loading/error/empty branches.

- [ ] **Step 2: Build the workspace page shell**

`WorkspacePage` fetches `getWorkspace` and `listFiles` in parallel. It renders:
- breadcrumbs (Projects → project → workspace),
- `PageHeader` with Create revision and Download ZIP actions,
- a settings form for name, description, `top_module`, `simulation_top_module`,
- `FileTree` on the left and a file metadata panel on the right,
- a create-file/create-folder form and delete controls,
- tabs for Revisions and Jobs backed by `?tab=`.

`FileTree` builds a sorted tree from paths, renders directories before files, marks the
selected file with `aria-current="true"`, and exposes create/delete callbacks.

- [ ] **Step 3: Add the route and styles**

Add `<Route path="/workspaces/:workspaceId" element={<WorkspacePage />} />` inside the
`RequireAuth`/`AppShell` nesting in `App.tsx`.

Append a `/* HDL workspace */` section to `index.css` with a two-column
`workspace-layout`, `file-tree` list styles, and responsive collapse at 900px, reusing the
existing tokens and classes.

- [ ] **Step 4: Verify**

Run: `cd web && npm run lint && npm run build`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add web/src/components/FileTree.tsx web/src/pages/WorkspacePage.tsx web/src/pages/ProjectDetailPage.tsx web/src/App.tsx web/src/index.css
git commit -m "feat(web): add project workspaces and workspace page shell"
```

---

### Task 14: CodeMirror editor, file editing, and conflict handling

**Files:**
- Create: `web/src/components/CodeEditor.tsx`
- Modify: `web/src/pages/WorkspacePage.tsx`
- Modify: `web/src/index.css`
- Test: typecheck and build

**Interfaces:**
- Consumes: `getFile`, `updateFile`, `createFile` from Task 12.
- Produces: `CodeEditor({ value, language, readOnly, onChange })`.

- [ ] **Step 1: Implement `CodeEditor`**

Initialize `EditorState`/`EditorView` once per file with `basicSetup`, the legacy Verilog
`StreamLanguage`, a light theme matching the app tokens, and an `updateListener` that calls
`onChange` on document changes. When `value` changes externally and the editor is not
focused, replace the document. Set `EditorView.editable.of(!readOnly)`.

- [ ] **Step 2: Wire saving into `WorkspacePage`**

When a file is selected, fetch `getFile` and render `CodeEditor` with its content. Track
`dirty`, `saving`, and the loaded `version`. The Save button calls
`updateFile(workspaceId, fileId, { content, expected_version: version })`; on success,
update the local file list/detail. On `ApiError` 409, show a warning banner ("This file
changed elsewhere. Reload to see the latest version.") and a Reload button. Disable Save
while saving or when not dirty.

- [ ] **Step 3: Add styles**

Add editor container, toolbar, and dirty-indicator styles to the HDL section of
`index.css`.

- [ ] **Step 4: Verify**

Run: `cd web && npm run lint && npm run build`
Expected: PASS.

Manual check: `make run`, open a workspace, edit a file, save, reload, and confirm content
persists; edit in two tabs and confirm the stale save shows the 409 banner.

- [ ] **Step 5: Commit**

```bash
git add web/src/components/CodeEditor.tsx web/src/pages/WorkspacePage.tsx web/src/index.css
git commit -m "feat(web): add CodeMirror editing and conflict handling"
```

---

### Task 15: Revision page and job creation

**Files:**
- Create: `web/src/pages/RevisionPage.tsx`
- Modify: `web/src/App.tsx`
- Modify: `web/src/index.css`
- Test: typecheck and build

**Interfaces:**
- Consumes: `getRevision`, `downloadRevisionZip`, `createJob`, `listJobs`.
- Produces: `/workspaces/:workspaceId/revisions/:revisionId` route.

- [ ] **Step 1: Implement `RevisionPage`**

Fetch the revision and its jobs in parallel. Render metadata, the manifest table (path,
kind, language, size, SHA-256), a Download ZIP button, and Compile / Simulate / Synthesize
buttons. Synthesize is disabled with an explanatory note when `top_module` is null. A
button calls `createJob`, then navigates to `/jobs/:id`.

- [ ] **Step 2: Add the route and styles**

Add the nested route in `App.tsx` and a manifest-table CSS section.

- [ ] **Step 3: Verify**

Run: `cd web && npm run lint && npm run build`
Expected: PASS.

Manual check: create a revision, open it, download the ZIP, and start a compile job.

- [ ] **Step 4: Commit**

```bash
git add web/src/pages/RevisionPage.tsx web/src/App.tsx web/src/index.css
git commit -m "feat(web): add revision page and job actions"
```

---

### Task 16: Job page, artifacts, and schematic

**Files:**
- Create: `web/src/components/ArtifactTable.tsx`
- Create: `web/src/components/SchematicView.tsx`
- Create: `web/src/pages/JobPage.tsx`
- Modify: `web/src/components/StatusBadge.tsx`
- Modify: `web/src/App.tsx`
- Modify: `web/src/index.css`
- Test: typecheck and build

**Interfaces:**
- Consumes: `getJob`, `cancelJob`, `downloadArtifact`, `listJobs`.
- Produces: `/jobs/:jobId` route; `ArtifactTable`; `SchematicView`.

- [ ] **Step 1: Implement `JobPage`**

Fetch the job and its workspace. Poll every 2 seconds while the status is `QUEUED` or
`RUNNING` using a `useEffect` interval that calls `reload()`. Render status, type, tool,
version, command in a `<pre>`, exit code, timestamps, and a Cancel button for
non-terminal jobs. On `ApiError` 409, show a conflict banner and reload.

`ArtifactTable` lists artifacts with kind, filename, size, and a Download button.
`SchematicView` fetches an SVG artifact as a blob, creates an object URL, and renders it
in an `<img>` with a download link; revoke the URL on unmount.

- [ ] **Step 2: Extend `StatusBadge`**

Add job statuses to the union, `LABELS`, and `status-badge--<lowercase>` classes. Add the
corresponding CSS colors.

- [ ] **Step 3: Add the route and log panel**

Add `/jobs/:jobId` to `App.tsx`. Fetch the `LOG` artifact as a blob and render its text in
a scrollable `<pre>` panel; show an empty state when no log exists. Render
`SchematicView` when a `SCHEMATIC` artifact exists.

- [ ] **Step 4: Verify**

Run: `cd web && npm run lint && npm run build`
Expected: PASS.

Manual check: run compile, simulate, and synthesize jobs; observe polling, logs,
downloads, and the SVG schematic.

- [ ] **Step 5: Commit**

```bash
git add web/src/pages/JobPage.tsx web/src/components/ArtifactTable.tsx web/src/components/SchematicView.tsx web/src/components/StatusBadge.tsx web/src/App.tsx web/src/index.css
git commit -m "feat(web): add job page, logs, artifacts, and schematic"
```

---

### Task 17: Waveform viewer

**Files:**
- Create: `web/src/components/WaveformViewer.tsx`
- Modify: `web/src/pages/JobPage.tsx`
- Modify: `web/src/index.css`
- Test: typecheck and build

**Interfaces:**
- Consumes: `getWaveform`, `Waveform`.
- Produces: `WaveformViewer({ waveform })`.

- [ ] **Step 1: Implement `WaveformViewer`**

Render one row per signal grouped by scope. Scalar signals draw high/low traces; vectors
draw value rectangles with a binary/hex readout. Draw a shared time axis. Implement wheel
zoom (clamped) and drag pan by transforming the x-scale. Add a cursor that reports the
time and each signal's value at that time. Show a truncation note with a VCD download
link when `waveform.truncated` is true. Use SVG so text remains accessible.

- [ ] **Step 2: Wire it into `JobPage`**

For each `VCD` artifact, add a "View waveform" action that calls `getWaveform` and renders
`WaveformViewer` below the log. Keep the artifact download available.

- [ ] **Step 3: Add styles**

Add waveform panel, signal labels, axis, and cursor styles to the HDL section of
`index.css`.

- [ ] **Step 4: Verify**

Run: `cd web && npm run lint && npm run build`
Expected: PASS.

Manual check: run a testbench with `$dumpfile("wave.vcd"); $dumpvars;`, open the job,
view the waveform, zoom, pan, and read values at the cursor.

- [ ] **Step 5: Commit**

```bash
git add web/src/components/WaveformViewer.tsx web/src/pages/JobPage.tsx web/src/index.css
git commit -m "feat(web): add in-browser waveform viewer"
```

---

### Task 18: Documentation and full verification

**Files:**
- Modify: `README.md`
- Modify: `Makefile` (only if a target is still missing)
- Test: full suite and build

**Interfaces:**
- Consumes: everything above.
- Produces: user-facing documentation and a verified branch.

- [ ] **Step 1: Update `README.md`**

Add:
- the HDL endpoints to the API table,
- `services/hdl_service/` and `migrations/hdl_service/` to the structure tree,
- the `worker` container and `make worker`,
- all `HDL_*` and `REDIS_URL` settings,
- `make migrate-up SERVICE=hdl_service`,
- job lifecycle, revision semantics, waveform limits, and the worker isolation limitation,
- the new `npm` editor dependencies in the frontend notes.

- [ ] **Step 2: Run the backend suite**

Run: `cd api && uv run pytest -v`
Expected: PASS (integration tests skipped unless enabled).

Run: `cd api && uv run ruff check .`
Expected: no findings.

- [ ] **Step 3: Run the frontend checks**

Run: `cd web && npm run lint && npm run build`
Expected: PASS.

- [ ] **Step 4: Validate Compose and images**

Run: `docker compose config -q`
Expected: exit 0.

Run: `docker build -f api/Dockerfile.worker -t hdl-worker-test api`
Expected: success.

Run: `docker run --rm hdl-worker-test sh -lc 'iverilog -V | head -1; yosys -V | head -1; npm ls -g netlistsvg --depth=0'`
Expected: one Icarus version line, one Yosys version line, and `netlistsvg@1.0.2`.

- [ ] **Step 5: Run the integration suite when services are available**

Run: `cd api && RUN_INTEGRATION=1 uv run pytest tests/integration/test_hdl_service.py -v`
Expected: PASS (migrations, constraints, snapshot concurrency, MinIO round-trip).

Run: `cd api && RUN_INTEGRATION=1 RUN_EDA=1 uv run pytest tests/integration/test_hdl_tools.py -v`
Expected: PASS (compile, simulate with VCD, synthesize with SVG) when the host or worker
image provides the tools.

- [ ] **Step 6: Manual walkthrough**

Run `make up` (or `make run` plus `make worker`), then:
1. Create a project and an HDL workspace.
2. Add `rtl/top.sv` and `tb/top_tb.sv`; set `top_module=top` and
   `simulation_top_module=top_tb`.
3. Save, create a revision, and download the ZIP.
4. Run compile, simulate, and synthesize; inspect the logs.
5. View the waveform and schematic.
6. Open the same file in two tabs and verify the stale save shows the 409 banner.

- [ ] **Step 7: Commit**

```bash
git add README.md Makefile
git commit -m "docs: document the HDL design workspace"
```

---

## Self-Review

**Spec coverage:**

| Spec section | Task |
|---|---|
| 4 Architecture, 4.1 boundaries, 4.3 JWT | 1, 3, 11 |
| 5.1 workspaces | 1, 3 |
| 5.2 files | 1, 4 |
| 5.3 revisions | 1, 5 |
| 5.4 jobs | 1, 7 |
| 5.5 job artifacts | 1, 8 |
| 5.6 migrations | 1 |
| 6.1 paths | 2 |
| 6.2 limits | 1, 4 |
| 6.3 concurrency | 4 |
| 6.4 revisions and project.yaml | 5 |
| 6.5 job state machine and cancellation | 7, 8 |
| 6.6 authorization | 3–8 |
| 7.1 workspaces API | 3 |
| 7.2 files API | 4 |
| 7.3 revisions and export API | 5 |
| 7.4 jobs and artifacts API | 7 |
| 7.5 waveform JSON | 6, 7 |
| 8.1 MinIO layout | 4, 5, 8 |
| 8.2 settings | 1, 11 |
| 8.3 toolchain ports | 3, 8 |
| 8.4 adapters | 9, 10 |
| 8.5 execution | 8 |
| 8.6 worker deployment | 11 |
| 9.1 routes | 13, 15, 16 |
| 9.2 data layer | 12 |
| 9.3 pages/components | 13–16 |
| 9.4 waveform viewer | 17 |
| 9.5 editor | 12, 14 |
| 10.1 unit/HTTP tests | 2–8, 11 |
| 10.2 integration tests | 1, 3–5, 11, 18 |
| 10.3 frontend checks | 12–18 |
| 11 configuration/infrastructure | 11, 18 |
| 12 build sequence | Tasks 1–18 |
| 13 risks | Documented in README; worker isolation in Task 11 |

**Type consistency:** `HdlRepository` method names, `FileRecord`/`FileDetail`, `JobLimits`
field order, `ToolSpec(workdir, sources, top_module, output_dir, limits)`, and
`run_tool(args, cwd, log_path, limits)` are used consistently in Tasks 3–10. The frontend
types mirror the API snake_case fields.

**Review Focus tests:** all five are pinned to named tests in Tasks 4, 5, 6, and 8.

**Open decisions left to the implementer:** the exact CodeMirror theme values, waveform
SVG geometry, and CSS spacing — all cosmetic and constrained by existing tokens.
