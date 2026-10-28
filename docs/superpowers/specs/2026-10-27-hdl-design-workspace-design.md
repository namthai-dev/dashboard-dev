# HDL Design Workspace — Design

- **Issue:** #11 — Feature Spec: HDL Design Workspace
- **Date:** 2026-10-27
- **Status:** Approved design, pending implementation plan

## 1. Purpose

Add a browser-based HDL workspace to the ASIC Design Flow Dashboard. Users create a
workspace inside a dashboard project, author Verilog/SystemVerilog sources and
testbenches in a hierarchical file tree, snapshot the workspace as an immutable
revision, compile and simulate it with Icarus Verilog, synthesize it with Yosys, and
inspect logs, waveforms, and schematics. Every job runs in a background worker against
a named revision so results stay reproducible and traceable.

This is the first EDA-execution feature in the product. It establishes the job model,
the pluggable tool-adapter boundary, and the worker deployment that later stages reuse.

## 2. Scope

### In scope

- Workspaces under an existing dashboard project, multiple per project.
- Hierarchical file tree with directories and text source files.
- A CodeMirror 6 editor with Verilog/SystemVerilog highlighting.
- Mutable working copy with optimistic concurrency per file.
- Explicit immutable revisions and a generated `project.yaml` manifest.
- MinIO-backed content storage and complete ZIP export.
- Asynchronous compile, simulation, and synthesis jobs on a Redis queue.
- Pluggable compiler, simulator, synthesizer, and schematic-renderer adapters.
- Tool logs, exit codes, versions, commands, and output artifacts.
- Simulation waveform viewing in the browser and VCD download.
- SVG schematic viewing from the Yosys netlist.
- Backend unit, HTTP, worker, and integration tests; frontend typecheck, production
  build, and a manual walkthrough.
- Compose worker service, README updates, and migrations.

### Out of scope

- Editing binary files, notebooks, or non-allowlisted extensions.
- File-level version history, diffs, or restore.
- Directory rename/move (files may be renamed; directories may not).
- Workspace deletion or archival.
- RBAC, teams, or per-workspace membership. Any authenticated user may read and write.
- Real-time log streaming while a job runs; the UI polls status and fetches the log
  after completion.
- Per-job containers or network namespaces. The worker container is the isolation
  boundary; each job is a limited subprocess inside it.
- EDA tool installation in the development host; tools live in the worker image.
- Schematic editing, waveform measurement cursors beyond a readout, or GTKWave
  embedding.
- Cross-service synchronous calls to `project_service`; `project_id` remains opaque.

## 3. Decisions

| Decision | Choice |
|---|---|
| Delivery | One branch/PR implementing all four phases in order |
| Service ownership | New `hdl_service`, PostgreSQL schema `hdl` |
| Workspace-to-project | Opaque `project_id`; multiple workspaces per project |
| Visibility | Any authenticated user may read and write |
| File editing | CodeMirror 6 with the `@codemirror/legacy-modes` Verilog mode (IEEE 1800-2012 keywords) |
| Revision semantics | Explicit snapshots; jobs run against a revision |
| Working copy | Mutable; each file has a `version` for optimistic concurrency |
| Content storage | Content-addressed blobs in MinIO; metadata in PostgreSQL |
| Manifest | JSONB in PostgreSQL plus generated `project.yaml` in MinIO |
| Export | ZIP built on demand from metadata + blobs |
| Queue | Redis + `arq`; one background worker process |
| Isolation | Dedicated worker container; non-root subprocesses with rlimits and timeout |
| Adapter boundary | Four narrow ports composed into an injected `Toolchain` |
| Compile/simulate | Icarus Verilog (`iverilog -g2012`, `vvp`) |
| Synthesis | Yosys (`read_verilog -sv`, `hierarchy`, `synth`, `write_json`) |
| Schematic | `netlistsvg` renders Yosys JSON to SVG |
| Waveforms | Server-side VCD parser + built-in browser viewer; VCD downloadable |
| Job statuses | `QUEUED`, `RUNNING`, `SUCCEEDED`, `FAILED`, `CANCELLED` |
| Frontend styling | Existing plain CSS and BEM-ish classes; no shadcn/Tailwind |

## 4. Architecture

```text
Browser
  └── React app (guarded routes, app shell)
        ├── /api/v1/projects/*          → project_service   (schema project)
        ├── /api/v1/workspaces/*        → hdl_service       (schema hdl → MinIO)
        ├── /api/v1/jobs/*              → hdl_service       (schema hdl)
        └── /api/v1/job-artifacts/*     → hdl_service       (schema hdl → MinIO)

API process (api/main.py)
  └── hdl_service HTTP router
        └── enqueue job id ──► Redis (arq) ──► worker process
                                                  ├── claim job, read revision
                                                  ├── materialize snapshot (MinIO)
                                                  ├── run toolchain (subprocess)
                                                  └── upload artifacts, finalize job
```

The API and the worker are separate processes built from the same image family. Both
use `hdl_service` settings, database engine, repository, and MinIO adapter. They share
PostgreSQL and MinIO; the worker additionally consumes Redis.

### 4.1 Service boundaries

