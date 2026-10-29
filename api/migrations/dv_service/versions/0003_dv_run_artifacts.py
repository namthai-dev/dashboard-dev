"""add dv run artifacts

Revision ID: 0003_dv_run_artifacts
Revises: 0002_dv_deliverable_intake
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_dv_run_artifacts"
down_revision: str | None = "0002_dv_deliverable_intake"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dv_run_artifacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('LOG', 'VCD')", name="ck_dv_run_artifacts_kind"
        ),
        sa.CheckConstraint(
            "size_bytes > 0", name="ck_dv_run_artifacts_size_bytes"
        ),
        sa.CheckConstraint(
            "length(sha256) = 64", name="ck_dv_run_artifacts_sha256"
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["dv.dv_runs.id"],
            name="fk_dv_run_artifacts_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "object_key", name="uq_dv_run_artifacts_object_key"
        ),
        schema="dv",
    )
    op.create_index(
        "ix_dv_run_artifacts_run_kind",
        "dv_run_artifacts",
        ["run_id", "kind"],
        unique=False,
        schema="dv",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_dv_run_artifacts_run_kind",
        table_name="dv_run_artifacts",
        schema="dv",
    )
    op.drop_table("dv_run_artifacts", schema="dv")
