from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError, commit_or_conflict, flush_or_conflict
from app.models.datasource import DatabaseMeta, DataSource
from app.models.lineage import LineageEdge
from app.models.table_meta import ColumnMeta, TableMeta
from app.models.user_pref import FavoriteAsset
from app.schemas.datasource import (
    CatalogOverviewRead,
    CatalogTreeNode,
    DatabaseCreate,
    DatabaseRead,
    DatabaseUpdate,
    DataSourceCreate,
    DataSourceRead,
    DataSourceUpdate,
)
from app.schemas.table_meta import (
    ColumnCreate,
    ColumnRead,
    ColumnUpdate,
    TableCreate,
    TableDetailRead,
    TableListItem,
    TableUpdate,
)
from app.services._versioning import claim_version, mark_soft_deleted
from app.services.audit import compute_diff, record_audit
from app.services.classification import (
    build_propagation_snapshot,
    get_effective_tags_for_column,
    get_effective_tags_for_table,
    list_classifications,
)
from app.services.glossary import get_terms_map_for_entities


def _ensure_ds(db: Session, ds_id: int) -> DataSource:
    ds = db.get(DataSource, ds_id)
    if ds is None or ds.is_deleted:
        raise NotFoundError("数据源不存在", code="DATA_SOURCE_NOT_FOUND")
    return ds


def _ensure_db(db: Session, db_id: int) -> DatabaseMeta:
    dm = db.get(DatabaseMeta, db_id)
    if dm is None or dm.is_deleted:
        raise NotFoundError("数据库不存在", code="DATABASE_NOT_FOUND")
    return dm


def _ensure_table(db: Session, table_id: int) -> TableMeta:
    t = db.get(TableMeta, table_id)
    if t is None or t.is_deleted:
        raise NotFoundError("表不存在", code="TABLE_NOT_FOUND")
    return t


def _ensure_column(db: Session, col_id: int) -> ColumnMeta:
    c = db.get(ColumnMeta, col_id)
    if c is None or c.is_deleted:
        raise NotFoundError("字段不存在", code="COLUMN_NOT_FOUND")
    return c


# ── 数据源 CRUD ─────────────────────────────────────────────

def _data_source_count_maps(db: Session) -> Tuple[Dict[int, int], Dict[int, int]]:
    """一次分组聚合返回 {数据源ID: 数据库数} 与 {数据源ID: 表数}。"""
    db_counts = dict(
        db.execute(
            select(DatabaseMeta.data_source_id, func.count(DatabaseMeta.id))
            .where(DatabaseMeta.is_deleted.is_(False))
            .group_by(DatabaseMeta.data_source_id)
        ).all()
    )
    tbl_counts = dict(
        db.execute(
            select(DatabaseMeta.data_source_id, func.count(TableMeta.id))
            .join(TableMeta, TableMeta.database_id == DatabaseMeta.id)
            .where(DatabaseMeta.is_deleted.is_(False), TableMeta.is_deleted.is_(False))
            .group_by(DatabaseMeta.data_source_id)
        ).all()
    )
    return (
        {int(k): int(v) for k, v in db_counts.items()},
        {int(k): int(v) for k, v in tbl_counts.items()},
    )


