# RTL Module Management and RTL-to-DV Handoff — Design

- **Issue:** #9 — First Feature: RTL Module Management + RTL-to-DV Handoff
- **Date:** 2026-10-26
- **Status:** Approved design, pending implementation plan

## 1. Purpose

Deliver the first vertical slice of the ASIC Design Flow Dashboard: create projects,
register RTL modules, record immutable RTL revisions, attach artifacts stored in MinIO,
and hand a sealed revision to a named Design Verification (DV) receiver who can accept or
reject it with a full audit history.

The slice establishes the concepts the rest of the flow will reuse: projects, modules,
revisions, artifacts, workflow states, and team handoffs.

## 2. Scope

### In scope

- Project creation and listing.
- Module registration with owner and status.
- Immutable revisions identified by Git commit ID, with branch, source-file list, notes,
  and an explicit seal step.
- Artifact upload to MinIO and authenticated download.
- Handoff creation, submission, acceptance, rejection, cancellation, and event history.
- An authenticated dashboard UI for all of the above.
- Backend tests, migration integration tests, and a manual two-user browser walkthrough.

### Out of scope

Notifications (email, in-app, broker), RabbitMQ/NATS consumers, background workers,
RBAC/teams, project/module/revision editing beyond module description/status,
pagination, artifact deletion or versioning, presigned URLs, database triggers,
`api/shared`, a frontend test framework, EDA run execution, and cross-service
synchronous validation.

## 3. Decisions

| Decision | Choice |
|---|---|
| Delivery | Backend and full UI |
| Project ownership | `project_service` owns projects only |
| Module/revision/artifact ownership | New `rtl_service` |
| Handoff ownership | New `workflow_service` |
| Authentication | JWT bearer on every endpoint |
| Handoff authorization | Designated receiver; submitter cannot accept |
| Notifications | Deferred; append-only `handoff_events` |
| Artifact transport | Multipart upload through the API; download streamed through the API |
| Handoff lifecycle | `DRAFT → SUBMITTED → ACCEPTED/REJECTED`; cancel from DRAFT/SUBMITTED |
| Revision freeze | Explicit `OPEN → SEALED` step |
| Cross-service references | Opaque UUIDs, no foreign keys, no synchronous calls |
| UI organization | Authenticated app shell with flat routes |
| Pagination | Deferred |
| Frontend tests | Deferred; `tsc` + production build + manual walkthrough |

## 4. Architecture

```text
Browser
  └── React app (guarded routes, app shell)
        ├── /api/v1/auth/*        → auth_service     (schema auth)
        ├── /api/v1/projects/*    → project_service  (schema project)
        ├── /api/v1/modules/*     → rtl_service      (schema rtl)
        ├── /api/v1/revisions/*   → rtl_service      (schema rtl)
        ├── /api/v1/artifacts/*   → rtl_service      (schema rtl → MinIO)
        └── /api/v1/handoffs/*    → workflow_service (schema workflow)
```

A single FastAPI process (`api/main.py`) mounts every service's router. Each service
keeps its own settings, SQLAlchemy engine/session factory, models, repository, and
Alembic environment so it can be extracted later.

### 4.1 Service boundaries

- `project_service` owns `project.projects`.
- `rtl_service` owns `rtl.modules`, `rtl.module_revisions`, and `rtl.artifacts`.
  `modules.project_id` is an opaque UUID with an index and no foreign key.
- `workflow_service` owns `workflow.handoffs` and `workflow.handoff_events`.
  `revision_id`, `submitter_user_id`, and `receiver_user_id` are opaque UUIDs.
- `auth_service` owns `auth.users` and exposes read-only user lookups.

No service reads another service's tables. No service makes synchronous calls to
another service: CLAUDE.md permits only asynchronous pub/sub between services, and no
consumer exists in this increment. Cross-service identity is resolved by the browser
using the owning service's API.

### 4.2 Consequences and accepted limitations

