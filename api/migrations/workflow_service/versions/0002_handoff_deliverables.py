"""add deliverable envelopes to workflow handoffs

Revision ID: 0002_handoff_deliverables
Revises: 0001_create_workflow_schema
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_handoff_deliverables"
down_revision: str | None = "0001_create_workflow_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index(
        "uq_workflow_handoffs_active_submission",
        table_name="handoffs",
        schema="workflow",
    )
    op.drop_index(
        "ix_workflow_handoffs_revision", table_name="handoffs", schema="workflow"
    )
    op.alter_column(
        "handoffs",
        "revision_id",
        new_column_name="deliverable_id",
        schema="workflow",
    )
    op.add_column(
        "handoffs",
        sa.Column(
            "deliverable_kind",
            sa.String(length=32),
            server_default=sa.text("'RTL_REVISION'"),
            nullable=False,
        ),
        schema="workflow",
    )
    op.add_column(
        "handoffs",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        schema="workflow",
    )
    op.add_column(
        "handoffs",
        sa.Column(
            "deliverable",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        schema="workflow",
    )
    op.create_check_constraint(
        "ck_workflow_handoffs_deliverable_kind",
        "handoffs",
        "deliverable_kind IN ('RTL_REVISION', 'HDL_REVISION')",
        schema="workflow",
    )
    op.create_index(
        "ix_workflow_handoffs_deliverable",
        "handoffs",
        ["deliverable_id"],
        unique=False,
        schema="workflow",
    )
    op.create_index(
        "ix_workflow_handoffs_kind",
        "handoffs",
        ["deliverable_kind"],
        unique=False,
        schema="workflow",
    )
    op.create_index(
        "uq_workflow_handoffs_active_submission",
        "handoffs",
        ["deliverable_id", "receiver_user_id"],
        unique=True,
        schema="workflow",
        postgresql_where=sa.text("status = 'SUBMITTED'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_workflow_handoffs_active_submission",
        table_name="handoffs",
        schema="workflow",
    )
    op.drop_index(
        "ix_workflow_handoffs_kind", table_name="handoffs", schema="workflow"
    )
    op.drop_index(
        "ix_workflow_handoffs_deliverable", table_name="handoffs", schema="workflow"
    )
    op.drop_constraint(
        "ck_workflow_handoffs_deliverable_kind",
        "handoffs",
        type_="check",
        schema="workflow",
    )
    op.drop_column("handoffs", "deliverable", schema="workflow")
    op.drop_column("handoffs", "project_id", schema="workflow")
    op.drop_column("handoffs", "deliverable_kind", schema="workflow")
    op.alter_column(
        "handoffs",
        "deliverable_id",
        new_column_name="revision_id",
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
