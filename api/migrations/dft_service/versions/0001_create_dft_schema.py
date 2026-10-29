"""create dft schema

Revision ID: 0001_create_dft_schema
Revises:
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_create_dft_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS dft")
    op.create_table(
        "runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("handoff_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("deliverable_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'DRAFT'"),
            nullable=False,
        ),
        sa.Column(
            "summary", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "version", sa.Integer(), server_default=sa.text("1"), nullable=False
        ),
        sa.Column(
            "created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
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
        sa.CheckConstraint(
            "status IN ('DRAFT', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')",
            name="ck_dft_runs_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_dft_runs_version"),
        sa.PrimaryKeyConstraint("id"),
        schema="dft",
    )
    op.create_index(
        "ix_dft_runs_project_created",
        "runs",
        ["project_id", sa.text("created_at DESC")],
        unique=False,
        schema="dft",
    )
    op.create_index(
        "ix_dft_runs_deliverable",
        "runs",
        ["deliverable_id"],
        unique=False,
        schema="dft",
    )

    op.create_table(
        "artifacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column(
            "uploaded_by_user_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('SCAN_REPORT', 'COVERAGE', 'ATPG', 'LOG', 'OTHER')",
            name="ck_dft_artifacts_kind",
        ),
        sa.CheckConstraint("size_bytes > 0", name="ck_dft_artifacts_size_bytes"),
        sa.CheckConstraint("length(sha256) = 64", name="ck_dft_artifacts_sha256"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["dft.runs.id"],
            name="fk_dft_artifacts_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        schema="dft",
    )
    op.create_index(
        "ix_dft_artifacts_run", "artifacts", ["run_id"], unique=False, schema="dft"
    )


def downgrade() -> None:
    op.drop_index("ix_dft_artifacts_run", table_name="artifacts", schema="dft")
    op.drop_table("artifacts", schema="dft")
    op.drop_index("ix_dft_runs_deliverable", table_name="runs", schema="dft")
    op.drop_index("ix_dft_runs_project_created", table_name="runs", schema="dft")
    op.drop_table("runs", schema="dft")
    op.execute("DROP SCHEMA IF EXISTS dft")
