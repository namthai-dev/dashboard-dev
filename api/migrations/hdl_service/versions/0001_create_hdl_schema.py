"""create hdl schema

Revision ID: 0001_create_hdl_schema
Revises:
Create Date: 2026-10-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_create_hdl_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS hdl")
    op.create_table(
        "workspaces",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("top_module", sa.String(length=200), nullable=True),
        sa.Column("simulation_top_module", sa.String(length=200), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id", "name", name="uq_hdl_workspaces_project_name"
        ),
        schema="hdl",
    )
    op.create_index(
        "ix_hdl_workspaces_project_created",
        "workspaces",
        ["project_id", sa.text("created_at DESC")],
        unique=False,
        schema="hdl",
    )

    op.create_table(
        "files",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("path", sa.String(length=512), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=True),
        sa.Column("content_sha256", sa.String(length=64), nullable=True),
        sa.Column(
            "size_bytes", sa.BigInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "version", sa.Integer(), server_default=sa.text("1"), nullable=False
        ),
        sa.Column("updated_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('FILE', 'DIR')", name="ck_hdl_files_kind"),
        sa.CheckConstraint(
            "language IN ('VERILOG', 'SYSTEMVERILOG', 'SDC', 'TCL', 'YOSYS', "
            "'MARKDOWN', 'PLAIN')",
            name="ck_hdl_files_language",
        ),
        sa.CheckConstraint(
            "content_sha256 IS NULL OR length(content_sha256) = 64",
            name="ck_hdl_files_content_sha256",
        ),
        sa.CheckConstraint("size_bytes >= 0", name="ck_hdl_files_size_bytes"),
        sa.CheckConstraint("version >= 1", name="ck_hdl_files_version"),
        sa.CheckConstraint(
            "(kind = 'DIR') = (content_sha256 IS NULL)",
            name="ck_hdl_files_dir_content_sha256",
        ),
        sa.CheckConstraint(
            "(kind = 'DIR') = (size_bytes = 0)", name="ck_hdl_files_dir_size_bytes"
        ),
        sa.CheckConstraint(
            "(kind = 'FILE') = (language IS NOT NULL)",
            name="ck_hdl_files_file_language",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["hdl.workspaces.id"],
            name="fk_hdl_files_workspace_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id", "path", name="uq_hdl_files_workspace_path"
        ),
        schema="hdl",
    )
    op.create_index(
        "ix_hdl_files_workspace_path",
        "files",
        ["workspace_id", "path"],
        unique=False,
        schema="hdl",
    )

    op.create_table(
        "workspace_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(length=4000), nullable=True),
        sa.Column(
            "manifest",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("top_module", sa.String(length=200), nullable=True),
        sa.Column("simulation_top_module", sa.String(length=200), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("sequence > 0", name="ck_hdl_workspace_revisions_sequence"),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["hdl.workspaces.id"],
            name="fk_hdl_workspace_revisions_workspace_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id", "sequence", name="uq_hdl_workspace_revisions_workspace_seq"
        ),
        schema="hdl",
    )
    op.create_index(
        "ix_hdl_workspace_revisions_workspace_created",
        "workspace_revisions",
        ["workspace_id", sa.text("created_at DESC")],
        unique=False,
        schema="hdl",
    )

    op.create_table(
        "jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_type", sa.String(length=16), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'QUEUED'"),
            nullable=False,
        ),
        sa.Column("tool_name", sa.String(length=50), nullable=False),
        sa.Column("tool_version", sa.String(length=200), nullable=True),
        sa.Column("command", sa.Text(), nullable=True),
        sa.Column("top_module", sa.String(length=200), nullable=True),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "job_type IN ('COMPILE', 'SIMULATE', 'SYNTHESIZE')",
            name="ck_hdl_jobs_job_type",
        ),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')",
            name="ck_hdl_jobs_status",
        ),
        sa.ForeignKeyConstraint(
            ["revision_id"],
            ["hdl.workspace_revisions.id"],
            name="fk_hdl_jobs_revision_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["hdl.workspaces.id"],
            name="fk_hdl_jobs_workspace_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        schema="hdl",
    )
    op.create_index(
        "ix_hdl_jobs_workspace_created",
        "jobs",
        ["workspace_id", sa.text("created_at DESC")],
        unique=False,
        schema="hdl",
    )
    op.create_index(
        "ix_hdl_jobs_revision_id", "jobs", ["revision_id"], unique=False, schema="hdl"
    )
    op.create_index(
        "ix_hdl_jobs_status", "jobs", ["status"], unique=False, schema="hdl"
    )

    op.create_table(
        "job_artifacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('LOG', 'VCD', 'NETLIST', 'SCHEMATIC')",
            name="ck_hdl_job_artifacts_kind",
        ),
        sa.CheckConstraint(
            "size_bytes > 0", name="ck_hdl_job_artifacts_size_bytes"
        ),
        sa.CheckConstraint(
            "length(sha256) = 64", name="ck_hdl_job_artifacts_sha256"
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["hdl.jobs.id"],
            name="fk_hdl_job_artifacts_job_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "object_key", name="uq_hdl_job_artifacts_object_key"
        ),
        schema="hdl",
    )
    op.create_index(
        "ix_hdl_job_artifacts_job_kind",
        "job_artifacts",
        ["job_id", "kind"],
        unique=False,
        schema="hdl",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_hdl_job_artifacts_job_kind", table_name="job_artifacts", schema="hdl"
    )
    op.drop_table("job_artifacts", schema="hdl")
    op.drop_index("ix_hdl_jobs_status", table_name="jobs", schema="hdl")
    op.drop_index("ix_hdl_jobs_revision_id", table_name="jobs", schema="hdl")
    op.drop_index("ix_hdl_jobs_workspace_created", table_name="jobs", schema="hdl")
    op.drop_table("jobs", schema="hdl")
    op.drop_index(
        "ix_hdl_workspace_revisions_workspace_created",
        table_name="workspace_revisions",
        schema="hdl",
    )
    op.drop_table("workspace_revisions", schema="hdl")
    op.drop_index("ix_hdl_files_workspace_path", table_name="files", schema="hdl")
    op.drop_table("files", schema="hdl")
    op.drop_index(
        "ix_hdl_workspaces_project_created", table_name="workspaces", schema="hdl"
    )
    op.drop_table("workspaces", schema="hdl")
    op.execute("DROP SCHEMA IF EXISTS hdl")
