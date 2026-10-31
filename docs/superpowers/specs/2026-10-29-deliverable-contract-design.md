# Deliverable Contract and Stage Service Pattern — ADR

- **Issue:** #19 — ADR: Deliverable Contract and Stage Service Pattern
- **Date:** 2026-10-29
- **Status:** Accepted, pending implementation in #18 and the stage-service issues
- **Scope:** Design only. This document adds no runtime code.

## 1. Context

Two revision models coexist today:

- `rtl_service` revisions are Git-commit based, carry uploaded artifacts, and are the
  only revisions `workflow_service` accepts in a handoff.
- `hdl_service` revisions are executable workspace snapshots with compile, simulate,
  and synthesize jobs plus job artifacts.

Issue #18 adds publishing an HDL revision and handing it off. Every downstream stage
(DV, synthesis, DFT, STA, PnR, signoff) then needs one stable contract for what a
deliverable is, where its contents live, and how a stage service consumes it without
reading another service's tables or making a synchronous cross-service call.

This ADR fixes that contract before any stage service is built.

## 2. Decision summary

| Question | Decision |
|---|---|
| Canonical deliverable | The `hdl_service` workspace release is the canonical executable-RTL deliverable. `rtl_service` revisions remain for externally recorded Git revisions. Bridge, not replace. |
| Release model location | A new `hdl.workspace_releases` table, one row per published revision. |
| Deliverable envelope | A versioned JSON document with `deliverable_kind`, `deliverable_id`, `project_id`, `produced_by_stage`, `source_revision_id`, `evidence`, and `bundle`. |
| Bundle storage | The producer writes one immutable ZIP to the shared MinIO bucket under `deliverables/{deliverable_id}/bundle.zip` and records its SHA-256 and size. |
| Consumption | The browser relays the envelope from the producer to `workflow_service`. Stage services receive the envelope at run intake and read the bundle directly from MinIO, verifying its SHA-256. No synchronous cross-service call. |
| Evidence truth | The producing service is authoritative at publish time. `workflow_service` validates structure and blocks submission when required parts are missing. Stage services verify bundle integrity before running. |
| Stage service pattern | Every stage service repeats the tested `hdl_service` layout: own schema, migrations, JWT dependency, repository/storage/queue ports, arq worker, Compose worker service. |
| Cross-service messaging | Not required for v1. The handoff envelope is the message; RabbitMQ stays provisioned but unused. |

## 3. Terminology

| Term | Meaning |
|---|---|
| Deliverable | An immutable, published output of one stage that a later stage may consume. |
| Producer | The service that publishes a deliverable and writes its bundle. |
| Envelope | The portable JSON document that describes a deliverable and travels with a handoff. |
| Bundle | The self-contained ZIP holding sources, evidence, and artifacts. |
| Release | The producer-side record that pins a revision to an evidence snapshot and a bundle. |
| Stage service | A service that owns one ASIC stage's runs and artifacts (`dv_service`, `synthesis_service`, and so on). |

## 4. Canonical deliverable and the RTL bridge

**Decision:** `HDL_REVISION` (an `hdl.workspace_releases` row) is the canonical
executable-RTL deliverable that downstream stages consume. `RTL_REVISION` (an
`rtl.module_revisions` row) remains supported for externally recorded Git revisions and
manual artifact uploads. Both kinds coexist in the workflow; neither replaces the other.

Rationale:

- `hdl_service` is the only model that can prove executable evidence: it runs the
  tools, records versions and exit codes, and stores the resulting artifacts.
- `rtl_service` revisions are recorded metadata for work that happened outside the
  dashboard and may not be executable at all. Deleting or migrating them would lose
  traceability without adding evidence.
- Keeping both behind one envelope preserves the existing RTL handoff flow.

Consequences:

- `workflow_service` distinguishes kinds with `deliverable_kind`; it never resolves
  either kind itself.
- The browser resolves `RTL_REVISION` details through `rtl_service` and
  `HDL_REVISION` details through `hdl_service`.
- New in-product RTL authoring uses `hdl_service`. `rtl_service` is a bridge for
  externally recorded work; retiring it is a later decision, not part of this roadmap.
