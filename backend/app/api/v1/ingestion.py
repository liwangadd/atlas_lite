from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.deps import ClientAccess, get_current_access, require_editor
from app.db.session import get_db
from app.schemas.ddl_import import (
    BatchImportSummary,
    DdlImportCommitRequest,
    DdlParseRequest,
    DdlParseResponse,
)
from app.services.ingestion import (
    export_metadata,
    import_ddl_commit,
    import_from_file,
    parse_ddl_sql,
)

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


@router.post("/ddl/parse", response_model=DdlParseResponse)
def parse_ddl_endpoint(
    payload: DdlParseRequest,
    _access: ClientAccess = Depends(require_editor),
):
    return parse_ddl_sql(payload.sql_text)


@router.post("/ddl/commit", response_model=BatchImportSummary)
def commit_ddl_endpoint(
    payload: DdlImportCommitRequest,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    return import_ddl_commit(db, payload)


@router.post("/import-file", response_model=BatchImportSummary)
async def import_file_endpoint(
    database_id: int = Form(...),
    owner: Optional[str] = Form(default=None),
    overwrite_existing: bool = Form(default=False),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(require_editor),
):
    content = await file.read()
    return import_from_file(
        db,
        database_id,
        file.filename or "upload.json",
        content,
        owner=owner,
        overwrite_existing=overwrite_existing,
    )


@router.get("/export")
def export_metadata_endpoint(
    fmt: str = Query("json", pattern="^(json|csv|xlsx)$"),
    database_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _access: ClientAccess = Depends(get_current_access),
):
    data, media_type, filename = export_metadata(db, fmt=fmt, database_id=database_id)
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