- `GET /api/v1/projects` cannot return a module count. The project detail page fetches
  the modules and derives the count.
- `rtl_service` cannot reject a nonexistent `project_id`; an unknown project simply has
  no modules.
- `workflow_service` cannot reject a nonexistent revision or receiver. The UI only
  submits IDs it obtained from the owning service.
- A handoff referencing a sealed revision is enforced by the UI, not by the workflow
  API, because `workflow_service` cannot read revision state.
- Dangling references are therefore possible through direct API use. The UI renders
  "Revision unavailable" / "Unknown user" instead of failing the page.

### 4.3 JWT verification

Each service verifies tokens locally. No shared module and no introspection call.

Contract, identical in `auth_service`, `project_service`, `rtl_service`, and
`workflow_service`:

- Algorithm `HS256`.
- Secret from `AUTH_SECRET_KEY`; the same default literal
  `dev-only-change-me-please-use-a-secure-key` in every service.
- `sub` contains a user UUID string.
- `exp` is required; PyJWT validates it.
- Decode with `options={"require": ["exp", "sub"]}`.
- Catch `jwt.InvalidTokenError`, `KeyError`, and `ValueError`; return 401.

Compose sets one `AUTH_SECRET_KEY` value for every service. Each non-auth service adds a
contract test that mints a token with the auth service's `create_access_token` and
verifies it through its own dependency. The auth service's `/me` route is refactored to
use the same dependency, fixing the latent 500 on a non-UUID `sub`.

## 5. Data model

All IDs are application-generated UUID4. Timestamps are timezone-aware UTC. Enum-like
columns are `varchar` with explicit `CHECK` constraints; Python `StrEnum` is the source
of truth.

### 5.1 `project.projects`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `name` | varchar(200) | NOT NULL, UNIQUE |
| `description` | text | NULL |
| `created_by_user_id` | uuid | NOT NULL |
| `created_at` | timestamptz | NOT NULL, server default `now()` |

### 5.2 `rtl.modules`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `project_id` | uuid | NOT NULL, indexed; opaque reference |
| `name` | varchar(200) | NOT NULL |
| `description` | text | NULL |
| `owner_user_id` | uuid | NOT NULL |
| `status` | varchar(16) | NOT NULL, default `ACTIVE`, check `IN ('ACTIVE','ARCHIVED')` |
| `created_by_user_id` | uuid | NOT NULL |
| `created_at` | timestamptz | NOT NULL, server default `now()` |
| `updated_at` | timestamptz | NOT NULL, server default `now()` |

Indexes: unique `(project_id, name)`; index `(project_id, created_at)`.

`owner_user_id` is set to the creating user and is immutable in this increment.

### 5.3 `rtl.module_revisions`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `module_id` | uuid | NOT NULL, FK `rtl.modules(id)` `ON DELETE RESTRICT` |
| `commit_id` | varchar(100) | NOT NULL |
| `branch` | varchar(200) | NOT NULL |
| `source_files` | jsonb | NOT NULL, default `'[]'` |
| `notes` | text | NULL |
| `status` | varchar(16) | NOT NULL, default `OPEN`, check `IN ('OPEN','SEALED')` |
| `created_by_user_id` | uuid | NOT NULL |
| `created_at` | timestamptz | NOT NULL, server default `now()` |
| `sealed_at` | timestamptz | NULL |
| `sealed_by_user_id` | uuid | NULL |

Constraints: unique `(module_id, commit_id)`; check
`(status = 'SEALED') = (sealed_at IS NOT NULL)`. Index `(module_id, created_at)`.

There is no update or delete endpoint for revisions. Sealing only changes `status`,
`sealed_at`, and `sealed_by_user_id`.

