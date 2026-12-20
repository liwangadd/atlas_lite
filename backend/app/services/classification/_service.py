from __future__ import annotations

from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError, commit_or_conflict, flush_or_conflict
from app.models.classification import BlockedPropagation, Classification, EntityClassification
from app.models.datasource import DatabaseMeta, DataSource
from app.models.table_meta import ColumnMeta, TableMeta
from app.schemas.classification import (
    AttachTagPayload,
    BlockPropagationPayload,
    ClassificationCreate,
    ClassificationRead,
    ClassificationUpdate,
    EffectiveTagRead,
    TaggedAssetItem,
    UpdateTagAttachmentPayload,
)
from app.services._versioning import claim_version, mark_soft_deleted
from app.services.audit import compute_diff, record_audit
from app.services.classification._propagation import (
    build_propagation_snapshot,
    get_effective_tags_for_column,
    get_effective_tags_for_table,
)


def _ensure_classification(db: Session, cls_id: int) -> Classification:
    cls = db.get(Classification, cls_id)
    if cls is None or cls.is_deleted:
        raise NotFoundError("分类标签不存在", code="CLASSIFICATION_NOT_FOUND")
    return cls


def _ensure_entity_exists(db: Session, entity_type: str, entity_id: int) -> str:
    if entity_type == "table":
        t = db.get(TableMeta, entity_id)
        if t is None or t.is_deleted:
            raise NotFoundError("目标表不存在", code="TABLE_NOT_FOUND")
        return t.name
    if entity_type == "column":
        c = db.get(ColumnMeta, entity_id)
        if c is None or c.is_deleted:
            raise NotFoundError("目标字段不存在", code="COLUMN_NOT_FOUND")
        return c.name
    raise ValidationError("不支持的实体类型", code="INVALID_ENTITY_TYPE")


