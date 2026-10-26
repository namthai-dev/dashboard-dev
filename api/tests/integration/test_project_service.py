import os
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.project_service.apps.errors import ProjectNameAlreadyExists
from services.project_service.infras.repository import SqlAlchemyProjectRepository

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("RUN_INTEGRATION") != "1",
        reason="requires PostgreSQL; set RUN_INTEGRATION=1",
    ),
]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_duplicate_name_raises_and_rows_are_readable() -> None:
    engine = create_async_engine(
        os.environ.get(
            "DATABASE_URL", "postgresql+asyncpg://asic:asic@localhost:5432/asic"
        ),
        pool_pre_ping=True,
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            repository = SqlAlchemyProjectRepository(session)
            name = f"Project-{uuid4()}"
            project = await repository.add(name, None, uuid4())

            assert await repository.get_by_name(name) == project
            assert project in await repository.list_all()

            with pytest.raises(ProjectNameAlreadyExists):
                await repository.add(name, None, uuid4())
    finally:
        await engine.dispose()