### 5.4 `rtl.artifacts`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `revision_id` | uuid | NOT NULL, FK `rtl.module_revisions(id)` `ON DELETE RESTRICT` |
| `filename` | varchar(255) | NOT NULL |
| `content_type` | varchar(255) | NOT NULL |
| `size_bytes` | bigint | NOT NULL, check `> 0` |
| `sha256` | varchar(64) | NOT NULL, check `length(sha256) = 64` |
| `object_key` | varchar(512) | NOT NULL, UNIQUE; never exposed by the API |
| `uploaded_by_user_id` | uuid | NOT NULL |
| `created_at` | timestamptz | NOT NULL, server default `now()` |

Index: `(revision_id, created_at)`.

### 5.5 `workflow.handoffs`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `revision_id` | uuid | NOT NULL, indexed; opaque reference |
| `submitter_user_id` | uuid | NOT NULL |
| `receiver_user_id` | uuid | NOT NULL |
| `status` | varchar(16) | NOT NULL, default `DRAFT`, check `IN ('DRAFT','SUBMITTED','ACCEPTED','REJECTED','CANCELLED')` |
| `note` | text | NULL |
| `version` | integer | NOT NULL, default 1, check `>= 1` |
| `created_at` | timestamptz | NOT NULL, server default `now()` |
| `updated_at` | timestamptz | NOT NULL, server default `now()` |
| `submitted_at` | timestamptz | NULL |
| `decided_at` | timestamptz | NULL |

Constraints: check `submitter_user_id <> receiver_user_id`; partial unique index
`(revision_id, receiver_user_id) WHERE status = 'SUBMITTED'`.
Indexes: `(receiver_user_id, created_at DESC)`, `(submitter_user_id, created_at DESC)`,
`(revision_id)`.

### 5.6 `workflow.handoff_events`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `handoff_id` | uuid | NOT NULL, FK `workflow.handoffs(id)` `ON DELETE RESTRICT` |
| `sequence` | integer | NOT NULL, check `> 0` |
| `event_type` | varchar(16) | NOT NULL, check `IN ('CREATED','SUBMITTED','ACCEPTED','REJECTED','CANCELLED')` |
| `from_status` | varchar(16) | NULL, check in the handoff status set |
| `to_status` | varchar(16) | NOT NULL, check in the handoff status set |
| `actor_user_id` | uuid | NOT NULL |
| `comment` | text | NULL |
| `created_at` | timestamptz | NOT NULL, server default `now()` |

Constraints: unique `(handoff_id, sequence)`. Index `(handoff_id, sequence)`.

Events are append-only: there is no update or delete endpoint.

### 5.7 Migrations

- `api/migrations/project_service/versions/0001_create_projects.py`
- `api/migrations/rtl_service/versions/0001_create_rtl_schema.py`
- `api/migrations/workflow_service/versions/0001_create_workflow_schema.py`

Each migration runs `CREATE SCHEMA IF NOT EXISTS <schema>` first, then creates its
tables, constraints, and indexes. Downgrades drop the tables in reverse dependency
order and then `DROP SCHEMA IF EXISTS <schema>`. Version tables:
`alembic_version_project_service`, `alembic_version_rtl_service`,
`alembic_version_workflow_service`.

Each `env.py` imports its service's `Base` and sets `target_metadata`. For future
autogenerate, `include_schemas=True` plus an `include_name` filter restricted to the
service schema is required; otherwise Alembic may propose dropping other services'
tables in the shared database.

The existing `project_service` Alembic environment gains its metadata and first
migration.

## 6. Domain rules

### 6.1 Handoff state machine

| From | Action | Actor | To |
|---|---|---|---|
| — | create | authenticated caller (becomes submitter) | `DRAFT` |
| `DRAFT` | submit | submitter | `SUBMITTED` |
| `SUBMITTED` | accept | receiver | `ACCEPTED` |
| `SUBMITTED` | reject | receiver | `REJECTED` |
| `DRAFT` | cancel | submitter | `CANCELLED` |
| `SUBMITTED` | cancel | submitter | `CANCELLED` |
| terminal | any action | any | rejected with 409 |

