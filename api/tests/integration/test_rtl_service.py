import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from services.rtl_service.apps.errors import (
    DuplicateCommitId,
    DuplicateModuleName,
    RevisionSealed,
)
from services.rtl_service.domains.entities import ModuleStatus, RevisionStatus
from services.rtl_service.infras.repository import SqlAlchemyRtlRepository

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
    """Yield a session against the dev database, disposing the engine afterwards."""
    engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            yield session
    finally:
        await engine.dispose()


@pytest.mark.anyio
async def test_module_name_is_unique_per_project() -> None:
    async with session_context() as session:
        repository = SqlAlchemyRtlRepository(session)
        project_id = uuid4()
        name = f"module-{uuid4()}"

        await repository.add_module(project_id, name, None, uuid4())

        with pytest.raises(DuplicateModuleName):
            await repository.add_module(project_id, name, None, uuid4())


@pytest.mark.anyio
async def test_commit_id_is_unique_per_module() -> None:
    async with session_context() as session:
        repository = SqlAlchemyRtlRepository(session)
        module = await repository.add_module(uuid4(), f"module-{uuid4()}", None, uuid4())
        commit_id = f"commit-{uuid4()}"

        await repository.add_revision(module.id, commit_id, "main", [], None, uuid4())

        with pytest.raises(DuplicateCommitId):
            await repository.add_revision(module.id, commit_id, "main", [], None, uuid4())


@pytest.mark.anyio
async def test_artifact_checks_are_enforced() -> None:
    async with session_context() as session:
        repository = SqlAlchemyRtlRepository(session)
        module = await repository.add_module(uuid4(), f"module-{uuid4()}", None, uuid4())
        revision = await repository.add_revision(
            module.id, f"commit-{uuid4()}", "main", [], None, uuid4()
        )

        with pytest.raises(IntegrityError):
            await repository.add_artifact(
                uuid4(),
                revision.id,
                "empty.bin",
                "application/octet-stream",
                0,
                "a" * 64,
                f"rtl/artifacts/{uuid4()}",
                uuid4(),
            )

        with pytest.raises(IntegrityError):
            await repository.add_artifact(
                uuid4(),
                revision.id,
                "short-hash.bin",
                "application/octet-stream",
                1,
                "a" * 63,
                f"rtl/artifacts/{uuid4()}",
                uuid4(),
            )


@pytest.mark.anyio
async def test_no_cross_schema_foreign_keys() -> None:
    async with session_context() as session:
        query = text(
            """
            SELECT target_ns.nspname AS target_schema
            FROM pg_constraint AS foreign_key
            JOIN pg_class AS source_table ON source_table.oid = foreign_key.conrelid
            JOIN pg_namespace AS source_ns ON source_ns.oid = source_table.relnamespace
            JOIN pg_class AS target_table ON target_table.oid = foreign_key.confrelid
            JOIN pg_namespace AS target_ns ON target_ns.oid = target_table.relnamespace
            WHERE foreign_key.contype = 'f' AND source_ns.nspname = 'rtl'
            """
        )
        target_schemas = (await session.execute(query)).scalars().all()

        assert target_schemas
        assert all(schema == "rtl" for schema in target_schemas)


@pytest.mark.anyio
async def test_round_trip_returns_read_models() -> None:
    async with session_context() as session:
        repository = SqlAlchemyRtlRepository(session)
        project_id = uuid4()
        owner_id = uuid4()

        module = await repository.add_module(
            project_id, f"module-{uuid4()}", "description", owner_id
        )
        assert module.project_id == project_id
        assert module.owner_user_id == owner_id
        assert module.status is ModuleStatus.ACTIVE
        assert module.revision_count == 0
        assert await repository.get_module(module.id) == module

        revision = await repository.add_revision(
            module.id, f"commit-{uuid4()}", "main", ["rtl/alu.sv"], "notes", owner_id
        )
        assert revision.module_name == module.name
        assert revision.module_owner_user_id == owner_id
        assert revision.project_id == project_id
        assert revision.status is RevisionStatus.OPEN
        assert revision.source_files == ["rtl/alu.sv"]
        assert revision.artifact_count == 0

        second = await repository.add_revision(
            module.id, f"commit-{uuid4()}", "main", [], None, owner_id
        )

        artifact = await repository.add_artifact(
            uuid4(),
            revision.id,
            "alu.zip",
            "application/zip",
            10,
            "b" * 64,
            f"rtl/artifacts/{uuid4()}",
            owner_id,
        )
        assert artifact.revision_id == revision.id
        assert await repository.get_artifact(artifact.id) == artifact
        assert await repository.list_artifacts(revision.id) == [artifact]

        modules = await repository.list_modules(project_id)
        assert [module.id for module in modules] == [module.id]
        assert modules[0].revision_count == 2

        revisions = await repository.list_revisions(module.id)
        assert {item.id for item in revisions} == {revision.id, second.id}
        assert {item.id: item.artifact_count for item in revisions} == {
            revision.id: 1,
            second.id: 0,
        }

        ordered = await repository.get_revisions([second.id, revision.id, uuid4()])
        assert [item.id for item in ordered] == [second.id, revision.id]

        sealed = await repository.seal_revision(revision.id, owner_id)
        assert sealed.status is RevisionStatus.SEALED
        assert sealed.sealed_by_user_id == owner_id
        assert sealed.sealed_at is not None

        with pytest.raises(RevisionSealed):
            await repository.seal_revision(revision.id, owner_id)

        updated = await repository.update_module(
            module.id, "updated", ModuleStatus.ARCHIVED
        )
        assert updated.description == "updated"
        assert updated.status is ModuleStatus.ARCHIVED
        assert updated.revision_count == 2
