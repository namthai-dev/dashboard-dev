"""create sta schema

Revision ID: 0001_create_sta_schema
Revises:
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_create_sta_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS sta")
    op.create_table(
        "runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("handoff_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("deliverable_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "netlist_artifact_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column(
            "constraints_artifact_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("corner", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'QUEUED'"),
            nullable=False,
        ),
        sa.Column(
            "metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=True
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
            name="ck_sta_runs_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_sta_runs_version"),
        sa.PrimaryKeyConstraint("id"),
        schema="sta",
    )
    op.create_index(
        "ix_sta_runs_project_created",
        "runs",
        ["project_id", sa.text("created_at DESC")],
        unique=False,
        schema="sta",
    )
    op.create_index(
        "ix_sta_runs_deliverable",
        "runs",
        ["deliverable_id"],
        unique=False,
        schema="sta",
    )


def downgrade() -> None:
    op.drop_index("ix_sta_runs_deliverable", table_name="runs", schema="sta")
    op.drop_index("ix_sta_runs_project_created", table_name="runs", schema="sta")
    op.drop_table("runs", schema="sta")
    op.execute("DROP SCHEMA IF EXISTS sta")
