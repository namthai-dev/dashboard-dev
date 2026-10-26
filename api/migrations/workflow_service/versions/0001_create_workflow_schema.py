"""create workflow schema

Revision ID: 0001_create_workflow_schema
Revises:
Create Date: 2026-10-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_create_workflow_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS workflow")
    op.create_table(
        "handoffs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submitter_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("receiver_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'DRAFT'"),
            nullable=False,
        ),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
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
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'SUBMITTED', 'ACCEPTED', 'REJECTED', 'CANCELLED')",
            name="ck_workflow_handoffs_status",
        ),
        sa.CheckConstraint(
            "submitter_user_id <> receiver_user_id",
            name="ck_workflow_handoffs_distinct_parties",
        ),
        sa.CheckConstraint("version >= 1", name="ck_workflow_handoffs_version"),
        sa.PrimaryKeyConstraint("id"),
        schema="workflow",
    )
    op.create_index(
        "ix_workflow_handoffs_receiver_created",
        "handoffs",
        ["receiver_user_id", sa.text("created_at DESC")],
        unique=False,
        schema="workflow",
    )
    op.create_index(
        "ix_workflow_handoffs_submitter_created",
        "handoffs",
        ["submitter_user_id", sa.text("created_at DESC")],
        unique=False,
        schema="workflow",
    )
    op.create_index(
        "ix_workflow_handoffs_revision",
        "handoffs",
        ["revision_id"],
        unique=False,
        schema="workflow",
    )
    op.create_index(
        "uq_workflow_handoffs_active_submission",
        "handoffs",
        ["revision_id", "receiver_user_id"],
        unique=True,
        schema="workflow",
        postgresql_where=sa.text("status = 'SUBMITTED'"),
    )

    op.create_table(
        "handoff_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("handoff_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=16), nullable=False),
        sa.Column("from_status", sa.String(length=16), nullable=True),
        sa.Column("to_status", sa.String(length=16), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("sequence > 0", name="ck_workflow_handoff_events_sequence"),
        sa.CheckConstraint(
            "event_type IN ('CREATED', 'SUBMITTED', 'ACCEPTED', 'REJECTED', 'CANCELLED')",
            name="ck_workflow_handoff_events_event_type",
        ),
        sa.CheckConstraint(
            "from_status IS NULL OR from_status IN "
            "('DRAFT', 'SUBMITTED', 'ACCEPTED', 'REJECTED', 'CANCELLED')",
            name="ck_workflow_handoff_events_from_status",
        ),
        sa.CheckConstraint(
            "to_status IN ('DRAFT', 'SUBMITTED', 'ACCEPTED', 'REJECTED', 'CANCELLED')",
            name="ck_workflow_handoff_events_to_status",
        ),
        sa.ForeignKeyConstraint(
            ["handoff_id"],
            ["workflow.handoffs.id"],
            name="fk_workflow_handoff_events_handoff_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "handoff_id", "sequence", name="uq_workflow_handoff_events_handoff_sequence"
        ),
        schema="workflow",
    )
    op.create_index(
        "ix_workflow_handoff_events_handoff_sequence",
        "handoff_events",
        ["handoff_id", "sequence"],
        unique=False,
        schema="workflow",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_workflow_handoff_events_handoff_sequence",
        table_name="handoff_events",
        schema="workflow",
    )
    op.drop_table("handoff_events", schema="workflow")
    op.drop_index(
        "uq_workflow_handoffs_active_submission",
        table_name="handoffs",
        schema="workflow",
    )
    op.drop_index(
        "ix_workflow_handoffs_revision", table_name="handoffs", schema="workflow"
    )
    op.drop_index(
        "ix_workflow_handoffs_submitter_created",
        table_name="handoffs",
        schema="workflow",
    )
    op.drop_index(
        "ix_workflow_handoffs_receiver_created",
        table_name="handoffs",
        schema="workflow",
    )
    op.drop_table("handoffs", schema="workflow")
    op.execute("DROP SCHEMA IF EXISTS workflow")
