from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_admin
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import LoginRequest, TokenResponse, UserCreate, UserRead
from app.services.auth import authenticate_user, create_user, list_users

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login_endpoint(payload: LoginRequest, db: Session = Depends(get_db)):
    token, user = authenticate_user(db, payload.username, payload.password)
    return TokenResponse(access_token=token, user=UserRead.model_validate(user))


@router.get("/me", response_model=UserRead)
def get_me_endpoint(current_user: User = Depends(get_current_user)):
    return UserRead.model_validate(current_user)


@router.get("/users", response_model=List[UserRead])
def list_users_endpoint(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    return [UserRead.model_validate(u) for u in list_users(db)]


@router.post("/users", response_model=UserRead, status_code=201)
def create_user_endpoint(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    return UserRead.model_validate(create_user(db, payload))
