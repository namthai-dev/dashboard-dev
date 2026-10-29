import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from services.workflow_service.domains.handoff import (
    DeliverableKind,
    Handoff,
    HandoffEvent,
    HandoffEventType,
    HandoffStatus,
    TransitionResult,
)
from services.workflow_service.infras.models import HandoffEventModel
from services.workflow_service.infras.repository import SqlAlchemyHandoffRepository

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

SUBMIT_RESULT = TransitionResult(
    from_status=HandoffStatus.DRAFT,
    to_status=HandoffStatus.SUBMITTED,
    event_type=HandoffEventType.SUBMITTED,
    comment=None,
    submitted=True,
    decided=False,
)
ACCEPT_RESULT = TransitionResult(
    from_status=HandoffStatus.SUBMITTED,
    to_status=HandoffStatus.ACCEPTED,
    event_type=HandoffEventType.ACCEPTED,
    comment=None,
    submitted=False,
    decided=True,
)
REJECT_RESULT = TransitionResult(
    from_status=HandoffStatus.SUBMITTED,
    to_status=HandoffStatus.REJECTED,
    event_type=HandoffEventType.REJECTED,
    comment="needs work",
    submitted=False,
    decided=True,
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


def make_handoff(
    revision_id: UUID,
    submitter_user_id: UUID,
    receiver_user_id: UUID,
) -> tuple[Handoff, HandoffEvent]:
    """Build a DRAFT handoff and its CREATED event."""
    now = datetime.now(UTC)
    handoff = Handoff(
        id=uuid4(),
        deliverable_kind=DeliverableKind.RTL_REVISION,
        deliverable_id=revision_id,
        stage=None,
        project_id=uuid4(),
        deliverable={},
        submitter_user_id=submitter_user_id,
        receiver_user_id=receiver_user_id,
        status=HandoffStatus.DRAFT,
        note=None,
        version=1,
        created_at=now,
        updated_at=now,
        submitted_at=None,
        decided_at=None,
    )
    event = HandoffEvent(
        id=uuid4(),
        handoff_id=handoff.id,
        sequence=1,
        event_type=HandoffEventType.CREATED,
        from_status=None,
        to_status=HandoffStatus.DRAFT,
        actor_user_id=submitter_user_id,
        comment=None,
        created_at=now,
    )
    return handoff, event


@pytest.mark.anyio
async def test_receiver_must_differ_from_submitter() -> None:
    async with session_context() as session:
        repository = SqlAlchemyHandoffRepository(session)
        user_id = uuid4()
        handoff, event = make_handoff(uuid4(), user_id, user_id)

        with pytest.raises(IntegrityError):
            await repository.create(handoff, event)

        await session.rollback()


@pytest.mark.anyio
async def test_only_one_active_submission_per_revision_and_receiver() -> None:
    async with session_context() as session:
        repository = SqlAlchemyHandoffRepository(session)
        now = datetime.now(UTC)

        revision_id = uuid4()
        submitter_id = uuid4()
        receiver_id = uuid4()
        first, first_event = make_handoff(revision_id, submitter_id, receiver_id)
        await repository.create(first, first_event)
        submitted = await repository.apply_transition(
            first.id, HandoffStatus.DRAFT, SUBMIT_RESULT, submitter_id, now
        )
        assert submitted is not None
        assert submitted.status is HandoffStatus.SUBMITTED

        draft, draft_event = make_handoff(revision_id, submitter_id, receiver_id)
        await repository.create(draft, draft_event)

        second, second_event = make_handoff(revision_id, submitter_id, receiver_id)
        await repository.create(second, second_event)
        lost = await repository.apply_transition(
            second.id, HandoffStatus.DRAFT, SUBMIT_RESULT, submitter_id, now
        )
        assert lost is None

        rejected_revision_id = uuid4()
        rejected_submitter_id = uuid4()
        rejected_receiver_id = uuid4()
        rejected, rejected_event = make_handoff(
            rejected_revision_id, rejected_submitter_id, rejected_receiver_id
        )
        await repository.create(rejected, rejected_event)
        await repository.apply_transition(
            rejected.id, HandoffStatus.DRAFT, SUBMIT_RESULT, rejected_submitter_id, now
        )
        decided = await repository.apply_transition(
            rejected.id, HandoffStatus.SUBMITTED, REJECT_RESULT, rejected_receiver_id, now
        )
        assert decided is not None
        assert decided.status is HandoffStatus.REJECTED

        retry, retry_event = make_handoff(
            rejected_revision_id, rejected_submitter_id, rejected_receiver_id
        )
        await repository.create(retry, retry_event)
        resubmitted = await repository.apply_transition(
            retry.id, HandoffStatus.DRAFT, SUBMIT_RESULT, rejected_submitter_id, now
        )
        assert resubmitted is not None
        assert resubmitted.status is HandoffStatus.SUBMITTED


@pytest.mark.anyio
async def test_concurrent_accept_has_exactly_one_winner() -> None:
    engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        submitter_id = uuid4()
        receiver_id = uuid4()
        async with factory() as session:
            repository = SqlAlchemyHandoffRepository(session)
            handoff, event = make_handoff(uuid4(), submitter_id, receiver_id)
            await repository.create(handoff, event)
            await repository.apply_transition(
                handoff.id,
                HandoffStatus.DRAFT,
                SUBMIT_RESULT,
                submitter_id,
                datetime.now(UTC),
            )
            handoff_id = handoff.id

        now = datetime.now(UTC)
        async with factory() as left, factory() as right:
            outcomes = await asyncio.gather(
                SqlAlchemyHandoffRepository(left).apply_transition(
                    handoff_id,
                    HandoffStatus.SUBMITTED,
                    ACCEPT_RESULT,
                    receiver_id,
                    now,
                ),
                SqlAlchemyHandoffRepository(right).apply_transition(
                    handoff_id,
                    HandoffStatus.SUBMITTED,
                    ACCEPT_RESULT,
                    receiver_id,
                    now,
                ),
            )

        winners = [outcome for outcome in outcomes if outcome is not None]
        assert len(winners) == 1
        assert winners[0].status is HandoffStatus.ACCEPTED
        assert sum(outcome is None for outcome in outcomes) == 1

        async with factory() as session:
            events = await SqlAlchemyHandoffRepository(session).events(handoff_id)
        accepted = [
            event for event in events if event.event_type is HandoffEventType.ACCEPTED
        ]
        assert len(accepted) == 1
    finally:
        await engine.dispose()


@pytest.mark.anyio
async def test_event_sequence_is_unique_per_handoff() -> None:
    async with session_context() as session:
        repository = SqlAlchemyHandoffRepository(session)
        submitter_id = uuid4()
        handoff, event = make_handoff(uuid4(), submitter_id, uuid4())
        await repository.create(handoff, event)

        session.add(
            HandoffEventModel(
                id=uuid4(),
                handoff_id=handoff.id,
                sequence=1,
                event_type=HandoffEventType.CREATED.value,
                from_status=None,
                to_status=HandoffStatus.DRAFT.value,
                actor_user_id=submitter_id,
                comment=None,
                created_at=datetime.now(UTC),
            )
        )
        with pytest.raises(IntegrityError):
            await session.commit()

        await session.rollback()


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
            WHERE foreign_key.contype = 'f' AND source_ns.nspname = 'workflow'
            """
        )
        target_schemas = (await session.execute(query)).scalars().all()

        assert target_schemas
        assert all(schema == "workflow" for schema in target_schemas)
