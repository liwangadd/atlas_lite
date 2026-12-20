from __future__ import annotations

import csv
import io
import json
from typing import Any, Dict, List, Optional

from openpyxl import Workbook, load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.models.datasource import DatabaseMeta, DataSource
from app.models.table_meta import ColumnMeta, TableMeta
from app.schemas.ddl_import import BatchImportSummary, DdlImportCommitRequest, DdlParsedTable
from app.schemas.table_meta import ColumnCreate
from app.services.audit import record_audit


def _ensure_database(db: Session, database_id: int) -> DatabaseMeta:
    dm = db.get(DatabaseMeta, database_id)
    if dm is None or dm.is_deleted:
        raise NotFoundError("目标数据库不存在", code="DATABASE_NOT_FOUND")
    return dm


def commit_parsed_tables(
    db: Session,
    database_id: int,
    tables: List[DdlParsedTable],
    *,
    owner: Optional[str] = None,
    overwrite_existing: bool = False,
    action: str = "import_ddl",
) -> BatchImportSummary:
    dm = _ensure_database(db, database_id)
    created_tables = 0
    updated_tables = 0
    skipped_tables = 0
    created_columns = 0
    errors: List[str] = []

    for tbl in tables:
        name = tbl.name.strip()
        if not name:
            errors.append("跳过空表名记录")
            continue
        existing = db.execute(
            select(TableMeta).where(TableMeta.database_id == database_id, TableMeta.name == name)
        ).scalar_one_or_none()
        if existing is not None:
            if not overwrite_existing:
                skipped_tables += 1
                continue
            existing.display_name = tbl.display_name or existing.display_name
            existing.table_type = tbl.table_type or existing.table_type
            existing.description = tbl.description or existing.description
            existing.storage_format = tbl.storage_format or existing.storage_format
            if tbl.raw_sql:
                existing.ddl_sql = tbl.raw_sql
            if owner:
                existing.owner = owner
            existing.version += 1
            cur_cols = {
                c.name.lower(): c
                for c in db.execute(
                    select(ColumnMeta).where(ColumnMeta.table_id == existing.id)
                )
                .scalars()
                .all()
            }
            for idx, col in enumerate(tbl.columns, start=1):
                key = col.name.strip().lower()
                if key in cur_cols:
                    cur = cur_cols[key]
                    cur.data_type = col.data_type.strip()
                    cur.comment = col.comment or cur.comment
                    cur.description = col.description or cur.description
                    cur.remark = col.remark or cur.remark
                    cur.is_primary_key = col.is_primary_key
                    cur.is_nullable = col.is_nullable
                    cur.is_partition_key = col.is_partition_key
                else:
                    db.add(
                        ColumnMeta(
                            table_id=existing.id,
                            name=col.name.strip(),
                            data_type=col.data_type.strip(),
                            comment=col.comment,
                            description=col.description,
                            remark=col.remark,
                            ordinal_position=col.ordinal_position or idx,
                            is_primary_key=col.is_primary_key,
                            is_nullable=col.is_nullable,
                            is_partition_key=col.is_partition_key,
                            default_value=col.default_value,
                        )
                    )
                    created_columns += 1
            updated_tables += 1
        else:
            new_t = TableMeta(
                database_id=database_id,
                name=name,
                display_name=tbl.display_name,
                table_type=tbl.table_type or "table",
                owner=owner,
                description=tbl.description,
                storage_format=tbl.storage_format,
                ddl_sql=tbl.raw_sql or None,
            )
            db.add(new_t)
            db.flush()
            for idx, col in enumerate(tbl.columns, start=1):
                db.add(
                    ColumnMeta(
                        table_id=new_t.id,
                        name=col.name.strip(),
                        data_type=col.data_type.strip(),
                        comment=col.comment,
                        description=col.description,
                        remark=col.remark,
                        ordinal_position=col.ordinal_position or idx,
                        is_primary_key=col.is_primary_key,
                        is_nullable=col.is_nullable,
                        is_partition_key=col.is_partition_key,
                        default_value=col.default_value,
                    )
                )
                created_columns += 1
            created_tables += 1

    record_audit(
        db,
        action=action,
        entity_type="database",
        entity_id=dm.id,
        entity_label=dm.name,
        summary=(
            f"导入元数据至「{dm.name}」：新增 {created_tables} 表、"
            f"更新 {updated_tables} 表、跳过 {skipped_tables} 表、新增 {created_columns} 字段"
        ),
    )
    db.commit()
    return BatchImportSummary(
        created_tables=created_tables,
        updated_tables=updated_tables,
        skipped_tables=skipped_tables,
        created_columns=created_columns,
        errors=errors,
    )


def import_ddl_commit(db: Session, payload: DdlImportCommitRequest) -> BatchImportSummary:
    return commit_parsed_tables(
        db,
        payload.database_id,
        payload.tables,
        owner=payload.owner,
        overwrite_existing=payload.overwrite_existing,
        action="import_ddl",
    )