- DV consumes `HDL_REVISION`; each later stage consumes the previous stage's deliverable.
  No stage service reads `rtl_service`.

## 5. Deliverable envelope

### 5.1 Shape

The envelope is the same for every deliverable kind. Producers add kind-specific
content inside `evidence`.

```json
{
  "contract_version": 1,
  "deliverable_kind": "HDL_REVISION",
  "deliverable_id": "0f6f3c1e-8a1d-4a64-9d1f-2b9f0a2f6c11",
  "project_id": "3b6f9c52-1f3f-4f0e-8f4b-0b0f0a2f6c11",
  "produced_by_stage": "RTL",
  "produced_by_service": "hdl_service",
  "source_revision_id": "c2f1d0a8-4a8f-4a1d-9a52-8f0f0a2f6c11",
  "evidence": {
    "policy": {"required_job_types": ["COMPILE", "SIMULATE", "SYNTHESIZE"]},
    "revision": {
      "workspace_id": "7e5c4b3a-2f10-4a8e-9c7d-6b5a4f3e2d1c",
      "revision_id": "c2f1d0a8-4a8f-4a1d-9a52-8f0f0a2f6c11",
      "sequence": 4,
      "top_module": "counter",
      "simulation_top_module": "counter_tb",
      "manifest_sha256": "9d0e…"
    },
    "jobs": [
      {
        "job_type": "COMPILE",
        "job_id": "0b2d…",
        "status": "SUCCEEDED",
        "tool_name": "icarus",
        "tool_version": "12.0",
        "exit_code": 0
      }
    ],
    "artifacts": [
      {
        "job_id": "0b2d…",
        "artifact_id": "a91e…",
        "kind": "LOG",
        "filename": "log.txt",
        "sha256": "84c1…",
        "size_bytes": 2048,
        "bundle_path": "artifacts/COMPILE/a91e…/log.txt"
      }
    ]
  },
  "bundle": {
    "object_key": "deliverables/0f6f3c1e-8a1d-4a64-9d1f-2b9f0a2f6c11/bundle.zip",
    "sha256": "f3a9…",
    "size_bytes": 1048576,
    "content_type": "application/zip"
  },
  "created_by_user_id": "1a2b…",
  "created_at": "2026-10-29T12:00:00Z"
}
```

The example shows one entry in `jobs` and `artifacts` for brevity. A real
`HDL_REVISION` envelope lists one job entry per required job type and every artifact
of every selected job.

### 5.2 Field rules

| Field | Rule |
|---|---|
| `contract_version` | Integer. Starts at `1`; consumers reject unknown versions. |
| `deliverable_kind` | `RTL_REVISION` or `HDL_REVISION` in this increment. Future kinds follow `<STAGE>_RESULTS`. |
| `deliverable_id` | Producer-owned UUID. For `HDL_REVISION` it is the release ID, not the revision ID. |
| `project_id` | Opaque project UUID copied from the producer's owning workspace or module. Required on every new handoff; NULL only on legacy `RTL_REVISION` rows that predate this contract. |
| `produced_by_stage` | One of `RTL`, `DV`, `SYNTHESIS`, `DFT`, `STA`, `PNR`, `SIGNOFF`. |
| `produced_by_service` | Service name that minted the envelope, for example `hdl_service`. |
| `source_revision_id` | The producer's immutable source snapshot: `hdl.workspace_revisions.id` or `rtl.module_revisions.id`. |
| `evidence` | Producer-defined JSONB. Opaque to `workflow_service`; consumers read only what they require. |
| `bundle` | `null` only for `RTL_REVISION`; required for `HDL_REVISION`. |
| `created_by_user_id` | User who published. |
| `created_at` | Publish time, UTC. |

`deliverable_id` and `source_revision_id` are deliberately different. A release is the
immutable handoff artifact; the revision is the workspace snapshot it was built from.
Later releases of a workflow (if ever allowed) could reference the same revision with
different evidence policies without rewriting history.

### 5.3 Evidence rules

`evidence` is producer-specific, but every producer must include:

- `policy`: what the producer required before publishing.
- `items`: at least one succeeded unit of work with tool name, tool version, and exit
  code. For HDL this is `jobs`.
