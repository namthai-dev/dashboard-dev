"""add deliverable intake to dv runs

Revision ID: 0002_dv_deliverable_intake
Revises: 0001_create_dv_schema
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_dv_deliverable_intake"
down_revision: str | None = "0001_create_dv_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dv_runs",
        sa.Column("bundle_key", sa.String(length=512), nullable=True),
        schema="dv",
    )
    op.add_column(
        "dv_runs",
        sa.Column("bundle_sha256", sa.String(length=64), nullable=True),
        schema="dv",
    )
    op.add_column(
        "dv_runs",
        sa.Column("bundle_size_bytes", sa.BigInteger(), nullable=True),
        schema="dv",
    )
    op.create_check_constraint(
        "ck_dv_runs_bundle_sha256",
        "dv_runs",
        "bundle_sha256 IS NULL OR length(bundle_sha256) = 64",
        schema="dv",
    )
    op.create_check_constraint(
        "ck_dv_runs_bundle_size",
        "dv_runs",
        "bundle_size_bytes IS NULL OR bundle_size_bytes > 0",
        schema="dv",
    )

    op.create_table(
        "dv_tests",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("top_module", sa.String(length=200), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column(
            "log_artifact_id", postgresql.UUID(as_uuid=True), nullable=True
        ),
        sa.Column(
            "vcd_artifact_id", postgresql.UUID(as_uuid=True), nullable=True
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'PASS', 'FAIL')", name="ck_dv_tests_status"
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["dv.dv_runs.id"],
            name="fk_dv_tests_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "name", name="uq_dv_tests_run_name"),
        schema="dv",
    )
    op.create_index(
        "ix_dv_tests_run", "dv_tests", ["run_id"], unique=False, schema="dv"
    )


def downgrade() -> None:
    op.drop_index("ix_dv_tests_run", table_name="dv_tests", schema="dv")
    op.drop_table("dv_tests", schema="dv")
    op.drop_constraint(
        "ck_dv_runs_bundle_size", "dv_runs", type_="check", schema="dv"
    )
    op.drop_constraint(
        "ck_dv_runs_bundle_sha256", "dv_runs", type_="check", schema="dv"
    )
    op.drop_column("dv_runs", "bundle_size_bytes", schema="dv")
    op.drop_column("dv_runs", "bundle_sha256", schema="dv")
    op.drop_column("dv_runs", "bundle_key", schema="dv")
