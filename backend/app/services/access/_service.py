from __future__ import annotations

import logging
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.client_ip import is_valid_ip, normalize_ip
from app.core.config import settings
from app.core.errors import ConflictError, NotFoundError, commit_or_conflict
from app.models.access import IpRoleBinding
from app.schemas.access import IpBindingCreate, IpBindingUpdate

logger = logging.getLogger(__name__)


def get_binding_by_ip(db: Session, ip_address: str) -> Optional[IpRoleBinding]:
    return db.execute(
        select(IpRoleBinding).where(IpRoleBinding.ip_address == normalize_ip(ip_address))
    ).scalar_one_or_none()


def list_bindings(db: Session) -> List[IpRoleBinding]:
    return list(
        db.execute(select(IpRoleBinding).order_by(IpRoleBinding.id.asc())).scalars().all()
    )


def create_binding(db: Session, payload: IpBindingCreate) -> IpRoleBinding:
    row = IpRoleBinding(
        ip_address=payload.ip_address,
        role=payload.role,
        remark=payload.remark,
    )
    db.add(row)
    commit_or_conflict(
        db, fallback_detail="该 IP 已绑定访问角色", fallback_code="IP_BINDING_EXISTS"
    )
    db.refresh(row)
    return row


def update_binding(db: Session, binding_id: int, payload: IpBindingUpdate) -> IpRoleBinding:
    row = db.get(IpRoleBinding, binding_id)
    if row is None:
        raise NotFoundError("IP 绑定记录不存在", code="IP_BINDING_NOT_FOUND")
    row.role = payload.role
    row.remark = payload.remark
    db.commit()
    db.refresh(row)
    return row


def delete_binding(db: Session, binding_id: int) -> None:
    row = db.get(IpRoleBinding, binding_id)
    if row is None:
        raise NotFoundError("IP 绑定记录不存在", code="IP_BINDING_NOT_FOUND")
    db.delete(row)
    db.commit()


def ensure_bootstrap_admin_ips(db: Session) -> List[IpRoleBinding]:
    """启动时确保配置的引导管理员 IP 已绑定为 admin；已存在的绑定保持原角色不变。"""
    created: List[IpRoleBinding] = []
    seen = set()
    for raw_ip in settings.access.bootstrap_admin_ips:
        ip = normalize_ip(raw_ip)
        if not ip or ip in seen or not is_valid_ip(ip):
            if raw_ip and not is_valid_ip(normalize_ip(raw_ip)):
                logger.warning("忽略无效的引导管理员 IP：%s", raw_ip)
            continue
        seen.add(ip)
        existing = get_binding_by_ip(db, ip)
        if existing is not None:
            continue
        row = IpRoleBinding(ip_address=ip, role="admin", remark="启动引导管理员")
        db.add(row)
        try:
            commit_or_conflict(
                db, fallback_detail="初始化管理员 IP 失败", fallback_code="BOOTSTRAP_ADMIN_CONFLICT"
            )
        except ConflictError as exc:
            if exc.code != "IP_BINDING_EXISTS":
                raise
            logger.info("管理员 IP %s 已由其他进程创建", ip)
            continue
        db.refresh(row)
        created.append(row)
        logger.info("已初始化管理员 IP %s", ip)
    return created