- `artifacts`: every referenced artifact with its SHA-256 and its path inside the bundle.

For an HDL release, `evidence.revision.manifest_sha256` is the SHA-256 of the generated
`project.yaml` bytes. It pins the exact source manifest the release was built from,
independently of the bundle hash.

The evidence is a snapshot. Later jobs, artifact uploads, or workspace edits never
change a published envelope.

### 5.4 Bundle rules

- One ZIP per deliverable, written once by the producer and never updated.
- `bundle.sha256` is the SHA-256 of the ZIP bytes; `bundle.size_bytes` is its length.
- `bundle.object_key` is generated by the producer and never accepted from a client.
- Consumers must verify size and SHA-256 before using any bundle content.

## 6. Producing an HDL release

### 6.1 Release model

The release lives in a new table, not on `hdl.workspace_revisions`.

Rationale:

- Revisions are snapshots of authored content; releases are evidence-bearing
  publication records. They have different lifetimes and different owners.
- Publishing is idempotent and must not mutate an immutable revision.
- A separate table keeps publication fields out of every revision read and leaves room
  for a future policy change without rewriting snapshot rows.

The one-to-one constraint is deliberate for v1: one revision has at most one release.
A new publication attempt after further changes requires a new revision.

### 6.2 `hdl.workspace_releases`

| Column | Type | Constraints |
|---|---|---|
| `id` | uuid | PK |
| `workspace_id` | uuid | NOT NULL, FK `hdl.workspaces(id)` `ON DELETE CASCADE` |
| `revision_id` | uuid | NOT NULL, UNIQUE, FK `hdl.workspace_revisions(id)` `ON DELETE CASCADE` |
| `policy` | jsonb | NOT NULL |
| `evidence` | jsonb | NOT NULL |
| `bundle_object_key` | varchar(512) | NOT NULL, UNIQUE |
| `bundle_sha256` | varchar(64) | NOT NULL, check `length = 64` |
| `bundle_size_bytes` | bigint | NOT NULL, check `> 0` |
| `published_by_user_id` | uuid | NOT NULL |
| `published_at` | timestamptz | NOT NULL, server default `now()` |

Index `(workspace_id, published_at DESC)`.

Rows are append-only. No endpoint updates or deletes a release.

### 6.3 Required evidence policy

The required job types are configurable with
`HDL_REQUIRED_JOB_TYPES` (default `COMPILE,SIMULATE,SYNTHESIZE`). The resolved policy is
written into `policy` and copied into the envelope so the decision is auditable.

Publishing:

1. Loads the revision and verifies it belongs to the workspace.
2. Returns the existing release unchanged when one exists (idempotent).
3. For every required job type, selects the latest `SUCCEEDED` job for the revision
   (latest by `finished_at`, then `created_at`). A missing type blocks publication with
   `409` naming the missing types.
4. Requires a `LOG` artifact for every selected job and a `NETLIST` artifact for
   `SYNTHESIZE`. `VCD` and `SCHEMATIC` artifacts are recorded when present but not
   required: a simulation may legitimately finish without dumping a waveform.
5. Builds the bundle, uploads it, then inserts the release row. If the row insert
   fails, the orphaned object is left in place; object keys are unique and harmless.

The policy is server-side, not a publish-request parameter. A submitter cannot drop
`SIMULATE` to bypass evidence. Different evidence policies per handoff are a later
concern.

### 6.4 Bundle layout

```text
deliverable.json                                  # the envelope
SHA256SUMS                                        # "<sha256>  <path>" per file
project.yaml                                      # generated HDL manifest
src/<workspace path>                              # revision files, original paths
artifacts/<JOB_TYPE>/<artifact_id>/<filename>     # every artifact of every selected job
```

Sources live under `src/` so a user-authored `deliverable.json` or `SHA256SUMS` can
never collide with the bundle metadata. Artifact directories include the artifact ID so
duplicate filenames from different jobs remain distinct. `SHA256SUMS` lists every file
in the bundle except itself, in `<sha256>  <path>` form.

