from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PostgresUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for the RTL service's database models."""


class ModuleModel(Base):
    __tablename__ = "modules"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_rtl_modules_project_name"),
        CheckConstraint(
            "status IN ('ACTIVE', 'ARCHIVED')", name="ck_rtl_modules_status"
        ),
        Index("ix_rtl_modules_project_created", "project_id", "created_at"),
        {"schema": "rtl"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    project_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'ACTIVE'")
    )
    created_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ModuleRevisionModel(Base):
    __tablename__ = "module_revisions"
    __table_args__ = (
        UniqueConstraint(
            "module_id", "commit_id", name="uq_rtl_module_revisions_module_commit"
        ),
        CheckConstraint(
            "status IN ('OPEN', 'SEALED')", name="ck_rtl_module_revisions_status"
        ),
        CheckConstraint(
            "(status = 'SEALED') = (sealed_at IS NOT NULL)",
            name="ck_rtl_module_revisions_sealed",
        ),
        Index("ix_rtl_module_revisions_module_created", "module_id", "created_at"),
        {"schema": "rtl"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    module_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("rtl.modules.id", ondelete="RESTRICT"),
    )
    commit_id: Mapped[str] = mapped_column(String(100))
    branch: Mapped[str] = mapped_column(String(200))
    source_files: Mapped[list[str]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'OPEN'")
    )
    created_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    sealed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    sealed_by_user_id: Mapped[UUID | None] = mapped_column(
        PostgresUUID(as_uuid=True), nullable=True
    )


class ArtifactModel(Base):
    __tablename__ = "artifacts"
    __table_args__ = (
        UniqueConstraint("object_key", name="uq_rtl_artifacts_object_key"),
        CheckConstraint("size_bytes > 0", name="ck_rtl_artifacts_size_bytes"),
        CheckConstraint("length(sha256) = 64", name="ck_rtl_artifacts_sha256"),
        Index("ix_rtl_artifacts_revision_created", "revision_id", "created_at"),
        {"schema": "rtl"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    revision_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("rtl.module_revisions.id", ondelete="RESTRICT"),
    )
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    object_key: Mapped[str] = mapped_column(String(512))
    uploaded_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