- `hdl_service` owns `hdl.workspaces`, `hdl.files`, `hdl.workspace_revisions`,
  `hdl.jobs`, and `hdl.job_artifacts`.
- `project_id` in `hdl.workspaces` is an opaque UUID with an index and no foreign key.
  The browser validates it through `project_service` before creating a workspace.
- `revision_id` in `hdl.jobs` is a real FK inside the `hdl` schema.
- No service reads another service's tables, imports another service's internals, or
  makes synchronous cross-service calls.

### 4.2 Consequences and accepted limitations

- `hdl_service` cannot reject an unknown `project_id`; an unknown project simply has no
  workspaces. The UI validates the project first.
- Workspace names are unique within a project, not globally.
- Project deletion, if added later, does not cascade into `hdl`.
- Any authenticated user can modify any workspace. There is no ownership check.
- The worker is the only component that executes EDA tools.

### 4.3 JWT verification

`hdl_service` copies the existing per-service contract rather than sharing code:

- Algorithm `HS256`.
- Secret from `AUTH_SECRET_KEY`, default
  `dev-only-change-me-please-use-a-secure-key`.
- `sub` contains a user UUID string.
- `exp` is required; PyJWT validates it.
- Decode with `options={"require": ["exp", "sub"]}`.
- Catch `jwt.InvalidTokenError`, `KeyError`, and `ValueError`; return 401.

Add a contract test that mints a token with `auth_service.security.create_access_token`
and verifies it through the HDL dependency.

## 5. Data model

All IDs are application-generated UUID4. Timestamps are timezone-aware UTC. Enum-like
columns are `varchar` with `CHECK` constraints; Python `StrEnum` is the source of truth.
The schema is created by the first migration with `CREATE SCHEMA IF NOT EXISTS hdl`.

### 5.1 `hdl.workspaces`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `project_id` | uuid | NOT NULL, indexed; opaque reference |
| `name` | varchar(200) | NOT NULL |
| `description` | text | NULL |
| `top_module` | varchar(200) | NULL |
| `simulation_top_module` | varchar(200) | NULL |
| `created_by_user_id` | uuid | NOT NULL |
| `created_at` | timestamptz | NOT NULL, server default `now()` |
| `updated_at` | timestamptz | NOT NULL, server default `now()` |

Constraints: unique `(project_id, name)`; index `(project_id, created_at DESC)`.

`top_module` and `simulation_top_module` are HDL identifiers, validated by the API, not
checked against file contents. A missing synthesis top module is rejected when a
synthesis job is created.

### 5.2 `hdl.files`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `workspace_id` | uuid | NOT NULL, FK `hdl.workspaces(id)` `ON DELETE CASCADE` |
| `path` | varchar(512) | NOT NULL |
| `kind` | varchar(8) | NOT NULL, check `IN ('FILE', 'DIR')` |
| `language` | varchar(16) | NULL, check `IN ('VERILOG', 'SYSTEMVERILOG', 'SDC', 'TCL', 'YOSYS', 'MARKDOWN', 'PLAIN')` |
| `content_sha256` | varchar(64) | NULL; check `length(content_sha256) = 64` when not null |
| `size_bytes` | bigint | NOT NULL, default 0, check `>= 0` |
| `version` | integer | NOT NULL, default 1, check `>= 1` |
| `updated_by_user_id` | uuid | NOT NULL |
| `created_at` | timestamptz | NOT NULL, server default `now()` |
| `updated_at` | timestamptz | NOT NULL, server default `now()` |

Constraints: unique `(workspace_id, path)`; check `(kind = 'DIR') = (content_sha256 IS NULL)`;
check `(kind = 'DIR') = (size_bytes = 0)`; check `(kind = 'FILE') = (language IS NOT NULL)`.
Index `(workspace_id, path)`.

Directories are explicit rows so empty directories survive export. Parent directories
are created automatically when a file is created.

### 5.3 `hdl.workspace_revisions`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `workspace_id` | uuid | NOT NULL, FK `hdl.workspaces(id)` `ON DELETE CASCADE` |
| `sequence` | integer | NOT NULL, check `> 0` |
| `message` | varchar(4000) | NULL |
| `manifest` | jsonb | NOT NULL |
| `top_module` | varchar(200) | NULL |
| `simulation_top_module` | varchar(200) | NULL |
| `created_by_user_id` | uuid | NOT NULL |
| `created_at` | timestamptz | NOT NULL, server default `now()` |

Constraints: unique `(workspace_id, sequence)`; index `(workspace_id, created_at DESC)`.

Manifest shape:

```json
{
  "files": [
    {"path": "rtl", "kind": "DIR", "language": null, "size_bytes": 0, "sha256": null},
    {"path": "rtl/top.sv", "kind": "FILE", "language": "SYSTEMVERILOG",
     "size_bytes": 412, "sha256": "…"}
  ],
  "top_module": "top",
  "simulation_top_module": "top_tb"
}
```

