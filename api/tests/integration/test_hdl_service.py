import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from services.hdl_service.apps.errors import (
    DuplicatePath,
    PathConflict,
    TooManyFiles,
    WorkspaceNameConflict,
    WorkspaceTooLarge,
)
from services.hdl_service.domains.entities import (
    DeleteOutcome,
    FileKind,
    FileLanguage,
    JobStatus,
    JobType,
)
from services.hdl_service.infras.models import (
    FileModel,
    JobModel,
    WorkspaceModel,
    WorkspaceRevisionModel,
)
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
HDL_TABLES = {
    "workspaces",
    "files",
    "workspace_revisions",
    "jobs",
    "job_artifacts",
    "workspace_releases",
}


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
        assert asyncio.run(current_revision()) == "0002_create_workspace_releases"
    finally:
        command.downgrade(config, "base")

    assert asyncio.run(schema_exists("hdl")) is False
    # Restore the schema for the other integration tests sharing this database.
    command.upgrade(config, "head")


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


@pytest.fixture
async def session_factory(migrated_schema) -> AsyncIterator[async_sessionmaker]:
    """Yield a session factory against the migrated dev database."""
    engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        await engine.dispose()


async def seed_workspace_with_file(factory: async_sessionmaker) -> UUID:
    """Create a workspace with one file and return its id."""
    async with factory() as session:
        repository = SqlAlchemyHdlRepository(session, 1000, 10485760)
        workspace = await repository.add_workspace(
            uuid4(), f"workspace-{uuid4()}", None, uuid4()
        )
        await repository.add_file(
            uuid4(),
            workspace.id,
            "rtl/top.sv",
            FileKind.FILE,
            FileLanguage.SYSTEMVERILOG,
            "a" * 64,
            21,
            uuid4(),
        )
        return workspace.id


async def snapshot_in_session(factory: async_sessionmaker, workspace_id: UUID):
    """Create a revision from its own independent session."""
    async with factory() as session:
        repository = SqlAlchemyHdlRepository(session, 1000, 10485760)
        return await repository.create_revision(
            uuid4(), workspace_id, None, uuid4()
        )


@pytest.mark.asyncio
async def test_concurrent_snapshots_get_distinct_sequences(session_factory):
    workspace_id = await seed_workspace_with_file(session_factory)
    first, second = await asyncio.gather(
        snapshot_in_session(session_factory, workspace_id),
        snapshot_in_session(session_factory, workspace_id),
    )
    assert sorted([first.sequence, second.sequence]) == [1, 2]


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


def test_file_round_trip_version_conflict_and_cascade(migrated_schema) -> None:
    async def run() -> None:
        async with session_context() as session:
            repository = SqlAlchemyHdlRepository(session, 1000, 10485760)
            workspace = await repository.add_workspace(
                uuid4(), f"workspace-{uuid4()}", None, uuid4()
            )
            user_id = uuid4()
            sha256 = "a" * 64

            file = await repository.add_file(
                uuid4(),
                workspace.id,
                "rtl/top.sv",
                FileKind.FILE,
                FileLanguage.SYSTEMVERILOG,
                sha256,
                21,
                user_id,
            )
            assert file.path == "rtl/top.sv"
            assert file.version == 1
            assert file.content_sha256 == sha256

            records = await repository.list_files(workspace.id)
            assert [record.path for record in records] == ["rtl", "rtl/top.sv"]
            assert [record.kind for record in records] == [
                FileKind.DIR,
                FileKind.FILE,
            ]

            assert await repository.get_file(workspace.id, file.id) == file
            assert await repository.get_file(uuid4(), file.id) is None

            with pytest.raises(DuplicatePath):
                await repository.add_file(
                    uuid4(),
                    workspace.id,
                    "rtl/top.sv",
                    FileKind.FILE,
                    FileLanguage.SYSTEMVERILOG,
                    sha256,
                    21,
                    user_id,
                )

            updated = await repository.update_file(
                workspace.id,
                file.id,
                "rtl/top.sv",
                "b" * 64,
                30,
                FileLanguage.SYSTEMVERILOG,
                1,
                user_id,
            )
            assert updated is not None
            assert updated.version == 2
            assert updated.size_bytes == 30
            assert updated.content_sha256 == "b" * 64

            assert (
                await repository.update_file(
                    workspace.id,
                    file.id,
                    "rtl/top.sv",
                    "c" * 64,
                    10,
                    FileLanguage.SYSTEMVERILOG,
                    1,
                    user_id,
                )
                is None
            )

            directory = next(
                record for record in records if record.kind == FileKind.DIR
            )
            assert (
                await repository.delete_file(workspace.id, directory.id)
                == DeleteOutcome.NOT_EMPTY
            )
            assert (
                await repository.delete_file(workspace.id, file.id)
                == DeleteOutcome.DELETED
            )
            assert (
                await repository.delete_file(workspace.id, directory.id)
                == DeleteOutcome.DELETED
            )
            assert (
                await repository.delete_file(workspace.id, file.id)
                == DeleteOutcome.NOT_FOUND
            )

            await repository.add_file(
                uuid4(),
                workspace.id,
                "rtl/top.sv",
                FileKind.FILE,
                FileLanguage.SYSTEMVERILOG,
                sha256,
                21,
                user_id,
            )
            await session.execute(
                delete(WorkspaceModel).where(WorkspaceModel.id == workspace.id)
            )
            await session.commit()
            remaining = await session.scalar(
                select(func.count(FileModel.id)).where(
                    FileModel.workspace_id == workspace.id
                )
            )
            assert remaining == 0

    asyncio.run(run())