def list_classifications(db: Session) -> List[ClassificationRead]:
    rows = db.execute(select(Classification).order_by(Classification.id.asc())).scalars().all()
    count_rows = db.execute(
        select(EntityClassification.classification_id, func.count())
        .group_by(EntityClassification.classification_id)
    ).all()
    counts = {cid: int(cnt) for cid, cnt in count_rows}
    return [
        ClassificationRead(
            id=r.id,
            name=r.name,
            description=r.description,
            color=r.color,
            parent_id=r.parent_id,
            attribute_defs=r.attribute_defs,
            attached_count=counts.get(r.id, 0),
            version=r.version,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def create_classification(db: Session, payload: ClassificationCreate) -> ClassificationRead:
    if payload.parent_id is not None:
        _ensure_classification(db, payload.parent_id)
    cls = Classification(
        name=payload.name.strip(),
        description=payload.description,
        color=payload.color,
        parent_id=payload.parent_id,
        attribute_defs=payload.attribute_defs,
    )
    db.add(cls)
    flush_or_conflict(db, fallback_detail="分类标签名称冲突", fallback_code="CLASSIFICATION_EXISTS")
    record_audit(
        db,
        action="create",
        entity_type="classification",
        entity_id=cls.id,
        entity_label=cls.name,
        summary=f"新建分类标签「{cls.name}」",
    )
    commit_or_conflict(db, fallback_detail="分类标签名称冲突", fallback_code="CLASSIFICATION_EXISTS")
    db.refresh(cls)
    return ClassificationRead(
        id=cls.id,
        name=cls.name,
        description=cls.description,
        color=cls.color,
        parent_id=cls.parent_id,
        attribute_defs=cls.attribute_defs,
        attached_count=0,
        version=cls.version,
        created_at=cls.created_at,
        updated_at=cls.updated_at,
    )


def update_classification(
    db: Session, cls_id: int, payload: ClassificationUpdate
) -> ClassificationRead:
    cls = _ensure_classification(db, cls_id)
    before = {
        "name": cls.name,
        "description": cls.description,
        "color": cls.color,
        "parent_id": cls.parent_id,
    }
    data = payload.model_dump(exclude_unset=True)
    expected_version = data.pop("version", None)
    if "parent_id" in data and data["parent_id"] == cls_id:
        raise ValidationError("分类标签不能将自身设为父分类", code="INVALID_PARENT")
    if data.get("parent_id") is not None:
        _ensure_classification(db, data["parent_id"])
    claim_version(db, Classification, cls_id, expected_version, entity_label="分类标签")
    for k, v in data.items():
        setattr(cls, k, v.strip() if isinstance(v, str) and k == "name" else v)
    after = {
        "name": cls.name,
        "description": cls.description,
        "color": cls.color,
        "parent_id": cls.parent_id,
    }
    record_audit(
        db,
        action="update",
        entity_type="classification",
        entity_id=cls.id,
        entity_label=cls.name,
        summary=f"更新分类标签「{cls.name}」",
        changes=compute_diff(before, after),
    )
    commit_or_conflict(db, fallback_detail="更新分类标签冲突", fallback_code="CLASSIFICATION_CONFLICT")
    db.refresh(cls)
    attached = db.execute(
        select(func.count()).select_from(EntityClassification).where(
            EntityClassification.classification_id == cls_id
        )
    ).scalar_one()
    return ClassificationRead(
        id=cls.id,
        name=cls.name,
        description=cls.description,
        color=cls.color,
        parent_id=cls.parent_id,
        attribute_defs=cls.attribute_defs,
        attached_count=int(attached),
        version=cls.version,
        created_at=cls.created_at,
        updated_at=cls.updated_at,
    )


def delete_classification(db: Session, cls_id: int) -> None:
    cls = _ensure_classification(db, cls_id)
    has_child = db.execute(
        select(Classification.id).where(Classification.parent_id == cls_id)
    ).first()
    if has_child is not None:
        raise ValidationError("该分类下存在子标签，请先删除或移动子标签", code="HAS_CHILD_CLASSIFICATION")
    mark_soft_deleted(cls)
    record_audit(
        db,
        action="delete",
        entity_type="classification",
        entity_id=cls.id,
        entity_label=cls.name,
        summary=f"删除分类标签「{cls.name}」",
    )
    db.commit()


def attach_tag(db: Session, payload: AttachTagPayload, *, actor_name: str = "system") -> EntityClassification:
    cls = _ensure_classification(db, payload.classification_id)
    target_name = _ensure_entity_exists(db, payload.entity_type, payload.entity_id)
    att = EntityClassification(
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        classification_id=payload.classification_id,
        attributes_json=payload.attributes_json,
        propagate_to_lineage=payload.propagate_to_lineage,
        propagate_to_columns=payload.propagate_to_columns,
        created_by=actor_name,
    )
    db.add(att)
    flush_or_conflict(db, fallback_detail="标签已挂载", fallback_code="TAG_ALREADY_ATTACHED")
    record_audit(
        db,
        action="attach_tag",
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        entity_label=target_name,
        summary=f"挂载标签「{cls.name}」（血缘传播={'开' if payload.propagate_to_lineage else '关'}，字段传播={'开' if payload.propagate_to_columns else '关'}）",
    )
    commit_or_conflict(db, fallback_detail="标签已挂载", fallback_code="TAG_ALREADY_ATTACHED")
    db.refresh(att)
    return att


def update_tag_attachment(
    db: Session, attachment_id: int, payload: UpdateTagAttachmentPayload
) -> EntityClassification:
    att = db.get(EntityClassification, attachment_id)
    if att is None:
        raise NotFoundError("标签挂载记录不存在", code="ATTACHMENT_NOT_FOUND")
    cls = _ensure_classification(db, att.classification_id)
    before = {
        "propagate_to_lineage": att.propagate_to_lineage,
        "propagate_to_columns": att.propagate_to_columns,
        "attributes_json": att.attributes_json,
    }
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(att, k, v)
    after = {
        "propagate_to_lineage": att.propagate_to_lineage,
        "propagate_to_columns": att.propagate_to_columns,
        "attributes_json": att.attributes_json,
    }
    record_audit(
        db,
        action="update",
        entity_type=att.entity_type,
        entity_id=att.entity_id,
        entity_label=cls.name,
        summary=f"更新标签「{cls.name}」的传播与属性配置",
        changes=compute_diff(before, after),
    )
    db.commit()
    db.refresh(att)
    return att


def detach_tag(db: Session, attachment_id: int) -> None:
    att = db.get(EntityClassification, attachment_id)
    if att is None:
        raise NotFoundError("标签挂载记录不存在", code="ATTACHMENT_NOT_FOUND")
    cls = db.get(Classification, att.classification_id)
    cls_name = cls.name if cls else str(att.classification_id)
    record_audit(
        db,
        action="detach_tag",
        entity_type=att.entity_type,
        entity_id=att.entity_id,
        entity_label=cls_name,
        summary=f"移除标签「{cls_name}」",
    )
    db.delete(att)
    db.commit()


def block_propagation(
    db: Session, payload: BlockPropagationPayload, *, actor_name: str = "system"
) -> BlockedPropagation:
    cls = _ensure_classification(db, payload.classification_id)
    target_name = _ensure_entity_exists(db, payload.entity_type, payload.entity_id)
    blk = BlockedPropagation(
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        classification_id=payload.classification_id,
        source_entity_type=payload.source_entity_type,
        source_entity_id=payload.source_entity_id,
        reason=payload.reason,
        created_by=actor_name,
    )
    db.add(blk)
    flush_or_conflict(db, fallback_detail="已屏蔽该来源的传播", fallback_code="PROPAGATION_ALREADY_BLOCKED")
    record_audit(
        db,
        action="block_propagation",
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        entity_label=target_name,
        summary=f"屏蔽传播标签「{cls.name}」" + (f"（原因：{payload.reason}）" if payload.reason else ""),
    )
    commit_or_conflict(db, fallback_detail="已屏蔽该来源的传播", fallback_code="PROPAGATION_ALREADY_BLOCKED")
    db.refresh(blk)
    return blk


def unblock_propagation(db: Session, block_id: int) -> None:
    blk = db.get(BlockedPropagation, block_id)
    if blk is None:
        raise NotFoundError("屏蔽记录不存在", code="BLOCK_NOT_FOUND")
    cls = db.get(Classification, blk.classification_id)
    cls_name = cls.name if cls else str(blk.classification_id)
    record_audit(
        db,
        action="unblock_propagation",
        entity_type=blk.entity_type,
        entity_id=blk.entity_id,
        entity_label=cls_name,
        summary=f"解除屏蔽传播标签「{cls_name}」",
    )
    db.delete(blk)
    db.commit()


def get_entity_tags(db: Session, entity_type: str, entity_id: int) -> List[EffectiveTagRead]:
    snap = build_propagation_snapshot(db)
    if entity_type == "table":
        return get_effective_tags_for_table(snap, entity_id)
    if entity_type == "column":
        return get_effective_tags_for_column(snap, entity_id)
    return []


def list_assets_by_classification(db: Session, cls_id: int) -> List[TaggedAssetItem]:
    _ensure_classification(db, cls_id)
    ds_map = {d.id: d.name for d in db.execute(select(DataSource)).scalars().all()}
    db_map = {d.id: d for d in db.execute(select(DatabaseMeta)).scalars().all()}
    t_map = {t.id: t for t in db.execute(select(TableMeta)).scalars().all()}
    c_map = {c.id: c for c in db.execute(select(ColumnMeta)).scalars().all()}
    atts = (
        db.execute(
            select(EntityClassification).where(EntityClassification.classification_id == cls_id)
        )
        .scalars()
        .all()
    )
    items: List[TaggedAssetItem] = []
    for att in atts:
        if att.entity_type == "table":
            t = t_map.get(att.entity_id)
            if t is None:
                continue
            dmeta = db_map.get(t.database_id)
            ds_name = ds_map.get(dmeta.data_source_id, "") if dmeta else ""
            items.append(
                TaggedAssetItem(
                    entity_type="table",
                    entity_id=t.id,
                    entity_name=t.name,
                    table_id=t.id,
                    table_name=t.name,
                    database_name=dmeta.name if dmeta else "",
                    data_source_name=ds_name,
                    source="direct",
                    propagate_to_lineage=att.propagate_to_lineage,
                    propagate_to_columns=att.propagate_to_columns,
                    attributes_json=att.attributes_json,
                )
            )
        elif att.entity_type == "column":
            c = c_map.get(att.entity_id)
            if c is None:
                continue
            t = t_map.get(c.table_id)
            if t is None:
                continue
            dmeta = db_map.get(t.database_id)
            ds_name = ds_map.get(dmeta.data_source_id, "") if dmeta else ""
            items.append(
                TaggedAssetItem(
                    entity_type="column",
                    entity_id=c.id,
                    entity_name=c.name,
                    table_id=t.id,
                    table_name=t.name,
                    database_name=dmeta.name if dmeta else "",
                    data_source_name=ds_name,
                    source="direct",
                    propagate_to_lineage=att.propagate_to_lineage,
                    propagate_to_columns=att.propagate_to_columns,
                    attributes_json=att.attributes_json,
                )
            )
    return items
