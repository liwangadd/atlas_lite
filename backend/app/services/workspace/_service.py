from __future__ import annotations

from typing import List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, commit_or_conflict
from app.models.classification import Classification
from app.models.datasource import DatabaseMeta, DataSource
from app.models.glossary import GlossaryTerm
from app.models.lineage import LineageProcess
from app.models.table_meta import TableMeta
from app.models.user_pref import FavoriteAsset, SavedSearch
from app.schemas.user_pref import FavoriteCreate, FavoriteRead, SavedSearchCreate, SavedSearchRead


def list_favorites(db: Session, user_id: int) -> List[FavoriteRead]:
    rows = (
        db.execute(
            select(FavoriteAsset)
            .where(FavoriteAsset.user_id == user_id)
            .order_by(FavoriteAsset.created_at.desc(), FavoriteAsset.id.desc())
        )
        .scalars()
        .all()
    )
    ds_map = {d.id: d for d in db.execute(select(DataSource)).scalars().all()}
    db_map = {d.id: d for d in db.execute(select(DatabaseMeta)).scalars().all()}
    t_map = {t.id: t for t in db.execute(select(TableMeta)).scalars().all()}
    cls_map = {c.id: c for c in db.execute(select(Classification)).scalars().all()}
    term_map = {g.id: g for g in db.execute(select(GlossaryTerm)).scalars().all()}
    proc_map = {p.id: p for p in db.execute(select(LineageProcess)).scalars().all()}

    out: List[FavoriteRead] = []
    for r in rows:
        name = f"#{r.entity_id}"
        subtitle = r.entity_type
        if r.entity_type == "table" and r.entity_id in t_map:
            t = t_map[r.entity_id]
            dm = db_map.get(t.database_id)
            ds = ds_map.get(dm.data_source_id) if dm else None
            name = t.name
            subtitle = f"{ds.name} / {dm.name}" if (ds and dm) else (dm.name if dm else "表")
        elif r.entity_type == "database" and r.entity_id in db_map:
            dm = db_map[r.entity_id]
            ds = ds_map.get(dm.data_source_id)
            name = dm.name
            subtitle = ds.name if ds else "数据库"
        elif r.entity_type == "classification" and r.entity_id in cls_map:
            name = cls_map[r.entity_id].name
            subtitle = "分类标签"
        elif r.entity_type == "glossary_term" and r.entity_id in term_map:
            name = term_map[r.entity_id].name
            subtitle = "业务术语"
        elif r.entity_type == "process" and r.entity_id in proc_map:
            name = proc_map[r.entity_id].name
            subtitle = "血缘任务"
        out.append(
            FavoriteRead(
                id=r.id,
                user_id=r.user_id,
                entity_type=r.entity_type,
                entity_id=r.entity_id,
                entity_name=name,
                subtitle=subtitle,
                note=r.note,
                created_at=r.created_at,
            )
        )
    return out


def add_favorite(db: Session, user_id: int, payload: FavoriteCreate) -> FavoriteRead:
    fav = FavoriteAsset(
        user_id=user_id,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        note=payload.note,
    )
    db.add(fav)
    commit_or_conflict(db, fallback_detail="该资产已在收藏夹中", fallback_code="FAVORITE_ALREADY_EXISTS")
    db.refresh(fav)
    return next(item for item in list_favorites(db, user_id) if item.id == fav.id)


def remove_favorite(db: Session, user_id: int, favorite_id: int) -> None:
    fav = db.get(FavoriteAsset, favorite_id)
    if fav is None or fav.user_id != user_id:
        raise NotFoundError("收藏记录不存在", code="FAVORITE_NOT_FOUND")
    db.delete(fav)
    db.commit()


def toggle_favorite(db: Session, user_id: int, payload: FavoriteCreate) -> dict:
    existing = db.execute(
        select(FavoriteAsset).where(
            FavoriteAsset.user_id == user_id,
            FavoriteAsset.entity_type == payload.entity_type,
            FavoriteAsset.entity_id == payload.entity_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        db.delete(existing)
        db.commit()
        return {"favorited": False}
    fav = FavoriteAsset(
        user_id=user_id,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        note=payload.note,
    )
    db.add(fav)
    commit_or_conflict(db, fallback_detail="收藏冲突", fallback_code="FAVORITE_ALREADY_EXISTS")
    return {"favorited": True, "id": fav.id}


def list_saved_searches(db: Session, user_id: int) -> List[SavedSearchRead]:
    rows = (
        db.execute(
            select(SavedSearch)
            .where(SavedSearch.user_id == user_id)
            .order_by(SavedSearch.updated_at.desc(), SavedSearch.id.desc())
        )
        .scalars()
        .all()
    )
    return [SavedSearchRead.model_validate(r) for r in rows]


def create_saved_search(db: Session, user_id: int, payload: SavedSearchCreate) -> SavedSearchRead:
    row = SavedSearch(
        user_id=user_id,
        name=payload.name.strip(),
        keyword=payload.keyword,
        filters_json=payload.filters_json,
    )
    db.add(row)
    commit_or_conflict(db, fallback_detail="已存在同名保存搜索", fallback_code="SAVED_SEARCH_EXISTS")
    db.refresh(row)
    return SavedSearchRead.model_validate(row)


def delete_saved_search(db: Session, user_id: int, search_id: int) -> None:
    row = db.get(SavedSearch, search_id)
    if row is None or row.user_id != user_id:
        raise NotFoundError("保存搜索不存在", code="SAVED_SEARCH_NOT_FOUND")
    db.delete(row)
    db.commit()
