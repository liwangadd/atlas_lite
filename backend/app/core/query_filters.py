from __future__ import annotations

from typing import Optional

from sqlalchemy import Select, or_


def apply_keyword_like(stmt: Select, keyword: Optional[str], *columns) -> Select:
    if not keyword:
        return stmt
    trimmed = keyword.strip()
    if not trimmed:
        return stmt
    pattern = f"%{trimmed}%"
    return stmt.where(or_(*[col.ilike(pattern) for col in columns]))
