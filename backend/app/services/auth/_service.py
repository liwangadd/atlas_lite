from __future__ import annotations

from typing import List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthenticationError, commit_or_conflict
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import UserCreate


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
