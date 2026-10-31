import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from services.sta_service.domains.entities import RunStatus
from services.sta_service.infras.repository import SqlAlchemyStaRunRepository

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("RUN_INTEGRATION") != "1",
        reason="requires PostgreSQL; set RUN_INTEGRATION=1",
    ),
]

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+asyncpg://asic:asic@localhost:5432/asic"
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@asynccontextmanager
async def session_context() -> AsyncIterator[AsyncSession]:
    """Yield a session against the test database, disposing the engine afterwards."""
    engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            yield session
    finally:
        await engine.dispose()


@pytest.mark.anyio
async def test_run_round_trip_and_cancellation() -> None:
    async with session_context() as session:
        repository = SqlAlchemyStaRunRepository(session)
        project_id = uuid4()

        run = await repository.add(
            uuid4(),
            project_id,
            uuid4(),
            uuid4(),
            "tt_025C_1v80",
            uuid4(),
        )
        assert run.status is RunStatus.QUEUED
        assert run.version == 1

        fetched = await repository.get(run.id)
        assert fetched is not None
        assert fetched.corner == "tt_025C_1v80"
        assert [item.id for item in await repository.list_for_project(project_id)] == [
            run.id
        ]

        cancelled = await repository.cancel_queued(run.id)
        assert cancelled is not None
        assert cancelled.status is RunStatus.CANCELLED
        assert cancelled.version == 2
        assert await repository.cancel_queued(run.id) is None


@pytest.mark.anyio
async def test_sta_schema_has_no_cross_schema_foreign_keys() -> None:
    async with session_context() as session:
        query = text(
            """
            SELECT target_ns.nspname AS target_schema
            FROM pg_constraint AS foreign_key
            JOIN pg_class AS source_table ON source_table.oid = foreign_key.conrelid
            JOIN pg_namespace AS source_ns ON source_ns.oid = source_table.relnamespace
            JOIN pg_class AS target_table ON target_table.oid = foreign_key.confrelid
            JOIN pg_namespace AS target_ns ON target_ns.oid = target_table.relnamespace
            WHERE foreign_key.contype = 'f'
              AND source_ns.nspname = 'sta'
              AND target_ns.nspname <> source_ns.nspname
            """
        )
        target_schemas = (await session.execute(query)).scalars().all()

        assert target_schemas == []


@pytest.mark.anyio
async def test_resolved_inputs_round_trip() -> None:
    async with session_context() as session:
        repository = SqlAlchemyStaRunRepository(session)
        run = await repository.add(
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            "tt_025C_1v80",
            uuid4(),
        )
        assert await repository.claim_run(run.id) is not None

        inputs = {
            "netlist": {
                "path": "synthesis/netlist.json",
                "sha256": "a" * 64,
            },
            "constraints": {
                "path": "src/constraints.sdc",
                "sha256": "b" * 64,
            },
        }
        recorded = await repository.record_inputs(run.id, inputs)

        assert recorded is not None
        assert recorded.inputs == inputs
        fetched = await repository.get(run.id)
        assert fetched is not None
        assert fetched.inputs == inputs
