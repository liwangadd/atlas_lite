from __future__ import annotations

from typing import Callable, Optional

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthenticationError, ForbiddenError
from app.core.request_context import get_request_context
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User


def _extract_bearer(authorization: Optional[str]) -> str:
    if not authorization:
        raise AuthenticationError("请先登录", code="AUTH_REQUIRED")
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AuthenticationError("认证头格式无效", code="INVALID_AUTH_HEADER")
    return parts[1].strip()


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    token = _extract_bearer(authorization)
    payload = decode_access_token(token)
    username = payload.get("sub")
    if not username:
        raise AuthenticationError("登录凭据无效", code="INVALID_TOKEN")
    user = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if user is None or not user.is_active:
        raise AuthenticationError("用户不存在或已禁用", code="USER_INACTIVE")
    ctx = get_request_context()
    ctx.actor_id = user.id
    ctx.actor_name = user.username
    return user


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise ForbiddenError("当前角色无权执行此操作", code="PERMISSION_DENIED")
        return current_user

    return _dependency


# 便捷角色依赖：读写元数据允许 steward / admin；管理操作仅 admin
require_editor = require_roles("admin", "steward")
require_admin = require_roles("admin")
