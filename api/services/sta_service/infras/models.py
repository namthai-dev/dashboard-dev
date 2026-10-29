from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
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

_STATUS_VALUES = "'QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED'"
_ARTIFACT_KINDS = "'LOG', 'REPORT', 'SCRIPT'"


class Base(DeclarativeBase):
    """Base class for the STA service's database models."""


class StaRunModel(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({_STATUS_VALUES})", name="ck_sta_runs_status"
        ),
        CheckConstraint("version >= 1", name="ck_sta_runs_version"),
        Index("ix_sta_runs_project_created", "project_id", text("created_at DESC")),
        Index("ix_sta_runs_deliverable", "deliverable_id"),
        {"schema": "sta"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    project_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    handoff_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    deliverable_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    netlist_artifact_id: Mapped[UUID | None] = mapped_column(
        PostgresUUID(as_uuid=True), nullable=True
    )
    constraints_artifact_id: Mapped[UUID | None] = mapped_column(
        PostgresUUID(as_uuid=True), nullable=True
    )
    corner: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'QUEUED'")
    )
    metrics: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    bundle_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    bundle_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bundle_size_bytes: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )
    created_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class StaRunArtifactModel(Base):
    __tablename__ = "run_artifacts"
    __table_args__ = (
        CheckConstraint(
            f"kind IN ({_ARTIFACT_KINDS})", name="ck_sta_run_artifacts_kind"
        ),
        CheckConstraint("size_bytes > 0", name="ck_sta_run_artifacts_size_bytes"),
        CheckConstraint("length(sha256) = 64", name="ck_sta_run_artifacts_sha256"),
        UniqueConstraint(
            "object_key", name="uq_sta_run_artifacts_object_key"
        ),
        Index("ix_sta_run_artifacts_run_kind", "run_id", "kind"),
        {"schema": "sta"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    run_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("sta.runs.id", ondelete="CASCADE"),
    )
    kind: Mapped[str] = mapped_column(String(16))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    object_key: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class StaRunReleaseModel(Base):
    __tablename__ = "run_releases"
    __table_args__ = (
        CheckConstraint(
            "length(bundle_sha256) = 64", name="ck_sta_run_releases_sha256"
        ),
        CheckConstraint(
            "bundle_size_bytes > 0", name="ck_sta_run_releases_size"
        ),
        {"schema": "sta"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    run_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("sta.runs.id", ondelete="CASCADE"),
        unique=True,
    )
    evidence: Mapped[dict] = mapped_column(JSONB)
    bundle_object_key: Mapped[str] = mapped_column(String(512), unique=True)
    bundle_sha256: Mapped[str] = mapped_column(String(64))
    bundle_size_bytes: Mapped[int] = mapped_column(BigInteger)
    published_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
