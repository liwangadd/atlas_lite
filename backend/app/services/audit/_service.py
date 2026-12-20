from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.request_context import get_request_context
from app.models.audit import AuditLog

FIELD_LABELS: Dict[str, str] = {
    "name": "名称",
    "display_name": "中文展示名",
    "source_type": "数据源类型",
    "cluster_name": "集群/环境",
    "host": "主机",
    "port": "端口",
    "table_type": "表类型",
    "owner": "负责人",
    "description": "描述",
    "row_count_estimate": "估算行数",
    "storage_format": "存储格式",
    "ddl_sql": "DDL SQL",
    "data_type": "字段类型",
    "comment": "中文名",
    "remark": "备注",
    "is_primary_key": "是否主键",
    "is_nullable": "是否可空",
    "is_partition_key": "是否分区键",
    "default_value": "默认值",
    "color": "色位",
    "parent_id": "父分类ID",
    "process_type": "任务类型",
    "sql_text": "转换 SQL",
    "short_description": "简短摘要",
    "long_description": "详细定义",
    "abbreviation": "英文缩写",
    "usage_example": "口径示例",
    "custom_attributes": "自定义属性",
    "propagate_to_lineage": "沿血缘传播",
    "propagate_to_columns": "向子字段传播",
    "attributes_json": "标签属性",
    "reason": "屏蔽原因",
}

# 同名键在不同实体上的中文标签差异（如 description：表为「描述」，字段为「字段说明」）
ENTITY_FIELD_LABELS: Dict[str, Dict[str, str]] = {
    "column": {
        "description": "字段说明",
        "comment": "中文名",
        "remark": "备注",
    },
}


def compute_diff(
    before: Dict[str, Any], after: Dict[str, Any], *, entity_type: Optional[str] = None
) -> List[Dict[str, Any]]:
    label_overrides = ENTITY_FIELD_LABELS.get(entity_type or "", {})
    changes: List[Dict[str, Any]] = []
    keys = sorted(set(before.keys()) | set(after.keys()))
    for key in keys:
        old_val = before.get(key)
        new_val = after.get(key)
        if old_val != new_val:
            changes.append(
                {
                    "field": key,
                    "label": label_overrides.get(key) or FIELD_LABELS.get(key, key),
                    "before": old_val,
                    "after": new_val,
                }
            )
    return changes


def record_audit(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: Optional[int] = None,
    entity_label: Optional[str] = None,
    summary: Optional[str] = None,
    changes: Optional[List[Dict[str, Any]]] = None,
    actor_id: Optional[int] = None,
    actor_name: Optional[str] = None,
    commit: bool = False,
) -> AuditLog:
    ctx = get_request_context()
    log = AuditLog(
        actor_id=actor_id if actor_id is not None else ctx.actor_id,
        actor_name=actor_name if actor_name is not None else ctx.actor_name,
        actor_ip=ctx.actor_ip,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        entity_label=entity_label,
        summary=summary,
        changes=changes,
        request_method=ctx.request_method,
        request_path=ctx.request_path,
    )
    db.add(log)
    if commit:
        db.commit()
        db.refresh(log)
    return log


def list_audit_logs(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    action: Optional[str] = None,
    actor_name: Optional[str] = None,
    keyword: Optional[str] = None,
) -> Tuple[List[AuditLog], int]:
    stmt = select(AuditLog)
    count_stmt = select(func.count()).select_from(AuditLog)
    conditions = []
    if entity_type:
        conditions.append(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        conditions.append(AuditLog.entity_id == entity_id)
    if action:
        conditions.append(AuditLog.action == action)
    if actor_name:
        conditions.append(AuditLog.actor_name == actor_name)
    if keyword and keyword.strip():
        pat = f"%{keyword.strip()}%"
        conditions.append(
            AuditLog.summary.ilike(pat) | AuditLog.entity_label.ilike(pat)
        )
    if conditions:
        stmt = stmt.where(*conditions)
        count_stmt = count_stmt.where(*conditions)
    total = db.execute(count_stmt).scalar_one()
    items = (
        db.execute(
            stmt.order_by(desc(AuditLog.created_at), desc(AuditLog.id))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return list(items), int(total)
