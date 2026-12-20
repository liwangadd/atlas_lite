from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.mixins import IdMixin, SoftDeleteMixin, TimestampMixin, VersionMixin


class DataSource(Base, IdMixin, SoftDeleteMixin, VersionMixin, TimestampMixin):
    __tablename__ = "data_source"
    __table_args__ = (
        UniqueConstraint("name", "uniq_slot", name="uq_data_source_name_slot"),
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="数据源名称")
    source_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="mysql", comment="类型：mysql/hive/clickhouse等"
    )
    cluster_name: Mapped[Optional[str]] = mapped_column(
        String(128), nullable=True, comment="所属集群/环境"
    )
    host: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="主机地址")
    port: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, comment="端口")
    owner: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="负责人")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="描述说明")
    custom_attributes: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="自定义扩展属性 JSON"
    )


class DatabaseMeta(Base, IdMixin, SoftDeleteMixin, VersionMixin, TimestampMixin):
    __tablename__ = "database_meta"
    __table_args__ = (
        UniqueConstraint("data_source_id", "name", "uniq_slot", name="uq_database_meta_ds_name_slot"),
        Index("ix_database_meta_deleted_ds", "is_deleted", "data_source_id"),
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="数据库名")
    display_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, comment="中文展示名")
    owner: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="负责人")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="描述说明")
    custom_attributes: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="自定义扩展属性 JSON"
    )
    data_source_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("data_source.id"),
        nullable=False,
        index=True,
        comment="所属数据源ID",
    )
