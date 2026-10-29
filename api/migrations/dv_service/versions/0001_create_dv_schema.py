"""create dv schema

Revision ID: 0001_create_dv_schema
Revises:
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_create_dv_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS dv")
    op.create_table(
        "dv_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("handoff_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("deliverable_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'QUEUED'"),
            nullable=False,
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
            "status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')",
            name="ck_dv_runs_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_dv_runs_version"),
        sa.PrimaryKeyConstraint("id"),
        schema="dv",
    )
    op.create_index(
        "ix_dv_runs_project_created",
        "dv_runs",
        ["project_id", sa.text("created_at DESC")],
        unique=False,
        schema="dv",
    )
    op.create_index(
        "ix_dv_runs_deliverable",
        "dv_runs",
        ["deliverable_id"],
        unique=False,
        schema="dv",
    )


def downgrade() -> None:
    op.drop_index("ix_dv_runs_deliverable", table_name="dv_runs", schema="dv")
    op.drop_index("ix_dv_runs_project_created", table_name="dv_runs", schema="dv")
    op.drop_table("dv_runs", schema="dv")
    op.execute("DROP SCHEMA IF EXISTS dv")
