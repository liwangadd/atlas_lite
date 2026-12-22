from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.deps import ClientAccess, get_current_access, require_editor
from app.core.pagination import PaginationPage, PaginationParams
from app.db.session import get_db
from app.schemas.classification import (
    AttachTagPayload,
    BlockPropagationPayload,
    ClassificationCreate,
    ClassificationRead,
    ClassificationUpdate,
    EffectiveTagRead,
    TaggedAssetItem,
    UpdateTagAttachmentPayload,
)
from app.services.classification import (
    attach_tag,
    block_propagation,
    create_classification,
    delete_classification,
    detach_tag,
    get_entity_tags,
    list_assets_by_classification,
    list_classifications,
    unblock_propagation,
    update_classification,
    update_tag_attachment,
)

router = APIRouter(prefix="/classifications", tags=["classifications"])


@router.get("", response_model=List[ClassificationRead])
def list_classifications_endpoint(
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return list_classifications(db)


@router.post("", response_model=ClassificationRead, status_code=201)
def create_classification_endpoint(
    payload: ClassificationCreate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return create_classification(db, payload)


@router.put("/{cls_id}", response_model=ClassificationRead)
def update_classification_endpoint(
    cls_id: int,
    payload: ClassificationUpdate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return update_classification(db, cls_id, payload)


@router.delete("/{cls_id}", status_code=204)
def delete_classification_endpoint(
    cls_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    delete_classification(db, cls_id)
    return Response(status_code=204)


@router.get("/{cls_id}/assets", response_model=PaginationPage[TaggedAssetItem])
def list_classification_assets_endpoint(
    cls_id: int,
    pagination: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return list_assets_by_classification(
        db, cls_id, page=pagination.page, page_size=pagination.page_size
    )


@router.get("/entity/{entity_type}/{entity_id}", response_model=List[EffectiveTagRead])
def get_entity_tags_endpoint(
    entity_type: str,
    entity_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return get_entity_tags(db, entity_type, entity_id)


@router.post("/attach", status_code=201)
def attach_tag_endpoint(
    payload: AttachTagPayload,
    db: Session = Depends(get_db),
    access: ClientAccess = Depends(require_editor),
):
    att = attach_tag(db, payload, actor_name=access.ip)
    return {"id": att.id}


@router.put("/attachments/{attachment_id}")
def update_tag_attachment_endpoint(
    attachment_id: int,
    payload: UpdateTagAttachmentPayload,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    att = update_tag_attachment(db, attachment_id, payload)
    return {
        "id": att.id,
        "propagate_to_lineage": att.propagate_to_lineage,
        "propagate_to_columns": att.propagate_to_columns,
        "attributes_json": att.attributes_json,
    }


@router.delete("/attachments/{attachment_id}", status_code=204)
def detach_tag_endpoint(
    attachment_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    detach_tag(db, attachment_id)
    return Response(status_code=204)


@router.post("/blocks", status_code=201)
def block_propagation_endpoint(
    payload: BlockPropagationPayload,
    db: Session = Depends(get_db),
    access: ClientAccess = Depends(require_editor),
):
    blk = block_propagation(db, payload, actor_name=access.ip)
    return {"id": blk.id}


@router.delete("/blocks/{block_id}", status_code=204)
def unblock_propagation_endpoint(
    block_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    unblock_propagation(db, block_id)
    return Response(status_code=204)