`deliverable.json` carries the envelope with `bundle.object_key` and
`bundle.content_type`, but omits `bundle.sha256` and `bundle.size_bytes`. Those two
values describe the archive that contains this file and cannot appear inside it
without an impossible self-reference. The release record, the API response, and the
handoff envelope are authoritative for them; a consumer verifies the downloaded bytes
against the intake envelope, then checks that `deliverable.json` agrees on
`deliverable_kind`, `deliverable_id`, `project_id`, `source_revision_id`, and
`evidence`.

The bundle is assembled in a threadpool into a spooled temporary file, bounded by
`HDL_PUBLISH_MAX_BUNDLE_BYTES` (default `268435456`, 256 MiB). A larger bundle returns
`413`. Bundle assembly does not run as a background job: the workspace and per-file
caps keep the work bounded.

### 6.5 API

```text
POST /api/v1/workspaces/{workspace_id}/revisions/{revision_id}/publish
GET  /api/v1/workspaces/{workspace_id}/revisions/{revision_id}/release
GET  /api/v1/workspace-releases/{release_id}/download
```

- `POST` returns `201` on first publication and `200` for an idempotent repeat. `404`
  for an unknown workspace or revision, `409` for missing evidence, `413` for an
  oversized bundle, `502` when MinIO is unavailable.
- `GET .../release` returns the release or `404`.
- `GET /workspace-releases/{id}/download` streams the bundle through the API with
  `Content-Disposition: attachment`.

The release response exposes the envelope, including `bundle.object_key`, because that
key is how the envelope reaches a downstream stage. MinIO itself stays private, and
reads still go through a service API or a stage worker.

## 7. Handoffs and consumption

### 7.1 `workflow.handoffs`

| Column | Change |
|---|---|
| `deliverable_kind` | New `varchar(32)`, NOT NULL, default `RTL_REVISION`, check `IN ('RTL_REVISION', 'HDL_REVISION')`, indexed. |
| `revision_id` → `deliverable_id` | Renamed; same UUID type. Existing rows keep their value. |
| `project_id` | New `uuid` NULL. Required by the API for every new handoff; NULL only on legacy rows that predate the contract. |
| `deliverable` | New `jsonb` NOT NULL default `'{}'`. Holds the envelope minus the values already in columns: `contract_version`, `produced_by_stage`, `produced_by_service`, `source_revision_id`, `evidence`, `bundle`, `created_by_user_id`, and `created_at`. |

The active-submission unique index becomes
`(deliverable_id, receiver_user_id) WHERE status = 'SUBMITTED'`.

`workflow_service` never interprets `deliverable`. It validates that required sections
exist, stores it verbatim, and returns it.

Migration compatibility:

- Existing rows are backfilled with `deliverable_kind = 'RTL_REVISION'` and
  `deliverable_id = revision_id`. `project_id` stays NULL for them.
- `POST /handoffs` continues to accept `revision_id` as a deprecated alias for
  `deliverable_id` when kind is `RTL_REVISION`. Responses mirror `revision_id` for
  `RTL_REVISION` so the current inbox and detail UI keep working until it migrates.
- New `HDL_REVISION` handoffs must send `deliverable_id`, `project_id`, and
  `deliverable`. New `RTL_REVISION` handoffs must send `project_id`; they need no
  bundle.

### 7.2 Validation in `workflow_service`

This service cannot call `hdl_service`, so it validates structure, not truth:

- `HDL_REVISION` requires a non-empty `evidence`, `evidence.policy`, a `SUCCEEDED` job
  for every type in `evidence.policy.required_job_types`, `bundle.object_key`, 64-hex
  `bundle.sha256`, and a positive `bundle.size_bytes`.
- `RTL_REVISION` requires `project_id` but no bundle; `deliverable` may be empty.
  Legacy rows without `project_id` remain readable.
- Creation rejects a malformed envelope with `422`.
- Submission re-checks completeness and returns `409` when the stored envelope is
  incomplete. Drafts are allowed to exist with incomplete envelopes so an operator can
  see what is missing.
- Acceptance re-checks completeness of the stored snapshot and then applies the
  existing `SUBMITTED → ACCEPTED` rule.

Deliverable truth is established by the producer at publish time and re-established by
the consuming stage worker, which verifies the bundle before running.

### 7.3 How a stage receives a deliverable

