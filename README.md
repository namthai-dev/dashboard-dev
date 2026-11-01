# ASIC Design Flow Dashboard

Web dashboard for managing and tracking the complete ASIC design flow, from RTL
development to tapeout.

This repository contains the project template: a FastAPI backend following DDD and
hexagonal architecture, a React + TypeScript frontend built with Webpack, and the local
infrastructure defined in Docker Compose.

## Requirements

- Python 3.13 and [uv](https://docs.astral.sh/uv/)
- Node.js 24 and npm
- Docker with Docker Compose (for the containerized stack)

## Quick start

Install dependencies and run both development servers:

```bash
make install
make run
```

- Web: http://localhost:3000
- API: http://localhost:8000
- API docs: http://localhost:8000/docs

The Webpack dev server proxies `/api` to the backend, so the home page fetches its
greeting from the API.

## Docker Compose

```bash
make up      # build and start the full stack in the background
make logs    # follow container logs
make status  # show container status
make down    # stop the stack
```

Compose runs the frontend, the API (hosting every service's routes), HDL, DV,
and synthesis worker containers, PostgreSQL, Redis, MinIO, and RabbitMQ. The
signoff toolchain image is defined but its `sta-worker` service is behind the
`signoff` Compose profile so it does not start with the default stack.

### Signoff toolchain image

`api/Dockerfile.sta` builds a worker image for the signoff stages. It is not
used by the API or web builds.

- **OpenSTA** v2.2.0, built from
  `https://codeload.github.com/The-OpenROAD-Project/OpenSTA/tar.gz/refs/tags/v2.2.0`
  (sha256 `1613d87ecc947469a7d7cab65da9dd8c392cc94fc8019153c9d125c1591217b9`).
  OpenSTA is licensed GPL-3.0.
- **Sky130 HD Liberty** `sky130_fd_sc_hd__tt_025C_1v80.lib`, taken from
  OpenROAD-flow-scripts commit `7bf5a814e47c54ec6c64692b464d398184d99891`
  (sha256 `ec0e1067a35c8bf20b11e58d1e8ac53326067e4dac84a125cc1b917a3518d0d9`).
  The SkyWater PDK is licensed Apache-2.0; the file is redistributed here from
  the OpenROAD flow-scripts mirror.

The image also installs Yosys so the STA worker can convert the synthesis JSON
netlist into a gate-level Verilog netlist for OpenSTA. It installs a managed
Python 3.13 runtime and the service dependencies, so Compose can start the
worker with `python -m services.sta_service.worker`.

Rebuild and smoke-test the toolchain with:

```bash
make sta-image   # docker build -t asic-sta -f api/Dockerfile.sta api
make sta-smoke   # runs sta-smoke-test: a tiny Sky130 netlist and timing report
```

The image compiles OpenSTA from source. A clean build (`--no-cache`) took about
1 minute on an arm64 Mac and produces an 892 MB image. The STA worker runs from
the same image and is kept behind the `signoff` Compose profile:

```bash
docker compose --profile signoff up -d sta-worker
```

### PnR toolchain image

`api/Dockerfile.pnr` builds the OpenROAD image used only by the PnR worker.
It is large (the base image alone is several GB) and is not part of the API or
web builds.

- Base image `openroad/orfs:26Q4-236-g7bf5a814e`, pinned by digest
  `sha256:40bd366f13b01cfbcf1963668a3005be9e7c95e3d4f27bca338c64e74d0eaa9c`.
  The base already contains the OpenROAD and Yosys builds plus the Sky130 HD
  LEF, GDS, and Liberty files. The image exposes those files under
  `/opt/pdk/sky130A/...` instead of rebuilding `open-pdks`, which would
  duplicate the same data. The PDK is SkyWater's, licensed Apache-2.0.
- The ORFS base is published for `linux/amd64` only, so
  `FROM --platform=linux/amd64` is pinned. On an arm64 host the build and smoke
  test run under emulation.
- The only flow the worker can run is the fixed
  `api/scripts/pnr_flow.tcl` (floorplan, placement, CTS, routing, DEF output,
  and GDS merged through KLayout). Users cannot supply arbitrary Tcl. The
  pinned OpenROAD build has no GDS writer, so the flow merges the routed DEF
  with the standard-cell GDS using the base image's KLayout recipe
  (`generate_klayout_tech.py` and `def2stream.py`), as ORFS does.
- It installs a managed Python 3.13 runtime and the service dependencies, so
  Compose can start the worker with
  `python -m services.pnr_service.worker`.

```bash
make pnr-image   # docker build -t asic-pnr -f api/Dockerfile.pnr api
make pnr-smoke   # synthesizes a tiny design and requires DEF and GDS output
docker compose --profile signoff up -d pnr-worker
```

The built image is about 6.1 GB, almost entirely the pinned base. A clean build
takes about 30 seconds once the base image is present; the first pull downloads
roughly 6.1 GB.

## Developer commands

```bash
make install
make up
make down
make run
make worker
make migrate-up SERVICE=project_service
make migration-create SERVICE=project_service MESSAGE="initial schema"
make test
make lint
make logs
make status
```

## API

The API hosts every service on port 8000:

All endpoints live under `/api/v1` except `/health`. Registration, login, and the
greeting endpoint are public; every other endpoint requires `Authorization: Bearer <jwt>`.

| Method | Path                                                                 | Service  | Auth   | Description                          |
| ------ | -------------------------------------------------------------------- | -------- | ------ | ------------------------------------ |
| GET    | `/health`                                                            | all      | public | Liveness probe                       |
| GET    | `/api/v1/hello`                                                      | project  | public | Greeting for the home page           |
| POST   | `/api/v1/auth/register`                                              | auth     | public | Create an account and return a token |
| POST   | `/api/v1/auth/login`                                                 | auth     | public | Exchange credentials for a token     |
| GET    | `/api/v1/auth/me`                                                    | auth     | JWT    | Return the signed-in user            |
| GET    | `/api/v1/auth/users/lookup`                                          | auth     | JWT    | Return the user with the exact email |
| GET    | `/api/v1/auth/users`                                                 | auth     | JWT    | Return the requested users by id     |
| GET    | `/api/v1/auth/users/{user_id}`                                       | auth     | JWT    | Return the user with the id          |
| POST   | `/api/v1/projects`                                                   | project  | JWT    | Create a project                     |
| GET    | `/api/v1/projects`                                                   | project  | JWT    | List projects newest-first           |
| GET    | `/api/v1/projects/{project_id}`                                      | project  | JWT    | Return a project                     |
| POST   | `/api/v1/projects/{project_id}/modules`                              | rtl      | JWT    | Register a module                    |
| GET    | `/api/v1/projects/{project_id}/modules`                              | rtl      | JWT    | List a project's modules             |
| GET    | `/api/v1/modules/{module_id}`                                        | rtl      | JWT    | Return a module                      |
| PATCH  | `/api/v1/modules/{module_id}`                                        | rtl      | JWT    | Update a module                      |
| POST   | `/api/v1/modules/{module_id}/revisions`                              | rtl      | JWT    | Record a revision                    |
| GET    | `/api/v1/modules/{module_id}/revisions`                              | rtl      | JWT    | List a module's revisions            |
| GET    | `/api/v1/revisions`                                                  | rtl      | JWT    | Return revisions by id               |
| GET    | `/api/v1/revisions/{revision_id}`                                    | rtl      | JWT    | Return a revision                    |
| POST   | `/api/v1/revisions/{revision_id}/seal`                               | rtl      | JWT    | Seal a revision                      |
| POST   | `/api/v1/revisions/{revision_id}/artifacts`                          | rtl      | JWT    | Upload an artifact                   |
| GET    | `/api/v1/revisions/{revision_id}/artifacts`                          | rtl      | JWT    | List a revision's artifacts          |
| GET    | `/api/v1/artifacts/{artifact_id}/download`                           | rtl      | JWT    | Download an artifact                 |
| POST   | `/api/v1/handoffs`                                                   | workflow | JWT    | Create a draft handoff               |
| GET    | `/api/v1/handoffs`                                                   | workflow | JWT    | List handoffs (inbox, sent, or all)  |
| GET    | `/api/v1/handoffs/{handoff_id}`                                      | workflow | JWT    | Return a handoff and its events      |
| POST   | `/api/v1/handoffs/{handoff_id}/submit`                               | workflow | JWT    | Submit a draft handoff               |
| POST   | `/api/v1/handoffs/{handoff_id}/accept`                               | workflow | JWT    | Accept a submitted handoff           |
| POST   | `/api/v1/handoffs/{handoff_id}/reject`                               | workflow | JWT    | Reject a submitted handoff           |
| POST   | `/api/v1/handoffs/{handoff_id}/cancel`                               | workflow | JWT    | Cancel a draft or submitted handoff  |
| POST   | `/api/v1/projects/{project_id}/workspaces`                           | hdl      | JWT    | Create a workspace                   |
| GET    | `/api/v1/projects/{project_id}/workspaces`                           | hdl      | JWT    | List a project's workspaces          |
| GET    | `/api/v1/workspaces/{workspace_id}`                                  | hdl      | JWT    | Return a workspace                   |
| PATCH  | `/api/v1/workspaces/{workspace_id}`                                  | hdl      | JWT    | Update a workspace                   |
| GET    | `/api/v1/workspaces/{workspace_id}/files`                            | hdl      | JWT    | List a workspace's files             |
| POST   | `/api/v1/workspaces/{workspace_id}/files`                            | hdl      | JWT    | Create a file or directory           |
| GET    | `/api/v1/workspaces/{workspace_id}/files/{file_id}`                  | hdl      | JWT    | Return a file                        |
| PATCH  | `/api/v1/workspaces/{workspace_id}/files/{file_id}`                  | hdl      | JWT    | Update a file                        |
| DELETE | `/api/v1/workspaces/{workspace_id}/files/{file_id}`                  | hdl      | JWT    | Delete a file or directory           |
| POST   | `/api/v1/workspaces/{workspace_id}/revisions`                        | hdl      | JWT    | Create a revision snapshot           |
| GET    | `/api/v1/workspaces/{workspace_id}/revisions`                        | hdl      | JWT    | List a workspace's revisions         |
| GET    | `/api/v1/workspaces/{workspace_id}/revisions/{revision_id}`          | hdl      | JWT    | Return a revision                    |
| GET    | `/api/v1/workspaces/{workspace_id}/revisions/{revision_id}/download` | hdl      | JWT    | Download a revision ZIP              |
| GET    | `/api/v1/workspaces/{workspace_id}/download`                         | hdl      | JWT    | Download the workspace ZIP           |
| POST   | `/api/v1/workspaces/{workspace_id}/jobs`                             | hdl      | JWT    | Queue an EDA job                     |
| GET    | `/api/v1/workspaces/{workspace_id}/jobs`                             | hdl      | JWT    | List a workspace's jobs              |
| GET    | `/api/v1/jobs/{job_id}`                                              | hdl      | JWT    | Return a job with artifacts          |
| POST   | `/api/v1/jobs/{job_id}/cancel`                                       | hdl      | JWT    | Cancel a queued or running job       |
| GET    | `/api/v1/job-artifacts/{artifact_id}/download`                       | hdl      | JWT    | Download a job artifact              |
| GET    | `/api/v1/job-artifacts/{artifact_id}/waveform`                       | hdl      | JWT    | Return a VCD waveform                |

## Project structure

```text
├── api/
│   ├── main.py                # hosts every service's routes
│   ├── services/
│   │   ├── auth_service/
│   │   ├── project_service/
│   │   ├── rtl_service/       # modules, revisions, artifacts (MinIO)
│   │   ├── hdl_service/       # HDL workspaces, revisions, EDA jobs
│   │   └── workflow_service/  # handoffs between teams
│   │       ├── domains/       # Entities, value objects, domain rules
│   │       ├── apps/          # Use cases
│   │       ├── infras/        # Database, messaging, storage adapters
│   │       ├── interfaces/    # HTTP routers and schemas
│   │       ├── bootstrap.py
│   │       └── main.py
│   ├── migrations/
│   │   ├── auth_service/      # Independent Alembic environment per service
│   │   ├── project_service/
│   │   ├── rtl_service/
│   │   ├── hdl_service/
│   │   └── workflow_service/
│   └── tests/
├── web/
│   └── src/
│       ├── components/
│       ├── pages/
│       ├── hooks/
│       ├── services/
│       ├── types/
│       ├── stores/
│       └── lib/
├── docker-compose.yml
└── Makefile
```

Every service uses the same layout. Each service owns its data and its migration
history. Services communicate through APIs and asynchronous events; long-running EDA jobs
run in background workers.

## Authentication

Sign up and sign in from `/signup` and `/signin`. The auth service stores users in the
`auth` schema with Argon2id password hashes and issues signed JWT access tokens.

Every service validates the same JWT contract: HS256, `sub` set to the user UUID string,
and a required `exp` claim. The secret comes from `AUTH_SECRET_KEY`, which is shared by
all services and must be identical everywhere they run.

- `AUTH_SECRET_KEY` signs and verifies tokens. Set a unique value of at least 32 bytes
  outside local development; the built-in default is for development only.
- `AUTH_TOKEN_TTL_MINUTES` controls token lifetime (default 60).
- Passwords must be at least 8 characters.

The auth service exposes user lookups (`/api/v1/auth/users`,
`/api/v1/auth/users/lookup`, and `/api/v1/auth/users/{user_id}`) so other services can
resolve user IDs to emails without reading the `auth` schema.

## Artifacts

The RTL service stores revision artifacts in MinIO. Configure it with:

- `MINIO_ENDPOINT` (default `localhost:9000`)
- `MINIO_ACCESS_KEY` (default `asic`)
- `MINIO_SECRET_KEY` (default `asic-secret`)
- `MINIO_BUCKET` (default `asic-artifacts`)
- `MINIO_SECURE` (default `false`)
- `MAX_ARTIFACT_BYTES` (default `104857600`, 100 MiB)

Object keys are generated by the server and never exposed; downloads stream through
`/api/v1/artifacts/{artifact_id}/download`.

## HDL workspaces

The HDL service (`api/services/hdl_service/`) owns editable HDL workspaces, their
revisions, and the EDA jobs run against them. A workspace belongs to a project and
holds a tree of canonical, POSIX-style file paths (directories are explicit rows, so
empty directories survive export). Workspaces are scoped to their
project by an opaque project UUID; like the other services, every HDL endpoint requires
a JWT, and the HDL service never reads another service's tables.

### Revisions

A revision is an immutable snapshot of the workspace's files and its `top_module` and
`simulation_top_module` settings. Creating a revision copies nothing: each file is
referenced by its SHA-256 content hash, so unchanged files share one blob. A derived
`project.yaml` manifest (workspace name, top modules, and per-file hashes) is written
next to the snapshot.

Jobs always run against a revision, never against the live working copy, so results
stay reproducible after further edits. `GET /api/v1/workspaces/{workspace_id}/download`
exports the current working copy and
`GET /api/v1/workspaces/{workspace_id}/revisions/{revision_id}/download` exports a
snapshot. Both streams are ZIP archives that include the generated `project.yaml`.

### Jobs

`POST /api/v1/workspaces/{workspace_id}/jobs` accepts `COMPILE`, `SIMULATE`, or
`SYNTHESIZE` plus a `revision_id`, and queues the job on Redis (arq). A job moves
through `QUEUED` → `RUNNING` → `SUCCEEDED` | `FAILED` | `CANCELLED`; cancellation is
accepted while it is queued or running, and the worker kills the whole tool process
group. On startup the worker marks jobs left `RUNNING` by a dead worker as failed once
they are older than `HDL_JOB_STALE_SECONDS`.

Each job records the tool name and version, the exact command, its exit code, a text
log, and any artifacts. Logs and artifacts stream through
`/api/v1/job-artifacts/{artifact_id}/download`; VCD artifacts can be parsed into signals
and value changes on `/api/v1/job-artifacts/{artifact_id}/waveform`.

The workspace editor runs Compile, Simulate, and Synthesize from its **Run** menu.
Before queueing, it saves every dirty tab and reuses the latest revision when every
path, content hash, and top module already matches; otherwise it snapshots a new
revision. Results open in the workspace console, including waveforms and schematics.

### Toolchain adapters

The worker builds a `Toolchain` from four pluggable adapters in
`api/services/hdl_service/infras/eda/`:

- `IcarusCompiler` runs `iverilog -g2012` to build a `.vvp` image (COMPILE).
- `IcarusSimulator` compiles and then runs `vvp`, collecting any `.vcd` files the
  testbench writes (SIMULATE).
- `YosysSynthesizer` runs `yosys` over every `.v`/`.sv` source in the revision to emit
  a JSON netlist (SYNTHESIZE). Reading is deferred (`read_verilog -sv -defer`), so a
  module outside the synthesized hierarchy is never elaborated and its `$finish` does
  not run during synthesis.
- `NetlistsvgRenderer` renders that netlist to `schematic.svg`.

Tools run in a temporary work directory with a scrubbed environment and per-process
resource limits (`RLIMIT_CPU`, `RLIMIT_AS`, `RLIMIT_FSIZE`, `RLIMIT_NPROC`,
`RLIMIT_NOFILE`) and a wall-clock timeout.

### MinIO layout

HDL objects live in the same bucket as RTL artifacts, under keys generated by the
server:

```text
hdl/workspaces/{workspace_id}/blobs/{sha256}
hdl/workspaces/{workspace_id}/revisions/{revision_id}/project.yaml
hdl/workspaces/{workspace_id}/jobs/{job_id}/artifacts/{artifact_id}/{filename}
```

Blobs are content-addressed and shared by the working copy and every revision.

### Waveform limits

`GET /api/v1/job-artifacts/{artifact_id}/waveform` parses a VCD into JSON. Hard caps
keep one request bounded:

- 50 MiB per waveform file (`HDL_MAX_WAVEFORM_BYTES`)
- 256 signals (`HDL_MAX_WAVEFORM_SIGNALS`)
- 200 000 value changes (`HDL_MAX_WAVEFORM_CHANGES`)
- 4 096 bits maximum declared width (fixed in the parser)
- 8 MB of emitted value text (fixed in the parser)

Signals and changes beyond the caps are dropped and the response reports
`truncated: true`; a file above the byte cap is rejected with 413, and a declaration
wider than the width cap is rejected with 422.

### Configuration

- `REDIS_URL` (default `redis://localhost:6379`) — broker for the job queue.
- `HDL_QUEUE_NAME` (default `hdl-jobs`)
- `HDL_MAX_SOURCE_BYTES` (default `1048576`, 1 MiB) — largest single source file.
- `HDL_MAX_WORKSPACE_BYTES` (default `10485760`, 10 MiB) — total workspace content.
- `HDL_MAX_FILES` (default `1000`) — files and directories per workspace.
- `HDL_MAX_PATH_LENGTH` (default `512`) — reserved for path-length checks; path
  validation currently applies the fixed 512-character domain constant.
- `HDL_JOB_TIMEOUT_SECONDS` (default `300`) — wall clock per tool invocation.
- `HDL_JOB_CPU_SECONDS` (default `300`) — CPU time per tool invocation.
- `HDL_JOB_MEMORY_BYTES` (default `536870912`, 512 MiB) — address space per process.
  The netlistsvg renderer raises its own budget to at least 2 GiB because Node reserves
  a large virtual address range.
- `HDL_JOB_FSIZE_BYTES` (default `52428800`, 50 MiB) — largest file a tool may write.
- `HDL_JOB_MAX_PROCS` (default `64`) — processes per job user.
- `HDL_JOB_MAX_NOFILE` (default `256`) — open file descriptors per process.
- `HDL_JOB_STALE_SECONDS` (default `3600`) — age at which a leftover `RUNNING` job is
  failed on worker startup.
- `HDL_WORKER_MAX_JOBS` (default `2`) — concurrent jobs per worker.
- `HDL_MAX_WAVEFORM_BYTES` (default `52428800`, 50 MiB)
- `HDL_MAX_WAVEFORM_SIGNALS` (default `256`)
- `HDL_MAX_WAVEFORM_CHANGES` (default `200000`)

### Worker deployment

`docker compose up` starts a dedicated `worker` container built from
`api/Dockerfile.worker`; it bundles Icarus Verilog, Yosys, Node, and
`netlistsvg@1.0.2`. `make worker` runs the same worker on the host for local
development. The worker needs PostgreSQL, Redis, and MinIO (`DATABASE_URL`,
`REDIS_URL`, and the `MINIO_*` settings).

**Isolation limitation:** jobs are isolated only by this dedicated container plus
per-process resource limits and a scrubbed environment. There is no per-job container,
filesystem, or network namespace, and no per-job network egress control. HDL can invoke
system tasks such as `$system`, so treat uploaded HDL as trusted team input; do not
expose the worker to untrusted sources without adding sandboxing. There is also no RBAC:
any authenticated user can modify any workspace and queue jobs.

## Frontend

The SPA uses React 19, React Router, and Webpack. HDL pages are:

- `/workspaces/:workspaceId` — file tree, editor, revision history, and job launcher
- `/workspaces/:workspaceId/revisions/:revisionId` — revision manifest and download
- `/jobs/:jobId` — status, log, artifacts, waveform, and schematic

The editor is CodeMirror 6 (`codemirror`, `@codemirror/state`, `@codemirror/view`,
`@codemirror/commands`, `@codemirror/language`, `@codemirror/legacy-modes`). Verilog and
SystemVerilog files use the legacy `verilog` stream mode, which carries the IEEE 1800-2012
keywords. Saves carry the file's `version`; a stale save returns 409 and the UI surfaces
the conflict banner.

## Deliverables and stage handoffs

Stages exchange immutable deliverables rather than live service calls. Every stage
service (DV, synthesis, DFT, STA, PnR, signoff) follows this contract:

- The producing service publishes a release and writes one ZIP bundle to the shared
  MinIO bucket under `deliverables/{deliverable_id}/bundle.zip`. The bundle contains
  `deliverable.json`, `SHA256SUMS`, a generated `project.yaml`, `src/` with the
  revision sources, and `artifacts/<JOB_TYPE>/<artifact_id>/<filename>`.
- The envelope carries `contract_version`, `deliverable_kind`, `deliverable_id`,
  `project_id`, `produced_by_stage`, `source_revision_id`, `evidence`, and `bundle`
  (object key, SHA-256, and size).
- `workflow_service` stores the envelope verbatim on the handoff and validates its
  structure only. It never resolves the envelope or calls the producer.
- A stage service receives the envelope at run intake. Its worker downloads the
  bundle, verifies the SHA-256, validates every extracted path, and then runs the tool.

`HDL_REVISION` (an `hdl_service` release) is the canonical executable-RTL deliverable.
`RTL_REVISION` (an `rtl_service` Git revision) remains for externally recorded work.
The envelope, bundle layout, data model, and repeated stage-service pattern are
specified in `docs/superpowers/specs/2026-10-29-deliverable-contract-design.md`.

Publish an HDL revision and hand its release off with:

```text
POST /api/v1/workspaces/{workspace_id}/revisions/{revision_id}/publish
GET  /api/v1/workspaces/{workspace_id}/revisions/{revision_id}/release
GET  /api/v1/workspace-releases/{release_id}/download
POST /api/v1/handoffs        # deliverable_kind: "HDL_REVISION"
```

Publishing requires the latest `SUCCEEDED` job for every type in
`HDL_REQUIRED_JOB_TYPES` (default `COMPILE,SIMULATE,SYNTHESIZE`), each with a `LOG`
artifact and, for `SYNTHESIZE`, a `NETLIST`. Repeating a publish returns the same
release. `workflow_service` validates the envelope's structure and blocks submission
when required evidence is missing.

## Cross-service references

Services reference each other's records by opaque UUIDs. A project, module, revision, or
user ID is never joined across schemas: the owning service validates it through its own
API or lookups, and no foreign keys span schemas. Handoff notifications are deferred;
teams poll the handoff endpoints until notifications are implemented.

## Continuous integration

`.github/workflows/ci.yml` runs on every pull request and on pushes to `main`:

| Job    | What it does                                                                                 |
| ------ | -------------------------------------------------------------------------------------------- |
| `lint` | `uv sync`, `ruff check`, `npm ci`, `npm run lint` (`tsc --noEmit`), `npm test`, and `npm run build`. |
| `test` | Starts PostgreSQL 17, Redis, and MinIO; applies every service migration; runs `pytest` with `RUN_INTEGRATION=1`. |
| `eda`  | Manual dispatch only (`run_eda` input): installs Icarus, Yosys, and netlistsvg, then runs the real toolchain tests. |

The `test` job applies the full migration chain to an empty PostgreSQL database before
running the suites, so a migration that cannot follow its predecessor fails CI. The
integration fixtures then provision an isolated `asic_test` database and migrate every
service into it as well.

Reproduce the suite locally against the Compose services:

```bash
make up
export DATABASE_URL=postgresql+asyncpg://asic:asic@localhost:5432/asic
for service in auth_service project_service rtl_service workflow_service \
               hdl_service dv_service synthesis_service dft_service \
               sta_service pnr_service signoff_service; do
  make migrate-up SERVICE="$service"
done

cd api
RUN_INTEGRATION=1 uv run pytest
```

`TEST_DATABASE_URL` overrides the integration database (default
`postgresql+asyncpg://asic:asic@localhost:5432/asic_test`); MinIO is read from
`MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_BUCKET`, and
`MINIO_SECURE`, and Redis from `REDIS_URL`.

Run the EDA toolchain tests locally after installing `iverilog`, `yosys`, and
`netlistsvg`:

```bash
cd api
RUN_INTEGRATION=1 RUN_EDA=1 uv run pytest tests/integration/test_hdl_tools.py
```

## Migrations

Each service has its own Alembic configuration under `api/migrations/<service>/` and its
own version table. Run migrations for a service with:

```bash
make migrate-up SERVICE=auth_service
make migrate-up SERVICE=project_service
make migrate-up SERVICE=rtl_service
make migrate-up SERVICE=hdl_service
make migrate-up SERVICE=workflow_service
```

Set `DATABASE_URL` to override the database URL from `alembic.ini`.
