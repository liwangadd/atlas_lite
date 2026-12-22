"""ip role access replacing login users

Revision ID: 0005_ip_access
Revises: 0004_column_text
Create Date: 2026-12-22 20:25:00
"""
from __future__ import annotations

import hashlib
import json

import sqlalchemy as sa

from alembic import op

revision = "0005_ip_access"
down_revision = "0004_column_text"
branch_labels = None
depends_on = None


def _json_text(value):
    if value is None:
        return None
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def upgrade() -> None:
    op.create_table(
        "ip_role_binding",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("ip_address", sa.String(length=64), nullable=False, comment="绑定的请求方 IP"),
        sa.Column(
            "role",
            sa.String(length=32),
            server_default="meta_reader",
            nullable=False,
            comment="角色：admin/meta_mgr/meta_reader",
        ),
        sa.Column("remark", sa.String(length=255), nullable=True, comment="备注"),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ip_address", name="uq_ip_role_binding_ip"),
    )

    conn = op.get_bind()
    fav_rows = [
        dict(row)
        for row in conn.execute(
            sa.text(
                "SELECT id, entity_type, entity_id, note, user_id, created_at, updated_at "
                "FROM favorite_asset"
            )
        )
        .mappings()
        .all()
    ]
    saved_rows = [
        dict(row)
        for row in conn.execute(
            sa.text(
                "SELECT id, name, keyword, filters_json, user_id, created_at, updated_at "
                "FROM saved_search"
            )
        )
        .mappings()
        .all()
    ]

    op.drop_table("favorite_asset")
    op.drop_table("saved_search")

    op.create_table(
        "favorite_asset",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("entity_type", sa.String(length=32), nullable=False, comment="实体类型"),
        sa.Column("entity_id", sa.Integer(), nullable=False, comment="实体ID"),
        sa.Column("note", sa.String(length=255), nullable=True, comment="收藏备注"),
        sa.Column("client_ip", sa.String(length=64), nullable=False, comment="所属请求方 IP"),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "client_ip", "entity_type", "entity_id", name="uq_favorite_asset_client_ip_key"
        ),
    )
    op.create_index("ix_favorite_asset_entity_type", "favorite_asset", ["entity_type"])
    op.create_index("ix_favorite_asset_entity_id", "favorite_asset", ["entity_id"])
    op.create_index("ix_favorite_asset_client_ip", "favorite_asset", ["client_ip"])

    op.create_table(
        "saved_search",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="搜索条件名称"),
        sa.Column("keyword", sa.String(length=255), nullable=True, comment="关键词"),
        sa.Column("filters_json", sa.JSON(), nullable=True, comment="筛选条件 JSON"),
        sa.Column("client_ip", sa.String(length=64), nullable=False, comment="所属请求方 IP"),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("client_ip", "name", name="uq_saved_search_client_ip_name"),
    )
    op.create_index("ix_saved_search_client_ip", "saved_search", ["client_ip"])

    if fav_rows:
        conn.execute(
            sa.text(
                "INSERT INTO favorite_asset "
                "(id, entity_type, entity_id, note, client_ip, created_at, updated_at) "
                "VALUES (:id, :entity_type, :entity_id, :note, :client_ip, :created_at, :updated_at)"
            ),
            [{**row, "client_ip": f"legacy-user-{row['user_id']}"} for row in fav_rows],
        )
    if saved_rows:
        conn.execute(
            sa.text(
                "INSERT INTO saved_search "
                "(id, name, keyword, filters_json, client_ip, created_at, updated_at) "
                "VALUES (:id, :name, :keyword, :filters_json, :client_ip, :created_at, :updated_at)"
            ),
            [{**row, "client_ip": f"legacy-user-{row['user_id']}", "filters_json": _json_text(row["filters_json"])} for row in saved_rows],
        )

    op.drop_table("users")


def downgrade() -> None:
    conn = op.get_bind()
    fav_rows = [
        dict(row)
        for row in conn.execute(
            sa.text(
                "SELECT id, entity_type, entity_id, note, client_ip, created_at, updated_at "
                "FROM favorite_asset"
            )
        )
        .mappings()
        .all()
    ]
    saved_rows = [
        dict(row)
        for row in conn.execute(
            sa.text(
                "SELECT id, name, keyword, filters_json, client_ip, created_at, updated_at "
                "FROM saved_search"
            )
        )
        .mappings()
        .all()
    ]

    op.drop_table("favorite_asset")
    op.drop_table("saved_search")

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("username", sa.String(length=64), nullable=False, comment="登录用户名"),
        sa.Column("display_name", sa.String(length=64), nullable=False, comment="显示名称"),
        sa.Column("password_hash", sa.String(length=255), nullable=False, comment="bcrypt 密码哈希"),
        sa.Column(
            "role",
            sa.String(length=32),
            server_default="viewer",
            nullable=False,
            comment="角色：admin/steward/viewer",
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("1"),
            nullable=False,
            comment="是否启用",
        ),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username", name="uq_users_username"),
    )

    op.create_table(
        "favorite_asset",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("entity_type", sa.String(length=32), nullable=False, comment="实体类型"),
        sa.Column("entity_id", sa.Integer(), nullable=False, comment="实体ID"),
        sa.Column("note", sa.String(length=255), nullable=True, comment="收藏备注"),
        sa.Column("user_id", sa.Integer(), nullable=False, comment="所属用户ID"),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"
        ),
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
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="创建时间"
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, comment="更新时间"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "name", name="uq_saved_search_user_name"),
    )
    op.create_index("ix_saved_search_user_id", "saved_search", ["user_id"])

    ip_to_user_id = {}
    for ip in sorted({row["client_ip"] for row in fav_rows + saved_rows}):
        username = "legacy_" + hashlib.sha1(ip.encode("utf-8")).hexdigest()[:24]
        res = conn.execute(
            sa.text(
                "INSERT INTO users (username, display_name, password_hash, role, is_active) "
                "VALUES (:username, :display_name, :password_hash, :role, :is_active)"
            ),
            {
                "username": username,
                "display_name": ip[:64],
                "password_hash": "",
                "role": "viewer",
                "is_active": False,
            },
        )
        ip_to_user_id[ip] = res.lastrowid

    if fav_rows:
        conn.execute(
            sa.text(
                "INSERT INTO favorite_asset "
                "(id, entity_type, entity_id, note, user_id, created_at, updated_at) "
                "VALUES (:id, :entity_type, :entity_id, :note, :user_id, :created_at, :updated_at)"
            ),
            [{**row, "user_id": ip_to_user_id[row["client_ip"]]} for row in fav_rows],
        )
    if saved_rows:
        conn.execute(
            sa.text(
                "INSERT INTO saved_search "
                "(id, name, keyword, filters_json, user_id, created_at, updated_at) "
                "VALUES (:id, :name, :keyword, :filters_json, :user_id, :created_at, :updated_at)"
            ),
            [{**row, "user_id": ip_to_user_id[row["client_ip"]], "filters_json": _json_text(row["filters_json"])} for row in saved_rows],
        )

    op.drop_table("ip_role_binding")
