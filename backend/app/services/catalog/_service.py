from __future__ import annotations

from collections import Counter
from typing import Dict, List, Optional, Tuple

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError, commit_or_conflict, flush_or_conflict
from app.models.audit import AuditLog
from app.models.classification import Classification
from app.models.datasource import DatabaseMeta, DataSource
from app.models.glossary import GlossaryTerm
from app.models.lineage import LineageEdge, LineageProcess
from app.models.table_meta import ColumnMeta, TableMeta
from app.models.user_pref import FavoriteAsset
from app.schemas.datasource import (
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
    DashboardStatsRead,
    TableCreate,
    TableDetailRead,
    TableListItem,
    TableUpdate,
)
from app.services._versioning import claim_version, mark_soft_deleted
from app.services.audit import compute_diff, record_audit
from app.services.classification import (
    build_propagation_snapshot,
    compute_table_tag_ids_map,
    get_effective_tags_for_column,
    get_effective_tags_for_table,
)
from app.services.glossary import get_terms_map_by_entities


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

def list_data_sources(db: Session) -> List[DataSourceRead]:
    rows = db.execute(select(DataSource).order_by(DataSource.id.asc())).scalars().all()
    dbs = db.execute(select(DatabaseMeta)).scalars().all()
    db_count_by_ds: Dict[int, int] = Counter(d.data_source_id for d in dbs)
    db_to_ds = {d.id: d.data_source_id for d in dbs}
    tables = db.execute(select(TableMeta.database_id)).all()
    tbl_count_by_ds: Dict[int, int] = Counter(
        db_to_ds[row[0]] for row in tables if row[0] in db_to_ds
    )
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
    tbl_counts = dict(
        db.execute(
            select(TableMeta.database_id, func.count()).group_by(TableMeta.database_id)
        ).all()
    )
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
            table_count=int(tbl_counts.get(r.id, 0)),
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

def get_catalog_tree(db: Session) -> List[CatalogTreeNode]:
    dss = db.execute(select(DataSource).order_by(DataSource.id.asc())).scalars().all()
    dbs = db.execute(select(DatabaseMeta).order_by(DatabaseMeta.id.asc())).scalars().all()
    tables = db.execute(select(TableMeta).order_by(TableMeta.id.asc())).scalars().all()

    tables_by_db: Dict[int, List[TableMeta]] = {}
    for t in tables:
        tables_by_db.setdefault(t.database_id, []).append(t)

    dbs_by_ds: Dict[int, List[DatabaseMeta]] = {}
    for dm in dbs:
        dbs_by_ds.setdefault(dm.data_source_id, []).append(dm)

    tree: List[CatalogTreeNode] = []
    for ds in dss:
        db_nodes: List[CatalogTreeNode] = []
        for dm in dbs_by_ds.get(ds.id, []):
            t_nodes = [
                CatalogTreeNode(
                    key=f"table:{t.id}",
                    node_type="table",
                    id=t.id,
                    title=t.name,
                    subtitle=t.display_name,
                    source_type=ds.source_type,
                    table_type=t.table_type,
                    children=[],
                )
                for t in tables_by_db.get(dm.id, [])
            ]
            db_nodes.append(
                CatalogTreeNode(
                    key=f"database:{dm.id}",
                    node_type="database",
                    id=dm.id,
                    title=dm.name,
                    subtitle=dm.display_name,
                    source_type=ds.source_type,
                    children=t_nodes,
                )
            )
        tree.append(
            CatalogTreeNode(
                key=f"data_source:{ds.id}",
                node_type="data_source",
                id=ds.id,
                title=ds.name,
                subtitle=ds.cluster_name or ds.source_type.upper(),
                source_type=ds.source_type,
                children=db_nodes,
            )
        )
    return tree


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
    user_id: Optional[int] = None,
) -> Tuple[List[TableListItem], int]:
    ds_map = {d.id: d for d in db.execute(select(DataSource)).scalars().all()}
    db_map = {d.id: d for d in db.execute(select(DatabaseMeta)).scalars().all()}
    col_counts = dict(
        db.execute(
            select(ColumnMeta.table_id, func.count()).group_by(ColumnMeta.table_id)
        ).all()
    )
    _, tags_by_table = compute_table_tag_ids_map(db)
    terms_map = get_terms_map_by_entities(db)
    fav_ids: set = set()
    if user_id is not None:
        fav_ids = set(
            db.execute(
                select(FavoriteAsset.entity_id).where(
                    FavoriteAsset.user_id == user_id,
                    FavoriteAsset.entity_type == "table",
                )
            )
            .scalars()
            .all()
        )

    stmt = select(TableMeta)
    if database_id is not None:
        stmt = stmt.where(TableMeta.database_id == database_id)
    elif data_source_id is not None:
        db_ids = [d.id for d in db_map.values() if d.data_source_id == data_source_id]
        if not db_ids:
            return [], 0
        stmt = stmt.where(TableMeta.database_id.in_(db_ids))
    if table_type:
        stmt = stmt.where(TableMeta.table_type == table_type)
    if owner:
        stmt = stmt.where(TableMeta.owner == owner)
    if keyword and keyword.strip():
        pat = f"%{keyword.strip()}%"
        stmt = stmt.where(
            TableMeta.name.ilike(pat)
            | TableMeta.display_name.ilike(pat)
            | TableMeta.description.ilike(pat)
        )
    all_tables = db.execute(stmt.order_by(desc(TableMeta.updated_at), TableMeta.id.asc())).scalars().all()
    if classification_id is not None:
        all_tables = [
            t
            for t in all_tables
            if any(
                tg.classification_id == classification_id and not tg.blocked
                for tg in tags_by_table.get(t.id, [])
            )
        ]

    total = len(all_tables)
    start = (page - 1) * page_size
    page_rows = all_tables[start : start + page_size]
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


