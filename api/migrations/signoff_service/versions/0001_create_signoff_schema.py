"""create signoff schema

Revision ID: 0001_create_signoff_schema
Revises:
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_create_signoff_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS signoff")
    op.create_table(
        "checklists",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'OPEN'"),
            nullable=False,
        ),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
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
            "status IN ('OPEN', 'READY', 'APPROVED', 'REJECTED')",
            name="ck_signoff_checklists_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_signoff_checklists_version"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", name="uq_signoff_checklists_project_id"),
        schema="signoff",
    )

    op.create_table(
        "items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("checklist_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column(
            "state",
            sa.String(length=16),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "updated_by_user_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "state IN ('PENDING', 'PASS', 'FAIL', 'WAIVED')",
            name="ck_signoff_items_state",
        ),
        sa.ForeignKeyConstraint(
            ["checklist_id"],
            ["signoff.checklists.id"],
            name="fk_signoff_items_checklist_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "checklist_id", "key", name="uq_signoff_items_checklist_key"
        ),
        schema="signoff",
    )
    op.create_index(
        "ix_signoff_items_checklist",
        "items",
        ["checklist_id"],
        unique=False,
        schema="signoff",
    )


def downgrade() -> None:
    op.drop_index("ix_signoff_items_checklist", table_name="items", schema="signoff")
    op.drop_table("items", schema="signoff")
    op.drop_table("checklists", schema="signoff")
    op.execute("DROP SCHEMA IF EXISTS signoff")