### 5.4 `hdl.jobs`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `workspace_id` | uuid | NOT NULL, FK `hdl.workspaces(id)` `ON DELETE CASCADE` |
| `revision_id` | uuid | NOT NULL, FK `hdl.workspace_revisions(id)` `ON DELETE CASCADE` |
| `job_type` | varchar(16) | NOT NULL, check `IN ('COMPILE', 'SIMULATE', 'SYNTHESIZE')` |
| `status` | varchar(16) | NOT NULL, default `QUEUED`, check `IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')` |
| `tool_name` | varchar(50) | NOT NULL |
| `tool_version` | varchar(200) | NULL |
| `command` | text | NULL |
| `top_module` | varchar(200) | NULL |
| `exit_code` | integer | NULL |
| `error_message` | text | NULL |
| `created_by_user_id` | uuid | NOT NULL |
| `created_at` | timestamptz | NOT NULL, server default `now()` |
| `started_at` | timestamptz | NULL |
| `finished_at` | timestamptz | NULL |

Timestamps are informational; the status column is the source of truth. Indexes:
`(workspace_id, created_at DESC)`, `(revision_id)`, `(status)`.

`tool_name` is `icarus` for `COMPILE` and `SIMULATE`, `yosys` for `SYNTHESIZE`.

### 5.5 `hdl.job_artifacts`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `job_id` | uuid | NOT NULL, FK `hdl.jobs(id)` `ON DELETE CASCADE` |
| `kind` | varchar(16) | NOT NULL, check `IN ('LOG', 'VCD', 'NETLIST', 'SCHEMATIC')` |
| `filename` | varchar(255) | NOT NULL |
| `content_type` | varchar(255) | NOT NULL |
| `size_bytes` | bigint | NOT NULL, check `> 0` |
| `sha256` | varchar(64) | NOT NULL, check `length(sha256) = 64` |
| `object_key` | varchar(512) | NOT NULL, unique |
| `created_at` | timestamptz | NOT NULL, server default `now()` |

Index `(job_id, kind)`.

### 5.6 Migrations

- `api/migrations/hdl_service/alembic.ini` with
  `version_table = alembic_version_hdl_service`.
- `api/migrations/hdl_service/env.py` imports `services.hdl_service.infras.models.Base`,
  honors `DATABASE_URL`, and uses `include_schemas=True` with an `include_name` filter
  limited to `hdl` and `public`.
- `api/migrations/hdl_service/versions/0001_create_hdl_schema.py` creates the schema,
  tables, constraints, and indexes. Downgrade drops tables in reverse dependency order
  and then `DROP SCHEMA IF EXISTS hdl`.

## 6. Domain rules

### 6.1 Paths

Canonical workspace paths are relative, `/`-separated, and case-sensitive.

- Length 1–512 characters; at most 10 segments; each segment 1–100 characters.
- Segments match `^[A-Za-z0-9._-]+$`.
- No segment equal to `.` or `..`; no leading or trailing `/`; no `//`; no `\` or NUL.
- A directory must not share a prefix path with a file (a file's parent chain must
  consist of directories only).
- `project.yaml` at the workspace root is reserved and rejected.
- File extensions map to languages:
  - `.v` → `VERILOG`
  - `.sv`, `.svh` → `SYSTEMVERILOG`
  - `.vh` → `VERILOG`
  - `.sdc` → `SDC`
  - `.tcl` → `TCL`
  - `.ys` → `YOSYS`
  - `.md` → `MARKDOWN`
  - `.f` → `PLAIN`
- Other extensions are rejected with 422.
- Directory paths have no extension restriction.

### 6.2 Limits

Read from settings and enforced by the API and worker:

- `HDL_MAX_SOURCE_BYTES` (1 MiB) per file.
- `HDL_MAX_WORKSPACE_BYTES` (10 MiB) summed over file content.
- `HDL_MAX_FILES` (1000) file rows per workspace.
- `HDL_MAX_PATH_LENGTH` (512).

Creation and update reject oversized content with 413. Snapshot rejects a workspace
that exceeds the workspace cap with 409.

### 6.3 Working copy and concurrency

- Creating a file stores its content as a blob and sets `version = 1`.
- `PATCH` requires `expected_version`. A mismatch returns 409 and the client must
  reload. On success the server increments `version`.
- A content update writes the new blob first, then the row. A failed row update may
  leave an unreferenced blob; content-addressed blobs are harmless and are not garbage
  collected in this increment.
- Updating a path is allowed for files only; a path collision returns 409.
- Deleting a non-empty directory returns 409.
- Deleting a file or empty directory removes only the row; blobs referenced by earlier
  revisions remain.

### 6.4 Revisions

- A revision snapshots every `FILE` row and its current blob hash, plus all `DIR` rows.
- Creating a revision:
  1. Open one repository transaction, lock the workspace row
     (`SELECT … FOR UPDATE`), and read the workspace and all files.
  2. Reject an empty workspace with 409.
  3. Compute `sequence = max(sequence) + 1` and build the manifest from the locked rows.
  4. Insert the revision row and commit. This is the atomic snapshot point.
  5. Best-effort generate `project.yaml` from the committed manifest and upload it to
     MinIO. A failed upload is logged and does not fail the request; the database
     manifest is authoritative, and ZIP export and job materialization always derive
     from it.
- Revisions are immutable; there is no update or delete endpoint.
- `project.yaml`:

```yaml
name: <workspace name>
top_module: <identifier or null>
simulation_top_module: <identifier or null>
files:
  - path: rtl/top.sv
    sha256: <hex>
