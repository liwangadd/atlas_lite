from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ClassificationCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    description: Optional[str] = None
    color: str = Field(default="blue", max_length=32)
    parent_id: Optional[int] = None
    attribute_defs: Optional[List[Dict[str, Any]]] = None


class ClassificationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    description: Optional[str] = None
    color: Optional[str] = Field(default=None, max_length=32)
    parent_id: Optional[int] = None
    attribute_defs: Optional[List[Dict[str, Any]]] = None
    version: Optional[int] = None


class ClassificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: Optional[str] = None
    color: str
    parent_id: Optional[int] = None
    attribute_defs: Optional[List[Dict[str, Any]]] = None
    attached_count: int = 0
    version: int
    created_at: datetime
    updated_at: datetime


class AttachTagPayload(BaseModel):
    entity_type: str = Field(..., pattern="^(table|column)$")
    entity_id: int
    classification_id: int
    attributes_json: Optional[Dict[str, Any]] = None
    propagate_to_lineage: bool = True
    propagate_to_columns: bool = False


class UpdateTagAttachmentPayload(BaseModel):
    attributes_json: Optional[Dict[str, Any]] = None
    propagate_to_lineage: Optional[bool] = None
    propagate_to_columns: Optional[bool] = None


class BlockPropagationPayload(BaseModel):
    entity_type: str = Field(..., pattern="^(table|column)$")
    entity_id: int
    classification_id: int
    source_entity_type: str = Field(..., pattern="^(table|column)$")
    source_entity_id: int
    reason: Optional[str] = Field(default=None, max_length=255)


class EffectiveTagRead(BaseModel):
    classification_id: int
    classification_name: str
    color: str
    source: str  # "direct" | "propagated"
    blocked: bool = False
    block_id: Optional[int] = None
    block_reason: Optional[str] = None
    attachment_id: Optional[int] = None
    attributes_json: Optional[Dict[str, Any]] = None
    propagate_to_lineage: bool = False
    propagate_to_columns: bool = False
    source_entity_type: str
    source_entity_id: int
    source_entity_name: str
    propagation_path: List[str] = Field(default_factory=list)


class TaggedAssetItem(BaseModel):
    entity_type: str
    entity_id: int
    entity_name: str
    table_id: int
    table_name: str
    database_name: str
    data_source_name: str
    source: str
    propagate_to_lineage: bool
    propagate_to_columns: bool
    attributes_json: Optional[Dict[str, Any]] = None
