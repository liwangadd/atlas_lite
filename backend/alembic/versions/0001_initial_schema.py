"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-19 10:45:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("username", sa.String(length=64), nullable=False, comment="登录用户名"),
        sa.Column("display_name", sa.String(length=64), nullable=False, comment="显示名称"),
        sa.Column("password_hash", sa.String(length=255), nullable=False, comment="bcrypt 密码哈希"),
        sa.Column("role", sa.String(length=32), server_default="viewer", nullable=False, comment="角色：admin/steward/viewer"),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False, comment="是否启用"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username", name="uq_users_username"),
    )

    op.create_table(
        "data_source",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="数据源名称"),
        sa.Column("source_type", sa.String(length=32), nullable=False, comment="类型：mysql/hive/clickhouse等"),
        sa.Column("cluster_name", sa.String(length=128), nullable=True, comment="所属集群/环境"),
        sa.Column("host", sa.String(length=255), nullable=True, comment="主机地址"),
        sa.Column("port", sa.Integer(), nullable=True, comment="端口"),
        sa.Column("owner", sa.String(length=64), nullable=True, comment="负责人"),
        sa.Column("description", sa.Text(), nullable=True, comment="描述说明"),
        sa.Column("custom_attributes", sa.JSON(), nullable=True, comment="自定义扩展属性 JSON"),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("0"), nullable=False, comment="是否已删除"),
        sa.Column("deleted_at", sa.DateTime(), nullable=True, comment="删除时间"),
        sa.Column("uniq_slot", sa.Integer(), server_default=sa.text("0"), nullable=False, comment="唯一键槽位"),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False, comment="乐观锁版本号"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", "uniq_slot", name="uq_data_source_name_slot"),
    )

    op.create_table(
        "database_meta",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="数据库名"),
        sa.Column("display_name", sa.String(length=128), nullable=True, comment="中文展示名"),
        sa.Column("owner", sa.String(length=64), nullable=True, comment="负责人"),
        sa.Column("description", sa.Text(), nullable=True, comment="描述说明"),
        sa.Column("custom_attributes", sa.JSON(), nullable=True, comment="自定义扩展属性 JSON"),
        sa.Column("data_source_id", sa.Integer(), nullable=False, comment="所属数据源ID"),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("0"), nullable=False, comment="是否已删除"),
        sa.Column("deleted_at", sa.DateTime(), nullable=True, comment="删除时间"),
        sa.Column("uniq_slot", sa.Integer(), server_default=sa.text("0"), nullable=False, comment="唯一键槽位"),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False, comment="乐观锁版本号"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["data_source_id"], ["data_source.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("data_source_id", "name", "uniq_slot", name="uq_database_meta_ds_name_slot"),
    )
    op.create_index("ix_database_meta_data_source_id", "database_meta", ["data_source_id"])

    op.create_table(
        "table_meta",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="表名"),
        sa.Column("display_name", sa.String(length=128), nullable=True, comment="中文展示名"),
        sa.Column("table_type", sa.String(length=32), server_default="table", nullable=False, comment="表类型"),
        sa.Column("owner", sa.String(length=64), nullable=True, comment="负责人"),
        sa.Column("description", sa.Text(), nullable=True, comment="描述说明"),
        sa.Column("row_count_estimate", sa.Integer(), nullable=True, comment="估算行数"),
        sa.Column("storage_format", sa.String(length=64), nullable=True, comment="存储格式/引擎"),
        sa.Column("ddl_sql", sa.Text(), nullable=True, comment="原始 DDL SQL"),
        sa.Column("custom_attributes", sa.JSON(), nullable=True, comment="自定义扩展属性 JSON"),
        sa.Column("database_id", sa.Integer(), nullable=False, comment="所属数据库ID"),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("0"), nullable=False, comment="是否已删除"),
        sa.Column("deleted_at", sa.DateTime(), nullable=True, comment="删除时间"),
        sa.Column("uniq_slot", sa.Integer(), server_default=sa.text("0"), nullable=False, comment="唯一键槽位"),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False, comment="乐观锁版本号"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["database_id"], ["database_meta.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("database_id", "name", "uniq_slot", name="uq_table_meta_db_name_slot"),
    )
    op.create_index("ix_table_meta_database_id", "table_meta", ["database_id"])

    op.create_table(
        "column_meta",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="字段名"),
        sa.Column("data_type", sa.String(length=128), nullable=False, comment="字段类型"),
        sa.Column("comment", sa.String(length=512), nullable=True, comment="字段注释"),
        sa.Column("ordinal_position", sa.Integer(), server_default=sa.text("0"), nullable=False, comment="字段顺序"),
        sa.Column("is_primary_key", sa.Boolean(), server_default=sa.text("0"), nullable=False, comment="是否主键"),
        sa.Column("is_nullable", sa.Boolean(), server_default=sa.text("1"), nullable=False, comment="是否允许为空"),
        sa.Column("is_partition_key", sa.Boolean(), server_default=sa.text("0"), nullable=False, comment="是否分区键"),
        sa.Column("default_value", sa.String(length=255), nullable=True, comment="默认值"),
        sa.Column("custom_attributes", sa.JSON(), nullable=True, comment="自定义扩展属性 JSON"),
        sa.Column("table_id", sa.Integer(), nullable=False, comment="所属表ID"),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("0"), nullable=False, comment="是否已删除"),
        sa.Column("deleted_at", sa.DateTime(), nullable=True, comment="删除时间"),
        sa.Column("uniq_slot", sa.Integer(), server_default=sa.text("0"), nullable=False, comment="唯一键槽位"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["table_id"], ["table_meta.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("table_id", "name", "uniq_slot", name="uq_column_meta_table_name_slot"),
    )
    op.create_index("ix_column_meta_table_id", "column_meta", ["table_id"])

    op.create_table(
        "classification",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("name", sa.String(length=64), nullable=False, comment="标签名称"),
        sa.Column("description", sa.Text(), nullable=True, comment="标签说明"),
        sa.Column("color", sa.String(length=32), server_default="blue", nullable=False, comment="色位标识"),
        sa.Column("attribute_defs", sa.JSON(), nullable=True, comment="属性定义列表"),
        sa.Column("parent_id", sa.Integer(), nullable=True, comment="父分类ID"),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("0"), nullable=False, comment="是否已删除"),
        sa.Column("deleted_at", sa.DateTime(), nullable=True, comment="删除时间"),
        sa.Column("uniq_slot", sa.Integer(), server_default=sa.text("0"), nullable=False, comment="唯一键槽位"),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False, comment="乐观锁版本号"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["parent_id"], ["classification.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", "uniq_slot", name="uq_classification_name_slot"),
    )
    op.create_index("ix_classification_parent_id", "classification", ["parent_id"])

    op.create_table(
        "entity_classification",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("entity_type", sa.String(length=32), nullable=False, comment="实体类型"),
        sa.Column("entity_id", sa.Integer(), nullable=False, comment="实体ID"),
        sa.Column("attributes_json", sa.JSON(), nullable=True, comment="标签属性值 JSON"),
        sa.Column("propagate_to_lineage", sa.Boolean(), server_default=sa.text("1"), nullable=False, comment="是否沿血缘向下游表传播"),
        sa.Column("propagate_to_columns", sa.Boolean(), server_default=sa.text("0"), nullable=False, comment="是否向子字段传播"),
        sa.Column("created_by", sa.String(length=64), nullable=True, comment="打标人"),
        sa.Column("classification_id", sa.Integer(), nullable=False, comment="分类标签ID"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["classification_id"], ["classification.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("entity_type", "entity_id", "classification_id", name="uq_entity_classification_key"),
    )
    op.create_index("ix_entity_classification_entity_type", "entity_classification", ["entity_type"])
    op.create_index("ix_entity_classification_entity_id", "entity_classification", ["entity_id"])
    op.create_index("ix_entity_classification_classification_id", "entity_classification", ["classification_id"])

    op.create_table(
        "blocked_propagation",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("entity_type", sa.String(length=32), nullable=False, comment="被屏蔽目标类型"),
        sa.Column("entity_id", sa.Integer(), nullable=False, comment="被屏蔽目标ID"),
        sa.Column("source_entity_type", sa.String(length=32), nullable=False, comment="传播来源类型"),
        sa.Column("source_entity_id", sa.Integer(), nullable=False, comment="传播来源ID"),
        sa.Column("reason", sa.String(length=255), nullable=True, comment="屏蔽原因"),
        sa.Column("created_by", sa.String(length=64), nullable=True, comment="操作人"),
        sa.Column("classification_id", sa.Integer(), nullable=False, comment="分类标签ID"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["classification_id"], ["classification.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "entity_type", "entity_id", "classification_id", "source_entity_type", "source_entity_id",
            name="uq_blocked_propagation_key",
        ),
    )
    op.create_index("ix_blocked_propagation_entity_type", "blocked_propagation", ["entity_type"])
    op.create_index("ix_blocked_propagation_entity_id", "blocked_propagation", ["entity_id"])
    op.create_index("ix_blocked_propagation_classification_id", "blocked_propagation", ["classification_id"])

    op.create_table(
        "lineage_process",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="任务/作业名称"),
        sa.Column("process_type", sa.String(length=32), server_default="sql", nullable=False, comment="任务类型"),
        sa.Column("owner", sa.String(length=64), nullable=True, comment="负责人"),
        sa.Column("description", sa.Text(), nullable=True, comment="任务描述"),
        sa.Column("sql_text", sa.Text(), nullable=True, comment="转换逻辑 SQL"),
        sa.Column("custom_attributes", sa.JSON(), nullable=True, comment="自定义扩展属性 JSON"),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("0"), nullable=False, comment="是否已删除"),
        sa.Column("deleted_at", sa.DateTime(), nullable=True, comment="删除时间"),
        sa.Column("uniq_slot", sa.Integer(), server_default=sa.text("0"), nullable=False, comment="唯一键槽位"),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False, comment="乐观锁版本号"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", "uniq_slot", name="uq_lineage_process_name_slot"),
    )

    op.create_table(
        "lineage_edge",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("direction", sa.String(length=16), nullable=False, comment="方向"),
        sa.Column("process_id", sa.Integer(), nullable=False, comment="血缘任务ID"),
        sa.Column("table_id", sa.Integer(), nullable=False, comment="表ID"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["process_id"], ["lineage_process.id"]),
        sa.ForeignKeyConstraint(["table_id"], ["table_meta.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("process_id", "direction", "table_id", name="uq_lineage_edge_key"),
    )
    op.create_index("ix_lineage_edge_process_id", "lineage_edge", ["process_id"])
    op.create_index("ix_lineage_edge_table_id", "lineage_edge", ["table_id"])

    op.create_table(
        "glossary_category",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="分类名称"),
        sa.Column("description", sa.Text(), nullable=True, comment="分类说明"),
        sa.Column("parent_key", sa.Integer(), server_default=sa.text("0"), nullable=False, comment="唯一键辅助列"),
        sa.Column("parent_id", sa.Integer(), nullable=True, comment="父分类ID"),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("0"), nullable=False, comment="是否已删除"),
        sa.Column("deleted_at", sa.DateTime(), nullable=True, comment="删除时间"),
        sa.Column("uniq_slot", sa.Integer(), server_default=sa.text("0"), nullable=False, comment="唯一键槽位"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["parent_id"], ["glossary_category.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("parent_key", "name", "uniq_slot", name="uq_glossary_category_parent_name_slot"),
    )
    op.create_index("ix_glossary_category_parent_id", "glossary_category", ["parent_id"])

    op.create_table(
        "glossary_term",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="术语名称"),
        sa.Column("short_description", sa.String(length=255), nullable=True, comment="简短摘要"),
        sa.Column("long_description", sa.Text(), nullable=True, comment="详细定义"),
        sa.Column("abbreviation", sa.String(length=64), nullable=True, comment="英文缩写"),
        sa.Column("usage_example", sa.Text(), nullable=True, comment="口径与使用示例"),
        sa.Column("owner", sa.String(length=64), nullable=True, comment="口径负责人"),
        sa.Column("category_id", sa.Integer(), nullable=False, comment="所属分类ID"),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("0"), nullable=False, comment="是否已删除"),
        sa.Column("deleted_at", sa.DateTime(), nullable=True, comment="删除时间"),
        sa.Column("uniq_slot", sa.Integer(), server_default=sa.text("0"), nullable=False, comment="唯一键槽位"),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False, comment="乐观锁版本号"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["category_id"], ["glossary_category.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("category_id", "name", "uniq_slot", name="uq_glossary_term_cat_name_slot"),
    )
    op.create_index("ix_glossary_term_category_id", "glossary_term", ["category_id"])

    op.create_table(
        "entity_term_link",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("entity_type", sa.String(length=32), nullable=False, comment="实体类型"),
        sa.Column("entity_id", sa.Integer(), nullable=False, comment="实体ID"),
        sa.Column("created_by", sa.String(length=64), nullable=True, comment="关联人"),
        sa.Column("term_id", sa.Integer(), nullable=False, comment="术语ID"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["term_id"], ["glossary_term.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("term_id", "entity_type", "entity_id", name="uq_entity_term_link_key"),
    )
    op.create_index("ix_entity_term_link_entity_type", "entity_term_link", ["entity_type"])
    op.create_index("ix_entity_term_link_entity_id", "entity_term_link", ["entity_id"])
    op.create_index("ix_entity_term_link_term_id", "entity_term_link", ["term_id"])

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="操作发生时间"),
        sa.Column("actor_id", sa.Integer(), nullable=True, comment="操作人ID"),
        sa.Column("actor_name", sa.String(length=64), server_default="", nullable=False, comment="操作人快照"),
        sa.Column("actor_ip", sa.String(length=64), nullable=True, comment="来源IP"),
        sa.Column("action", sa.String(length=32), nullable=False, comment="动作类型"),
        sa.Column("entity_type", sa.String(length=32), nullable=False, comment="对象类型"),
        sa.Column("entity_id", sa.Integer(), nullable=True, comment="对象ID"),
        sa.Column("entity_label", sa.String(length=255), nullable=True, comment="对象名称快照"),
        sa.Column("summary", sa.String(length=512), nullable=True, comment="操作摘要"),
        sa.Column("changes", sa.JSON(), nullable=True, comment="字段级变更"),
        sa.Column("request_method", sa.String(length=8), nullable=True, comment="HTTP方法"),
        sa.Column("request_path", sa.String(length=256), nullable=True, comment="请求路径"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"])
    op.create_index("ix_audit_log_action", "audit_log", ["action"])
    op.create_index("ix_audit_log_entity_type", "audit_log", ["entity_type"])
    op.create_index("ix_audit_log_entity_id", "audit_log", ["entity_id"])

    op.create_table(
        "favorite_asset",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("entity_type", sa.String(length=32), nullable=False, comment="实体类型"),
        sa.Column("entity_id", sa.Integer(), nullable=False, comment="实体ID"),
        sa.Column("note", sa.String(length=255), nullable=True, comment="收藏备注"),
        sa.Column("user_id", sa.Integer(), nullable=False, comment="所属用户ID"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "entity_type", "entity_id", name="uq_favorite_asset_key"),
    )
    op.create_index("ix_favorite_asset_entity_type", "favorite_asset", ["entity_type"])
    op.create_index("ix_favorite_asset_entity_id", "favorite_asset", ["entity_id"])
    op.create_index("ix_favorite_asset_user_id", "favorite_asset", ["user_id"])

    op.create_table(
        "saved_search",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="搜索条件名称"),
        sa.Column("keyword", sa.String(length=255), nullable=True, comment="关键词"),
        sa.Column("filters_json", sa.JSON(), nullable=True, comment="筛选条件 JSON"),
        sa.Column("user_id", sa.Integer(), nullable=False, comment="所属用户ID"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "name", name="uq_saved_search_user_name"),
    )
    op.create_index("ix_saved_search_user_id", "saved_search", ["user_id"])


def downgrade() -> None:
    op.drop_table("saved_search")
    op.drop_table("favorite_asset")
    op.drop_table("audit_log")
    op.drop_table("entity_term_link")
    op.drop_table("glossary_term")
    op.drop_table("glossary_category")
    op.drop_table("lineage_edge")
    op.drop_table("lineage_process")
    op.drop_table("blocked_propagation")
    op.drop_table("entity_classification")
    op.drop_table("classification")
    op.drop_table("column_meta")
    op.drop_table("table_meta")
    op.drop_table("database_meta")
    op.drop_table("data_source")
    op.drop_table("users")
