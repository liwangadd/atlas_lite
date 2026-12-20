from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError, commit_or_conflict, flush_or_conflict
from app.models.datasource import DatabaseMeta, DataSource
from app.models.glossary import EntityTermLink, GlossaryCategory, GlossaryTerm
from app.models.table_meta import ColumnMeta, TableMeta
from app.schemas.glossary import (
    GlossaryCategoryCreate,
    GlossaryCategoryRead,
    GlossaryCategoryUpdate,
    GlossaryTermBrief,
    GlossaryTermCreate,
    GlossaryTermRead,
    GlossaryTermUpdate,
    LinkedAssetRead,
    TermLinkPayload,
)
from app.services._versioning import claim_version, mark_soft_deleted
from app.services.audit import compute_diff, record_audit


def _ensure_category(db: Session, cat_id: int) -> GlossaryCategory:
    cat = db.get(GlossaryCategory, cat_id)
    if cat is None or cat.is_deleted:
        raise NotFoundError("术语分类不存在", code="GLOSSARY_CATEGORY_NOT_FOUND")
    return cat


def _ensure_term(db: Session, term_id: int) -> GlossaryTerm:
    term = db.get(GlossaryTerm, term_id)
    if term is None or term.is_deleted:
        raise NotFoundError("业务术语不存在", code="GLOSSARY_TERM_NOT_FOUND")
    return term


