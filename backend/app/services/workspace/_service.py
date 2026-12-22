from __future__ import annotations

from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, commit_or_conflict
from app.models.classification import Classification
from app.models.datasource import DatabaseMeta, DataSource
from app.models.glossary import GlossaryTerm
from app.models.lineage import LineageEdge, LineageProcess
from app.models.table_meta import TableMeta
from app.models.user_pref import FavoriteAsset, SavedSearch
from app.schemas.user_pref import FavoriteCreate, FavoriteRead, SavedSearchCreate, SavedSearchRead


def _resolve_favorites(db: Session, rows: List[FavoriteAsset]) -> List[FavoriteRead]:
    if not rows:
        return []
    # 只按收藏引用到的实体 ID 定向回查，禁止对 table_meta 等大表做无范围全表扫描
    ids_by_type: Dict[str, Set[int]] = {}
    for r in rows:
        ids_by_type.setdefault(r.entity_type, set()).add(r.entity_id)

    t_map: Dict[int, Tuple[str, int]] = {}
    table_ids = ids_by_type.get("table", set())
    if table_ids:
        for tid, tname, db_id in db.execute(
            select(TableMeta.id, TableMeta.name, TableMeta.database_id).where(
                TableMeta.id.in_(table_ids)
            )
        ).all():
            t_map[tid] = (tname, db_id)

    db_ids = {db_id for _, db_id in t_map.values()} | ids_by_type.get("database", set())
    db_map: Dict[int, Tuple[str, int]] = {}
    if db_ids:
        for did, dname, ds_id in db.execute(
            select(DatabaseMeta.id, DatabaseMeta.name, DatabaseMeta.data_source_id).where(
                DatabaseMeta.id.in_(db_ids)
            )
        ).all():
            db_map[did] = (dname, ds_id)

    ds_ids = {ds_id for _, ds_id in db_map.values()}
    ds_map: Dict[int, str] = {}
    if ds_ids:
        for dsid, dsname in db.execute(
            select(DataSource.id, DataSource.name).where(DataSource.id.in_(ds_ids))
        ).all():
            ds_map[dsid] = dsname

    cls_ids = ids_by_type.get("classification", set())
    cls_map: Dict[int, str] = {}
    if cls_ids:
        for cid, cname in db.execute(
            select(Classification.id, Classification.name).where(Classification.id.in_(cls_ids))
        ).all():
            cls_map[cid] = cname

    term_ids = ids_by_type.get("glossary_term", set())
    term_map: Dict[int, str] = {}
    if term_ids:
        for gid, gname in db.execute(
            select(GlossaryTerm.id, GlossaryTerm.name).where(GlossaryTerm.id.in_(term_ids))
        ).all():
            term_map[gid] = gname

    proc_ids = ids_by_type.get("process", set())
    proc_map: Dict[int, Tuple[str, Optional[int]]] = {}
    if proc_ids:
        # 血缘任务没有独立页面：附带其关联的首张表，前端据此跳转该表详情血缘模块
        first_table_id = (
            select(func.min(LineageEdge.table_id))
            .where(LineageEdge.process_id == LineageProcess.id)
            .correlate(LineageProcess)
            .scalar_subquery()
            .label("table_id")
        )
        for pid, pname, proc_table_id in db.execute(
            select(LineageProcess.id, LineageProcess.name, first_table_id).where(
                LineageProcess.id.in_(proc_ids)
            )
        ).all():
            proc_map[pid] = (pname, proc_table_id)

    out: List[FavoriteRead] = []
    for r in rows:
        name = f"#{r.entity_id}"
        subtitle = r.entity_type
        if r.entity_type == "table" and r.entity_id in t_map:
            tname, db_id = t_map[r.entity_id]
            dm = db_map.get(db_id)
            ds_name = ds_map.get(dm[1]) if dm else None
            name = tname
            subtitle = f"{ds_name} / {dm[0]}" if (ds_name and dm) else (dm[0] if dm else "表")
        elif r.entity_type == "database" and r.entity_id in db_map:
            dname, ds_id = db_map[r.entity_id]
            ds_name = ds_map.get(ds_id)
            name = dname
            subtitle = ds_name if ds_name else "数据库"
        elif r.entity_type == "classification" and r.entity_id in cls_map:
            name = cls_map[r.entity_id]
            subtitle = "分类标签"
        elif r.entity_type == "glossary_term" and r.entity_id in term_map:
            name = term_map[r.entity_id]
            subtitle = "业务术语"
        table_id: Optional[int] = None
        if r.entity_type == "table" and r.entity_id in t_map:
            table_id = r.entity_id
        elif r.entity_type == "process" and r.entity_id in proc_map:
            name, table_id = proc_map[r.entity_id]
            subtitle = "血缘任务"
        out.append(
            FavoriteRead(
                id=r.id,
                client_ip=r.client_ip,
                entity_type=r.entity_type,
                entity_id=r.entity_id,
                entity_name=name,
                subtitle=subtitle,
                note=r.note,
                table_id=table_id,
                created_at=r.created_at,
            )
        )
    return out


def list_favorites(
    db: Session,
    client_ip: str,
    *,
    keyword: Optional[str] = None,
    entity_type: Optional[str] = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> Tuple[List[FavoriteRead], int, Dict[str, int]]:
    rows = db.execute(select(FavoriteAsset).where(FavoriteAsset.client_ip == client_ip)).scalars().all()
    # type_counts 统计当前用户全部收藏，不受 keyword / entity_type 过滤与分页影响
    type_counts: Dict[str, int] = {}
    for r in rows:
        type_counts[r.entity_type] = type_counts.get(r.entity_type, 0) + 1

    # 先按类型过滤收藏行再做实体回查：非目标类型的实体不再查库，语义与按结果过滤一致
    target_rows = [r for r in rows if r.entity_type == entity_type] if entity_type else rows
    items = _resolve_favorites(db, target_rows)
    needle = (keyword or "").strip().casefold()
    if needle:
        items = [
            item
            for item in items
            if any(
                needle in field.casefold()
                for field in (item.entity_name, item.subtitle, item.note or "", item.entity_type)
            )
        ]

    if sort_by == "name":
        items.sort(key=lambda item: (item.entity_name.casefold(), item.id))
    else:
        items.sort(key=lambda item: (item.created_at, item.id))
    if sort_order == "desc":
        items.reverse()

    total = len(items)
    offset = (page - 1) * page_size
    return items[offset : offset + page_size], total, type_counts


def add_favorite(db: Session, client_ip: str, payload: FavoriteCreate) -> FavoriteRead:
    fav = FavoriteAsset(
        client_ip=client_ip,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        note=payload.note,
    )
    db.add(fav)
    commit_or_conflict(
        db, fallback_detail="该资产已在收藏夹中", fallback_code="FAVORITE_ALREADY_EXISTS"
    )
    db.refresh(fav)
    return _resolve_favorites(db, [fav])[0]


def remove_favorite(db: Session, client_ip: str, favorite_id: int) -> None:
    fav = db.get(FavoriteAsset, favorite_id)
    if fav is None or fav.client_ip != client_ip:
        raise NotFoundError("收藏记录不存在", code="FAVORITE_NOT_FOUND")
    db.delete(fav)
    db.commit()


def toggle_favorite(db: Session, client_ip: str, payload: FavoriteCreate) -> dict:
    existing = db.execute(
        select(FavoriteAsset).where(
            FavoriteAsset.client_ip == client_ip,
            FavoriteAsset.entity_type == payload.entity_type,
            FavoriteAsset.entity_id == payload.entity_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        db.delete(existing)
        db.commit()
        return {"favorited": False}
    fav = FavoriteAsset(
        client_ip=client_ip,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        note=payload.note,
    )
    db.add(fav)
    commit_or_conflict(db, fallback_detail="收藏冲突", fallback_code="FAVORITE_ALREADY_EXISTS")
    return {"favorited": True, "id": fav.id}


def list_saved_searches(db: Session, client_ip: str) -> List[SavedSearchRead]:
    rows = (
        db.execute(
            select(SavedSearch)
            .where(SavedSearch.client_ip == client_ip)
            .order_by(SavedSearch.updated_at.desc(), SavedSearch.id.desc())
        )
        .scalars()
        .all()
    )
    return [SavedSearchRead.model_validate(r) for r in rows]


def create_saved_search(db: Session, client_ip: str, payload: SavedSearchCreate) -> SavedSearchRead:
    row = SavedSearch(
        client_ip=client_ip,
        name=payload.name.strip(),
        keyword=payload.keyword,
        filters_json=payload.filters_json,
    )
    db.add(row)
    commit_or_conflict(db, fallback_detail="已存在同名保存搜索", fallback_code="SAVED_SEARCH_EXISTS")
    db.refresh(row)
    return SavedSearchRead.model_validate(row)


def delete_saved_search(db: Session, client_ip: str, search_id: int) -> None:
    row = db.get(SavedSearch, search_id)
    if row is None or row.client_ip != client_ip:
        raise NotFoundError("保存搜索不存在", code="SAVED_SEARCH_NOT_FOUND")
    db.delete(row)
    db.commit()
