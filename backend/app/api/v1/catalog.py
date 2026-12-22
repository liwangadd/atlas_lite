from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.deps import ClientAccess, get_current_access, require_editor
from app.core.pagination import PaginationPage, PaginationParams
from app.db.session import get_db
from app.schemas.datasource import (
    CatalogOverviewRead,
    CatalogTreeNode,
    DatabaseCreate,
    DatabaseRead,
    DatabaseUpdate,
    DataSourceCreate,
    DataSourceRead,
    DataSourceUpdate,
)
from app.schemas.table_meta import (
    ColumnCreate,
    ColumnRead,
    ColumnUpdate,
    TableCreate,
    TableDetailRead,
    TableListItem,
    TableUpdate,
)
from app.services.catalog import (
    create_column,
    create_data_source,
    create_database,
    create_table,
    delete_column,
    delete_data_source,
    delete_database,
    delete_table,
    get_catalog_overview,
    get_catalog_tree,
    get_table_detail,
    list_data_sources,
    list_databases,
    list_tables,
    update_column,
    update_data_source,
    update_database,
    update_table,
)

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.get("/overview", response_model=CatalogOverviewRead)
def get_catalog_overview_endpoint(
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return get_catalog_overview(db)


@router.get("/tree", response_model=List[CatalogTreeNode])
def get_catalog_tree_endpoint(
    parent_key: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return get_catalog_tree(db, parent_key=parent_key)


@router.get("/data-sources", response_model=List[DataSourceRead])
def list_data_sources_endpoint(
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return list_data_sources(db)


@router.post("/data-sources", response_model=DataSourceRead, status_code=201)
def create_data_source_endpoint(
    payload: DataSourceCreate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return create_data_source(db, payload)


@router.put("/data-sources/{ds_id}", response_model=DataSourceRead)
def update_data_source_endpoint(
    ds_id: int,
    payload: DataSourceUpdate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return update_data_source(db, ds_id, payload)


@router.delete("/data-sources/{ds_id}", status_code=204)
def delete_data_source_endpoint(
    ds_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    delete_data_source(db, ds_id)
    return Response(status_code=204)


@router.get("/databases", response_model=List[DatabaseRead])
def list_databases_endpoint(
    data_source_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    return list_databases(db, data_source_id=data_source_id)


@router.post("/databases", response_model=DatabaseRead, status_code=201)
def create_database_endpoint(
    payload: DatabaseCreate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return create_database(db, payload)


@router.put("/databases/{db_id}", response_model=DatabaseRead)
def update_database_endpoint(
    db_id: int,
    payload: DatabaseUpdate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return update_database(db, db_id, payload)


@router.delete("/databases/{db_id}", status_code=204)
def delete_database_endpoint(
    db_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    delete_database(db, db_id)
    return Response(status_code=204)


@router.get("/tables", response_model=PaginationPage[TableListItem])
def list_tables_endpoint(
    data_source_id: Optional[int] = None,
    database_id: Optional[int] = None,
    table_type: Optional[str] = None,
    owner: Optional[str] = None,
    classification_id: Optional[int] = None,
    keyword: Optional[str] = None,
    pagination: PaginationParams = Depends(),
    db: Session = Depends(get_db),
    access: ClientAccess = Depends(get_current_access),
):
    items, total = list_tables(
        db,
        page=pagination.page,
        page_size=pagination.page_size,
        data_source_id=data_source_id,
        database_id=database_id,
        table_type=table_type,
        owner=owner,
        classification_id=classification_id,
        keyword=keyword,
        client_ip=access.ip,
    )
    return PaginationPage(
        items=items,
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.post("/tables", response_model=TableDetailRead, status_code=201)
def create_table_endpoint(
    payload: TableCreate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return create_table(db, payload)


@router.get("/tables/{table_id}", response_model=TableDetailRead)
def get_table_detail_endpoint(
    table_id: int,
    db: Session = Depends(get_db),
    access: ClientAccess = Depends(get_current_access),
):
    return get_table_detail(db, table_id, client_ip=access.ip)


@router.put("/tables/{table_id}", response_model=TableDetailRead)
def update_table_endpoint(
    table_id: int,
    payload: TableUpdate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return update_table(db, table_id, payload)


@router.delete("/tables/{table_id}", status_code=204)
def delete_table_endpoint(
    table_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    delete_table(db, table_id)
    return Response(status_code=204)


@router.post("/tables/{table_id}/columns", response_model=ColumnRead, status_code=201)
def create_column_endpoint(
    table_id: int,
    payload: ColumnCreate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return create_column(db, table_id, payload)


@router.put("/columns/{col_id}", response_model=ColumnRead)
def update_column_endpoint(
    col_id: int,
    payload: ColumnUpdate,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return update_column(db, col_id, payload)


@router.delete("/columns/{col_id}", status_code=204)
def delete_column_endpoint(
    col_id: int,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    delete_column(db, col_id)
    return Response(status_code=204)