```

Generated with PyYAML using `sort_keys=False`.

### 6.5 Jobs

```
                 create
                   │
                   ▼
                QUEUED ──cancel──► CANCELLED
                   │
              worker claim
                   ▼
                RUNNING ──cancel──► CANCELLED
                   │
          ┌────────┴────────┐
          ▼                 ▼
      SUCCEEDED          FAILED
```

- Creation validates that the revision belongs to the workspace and that the job type
  is supported.
- Every job requires at least one `.v` or `.sv` source in the revision, otherwise 422.
- `SYNTHESIZE` requires a non-null `top_module` on the revision, otherwise 422.
- `COMPILE` and `SIMULATE` use `simulation_top_module` when present.
- `SIMULATE` compiles first and then runs `vvp`; a compile failure fails the job.
- The API inserts a `QUEUED` row and then enqueues `run_hdl_job` on Redis with the job's
  UUID as the arq job id. If enqueueing fails, the row is marked `FAILED` and the API
  returns 502.
- The worker claims with `UPDATE … SET status = 'RUNNING', started_at = now()
  WHERE id = :id AND status = 'QUEUED' RETURNING …`. No row means the job was
  cancelled or already claimed; the worker returns without side effects.
- Terminal transitions use conditional updates on `status = 'RUNNING'`, so a cancelled
  job is never overwritten by a late result.
- Cancellation:
  - `QUEUED` → conditional update to `CANCELLED`; if the worker wins the claim, the
    update affects zero rows and the API returns 409.
  - `RUNNING` → `arq` `abort_job(job_id)`; the worker's cancellation handler kills the
    process group and marks the job `CANCELLED`. The API returns the job, which the UI
    polls.
  - Terminal → 409.
- Worker startup marks `RUNNING` jobs older than `HDL_JOB_STALE_SECONDS` as `FAILED`
  with `error_message = "Worker restarted while the job was running"`.
- Concurrent jobs for one workspace are allowed; there is no per-workspace lock.

### 6.6 Authorization

| Resource | Rule |
|---|---|
| Workspaces | Any authenticated user may create, read, and update |
| Files | Any authenticated user may create, read, update, and delete |
| Revisions | Any authenticated user may create and read |
| Jobs and artifacts | Any authenticated user may create, read, cancel, and download |

There is no team or role model. This matches the existing MVP limitation.

## 7. API

Base prefix `/api/v1`. Every endpoint requires `Authorization: Bearer <jwt>`. Errors use
`{"detail": "<message>"}`; validation errors use FastAPI's standard 422 body.

### 7.1 Workspaces

| Method | Path | Request | Success | Errors |
|---|---|---|---|---|
| POST | `/projects/{project_id}/workspaces` | `{name, description?}` | 201 `Workspace` | 401, 409 duplicate, 422 |
| GET | `/projects/{project_id}/workspaces` | — | 200 `Workspace[]`, newest first | 401 |
| GET | `/workspaces/{workspace_id}` | — | 200 `WorkspaceDetail` | 401, 404 |
| PATCH | `/workspaces/{workspace_id}` | `{name?, description?, top_module?, simulation_top_module?}` | 200 `WorkspaceDetail` | 401, 404, 409 duplicate, 422 |

Shapes:

- `Workspace` = `{id, project_id, name, description, top_module,
  simulation_top_module, created_by_user_id, created_at, updated_at}`.
- `WorkspaceDetail` = workspace plus `{file_count, revision_count, latest_revision}`
  where `latest_revision` is a `RevisionSummary` or null.

`name`: trimmed, 1–200. `description`: at most 2000. Top modules match
`^[A-Za-z_][A-Za-z0-9_$]*$` and are at most 200 characters; `null` clears them.

### 7.2 Files

| Method | Path | Request | Success | Errors |
|---|---|---|---|---|
| GET | `/workspaces/{workspace_id}/files` | — | 200 `FileSummary[]`, path order | 401, 404 |
| GET | `/workspaces/{workspace_id}/files/{file_id}` | — | 200 `FileDetail` | 401, 404 |
| POST | `/workspaces/{workspace_id}/files` | `{path, kind, content?}` | 201 `FileDetail` | 401, 404, 409, 413, 422 |
| PATCH | `/workspaces/{workspace_id}/files/{file_id}` | `{path?, content?, expected_version}` | 200 `FileDetail` | 401, 404, 409, 413, 422 |
| DELETE | `/workspaces/{workspace_id}/files/{file_id}` | — | 204 | 401, 404, 409 |

Shapes:

- `FileSummary` = `{id, workspace_id, path, kind, language, size_bytes, version,
  created_at, updated_at, updated_by_user_id}`.
- `FileDetail` = summary plus `{content, content_sha256}`; `content` is `""` for
  directories.

Rules:

- `POST` with `kind = "FILE"` requires a language-bearing extension and optional
  content (default `""`). `kind = "DIR"` rejects `content`.
- Missing parent directories are created as `DIR` rows in the same transaction.
- `PATCH` without `path` keeps the path. Directories cannot be renamed or given
  content: a `PATCH` on a directory that supplies either is rejected with 422.
- `DELETE` on a non-empty directory returns 409.
- A file ID from another workspace returns 404.

### 7.3 Revisions and export

| Method | Path | Request | Success | Errors |
|---|---|---|---|---|
| POST | `/workspaces/{workspace_id}/revisions` | `{message?}` | 201 `RevisionDetail` | 401, 404, 409 empty/too large |
| GET | `/workspaces/{workspace_id}/revisions` | — | 200 `RevisionSummary[]`, newest first | 401, 404 |
| GET | `/workspaces/{workspace_id}/revisions/{revision_id}` | — | 200 `RevisionDetail` | 401, 404 |
| GET | `/workspaces/{workspace_id}/revisions/{revision_id}/download` | — | 200 ZIP stream | 401, 404, 502 |
| GET | `/workspaces/{workspace_id}/download` | — | 200 ZIP stream of the working copy | 401, 404, 502 |

Shapes:

- `RevisionSummary` = `{id, workspace_id, sequence, message, top_module,
  simulation_top_module, file_count, created_by_user_id, created_at}`.
- `RevisionDetail` = summary plus `{files: RevisionFile[]}` where `RevisionFile` =
  `{path, kind, language, size_bytes, sha256}`.
- `message`: at most 4000.

The ZIP contains every manifest path, including empty directories, plus a generated
`project.yaml` at the root. It is built in a threadpool into a spooled temporary file and
streamed with `Content-Disposition: attachment` and
`application/zip`. Filenames inside the archive are exactly the workspace paths.

### 7.4 Jobs and artifacts

| Method | Path | Request | Success | Errors |
|---|---|---|---|---|
| POST | `/workspaces/{workspace_id}/jobs` | `{job_type, revision_id}` | 201 `Job` | 401, 404, 409, 422, 502 |
| GET | `/workspaces/{workspace_id}/jobs?job_type=&status=&revision_id=` | — | 200 `Job[]`, newest first | 401, 404, 422 |
| GET | `/jobs/{job_id}` | — | 200 `JobDetail` | 401, 404 |
| POST | `/jobs/{job_id}/cancel` | — | 200 `Job` | 401, 404, 409, 502 |
| GET | `/job-artifacts/{artifact_id}/download` | — | 200 stream | 401, 404, 502 |
| GET | `/job-artifacts/{artifact_id}/waveform` | — | 200 `Waveform` | 401, 404, 413, 415, 422 |

Shapes:

- `Job` = `{id, workspace_id, revision_id, revision_sequence, job_type, status,
  tool_name, tool_version, command, top_module, exit_code, error_message, created_at,
  started_at, finished_at}`.
- `JobDetail` = job plus `{artifacts: JobArtifact[]}`.
- `JobArtifact` = `{id, job_id, kind, filename, content_type, size_bytes, sha256,
  created_at}`.

`job_type` is one of `COMPILE`, `SIMULATE`, `SYNTHESIZE`. `status` filters use the job
status set. A `revision_id` filter must belong to the workspace.

Artifact downloads stream through the API and set `Content-Disposition: attachment` with
the stored content type. The frontend fetches the blob and creates an object URL when it
needs to render an SVG.

`/waveform` returns 415 for non-VCD artifacts, 413 when the artifact exceeds
`HDL_MAX_WAVEFORM_BYTES` or the parser exceeds its signal/change caps. The artifact is
read from MinIO and parsed in a threadpool so the event loop is not blocked.

### 7.5 Waveform JSON

```json
{
  "timescale": "1ns",
  "end_time": 1500,
  "truncated": false,
  "signals": [
    {"id": "!", "name": "clk", "scope": "tb", "width": 1,
     "changes": [[0, "0"], [5, "1"], [10, "0"]]},
    {"id": "#", "name": "data", "scope": "tb", "width": 8,
     "changes": [[0, "00000000"], [5, "00001010"]]}
  ]
}
```

Values are `0`, `1`, `x`, `z` for scalars and binary strings for vectors. Signals appear
in declaration order, capped at `HDL_MAX_WAVEFORM_SIGNALS`. `truncated` is true when the
signal cap, the change cap, or the emitted-character cap was hit; the response still
succeeds. A declared signal width below 1 or above 4 096 bits is invalid and produces a
422, not a truncation. Total emitted waveform value text is capped at 8 MB; changes beyond
that budget are not recorded and set `truncated`.

## 8. Storage and EDA execution

### 8.1 MinIO layout

```text
hdl/workspaces/{workspace_id}/blobs/{sha256}
hdl/workspaces/{workspace_id}/revisions/{revision_id}/project.yaml
hdl/workspaces/{workspace_id}/jobs/{job_id}/artifacts/{artifact_id}/{filename}
```

The existing `MINIO_*` settings and bucket are reused. The `hdl_service` duplicates the
MinIO adapter rather than importing `rtl_service`. The bucket is created lazily on first
write. Blob writes happen before row writes; failures are compensated where a row would
otherwise reference missing content.

The PostgreSQL manifest is authoritative. The `project.yaml` object under a revision is a
derived convenience copy; ZIP export and job materialization build `project.yaml` from
the database manifest, so a missing derived copy cannot break exports or jobs.

Empty files are stored as zero-byte blobs at the SHA-256 of the empty string.

### 8.2 Settings

`hdl_service` reads, in addition to the shared database, JWT, and MinIO settings:

| Variable | Default |
|---|---|
| `REDIS_URL` | `redis://localhost:6379` |
| `HDL_QUEUE_NAME` | `hdl-jobs` |
| `HDL_MAX_SOURCE_BYTES` | `1048576` |
| `HDL_MAX_WORKSPACE_BYTES` | `10485760` |
| `HDL_MAX_FILES` | `1000` |
| `HDL_MAX_PATH_LENGTH` | `512` |
| `HDL_JOB_TIMEOUT_SECONDS` | `300` |
| `HDL_JOB_CPU_SECONDS` | `300` |
| `HDL_JOB_MEMORY_BYTES` | `536870912` |
| `HDL_JOB_FSIZE_BYTES` | `52428800` |
| `HDL_JOB_MAX_PROCS` | `64` |
| `HDL_JOB_MAX_NOFILE` | `256` |
| `HDL_JOB_STALE_SECONDS` | `3600` |
| `HDL_WORKER_MAX_JOBS` | `2` |
| `HDL_MAX_WAVEFORM_BYTES` | `52428800` |
| `HDL_MAX_WAVEFORM_SIGNALS` | `256` |
| `HDL_MAX_WAVEFORM_CHANGES` | `200000` |

