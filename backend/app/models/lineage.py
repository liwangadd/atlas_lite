from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy import JSON, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.mixins import IdMixin, SoftDeleteMixin, TimestampMixin, VersionMixin


class LineageProcess(Base, IdMixin, SoftDeleteMixin, VersionMixin, TimestampMixin):
    __tablename__ = "lineage_process"
    __table_args__ = (
        UniqueConstraint("name", "uniq_slot", name="uq_lineage_process_name_slot"),
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="任务/作业名称")
    process_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="sql", server_default="sql", comment="任务类型"
    )
    owner: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="负责人")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="任务描述")
    sql_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="转换逻辑 SQL")
    custom_attributes: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="自定义扩展属性 JSON"
    )


class LineageEdge(Base, IdMixin, TimestampMixin):
    __tablename__ = "lineage_edge"
    __table_args__ = (
        UniqueConstraint("process_id", "direction", "table_id", name="uq_lineage_edge_key"),
    )

    direction: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="方向：input(源表->任务) / output(任务->目标表)"
    )
    process_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("lineage_process.id"),
        nullable=False,
        index=True,
        comment="血缘任务ID",
    )
    table_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("table_meta.id"),
        nullable=False,
        index=True,
        comment="表ID",
    )
