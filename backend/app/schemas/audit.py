from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    actor_id: Optional[int] = None
    actor_name: str
    actor_ip: Optional[str] = None
    action: str
    entity_type: str
    entity_id: Optional[int] = None
    entity_label: Optional[str] = None
    summary: Optional[str] = None
    changes: Optional[List[Dict[str, Any]]] = None
    request_method: Optional[str] = None
    request_path: Optional[str] = None
