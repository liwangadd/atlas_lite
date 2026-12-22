"""column meta text description and remark

Revision ID: 0004_column_text
Revises: 0003_perf_indexes
Create Date: 2026-12-22 20:00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_column_text"
down_revision = "0003_perf_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("column_meta") as batch_op:
        batch_op.alter_column(
            "description",
            existing_type=sa.String(length=512),
            type_=sa.Text(),
            existing_nullable=True,
            existing_comment="字段说明",
            comment="字段说明",
        )
        batch_op.alter_column(
            "remark",
            existing_type=sa.String(length=512),
            type_=sa.Text(),
            existing_nullable=True,
            existing_comment="字段备注",
            comment="字段备注",
        )


def downgrade() -> None:
    with op.batch_alter_table("column_meta") as batch_op:
        batch_op.alter_column(
            "description",
            existing_type=sa.Text(),
            type_=sa.String(length=512),
            existing_nullable=True,
            existing_comment="字段说明",
            comment="字段说明",
        )
        batch_op.alter_column(
            "remark",
            existing_type=sa.Text(),
            type_=sa.String(length=512),
            existing_nullable=True,
            existing_comment="字段备注",
            comment="字段备注",
        )