def test_file_limits_and_parent_file_conflict(migrated_schema) -> None:
    async def run() -> None:
        async with session_context() as session:
            user_id = uuid4()
            sha256 = "a" * 64

            limited = SqlAlchemyHdlRepository(session, 2, 10485760)
            workspace = await limited.add_workspace(
                uuid4(), f"workspace-{uuid4()}", None, user_id
            )
            await limited.add_file(
                uuid4(),
                workspace.id,
                "rtl/top.sv",
                FileKind.FILE,
                FileLanguage.SYSTEMVERILOG,
                sha256,
                1,
                user_id,
            )
            with pytest.raises(TooManyFiles):
                await limited.add_file(
                    uuid4(),
                    workspace.id,
                    "rtl/other.sv",
                    FileKind.FILE,
                    FileLanguage.SYSTEMVERILOG,
                    sha256,
                    1,
                    user_id,
                )

            sized = SqlAlchemyHdlRepository(session, 1000, 5)
            sized_workspace = await sized.add_workspace(
                uuid4(), f"workspace-{uuid4()}", None, user_id
            )
            await sized.add_file(
                uuid4(),
                sized_workspace.id,
                "big.sv",
                FileKind.FILE,
                FileLanguage.SYSTEMVERILOG,
                sha256,
                4,
                user_id,
            )
            with pytest.raises(WorkspaceTooLarge):
                await sized.add_file(
                    uuid4(),
                    sized_workspace.id,
                    "other.sv",
                    FileKind.FILE,
                    FileLanguage.SYSTEMVERILOG,
                    sha256,
                    2,
                    user_id,
                )

            repository = SqlAlchemyHdlRepository(session, 1000, 10485760)
            conflict_workspace = await repository.add_workspace(
                uuid4(), f"workspace-{uuid4()}", None, user_id
            )
            await repository.add_file(
                uuid4(),
                conflict_workspace.id,
                "rtl",
                FileKind.FILE,
                FileLanguage.VERILOG,
                sha256,
                1,
                user_id,
            )
            with pytest.raises(PathConflict):
                await repository.add_file(
                    uuid4(),
                    conflict_workspace.id,
                    "rtl/top.sv",
                    FileKind.FILE,
                    FileLanguage.SYSTEMVERILOG,
                    sha256,
                    1,
                    user_id,
                )

            escape_workspace = await repository.add_workspace(
                uuid4(), f"workspace-{uuid4()}", None, user_id
            )
            directory = await repository.add_file(
                uuid4(),
                escape_workspace.id,
                "r_tl",
                FileKind.DIR,
                None,
                None,
                0,
                user_id,
            )
            await repository.add_file(
                uuid4(),
                escape_workspace.id,
                "rXtl/top.sv",
                FileKind.FILE,
                FileLanguage.SYSTEMVERILOG,
                sha256,
                1,
                user_id,
            )
            assert (
                await repository.delete_file(escape_workspace.id, directory.id)
                == DeleteOutcome.DELETED
            )

    asyncio.run(run())


def test_rename_creates_parents_and_rejects_file_ancestor(migrated_schema) -> None:
    async def run() -> None:
        async with session_context() as session:
            repository = SqlAlchemyHdlRepository(session, 1000, 10485760)
            workspace = await repository.add_workspace(
                uuid4(), f"workspace-{uuid4()}", None, uuid4()
            )
            user_id = uuid4()
            sha256 = "a" * 64

            file = await repository.add_file(
                uuid4(),
                workspace.id,
                "rtl/top.sv",
                FileKind.FILE,
                FileLanguage.SYSTEMVERILOG,
                sha256,
                1,
                user_id,
            )
            renamed = await repository.update_file(
                workspace.id,
                file.id,
                "lib/top.sv",
                sha256,
                1,
                FileLanguage.SYSTEMVERILOG,
                1,
                user_id,
            )
            assert renamed is not None
            assert renamed.path == "lib/top.sv"
            assert [record.path for record in await repository.list_files(workspace.id)] == [
                "lib",
                "lib/top.sv",
                "rtl",
            ]

            other = await repository.add_file(
                uuid4(),
                workspace.id,
                "x.sv",
                FileKind.FILE,
                FileLanguage.VERILOG,
                sha256,
                1,
                user_id,
            )
            with pytest.raises(PathConflict):
                await repository.update_file(
                    workspace.id,
                    other.id,
                    "lib/top.sv/child.sv",
                    "b" * 64,
                    1,
                    FileLanguage.SYSTEMVERILOG,
                    1,
                    user_id,
                )

            unchanged = await repository.get_file(workspace.id, other.id)
            assert unchanged is not None
            assert unchanged.path == "x.sv"
            assert unchanged.version == 1
            assert await repository.get_file(workspace.id, file.id) is not None

    asyncio.run(run())


