"""record resolved PnR inputs on a run

Revision ID: 0004_pnr_resolved_inputs
Revises: 0003_pnr_releases
Create Date: 2026-11-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_pnr_resolved_inputs"
down_revision: str | None = "0003_pnr_releases"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "runs",
        sa.Column(
            "inputs",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        schema="pnr",
    )


def downgrade() -> None:
    op.drop_column("runs", "inputs", schema="pnr")
