import asyncio
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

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