def list_data_sources(db: Session) -> List[DataSourceRead]:
    rows = db.execute(select(DataSource).order_by(DataSource.id.asc())).scalars().all()
    db_count_by_ds, tbl_count_by_ds = _data_source_count_maps(db)
    return [
        DataSourceRead(
            id=r.id,
            name=r.name,
            source_type=r.source_type,
            cluster_name=r.cluster_name,
            host=r.host,
            port=r.port,
            owner=r.owner,
            description=r.description,
            custom_attributes=r.custom_attributes,
            version=r.version,
            database_count=db_count_by_ds.get(r.id, 0),
            table_count=tbl_count_by_ds.get(r.id, 0),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def create_data_source(db: Session, payload: DataSourceCreate) -> DataSourceRead:
    ds = DataSource(
        name=payload.name.strip(),
        source_type=payload.source_type,
        cluster_name=payload.cluster_name,
        host=payload.host,
        port=payload.port,
        owner=payload.owner,
        description=payload.description,
        custom_attributes=payload.custom_attributes,
    )
    db.add(ds)
    flush_or_conflict(db, fallback_detail="数据源名称冲突", fallback_code="DATA_SOURCE_EXISTS")
    record_audit(
        db,
        action="create",
        entity_type="data_source",
        entity_id=ds.id,
        entity_label=ds.name,
        summary=f"新建数据源「{ds.name}」({ds.source_type})",
    )
    commit_or_conflict(db, fallback_detail="数据源名称冲突", fallback_code="DATA_SOURCE_EXISTS")
    db.refresh(ds)
    return DataSourceRead(
        id=ds.id,
        name=ds.name,
        source_type=ds.source_type,
        cluster_name=ds.cluster_name,
        host=ds.host,
        port=ds.port,
        owner=ds.owner,
        description=ds.description,
        custom_attributes=ds.custom_attributes,
        version=ds.version,
        database_count=0,
        table_count=0,
        created_at=ds.created_at,
        updated_at=ds.updated_at,
    )


def update_data_source(db: Session, ds_id: int, payload: DataSourceUpdate) -> DataSourceRead:
    ds = _ensure_ds(db, ds_id)
    before = {
        "name": ds.name,
        "source_type": ds.source_type,
        "cluster_name": ds.cluster_name,
        "host": ds.host,
        "port": ds.port,
        "owner": ds.owner,
        "description": ds.description,
        "custom_attributes": ds.custom_attributes,
    }
    data = payload.model_dump(exclude_unset=True)
    expected_version = data.pop("version", None)
    claim_version(db, DataSource, ds_id, expected_version, entity_label="数据源")
    for k, v in data.items():
        setattr(ds, k, v.strip() if isinstance(v, str) and k == "name" else v)
    after = {
        "name": ds.name,
        "source_type": ds.source_type,
        "cluster_name": ds.cluster_name,
        "host": ds.host,
        "port": ds.port,
        "owner": ds.owner,
        "description": ds.description,
        "custom_attributes": ds.custom_attributes,
    }
    record_audit(
        db,
        action="update",
        entity_type="data_source",
        entity_id=ds.id,
        entity_label=ds.name,
        summary=f"更新数据源「{ds.name}」",
        changes=compute_diff(before, after),
    )
    commit_or_conflict(db, fallback_detail="更新数据源冲突", fallback_code="DATA_SOURCE_EXISTS")
    db.refresh(ds)
    return next(item for item in list_data_sources(db) if item.id == ds_id)


def delete_data_source(db: Session, ds_id: int) -> None:
    ds = _ensure_ds(db, ds_id)
    if db.execute(select(DatabaseMeta.id).where(DatabaseMeta.data_source_id == ds_id)).first():
        raise ValidationError("该数据源下仍存在数据库，请先删除下属数据库", code="DATA_SOURCE_NOT_EMPTY")
    mark_soft_deleted(ds)
    record_audit(
        db,
        action="delete",
        entity_type="data_source",
        entity_id=ds.id,
        entity_label=ds.name,
        summary=f"删除数据源「{ds.name}」",
    )
    db.commit()


# ── 数据库 CRUD ─────────────────────────────────────────────

def list_databases(db: Session, *, data_source_id: Optional[int] = None) -> List[DatabaseRead]:
    ds_map = {d.id: d for d in db.execute(select(DataSource)).scalars().all()}
    stmt = select(DatabaseMeta)
    if data_source_id is not None:
        stmt = stmt.where(DatabaseMeta.data_source_id == data_source_id)
    rows = db.execute(stmt.order_by(DatabaseMeta.id.asc())).scalars().all()
    db_ids = [r.id for r in rows]
    tbl_counts: Dict[int, int] = {}
    if db_ids:
        tbl_counts = {
            int(db_id): int(count)
            for db_id, count in db.execute(
                select(TableMeta.database_id, func.count(TableMeta.id))
                .where(TableMeta.database_id.in_(db_ids), TableMeta.is_deleted.is_(False))
                .group_by(TableMeta.database_id)
            ).all()
        }
    return [
        DatabaseRead(
            id=r.id,
            data_source_id=r.data_source_id,
            data_source_name=ds_map[r.data_source_id].name if r.data_source_id in ds_map else "",
            source_type=ds_map[r.data_source_id].source_type if r.data_source_id in ds_map else "",
            name=r.name,
            display_name=r.display_name,
            owner=r.owner,
            description=r.description,
            custom_attributes=r.custom_attributes,
            version=r.version,
            table_count=tbl_counts.get(r.id, 0),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def create_database(db: Session, payload: DatabaseCreate) -> DatabaseRead:
    ds = _ensure_ds(db, payload.data_source_id)
    dm = DatabaseMeta(
        data_source_id=payload.data_source_id,
        name=payload.name.strip(),
        display_name=payload.display_name,
        owner=payload.owner,
        description=payload.description,
        custom_attributes=payload.custom_attributes,
    )
    db.add(dm)
    flush_or_conflict(db, fallback_detail="该数据源下已存在同名数据库", fallback_code="DATABASE_EXISTS")
    record_audit(
        db,
        action="create",
        entity_type="database",
        entity_id=dm.id,
        entity_label=f"{ds.name}.{dm.name}",
        summary=f"在数据源「{ds.name}」下新建数据库「{dm.name}」",
    )
    commit_or_conflict(db, fallback_detail="该数据源下已存在同名数据库", fallback_code="DATABASE_EXISTS")
    db.refresh(dm)
    return DatabaseRead(
        id=dm.id,
        data_source_id=dm.data_source_id,
        data_source_name=ds.name,
        source_type=ds.source_type,
        name=dm.name,
        display_name=dm.display_name,
        owner=dm.owner,
        description=dm.description,
        custom_attributes=dm.custom_attributes,
        version=dm.version,
        table_count=0,
        created_at=dm.created_at,
        updated_at=dm.updated_at,
    )


def update_database(db: Session, db_id: int, payload: DatabaseUpdate) -> DatabaseRead:
    dm = _ensure_db(db, db_id)
    before = {
        "name": dm.name,
        "display_name": dm.display_name,
        "owner": dm.owner,
        "description": dm.description,
        "custom_attributes": dm.custom_attributes,
    }
    data = payload.model_dump(exclude_unset=True)
    expected_version = data.pop("version", None)
    claim_version(db, DatabaseMeta, db_id, expected_version, entity_label="数据库")
    for k, v in data.items():
        setattr(dm, k, v.strip() if isinstance(v, str) and k == "name" else v)
    after = {
        "name": dm.name,
        "display_name": dm.display_name,
        "owner": dm.owner,
        "description": dm.description,
        "custom_attributes": dm.custom_attributes,
    }
    record_audit(
        db,
        action="update",
        entity_type="database",
        entity_id=dm.id,
        entity_label=dm.name,
        summary=f"更新数据库「{dm.name}」",
        changes=compute_diff(before, after),
    )
    commit_or_conflict(db, fallback_detail="更新数据库冲突", fallback_code="DATABASE_EXISTS")
    return next(item for item in list_databases(db) if item.id == db_id)


def delete_database(db: Session, db_id: int) -> None:
    dm = _ensure_db(db, db_id)
    if db.execute(select(TableMeta.id).where(TableMeta.database_id == db_id)).first():
        raise ValidationError("该数据库下仍存在表，请先删除下属表", code="DATABASE_NOT_EMPTY")
    mark_soft_deleted(dm)
    record_audit(
        db,
        action="delete",
        entity_type="database",
        entity_id=dm.id,
        entity_label=dm.name,
        summary=f"删除数据库「{dm.name}」",
    )
    db.commit()


# ── 目录树 ──────────────────────────────────────────────────

def _data_source_tree_node(
    *,
    ds_id: int,
    name: str,
    cluster_name: Optional[str],
    source_type: str,
    table_count: int,
    has_children: bool,
) -> CatalogTreeNode:
    """根层数据源节点：目录树与目录概览共用同一构造，避免两处字段漂移。"""
    return CatalogTreeNode(
        key=f"data_source:{ds_id}",
        node_type="data_source",
        id=ds_id,
        title=name,
        subtitle=cluster_name or source_type.upper(),
        source_type=source_type,
        table_count=table_count,
        has_children=has_children,
    )


def get_catalog_tree(db: Session, parent_key: Optional[str] = None) -> List[CatalogTreeNode]:
    """按层级返回目录树节点；不传 parent_key 时返回根层数据源（子节点懒加载）。"""
    if parent_key:
        return _get_catalog_children(db, parent_key)

    dss = db.execute(select(DataSource).order_by(DataSource.id.asc())).scalars().all()
    db_counts, tbl_counts = _data_source_count_maps(db)
    return [
        _data_source_tree_node(
            ds_id=ds.id,
            name=ds.name,
            cluster_name=ds.cluster_name,
            source_type=ds.source_type,
            table_count=tbl_counts.get(ds.id, 0),
            has_children=db_counts.get(ds.id, 0) > 0,
        )
        for ds in dss
    ]


def _parse_catalog_parent_key(parent_key: str) -> Tuple[str, int]:
    node_type, sep, raw_id = parent_key.partition(":")
    if not sep or node_type not in ("data_source", "database") or not raw_id.isdigit():
        raise ValidationError("无效的目录树节点标识", code="INVALID_TREE_NODE")
    return node_type, int(raw_id)


def _get_catalog_children(db: Session, parent_key: str) -> List[CatalogTreeNode]:
    node_type, node_id = _parse_catalog_parent_key(parent_key)
    if node_type == "data_source":
        ds = _ensure_ds(db, node_id)
        dbs = (
            db.execute(
                select(DatabaseMeta)
                .where(DatabaseMeta.data_source_id == ds.id)
                .order_by(DatabaseMeta.id.asc())
            )
            .scalars()
            .all()
        )
        db_ids = [dm.id for dm in dbs]
        counts: Dict[int, int] = {}
        if db_ids:
            counts = {
                int(db_id): int(count)
                for db_id, count in db.execute(
                    select(TableMeta.database_id, func.count(TableMeta.id))
                    .where(TableMeta.database_id.in_(db_ids))
                    .group_by(TableMeta.database_id)
                ).all()
            }
        return [
            CatalogTreeNode(
                key=f"database:{dm.id}",
                node_type="database",
                id=dm.id,
                title=dm.name,
                subtitle=dm.display_name,
                source_type=ds.source_type,
                table_count=counts.get(dm.id, 0),
                has_children=counts.get(dm.id, 0) > 0,
            )
            for dm in dbs
        ]

    dm = _ensure_db(db, node_id)
    ds = db.get(DataSource, dm.data_source_id)
    source_type = ds.source_type if ds is not None and not ds.is_deleted else None
    tables = db.execute(
        select(TableMeta.id, TableMeta.name, TableMeta.display_name, TableMeta.table_type)
        .where(TableMeta.database_id == dm.id, TableMeta.is_deleted.is_(False))
        .order_by(TableMeta.id.asc())
    ).all()
    return [
        CatalogTreeNode(
            key=f"table:{row.id}",
            node_type="table",
            id=row.id,
            title=row.name,
            subtitle=row.display_name,
            source_type=source_type,
            table_type=row.table_type,
        )
        for row in tables
    ]


def get_catalog_overview(db: Session) -> CatalogOverviewRead:
    """进入资产目录页的一次性概览：顶部四项统计 + 下拉/导航数据 + 目录树根层。"""
    data_sources = list_data_sources(db)
    databases = list_databases(db)
    classifications = list_classifications(db)
    tree_roots = [
        _data_source_tree_node(
            ds_id=ds.id,
            name=ds.name,
            cluster_name=ds.cluster_name,
            source_type=ds.source_type,
            table_count=ds.table_count,
            has_children=ds.database_count > 0,
        )
        for ds in data_sources
    ]
    return CatalogOverviewRead(
        data_source_count=len(data_sources),
        database_count=len(databases),
        table_count=sum(ds.table_count for ds in data_sources),
        classification_count=len(classifications),
        data_sources=data_sources,
        databases=databases,
        classifications=classifications,
        tree_roots=tree_roots,
    )


# ── 表 / 字段 CRUD ──────────────────────────────────────────

def _build_table_list_item(
    t: TableMeta,
    *,
    db_map: Dict[int, DatabaseMeta],
    ds_map: Dict[int, DataSource],
    col_counts: Dict[int, int],
    tags_by_table: dict,
    terms_map: dict,
    fav_table_ids: set,
) -> TableListItem:
    dm = db_map.get(t.database_id)
    ds = ds_map.get(dm.data_source_id) if dm else None
    return TableListItem(
        id=t.id,
        database_id=t.database_id,
        database_name=dm.name if dm else "",
        data_source_id=ds.id if ds else 0,
        data_source_name=ds.name if ds else "",
        source_type=ds.source_type if ds else "",
        name=t.name,
        display_name=t.display_name,
        table_type=t.table_type,
        owner=t.owner,
        description=t.description,
        row_count_estimate=t.row_count_estimate,
        storage_format=t.storage_format,
        column_count=int(col_counts.get(t.id, 0)),
        tags=[tg for tg in tags_by_table.get(t.id, []) if not tg.blocked],
        terms=terms_map.get(("table", t.id), []),
        is_favorited=(t.id in fav_table_ids),
        version=t.version,
        updated_at=t.updated_at,
    )


def list_tables(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    data_source_id: Optional[int] = None,
    database_id: Optional[int] = None,
    table_type: Optional[str] = None,
    owner: Optional[str] = None,
    classification_id: Optional[int] = None,
    keyword: Optional[str] = None,
    client_ip: Optional[str] = None,
) -> Tuple[List[TableListItem], int]:
    conditions = [TableMeta.is_deleted.is_(False)]
    if database_id is not None:
        conditions.append(TableMeta.database_id == database_id)
    elif data_source_id is not None:
        db_ids = [
            row[0]
            for row in db.execute(
                select(DatabaseMeta.id).where(
                    DatabaseMeta.data_source_id == data_source_id,
                    DatabaseMeta.is_deleted.is_(False),
                )
            ).all()
        ]
        if not db_ids:
            return [], 0
        conditions.append(TableMeta.database_id.in_(db_ids))
    if table_type:
        conditions.append(TableMeta.table_type == table_type)
    if owner:
        conditions.append(TableMeta.owner == owner)
    if keyword and keyword.strip():
        pat = f"%{keyword.strip()}%"
        conditions.append(
            TableMeta.name.ilike(pat)
            | TableMeta.display_name.ilike(pat)
            | TableMeta.description.ilike(pat)
        )

    ordered_ids_stmt = (
        select(TableMeta.id)
        .where(*conditions)
        .order_by(desc(TableMeta.updated_at), TableMeta.id.asc())
    )
    start = (page - 1) * page_size

    if classification_id is None:
        total = int(db.execute(select(func.count(TableMeta.id)).where(*conditions)).scalar_one())
        page_ids = [
            row[0]
            for row in db.execute(ordered_ids_stmt.offset(start).limit(page_size)).all()
        ]
    else:
        candidate_ids = [row[0] for row in db.execute(ordered_ids_stmt).all()]
        filter_snap = build_propagation_snapshot(db, include_columns=False)
        matched_ids = [
            tid
            for tid in candidate_ids
            if any(
                tg.classification_id == classification_id and not tg.blocked
                for tg in get_effective_tags_for_table(filter_snap, tid)
            )
        ]
        total = len(matched_ids)
        page_ids = matched_ids[start : start + page_size]

    if not page_ids:
        return [], total

    page_rows = (
        db.execute(
            select(TableMeta)
            .where(TableMeta.id.in_(page_ids), TableMeta.is_deleted.is_(False))
            .order_by(desc(TableMeta.updated_at), TableMeta.id.asc())
        )
        .scalars()
        .all()
    )
    db_ids_page = {t.database_id for t in page_rows}
    db_map: Dict[int, DatabaseMeta] = {}
    if db_ids_page:
        db_map = {
            d.id: d
            for d in db.execute(
                select(DatabaseMeta).where(
                    DatabaseMeta.id.in_(db_ids_page), DatabaseMeta.is_deleted.is_(False)
                )
            )
            .scalars()
            .all()
        }
    ds_ids_page = {d.data_source_id for d in db_map.values()}
    ds_map: Dict[int, DataSource] = {}
    if ds_ids_page:
        ds_map = {
            d.id: d
            for d in db.execute(
                select(DataSource).where(
                    DataSource.id.in_(ds_ids_page), DataSource.is_deleted.is_(False)
                )
            )
            .scalars()
            .all()
        }
    page_table_ids = [t.id for t in page_rows]
    col_counts = {
        int(k): int(v)
        for k, v in db.execute(
            select(ColumnMeta.table_id, func.count(ColumnMeta.id))
            .where(
                ColumnMeta.table_id.in_(page_table_ids),
                ColumnMeta.is_deleted.is_(False),
            )
            .group_by(ColumnMeta.table_id)
        ).all()
    }
    snap = build_propagation_snapshot(db, include_columns=False)
    tags_by_table = {tid: get_effective_tags_for_table(snap, tid) for tid in page_table_ids}
    terms_map = get_terms_map_for_entities(db, entity_type="table", entity_ids=page_table_ids)
    fav_ids: set = set()
    if client_ip is not None:
        fav_ids = set(
            db.execute(
                select(FavoriteAsset.entity_id).where(
                    FavoriteAsset.client_ip == client_ip,
                    FavoriteAsset.entity_type == "table",
                    FavoriteAsset.entity_id.in_(page_table_ids),
                )
            )
            .scalars()
            .all()
        )
    items = [
        _build_table_list_item(
            t,
            db_map=db_map,
            ds_map=ds_map,
            col_counts=col_counts,
            tags_by_table=tags_by_table,
            terms_map=terms_map,
            fav_table_ids=fav_ids,
        )
        for t in page_rows
    ]
    return items, total


def get_table_detail(db: Session, table_id: int, *, client_ip: Optional[str] = None) -> TableDetailRead:
    t = _ensure_table(db, table_id)
    dm = db.get(DatabaseMeta, t.database_id)
    ds = db.get(DataSource, dm.data_source_id) if dm else None
    cols = (
        db.execute(
            select(ColumnMeta)
            .where(ColumnMeta.table_id == table_id)
            .order_by(ColumnMeta.ordinal_position.asc(), ColumnMeta.id.asc())
        )
        .scalars()
        .all()
    )
    snap = build_propagation_snapshot(db)
    table_tags = get_effective_tags_for_table(snap, table_id)
    table_terms_map = get_terms_map_for_entities(db, entity_type="table", entity_ids=[table_id])
    column_terms_map = get_terms_map_for_entities(
        db, entity_type="column", entity_ids=[c.id for c in cols]
    )

    fav = False
    if client_ip is not None:
        fav = (
            db.execute(
                select(FavoriteAsset.id).where(
                    FavoriteAsset.client_ip == client_ip,
                    FavoriteAsset.entity_type == "table",
                    FavoriteAsset.entity_id == table_id,
                )
            ).first()
            is not None
        )

    # 上下游任务数量
    upstream_cnt = int(
        db.execute(
            select(func.count())
            .select_from(LineageEdge)
            .where(LineageEdge.table_id == table_id, LineageEdge.direction == "output")
        ).scalar_one()
    )
    downstream_cnt = int(
        db.execute(
            select(func.count())
            .select_from(LineageEdge)
            .where(LineageEdge.table_id == table_id, LineageEdge.direction == "input")
        ).scalar_one()
    )

    col_reads = [
        ColumnRead(
            id=c.id,
            table_id=c.table_id,
            name=c.name,
            data_type=c.data_type,
            comment=c.comment,
            description=c.description,
            remark=c.remark,
            ordinal_position=c.ordinal_position,
            is_primary_key=c.is_primary_key,
            is_nullable=c.is_nullable,
            is_partition_key=c.is_partition_key,
            default_value=c.default_value,
            custom_attributes=c.custom_attributes,
            tags=get_effective_tags_for_column(
                snap,
                c.id,
                column_name=c.name,
                table_id=c.table_id,
                parent_table_tags=table_tags,
            ),
            terms=column_terms_map.get(("column", c.id), []),
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in cols
    ]

    return TableDetailRead(
        id=t.id,
        database_id=t.database_id,
        database_name=dm.name if dm else "",
        data_source_id=ds.id if ds else 0,
        data_source_name=ds.name if ds else "",
        source_type=ds.source_type if ds else "",
        name=t.name,
        display_name=t.display_name,
        table_type=t.table_type,
        owner=t.owner,
        description=t.description,
        row_count_estimate=t.row_count_estimate,
        storage_format=t.storage_format,
        ddl_sql=t.ddl_sql,
        custom_attributes=t.custom_attributes,
        column_count=len(col_reads),
        tags=table_tags,
        terms=table_terms_map.get(("table", t.id), []),
        is_favorited=fav,
        upstream_count=upstream_cnt,
        downstream_count=downstream_cnt,
        columns=col_reads,
        version=t.version,
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


def create_table(db: Session, payload: TableCreate) -> TableDetailRead:
    dm = _ensure_db(db, payload.database_id)
    t = TableMeta(
        database_id=payload.database_id,
        name=payload.name.strip(),
        display_name=payload.display_name,
        table_type=payload.table_type,
        owner=payload.owner,
        description=payload.description,
        row_count_estimate=payload.row_count_estimate,
        storage_format=payload.storage_format,
        ddl_sql=payload.ddl_sql,
        custom_attributes=payload.custom_attributes,
    )
    db.add(t)
    flush_or_conflict(db, fallback_detail="该数据库下已存在同名表", fallback_code="TABLE_EXISTS")
    for idx, col in enumerate(payload.columns):
        db.add(
            ColumnMeta(
                table_id=t.id,
                name=col.name.strip(),
                data_type=col.data_type.strip(),
                comment=col.comment,
                description=col.description,
                remark=col.remark,
                ordinal_position=col.ordinal_position if col.ordinal_position else idx + 1,
                is_primary_key=col.is_primary_key,
                is_nullable=col.is_nullable,
                is_partition_key=col.is_partition_key,
                default_value=col.default_value,
                custom_attributes=col.custom_attributes,
            )
        )
    record_audit(
        db,
        action="create",
        entity_type="table",
        entity_id=t.id,
        entity_label=f"{dm.name}.{t.name}",
        summary=f"创建表「{dm.name}.{t.name}」（含 {len(payload.columns)} 个字段）",
    )
    commit_or_conflict(db, fallback_detail="表或字段名称冲突", fallback_code="TABLE_EXISTS")
    return get_table_detail(db, t.id)


def update_table(db: Session, table_id: int, payload: TableUpdate) -> TableDetailRead:
    t = _ensure_table(db, table_id)
    dm = db.get(DatabaseMeta, t.database_id)
    before = {
        "name": t.name,
        "display_name": t.display_name,
        "table_type": t.table_type,
        "owner": t.owner,
        "description": t.description,
        "row_count_estimate": t.row_count_estimate,
        "storage_format": t.storage_format,
        "ddl_sql": t.ddl_sql,
        "custom_attributes": t.custom_attributes,
    }
    data = payload.model_dump(exclude_unset=True)
    expected_version = data.pop("version", None)
    claim_version(db, TableMeta, table_id, expected_version, entity_label="表元数据")
    for k, v in data.items():
        setattr(t, k, v.strip() if isinstance(v, str) and k == "name" else v)
    after = {
        "name": t.name,
        "display_name": t.display_name,
        "table_type": t.table_type,
        "owner": t.owner,
        "description": t.description,
        "row_count_estimate": t.row_count_estimate,
        "storage_format": t.storage_format,
        "ddl_sql": t.ddl_sql,
        "custom_attributes": t.custom_attributes,
    }
    label = f"{dm.name}.{t.name}" if dm else t.name
    record_audit(
        db,
        action="update",
        entity_type="table",
        entity_id=t.id,
        entity_label=label,
        summary=f"更新表「{label}」",
        changes=compute_diff(before, after),
    )
    commit_or_conflict(db, fallback_detail="更新表元数据冲突", fallback_code="TABLE_EXISTS")
    return get_table_detail(db, table_id)


def delete_table(db: Session, table_id: int) -> None:
    t = _ensure_table(db, table_id)
    dm = db.get(DatabaseMeta, t.database_id)
    for col in db.execute(select(ColumnMeta).where(ColumnMeta.table_id == table_id)).scalars().all():
        mark_soft_deleted(col)
    for edge in db.execute(select(LineageEdge).where(LineageEdge.table_id == table_id)).scalars().all():
        db.delete(edge)
    mark_soft_deleted(t)
    label = f"{dm.name}.{t.name}" if dm else t.name
    record_audit(
        db,
        action="delete",
        entity_type="table",
        entity_id=t.id,
        entity_label=label,
        summary=f"删除表「{label}」",
    )
    db.commit()


def create_column(db: Session, table_id: int, payload: ColumnCreate) -> ColumnRead:
    t = _ensure_table(db, table_id)
    max_pos = db.execute(
        select(func.max(ColumnMeta.ordinal_position)).where(ColumnMeta.table_id == table_id)
    ).scalar_one()
    pos = payload.ordinal_position if payload.ordinal_position else (int(max_pos or 0) + 1)
    col = ColumnMeta(
        table_id=table_id,
        name=payload.name.strip(),
        data_type=payload.data_type.strip(),
        comment=payload.comment,
        description=payload.description,
        remark=payload.remark,
        ordinal_position=pos,
        is_primary_key=payload.is_primary_key,
        is_nullable=payload.is_nullable,
        is_partition_key=payload.is_partition_key,
        default_value=payload.default_value,
        custom_attributes=payload.custom_attributes,
    )
    db.add(col)
    flush_or_conflict(db, fallback_detail="该表下已存在同名字段", fallback_code="COLUMN_EXISTS")
    record_audit(
        db,
        action="create",
        entity_type="column",
        entity_id=col.id,
        entity_label=f"{t.name}.{col.name}",
        summary=f"新增字段「{t.name}.{col.name}」({col.data_type})",
    )
    commit_or_conflict(db, fallback_detail="该表下已存在同名字段", fallback_code="COLUMN_EXISTS")
    db.refresh(col)
    snap = build_propagation_snapshot(db)
    return ColumnRead(
        id=col.id,
        table_id=col.table_id,
        name=col.name,
        data_type=col.data_type,
        comment=col.comment,
        description=col.description,
        remark=col.remark,
        ordinal_position=col.ordinal_position,
        is_primary_key=col.is_primary_key,
        is_nullable=col.is_nullable,
        is_partition_key=col.is_partition_key,
        default_value=col.default_value,
        custom_attributes=col.custom_attributes,
        tags=get_effective_tags_for_column(
            snap, col.id, column_name=col.name, table_id=col.table_id
        ),
        terms=[],
        created_at=col.created_at,
        updated_at=col.updated_at,
    )


def update_column(db: Session, col_id: int, payload: ColumnUpdate) -> ColumnRead:
    col = _ensure_column(db, col_id)
    t = db.get(TableMeta, col.table_id)
    before = {
        "name": col.name,
        "data_type": col.data_type,
        "comment": col.comment,
        "description": col.description,
        "remark": col.remark,
        "ordinal_position": col.ordinal_position,
        "is_primary_key": col.is_primary_key,
        "is_nullable": col.is_nullable,
        "is_partition_key": col.is_partition_key,
        "default_value": col.default_value,
    }
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(col, k, v.strip() if isinstance(v, str) and k in ("name", "data_type") else v)
    after = {
        "name": col.name,
        "data_type": col.data_type,
        "comment": col.comment,
        "description": col.description,
        "remark": col.remark,
        "ordinal_position": col.ordinal_position,
        "is_primary_key": col.is_primary_key,
        "is_nullable": col.is_nullable,
        "is_partition_key": col.is_partition_key,
        "default_value": col.default_value,
    }
    label = f"{t.name}.{col.name}" if t else col.name
    record_audit(
        db,
        action="update",
        entity_type="column",
        entity_id=col.id,
        entity_label=label,
        summary=f"更新字段「{label}」",
        changes=compute_diff(before, after, entity_type="column"),
    )
    commit_or_conflict(db, fallback_detail="更新字段冲突", fallback_code="COLUMN_EXISTS")
    db.refresh(col)
    snap = build_propagation_snapshot(db)
    column_terms_map = get_terms_map_for_entities(db, entity_type="column", entity_ids=[col.id])
    return ColumnRead(
        id=col.id,
        table_id=col.table_id,
        name=col.name,
        data_type=col.data_type,
        comment=col.comment,
        description=col.description,
        remark=col.remark,
        ordinal_position=col.ordinal_position,
        is_primary_key=col.is_primary_key,
        is_nullable=col.is_nullable,
        is_partition_key=col.is_partition_key,
        default_value=col.default_value,
        custom_attributes=col.custom_attributes,
        tags=get_effective_tags_for_column(
            snap, col.id, column_name=col.name, table_id=col.table_id
        ),
        terms=column_terms_map.get(("column", col.id), []),
        created_at=col.created_at,
        updated_at=col.updated_at,
    )


def delete_column(db: Session, col_id: int) -> None:
    col = _ensure_column(db, col_id)
    t = db.get(TableMeta, col.table_id)
    mark_soft_deleted(col)
    label = f"{t.name}.{col.name}" if t else col.name
    record_audit(
        db,
        action="delete",
        entity_type="column",
        entity_id=col.id,
        entity_label=label,
        summary=f"删除字段「{label}」",
    )
    db.commit()
