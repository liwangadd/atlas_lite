from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

ProcessTypeLiteral = Literal["sql", "spark", "flink", "etl", "bi", "manual"]
LineageDirectionLiteral = Literal["input", "output"]


class LineageProcessCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    process_type: ProcessTypeLiteral = "sql"
    owner: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = None
    sql_text: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    input_table_ids: List[int] = Field(default_factory=list)
    output_table_ids: List[int] = Field(default_factory=list)


class LineageProcessUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    process_type: Optional[ProcessTypeLiteral] = None
    owner: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = None
    sql_text: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    input_table_ids: Optional[List[int]] = None
    output_table_ids: Optional[List[int]] = None
    version: Optional[int] = None


class LineageProcessRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    process_type: str
    owner: Optional[str] = None
    description: Optional[str] = None
    sql_text: Optional[str] = None
    custom_attributes: Optional[Dict[str, Any]] = None
    input_table_ids: List[int] = Field(default_factory=list)
    output_table_ids: List[int] = Field(default_factory=list)
    input_table_names: List[str] = Field(default_factory=list)
    output_table_names: List[str] = Field(default_factory=list)
    version: int
    created_at: datetime
    updated_at: datetime


class LineageEdgeCreate(BaseModel):
    process_id: int
    table_id: int
    direction: LineageDirectionLiteral


class LineageEdgeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    process_id: int
    table_id: int
    direction: str


class LineageGraphNode(BaseModel):
    id: str  # "table:1" or "process:2"
    node_type: str  # "table" | "process"
    entity_id: int
    label: str
    subtitle: str = ""
    table_type: Optional[str] = None
    source_type: Optional[str] = None
    process_type: Optional[str] = None
    owner: Optional[str] = None
    is_center: bool = False
    tags: List[Dict[str, str]] = Field(default_factory=list)


class LineageGraphEdge(BaseModel):
    id: str
    source: str
    target: str
    direction: str
    edge_id: int


class LineageGraphResponse(BaseModel):
    center_table_id: Optional[int] = None
    nodes: List[LineageGraphNode]
    edges: List[LineageGraphEdge]