```text
hdl_service                    Browser                     workflow_service
    │                             │                              │
    │── publish ──► release       │                              │
    │<── envelope ────────────────│                              │
    │                             │── create handoff (envelope) ─►│
    │                             │                     store snapshot
    │                             │◄── receiver accepts ─────────│
    │                             │                              │
    │                             │── create run (envelope) ──► stage_service
    │                             │                              │── read bundle (MinIO)
    │                             │                              │── verify SHA-256
    │                             │                              │── enqueue worker
```

The browser is the transport between services. There is no service-to-service HTTP
call and no shared table. This is the same trust model as the existing opaque
`project_id` references: the stage service validates the envelope's shape, kind, SHA,
and bundle contents; it cannot prove which user minted it, and it does not need to for
v1 because every authenticated user is already trusted with every workspace.

## 8. Bundle storage and consumption

- The shared MinIO bucket and `MINIO_*` settings stay as they are.
- The bundle key is `deliverables/{deliverable_id}/bundle.zip`, in one
  service-independent namespace so consumers do not need to know the producer's
  internal layout.
- Producers may keep their own private objects under their service prefix; only
  `deliverables/` is part of the cross-service contract.
- A consumer stages the bundle into `tempfile.mkdtemp`, verifies `sha256` and
  `size_bytes`, then unzips. Every extracted path is validated with the same canonical
  path rules `hdl_service` uses; `..`, absolute paths, backslashes, and symlinks are
  rejected.
- Consumers read only `src/`, `deliverable.json`, and the artifact paths they need.
  They never resolve `source_revision_id` through the producer's API.
- Bundles are immutable and are not garbage-collected in this increment.

## 9. Stage service pattern

Every stage service repeats this structure. It is the existing `hdl_service` layout,
not a new abstraction.

```text
services/<stage>_service/
├── domains/            # Run, RunStatus, ArtifactKind, invariants
├── apps/               # intake, list/get, cancel, publish use cases; ports
├── infras/             # models, repository, database, storage, queue, eda adapters
├── interfaces/http/    # router, schemas, dependencies (JWT, ports)
├── settings.py
├── bootstrap.py
├── main.py
└── worker.py
```

### 9.1 Ownership

| Area | Rule |
|---|---|
| Schema | One PostgreSQL schema per service (`dv`, `synthesis`, `dft`, `sta`, `pnr`, `signoff`). |
| Migrations | `api/migrations/<stage>_service/` with its own `alembic.ini` and version table. |
| Data | `project_id` and upstream deliverable IDs are opaque UUIDs with indexes, never foreign keys across schemas. |
| Code | No imports from another service. JWT verification and the MinIO adapter are copied, matching the `hdl_service` precedent. |
| Queue | One Redis queue per stage, for example `dv-jobs`. |
| Worker | One worker process and one Compose service per stage. |
| HTTP | Routes mounted in `api/main.py` under `/api/v1`. |

### 9.2 Core tables

```text
<stage>.runs
  id uuid PK
  project_id uuid NOT NULL
  upstream_kind varchar(32) NOT NULL
  upstream_deliverable_id uuid NOT NULL
  upstream_bundle_sha256 varchar(64) NOT NULL
  deliverable jsonb NOT NULL          # the upstream envelope, verbatim
  status varchar(16) NOT NULL          # QUEUED | RUNNING | SUCCEEDED | FAILED | CANCELLED
  tool_name varchar(50) NOT NULL
  tool_version varchar(200) NULL
  command text NULL
  exit_code integer NULL
  error_message text NULL
  settings jsonb NOT NULL
  result jsonb NULL
  created_by_user_id uuid NOT NULL
  created_at timestamptz NOT NULL
  started_at timestamptz NULL
  finished_at timestamptz NULL

<stage>.run_artifacts
  id uuid PK
  run_id uuid NOT NULL FK <stage>.runs(id) ON DELETE CASCADE
  kind varchar(16) NOT NULL
  filename varchar(255) NOT NULL
  content_type varchar(255) NOT NULL
  size_bytes bigint NOT NULL
  sha256 varchar(64) NOT NULL
  object_key varchar(512) NOT NULL UNIQUE
  created_at timestamptz NOT NULL
```

