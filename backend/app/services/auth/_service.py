from __future__ import annotations

import logging
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AuthenticationError, ConflictError, commit_or_conflict
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import UserCreate

logger = logging.getLogger(__name__)


def authenticate_user(db: Session, username: str, password: str) -> tuple[str, User]:
    user = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise AuthenticationError("用户名或密码错误", code="INVALID_CREDENTIALS")
    token = create_access_token(user.username, role=user.role, extra={"uid": user.id})
    return token, user


def create_user(db: Session, payload: UserCreate) -> User:
    user = User(
        username=payload.username.strip(),
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    commit_or_conflict(db, fallback_detail="创建用户失败", fallback_code="USER_CREATE_CONFLICT")
    db.refresh(user)
    return user


def list_users(db: Session) -> List[User]:
    return list(db.execute(select(User).order_by(User.id.asc())).scalars().all())


def ensure_initial_admin(db: Session) -> Optional[User]:
    """启动时确保初始管理员存在；已存在时不修改其密码与角色。"""
    username = settings.security.initial_admin_username.strip()
    existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if existing is not None:
        return None

    admin = User(
        username=username,
        display_name="管理员",
        password_hash=hash_password(settings.security.initial_admin_password),
        role="admin",
        is_active=True,
    )
    db.add(admin)
    try:
        commit_or_conflict(db, fallback_detail="初始化管理员失败", fallback_code="INITIAL_ADMIN_CONFLICT")
    except ConflictError as exc:
        if exc.code != "USERNAME_EXISTS":
            raise
        # 并发启动时另一个进程可能已经创建，视为初始化完成
        logger.info("管理员用户 %s 已由其他进程创建", username)
        return None
    db.refresh(admin)
    logger.info("已初始化管理员用户 %s", username)
    return admin