def test_rename_at_file_limit_conflicts(migrated_schema) -> None:
    async def run() -> None:
        async with session_context() as session:
            repository = SqlAlchemyHdlRepository(session, 2, 10485760)
            workspace = await repository.add_workspace(
                uuid4(), f"workspace-{uuid4()}", None, uuid4()
            )
            user_id = uuid4()
            file = await repository.add_file(
                uuid4(),
                workspace.id,
                "rtl/top.sv",
                FileKind.FILE,
                FileLanguage.SYSTEMVERILOG,
                "a" * 64,
                1,
                user_id,
            )

            with pytest.raises(TooManyFiles):
                await repository.update_file(
                    workspace.id,
                    file.id,
                    "lib/top.sv",
                    "a" * 64,
                    1,
                    FileLanguage.SYSTEMVERILOG,
                    1,
                    user_id,
                )

            unchanged = await repository.get_file(workspace.id, file.id)
            assert unchanged is not None
            assert unchanged.path == "rtl/top.sv"
            assert unchanged.version == 1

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


async def seed_revision(session: AsyncSession, repository: SqlAlchemyHdlRepository):
    """Create a workspace with one file and a snapshot, returning the revision."""
    user_id = uuid4()
    workspace = await repository.add_workspace(
        uuid4(), f"workspace-{uuid4()}", None, user_id
    )
    await repository.add_file(
        uuid4(),
        workspace.id,
        "rtl/top.sv",
        FileKind.FILE,
        FileLanguage.SYSTEMVERILOG,
        "a" * 64,
        21,
        user_id,
    )
    return await repository.create_revision(
        uuid4(), workspace.id, None, user_id
    )


def test_job_state_machine_transitions(migrated_schema) -> None:
    async def run() -> None:
        async with session_context() as session:
            repository = SqlAlchemyHdlRepository(session, 1000, 10485760)
            revision = await seed_revision(session, repository)
            user_id = uuid4()

            async def add_job() -> UUID:
                job = await repository.add_job(
                    uuid4(),
                    revision.workspace_id,
                    revision.id,
                    JobType.COMPILE,
                    "iverilog",
                    "top",
                    user_id,
                )
                assert job.status == JobStatus.QUEUED
                return job.id

            claimed_id = await add_job()
            claimed = await repository.claim_job(claimed_id)
            assert claimed is not None
            assert claimed.id == claimed_id
            assert claimed.status == JobStatus.RUNNING
            assert await repository.claim_job(claimed_id) is None

            assert await repository.cancel_queued_job(claimed_id) is None
            running = await repository.get_job(claimed_id)
            assert running is not None
            assert running.status == JobStatus.RUNNING

            assert await repository.finish_job(
                claimed_id, JobStatus.SUCCEEDED, "iverilog", "12.0", "iverilog top", 0, None
            )
            succeeded = await repository.get_job(claimed_id)
            assert succeeded is not None
            assert succeeded.status == JobStatus.SUCCEEDED

            assert await repository.cancel_queued_job(claimed_id) is None
            assert (
                await repository.finish_job(
                    claimed_id, JobStatus.FAILED, "iverilog", None, None, 1, "late"
                )
                is False
            )
            terminal = await repository.get_job(claimed_id)
            assert terminal is not None
            assert terminal.status == JobStatus.SUCCEEDED
            assert terminal.error_message is None

            stale_id = await add_job()
            fresh_id = await add_job()
            await repository.claim_job(stale_id)
            await repository.claim_job(fresh_id)
            cutoff = datetime.now(UTC)
            await session.execute(
                update(JobModel)
                .where(JobModel.id == stale_id)
                .values(started_at=cutoff - timedelta(hours=1))
            )
            await session.execute(
                update(JobModel)
                .where(JobModel.id == fresh_id)
                .values(started_at=cutoff + timedelta(hours=1))
            )
            await session.commit()

            assert await repository.mark_stale_jobs_failed(cutoff) == 1
            stale = await repository.get_job(stale_id)
            fresh = await repository.get_job(fresh_id)
            assert stale is not None and stale.status == JobStatus.FAILED
            assert fresh is not None and fresh.status == JobStatus.RUNNING

    asyncio.run(run())