### 8.3 Toolchain ports

```python
class Compiler(Protocol):
    async def compile(self, spec: ToolSpec) -> ToolResult: ...

class Simulator(Protocol):
    async def simulate(self, spec: ToolSpec) -> ToolResult: ...

class Synthesizer(Protocol):
    async def synthesize(self, spec: ToolSpec) -> ToolResult: ...

class SchematicRenderer(Protocol):
    async def render(
        self, workdir: Path, netlist_path: str, limits: JobLimits
    ) -> ToolResult: ...
```

`ToolSpec` carries the working directory, the ordered source paths (`.v`/`.sv` only),
the top module, and the output directory. Include files resolve relative to the working
directory, so there is no separate include-path field. `ToolResult` carries the tool
name, version line, exact command, exit code, captured log, and generated files as
`(kind, relative_path, content_type)` tuples.

A `Toolchain` dataclass bundles the four ports and is injected into the worker's job
function, so tests substitute fakes and future tools replace adapters without touching
use cases or APIs.

A `JobQueue` port hides Redis:

```python
class JobQueue(Protocol):
    async def enqueue(self, job_id: UUID) -> None: ...
    async def abort(self, job_id: UUID) -> bool: ...
```

The API depends on this port through `get_job_queue`, so HTTP tests substitute a fake. The
`arq` implementation lazily creates a pool and is closed by the API lifespan.

