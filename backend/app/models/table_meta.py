from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.mixins import IdMixin, SoftDeleteMixin, TimestampMixin, VersionMixin


class TableMeta(Base, IdMixin, SoftDeleteMixin, VersionMixin, TimestampMixin):
    __tablename__ = "table_meta"
    __table_args__ = (
        UniqueConstraint("database_id", "name", "uniq_slot", name="uq_table_meta_db_name_slot"),
        Index("ix_table_meta_deleted_db_updated", "is_deleted", "database_id", "updated_at"),
        Index("ix_table_meta_deleted_type", "is_deleted", "table_type"),
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="表名")
    display_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, comment="中文展示名")
    table_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="table", server_default="table", comment="表类型"
    )
    owner: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="负责人")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="描述说明")
    row_count_estimate: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True, comment="估算行数"
    )
    storage_format: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, comment="存储格式/引擎"
    )
    ddl_sql: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="原始 DDL SQL")
    custom_attributes: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="自定义扩展属性 JSON"
    )
    database_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("database_meta.id"),
        nullable=False,
        index=True,
        comment="所属数据库ID",
    )


class ColumnMeta(Base, IdMixin, SoftDeleteMixin, TimestampMixin):
    __tablename__ = "column_meta"
    __table_args__ = (
        UniqueConstraint("table_id", "name", "uniq_slot", name="uq_column_meta_table_name_slot"),
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="字段名")
    data_type: Mapped[str] = mapped_column(String(128), nullable=False, comment="字段类型")
    comment: Mapped[Optional[str]] = mapped_column(String(512), nullable=True, comment="字段中文名")
    description: Mapped[Optional[str]] = mapped_column(
        String(512), nullable=True, comment="字段说明"
    )
    remark: Mapped[Optional[str]] = mapped_column(String(512), nullable=True, comment="字段备注")
    ordinal_position: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0"), comment="字段顺序"
    )
    is_primary_key: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0"), comment="是否主键"
    )
    is_nullable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1"), comment="是否允许为空"
    )
    is_partition_key: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0"), comment="是否分区键"
    )
    default_value: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, comment="默认值"
    )
    custom_attributes: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="自定义扩展属性 JSON"
    )
    table_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("table_meta.id"),
        nullable=False,
        index=True,
        comment="所属表ID",
    )
