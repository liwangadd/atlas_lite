from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, FrozenSet

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.client_ip import normalize_ip
from app.core.errors import ForbiddenError
from app.core.request_context import get_request_context
from app.db.session import get_db
from app.models.access import IpRoleBinding


@dataclass(frozen=True)
class ClientAccess:
    ip: str
    role: str
    binding_id: int


def get_current_access(
    request: Request,
    db: Session = Depends(get_db),
) -> ClientAccess:
    ip = normalize_ip(request.client.host if request.client else None)
    binding = db.execute(
        select(IpRoleBinding).where(IpRoleBinding.ip_address == ip)
    ).scalar_one_or_none()
    if binding is None:
        raise ForbiddenError("当前 IP 未绑定访问角色", code="IP_NOT_BOUND")
    ctx = get_request_context()
    ctx.actor_id = binding.id
    ctx.actor_name = binding.ip_address
    ctx.actor_ip = binding.ip_address
    return ClientAccess(ip=binding.ip_address, role=binding.role, binding_id=binding.id)


def require_roles(*allowed_roles: str) -> Callable[..., ClientAccess]:
    allowed: FrozenSet[str] = frozenset(allowed_roles)

    def _dependency(access: ClientAccess = Depends(get_current_access)) -> ClientAccess:
        if access.role not in allowed:
            raise ForbiddenError("当前角色无权执行此操作", code="PERMISSION_DENIED")
        return access

    return _dependency


# 便捷角色依赖：读写元数据允许 admin / meta_mgr；IP 绑定管理仅 admin
require_editor = require_roles("admin", "meta_mgr")
require_admin = require_roles("admin")
