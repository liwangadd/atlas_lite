from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.classification import EffectiveTagRead
from app.schemas.glossary import GlossaryTermBrief

TableTypeLiteral = Literal["table", "view", "external", "materialized_view"]


class ColumnCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    data_type: str = Field(..., min_length=1, max_length=128)
    comment: Optional[str] = Field(default=None, max_length=512)
    description: Optional[str] = Field(default=None, max_length=512)
    remark: Optional[str] = Field(default=None, max_length=512)
    ordinal_position: int = 0
    is_primary_key: bool = False
    is_nullable: bool = True
    is_partition_key: bool = False
    default_value: Optional[str] = Field(default=None, max_length=255)
    custom_attributes: Optional[Dict[str, Any]] = None


class ColumnUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    data_type: Optional[str] = Field(default=None, min_length=1, max_length=128)
    comment: Optional[str] = Field(default=None, max_length=512)
    description: Optional[str] = Field(default=None, max_length=512)
    remark: Optional[str] = Field(default=None, max_length=512)
    ordinal_position: Optional[int] = None
    is_primary_key: Optional[bool] = None
    is_nullable: Optional[bool] = None
    is_partition_key: Optional[bool] = None
    default_value: Optional[str] = Field(default=None, max_length=255)
    custom_attributes: Optional[Dict[str, Any]] = None


class ColumnRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    table_id: int
    name: str
    data_type: str
    comment: Optional[str] = None
    description: Optional[str] = None
    remark: Optional[str] = None
    ordinal_position: int
    is_primary_key: bool
    is_nullable: bool
    is_partition_key: bool
    default_value: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    tags: List[EffectiveTagRead] = Field(default_factory=list)
    terms: List[GlossaryTermBrief] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TableCreate(BaseModel):
    database_id: int
    name: str = Field(..., min_length=1, max_length=128)
    display_name: Optional[str] = Field(default=None, max_length=128)
    table_type: TableTypeLiteral = "table"
    owner: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = None
    row_count_estimate: Optional[int] = Field(default=None, ge=0)
    storage_format: Optional[str] = Field(default=None, max_length=64)
    ddl_sql: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    columns: List[ColumnCreate] = Field(default_factory=list)


class TableUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    display_name: Optional[str] = Field(default=None, max_length=128)
    table_type: Optional[TableTypeLiteral] = None
    owner: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = None
    row_count_estimate: Optional[int] = Field(default=None, ge=0)
    storage_format: Optional[str] = Field(default=None, max_length=64)
    ddl_sql: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    version: Optional[int] = None


class TableListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    database_id: int
    database_name: str = ""
    data_source_id: int = 0
    data_source_name: str = ""
    source_type: str = ""
    name: str
    display_name: Optional[str] = None
    table_type: str
    owner: Optional[str] = None
    description: Optional[str] = None
    row_count_estimate: Optional[int] = None
    storage_format: Optional[str] = None
    column_count: int = 0
    tags: List[EffectiveTagRead] = Field(default_factory=list)
    terms: List[GlossaryTermBrief] = Field(default_factory=list)
    is_favorited: bool = False
    version: int
    updated_at: datetime


class TableDetailRead(TableListItem):
    ddl_sql: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    columns: List[ColumnRead] = Field(default_factory=list)
    upstream_count: int = 0
    downstream_count: int = 0
    created_at: datetime


class DashboardStatsRead(BaseModel):
    data_source_count: int
    database_count: int
    table_count: int
    column_count: int
    classification_count: int
    lineage_process_count: int
    glossary_term_count: int
    tagged_table_count: int
    described_table_count: int
    source_type_distribution: List[Dict[str, Any]]
    top_tags: List[Dict[str, Any]]
    recent_audits: List[Dict[str, Any]]
    favorite_tables: List[TableListItem]