- `receiver_user_id` must differ from the submitter at creation.
- A rejection requires a non-empty comment of at most 2000 characters.
- Accept, submit, and cancel comments are optional, at most 2000 characters.
- `ACCEPTED`, `REJECTED`, and `CANCELLED` are terminal. Resubmission creates a new
  handoff for the same revision; the old handoff is never modified.
- Every transition increments `version` and appends exactly one event whose
  `sequence` equals the new `version`, in the same transaction as the status change.
- Creation inserts the handoff and a `CREATED` event with `sequence = 1`,
  `from_status = NULL`, `to_status = 'DRAFT'`.
- Submit sets `submitted_at`. Accept, reject, and cancel set `decided_at`.
  `updated_at` changes on every transition.

### 6.2 Concurrency

Transitions use a conditional update:

```sql
UPDATE workflow.handoffs
SET status = :new_status, version = version + 1, updated_at = :now, ...
WHERE id = :id AND status = :expected_status
RETURNING version
```

If no row is returned, the transition loses the race and returns 409. The event insert
uses `RETURNING version` as its `sequence`. The partial unique index on active
submissions is a second guard against duplicate `SUBMITTED` handoffs for the same
revision and receiver.

### 6.3 Immutability

- Revisions have no mutation endpoint except sealing.
- Sealed revisions reject new artifacts with 409.
- Artifacts have no update or delete endpoint.
- Handoff events have no update or delete endpoint.
- Archived modules reject new revisions with 409.

### 6.4 Visibility and authorization

| Resource | Rule |
|---|---|
| Projects | Any authenticated user may create and read |
| Modules | Any authenticated user may create and read; `PATCH` requires the module owner |
| Revisions | Any authenticated user may create; seal requires the revision creator or module owner |
| Artifacts | Any authenticated user may upload to an OPEN revision and download |
| Handoffs | Detail and actions require submitter or receiver; non-parties receive 404 |

There is no team or role model in this increment. This is an accepted MVP limitation.

## 7. API

Base prefix `/api/v1`. All endpoints require `Authorization: Bearer <jwt>` unless noted.
Errors use `{"detail": "<message>"}`. Validation errors use FastAPI's standard 422 body.

### 7.1 auth_service (additions)

| Method | Path | Request | Success | Errors |
|---|---|---|---|---|
| GET | `/auth/users/{user_id}` | path UUID | 200 `User` | 401, 404, 422 |
| GET | `/auth/users/lookup?email=` | exact, normalized email | 200 `User` | 401, 404, 422 |
| GET | `/auth/users?ids=a&ids=b` | 1–100 repeated `ids` UUIDs | 200 `User[]` | 401, 422 |

`/auth/users/lookup` is registered before `/auth/users/{user_id}` so the literal path
wins over UUID validation.

`User` = `{id, email}`. Batch results follow request order and omit missing IDs.
Maximum 100 IDs.

### 7.2 project_service

| Method | Path | Request | Success | Errors |
|---|---|---|---|---|
| POST | `/projects` | `{name, description?}` | 201 `Project` | 401, 409 duplicate name, 422 |
| GET | `/projects` | — | 200 `Project[]`, newest first | 401 |
| GET | `/projects/{project_id}` | path UUID | 200 `Project` | 401, 404 |

`Project` = `{id, name, description, created_by_user_id, created_at}`.
`name`: trimmed, 1–200. `description`: at most 2000.

### 7.3 rtl_service

