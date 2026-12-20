"""catalog performance indexes

Revision ID: 0003_perf_indexes
Revises: 0002_column_meta
Create Date: 2026-12-20 12:40:00
"""
from __future__ import annotations

from alembic import op

revision = "0003_perf_indexes"
down_revision = "0002_column_meta"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_table_meta_deleted_db_updated",
        "table_meta",
        ["is_deleted", "database_id", "updated_at"],
        unique=False,
    )
    op.create_index(
        "ix_table_meta_deleted_type",
        "table_meta",
        ["is_deleted", "table_type"],
        unique=False,
    )
    op.create_index(
        "ix_database_meta_deleted_ds",
        "database_meta",
        ["is_deleted", "data_source_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_database_meta_deleted_ds", table_name="database_meta")
    op.drop_index("ix_table_meta_deleted_type", table_name="table_meta")
    op.drop_index("ix_table_meta_deleted_db_updated", table_name="table_meta")
