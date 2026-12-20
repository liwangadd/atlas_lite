from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.user_pref import FavoriteCreate, FavoriteRead, SavedSearchCreate, SavedSearchRead
from app.services.workspace import (
    add_favorite,
    create_saved_search,
    delete_saved_search,
    list_favorites,
    list_saved_searches,
    remove_favorite,
    toggle_favorite,
)

router = APIRouter(prefix="/workspace", tags=["workspace"])


@router.get("/favorites", response_model=List[FavoriteRead])
def list_favorites_endpoint(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_favorites(db, current_user.id)


@router.post("/favorites", response_model=FavoriteRead, status_code=201)
def add_favorite_endpoint(
    payload: FavoriteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return add_favorite(db, current_user.id, payload)


@router.post("/favorites/toggle")
def toggle_favorite_endpoint(
    payload: FavoriteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return toggle_favorite(db, current_user.id, payload)


@router.delete("/favorites/{favorite_id}", status_code=204)
def remove_favorite_endpoint(
    favorite_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    remove_favorite(db, current_user.id, favorite_id)
    return Response(status_code=204)


@router.get("/saved-searches", response_model=List[SavedSearchRead])
def list_saved_searches_endpoint(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_saved_searches(db, current_user.id)


@router.post("/saved-searches", response_model=SavedSearchRead, status_code=201)
def create_saved_search_endpoint(
    payload: SavedSearchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return create_saved_search(db, current_user.id, payload)


@router.delete("/saved-searches/{search_id}", status_code=204)
def delete_saved_search_endpoint(
    search_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    delete_saved_search(db, current_user.id, search_id)
    return Response(status_code=204)
