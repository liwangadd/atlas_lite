from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.classification import ClassificationRead

SourceTypeLiteral = Literal[
    "mysql", "postgresql", "hive", "clickhouse", "oracle", "starrocks", "doris", "other"
]


class DataSourceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    source_type: SourceTypeLiteral = "mysql"
    cluster_name: Optional[str] = Field(default=None, max_length=128)
    host: Optional[str] = Field(default=None, max_length=255)
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    owner: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None


class DataSourceUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    source_type: Optional[SourceTypeLiteral] = None
    cluster_name: Optional[str] = Field(default=None, max_length=128)
    host: Optional[str] = Field(default=None, max_length=255)
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    owner: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    version: Optional[int] = None


class DataSourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    source_type: str
    cluster_name: Optional[str] = None
    host: Optional[str] = None
    port: Optional[int] = None
    owner: Optional[str] = None
    description: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    version: int
    database_count: int = 0
    table_count: int = 0
    created_at: datetime
    updated_at: datetime


class DatabaseCreate(BaseModel):
    data_source_id: int
    name: str = Field(..., min_length=1, max_length=128)
    display_name: Optional[str] = Field(default=None, max_length=128)
    owner: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None


class DatabaseUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    display_name: Optional[str] = Field(default=None, max_length=128)
    owner: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    version: Optional[int] = None


class DatabaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    data_source_id: int
    data_source_name: str = ""
    source_type: str = ""
    name: str
    display_name: Optional[str] = None
    owner: Optional[str] = None
    description: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    version: int
    table_count: int = 0
    created_at: datetime
    updated_at: datetime


class CatalogTreeNode(BaseModel):
    key: str
    node_type: str
    id: int
    title: str
    subtitle: Optional[str] = None
    source_type: Optional[str] = None
    table_type: Optional[str] = None
    table_count: int = 0
    has_children: bool = False
    children: List["CatalogTreeNode"] = Field(default_factory=list)


CatalogTreeNode.model_rebuild()


class CatalogOverviewRead(BaseModel):
    data_source_count: int
    database_count: int
    table_count: int
    classification_count: int
    data_sources: List[DataSourceRead]
    databases: List[DatabaseRead]
    classifications: List[ClassificationRead]
    tree_roots: List[CatalogTreeNode]