Stages that hand off add `<stage>.releases` with the same shape and rules as
`hdl.workspace_releases`: immutable evidence, bundle key/SHA/size, publisher, timestamp,
and a unique producer-side reference.

### 9.3 Run intake

A stage run's request carries the deliverable envelope from an accepted handoff:

1. Reject a kind that is not the stage's expected upstream kind (`422`).
2. Require `project_id`, `source_revision_id`, `bundle.sha256`, and
   `bundle.object_key` (`422`).
3. Copy the envelope verbatim into the run's `deliverable` column so the run remains
   explainable even if the handoff changes later.
4. Insert a `QUEUED` run, then enqueue `run_<stage>_job` with the run UUID as the arq
   job ID. On enqueue failure, mark the run `FAILED` and return `502`.

Intake does not download or inspect the bundle; that happens in the worker, off the
request path.

### 9.4 Worker

The worker repeats the proven job lifecycle:

1. Claim with `UPDATE … SET status = 'RUNNING', started_at = now() WHERE id = :id AND
   status = 'QUEUED' RETURNING …`.
2. Download the bundle, verify size and SHA-256, extract to
   `tempfile.mkdtemp()`, and validate every path.
3. Verify `deliverable.json` matches the intake record: kind, deliverable ID, project
   ID, and bundle SHA.
4. Run the stage's tool adapters in a scrubbed environment with `RLIMIT_CPU`,
   `RLIMIT_AS`, `RLIMIT_FSIZE`, `RLIMIT_NPROC`, `RLIMIT_NOFILE`, a wall-clock timeout,
   and process-group kills.
5. Upload artifacts to `<stage>/runs/{run_id}/artifacts/{artifact_id}/{filename}` and
   record rows.
6. Finish with conditional updates on `status = 'RUNNING'` so cancellation is never
   overwritten.
7. On startup, fail runs left `RUNNING` by a dead worker past `<STAGE>_RUN_STALE_SECONDS`.

### 9.5 Settings and deployment

Each service adds, in addition to the shared database, JWT, and MinIO settings:

- `REDIS_URL` and `<STAGE>_QUEUE_NAME`.
- `<STAGE>_RUN_TIMEOUT_SECONDS`, `<STAGE>_RUN_CPU_SECONDS`,
  `<STAGE>_RUN_MEMORY_BYTES`, `<STAGE>_RUN_FSIZE_BYTES`, `<STAGE>_RUN_MAX_PROCS`,
  `<STAGE>_RUN_MAX_NOFILE`, `<STAGE>_RUN_STALE_SECONDS`.

v1 keeps the one shared MinIO bucket; no stage needs its own bucket setting.

Deployment additions per stage:

- `api/Dockerfile.<stage>-worker` with that stage's EDA toolchain.
- A `<stage>-worker` Compose service using the shared database, Redis, and MinIO.
- `make worker-<stage>` and `make migrate-up SERVICE=<stage>_service`.

### 9.6 Testing expectations

Every stage service adds:

- Unit tests for intake validation, claim races, conditional terminal updates, path
  traversal rejection, and SHA mismatch.
- HTTP tests with fake repository, storage, and queue through dependency overrides.
- Integration tests (skipped unless `RUN_INTEGRATION=1`) for migrations and a real
  toolchain run (additionally `RUN_EDA=1`).
- A bundle round-trip test that consumes a fixture envelope produced by
  `hdl_service`.

## 10. Data and API changes introduced by this contract

| Service | Change |
|---|---|
| `hdl_service` | New `hdl.workspace_releases` table and migration; publish use case; release endpoints; bundle assembly. |
| `workflow_service` | `deliverable_kind`, `deliverable_id`, `project_id`, `deliverable` on `handoffs`; envelope validation; compatibility alias. |
| Each stage service | New `<stage>` schema, `runs`, `run_artifacts`, optional `releases`, migration, queue, worker. |
| `api/main.py` | Registers each stage router. |
| `docker-compose.yml` | Adds one worker service per stage. |
| `Makefile` | Adds per-stage worker and migration targets as stages land. |

Existing `RTL_REVISION` handoff rows remain readable; new RTL handoffs must supply
`project_id`, and all new handoffs carry a deliverable envelope.

