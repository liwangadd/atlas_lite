from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class FavoriteCreate(BaseModel):
    entity_type: str = Field(..., pattern="^(table|database|classification|glossary_term|process)$")
    entity_id: int
    note: Optional[str] = Field(default=None, max_length=255)


class FavoriteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_ip: str
    entity_type: str
    entity_id: int
    entity_name: str = ""
    subtitle: str = ""
    note: Optional[str] = None
    table_id: Optional[int] = None
    created_at: datetime


class FavoriteListResponse(BaseModel):
    items: List[FavoriteRead]
    total: int
    page: int = 1
    page_size: int = 20
    type_counts: Dict[str, int] = Field(default_factory=dict)


class SavedSearchCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    keyword: Optional[str] = Field(default=None, max_length=255)
    filters_json: Optional[Dict[str, Any]] = None


class SavedSearchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_ip: str
    name: str
    keyword: Optional[str] = None
    filters_json: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime
