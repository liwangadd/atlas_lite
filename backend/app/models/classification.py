from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.mixins import IdMixin, SoftDeleteMixin, TimestampMixin, VersionMixin


class Classification(Base, IdMixin, SoftDeleteMixin, VersionMixin, TimestampMixin):
    __tablename__ = "classification"
    __table_args__ = (
        UniqueConstraint("name", "uniq_slot", name="uq_classification_name_slot"),
    )

    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="标签名称")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="标签说明")
    color: Mapped[str] = mapped_column(
        String(32), nullable=False, default="blue", server_default="blue", comment="色位标识"
    )
    attribute_defs: Mapped[Optional[list]] = mapped_column(
        JSON, nullable=True, comment="属性定义列表：[{name,type,required}]"
    )
    parent_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("classification.id"),
        nullable=True,
        index=True,
        comment="父分类ID",
    )


class EntityClassification(Base, IdMixin, TimestampMixin):
    __tablename__ = "entity_classification"
    __table_args__ = (
        UniqueConstraint(
            "entity_type",
            "entity_id",
            "classification_id",
            name="uq_entity_classification_key",
        ),
    )

    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True, comment="实体类型")
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="实体ID")
    attributes_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="标签属性值 JSON"
    )
    propagate_to_lineage: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("1"),
        comment="是否沿血缘向下游表传播",
    )
    propagate_to_columns: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("0"),
        comment="是否向子字段传播",
    )
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="打标人")
    classification_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("classification.id"),
        nullable=False,
        index=True,
        comment="分类标签ID",
    )


class BlockedPropagation(Base, IdMixin, TimestampMixin):
    __tablename__ = "blocked_propagation"
    __table_args__ = (
        UniqueConstraint(
            "entity_type",
            "entity_id",
            "classification_id",
            "source_entity_type",
            "source_entity_id",
            name="uq_blocked_propagation_key",
        ),
    )

    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True, comment="被屏蔽目标类型")
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="被屏蔽目标ID")
    source_entity_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="传播来源类型")
    source_entity_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="传播来源ID")
    reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="屏蔽原因")
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="操作人")
    classification_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("classification.id"),
        nullable=False,
        index=True,
        comment="分类标签ID",
    )
