"""add STA releases and optional artifact references

Revision ID: 0003_sta_releases
Revises: 0002_sta_intake_artifacts
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_sta_releases"
down_revision: str | None = "0002_sta_intake_artifacts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "runs",
        "netlist_artifact_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
        schema="sta",
    )
    op.alter_column(
        "runs",
        "constraints_artifact_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
        schema="sta",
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
            "length(bundle_sha256) = 64", name="ck_sta_run_releases_sha256"
        ),
        sa.CheckConstraint(
            "bundle_size_bytes > 0", name="ck_sta_run_releases_size"
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["sta.runs.id"],
            name="fk_sta_run_releases_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "bundle_object_key", name="uq_sta_run_releases_object_key"
        ),
        sa.UniqueConstraint("run_id", name="uq_sta_run_releases_run_id"),
        schema="sta",
    )


def downgrade() -> None:
    op.drop_table("run_releases", schema="sta")
    op.alter_column(
        "runs",
        "constraints_artifact_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
        schema="sta",
    )
    op.alter_column(
        "runs",
        "netlist_artifact_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
        schema="sta",
    )
