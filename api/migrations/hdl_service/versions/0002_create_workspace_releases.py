"""create hdl workspace releases

Revision ID: 0002_create_workspace_releases
Revises: 0001_create_hdl_schema
Create Date: 2026-10-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_create_workspace_releases"
down_revision: str | None = "0001_create_hdl_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "workspace_releases",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("policy", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
            "length(bundle_sha256) = 64", name="ck_hdl_workspace_releases_sha256"
        ),
        sa.CheckConstraint(
            "bundle_size_bytes > 0", name="ck_hdl_workspace_releases_size"
        ),
        sa.ForeignKeyConstraint(
            ["revision_id"],
            ["hdl.workspace_revisions.id"],
            name="fk_hdl_workspace_releases_revision_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["hdl.workspaces.id"],
            name="fk_hdl_workspace_releases_workspace_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "bundle_object_key", name="uq_hdl_workspace_releases_object_key"
        ),
        sa.UniqueConstraint(
            "revision_id", name="uq_hdl_workspace_releases_revision_id"
        ),
        schema="hdl",
    )
    op.create_index(
        "ix_hdl_workspace_releases_workspace_published",
        "workspace_releases",
        ["workspace_id", sa.text("published_at DESC")],
        unique=False,
        schema="hdl",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_hdl_workspace_releases_workspace_published",
        table_name="workspace_releases",
        schema="hdl",
    )
    op.drop_table("workspace_releases", schema="hdl")
