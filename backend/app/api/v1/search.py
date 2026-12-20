from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_admin
from app.core.pagination import PaginationParams
from app.db.session import get_db
from app.models.user import User
from app.schemas.search import (
    QuickSearchItem,
    SearchIndexRebuildResult,
    SearchIndexStatus,
    SearchResponse,
)
from app.services.search import (
    get_search_index_status,
    quick_search,
    rebuild_search_index,
    search_assets,
)

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResponse)
def search_assets_endpoint(
    keyword: Optional[str] = None,
    entity_type: Optional[str] = None,
    source_type: Optional[str] = None,
    data_source_id: Optional[int] = None,
    database_id: Optional[int] = None,
    classification_id: Optional[int] = None,
    owner: Optional[str] = None,
    pagination: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    return search_assets(
        db,
        keyword=keyword,
        entity_type=entity_type,
        source_type=source_type,
        data_source_id=data_source_id,
        database_id=database_id,
        classification_id=classification_id,
        owner=owner,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/quick", response_model=List[QuickSearchItem])
def quick_search_endpoint(
    keyword: str = Query(""),
    entity_type: Optional[str] = None,
    limit: int = Query(12, ge=1, le=30),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    return quick_search(db, keyword=keyword, entity_type=entity_type, limit=limit)


@router.get("/index", response_model=SearchIndexStatus)
def search_index_status_endpoint(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """磁盘搜索索引状态（是否可用 / 规模 / 是否落后于主库）。"""
    return get_search_index_status(db)


@router.post("/index/rebuild", response_model=SearchIndexRebuildResult)
def search_index_rebuild_endpoint(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """全量重建磁盘搜索索引（管理员）。"""
    return rebuild_search_index(db)
