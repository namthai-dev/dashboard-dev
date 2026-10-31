"""record resolved STA inputs and drop unused artifact references

Revision ID: 0004_sta_resolved_inputs
Revises: 0003_sta_releases
Create Date: 2026-11-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_sta_resolved_inputs"
down_revision: str | None = "0003_sta_releases"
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
        schema="sta",
    )
    op.drop_column("runs", "constraints_artifact_id", schema="sta")
    op.drop_column("runs", "netlist_artifact_id", schema="sta")


def downgrade() -> None:
    op.add_column(
        "runs",
        sa.Column(
            "netlist_artifact_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        schema="sta",
    )
    op.add_column(
        "runs",
        sa.Column(
            "constraints_artifact_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        schema="sta",
    )
    op.drop_column("runs", "inputs", schema="sta")
