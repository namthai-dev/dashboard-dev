"""add handoff target stage

Revision ID: 0006_handoff_stage
Revises: 0005_create_workflow_flows
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_handoff_stage"
down_revision: str | None = "0005_create_workflow_flows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "handoffs",
        sa.Column("stage", sa.String(length=16), nullable=True),
        schema="workflow",
    )
    op.create_check_constraint(
        "ck_workflow_handoffs_stage",
        "handoffs",
        "stage IS NULL OR stage IN "
        "('RTL', 'DV', 'SYNTHESIS', 'DFT', 'STA', 'PNR', 'SIGNOFF')",
        schema="workflow",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_workflow_handoffs_stage",
        "handoffs",
        type_="check",
        schema="workflow",
    )
    op.drop_column("handoffs", "stage", schema="workflow")
