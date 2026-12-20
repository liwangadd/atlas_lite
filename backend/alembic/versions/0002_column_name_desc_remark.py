"""column chinese name, description, remark

Revision ID: 0002_column_meta
Revises: 0001_initial
Create Date: 2026-12-19 16:00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_column_meta"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("column_meta") as batch_op:
        batch_op.add_column(
            sa.Column("description", sa.String(length=512), nullable=True, comment="字段说明")
        )
        batch_op.add_column(
            sa.Column("remark", sa.String(length=512), nullable=True, comment="字段备注")
        )
        batch_op.alter_column(
            "comment",
            existing_type=sa.String(length=512),
            existing_nullable=True,
            existing_comment="字段注释",
            comment="字段中文名",
        )


def downgrade() -> None:
    with op.batch_alter_table("column_meta") as batch_op:
        batch_op.alter_column(
            "comment",
            existing_type=sa.String(length=512),
            existing_nullable=True,
            existing_comment="字段中文名",
            comment="字段注释",
        )
        batch_op.drop_column("remark")
        batch_op.drop_column("description")