def import_from_file(
    db: Session,
    database_id: int,
    filename: str,
    content: bytes,
    *,
    owner: Optional[str] = None,
    overwrite_existing: bool = False,
) -> BatchImportSummary:
    lower = filename.lower()
    tables_map: Dict[str, DdlParsedTable] = {}

    if lower.endswith(".json"):
        try:
            raw = json.loads(content.decode("utf-8"))
        except Exception as exc:
            raise ValidationError(f"JSON 解析失败：{exc}", code="INVALID_JSON") from exc
        if not isinstance(raw, list):
            raise ValidationError("JSON 顶层必须是表数组", code="INVALID_JSON_FORMAT")
        parsed_tables = []
        for item in raw:
            cols = [ColumnCreate(**c) for c in item.get("columns", [])]
            parsed_tables.append(
                DdlParsedTable(
                    name=item["name"],
                    display_name=item.get("display_name"),
                    table_type=item.get("table_type", "table"),
                    description=item.get("description"),
                    storage_format=item.get("storage_format"),
                    columns=cols,
                )
            )
        return commit_parsed_tables(
            db,
            database_id,
            parsed_tables,
            owner=owner,
            overwrite_existing=overwrite_existing,
            action="import_batch",
        )

    rows: List[Dict[str, Any]] = []
    if lower.endswith(".csv"):
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        rows = [dict(r) for r in reader]
    elif lower.endswith(".xlsx"):
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.active
        header: List[str] = []
        for idx, row in enumerate(ws.iter_rows(values_only=True)):
            if idx == 0:
                header = [str(v or "").strip() for v in row]
                continue
            if not any(row):
                continue
            rows.append({header[i]: row[i] for i in range(len(header))})
    else:
        raise ValidationError("仅支持 .json / .csv / .xlsx 文件", code="UNSUPPORTED_FILE_TYPE")

    for r in rows:
        tname = str(r.get("table_name") or "").strip()
        cname = str(r.get("column_name") or "").strip()
        if not tname:
            continue
        if tname not in tables_map:
            tables_map[tname] = DdlParsedTable(
                name=tname,
                table_type=str(r.get("table_type") or "table").strip() or "table",
                description=str(r.get("table_description") or "").strip() or None,
                columns=[],
            )
        if cname:
            tables_map[tname].columns.append(
                ColumnCreate(
                    name=cname,
                    data_type=str(r.get("data_type") or "varchar(255)").strip(),
                    comment=str(r.get("column_comment") or "").strip() or None,
                    description=str(r.get("column_description") or "").strip() or None,
                    remark=str(r.get("column_remark") or "").strip() or None,
                    ordinal_position=len(tables_map[tname].columns) + 1,
                    is_primary_key=str(r.get("is_primary_key") or "").lower() in ("1", "true", "yes", "y"),
                    is_nullable=str(r.get("is_nullable") or "true").lower() not in ("0", "false", "no", "n"),
                )
            )

    return commit_parsed_tables(
        db,
        database_id,
        list(tables_map.values()),
        owner=owner,
        overwrite_existing=overwrite_existing,
        action="import_batch",
    )


def export_metadata(db: Session, fmt: str = "json", database_id: Optional[int] = None) -> tuple[bytes, str, str]:
    ds_map = {d.id: d.name for d in db.execute(select(DataSource)).scalars().all()}
    db_map = {d.id: d for d in db.execute(select(DatabaseMeta)).scalars().all()}
    stmt = select(TableMeta)
    if database_id is not None:
        stmt = stmt.where(TableMeta.database_id == database_id)
    tables = db.execute(stmt.order_by(TableMeta.database_id.asc(), TableMeta.name.asc())).scalars().all()
    cols_by_table: Dict[int, List[ColumnMeta]] = {}
    for c in (
        db.execute(select(ColumnMeta).order_by(ColumnMeta.ordinal_position.asc(), ColumnMeta.id.asc()))
        .scalars()
        .all()
    ):
        cols_by_table.setdefault(c.table_id, []).append(c)

    if fmt == "json":
        payload = []
        for t in tables:
            dm = db_map.get(t.database_id)
            payload.append(
                {
                    "data_source": ds_map.get(dm.data_source_id, "") if dm else "",
                    "database": dm.name if dm else "",
                    "name": t.name,
                    "display_name": t.display_name,
                    "table_type": t.table_type,
                    "owner": t.owner,
                    "description": t.description,
                    "storage_format": t.storage_format,
                    "columns": [
                        {
                            "name": c.name,
                            "data_type": c.data_type,
                            "comment": c.comment,
                            "description": c.description,
                            "remark": c.remark,
                            "is_primary_key": c.is_primary_key,
                            "is_nullable": c.is_nullable,
                            "is_partition_key": c.is_partition_key,
                        }
                        for c in cols_by_table.get(t.id, [])
                    ],
                }
            )
        return (
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
            "application/json",
            "atlas_metadata.json",
        )

    headers = [
        "data_source",
        "database",
        "table_name",
        "table_type",
        "table_description",
        "owner",
        "column_name",
        "data_type",
        "column_comment",
        "column_description",
        "column_remark",
        "is_primary_key",
        "is_nullable",
    ]
    flat_rows: List[List[Any]] = []
    for t in tables:
        dm = db_map.get(t.database_id)
        ds_name = ds_map.get(dm.data_source_id, "") if dm else ""
        db_name = dm.name if dm else ""
        tcols = cols_by_table.get(t.id, [])
        if not tcols:
            flat_rows.append([ds_name, db_name, t.name, t.table_type, t.description or "", t.owner or "", "", "", "", "", "", "", ""])
        for c in tcols:
            flat_rows.append(
                [
                    ds_name,
                    db_name,
                    t.name,
                    t.table_type,
                    t.description or "",
                    t.owner or "",
                    c.name,
                    c.data_type,
                    c.comment or "",
                    c.description or "",
                    c.remark or "",
                    "true" if c.is_primary_key else "false",
                    "true" if c.is_nullable else "false",
                ]
            )

    if fmt == "csv":
        sio = io.StringIO()
        writer = csv.writer(sio)
        writer.writerow(headers)
        writer.writerows(flat_rows)
        return sio.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", "atlas_metadata.csv"

    if fmt == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = "metadata"
        ws.append(headers)
        for row in flat_rows:
            ws.append(row)
        bio = io.BytesIO()
        wb.save(bio)
        return (
            bio.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "atlas_metadata.xlsx",
        )

    raise ValidationError("导出格式仅支持 json / csv / xlsx", code="UNSUPPORTED_EXPORT_FORMAT")
