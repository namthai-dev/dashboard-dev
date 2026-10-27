"""create rtl schema

Revision ID: 0001_create_rtl_schema
Revises:
Create Date: 2026-10-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_create_rtl_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS rtl")
    op.create_table(
        "modules",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'ACTIVE'"),
            nullable=False,
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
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
            "status IN ('ACTIVE', 'ARCHIVED')", name="ck_rtl_modules_status"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "name", name="uq_rtl_modules_project_name"),
        schema="rtl",
    )
    op.create_index(
        "ix_rtl_modules_project_created",
        "modules",
        ["project_id", "created_at"],
        unique=False,
        schema="rtl",
    )

    op.create_table(
        "module_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("module_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("commit_id", sa.String(length=100), nullable=False),
        sa.Column("branch", sa.String(length=200), nullable=False),
        sa.Column(
            "source_files",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'OPEN'"),
            nullable=False,
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("sealed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sealed_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('OPEN', 'SEALED')", name="ck_rtl_module_revisions_status"
        ),
        sa.CheckConstraint(
            "(status = 'SEALED') = (sealed_at IS NOT NULL)",
            name="ck_rtl_module_revisions_sealed",
        ),
        sa.ForeignKeyConstraint(
            ["module_id"],
            ["rtl.modules.id"],
            name="fk_rtl_module_revisions_module_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "module_id", "commit_id", name="uq_rtl_module_revisions_module_commit"
        ),
        schema="rtl",
    )
    op.create_index(
        "ix_rtl_module_revisions_module_created",
        "module_revisions",
        ["module_id", "created_at"],
        unique=False,
        schema="rtl",
    )

    op.create_table(
        "artifacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column("uploaded_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("size_bytes > 0", name="ck_rtl_artifacts_size_bytes"),
        sa.CheckConstraint("length(sha256) = 64", name="ck_rtl_artifacts_sha256"),
        sa.ForeignKeyConstraint(
            ["revision_id"],
            ["rtl.module_revisions.id"],
            name="fk_rtl_artifacts_revision_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("object_key", name="uq_rtl_artifacts_object_key"),
        schema="rtl",
    )
    op.create_index(
        "ix_rtl_artifacts_revision_created",
        "artifacts",
        ["revision_id", "created_at"],
        unique=False,
        schema="rtl",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_rtl_artifacts_revision_created", table_name="artifacts", schema="rtl"
    )
    op.drop_table("artifacts", schema="rtl")
    op.drop_index(
        "ix_rtl_module_revisions_module_created",
        table_name="module_revisions",
        schema="rtl",
    )
    op.drop_table("module_revisions", schema="rtl")
    op.drop_index("ix_rtl_modules_project_created", table_name="modules", schema="rtl")
    op.drop_table("modules", schema="rtl")
    op.execute("DROP SCHEMA IF EXISTS rtl")