| Method | Path | Request | Success | Errors |
|---|---|---|---|---|
| POST | `/projects/{project_id}/modules` | `{name, description?}` | 201 `Module` | 401, 409 duplicate, 422 |
| GET | `/projects/{project_id}/modules` | — | 200 `ModuleSummary[]`, newest first | 401 |
| GET | `/modules/{module_id}` | — | 200 `ModuleSummary` | 401, 404 |
| PATCH | `/modules/{module_id}` | `{description?, status?}` | 200 `ModuleSummary` | 401, 403, 404, 422 |
| POST | `/modules/{module_id}/revisions` | `{commit_id, branch, source_files?, notes?}` | 201 `RevisionDetail` | 401, 404, 409, 422 |
| GET | `/modules/{module_id}/revisions` | — | 200 `RevisionSummary[]`, newest first | 401, 404 |
| GET | `/revisions/{revision_id}` | — | 200 `RevisionDetail` | 401, 404 |
| GET | `/revisions?ids=a&ids=b` | 1–100 repeated `ids` | 200 `RevisionSummary[]` | 401, 422 |
| POST | `/revisions/{revision_id}/seal` | — | 200 `RevisionDetail` | 401, 403, 404, 409 |
| POST | `/revisions/{revision_id}/artifacts` | multipart field `file` | 201 `Artifact` | 400, 401, 404, 409 sealed, 413, 502 |
| GET | `/revisions/{revision_id}/artifacts` | — | 200 `Artifact[]`, oldest first | 401, 404 |
| GET | `/artifacts/{artifact_id}/download` | — | 200 stream | 401, 404, 502 |

Shapes:

- `Module` / `ModuleSummary` = `{id, project_id, name, description, owner_user_id,
  status, revision_count, created_at, updated_at}`.
- `RevisionSummary` = `{id, module_id, module_name, module_owner_user_id, project_id,
  commit_id, branch, status, artifact_count, created_by_user_id, created_at,
  sealed_at}`.
- `RevisionDetail` = summary fields plus `{source_files, notes, sealed_by_user_id}`.
- `Artifact` = `{id, revision_id, filename, content_type, size_bytes, sha256,
  uploaded_by_user_id, created_at}`. `object_key` is never returned.

Field limits: module name 1–200; description 2000; `commit_id` 1–100; `branch` 1–200;
`source_files` at most 1000 entries of at most 500 characters; notes 4000.

`GET /projects/{project_id}/modules` returns 200 with an empty list for an unknown
project; the UI validates the project first through `project_service`.

Batch revision results follow request order and omit missing IDs. Maximum 100 IDs.

### 7.4 workflow_service

| Method | Path | Request | Success | Errors |
|---|---|---|---|---|
| POST | `/handoffs` | `{revision_id, receiver_user_id, note?}` | 201 `HandoffDetail` | 400 self-receiver, 401, 422 |
| GET | `/handoffs?box=&status=&revision_id=` | see below | 200 `HandoffSummary[]`, newest first | 401, 422 |
| GET | `/handoffs/{handoff_id}` | — | 200 `HandoffDetail` | 401, 404 |
| POST | `/handoffs/{handoff_id}/submit` | `{comment?}` | 200 `HandoffDetail` | 401, 403, 404, 409, 422 |
| POST | `/handoffs/{handoff_id}/accept` | `{comment?}` | 200 `HandoffDetail` | 401, 403, 404, 409, 422 |
| POST | `/handoffs/{handoff_id}/reject` | `{comment}` | 200 `HandoffDetail` | 401, 403, 404, 409, 422 |
| POST | `/handoffs/{handoff_id}/cancel` | `{comment?}` | 200 `HandoffDetail` | 401, 403, 404, 409, 422 |

`box` values:

- `inbox` (default): `receiver_user_id = caller AND status <> 'DRAFT'`.
- `sent`: `submitter_user_id = caller`, all statuses.
- `all`: caller is submitter or receiver, all statuses. Used by the revision page with
  `revision_id`.

`status` and `revision_id` compose as optional filters.

Shapes:

- `HandoffSummary` = `{id, revision_id, submitter_user_id, receiver_user_id, status,
  note, version, created_at, updated_at, submitted_at, decided_at}`.
- `HandoffDetail` = summary plus `events: HandoffEvent[]`.
- `HandoffEvent` = `{id, sequence, event_type, from_status, to_status, actor_user_id,
  comment, created_at}`, ordered by `sequence`.

