from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.pagination import PaginationPage, PaginationParams
from app.db.session import get_db
from app.models.user import User
from app.schemas.audit import AuditLogRead
from app.services.audit import list_audit_logs

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/logs", response_model=PaginationPage[AuditLogRead])
def list_audit_logs_endpoint(
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    action: Optional[str] = None,
    actor_name: Optional[str] = None,
    keyword: Optional[str] = None,
    pagination: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    items, total = list_audit_logs(
        db,
        page=pagination.page,
        page_size=pagination.page_size,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor_name=actor_name,
        keyword=keyword,
    )
    return PaginationPage(
        items=[AuditLogRead.model_validate(i) for i in items],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )
