from __future__ import annotations

import re
from typing import List, Optional, Tuple

from app.schemas.ddl_import import DdlParsedTable, DdlParseResponse
from app.schemas.table_meta import ColumnCreate

_CREATE_RE = re.compile(
    r"CREATE\s+(?:EXTERNAL\s+)?(?:OR\s+REPLACE\s+)?(?:TEMP(?:ORARY)?\s+)?"
    r"(TABLE|VIEW)\s+(?:IF\s+NOT\s+EXISTS\s+)?"
    r"([`\"\[\]a-zA-Z0-9_.]+)",
    re.IGNORECASE,
)

_COMMENT_RE = re.compile(r"COMMENT\s*=?\s*'((?:[^']|'')*)'", re.IGNORECASE)
_ENGINE_RE = re.compile(r"(?:ENGINE|STORED\s+AS)\s*=?\s*([A-Za-z0-9_]+)", re.IGNORECASE)
_DEFAULT_RE = re.compile(
    r"DEFAULT\s+('(?:[^']|'')*'|\"[^\"]*\"|[A-Za-z0-9_.()+-]+)",
    re.IGNORECASE,
)


def _strip_quotes(name: str) -> str:
    return name.strip().strip("`\"[]")


def _split_top_level_commas(body: str) -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    in_single = False
    in_double = False
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
        elif not in_single and not in_double:
            if ch == "(":
                depth += 1
                buf.append(ch)
            elif ch == ")":
                depth = max(0, depth - 1)
                buf.append(ch)
            elif ch == "," and depth == 0:
                item = "".join(buf).strip()
                if item:
                    parts.append(item)
                buf = []
            else:
                buf.append(ch)
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _extract_balanced_parens(text: str, start_idx: int) -> Tuple[Optional[str], int]:
    idx = text.find("(", start_idx)
    if idx == -1:
        return None, start_idx
    depth = 0
    in_single = False
    in_double = False
    for i in range(idx, len(text)):
        ch = text[i]
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return text[idx + 1 : i], i + 1
    return None, start_idx