Error semantics: 403 when the caller is a party but not the required actor; 404 when
the caller is not a party or the handoff does not exist; 409 for an invalid transition
or a lost concurrency race.

## 8. Artifact storage

### 8.1 Settings

`rtl_service` reads:

- `MINIO_ENDPOINT` (default `localhost:9000`, no scheme)
- `MINIO_ACCESS_KEY` (default `asic`)
- `MINIO_SECRET_KEY` (default `asic-secret`)
- `MINIO_BUCKET` (default `asic-artifacts`)
- `MINIO_SECURE` (default `false`)
- `MAX_ARTIFACT_BYTES` (default `104857600`, 100 MiB)

The official `minio` Python SDK is added with `uv add minio`; the latest compatible
version is resolved at implementation time. `python-multipart` is added for FastAPI
file uploads. The SDK is synchronous; every call runs in a threadpool.

### 8.2 Upload

1. Resolve the revision; 404 if missing; 409 if `SEALED`.
2. Read the upload in 1 MiB chunks, computing SHA-256 and byte count; abort with 413
   if the count exceeds `MAX_ARTIFACT_BYTES`; reject zero bytes with 400.
3. Seek back to the start.
4. Generate `artifact_id = uuid4()` and `object_key = f"rtl/artifacts/{artifact_id}"`.
   The filename is never part of the key.
5. Sanitize the filename to its basename, at most 255 characters, falling back to
   `artifact`.
6. Upload to MinIO with the exact byte length and the upload's content type, falling
   back to `application/octet-stream`.
7. Insert the artifact row and commit. If the insert or commit fails, best-effort delete
   the object, then return 502/500.

The bucket is created lazily on first upload behind a lock; a MinIO outage does not
prevent API startup.

Known limitation: Starlette parses and spools the multipart body before the handler
runs, so `MAX_ARTIFACT_BYTES` is a post-parse check. A reverse-proxy body limit is the
real protection and is out of scope.

Known limitation: a crash between upload and insert leaves an orphan object; there is
no reconciliation job.

### 8.3 Download

`GET /api/v1/artifacts/{id}/download` resolves the row, opens the object in a
threadpool, and returns a `StreamingResponse` with `Content-Disposition: attachment`,
the stored content type, and the stored length. The object handle is closed in a
`finally` block. Missing objects return 404; other storage failures return 502.
Presigned URLs are not used because `minio:9000` is not browser-reachable in Compose.

## 9. Frontend

### 9.1 Routes

```text
/                       HomePage                 public
/signin, /signup        AuthPage                 GuestOnly
/projects               ProjectsPage             RequireAuth + AppShell
/projects/:projectId    ProjectDetailPage        RequireAuth + AppShell
/modules/:moduleId      ModuleDetailPage         RequireAuth + AppShell
/revisions/:revisionId  RevisionDetailPage       RequireAuth + AppShell
/handoffs               HandoffsPage             RequireAuth + AppShell
/handoffs/:handoffId    HandoffDetailPage        RequireAuth + AppShell
*                       NotFoundPage             public
```

`RequireAuth` has three states. `loading` renders a full-page loading state and never
redirects. `anonymous` redirects to `/signin` with the current path in router state.
`authenticated` renders the outlet. Post-login navigation returns to that path, or
`/projects`. `GuestOnly` sends authenticated users to `/projects`.

The current `AuthProvider` gains `status: "loading" | "authenticated" | "anonymous"` so
a refresh with a stored token does not flash the sign-in page.

### 9.2 Data layer

- `web/src/services/http.ts`: typed request wrapper. Injects the bearer token from
  `localStorage` (`asic-flow-token`), serializes JSON or passes `FormData` without
  setting the content type, parses `detail` strings and 422 validation arrays, throws
  `ApiError(status, message)`, and emits a global unauthorized event on 401 for
  authenticated requests.
