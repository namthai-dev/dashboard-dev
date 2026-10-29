"""add synthesis bundle intake and artifacts

Revision ID: 0002_synthesis_intake_artifacts
Revises: 0001_create_synthesis_schema
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_synthesis_intake_artifacts"
down_revision: str | None = "0001_create_synthesis_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "runs",
        sa.Column("bundle_key", sa.String(length=512), nullable=True),
        schema="synthesis",
    )
    op.add_column(
        "runs",
        sa.Column("bundle_sha256", sa.String(length=64), nullable=True),
        schema="synthesis",
    )
    op.add_column(
        "runs",
        sa.Column("bundle_size_bytes", sa.BigInteger(), nullable=True),
        schema="synthesis",
    )
    op.create_check_constraint(
        "ck_synthesis_runs_bundle_sha256",
        "runs",
        "bundle_sha256 IS NULL OR length(bundle_sha256) = 64",
        schema="synthesis",
    )
    op.create_check_constraint(
        "ck_synthesis_runs_bundle_size",
        "runs",
        "bundle_size_bytes IS NULL OR bundle_size_bytes > 0",
        schema="synthesis",
    )

    op.create_table(
        "run_artifacts",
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
            "kind IN ('LOG', 'NETLIST', 'SCHEMATIC')",
            name="ck_synthesis_run_artifacts_kind",
        ),
        sa.CheckConstraint(
            "size_bytes > 0", name="ck_synthesis_run_artifacts_size_bytes"
        ),
        sa.CheckConstraint(
            "length(sha256) = 64", name="ck_synthesis_run_artifacts_sha256"
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["synthesis.runs.id"],
            name="fk_synthesis_run_artifacts_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "object_key", name="uq_synthesis_run_artifacts_object_key"
        ),
        schema="synthesis",
    )
    op.create_index(
        "ix_synthesis_run_artifacts_run_kind",
        "run_artifacts",
        ["run_id", "kind"],
        unique=False,
        schema="synthesis",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_synthesis_run_artifacts_run_kind",
        table_name="run_artifacts",
        schema="synthesis",
    )
    op.drop_table("run_artifacts", schema="synthesis")
    op.drop_constraint(
        "ck_synthesis_runs_bundle_size",
        "runs",
        type_="check",
        schema="synthesis",
    )
    op.drop_constraint(
        "ck_synthesis_runs_bundle_sha256",
        "runs",
        type_="check",
        schema="synthesis",
    )
    op.drop_column("runs", "bundle_size_bytes", schema="synthesis")
    op.drop_column("runs", "bundle_sha256", schema="synthesis")
    op.drop_column("runs", "bundle_key", schema="synthesis")