### 8.4 Adapters

- **IcarusCompiler** — `iverilog -g2012 -o build/compiled.vvp [-s <top>] <sources>`;
  the compiled `.vvp` is not uploaded.
- **IcarusSimulator** — compiles as above, then runs `vvp build/compiled.vvp` in the
  workspace directory. After the run, every `*.vcd` under the workspace (up to 5, at most
  `HDL_JOB_FSIZE_BYTES` each) is reported as a `VCD` artifact. If no VCD exists, the log
  gains a note explaining that the testbench needs `$dumpfile`/`$dumpvars`.
- **YosysSynthesizer** — runs Yosys with an inline `-p` script:
  `read_verilog -sv <sources>; hierarchy -top <top>; synth -top <top>;
  write_json build/netlist.json`. Reports `build/netlist.json` as a `NETLIST` artifact.
- **NetlistsvgRenderer** — `netlistsvg build/netlist.json -o build/schematic.svg`;
  reports the SVG as a `SCHEMATIC` artifact. A failure fails the synthesis job with the
  renderer's exit code, while the netlist artifact remains available.
- **FakeToolchain** in tests returns configurable results and records specs.

Include files (`.vh`, `.svh`, `.f`) are materialized in the workspace but are not passed
as top-level source arguments.

### 8.5 Execution

The worker:

1. Loads the job and its revision, then materializes the manifest under a fresh
   `tempfile.mkdtemp`.
2. Re-validates every manifest path with the same path rules before writing, so even
   corrupted metadata cannot escape the work directory.
3. Runs the tool as a non-root subprocess with:
   - `start_new_session=True` so timeouts can kill the process group;
   - `RLIMIT_CPU`, `RLIMIT_AS`, `RLIMIT_FSIZE`, `RLIMIT_NPROC`, `RLIMIT_NOFILE` from
     settings; the netlistsvg adapter raises its address-space budget to at least
     2 GiB because Node reserves a large virtual address range, while every other tool
     keeps `HDL_JOB_MEMORY_BYTES`;
   - stdout and stderr redirected to a log file inside the work directory;
   - a scrubbed environment containing only `PATH`, `HOME`, `LANG`, and `TMPDIR`;
   - an `asyncio` timeout (`HDL_JOB_TIMEOUT_SECONDS`) on top of the CPU limit.
