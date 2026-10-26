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

| Method | Path                    | Service | Description                          |
| ------ | ----------------------- | ------- | ------------------------------------ |
| GET    | `/health`               | all     | Liveness probe                       |
| GET    | `/api/v1/hello`         | project | Greeting for the home page           |
| POST   | `/api/v1/auth/register` | auth    | Create an account and return a token |
| POST   | `/api/v1/auth/login`    | auth    | Exchange credentials for a token     |
| GET    | `/api/v1/auth/me`       | auth    | Return the signed-in user            |

## Project structure

```text
├── api/
│   ├── main.py                # hosts every service's routes
│   ├── services/
│   │   ├── auth_service/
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

## Authentication

Sign up and sign in from `/signup` and `/signin`. The auth service stores users in the
`auth` schema with Argon2id password hashes and issues signed JWT access tokens.

- `AUTH_SECRET_KEY` signs tokens. Set a unique value of at least 32 bytes outside local
  development; the built-in default is for development only.
- `AUTH_TOKEN_TTL_MINUTES` controls token lifetime (default 60).
- Passwords must be at least 8 characters.

## Migrations

Each service has its own Alembic configuration under `api/migrations/<service>/` and its
own version table. Run migrations for a service with:

```bash
make migrate-up SERVICE=project_service
make migrate-up SERVICE=auth_service
```

Set `DATABASE_URL` to override the database URL from `alembic.ini`.
