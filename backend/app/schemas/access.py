from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.client_ip import is_valid_ip, normalize_ip


def _validate_ip(value: str) -> str:
    normalized = normalize_ip(value)
    if not normalized or not is_valid_ip(normalized):
        raise ValueError("请输入合法的 IPv4 或 IPv6 地址")
    return normalized


class AccessMeRead(BaseModel):
    ip: str
    role: str


class IpBindingCreate(BaseModel):
    ip_address: str = Field(..., min_length=1, max_length=64)
    role: Literal["admin", "meta_mgr", "meta_reader"] = "meta_reader"
    remark: Optional[str] = Field(default=None, max_length=255)

    @field_validator("ip_address")
    @classmethod
    def validate_ip(cls, value: str) -> str:
        return _validate_ip(value)

    @field_validator("remark")
    @classmethod
    def strip_remark(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class IpBindingUpdate(BaseModel):
    role: Literal["admin", "meta_mgr", "meta_reader"]
    remark: Optional[str] = Field(default=None, max_length=255)

    @field_validator("remark")
    @classmethod
    def strip_remark(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class IpBindingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ip_address: str
    role: str
    remark: Optional[str] = None
    created_at: datetime
    updated_at: datetime