def list_categories(db: Session) -> List[GlossaryCategoryRead]:
    rows = db.execute(select(GlossaryCategory).order_by(GlossaryCategory.id.asc())).scalars().all()
    counts = dict(
        db.execute(
            select(GlossaryTerm.category_id, func.count()).group_by(GlossaryTerm.category_id)
        ).all()
    )
    return [
        GlossaryCategoryRead(
            id=r.id,
            name=r.name,
            description=r.description,
            parent_id=r.parent_id,
            term_count=int(counts.get(r.id, 0)),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def create_category(db: Session, payload: GlossaryCategoryCreate) -> GlossaryCategoryRead:
    if payload.parent_id is not None:
        _ensure_category(db, payload.parent_id)
    cat = GlossaryCategory(
        name=payload.name.strip(),
        description=payload.description,
        parent_id=payload.parent_id,
        parent_key=payload.parent_id or 0,
    )
    db.add(cat)
    flush_or_conflict(db, fallback_detail="同级术语分类已存在", fallback_code="GLOSSARY_CATEGORY_EXISTS")
    record_audit(
        db,
        action="create",
        entity_type="glossary_term",
        entity_id=cat.id,
        entity_label=cat.name,
        summary=f"新建术语分类「{cat.name}」",
    )
    commit_or_conflict(db, fallback_detail="同级术语分类已存在", fallback_code="GLOSSARY_CATEGORY_EXISTS")
    db.refresh(cat)
    return GlossaryCategoryRead(
        id=cat.id,
        name=cat.name,
        description=cat.description,
        parent_id=cat.parent_id,
        term_count=0,
        created_at=cat.created_at,
        updated_at=cat.updated_at,
    )


def update_category(
    db: Session, cat_id: int, payload: GlossaryCategoryUpdate
) -> GlossaryCategoryRead:
    cat = _ensure_category(db, cat_id)
    data = payload.model_dump(exclude_unset=True)
    if "parent_id" in data:
        if data["parent_id"] == cat_id:
            raise ValidationError("分类不能将自身设为父分类", code="INVALID_PARENT")
        if data["parent_id"] is not None:
            _ensure_category(db, data["parent_id"])
        cat.parent_id = data["parent_id"]
        cat.parent_key = data["parent_id"] or 0
    if "name" in data and data["name"] is not None:
        cat.name = data["name"].strip()
    if "description" in data:
        cat.description = data["description"]
    commit_or_conflict(db, fallback_detail="术语分类名称冲突", fallback_code="GLOSSARY_CATEGORY_EXISTS")
    db.refresh(cat)
    cnt = db.execute(
        select(func.count()).select_from(GlossaryTerm).where(GlossaryTerm.category_id == cat.id)
    ).scalar_one()
    return GlossaryCategoryRead(
        id=cat.id,
        name=cat.name,
        description=cat.description,
        parent_id=cat.parent_id,
        term_count=int(cnt),
        created_at=cat.created_at,
        updated_at=cat.updated_at,
    )


def delete_category(db: Session, cat_id: int) -> None:
    cat = _ensure_category(db, cat_id)
    if db.execute(select(GlossaryCategory.id).where(GlossaryCategory.parent_id == cat_id)).first():
        raise ValidationError("该分类下存在子分类，请先清理", code="HAS_CHILD_CATEGORY")
    if db.execute(select(GlossaryTerm.id).where(GlossaryTerm.category_id == cat_id)).first():
        raise ValidationError("该分类下存在术语词条，请先移动或删除", code="HAS_CHILD_TERMS")
    mark_soft_deleted(cat)
    db.commit()


def _build_linked_assets_map(db: Session, term_ids: List[int]) -> Dict[int, List[LinkedAssetRead]]:
    if not term_ids:
        return {}
    links = (
        db.execute(select(EntityTermLink).where(EntityTermLink.term_id.in_(term_ids)))
        .scalars()
        .all()
    )
    if not links:
        return {}
    # 只按关联记录涉及的 ID 集合回查实体，避免全表加载 18 万字段
    # （原实现每次列表都要扫完 column_meta）
    table_ids = {lnk.entity_id for lnk in links if lnk.entity_type == "table"}
    column_ids = {lnk.entity_id for lnk in links if lnk.entity_type == "column"}
    c_map: Dict[int, Tuple[int, str]] = {}
    if column_ids:
        for cid, tid, cname in db.execute(
            select(ColumnMeta.id, ColumnMeta.table_id, ColumnMeta.name).where(
                ColumnMeta.id.in_(column_ids), ColumnMeta.is_deleted.is_(False)
            )
        ).all():
            c_map[cid] = (tid, cname)
            table_ids.add(tid)
    t_map: Dict[int, Tuple[str, int]] = {}
    if table_ids:
        for tid, tname, db_id in db.execute(
            select(TableMeta.id, TableMeta.name, TableMeta.database_id).where(
                TableMeta.id.in_(table_ids), TableMeta.is_deleted.is_(False)
            )
        ).all():
            t_map[tid] = (tname, db_id)
    db_ids = {v[1] for v in t_map.values()}
    db_map: Dict[int, Tuple[str, int]] = {}
    if db_ids:
        for did, dname, ds_id in db.execute(
            select(DatabaseMeta.id, DatabaseMeta.name, DatabaseMeta.data_source_id).where(
                DatabaseMeta.id.in_(db_ids), DatabaseMeta.is_deleted.is_(False)
            )
        ).all():
            db_map[did] = (dname, ds_id)
    ds_ids = {v[1] for v in db_map.values()}
    ds_map: Dict[int, str] = {}
    if ds_ids:
        for dsid, dsname in db.execute(
            select(DataSource.id, DataSource.name).where(
                DataSource.id.in_(ds_ids), DataSource.is_deleted.is_(False)
            )
        ).all():
            ds_map[dsid] = dsname

    out: Dict[int, List[LinkedAssetRead]] = {}
    for lnk in links:
        if lnk.entity_type == "table":
            tinfo = t_map.get(lnk.entity_id)
            if tinfo is None:
                continue
            tname, db_id = tinfo
            dinfo = db_map.get(db_id)
            out.setdefault(lnk.term_id, []).append(
                LinkedAssetRead(
                    link_id=lnk.id,
                    entity_type="table",
                    entity_id=lnk.entity_id,
                    entity_name=tname,
                    table_id=lnk.entity_id,
                    table_name=tname,
                    database_name=dinfo[0] if dinfo else "",
                    data_source_name=ds_map.get(dinfo[1], "") if dinfo else "",
                    created_by=lnk.created_by,
                )
            )
        elif lnk.entity_type == "column":
            cinfo = c_map.get(lnk.entity_id)
            if cinfo is None:
                continue
            tid, cname = cinfo
            tinfo = t_map.get(tid)
            if tinfo is None:
                continue
            tname, db_id = tinfo
            dinfo = db_map.get(db_id)
            out.setdefault(lnk.term_id, []).append(
                LinkedAssetRead(
                    link_id=lnk.id,
                    entity_type="column",
                    entity_id=lnk.entity_id,
                    entity_name=f"{tname}.{cname}",
                    table_id=tid,
                    table_name=tname,
                    database_name=dinfo[0] if dinfo else "",
                    data_source_name=ds_map.get(dinfo[1], "") if dinfo else "",
                    created_by=lnk.created_by,
                )
            )
    return out


def list_terms(
    db: Session,
    *,
    category_id: Optional[int] = None,
    keyword: Optional[str] = None,
) -> List[GlossaryTermRead]:
    cat_map = {c.id: c.name for c in db.execute(select(GlossaryCategory)).scalars().all()}
    stmt = select(GlossaryTerm)
    if category_id is not None:
        stmt = stmt.where(GlossaryTerm.category_id == category_id)
    if keyword and keyword.strip():
        pat = f"%{keyword.strip()}%"
        stmt = stmt.where(
            GlossaryTerm.name.ilike(pat)
            | GlossaryTerm.short_description.ilike(pat)
            | GlossaryTerm.abbreviation.ilike(pat)
        )
    terms = db.execute(stmt.order_by(GlossaryTerm.id.asc())).scalars().all()
    linked_map = _build_linked_assets_map(db, [t.id for t in terms])
    return [
        GlossaryTermRead(
            id=t.id,
            category_id=t.category_id,
            category_name=cat_map.get(t.category_id, ""),
            name=t.name,
            short_description=t.short_description,
            long_description=t.long_description,
            abbreviation=t.abbreviation,
            usage_example=t.usage_example,
            owner=t.owner,
            version=t.version,
            linked_count=len(linked_map.get(t.id, [])),
            linked_assets=linked_map.get(t.id, []),
            created_at=t.created_at,
            updated_at=t.updated_at,
        )
        for t in terms
    ]


def get_term(db: Session, term_id: int) -> GlossaryTermRead:
    t = _ensure_term(db, term_id)
    cat = db.get(GlossaryCategory, t.category_id)
    linked_map = _build_linked_assets_map(db, [t.id])
    assets = linked_map.get(t.id, [])
    return GlossaryTermRead(
        id=t.id,
        category_id=t.category_id,
        category_name=cat.name if cat else "",
        name=t.name,
        short_description=t.short_description,
        long_description=t.long_description,
        abbreviation=t.abbreviation,
        usage_example=t.usage_example,
        owner=t.owner,
        version=t.version,
        linked_count=len(assets),
        linked_assets=assets,
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


def create_term(db: Session, payload: GlossaryTermCreate) -> GlossaryTermRead:
    _ensure_category(db, payload.category_id)
    term = GlossaryTerm(
        category_id=payload.category_id,
        name=payload.name.strip(),
        short_description=payload.short_description,
        long_description=payload.long_description,
        abbreviation=payload.abbreviation,
        usage_example=payload.usage_example,
        owner=payload.owner,
    )
    db.add(term)
    flush_or_conflict(db, fallback_detail="该分类下已存在同名术语", fallback_code="GLOSSARY_TERM_EXISTS")
    record_audit(
        db,
        action="create",
        entity_type="glossary_term",
        entity_id=term.id,
        entity_label=term.name,
        summary=f"新建业务术语「{term.name}」",
    )
    commit_or_conflict(db, fallback_detail="该分类下已存在同名术语", fallback_code="GLOSSARY_TERM_EXISTS")
    return get_term(db, term.id)


def update_term(db: Session, term_id: int, payload: GlossaryTermUpdate) -> GlossaryTermRead:
    term = _ensure_term(db, term_id)
    before = {
        "name": term.name,
        "short_description": term.short_description,
        "long_description": term.long_description,
        "abbreviation": term.abbreviation,
        "usage_example": term.usage_example,
        "owner": term.owner,
    }
    data = payload.model_dump(exclude_unset=True)
    expected_version = data.pop("version", None)
    if "category_id" in data and data["category_id"] is not None:
        _ensure_category(db, data["category_id"])
    claim_version(db, GlossaryTerm, term_id, expected_version, entity_label="业务术语")
    for k, v in data.items():
        setattr(term, k, v.strip() if isinstance(v, str) and k == "name" else v)
    after = {
        "name": term.name,
        "short_description": term.short_description,
        "long_description": term.long_description,
        "abbreviation": term.abbreviation,
        "usage_example": term.usage_example,
        "owner": term.owner,
    }
    record_audit(
        db,
        action="update",
        entity_type="glossary_term",
        entity_id=term.id,
        entity_label=term.name,
        summary=f"更新业务术语「{term.name}」",
        changes=compute_diff(before, after),
    )
    commit_or_conflict(db, fallback_detail="更新业务术语冲突", fallback_code="GLOSSARY_TERM_CONFLICT")
    return get_term(db, term_id)


def delete_term(db: Session, term_id: int) -> None:
    term = _ensure_term(db, term_id)
    mark_soft_deleted(term)
    record_audit(
        db,
        action="delete",
        entity_type="glossary_term",
        entity_id=term.id,
        entity_label=term.name,
        summary=f"删除业务术语「{term.name}」",
    )
    db.commit()


def link_term(db: Session, payload: TermLinkPayload, *, actor_name: str = "system") -> EntityTermLink:
    term = _ensure_term(db, payload.term_id)
    if payload.entity_type == "table":
        t = db.get(TableMeta, payload.entity_id)
        if t is None or t.is_deleted:
            raise NotFoundError("表不存在", code="TABLE_NOT_FOUND")
        target_name = t.name
    elif payload.entity_type == "column":
        c = db.get(ColumnMeta, payload.entity_id)
        if c is None or c.is_deleted:
            raise NotFoundError("字段不存在", code="COLUMN_NOT_FOUND")
        target_name = c.name
    else:
        raise ValidationError("不支持的实体类型", code="INVALID_ENTITY_TYPE")

    lnk = EntityTermLink(
        term_id=payload.term_id,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        created_by=actor_name,
    )
    db.add(lnk)
    flush_or_conflict(db, fallback_detail="该术语已关联当前资产", fallback_code="TERM_ALREADY_LINKED")
    record_audit(
        db,
        action="link_term",
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        entity_label=target_name,
        summary=f"关联业务术语「{term.name}」",
    )
    commit_or_conflict(db, fallback_detail="该术语已关联当前资产", fallback_code="TERM_ALREADY_LINKED")
    db.refresh(lnk)
    return lnk


def unlink_term(db: Session, link_id: int) -> None:
    lnk = db.get(EntityTermLink, link_id)
    if lnk is None:
        raise NotFoundError("术语关联不存在", code="TERM_LINK_NOT_FOUND")
    term = db.get(GlossaryTerm, lnk.term_id)
    term_name = term.name if term else str(lnk.term_id)
    record_audit(
        db,
        action="unlink_term",
        entity_type=lnk.entity_type,
        entity_id=lnk.entity_id,
        entity_label=term_name,
        summary=f"取消关联业务术语「{term_name}」",
    )
    db.delete(lnk)
    db.commit()


def get_terms_map_by_entities(
    db: Session,
) -> Dict[Tuple[str, int], List[GlossaryTermBrief]]:
    cat_map = {c.id: c.name for c in db.execute(select(GlossaryCategory)).scalars().all()}
    term_map = {t.id: t for t in db.execute(select(GlossaryTerm)).scalars().all()}
    links = db.execute(select(EntityTermLink)).scalars().all()
    out: Dict[Tuple[str, int], List[GlossaryTermBrief]] = {}
    for lnk in links:
        t = term_map.get(lnk.term_id)
        if t is None:
            continue
        out.setdefault((lnk.entity_type, lnk.entity_id), []).append(
            GlossaryTermBrief(
                id=t.id,
                name=t.name,
                category_id=t.category_id,
                category_name=cat_map.get(t.category_id, ""),
                abbreviation=t.abbreviation,
                link_id=lnk.id,
            )
        )
    return out


def get_terms_map_for_entities(
    db: Session,
    *,
    entity_type: str,
    entity_ids: Sequence[int],
) -> Dict[Tuple[str, int], List[GlossaryTermBrief]]:
    """仅查询指定实体集合的术语关联，供分页列表/详情页按需装配。"""
    ids = [int(i) for i in entity_ids]
    if not ids:
        return {}
    rows = db.execute(
        select(
            EntityTermLink.entity_type,
            EntityTermLink.entity_id,
            EntityTermLink.id,
            GlossaryTerm.id,
            GlossaryTerm.name,
            GlossaryTerm.category_id,
            GlossaryTerm.abbreviation,
            GlossaryCategory.name,
        )
        .select_from(EntityTermLink)
        .join(GlossaryTerm, GlossaryTerm.id == EntityTermLink.term_id)
        .outerjoin(GlossaryCategory, GlossaryCategory.id == GlossaryTerm.category_id)
        .where(
            EntityTermLink.entity_type == entity_type,
            EntityTermLink.entity_id.in_(ids),
            GlossaryTerm.is_deleted.is_(False),
            or_(GlossaryCategory.id.is_(None), GlossaryCategory.is_deleted.is_(False)),
        )
        .order_by(EntityTermLink.id.asc())
    ).all()
    out: Dict[Tuple[str, int], List[GlossaryTermBrief]] = {}
    for (
        link_entity_type,
        link_entity_id,
        link_id,
        term_id,
        term_name,
        category_id,
        abbreviation,
        category_name,
    ) in rows:
        out.setdefault((link_entity_type, link_entity_id), []).append(
            GlossaryTermBrief(
                id=term_id,
                name=term_name,
                category_id=category_id,
                category_name=category_name or "",
                abbreviation=abbreviation,
                link_id=link_id,
            )
        )
    return out
