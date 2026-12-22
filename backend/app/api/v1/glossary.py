from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.deps import ClientAccess, get_current_access, require_editor
from app.db.session import get_db
from app.schemas.glossary import (
    GlossaryCategoryCreate,
    GlossaryCategoryRead,
    GlossaryCategoryUpdate,
    GlossaryTermCreate,
    GlossaryTermRead,
    GlossaryTermUpdate,
    TermLinkPayload,
)
from app.services.glossary import (
    create_category,
    create_term,
    delete_category,
    delete_term,
    get_term,
    link_term,
    list_categories,
    list_terms,
    unlink_term,
    update_category,
    update_term,
)

router = APIRouter(prefix="/glossary", tags=["glossary"])


@router.get("/categories", response_model=List[GlossaryCategoryRead])
def list_categories_endpoint(
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return list_categories(db)


@router.post("/categories", response_model=GlossaryCategoryRead, status_code=201)
def create_category_endpoint(
    payload: GlossaryCategoryCreate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return create_category(db, payload)


@router.put("/categories/{cat_id}", response_model=GlossaryCategoryRead)
def update_category_endpoint(
    cat_id: int,
    payload: GlossaryCategoryUpdate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return update_category(db, cat_id, payload)


@router.delete("/categories/{cat_id}", status_code=204)
def delete_category_endpoint(
    cat_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    delete_category(db, cat_id)
    return Response(status_code=204)


@router.get("/terms", response_model=List[GlossaryTermRead])
def list_terms_endpoint(
    category_id: Optional[int] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return list_terms(db, category_id=category_id, keyword=keyword)


@router.post("/terms", response_model=GlossaryTermRead, status_code=201)
def create_term_endpoint(
    payload: GlossaryTermCreate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return create_term(db, payload)


@router.get("/terms/{term_id}", response_model=GlossaryTermRead)
def get_term_endpoint(
    term_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return get_term(db, term_id)


@router.put("/terms/{term_id}", response_model=GlossaryTermRead)
def update_term_endpoint(
    term_id: int,
    payload: GlossaryTermUpdate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return update_term(db, term_id, payload)


@router.delete("/terms/{term_id}", status_code=204)
def delete_term_endpoint(
    term_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    delete_term(db, term_id)
    return Response(status_code=204)


@router.post("/links", status_code=201)
def link_term_endpoint(
    payload: TermLinkPayload,
    db: Session = Depends(get_db),
    access: ClientAccess = Depends(require_editor),
):
    lnk = link_term(db, payload, actor_name=access.ip)
    return {"id": lnk.id}


@router.delete("/links/{link_id}", status_code=204)
def unlink_term_endpoint(
    link_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    unlink_term(db, link_id)
    return Response(status_code=204)
