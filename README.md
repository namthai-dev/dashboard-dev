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

Compose runs the frontend, the API (hosting every service's routes), PostgreSQL, Redis,
MinIO, and RabbitMQ.

## Developer commands

```bash
make install
make up
make down
make run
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

| Method | Path                                        | Service  | Auth   | Description                          |
| ------ | ------------------------------------------- | -------- | ------ | ------------------------------------ |
| GET    | `/health`                                   | all      | public | Liveness probe                       |
| GET    | `/api/v1/hello`                             | project  | public | Greeting for the home page           |
| POST   | `/api/v1/auth/register`                     | auth     | public | Create an account and return a token |
| POST   | `/api/v1/auth/login`                        | auth     | public | Exchange credentials for a token     |
| GET    | `/api/v1/auth/me`                           | auth     | JWT    | Return the signed-in user            |
| GET    | `/api/v1/auth/users/lookup`                 | auth     | JWT    | Return the user with the exact email |
| GET    | `/api/v1/auth/users`                        | auth     | JWT    | Return the requested users by id     |
| GET    | `/api/v1/auth/users/{user_id}`              | auth     | JWT    | Return the user with the id          |
| POST   | `/api/v1/projects`                          | project  | JWT    | Create a project                     |
| GET    | `/api/v1/projects`                          | project  | JWT    | List projects newest-first           |
| GET    | `/api/v1/projects/{project_id}`             | project  | JWT    | Return a project                     |
| POST   | `/api/v1/projects/{project_id}/modules`     | rtl      | JWT    | Register a module                    |
| GET    | `/api/v1/projects/{project_id}/modules`     | rtl      | JWT    | List a project's modules             |
| GET    | `/api/v1/modules/{module_id}`               | rtl      | JWT    | Return a module                      |
| PATCH  | `/api/v1/modules/{module_id}`               | rtl      | JWT    | Update a module                      |
| POST   | `/api/v1/modules/{module_id}/revisions`     | rtl      | JWT    | Record a revision                    |
| GET    | `/api/v1/modules/{module_id}/revisions`     | rtl      | JWT    | List a module's revisions            |
| GET    | `/api/v1/revisions`                         | rtl      | JWT    | Return revisions by id               |
| GET    | `/api/v1/revisions/{revision_id}`           | rtl      | JWT    | Return a revision                    |
| POST   | `/api/v1/revisions/{revision_id}/seal`      | rtl      | JWT    | Seal a revision                      |
| POST   | `/api/v1/revisions/{revision_id}/artifacts` | rtl      | JWT    | Upload an artifact                   |
| GET    | `/api/v1/revisions/{revision_id}/artifacts` | rtl      | JWT    | List a revision's artifacts          |
| GET    | `/api/v1/artifacts/{artifact_id}/download`  | rtl      | JWT    | Download an artifact                 |
| POST   | `/api/v1/handoffs`                          | workflow | JWT    | Create a draft handoff               |
| GET    | `/api/v1/handoffs`                          | workflow | JWT    | List handoffs (inbox, sent, or all)  |
| GET    | `/api/v1/handoffs/{handoff_id}`             | workflow | JWT    | Return a handoff and its events      |
| POST   | `/api/v1/handoffs/{handoff_id}/submit`      | workflow | JWT    | Submit a draft handoff               |
| POST   | `/api/v1/handoffs/{handoff_id}/accept`      | workflow | JWT    | Accept a submitted handoff           |
| POST   | `/api/v1/handoffs/{handoff_id}/reject`      | workflow | JWT    | Reject a submitted handoff           |
| POST   | `/api/v1/handoffs/{handoff_id}/cancel`      | workflow | JWT    | Cancel a draft or submitted handoff  |

## Project structure

```text
├── api/
│   ├── main.py                # hosts every service's routes
│   ├── services/
│   │   ├── auth_service/
│   │   ├── project_service/
│   │   ├── rtl_service/       # modules, revisions, artifacts (MinIO)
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

## Cross-service references

Services reference each other's records by opaque UUIDs. A project, module, revision, or
user ID is never joined across schemas: the owning service validates it through its own
API or lookups, and no foreign keys span schemas. Handoff notifications are deferred;
teams poll the handoff endpoints until notifications are implemented.

## Migrations

Each service has its own Alembic configuration under `api/migrations/<service>/` and its
own version table. Run migrations for a service with:

```bash
make migrate-up SERVICE=auth_service
make migrate-up SERVICE=project_service
make migrate-up SERVICE=rtl_service
make migrate-up SERVICE=workflow_service
```

Set `DATABASE_URL` to override the database URL from `alembic.ini`.
