from __future__ import annotations

from typing import Optional

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.mixins import IdMixin, SoftDeleteMixin, TimestampMixin, VersionMixin


class GlossaryCategory(Base, IdMixin, SoftDeleteMixin, TimestampMixin):
    __tablename__ = "glossary_category"
    __table_args__ = (
        UniqueConstraint(
            "parent_key",
            "name",
            "uniq_slot",
            name="uq_glossary_category_parent_name_slot",
        ),
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="分类名称")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="分类说明")
    parent_key: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="唯一键辅助列（根分类=0，否则等于 parent_id）",
    )
    parent_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("glossary_category.id"),
        nullable=True,
        index=True,
        comment="父分类ID",
    )


class GlossaryTerm(Base, IdMixin, SoftDeleteMixin, VersionMixin, TimestampMixin):
    __tablename__ = "glossary_term"
    __table_args__ = (
        UniqueConstraint(
            "category_id",
            "name",
            "uniq_slot",
            name="uq_glossary_term_cat_name_slot",
        ),
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="术语名称")
    short_description: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, comment="简短摘要"
    )
    long_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="详细定义")
    abbreviation: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="英文缩写")
    usage_example: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="口径与使用示例")
    owner: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="口径负责人")
    category_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("glossary_category.id"),
        nullable=False,
        index=True,
        comment="所属分类ID",
    )


class EntityTermLink(Base, IdMixin, TimestampMixin):
    __tablename__ = "entity_term_link"
    __table_args__ = (
        UniqueConstraint("term_id", "entity_type", "entity_id", name="uq_entity_term_link_key"),
    )

    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True, comment="实体类型")
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="实体ID")
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="关联人")
    term_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("glossary_term.id"),
        nullable=False,
        index=True,
        comment="术语ID",
    )