- `AuthProvider` listens for that event, clears the session, and sets
  `status = "anonymous"`; the guard redirects with a "session expired" notice.
- Service modules: `auth.ts` (existing + lookups), `projects.ts` (project_service),
  `rtl.ts` (modules/revisions/artifacts), `handoffs.ts` (workflow).
- A small `useApiQuery` hook handles loading, error, refresh, abort-on-unmount, and
  stale-response suppression. No state library is added.
- Mutations are inline async handlers with a pending flag; the server response updates
  local state, and lists are refetched after mutations.

### 9.3 Cross-service composition

| Page | Requests |
|---|---|
| Projects | projects |
| Project detail | project + modules (parallel) |
| Module detail | module + revisions + project (parallel after module) |
| Revision detail | revision + project + artifacts + handoffs for revision (parallel after revision) |
| Handoffs | handoffs + revision batch + user batch (two waves) |
| Handoff detail | handoff → revision + users (parallel) → project |

Batch user and revision lookups deduplicate IDs. Missing entries render as "Unknown
user" or "Revision unavailable" without failing the page.

### 9.4 Pages and UX

- **ProjectsPage** — project cards; inline create form (name, description); loading,
  empty, error+retry states.
- **ProjectDetailPage** — project header, module cards with revision counts and status;
  inline create-module form; module links.
- **ModuleDetailPage** — breadcrumbs, owner, status; archive/restore for the owner;
  inline create-revision form (commit ID, branch, source files one per line, notes);
  revision list with status and artifact counts.
- **RevisionDetailPage** — commit/branch/source files/notes; seal action with
  confirmation; artifact upload (OPEN only) and download; artifact list with size and
  SHA-256; handoffs for this revision; create-handoff form (SEALED only) with a
  receiver email field resolved through `auth_service`, a note, and a submit button.
- **HandoffsPage** — Inbox/Sent tabs and a status filter backed by URL query
  parameters; table with status badge, module/commit, counterpart email, updated date.
- **HandoffDetailPage** — summary, revision/module/project links, event timeline, and
  actions per the status/actor matrix. Accept, reject, and cancel use a confirmation
  dialog; reject requires a reason. A 409 refetches and asks the user to review the
  latest state.
- **NotFoundPage** — links home and to projects.

Actions are rendered only for the allowed actor:

| Status | Submitter | Receiver | Other |
|---|---|---|---|
| `DRAFT` | Submit, Cancel | — | read-only |
| `SUBMITTED` | Cancel | Accept, Reject | read-only |
| `ACCEPTED` | — | — | read-only |
| `REJECTED` | Resubmit (new handoff) | — | read-only |
| `CANCELLED` | — | — | read-only |

### 9.5 Components and styling

Reusable components: `AppShell`, `RequireAuth`, `GuestOnly`, `PageHeader`,
`Breadcrumbs`, `Banner`, `LoadingState`, `EmptyState`, `ErrorState`, `StatusBadge`,
`ConfirmDialog`, `TextField`, `ArtifactUpload`, `HandoffTimeline`.

Extend `web/src/index.css` with app shell, card, table, badge, banner, timeline, and
dialog styles using the existing tokens and BEM-ish naming. No Tailwind, shadcn, or new
dependencies.

Accessibility: one `h1` per page, labeled form controls, errors linked with
`aria-describedby`, live regions for async results, status conveyed by text as well as
color, native `<dialog>` with focus handling, and keyboard-reachable controls.

## 10. Testing

### 10.1 Backend unit and HTTP tests

Use fake repositories and FastAPI `dependency_overrides`, matching
`api/tests/test_auth.py`. No database or MinIO required.

- `tests/conftest.py`: token minting helpers using the shared contract.
- `tests/test_auth.py`: user lookup by ID, email, and batch; malformed-`sub` regression.
- `tests/test_projects_api.py`: create/list/get, duplicate name, auth required.
- `tests/test_modules_api.py`: create/list/get/patch, duplicate name, archived-module
  revision rejection, owner-only patch.