def get_table_detail(db: Session, table_id: int, *, user_id: Optional[int] = None) -> TableDetailRead:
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
    terms_map = get_terms_map_by_entities(db)

    fav = False
    if user_id is not None:
        fav = (
            db.execute(
                select(FavoriteAsset.id).where(
                    FavoriteAsset.user_id == user_id,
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
            tags=get_effective_tags_for_column(snap, c.id, parent_table_tags=table_tags),
            terms=terms_map.get(("column", c.id), []),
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
        terms=terms_map.get(("table", t.id), []),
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
        tags=get_effective_tags_for_column(snap, col.id),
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
    terms_map = get_terms_map_by_entities(db)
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
        tags=get_effective_tags_for_column(snap, col.id),
        terms=terms_map.get(("column", col.id), []),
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


# ── 工作台概览统计 ──────────────────────────────────────────

def get_dashboard_stats(db: Session, *, user_id: Optional[int] = None) -> DashboardStatsRead:
    ds_rows = db.execute(select(DataSource)).scalars().all()
    db_rows = db.execute(select(DatabaseMeta)).scalars().all()
    t_rows = db.execute(select(TableMeta)).scalars().all()
    col_cnt = int(db.execute(select(func.count()).select_from(ColumnMeta)).scalar_one())
    cls_cnt = int(db.execute(select(func.count()).select_from(Classification)).scalar_one())
    proc_cnt = int(db.execute(select(func.count()).select_from(LineageProcess)).scalar_one())
    term_cnt = int(db.execute(select(func.count()).select_from(GlossaryTerm)).scalar_one())

    _, tags_by_table = compute_table_tag_ids_map(db)
    tagged_tables = sum(
        1 for t in t_rows if any(not tg.blocked for tg in tags_by_table.get(t.id, []))
    )
    described_tables = sum(1 for t in t_rows if t.description and t.description.strip())

    # 数据源类型分布
    ds_map = {d.id: d for d in ds_rows}
    db_map = {d.id: d for d in db_rows}
    type_counter: Counter = Counter()
    for t in t_rows:
        dm = db_map.get(t.database_id)
        ds = ds_map.get(dm.data_source_id) if dm else None
        type_counter[ds.source_type if ds else "other"] += 1
    src_dist = [{"source_type": k, "count": v} for k, v in type_counter.most_common()]

    # 高频标签
    tag_counter: Counter = Counter()
    tag_colors: Dict[str, str] = {}
    for tags in tags_by_table.values():
        for tg in tags:
            if tg.blocked:
                continue
            tag_counter[tg.classification_name] += 1
            tag_colors[tg.classification_name] = tg.color
    top_tags = [
        {"name": name, "count": cnt, "color": tag_colors.get(name, "blue")}
        for name, cnt in tag_counter.most_common(8)
    ]

    # 最近审计
    audits = (
        db.execute(select(AuditLog).order_by(desc(AuditLog.created_at), desc(AuditLog.id)).limit(8))
        .scalars()
        .all()
    )
    recent_audits = [
        {
            "id": a.id,
            "actor_name": a.actor_name,
            "action": a.action,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "entity_label": a.entity_label,
            "summary": a.summary,
            "created_at": a.created_at.isoformat() if a.created_at else "",
        }
        for a in audits
    ]

    # 收藏表
    fav_tables: List[TableListItem] = []
    if user_id is not None:
        fav_ids = list(
            db.execute(
                select(FavoriteAsset.entity_id).where(
                    FavoriteAsset.user_id == user_id,
                    FavoriteAsset.entity_type == "table",
                )
            )
            .scalars()
            .all()
        )
        if fav_ids:
            col_counts = dict(
                db.execute(
                    select(ColumnMeta.table_id, func.count()).group_by(ColumnMeta.table_id)
                ).all()
            )
            terms_map = get_terms_map_by_entities(db)
            fav_set = set(fav_ids)
            for t in t_rows:
                if t.id in fav_set:
                    fav_tables.append(
                        _build_table_list_item(
                            t,
                            db_map=db_map,
                            ds_map=ds_map,
                            col_counts=col_counts,
                            tags_by_table=tags_by_table,
                            terms_map=terms_map,
                            fav_table_ids=fav_set,
                        )
                    )

    return DashboardStatsRead(
        data_source_count=len(ds_rows),
        database_count=len(db_rows),
        table_count=len(t_rows),
        column_count=col_cnt,
        classification_count=cls_cnt,
        lineage_process_count=proc_cnt,
        glossary_term_count=term_cnt,
        tagged_table_count=tagged_tables,
        described_table_count=described_tables,
        source_type_distribution=src_dist,
        top_tags=top_tags,
        recent_audits=recent_audits,
        favorite_tables=fav_tables,
    )
