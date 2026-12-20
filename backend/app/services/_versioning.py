from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.errors import ConflictError


def claim_version(
    db: Session,
    model,
    entity_id: int,
    expected_version: Optional[int],
    *,
    entity_label: str = "记录",
) -> None:
    """单条条件 UPDATE 原子校验并自增乐观锁版本号。"""
    if expected_version is None:
        stmt = (
            update(model)
            .where(model.id == entity_id, model.is_deleted.is_(False))
            .values(version=model.version + 1)
        )
    else:
        stmt = (
            update(model)
            .where(
                model.id == entity_id,
                model.is_deleted.is_(False),
                model.version == expected_version,
            )
            .values(version=model.version + 1)
        )
    res = db.execute(stmt)
    if res.rowcount == 0:
        raise ConflictError(
            f"{entity_label}已被其他人修改，请刷新后重试",
            code="VERSION_CONFLICT",
        )


def mark_soft_deleted(obj) -> None:
    """软删除写入：同步维护 is_deleted / deleted_at / uniq_slot。"""
    obj.is_deleted = True
    obj.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
    if hasattr(obj, "uniq_slot"):
        obj.uniq_slot = obj.id
