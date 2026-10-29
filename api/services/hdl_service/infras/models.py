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


class Base(DeclarativeBase):
    """Base class for the HDL service's database models."""


class WorkspaceModel(Base):
    __tablename__ = "workspaces"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_hdl_workspaces_project_name"),
        Index("ix_hdl_workspaces_project_created", "project_id", text("created_at DESC")),
        {"schema": "hdl"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    project_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    top_module: Mapped[str | None] = mapped_column(String(200), nullable=True)
    simulation_top_module: Mapped[str | None] = mapped_column(
        String(200), nullable=True
    )
    created_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class FileModel(Base):
    __tablename__ = "files"
    __table_args__ = (
        UniqueConstraint("workspace_id", "path", name="uq_hdl_files_workspace_path"),
        CheckConstraint("kind IN ('FILE', 'DIR')", name="ck_hdl_files_kind"),
        CheckConstraint(
            "language IN ('VERILOG', 'SYSTEMVERILOG', 'SDC', 'TCL', 'YOSYS', "
            "'MARKDOWN', 'PLAIN')",
            name="ck_hdl_files_language",
        ),
        CheckConstraint(
            "content_sha256 IS NULL OR length(content_sha256) = 64",
            name="ck_hdl_files_content_sha256",
        ),
        CheckConstraint("size_bytes >= 0", name="ck_hdl_files_size_bytes"),
        CheckConstraint("version >= 1", name="ck_hdl_files_version"),
        CheckConstraint(
            "(kind = 'DIR') = (content_sha256 IS NULL)",
            name="ck_hdl_files_dir_content_sha256",
        ),
        CheckConstraint(
            "(kind = 'DIR') = (size_bytes = 0)", name="ck_hdl_files_dir_size_bytes"
        ),
        CheckConstraint(
            "(kind = 'FILE') = (language IS NOT NULL)",
            name="ck_hdl_files_file_language",
        ),
        Index("ix_hdl_files_workspace_path", "workspace_id", "path"),
        {"schema": "hdl"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("hdl.workspaces.id", ondelete="CASCADE"),
    )
    path: Mapped[str] = mapped_column(String(512))
    kind: Mapped[str] = mapped_column(String(8))
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[int] = mapped_column(
        BigInteger, server_default=text("0")
    )
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    updated_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class WorkspaceRevisionModel(Base):
    __tablename__ = "workspace_revisions"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "sequence", name="uq_hdl_workspace_revisions_workspace_seq"
        ),
        CheckConstraint("sequence > 0", name="ck_hdl_workspace_revisions_sequence"),
        Index(
            "ix_hdl_workspace_revisions_workspace_created",
            "workspace_id",
            text("created_at DESC"),
        ),
        {"schema": "hdl"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("hdl.workspaces.id", ondelete="CASCADE"),
    )
    sequence: Mapped[int] = mapped_column(Integer)
    message: Mapped[str | None] = mapped_column(String(4000), nullable=True)
    manifest: Mapped[dict] = mapped_column(JSONB)
    top_module: Mapped[str | None] = mapped_column(String(200), nullable=True)
    simulation_top_module: Mapped[str | None] = mapped_column(
        String(200), nullable=True
    )
    created_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class JobModel(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(
            "job_type IN ('COMPILE', 'SIMULATE', 'SYNTHESIZE')",
            name="ck_hdl_jobs_job_type",
        ),
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')",
            name="ck_hdl_jobs_status",
        ),
        Index("ix_hdl_jobs_workspace_created", "workspace_id", text("created_at DESC")),
        Index("ix_hdl_jobs_revision_id", "revision_id"),
        Index("ix_hdl_jobs_status", "status"),
        {"schema": "hdl"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("hdl.workspaces.id", ondelete="CASCADE"),
    )
    revision_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("hdl.workspace_revisions.id", ondelete="CASCADE"),
    )
    job_type: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'QUEUED'")
    )
    tool_name: Mapped[str] = mapped_column(String(50))
    tool_version: Mapped[str | None] = mapped_column(String(200), nullable=True)
    command: Mapped[str | None] = mapped_column(Text, nullable=True)
    top_module: Mapped[str | None] = mapped_column(String(200), nullable=True)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class JobArtifactModel(Base):
    __tablename__ = "job_artifacts"
    __table_args__ = (
        UniqueConstraint("object_key", name="uq_hdl_job_artifacts_object_key"),
        CheckConstraint(
            "kind IN ('LOG', 'VCD', 'NETLIST', 'SCHEMATIC')",
            name="ck_hdl_job_artifacts_kind",
        ),
        CheckConstraint("size_bytes > 0", name="ck_hdl_job_artifacts_size_bytes"),
        CheckConstraint("length(sha256) = 64", name="ck_hdl_job_artifacts_sha256"),
        Index("ix_hdl_job_artifacts_job_kind", "job_id", "kind"),
        {"schema": "hdl"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    job_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("hdl.jobs.id", ondelete="CASCADE"),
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


class WorkspaceReleaseModel(Base):
    __tablename__ = "workspace_releases"
    __table_args__ = (
        CheckConstraint(
            "length(bundle_sha256) = 64", name="ck_hdl_workspace_releases_sha256"
        ),
        CheckConstraint(
            "bundle_size_bytes > 0", name="ck_hdl_workspace_releases_size"
        ),
        Index(
            "ix_hdl_workspace_releases_workspace_published",
            "workspace_id",
            text("published_at DESC"),
        ),
        {"schema": "hdl"},
    )

    id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("hdl.workspaces.id", ondelete="CASCADE"),
    )
    revision_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("hdl.workspace_revisions.id", ondelete="CASCADE"),
        unique=True,
    )
    policy: Mapped[dict] = mapped_column(JSONB)
    evidence: Mapped[dict] = mapped_column(JSONB)
    bundle_object_key: Mapped[str] = mapped_column(String(512), unique=True)
    bundle_sha256: Mapped[str] = mapped_column(String(64))
    bundle_size_bytes: Mapped[int] = mapped_column(BigInteger)
    published_by_user_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
