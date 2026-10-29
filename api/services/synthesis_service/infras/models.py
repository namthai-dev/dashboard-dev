from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgresUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

_STATUS_VALUES = "'QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED'"


class Base(DeclarativeBase):
    """Base class for the synthesis service's database models."""


class SynthesisRunModel(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({_STATUS_VALUES})", name="ck_synthesis_runs_status"
        ),
        CheckConstraint("version >= 1", name="ck_synthesis_runs_version"),
        Index(
            "ix_synthesis_runs_project_created",
            "project_id",
            text("created_at DESC"),
        ),
        Index("ix_synthesis_runs_deliverable", "deliverable_id"),
        {"schema": "synthesis"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    project_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    handoff_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    deliverable_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    top_module: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'QUEUED'")
    )
    metrics: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
