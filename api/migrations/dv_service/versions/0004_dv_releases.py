"""add dv releases

Revision ID: 0004_dv_releases
Revises: 0003_dv_run_artifacts
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_dv_releases"
down_revision: str | None = "0003_dv_run_artifacts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dv_releases",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("bundle_object_key", sa.String(length=512), nullable=False),
        sa.Column("bundle_sha256", sa.String(length=64), nullable=False),
        sa.Column("bundle_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("published_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("length(bundle_sha256) = 64", name="ck_dv_releases_sha256"),
        sa.CheckConstraint("bundle_size_bytes > 0", name="ck_dv_releases_size"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["dv.dv_runs.id"],
            name="fk_dv_releases_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "bundle_object_key", name="uq_dv_releases_object_key"
        ),
        sa.UniqueConstraint("run_id", name="uq_dv_releases_run_id"),
        schema="dv",
    )


def downgrade() -> None:
    op.drop_table("dv_releases", schema="dv")
