"""allow DV_RESULT handoff deliverables

Revision ID: 0003_handoff_dv_result
Revises: 0002_handoff_deliverables
Create Date: 2026-10-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_handoff_dv_result"
down_revision: str | None = "0002_handoff_deliverables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_workflow_handoffs_deliverable_kind",
        "handoffs",
        type_="check",
        schema="workflow",
    )
    op.create_check_constraint(
        "ck_workflow_handoffs_deliverable_kind",
        "handoffs",
        "deliverable_kind IN ('RTL_REVISION', 'HDL_REVISION', 'DV_RESULT')",
        schema="workflow",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_workflow_handoffs_deliverable_kind",
        "handoffs",
        type_="check",
        schema="workflow",
    )
    op.create_check_constraint(
        "ck_workflow_handoffs_deliverable_kind",
        "handoffs",
        "deliverable_kind IN ('RTL_REVISION', 'HDL_REVISION')",
        schema="workflow",
    )
