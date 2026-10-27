from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PostgresUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

_STATUS_VALUES = "'DRAFT', 'SUBMITTED', 'ACCEPTED', 'REJECTED', 'CANCELLED'"
_EVENT_TYPES = "'CREATED', 'SUBMITTED', 'ACCEPTED', 'REJECTED', 'CANCELLED'"


class Base(DeclarativeBase):
    """Base class for the workflow service's database models."""


class HandoffModel(Base):
    __tablename__ = "handoffs"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({_STATUS_VALUES})",
            name="ck_workflow_handoffs_status",
        ),
        CheckConstraint(
            "submitter_user_id <> receiver_user_id",
            name="ck_workflow_handoffs_distinct_parties",
        ),
        CheckConstraint("version >= 1", name="ck_workflow_handoffs_version"),
        Index(
            "ix_workflow_handoffs_receiver_created",
            "receiver_user_id",
            desc("created_at"),
        ),
        Index(
            "ix_workflow_handoffs_submitter_created",
            "submitter_user_id",
            desc("created_at"),
        ),
        Index("ix_workflow_handoffs_revision", "revision_id"),
        Index(
            "uq_workflow_handoffs_active_submission",
            "revision_id",
            "receiver_user_id",
            unique=True,
            postgresql_where=text("status = 'SUBMITTED'"),
        ),
        {"schema": "workflow"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    revision_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    submitter_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    receiver_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'DRAFT'"))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class HandoffEventModel(Base):
    __tablename__ = "handoff_events"
    __table_args__ = (
        UniqueConstraint(
            "handoff_id", "sequence", name="uq_workflow_handoff_events_handoff_sequence"
        ),
        CheckConstraint("sequence > 0", name="ck_workflow_handoff_events_sequence"),
        CheckConstraint(
            f"event_type IN ({_EVENT_TYPES})",
            name="ck_workflow_handoff_events_event_type",
        ),
        CheckConstraint(
            f"from_status IS NULL OR from_status IN ({_STATUS_VALUES})",
            name="ck_workflow_handoff_events_from_status",
        ),
        CheckConstraint(
            f"to_status IN ({_STATUS_VALUES})",
            name="ck_workflow_handoff_events_to_status",
        ),
        Index(
            "ix_workflow_handoff_events_handoff_sequence",
            "handoff_id",
            "sequence",
        ),
        {"schema": "workflow"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    handoff_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("workflow.handoffs.id", ondelete="RESTRICT"),
    )
    sequence: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(16))
    from_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    to_status: Mapped[str] = mapped_column(String(16))
    actor_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
