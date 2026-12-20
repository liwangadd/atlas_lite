from __future__ import annotations

from typing import Dict, Iterable, NamedTuple, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.datasource import DatabaseMeta, DataSource
from app.models.table_meta import ColumnMeta, TableMeta


class AssetLookup(NamedTuple):
    """按实体 ID 定向回查的展示信息映射。

    只投影展示需要的列且全部带主键 `IN` 范围条件，避免万表场景全表加载
    `column_meta` / `table_meta` 等大表（含 `ddl_sql` 等大字段）。
    - ``columns``：字段 ID -> (所属表 ID, 字段名)
    - ``tables``：表 ID -> (表名, 所属库 ID)
    - ``databases``：库 ID -> (库名, 所属数据源 ID)
    - ``data_sources``：数据源 ID -> 数据源名
    """

    columns: Dict[int, Tuple[int, str]]
    tables: Dict[int, Tuple[str, int]]
    databases: Dict[int, Tuple[str, int]]
    data_sources: Dict[int, str]


def lookup_assets(
    db: Session,
    *,
    table_ids: Iterable[int] = (),
    column_ids: Iterable[int] = (),
) -> AssetLookup:
    """按表/字段 ID 集合定向回查字段、表、库、数据源展示信息（已软删实体不返回）。"""
    table_id_set = set(table_ids)
    column_id_set = set(column_ids)

    columns: Dict[int, Tuple[int, str]] = {}
    if column_id_set:
        for cid, tid, cname in db.execute(
            select(ColumnMeta.id, ColumnMeta.table_id, ColumnMeta.name).where(
                ColumnMeta.id.in_(column_id_set), ColumnMeta.is_deleted.is_(False)
            )
        ).all():
            columns[cid] = (tid, cname)
            table_id_set.add(tid)

    tables: Dict[int, Tuple[str, int]] = {}
    if table_id_set:
        for tid, tname, db_id in db.execute(
            select(TableMeta.id, TableMeta.name, TableMeta.database_id).where(
                TableMeta.id.in_(table_id_set), TableMeta.is_deleted.is_(False)
            )
        ).all():
            tables[tid] = (tname, db_id)

    database_ids = {db_id for _, db_id in tables.values()}
    databases: Dict[int, Tuple[str, int]] = {}
    if database_ids:
        for did, dname, ds_id in db.execute(
            select(DatabaseMeta.id, DatabaseMeta.name, DatabaseMeta.data_source_id).where(
                DatabaseMeta.id.in_(database_ids), DatabaseMeta.is_deleted.is_(False)
            )
        ).all():
            databases[did] = (dname, ds_id)

    data_source_ids = {ds_id for _, ds_id in databases.values()}
    data_sources: Dict[int, str] = {}
    if data_source_ids:
        for dsid, dsname in db.execute(
            select(DataSource.id, DataSource.name).where(
                DataSource.id.in_(data_source_ids), DataSource.is_deleted.is_(False)
            )
        ).all():
            data_sources[dsid] = dsname

    return AssetLookup(
        columns=columns,
        tables=tables,
        databases=databases,
        data_sources=data_sources,
    )