4. Enforces `HDL_JOB_FSIZE_BYTES` on generated files before uploading.
5. Uploads the log as a `LOG` artifact, then the tool outputs, records artifacts and the
   final status, and deletes the work directory.

On `CancelledError` or timeout, the worker kills the process group, records a
`FAILED`/`CANCELLED` status conditionally, keeps the partial log, and cleans up.

There is no per-job network namespace. Icarus and Yosys are trusted open-source tools,
but HDL can invoke `$system`; the worker container and its non-root user are the
isolation boundary. This is documented as a known limitation.

### 8.6 Worker deployment

- `api/Dockerfile.worker` starts from `python:3.13-slim`, installs `iverilog`, `yosys`,
  `nodejs`, `npm`, and `ca-certificates` with apt, installs `netlistsvg@1.0.2` globally,
  applies the uv dependency sync like the API image, creates a non-root `appuser`, and
  ends with
  `CMD ["uv", "run", "--no-dev", "python", "-m", "services.hdl_service.worker"]`.
- Compose adds a `worker` service built with that Dockerfile, the same `DATABASE_URL`,
  `AUTH_SECRET_KEY`, and `MINIO_*` values as the API, plus `REDIS_URL=redis://redis:6379`,
  depending on Postgres healthy and Redis started.
- The API service also receives `REDIS_URL=redis://redis:6379`.
- `make worker` runs `cd api && uv run python -m services.hdl_service.worker`.
- The worker logs tool versions at startup and runs the stale-job sweep.

## 9. Frontend

### 9.1 Routes

```text
/projects/:projectId                          ProjectDetailPage (modified)
/workspaces/:workspaceId                      WorkspacePage
/workspaces/:workspaceId/revisions/:revisionId RevisionPage
/jobs/:jobId                                  JobPage
```

All are inside `RequireAuth` → `AppShell`.

### 9.2 Data layer

- New `web/src/services/workspaces.ts` and `web/src/services/jobs.ts` wrap `request`
  and `requestBlob`.
- New types in `web/src/types/index.ts`: `Workspace`, `WorkspaceDetail`, `WorkspaceFile`,
  `WorkspaceFileDetail`, `WorkspaceRevision`, `WorkspaceRevisionFile`, `Job`, `JobDetail`,
  `JobArtifact`, `Waveform`, and their inputs. HDL revision types use the `Workspace`
  prefix so they do not collide with the existing RTL `Revision`/`RevisionDetail` types.
- Pages use `useApiQuery` and refetch after mutations. The job page polls every two
  seconds while the status is `QUEUED` or `RUNNING`.
- 409 responses on file saves surface a "changed elsewhere" banner and reload the file.

### 9.3 Pages and components

- **ProjectDetailPage** gains an "HDL Workspaces" section: list, create form, links.
- **WorkspacePage**:
  - Left: `FileTree` with create-file, create-folder, delete, and file selection.
  - Center: `CodeEditor` (CodeMirror 6) for the selected file with a Save button and
    dirty indicator; directories show a placeholder.
  - Header actions: Create revision, Download ZIP.
  - Settings panel: workspace name/description, top module, simulation top module.
  - Tabs (URL query `?tab=revisions|jobs`): revision list and job list, both with links.
- **RevisionPage**: metadata, manifest table, project.yaml download via ZIP, and
  Compile/Simulate/Synthesize buttons that create jobs and navigate to the job page.
- **JobPage**: status badge, tool/version/command/exit code, cancel action, log panel,
  artifact list with downloads, inline SVG schematic, and the waveform viewer for VCD
  artifacts.
- New components: `FileTree`, `CodeEditor`, `JobStatusBadge` (or an extended
  `StatusBadge`), `WaveformViewer`, `SchematicView`, `ArtifactTable`.
- `StatusBadge` gains job statuses and a `job-status--*` CSS section.
- `index.css` gains workspace layout, file tree, editor, waveform, and schematic
  sections using existing tokens and BEM-ish names.

### 9.4 Waveform viewer

The VCD JSON is rendered on an SVG/canvas panel:

- one row per signal, grouped by scope, with the signal list collapsible;
- scalar signals as high/low traces; vector signals as value boxes with a hex/binary
  readout at the cursor;
- a shared horizontal time axis with wheel zoom and drag pan;
- a cursor that reports time and per-signal values;
- a visible note when `truncated` is true, with a link to download the VCD.

Signals above `HDL_MAX_WAVEFORM_SIGNALS` are not returned; the UI states the limit.

### 9.5 Editor

`CodeEditor` initializes CodeMirror 6 once per mounted file, applies the legacy Verilog
stream mode (`StreamLanguage.define(verilog)` from
`@codemirror/legacy-modes/mode/verilog`), and emits changes upward. That mode carries
IEEE 1800-2012 SystemVerilog keywords, unlike the Verilog-2005-only
`codemirror-lang-verilog` package. External content changes (reload after a 409) replace
the document only when the editor is not focused. The editor is read-only while a save
is in flight.

