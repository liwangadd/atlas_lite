from __future__ import annotations

import ipaddress
from typing import Optional


def normalize_ip(value: Optional[str]) -> str:
    """将请求来源 IP 归一化为压缩文本；IPv4-mapped IPv6 统一还原为 IPv4。"""
    raw = (value or "").strip()
    if not raw:
        return ""
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return raw
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return str(ip.ipv4_mapped)
    return ip.compressed


def is_valid_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value.strip())
    except ValueError:
        return False
    return True