## 11. Trust, security, and integrity

- **Evidence truth** belongs to the producer. `workflow_service` checks structure only.
- **Bundle integrity** is verified by SHA-256 in the consumer before execution.
- **Object keys** are opaque and server-generated. Envelope object keys are visible to
  authenticated users; MinIO is not exposed to browsers, and downloads still go through
  a service API or a trusted worker.
- **Path safety**: every consumer re-validates archive paths before writing them.
- **Isolation limitation** is unchanged: the stage worker container, resource limits,
  and a scrubbed environment are the sandbox. EDA tools and HDL remain trusted team
  input.
- **RBAC** does not exist yet; any authenticated user can read a handoff envelope and
  start a stage run. This matches the current workspace model and is documented as a
  known limitation.

## 12. Failure modes

| Failure | Behavior |
|---|---|
| Publish with missing evidence | `409` naming the missing job types; no bundle written. |
| Publish twice | Second call returns the existing release with `200`. |
| Bundle upload fails | `502`; no release row is written. |
| Release row insert fails after upload | Orphaned bundle object remains; no release is visible. |
| Handoff submitted without envelope sections | `409`; draft remains. |
| Stage worker finds a SHA mismatch | Run `FAILED` with an integrity error; nothing executes. |
| Bundle exceeds the stage's disk/time budget | Run `FAILED`; temporary directory removed. |
| Worker dies mid-run | Run stays `RUNNING` until the startup stale sweep fails it. |
| Handoff references an older release | Envelope snapshot is authoritative; the stage runs exactly what was accepted. |

## 13. Rejected alternatives

