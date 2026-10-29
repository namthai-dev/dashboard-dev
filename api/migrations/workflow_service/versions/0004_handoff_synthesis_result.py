"""allow SYNTHESIS_RESULT handoff deliverables

Revision ID: 0004_handoff_synthesis_result
Revises: 0003_handoff_dv_result
Create Date: 2026-10-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004_handoff_synthesis_result"
down_revision: str | None = "0003_handoff_dv_result"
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
        "deliverable_kind IN "
        "('RTL_REVISION', 'HDL_REVISION', 'DV_RESULT', 'SYNTHESIS_RESULT')",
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
        "deliverable_kind IN ('RTL_REVISION', 'HDL_REVISION', 'DV_RESULT')",
        schema="workflow",
    )