Dependencies added to `web/package.json`: `codemirror`, `@codemirror/state`,
`@codemirror/view`, `@codemirror/language`, `@codemirror/commands`, and
`@codemirror/legacy-modes`. Versions are resolved at implementation time.

## 10. Testing

### 10.1 Backend unit and HTTP tests

Fake repositories, fake storage, and a fake queue through FastAPI `dependency_overrides`,
matching the existing tests.

- `tests/test_hdl_paths.py`: canonical paths, traversal attempts, reserved names,
  extension mapping, limits.
- `tests/test_hdl_workspaces_api.py`: create/list/get/patch, duplicates, auth.
- `tests/test_hdl_files_api.py`: create file/directory, parent creation, content limits,
  optimistic conflicts, rename rules, non-empty directory deletion, cross-workspace 404.
- `tests/test_hdl_revisions_api.py`: snapshot contents, sequence allocation, empty and
  oversized workspaces, immutability, `project.yaml` content, ZIP entries.
- `tests/test_hdl_jobs_api.py`: creation validation, synthesis-requires-top, filtering,
  cancel semantics, artifact listing, enqueue failure.
- `tests/test_hdl_waveform.py`: scalar/vector parsing, timescale, truncation, non-VCD and
  oversized responses.
- `tests/test_hdl_worker.py`: claim race, success, failure, timeout, cancellation,
  stale sweep, artifact upload, conditional terminal updates.
- `tests/test_hdl_adapters.py`: command construction and output discovery using fake
  executables on `PATH`.
- JWT contract test for `hdl_service`.

### 10.2 Integration tests

Marked `integration`, skipped unless `RUN_INTEGRATION=1`, against Compose Postgres and
MinIO.

- Alembic upgrade and downgrade for `hdl_service`.
- Unique, check, and cascade constraints.
- Snapshot transaction and sequence concurrency.
- Blob round-trip and ZIP contents.
- Real Icarus/Yosys/netlistsvg execution, additionally gated on `RUN_EDA=1`, covering
  compile, simulate with a VCD, and synthesize with a schematic.

### 10.3 Frontend

- `cd web && npm run lint` (`tsc --noEmit`).
- `cd web && npm run build`.
- Manual walkthrough: create a workspace, add `rtl/top.sv` and `tb/top_tb.sv`, set top
  modules, snapshot, compile, simulate, view the waveform, synthesize, view the
  schematic, download the ZIP, and verify conflict handling with two tabs.

## 11. Configuration and infrastructure

- `api/pyproject.toml` adds `arq`, `pyyaml`, and the `RUN_EDA` note to the integration
  marker documentation.
- `api/main.py` includes the HDL router and closes the arq pool on shutdown.
- `docker-compose.yml` adds `REDIS_URL` to `api` and a `worker` service.
- `Makefile` adds `worker`.
- `README.md` gains endpoints, workspace/job/worker documentation, environment
  variables, and `make migrate-up SERVICE=hdl_service`.
- No `infra/` directory is introduced.

## 12. Build sequence

1. `hdl_service` skeleton: settings, database, models, migration; verify upgrade and
   downgrade.
2. Path rules, domain entities, and path tests.
3. MinIO adapter, repository, workspace and file use cases, HTTP API, and tests.
4. Revision snapshots, `project.yaml`, ZIP export, and tests.
5. VCD parser and tests.
6. Job model, migration, use cases, queue port, HTTP API, and tests with a fake queue.
7. Worker entry point, toolchain ports, Icarus/Yosys/netlistsvg adapters, worker tests,
   `Dockerfile.worker`, Compose, and Makefile.
8. Frontend types, HTTP services, and CodeMirror dependency.
9. Workspace page: file tree, editor, saves, settings.
10. Revision page and job creation.
11. Job page: status polling, logs, artifacts, schematic.
12. Waveform viewer.
13. README, full verification, and manual walkthrough.

Each step is independently runnable and tested before the next begins.

## 13. Risks and known limitations

- The worker container, not an individual job, is the isolation boundary. Jobs share its
  filesystem and network namespace; HDL can invoke `$system`.
- Icarus Verilog's SystemVerilog support is partial; some valid SV fails to compile.
- Waveforms are produced only if a testbench calls `$dumpfile` and `$dumpvars`.
- `netlistsvg` is unmaintained (1.0.2, 2022) but consumes current Yosys JSON; layouts may
  be imperfect for large designs.
- The VCD parser supports scalar and vector signals only and caps size, signal count,
  and change count. Large waveforms must be downloaded.
- There is no RBAC; any authenticated user can modify any workspace and run jobs.
- No real-time log streaming; logs are available after a job completes.
- A worker crash leaves a job `RUNNING` until the next startup sweep.
- Content-addressed blobs are never garbage-collected.
- Snapshot creation uploads `project.yaml` before the row insert; a failed insert may
  leave an orphaned object, compensated on a best-effort basis.
- Concurrent jobs for the same workspace are allowed and are not serialized.
- There are no frontend unit tests; verification is `tsc`, the production build, and the
  manual walkthrough.
