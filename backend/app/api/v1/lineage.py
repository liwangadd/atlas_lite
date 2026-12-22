from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.deps import ClientAccess, get_current_access, require_editor
from app.db.session import get_db
from app.schemas.lineage import (
    LineageEdgeCreate,
    LineageEdgeRead,
    LineageGraphResponse,
    LineageProcessCreate,
    LineageProcessRead,
    LineageProcessUpdate,
)
from app.services.lineage import (
    create_edge,
    create_process,
    delete_edge,
    delete_process,
    get_lineage_graph,
    get_process,
    list_processes,
    update_process,
)

router = APIRouter(prefix="/lineage", tags=["lineage"])


@router.get("/graph", response_model=LineageGraphResponse)
def get_lineage_graph_endpoint(
    table_id: Optional[int] = None,
    direction: str = Query("both", pattern="^(both|upstream|downstream)$"),
    depth: int = Query(3, ge=1, le=5),
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return get_lineage_graph(db, table_id=table_id, direction=direction, depth=depth)


@router.get("/processes", response_model=List[LineageProcessRead])
def list_processes_endpoint(
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return list_processes(db, keyword=keyword)


@router.post("/processes", response_model=LineageProcessRead, status_code=201)
def create_process_endpoint(
    payload: LineageProcessCreate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return create_process(db, payload)


@router.get("/processes/{process_id}", response_model=LineageProcessRead)
def get_process_endpoint(
    process_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return get_process(db, process_id)


@router.put("/processes/{process_id}", response_model=LineageProcessRead)
def update_process_endpoint(
    process_id: int,
    payload: LineageProcessUpdate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return update_process(db, process_id, payload)


@router.delete("/processes/{process_id}", status_code=204)
def delete_process_endpoint(
    process_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    delete_process(db, process_id)
    return Response(status_code=204)


@router.post("/edges", response_model=LineageEdgeRead, status_code=201)
def create_edge_endpoint(
    payload: LineageEdgeCreate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return LineageEdgeRead.model_validate(create_edge(db, payload))


@router.delete("/edges/{edge_id}", status_code=204)
def delete_edge_endpoint(
    edge_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    delete_edge(db, edge_id)
    return Response(status_code=204)
