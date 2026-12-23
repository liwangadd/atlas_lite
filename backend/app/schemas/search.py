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
    table_display_name: Optional[str] = None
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
    table_display_name: Optional[str] = None
    path: str
