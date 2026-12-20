from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy import JSON, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.mixins import IdMixin, TimestampMixin


class FavoriteAsset(Base, IdMixin, TimestampMixin):
    __tablename__ = "favorite_asset"
    __table_args__ = (
        UniqueConstraint("user_id", "entity_type", "entity_id", name="uq_favorite_asset_key"),
    )

    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True, comment="实体类型")
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="实体ID")
    note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="收藏备注")
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
        comment="所属用户ID",
    )


class SavedSearch(Base, IdMixin, TimestampMixin):
    __tablename__ = "saved_search"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_saved_search_user_name"),
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="搜索条件名称")
    keyword: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="关键词")
    filters_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="筛选条件 JSON"
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
        comment="所属用户ID",
    )
