import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from services.hdl_service.apps.errors import WorkspaceNameConflict
from services.hdl_service.infras.models import WorkspaceRevisionModel
from services.hdl_service.infras.repository import SqlAlchemyHdlRepository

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
HDL_TABLES = {"workspaces", "files", "workspace_revisions", "jobs", "job_artifacts"}


def alembic_config() -> Config:
    """Build the hdl_service Alembic configuration."""
    path = Path(__file__).parents[2] / "migrations" / "hdl_service" / "alembic.ini"
    config = Config(path)
    config.set_main_option("sqlalchemy.url", DATABASE_URL)
    return config


async def tables_in_schema(schema: str) -> set[str]:
    """Return the table names in a schema."""
    engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            result = await connection.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = :schema"
                ),
                {"schema": schema},
            )
            return set(result.scalars().all())
    finally:
        await engine.dispose()


async def current_revision() -> str:
    """Return the revision recorded in the service's version table."""
    engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            result = await connection.execute(
                text("SELECT version_num FROM alembic_version_hdl_service")
            )
            return result.scalar_one()
    finally:
        await engine.dispose()


async def schema_exists(schema: str) -> bool:
    """Report whether a schema exists."""
    engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            result = await connection.execute(
                text(
                    "SELECT 1 FROM information_schema.schemata "
                    "WHERE schema_name = :schema"
                ),
                {"schema": schema},
            )
            return result.scalar_one_or_none() is not None
    finally:
        await engine.dispose()


def test_hdl_migration_upgrade_and_downgrade() -> None:
    config = alembic_config()

    command.upgrade(config, "head")
    try:
        assert asyncio.run(tables_in_schema("hdl")) == HDL_TABLES
        assert asyncio.run(current_revision()) == "0001_create_hdl_schema"
    finally:
        command.downgrade(config, "base")

    assert asyncio.run(schema_exists("hdl")) is False


@asynccontextmanager
async def session_context() -> AsyncIterator[AsyncSession]:
    """Yield a session against the dev database, disposing the engine afterwards."""
    engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            yield session
    finally:
        await engine.dispose()


@pytest.fixture
def migrated_schema() -> AsyncIterator[None]:
    """Migrate the hdl schema for the test and drop it afterwards."""
    config = alembic_config()
    command.upgrade(config, "head")
    try:
        yield
    finally:
        command.downgrade(config, "base")


def test_workspace_round_trip_and_unique_name(migrated_schema) -> None:
    async def run() -> None:
        async with session_context() as session:
            repository = SqlAlchemyHdlRepository(session, 1000, 10485760)
            project_id = uuid4()
            owner_id = uuid4()
            name = f"workspace-{uuid4()}"

            workspace = await repository.add_workspace(
                project_id, name, "description", owner_id
            )
            assert workspace.project_id == project_id
            assert workspace.created_by_user_id == owner_id

            detail = await repository.get_workspace(workspace.id)
            assert detail is not None
            assert detail.file_count == 0
            assert detail.revision_count == 0
            assert detail.latest_revision is None

            updated = await repository.update_workspace(
                workspace.id, name, None, "cpu_top", "cpu_tb"
            )
            assert updated.top_module == "cpu_top"
            assert updated.simulation_top_module == "cpu_tb"
            assert updated.description is None

            workspaces = await repository.list_workspaces(project_id)
            assert [item.id for item in workspaces] == [workspace.id]

            assert await repository.get_workspace(uuid4()) is None
            assert (
                await repository.update_workspace(
                    uuid4(), "missing", None, None, None
                )
                is None
            )

            with pytest.raises(WorkspaceNameConflict):
                await repository.add_workspace(project_id, name, None, owner_id)

            other_project = await repository.add_workspace(
                uuid4(), name, None, owner_id
            )
            assert other_project.name == name

    asyncio.run(run())


def test_workspace_detail_counts_manifest_files(migrated_schema) -> None:
    async def run() -> None:
        async with session_context() as session:
            repository = SqlAlchemyHdlRepository(session, 1000, 10485760)
            workspace = await repository.add_workspace(
                uuid4(), f"workspace-{uuid4()}", None, uuid4()
            )
            revision = WorkspaceRevisionModel(
                workspace_id=workspace.id,
                sequence=1,
                message=None,
                manifest={
                    "files": [
                        {
                            "path": "rtl",
                            "kind": "DIR",
                            "language": None,
                            "size_bytes": 0,
                            "sha256": None,
                        },
                        {
                            "path": "rtl/top.sv",
                            "kind": "FILE",
                            "language": "SYSTEMVERILOG",
                            "size_bytes": 412,
                            "sha256": "a" * 64,
                        },
                    ],
                    "top_module": "cpu_top",
                    "simulation_top_module": "cpu_tb",
                },
                top_module="cpu_top",
                simulation_top_module="cpu_tb",
                created_by_user_id=workspace.created_by_user_id,
            )
            session.add(revision)
            await session.commit()

            detail = await repository.get_workspace(workspace.id)
            assert detail is not None
            assert detail.revision_count == 1
            assert detail.latest_revision is not None
            assert detail.latest_revision.file_count == 1

    asyncio.run(run())
