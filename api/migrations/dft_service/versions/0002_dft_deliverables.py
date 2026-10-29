"""add DFT bundle intake and releases

Revision ID: 0002_dft_deliverables
Revises: 0001_create_dft_schema
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_dft_deliverables"
down_revision: str | None = "0001_create_dft_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "runs",
        sa.Column("bundle_key", sa.String(length=512), nullable=True),
        schema="dft",
    )
    op.add_column(
        "runs",
        sa.Column("bundle_sha256", sa.String(length=64), nullable=True),
        schema="dft",
    )
    op.add_column(
        "runs",
        sa.Column("bundle_size_bytes", sa.BigInteger(), nullable=True),
        schema="dft",
    )
    op.create_check_constraint(
        "ck_dft_runs_bundle_sha256",
        "runs",
        "bundle_sha256 IS NULL OR length(bundle_sha256) = 64",
        schema="dft",
    )
    op.create_check_constraint(
        "ck_dft_runs_bundle_size",
        "runs",
        "bundle_size_bytes IS NULL OR bundle_size_bytes > 0",
        schema="dft",
    )

    op.create_table(
        "run_releases",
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
        sa.CheckConstraint(
            "length(bundle_sha256) = 64", name="ck_dft_run_releases_sha256"
        ),
        sa.CheckConstraint(
            "bundle_size_bytes > 0", name="ck_dft_run_releases_size"
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["dft.runs.id"],
            name="fk_dft_run_releases_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "bundle_object_key", name="uq_dft_run_releases_object_key"
        ),
        sa.UniqueConstraint("run_id", name="uq_dft_run_releases_run_id"),
        schema="dft",
    )


def downgrade() -> None:
    op.drop_table("run_releases", schema="dft")
    op.drop_constraint(
        "ck_dft_runs_bundle_size", "runs", type_="check", schema="dft"
    )
    op.drop_constraint(
        "ck_dft_runs_bundle_sha256", "runs", type_="check", schema="dft"
    )
    op.drop_column("runs", "bundle_size_bytes", schema="dft")
    op.drop_column("runs", "bundle_sha256", schema="dft")
    op.drop_column("runs", "bundle_key", schema="dft")
