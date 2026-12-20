from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class SearchResultItem(BaseModel):
    entity_type: str  # "table" | "column" | "classification" | "glossary_term" | "process"
    entity_id: int
    title: str
    subtitle: str = ""
    display_name: Optional[str] = None
    description: Optional[str] = None
    table_id: Optional[int] = None
    data_source_name: Optional[str] = None
    database_name: Optional[str] = None
    source_type: Optional[str] = None
    table_type: Optional[str] = None
    owner: Optional[str] = None
    tags: List[Dict[str, str]] = Field(default_factory=list)


class FacetBucket(BaseModel):
    value: str
    label: str
    count: int


class SearchResponse(BaseModel):
    items: List[SearchResultItem]
    total: int
    page: int
    page_size: int
    facets: Dict[str, List[FacetBucket]] = Field(default_factory=dict)


class QuickSearchItem(BaseModel):
    entity_type: str
    entity_id: int
    title: str
    subtitle: str
    display_name: Optional[str] = None
    path: str


class SearchIndexStatus(BaseModel):
    """磁盘搜索索引状态：可用性、规模与主库水位是否落后。"""

    enabled: bool = True
    available: bool = False
    schema_version: int = 0
    doc_count: int = 0
    token_count: int = 0
    size_bytes: int = 0
    indexed_at: Optional[str] = None
    entity_counts: Dict[str, int] = Field(default_factory=dict)
    stale: bool = False
    stale_types: List[str] = Field(default_factory=list)


class SearchIndexRebuildResult(BaseModel):
    """全量重建结果。"""

    doc_count: int
    token_count: int
    entity_counts: Dict[str, int] = Field(default_factory=dict)
    size_bytes: int
    duration_ms: int
    indexed_at: str