def _parse_single_statement(stmt: str) -> Optional[DdlParsedTable]:
    # 去掉单行注释
    cleaned_lines = []
    for line in stmt.splitlines():
        if line.strip().startswith("--"):
            continue
        cleaned_lines.append(line)
    cleaned = "\n".join(cleaned_lines).strip()
    if not cleaned:
        return None

    m = _CREATE_RE.search(cleaned)
    if not m:
        return None

    obj_kind = m.group(1).lower()
    is_external = bool(re.search(r"\bCREATE\s+EXTERNAL\s+TABLE\b", cleaned, re.IGNORECASE))
    raw_name = m.group(2)
    table_name = _strip_quotes(raw_name.split(".")[-1])
    table_type = "view" if obj_kind == "view" else ("external" if is_external else "table")

    body, tail_start = _extract_balanced_parens(cleaned, m.end())
    tail = cleaned[tail_start:] if body is not None else cleaned[m.end() :]

    table_comment: Optional[str] = None
    cm = _COMMENT_RE.search(tail)
    if cm:
        table_comment = cm.group(1).replace("''", "'")

    storage_format: Optional[str] = None
    em = _ENGINE_RE.search(tail)
    if em:
        storage_format = em.group(1)

    columns: List[ColumnCreate] = []
    pk_cols: set[str] = set()
    partition_cols: List[ColumnCreate] = []

    if body:
        entries = _split_top_level_commas(body)
        pos = 1
        for entry in entries:
            upper = entry.lstrip().upper()
            # 表级 PRIMARY KEY (a, b)
            pk_m = re.match(r"PRIMARY\s+KEY\s*\(([^)]+)\)", entry.lstrip(), re.IGNORECASE)
            if pk_m:
                for p in pk_m.group(1).split(","):
                    pk_cols.add(_strip_quotes(p).lower())
                continue
            if upper.startswith(
                (
                    "KEY ",
                    "INDEX ",
                    "UNIQUE ",
                    "CONSTRAINT ",
                    "FOREIGN KEY",
                    "FULLTEXT ",
                    "CHECK ",
                    "SPATIAL ",
                )
            ):
                continue

            # 列定义：<col_name> <data_type> [constraints...]
            col_m = re.match(
                r"^([`\"\[\]a-zA-Z0-9_]+)\s+([a-zA-Z][a-zA-Z0-9_]*(?:\s*\([^)]*\))?(?:\s+UNSIGNED)?)",
                entry.strip(),
                re.IGNORECASE,
            )
            if not col_m:
                continue
            cname = _strip_quotes(col_m.group(1))
            dtype = re.sub(r"\s+", " ", col_m.group(2).strip()).lower()
            rest = entry[col_m.end() :]
            is_pk = bool(re.search(r"\bPRIMARY\s+KEY\b", rest, re.IGNORECASE))
            is_nullable = not bool(re.search(r"\bNOT\s+NULL\b", rest, re.IGNORECASE))
            if is_pk:
                is_nullable = False
            col_comment: Optional[str] = None
            ccm = _COMMENT_RE.search(rest)
            if ccm:
                col_comment = ccm.group(1).replace("''", "'")
            default_val: Optional[str] = None
            dm = _DEFAULT_RE.search(rest)
            if dm:
                default_val = dm.group(1).strip("'\"")
            columns.append(
                ColumnCreate(
                    name=cname,
                    data_type=dtype,
                    comment=col_comment,
                    ordinal_position=pos,
                    is_primary_key=is_pk,
                    is_nullable=is_nullable,
                    is_partition_key=False,
                    default_value=default_val,
                )
            )
            pos += 1

    # Hive PARTITIONED BY (...)
    part_m = re.search(r"PARTITIONED\s+BY\s*", tail, re.IGNORECASE)
    if part_m:
        pbody, _ = _extract_balanced_parens(tail, part_m.end())
        if pbody:
            next_pos = len(columns) + 1
            for entry in _split_top_level_commas(pbody):
                col_m = re.match(
                    r"^([`\"\[\]a-zA-Z0-9_]+)\s+([a-zA-Z][a-zA-Z0-9_]*(?:\s*\([^)]*\))?)",
                    entry.strip(),
                )
                if not col_m:
                    continue
                ccm = _COMMENT_RE.search(entry[col_m.end() :])
                partition_cols.append(
                    ColumnCreate(
                        name=_strip_quotes(col_m.group(1)),
                        data_type=col_m.group(2).strip().lower(),
                        comment=ccm.group(1).replace("''", "'") if ccm else None,
                        ordinal_position=next_pos,
                        is_primary_key=False,
                        is_nullable=True,
                        is_partition_key=True,
                    )
                )
                next_pos += 1

    for col in columns:
        if col.name.lower() in pk_cols:
            col.is_primary_key = True
            col.is_nullable = False

    columns.extend(partition_cols)
    return DdlParsedTable(
        name=table_name,
        display_name=table_comment[:64] if table_comment else None,
        table_type=table_type,
        description=table_comment,
        storage_format=storage_format,
        raw_sql=cleaned,
        columns=columns,
    )


def parse_ddl_sql(sql_text: str) -> DdlParseResponse:
    tables: List[DdlParsedTable] = []
    warnings: List[str] = []
    statements = [s.strip() for s in sql_text.split(";") if s.strip()]
    for idx, stmt in enumerate(statements, start=1):
        parsed = _parse_single_statement(stmt)
        if parsed is None:
            if "create " in stmt.lower():
                warnings.append(f"第 {idx} 条语句未能识别为合法 CREATE TABLE/VIEW")
            continue
        if not parsed.columns and parsed.table_type != "view":
            warnings.append(f"表「{parsed.name}」未解析到字段定义，请检查括号语法")
        tables.append(parsed)
    if not tables and not warnings:
        warnings.append("未检测到 CREATE TABLE 或 CREATE VIEW 语句")
    return DdlParseResponse(tables=tables, warnings=warnings)
