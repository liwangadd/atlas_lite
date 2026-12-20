from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.mixins import IdMixin


class AuditLog(Base, IdMixin):
    """不可变元数据变更审计日志。"""

    __tablename__ = "audit_log"

    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False, index=True, comment="操作发生时间"
    )
    actor_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, comment="操作人ID")
    actor_name: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", server_default="", comment="操作人快照"
    )
    actor_ip: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="来源IP")
    action: Mapped[str] = mapped_column(String(32), nullable=False, index=True, comment="动作类型")
    entity_type: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True, comment="对象类型"
    )
    entity_id: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True, index=True, comment="对象ID"
    )
    entity_label: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, comment="对象名称快照"
    )
    summary: Mapped[Optional[str]] = mapped_column(String(512), nullable=True, comment="操作摘要")
    changes: Mapped[Optional[list]] = mapped_column(
        JSON, nullable=True, comment="字段级变更：[{field,label,before,after}]"
    )
    request_method: Mapped[Optional[str]] = mapped_column(String(8), nullable=True, comment="HTTP方法")
    request_path: Mapped[Optional[str]] = mapped_column(String(256), nullable=True, comment="请求路径")
