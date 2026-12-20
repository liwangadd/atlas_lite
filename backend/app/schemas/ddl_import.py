from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field

from app.schemas.table_meta import ColumnCreate


class DdlParseRequest(BaseModel):
    sql_text: str = Field(..., min_length=1)


class DdlParsedTable(BaseModel):
    name: str
    display_name: Optional[str] = None
    table_type: str = "table"
    description: Optional[str] = None
    storage_format: Optional[str] = None
    raw_sql: str = ""
    columns: List[ColumnCreate] = Field(default_factory=list)


class DdlParseResponse(BaseModel):
    tables: List[DdlParsedTable]
    warnings: List[str] = Field(default_factory=list)


class DdlImportCommitRequest(BaseModel):
    database_id: int
    owner: Optional[str] = None
    overwrite_existing: bool = False
    tables: List[DdlParsedTable]


class BatchImportSummary(BaseModel):
    created_tables: int
    updated_tables: int
    skipped_tables: int
    created_columns: int
    errors: List[str] = Field(default_factory=list)
