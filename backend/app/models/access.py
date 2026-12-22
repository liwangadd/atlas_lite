from __future__ import annotations

from typing import Optional

from sqlalchemy import String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.mixins import IdMixin, TimestampMixin


class IpRoleBinding(Base, IdMixin, TimestampMixin):
    __tablename__ = "ip_role_binding"
    __table_args__ = (UniqueConstraint("ip_address", name="uq_ip_role_binding_ip"),)

    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, comment="绑定的请求方 IP")
    role: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="meta_reader",
        server_default="meta_reader",
        comment="角色：admin/meta_mgr/meta_reader",
    )
    remark: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="备注")