| Alternative | Why rejected |
|---|---|
| Make `rtl_service` revisions canonical | They carry no executable evidence; downstream stages would need to trust Git metadata alone. |
| Put release fields on `hdl.workspace_revisions` | Mutates publication state into the snapshot table and couples every revision read to publication concerns. |
| Store the bundle only as references to producer artifacts | A consumer would need the producer's object layout and would break when the producer changes; a self-contained bundle is the contract. |
| Synchronous `workflow → hdl` or `stage → hdl` calls | Violates service boundaries and couples runtime availability of every stage to the producer's API. |
| Event bus delivery of envelopes | No stage service needs push delivery yet; the handoff is already a durable, user-mediated record. RabbitMQ remains provisioned for later orchestration. |
| One universal worker image | Each stage needs a different EDA toolchain; separate images keep deployability and dependency isolation. |
| Per-handoff evidence policy | Lets a submitter weaken the gate; the producer-side policy is auditable. Revisit when flow configuration (#28–#30) can own policy. |

## 14. Confirmed follow-up order

The roadmap order is confirmed. The contract is implemented first, then stages consume
it in upstream-to-downstream order.

| Order | Issues | Notes |
|---|---|---|
| 1 | #18 | Implements this contract: publish, release table, bundle, workflow envelope, UI. Must precede any stage service. |
| 2 | #20–#24 | DV consumes `HDL_REVISION`. |
| 3 | #25–#27 | Synthesis consumes the DV result deliverable. |
| 4 | #28–#30 | Flow configuration and gates, once DV and synthesis handoffs exist. |
| 5 | #31, #32–#33 | OpenSTA/Sky130 image in parallel with DV; DFT records engineer-provided evidence. |
| 6 | #34–#36 | STA consumes the DFT deliverable; requires #31. |
| 7 | #37–#40 | PnR consumes the STA deliverable; #38 image requires #31 and precedes #39. |
| 8 | #41–#42 | Signoff checklist, tapeout gate, and end-to-end traceability. |

Sequencing rules from the roadmap still apply: publish before consuming, service
intake → execution → UI → publish/handoff within each stage, and no stage skeleton
before its upstream can publish.

## 15. Consequences

- Issue #18 is larger than a simple publish flag: it adds a release table, a bundle
  format, envelope storage in `workflow_service`, and UI.
- `workflow_service` becomes the durable holder of opaque deliverable envelopes. It
  grows no stage logic.
- Every stage service owns a copy of the JWT and MinIO adapters. This duplication is
  deliberate and preserves independent deployability.
- The `deliverables/` MinIO namespace is now a cross-service contract; producers may
  not change the bundle layout without a contract version bump.
- Legacy `RTL_REVISION` handoffs remain readable; they are not consumable by stage
  services because they have no bundle.

## 16. Out of scope

- Implementing #18 or any stage service.
- Schema changes in this increment.
- Notifications, real-time streaming, audit UI, or RBAC.
- Automated DFT/ATPG, multi-corner STA, and multi-seed regressions.
- Bundle retention, garbage collection, or re-signing.
- Retiring `rtl_service`.

## 17. Decision: SIGNOFF completes through an explicit approval signal

**Decision:** `SIGNOFF` is the only stage with no deliverable and no handoff, so it
cannot be derived from accepted handoffs. After `signoff_service` approves tapeout,
the signoff page relays a signoff approval envelope to
`POST /api/v1/projects/{project_id}/flow/signoff-approval`. The envelope carries the
project id, the accepted `PNR_RESULT` handoff id it covers, the approved checklist
id, the approving user id, and the approved timestamp. `workflow_service` validates
the envelope structurally, rejects it unless the named handoff is an accepted
`PNR_RESULT` for the project, and stores it in its own
`workflow.signoff_approvals` table. `flow_status` marks `SIGNOFF` `SUCCEEDED` only
when an approval row exists and the stage's configured dependencies are already
accepted; otherwise the stage stays `BLOCKED` and its blockers are unchanged. Every
other stage remains handoff-derived.

Rationale:

- `flow_status` is derived from accepted handoffs, and SIGNOFF has no downstream
  deliverable to accept. Without a completion signal the dashboard can never show
  a project as finished, so the flow panel contradicts the signoff page.
- The approval travels through the browser like every other deliverable envelope.
  `workflow_service` neither calls `signoff_service` synchronously nor reads its
  tables, preserving service boundaries and independent deployability.
- Persisting the approval in `workflow_service` keeps the flow-status read local and
  idempotent, and records which PnR handoff and checklist the approval covers.
- Requiring an accepted PnR handoff, and re-checking the stage's blockers before
  flipping it, prevents an early or replayed approval from outrunning the flow.

Consequences:

- `workflow_service` gains a second write path (`signoff_approvals`) and one more
  migration; `signoff_approvals` is copied as a whole if the service is extracted.
- The signoff page records the approval after a successful tapeout approval and
  reloads the flow so the panel reflects the completed stage.
- An approval is recorded once per project; repeated calls leave the first row
  unchanged.

## 18. Decision: stage runs record the inputs they actually consumed

**Decision:** Every STA and PnR run records the exact upstream files its worker
resolved on the run row (`sta.runs.inputs`, `pnr.runs.inputs`, both JSONB):

```json
{
  "netlist":     { "path": "synthesis/netlist.json", "sha256": "<64 hex>" },
  "constraints": { "path": "src/constraints.sdc",    "sha256": "<64 hex>" },
  "top_module":  "counter"
}
```

`top_module` is present for PnR only. Paths are relative to the verified deliverable
bundle, and each SHA-256 is computed from the extracted bytes at execution time before
the worker consumes the file. `sta.runs.netlist_artifact_id` and
`sta.runs.constraints_artifact_id` — nullable opaque references that nothing ever
resolved — are dropped by migration `0004_sta_resolved_inputs`.

Publishing re-extracts the upstream bundle, verifies the bundle SHA-256 as before, then
requires every recorded input to exist at its recorded path with its recorded digest.
PnR additionally re-reads `project.yaml` and requires its `top_module` to match. A
mismatch is a `409`. The verified inputs are copied into `evidence.inputs` of the
published envelope.

Rationale:

- The bundle, not an artifact id owned by another service, is the unit a consumer can
  verify. Recording bundle-relative paths plus digests makes the claim checkable
  without a cross-service call.
- Dropping the unused id columns removes a reference that looked authoritative but was
  never populated or resolved.
- Failing publish on a mismatch prevents a release from claiming inputs the immutable
  bundle no longer contains.

Consequences:

- A run that fails before resolving a netlist or constraints leaves `inputs` null and
  cannot be published.
- The STA and PnR run pages show the netlist and constraints paths and digests, plus
  the top module for PnR.
