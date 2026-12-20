from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class GlossaryCategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: Optional[str] = None
    parent_id: Optional[int] = None


class GlossaryCategoryUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    description: Optional[str] = None
    parent_id: Optional[int] = None


class GlossaryCategoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: Optional[str] = None
    parent_id: Optional[int] = None
    term_count: int = 0
    created_at: datetime
    updated_at: datetime


class GlossaryTermBrief(BaseModel):
    id: int
    name: str
    category_id: int
    category_name: str = ""
    abbreviation: Optional[str] = None
    link_id: Optional[int] = None


class GlossaryTermCreate(BaseModel):
    category_id: int
    name: str = Field(..., min_length=1, max_length=128)
    short_description: Optional[str] = Field(default=None, max_length=255)
    long_description: Optional[str] = None
    abbreviation: Optional[str] = Field(default=None, max_length=64)
    usage_example: Optional[str] = None
    owner: Optional[str] = Field(default=None, max_length=64)


class GlossaryTermUpdate(BaseModel):
    category_id: Optional[int] = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    short_description: Optional[str] = Field(default=None, max_length=255)
    long_description: Optional[str] = None
    abbreviation: Optional[str] = Field(default=None, max_length=64)
    usage_example: Optional[str] = None
    owner: Optional[str] = Field(default=None, max_length=64)
    version: Optional[int] = None


class LinkedAssetRead(BaseModel):
    link_id: int
    entity_type: str
    entity_id: int
    entity_name: str
    table_id: int
    table_name: str
    database_name: str
    data_source_name: str
    created_by: Optional[str] = None


class GlossaryTermRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int
    category_name: str = ""
    name: str
    short_description: Optional[str] = None
    long_description: Optional[str] = None
    abbreviation: Optional[str] = None
    usage_example: Optional[str] = None
    owner: Optional[str] = None
    version: int
    linked_count: int = 0
    linked_assets: List[LinkedAssetRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TermLinkPayload(BaseModel):
    term_id: int
    entity_type: str = Field(..., pattern="^(table|column)$")
    entity_id: int
