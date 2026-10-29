"""allow PNR_RESULT handoff deliverables

Revision ID: 0009_handoff_pnr_result
Revises: 0008_handoff_sta_result
Create Date: 2026-10-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009_handoff_pnr_result"
down_revision: str | None = "0008_handoff_sta_result"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KINDS = (
    "'RTL_REVISION', 'HDL_REVISION', 'DV_RESULT', 'SYNTHESIS_RESULT', "
    "'DFT_RESULT', 'STA_RESULT', 'PNR_RESULT'"
)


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
        f"deliverable_kind IN ({_KINDS})",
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
        "deliverable_kind IN "
        "('RTL_REVISION', 'HDL_REVISION', 'DV_RESULT', 'SYNTHESIS_RESULT', "
        "'DFT_RESULT', 'STA_RESULT')",
        schema="workflow",
    )
