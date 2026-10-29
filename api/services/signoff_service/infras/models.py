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
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgresUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

_STATUS_VALUES = "'OPEN', 'READY', 'APPROVED', 'REJECTED'"
_STATE_VALUES = "'PENDING', 'PASS', 'FAIL', 'WAIVED'"


class Base(DeclarativeBase):
    """Base class for the signoff service's database models."""


class ChecklistModel(Base):
    __tablename__ = "checklists"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({_STATUS_VALUES})", name="ck_signoff_checklists_status"
        ),
        CheckConstraint("version >= 1", name="ck_signoff_checklists_version"),
        {"schema": "signoff"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    project_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), unique=True
    )
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'OPEN'")
    )
    evidence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ItemModel(Base):
    __tablename__ = "items"
    __table_args__ = (
        UniqueConstraint("checklist_id", "key", name="uq_signoff_items_checklist_key"),
        CheckConstraint(
            f"state IN ({_STATE_VALUES})", name="ck_signoff_items_state"
        ),
        Index("ix_signoff_items_checklist", "checklist_id"),
        {"schema": "signoff"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    checklist_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("signoff.checklists.id", ondelete="CASCADE"),
    )
    key: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(200))
    state: Mapped[str] = mapped_column(
        String(16), server_default=text("'PENDING'")
    )
    evidence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
