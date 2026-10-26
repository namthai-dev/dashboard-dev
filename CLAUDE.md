# CLAUDE.md

Project instructions for Claude Code when working in this repository.

## Project

ASIC Design Flow Dashboard: a web application for managing and tracking the complete
ASIC design flow, from RTL development to tapeout. Each design team monitors progress,
executes EDA flows, publishes deliverables, and hands validated results to downstream
teams.

## ASIC Design Stages

1. RTL Design
2. Design Verification (DV)
3. Logic Synthesis
4. Design for Test (DFT)
5. Static Timing Analysis (STA)
6. Place and Route (PnR)
7. Signoff and Tapeout

Stages support configurable dependencies, parallel execution, and iterative feedback
loops. Handoffs between stages enforce configured dependencies and validate inputs and
outputs before they are accepted.

## Technology Stack

| Layer            | Technology                                          |
| ---------------- | --------------------------------------------------- |
| Backend          | Python 3.13, uv, FastAPI, SQLAlchemy, Alembic        |
| Frontend         | React, TypeScript, Webpack, npm, shadcn/ui           |
| Database         | PostgreSQL                                          |
| Cache            | Redis                                               |
| Artifact storage | MinIO                                               |
| Messaging        | RabbitMQ or NATS JetStream                          |
| Deployment       | Docker Compose                                      |

Use compatible stable versions of all dependencies. Add Python packages with
`uv add`, never `pip install`.

## Repository Structure

```text
asic-dashboard/
├── api/
│   ├── services/
│   │   ├── auth_service/
│   │   ├── project_service/
│   │   ├── rtl_service/
│   │   ├── dv_service/
│   │   ├── synthesis_service/
│   │   ├── dft_service/
│   │   ├── sta_service/
│   │   ├── pnr_service/
│   │   ├── signoff_service/
│   │   └── workflow_service/
│   ├── migrations/
│   ├── tests/
│   ├── pyproject.toml
│   └── uv.lock
├── web/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── hooks/
│   │   ├── services/
│   │   ├── types/
│   │   ├── stores/
│   │   └── lib/
│   ├── package.json
│   └── webpack.config.js
├── docker-compose.yml
├── Makefile
└── README.md
```

## Backend Architecture

Every API service follows Domain-Driven Design (DDD) and Hexagonal Architecture:

```text
service/
├── domains/       # Entities, value objects, domain rules, events
├── apps/          # Use cases, commands, queries, ports
├── infras/        # Database, messaging, storage, EDA adapters
├── interfaces/    # HTTP routers, request/response schemas
├── bootstrap.py
└── main.py
```

Service boundaries are strict:

- Services must be independently deployable and extractable as microservices.
- Do not import another service's internal code.
- Do not read or write another service's tables.
- Each service owns its data and exposes APIs or publishes events.
- Communicate across services with asynchronous pub/sub events only.
- Run long-running EDA jobs in background workers, never inside HTTP request handlers.

## Database and Migrations

- PostgreSQL, with clear service-level data ownership.
- Each service has its own Alembic configuration, migration history, and version table.
- Keep migration environments independent to support future service extraction.
- Use SQLAlchemy for persistence and Alembic for schema changes.

## Core Dashboard Features

- Global project and flow status dashboard.
- Dedicated dashboard for each design team.
- Track modules, revisions, EDA runs, logs, metrics, and artifacts.
- Publish deliverables and initiate handoffs between stages.
- Validate inputs and outputs before accepting handoffs.
- Track run status: queued, running, succeeded, failed, cancelled.
- Maintain full traceability from source revision to final signoff.
- Support access control, audit logs, notifications, and failure alerts.

## Infrastructure

- Define all infrastructure in the root `docker-compose.yml`.
- Do not create an `infra/` directory.
- Compose runs the frontend, API services, workers, PostgreSQL, Redis, MinIO, and the
  message broker.

## Developer Commands

The root `Makefile` provides:

```bash
make install
make up
make down
make run
make migrate-up SERVICE=dv_service
make migration-create SERVICE=dv_service MESSAGE="initial schema"
make test
make lint
make logs
make status
```

## Working Conventions

- Work incrementally: small steps, validate each one before moving on.
- Read a file before editing it.
- Identify root causes before fixing; prove bugs with a reproduction or failing test.
- No over-engineering, no defensive fallbacks for states the type system already rules out.
- Catch only specific exceptions you can handle; never swallow errors.
- Match existing project conventions and run the formatter and linter.
- Add regression tests for fixes.
