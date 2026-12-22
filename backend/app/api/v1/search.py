from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import ClientAccess, get_current_access
from app.core.pagination import PaginationParams
from app.db.session import get_db
from app.schemas.search import QuickSearchItem, SearchResponse
from app.services.search import quick_search, search_assets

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
    _access: ClientAccess = Depends(get_current_access),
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
    _access: ClientAccess = Depends(get_current_access),
):
    return quick_search(db, keyword=keyword, entity_type=entity_type, limit=limit)
