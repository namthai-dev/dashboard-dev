"""create workflow signoff approvals

Revision ID: 0010_signoff_approvals
Revises: 0009_handoff_pnr_result
Create Date: 2026-11-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_signoff_approvals"
down_revision: str | None = "0009_handoff_pnr_result"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signoff_approvals",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pnr_handoff_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("checklist_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "approved_by_user_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["pnr_handoff_id"],
            ["workflow.handoffs.id"],
            name="fk_workflow_signoff_approvals_pnr_handoff_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("project_id"),
        schema="workflow",
    )


def downgrade() -> None:
    op.drop_table("signoff_approvals", schema="workflow")
