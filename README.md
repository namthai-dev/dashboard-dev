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

Compose runs the frontend, the API, PostgreSQL, Redis, MinIO, and RabbitMQ.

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

| Method | Path            | Description            |
| ------ | --------------- | ---------------------- |
| GET    | `/health`       | Liveness probe         |
| GET    | `/api/v1/hello` | Greeting for the home page |

## Project structure

```text
├── api/
│   ├── services/
│   │   └── project_service/
│   │       ├── domains/       # Entities, value objects, domain rules
│   │       ├── apps/          # Use cases
│   │       ├── infras/        # Database, messaging, storage adapters
│   │       ├── interfaces/    # HTTP routers and schemas
│   │       ├── bootstrap.py
│   │       └── main.py
│   ├── migrations/
│   │   └── project_service/   # Independent Alembic environment per service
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

Each service owns its data and its migration history. Services communicate through APIs
and asynchronous events; long-running EDA jobs run in background workers.

## Migrations

Each service has its own Alembic configuration under `api/migrations/<service>/`. Run
migrations for a service with:

```bash
make migrate-up SERVICE=project_service
```

Set `DATABASE_URL` to override the database URL from `alembic.ini`.
