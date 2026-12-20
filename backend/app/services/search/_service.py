from __future__ import annotations

from collections import Counter
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.classification import Classification
from app.models.datasource import DatabaseMeta, DataSource
from app.models.glossary import GlossaryCategory, GlossaryTerm
from app.models.lineage import LineageProcess
from app.models.table_meta import ColumnMeta, TableMeta
from app.schemas.search import FacetBucket, QuickSearchItem, SearchResponse, SearchResultItem
from app.services.classification import compute_table_tag_ids_map


def search_assets(
    db: Session,
    *,
    keyword: Optional[str] = None,
    entity_type: Optional[str] = None,
    source_type: Optional[str] = None,
    data_source_id: Optional[int] = None,
    database_id: Optional[int] = None,
    classification_id: Optional[int] = None,
    owner: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> SearchResponse:
    kw = (keyword or "").strip().lower()
    ds_map = {d.id: d for d in db.execute(select(DataSource)).scalars().all()}
    db_map = {d.id: d for d in db.execute(select(DatabaseMeta)).scalars().all()}
    tables = db.execute(select(TableMeta)).scalars().all()
    t_map = {t.id: t for t in tables}
    cols = db.execute(select(ColumnMeta)).scalars().all()
    cls_rows = db.execute(select(Classification)).scalars().all()
    cat_map = {c.id: c.name for c in db.execute(select(GlossaryCategory)).scalars().all()}
    term_rows = db.execute(select(GlossaryTerm)).scalars().all()
    proc_rows = db.execute(select(LineageProcess)).scalars().all()
    _, tags_by_table = compute_table_tag_ids_map(db)

    raw_items: List[tuple[SearchResultItem, Optional[int], Optional[int], List[int]]] = []

    def _match(text_parts: List[Optional[str]]) -> bool:
        if not kw:
            return True
        hay = " ".join(p.lower() for p in text_parts if p)
        return kw in hay

    # 表
    for t in tables:
        dm = db_map.get(t.database_id)
        ds = ds_map.get(dm.data_source_id) if dm else None
        t_tags = [tg for tg in tags_by_table.get(t.id, []) if not tg.blocked]
        t_tag_ids = [tg.classification_id for tg in t_tags]
        t_tag_names = [tg.classification_name for tg in t_tags]
        if _match([t.name, t.display_name, t.description, t.owner, dm.name if dm else "", ds.name if ds else "", " ".join(t_tag_names)]):
            raw_items.append(
                (
                    SearchResultItem(
                        entity_type="table",
                        entity_id=t.id,
                        title=t.name,
                        subtitle=f"{ds.name} / {dm.name}" if (ds and dm) else (dm.name if dm else ""),
                        display_name=t.display_name,
                        description=t.description,
                        table_id=t.id,
                        data_source_name=ds.name if ds else None,
                        database_name=dm.name if dm else None,
                        source_type=ds.source_type if ds else None,
                        table_type=t.table_type,
                        owner=t.owner,
                        tags=[
                            {"name": tg.classification_name, "color": tg.color, "source": tg.source}
                            for tg in t_tags
                        ],
                    ),
                    ds.id if ds else None,
                    dm.id if dm else None,
                    t_tag_ids,
                )
            )

    # 字段（有关键词或显式指定 column 类型时参与搜索，避免空搜被海量列淹没）
    if kw or entity_type == "column":
        for c in cols:
            t = t_map.get(c.table_id)
            if t is None:
                continue
            dm = db_map.get(t.database_id)
            ds = ds_map.get(dm.data_source_id) if dm else None
            t_tags = [tg for tg in tags_by_table.get(t.id, []) if not tg.blocked]
            if _match(
                [c.name, c.comment, c.description, c.remark, c.data_type, t.name, t.display_name]
            ):
                raw_items.append(
                    (
                        SearchResultItem(
                            entity_type="column",
                            entity_id=c.id,
                            title=f"{t.name}.{c.name}",
                            subtitle=f"{ds.name if ds else ''} / {dm.name if dm else ''} · {c.data_type}",
                            display_name=c.comment,
                            description=c.description or c.remark,
                            table_id=t.id,
                            data_source_name=ds.name if ds else None,
                            database_name=dm.name if dm else None,
                            source_type=ds.source_type if ds else None,
                            owner=t.owner,
                            tags=[],
                        ),
                        ds.id if ds else None,
                        dm.id if dm else None,
                        [tg.classification_id for tg in t_tags],
                    )
                )

    # 分类标签
    if kw or entity_type == "classification":
        for cls in cls_rows:
            if _match([cls.name, cls.description]):
                raw_items.append(
                    (
                        SearchResultItem(
                            entity_type="classification",
                            entity_id=cls.id,
                            title=cls.name,
                            subtitle="分类标签",
                            description=cls.description,
                            tags=[{"name": cls.name, "color": cls.color, "source": "direct"}],
                        ),
                        None,
                        None,
                        [cls.id],
                    )
                )

    # 业务术语
    if kw or entity_type == "glossary_term":
        for term in term_rows:
            if _match([term.name, term.abbreviation, term.short_description, term.long_description]):
                raw_items.append(
                    (
                        SearchResultItem(
                            entity_type="glossary_term",
                            entity_id=term.id,
                            title=term.name,
                            subtitle=f"业务术语 · {cat_map.get(term.category_id, '')}",
                            description=term.short_description or term.long_description,
                            owner=term.owner,
                        ),
                        None,
                        None,
                        [],
                    )
                )

    # 血缘任务
    if kw or entity_type == "process":
        for p in proc_rows:
            if _match([p.name, p.description, p.owner, p.process_type]):
                raw_items.append(
                    (
                        SearchResultItem(
                            entity_type="process",
                            entity_id=p.id,
                            title=p.name,
                            subtitle=f"血缘任务 · {p.process_type.upper()}",
                            description=p.description,
                            owner=p.owner,
                        ),
                        None,
                        None,
                        [],
                    )
                )

    # 统计 Facets（基于关键词命中集，确保切分面仍可看到其他桶计数）
    entity_facet: Counter = Counter()
    source_facet: Counter = Counter()
    owner_facet: Counter = Counter()
    tag_facet: Counter = Counter()
    cls_name_map = {c.id: c.name for c in cls_rows}

    for item, _ds_id, _db_id, tag_ids in raw_items:
        entity_facet[item.entity_type] += 1
        if item.source_type:
            source_facet[item.source_type] += 1
        if item.owner:
            owner_facet[item.owner] += 1
        for tid in set(tag_ids):
            if tid in cls_name_map:
                tag_facet[str(tid)] += 1

    # 过滤
    filtered: List[SearchResultItem] = []
    for item, ds_id, db_id, tag_ids in raw_items:
        if entity_type and item.entity_type != entity_type:
            continue
        if source_type and item.source_type != source_type:
            continue
        if data_source_id is not None and ds_id != data_source_id:
            continue
        if database_id is not None and db_id != database_id:
            continue
        if classification_id is not None and classification_id not in tag_ids:
            continue
        if owner and item.owner != owner:
            continue
        filtered.append(item)

    total = len(filtered)
    start = (page - 1) * page_size
    page_items = filtered[start : start + page_size]

    facets: Dict[str, List[FacetBucket]] = {
        "entity_type": [
            FacetBucket(value=k, label=k, count=v) for k, v in entity_facet.most_common()
        ],
        "source_type": [
            FacetBucket(value=k, label=k, count=v) for k, v in source_facet.most_common()
        ],
        "owner": [
            FacetBucket(value=k, label=k, count=v) for k, v in owner_facet.most_common(10)
        ],
        "classification_id": [
            FacetBucket(value=k, label=cls_name_map.get(int(k), k), count=v)
            for k, v in tag_facet.most_common(12)
        ],
    }

    return SearchResponse(
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
        facets=facets,
    )


def quick_search(db: Session, keyword: str, limit: int = 12) -> List[QuickSearchItem]:
    resp = search_assets(db, keyword=keyword, page=1, page_size=limit)
    out: List[QuickSearchItem] = []
    for item in resp.items:
        if item.entity_type == "table":
            path = f"/tables/{item.entity_id}"
        elif item.entity_type == "column" and item.table_id:
            path = f"/tables/{item.table_id}"
        elif item.entity_type == "classification":
            path = f"/classifications?id={item.entity_id}"
        elif item.entity_type == "glossary_term":
            path = f"/glossary?term_id={item.entity_id}"
        else:
            path = "/lineage"
        out.append(
            QuickSearchItem(
                entity_type=item.entity_type,
                entity_id=item.entity_id,
                title=item.title,
                subtitle=item.subtitle,
                display_name=item.display_name,
                path=path,
            )
        )
    return out
