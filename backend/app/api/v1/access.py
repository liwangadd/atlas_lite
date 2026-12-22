from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.deps import ClientAccess, get_current_access, require_admin
from app.db.session import get_db
from app.schemas.access import AccessMeRead, IpBindingCreate, IpBindingRead, IpBindingUpdate
from app.services.access import (
    create_binding,
    delete_binding,
    list_bindings,
    update_binding,
)

router = APIRouter(prefix="/access", tags=["access"])


@router.get("/me", response_model=AccessMeRead)
def get_me_endpoint(access: ClientAccess = Depends(get_current_access)):
    return AccessMeRead(ip=access.ip, role=access.role)


@router.get("/bindings", response_model=List[IpBindingRead])
def list_bindings_endpoint(
    db: Session = Depends(get_db),
    _admin: ClientAccess = Depends(require_admin),
):
    return [IpBindingRead.model_validate(row) for row in list_bindings(db)]


@router.post("/bindings", response_model=IpBindingRead, status_code=201)
def create_binding_endpoint(
    payload: IpBindingCreate,
    db: Session = Depends(get_db),
    _admin: ClientAccess = Depends(require_admin),
):
    return IpBindingRead.model_validate(create_binding(db, payload))


@router.put("/bindings/{binding_id}", response_model=IpBindingRead)
def update_binding_endpoint(
    binding_id: int,
    payload: IpBindingUpdate,
    db: Session = Depends(get_db),
    _admin: ClientAccess = Depends(require_admin),
):
    return IpBindingRead.model_validate(update_binding(db, binding_id, payload))


@router.delete("/bindings/{binding_id}", status_code=204)
def delete_binding_endpoint(
    binding_id: int,
    db: Session = Depends(get_db),
    _admin: ClientAccess = Depends(require_admin),
):
    delete_binding(db, binding_id)
    return Response(status_code=204)
