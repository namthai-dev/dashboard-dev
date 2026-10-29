import asyncio
import os
from collections.abc import Iterator
from pathlib import Path

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL, make_url

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://asic:asic@localhost:5432/asic_test",
)
# Test modules read DATABASE_URL while they are imported, which happens after
# this conftest: point them at the isolated database, never the dev one.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

SERVICES = (
    "auth_service",
    "project_service",
    "rtl_service",
    "workflow_service",
    "hdl_service",
    "dv_service",
    "synthesis_service",
    "dft_service",
    "sta_service",
    "pnr_service",
    "signoff_service",
)


async def _create_database_if_missing(url: URL) -> None:
    """Create the test database by connecting to the maintenance database."""
    connection = await asyncpg.connect(
        user=url.username,
        password=url.password,
        host=url.host,
        port=url.port or 5432,
        database="postgres",
    )
    try:
        exists = await connection.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", url.database
        )
        if exists is None:
            await connection.execute(f'CREATE DATABASE "{url.database}"')
    finally:
        await connection.close()


@pytest.fixture(scope="session", autouse=True)
def test_database() -> Iterator[None]:
    """Provision the test database and migrate every service into it."""
    asyncio.run(_create_database_if_missing(make_url(TEST_DATABASE_URL)))
    for service in SERVICES:
        config = Config(
            Path(__file__).parents[2] / "migrations" / service / "alembic.ini"
        )
        config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
        command.upgrade(config, "head")
    yield