- `tests/test_revisions_api.py`: create/list/get/batch, duplicate commit, seal
  authorization, already-sealed conflict.
- `tests/test_artifacts_api.py`: checksum and size, empty file, oversized file,
  storage failure maps to 502, compensation delete on insert failure, download
  headers and bytes.
- `tests/test_workflow_domain.py`: full transition matrix, actor rules, terminal
  states, reject comment requirement, event fields.
- `tests/test_workflow_api.py`: create/submit/accept/reject/cancel, 403/404/409,
  inbox excludes drafts, sent includes drafts, `all` + revision filter, events ordered,
  resubmission creates a new handoff, simulated concurrent transition yields 409.
- JWT contract tests for `project_service`, `rtl_service`, and `workflow_service`:
  valid token, bad signature, expired token, missing `sub`, malformed `sub`.

### 10.2 Integration tests

Marked `integration`, skipped unless `RUN_INTEGRATION=1`. Run against the Compose
Postgres and MinIO.

- Alembic upgrade and downgrade for all three new migration environments.
- Unique, check, and partial-unique constraints.
- A handoff referencing a nonexistent revision is accepted, proving the absence of
  cross-service foreign keys.
- Concurrent accept through two sessions: exactly one succeeds and one event is written.
- MinIO upload, download, and delete round-trip; missing object returns 404.

### 10.3 Frontend

- `npm run lint` (`tsc --noEmit`) and `npm run build`.
- Manual two-user walkthrough: register two users, create a project, module, and
  revision, upload artifacts, seal, create and submit a handoff, then accept or reject
  as the receiver. Verify forbidden actions and expired sessions.

## 11. Configuration and infrastructure

- `docker-compose.yml` adds to the `api` service: `MINIO_ENDPOINT=minio:9000`,
  `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_BUCKET=asic-artifacts`,
  `MINIO_SECURE=false`, and `depends_on` MinIO.
- One `AUTH_SECRET_KEY` value is applied to every service in Compose.
- `api/main.py` includes the project, auth, rtl, and workflow routers.
- Each service keeps its own `settings.py` and `infras/database.py`.
- `README.md` gains the new endpoints, environment variables, JWT contract, and
  migration commands for the three services.
- `pyproject.toml` adds `minio`, `python-multipart`, and the `integration` pytest
  marker.

## 12. Build sequence

1. Auth: strict token decode, refactor `/me`, add user lookup endpoints, tests.
2. `project_service`: settings, database, models, migration, repository, use cases,
   router, tests.
3. `rtl_service` skeleton: settings, database, models, migration; verify migration.
4. rtl domain, use cases, repository, and tests.
5. rtl HTTP router, schemas, wiring, and tests.
6. MinIO adapter, artifact upload/download, and tests.
7. `workflow_service` skeleton and migration.
8. workflow domain and tests.
9. workflow repository, use cases, and concurrency tests.
10. workflow HTTP router and tests; Compose and README updates.
11. Frontend foundation: types, HTTP wrapper, auth status, guards, app shell.
12. Projects, modules, revisions, and artifact pages.
13. Handoff pages.
14. Full verification: backend tests, integration tests, lint, production build,
    two-user browser walkthrough.

Each step is independently runnable and tested before the next begins.

## 13. Risks and known limitations

- Opaque cross-service references allow dangling data; UI-only integrity.
- Handoff-to-sealed-revision enforcement is UI-only.
- No pagination; list endpoints return all rows.
- No notifications beyond the event history.
- No RBAC; any authenticated user can read every project, module, revision, and
  artifact.
- The artifact size limit is enforced after multipart parsing.
- A crash between MinIO upload and database insert can orphan an object.
- JWT verification logic is duplicated across services; contract tests mitigate drift.
- The access token remains in `localStorage`, inheriting its XSS exposure.
- Uploads and downloads are buffered in the browser for the file-download flow.
