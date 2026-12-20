"""基于磁盘的全局搜索倒排索引（独立 SQLite 文件，与主库无关）。

全局搜索原先要在全库 1 万张表 / 18 万字段上做 lower(col) LIKE + 词边界 REGEXP 全表扫描，
单次搜索的分支聚合约 1s。这里把「哪些行可能命中」下沉到磁盘倒排索引：

- 索引是独立的 SQLite 文件（stdlib sqlite3），主库是 SQLite 还是 MySQL 8 都能用；
- 索引只做「超集预筛」：`n:` 子串字段 bigram、`p:` 长文本 bigram、`w:` 长文本 ASCII 词，
  候选 ID 再交回主库 SQL，由原 LIKE / 词边界 REGEXP 精确判定，命中语义与原搜索完全一致；
- 写入路径：`rebuild_search_index` 全量重建（管理接口 / CLI）+ ORM 提交后的增量维护
  （Session 事件）；
- 索引缺失、损坏、同步冲突时回退原 SQL 搜索——只牺牲速度，不影响正确性。
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
import time
import zlib
from array import array
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Set, Tuple

from sqlalchemy import and_, event, func, literal, select, union_all
from sqlalchemy.orm import Session

from app.core.config import resolve_search_index_path, settings
from app.db.session import SessionLocal
from app.models.classification import Classification
from app.models.datasource import DatabaseMeta, DataSource
from app.models.glossary import GlossaryTerm
from app.models.lineage import LineageProcess
from app.models.table_meta import ColumnMeta, TableMeta
from app.schemas.search import SearchIndexRebuildResult, SearchIndexStatus

logger = logging.getLogger(__name__)

_ENTITY_ORDER = ("table", "column", "classification", "glossary_term", "process")
_TYPE_INDEX = {etype: index + 1 for index, etype in enumerate(_ENTITY_ORDER)}
# 文档键 = (实体类型序号 << 28) | 实体 ID，用 4 字节无符号整数存放倒排项
_KEY_SHIFT = 28
_KEY_MASK = (1 << _KEY_SHIFT) - 1
_SCHEMA_VERSION = 1

_TOKEN_PREFIX_SUB = "n:"
_TOKEN_PREFIX_PROSE = "p:"
_TOKEN_PREFIX_WORD = "w:"
_WORD_RE = re.compile(r"[a-z0-9_]+")

_FETCH_CHUNK = 5000
_UPSERT_CHUNK = 500
# 主库 id 水位落后超过该值时不再逐行增量补齐，改为后台全量重建（批量种子脚本等场景）
_MAX_INCREMENTAL_GAP = 5000

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS postings (
    token TEXT PRIMARY KEY,
    doc_ids BLOB NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS documents (
    doc_key INTEGER PRIMARY KEY,
    entity_type TEXT NOT NULL,
    sub_text BLOB NOT NULL,
    prose_text BLOB NOT NULL
);
"""


class _IndexBusy(Exception):
    """索引正被其它线程重建/同步，调用方退回原 SQL 搜索即可。"""


_state_lock = threading.RLock()
_write_lock = threading.Lock()
_state: Dict[str, Any] = {
    "degraded": False,
    "checked_at": 0.0,
    # 索引正忙（重建 / 其它线程同步）时挂起的一批变更，下次查询前重试
    "pending": set(),
}


# ── 键与文本工具 ────────────────────────────────────────────────


def _make_key(etype: str, entity_id: int) -> int:
    return (_TYPE_INDEX[etype] << _KEY_SHIFT) | (int(entity_id) & _KEY_MASK)


def _key_entity(key: int) -> Tuple[str, int]:
    return _ENTITY_ORDER[(key >> _KEY_SHIFT) - 1], key & _KEY_MASK


def _join_fields(fields: Sequence[Optional[str]]) -> str:
    return "\n".join(str(value).lower() for value in fields if value)


def _bigrams(text: str) -> Set[str]:
    return {text[index : index + 2] for index in range(len(text) - 1)} - {"\n"}


def _doc_tokens(sub_text: str, prose_text: str) -> Set[str]:
    tokens: Set[str] = {_TOKEN_PREFIX_SUB + pair for pair in _bigrams(sub_text)}
    tokens |= {_TOKEN_PREFIX_PROSE + pair for pair in _bigrams(prose_text)}
    tokens |= {_TOKEN_PREFIX_WORD + word for word in _WORD_RE.findall(prose_text)}
    return {token for token in tokens if "\n" not in token}


def _chunks(items: Sequence[Any], size: int) -> Iterator[Sequence[Any]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _encode_keys(keys: Set[int]) -> bytes:
    return array("I", sorted(keys)).tobytes()


def _decode_keys(blob: bytes) -> Set[int]:
    values = array("I")
    values.frombytes(blob)
    return set(values)


def _compress_text(text: str) -> bytes:
    return zlib.compress(text.encode("utf-8"), 4)


def _decompress_text(blob: bytes) -> str:
    return zlib.decompress(blob).decode("utf-8")


# ── 连接与元信息 ────────────────────────────────────────────────


def _connect_read(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=5.0)


def _connect_write(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(str(path), timeout=15.0)


def _read_meta(path: Path) -> Dict[str, str]:
    conn = _connect_read(path)
    try:
        rows = conn.execute("SELECT key, value FROM meta").fetchall()
    finally:
        conn.close()
    return {str(key): str(value) for key, value in rows}


def _schema_ok(path: Path) -> bool:
    try:
        return _read_meta(path).get("schema_version") == str(_SCHEMA_VERSION)
    except sqlite3.Error:
        return False


def _sig_max_id(meta: Dict[str, str], etype: str) -> int:
    try:
        return int(json.loads(meta.get(f"signature:{etype}", "{}")).get("max_id", 0))
    except (TypeError, ValueError):
        return 0


_ENTITY_MODELS: Dict[str, Any] = {
    "table": TableMeta,
    "column": ColumnMeta,
    "classification": Classification,
    "glossary_term": GlossaryTerm,
    "process": LineageProcess,
}


def _db_max_id(db: Session, etype: str) -> int:
    value = db.scalar(select(func.max(_ENTITY_MODELS[etype].__table__.c.id)))
    return int(value or 0)


def _db_max_ids(db: Session) -> Dict[str, int]:
    """一次 UNION ALL 取五张表的 id 水位，避免水位校验时跑 5 条 SQL。"""
    parts = [
        select(
            literal(etype).label("entity_type"),
            func.coalesce(func.max(_ENTITY_MODELS[etype].__table__.c.id), 0).label("max_id"),
        )
        for etype in _ENTITY_ORDER
    ]
    rows = db.execute(union_all(*parts)).all()
    return {str(etype): int(max_id or 0) for etype, max_id in rows}


# ── 从主库读取建索引字段 ────────────────────────────────────────


def _run_id_query(
    db: Session,
    stmt: Any,
    id_col: Any,
    *,
    ids: Optional[Sequence[int]],
    after_id: int,
    limit: Optional[int],
) -> List[Any]:
    if ids is not None:
        if not ids:
            return []
        stmt = stmt.where(id_col.in_(list(ids)))
    else:
        stmt = stmt.where(id_col > after_id).order_by(id_col)
        if limit is not None:
            stmt = stmt.limit(limit)
    return list(db.execute(stmt).all())


def _fetch_rows(
    db: Session,
    etype: str,
    *,
    ids: Optional[Sequence[int]] = None,
    after_id: int = 0,
    limit: Optional[int] = None,
) -> List[Tuple[int, bool, List[Any], List[Any]]]:
    """读取某实体类型的可搜索字段：[(entity_id, alive, 子串字段, 长文本字段)]。

    字段集合与 `services/search/_service.py` 各分支的关键词条件一一对应：
    子串字段走 `n:` bigram，长文本字段（仅字段实体）走 `p:` bigram + `w:` ASCII 词。
    """
    if etype == "table":
        t = TableMeta.__table__
        dm = DatabaseMeta.__table__
        ds = DataSource.__table__
        stmt = select(
            t.c.id,
            t.c.is_deleted,
            t.c.name,
            t.c.display_name,
            t.c.description,
            t.c.owner,
            dm.c.name,
            ds.c.name,
        ).select_from(
            t.outerjoin(dm, and_(t.c.database_id == dm.c.id, dm.c.is_deleted.is_(False))).outerjoin(
                ds, and_(dm.c.data_source_id == ds.c.id, ds.c.is_deleted.is_(False))
            )
        )
        rows = _run_id_query(db, stmt, t.c.id, ids=ids, after_id=after_id, limit=limit)
        return [(int(r[0]), not bool(r[1]), [r[2], r[3], r[4], r[5], r[6], r[7]], []) for r in rows]

    if etype == "column":
        c = ColumnMeta.__table__
        t = TableMeta.__table__
        stmt = select(
            c.c.id,
            c.c.is_deleted,
            t.c.is_deleted,
            c.c.name,
            c.c.data_type,
            c.c.comment,
            c.c.description,
            c.c.remark,
        ).select_from(c.join(t, c.c.table_id == t.c.id))
        rows = _run_id_query(db, stmt, c.c.id, ids=ids, after_id=after_id, limit=limit)
        return [
            (
                int(r[0]),
                (not bool(r[1])) and (not bool(r[2])),
                [r[3], r[4]],
                [r[5], r[6], r[7]],
            )
            for r in rows
        ]

    if etype == "classification":
        cls = Classification.__table__
        stmt = select(cls.c.id, cls.c.is_deleted, cls.c.name, cls.c.description)
        rows = _run_id_query(db, stmt, cls.c.id, ids=ids, after_id=after_id, limit=limit)
        return [(int(r[0]), not bool(r[1]), [r[2], r[3]], []) for r in rows]

    if etype == "glossary_term":
        term = GlossaryTerm.__table__
        stmt = select(
            term.c.id,
            term.c.is_deleted,
            term.c.name,
            term.c.abbreviation,
            term.c.short_description,
            term.c.long_description,
        )
        rows = _run_id_query(db, stmt, term.c.id, ids=ids, after_id=after_id, limit=limit)
        return [(int(r[0]), not bool(r[1]), [r[2], r[3], r[4], r[5]], []) for r in rows]

    proc = LineageProcess.__table__
    stmt = select(
        proc.c.id,
        proc.c.is_deleted,
        proc.c.name,
        proc.c.description,
        proc.c.owner,
        proc.c.process_type,
    )
    rows = _run_id_query(db, stmt, proc.c.id, ids=ids, after_id=after_id, limit=limit)
    return [(int(r[0]), not bool(r[1]), [r[2], r[3], r[4], r[5]], []) for r in rows]


# ── 倒排写入 ────────────────────────────────────────────────────


def _upsert_documents(conn: sqlite3.Connection, docs: Sequence[Tuple[int, str, str, bool]]) -> None:
    """批量增删改一批文档的倒排与文档表。docs: (doc_key, sub_text, prose_text, alive)。"""
    if not docs:
        return
    keys = [doc[0] for doc in docs]
    old_tokens: Dict[int, Set[str]] = {}
    for chunk in _chunks(keys, _UPSERT_CHUNK):
        literal = ",".join(str(int(key)) for key in chunk)
        rows = conn.execute(
            f"SELECT doc_key, sub_text, prose_text FROM documents WHERE doc_key IN ({literal})"
        ).fetchall()
        for doc_key, sub_blob, prose_blob in rows:
            old_tokens[int(doc_key)] = _doc_tokens(
                _decompress_text(sub_blob), _decompress_text(prose_blob)
            )

    new_tokens: Dict[int, Set[str]] = {}
    for doc_key, sub_text, prose_text, alive in docs:
        if alive:
            new_tokens[doc_key] = _doc_tokens(sub_text, prose_text)

    affected: Set[str] = set()
    for tokens in old_tokens.values():
        affected |= tokens
    for tokens in new_tokens.values():
        affected |= tokens

    posting_map: Dict[str, Set[int]] = {}
    for chunk in _chunks(sorted(affected), _UPSERT_CHUNK):
        placeholders = ",".join("?" for _ in chunk)
        rows = conn.execute(
            f"SELECT token, doc_ids FROM postings WHERE token IN ({placeholders})", list(chunk)
        ).fetchall()
        for token, blob in rows:
            posting_map[str(token)] = _decode_keys(zlib.decompress(blob))

    for doc_key, tokens in old_tokens.items():
        for token in tokens:
            posting = posting_map.get(token)
            if posting is not None:
                posting.discard(doc_key)
    for doc_key, tokens in new_tokens.items():
        for token in tokens:
            posting = posting_map.get(token)
            if posting is None:
                posting = posting_map[token] = set()
            posting.add(doc_key)

    to_write = [
        (token, zlib.compress(_encode_keys(posting), 4))
        for token, posting in posting_map.items()
        if posting
    ]
    to_delete = [(token,) for token, posting in posting_map.items() if not posting]
    conn.executemany("INSERT OR REPLACE INTO postings(token, doc_ids) VALUES (?, ?)", to_write)
    conn.executemany("DELETE FROM postings WHERE token = ?", to_delete)
    conn.executemany("DELETE FROM documents WHERE doc_key = ?", [(key,) for key in keys])
    conn.executemany(
        "INSERT INTO documents(doc_key, entity_type, sub_text, prose_text) VALUES (?, ?, ?, ?)",
        [
            (doc_key, _key_entity(doc_key)[0], _compress_text(sub), _compress_text(prose))
            for doc_key, sub, prose, alive in docs
            if alive
        ],
    )


def _write_signature(conn: sqlite3.Connection, etype: str, max_id: int) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
        (f"signature:{etype}", json.dumps({"max_id": int(max_id)})),
    )


# ── 全量重建 / 增量同步 ─────────────────────────────────────────


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rebuild_search_index(db: Optional[Session] = None) -> SearchIndexRebuildResult:
    """全量重建磁盘倒排索引：写临时文件后原子替换，读侧不会看到半成品。"""
    started = time.perf_counter()
    path = resolve_search_index_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    own_session = db is None
    session = db if db is not None else SessionLocal()
    postings: Dict[str, array] = {}
    entity_counts: Dict[str, int] = {}
    signatures: Dict[str, int] = {}
    try:
        with _write_lock:
            conn = sqlite3.connect(str(tmp_path), timeout=30.0)
            try:
                conn.execute("PRAGMA journal_mode=OFF")
                conn.execute("PRAGMA synchronous=OFF")
                conn.executescript(_SCHEMA_SQL)
                for etype in _ENTITY_ORDER:
                    last_id = 0
                    count = 0
                    while True:
                        rows = _fetch_rows(session, etype, after_id=last_id, limit=_FETCH_CHUNK)
                        if not rows:
                            break
                        doc_rows: List[Tuple[int, str, bytes, bytes]] = []
                        for entity_id, alive, sub_fields, prose_fields in rows:
                            last_id = entity_id
                            if not alive:
                                continue
                            sub_text = _join_fields(sub_fields)
                            prose_text = _join_fields(prose_fields)
                            doc_key = _make_key(etype, entity_id)
                            for token in _doc_tokens(sub_text, prose_text):
                                bucket = postings.get(token)
                                if bucket is None:
                                    bucket = postings[token] = array("I")
                                bucket.append(doc_key)
                            doc_rows.append(
                                (
                                    doc_key,
                                    etype,
                                    _compress_text(sub_text),
                                    _compress_text(prose_text),
                                )
                            )
                            count += 1
                        conn.executemany(
                            "INSERT INTO documents(doc_key, entity_type, sub_text, prose_text) "
                            "VALUES (?, ?, ?, ?)",
                            doc_rows,
                        )
                        if len(rows) < _FETCH_CHUNK:
                            break
                    entity_counts[etype] = count
                    signatures[etype] = _db_max_id(session, etype)

                conn.executemany(
                    "INSERT INTO postings(token, doc_ids) VALUES (?, ?)",
                    (
                        (token, zlib.compress(bucket.tobytes(), 4))
                        for token, bucket in postings.items()
                    ),
                )
                meta_rows = [
                    ("schema_version", str(_SCHEMA_VERSION)),
                    ("indexed_at", _now_iso()),
                ]
                meta_rows.extend(
                    (f"signature:{etype}", json.dumps({"max_id": signatures[etype]}))
                    for etype in _ENTITY_ORDER
                )
                conn.executemany("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", meta_rows)
                conn.commit()
            finally:
                conn.close()
            os.replace(tmp_path, path)
    finally:
        if own_session:
            session.close()

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    with _state_lock:
        _state["degraded"] = False
        _state["pending"] = set()
        _state["checked_at"] = time.monotonic()
    return SearchIndexRebuildResult(
        doc_count=sum(entity_counts.values()),
        token_count=len(postings),
        entity_counts=entity_counts,
        size_bytes=path.stat().st_size if path.is_file() else 0,
        duration_ms=elapsed_ms,
        indexed_at=_now_iso(),
    )


def _incremental_sync(db: Session, path: Path, types: Sequence[str]) -> None:
    """把主库中 id 超过索引水位的新增行补进索引（兜底冷启动/外部写入）。"""
    if not _write_lock.acquire(timeout=3.0):
        raise _IndexBusy()
    try:
        if not _schema_ok(path):
            return
        meta = _read_meta(path)
        conn = _connect_write(path)
        conn.isolation_level = None
        try:
            conn.execute("BEGIN IMMEDIATE")
            for etype in types:
                after_id = _sig_max_id(meta, etype)
                while True:
                    rows = _fetch_rows(db, etype, after_id=after_id, limit=_FETCH_CHUNK)
                    if not rows:
                        break
                    docs = [
                        (
                            _make_key(etype, entity_id),
                            _join_fields(sub_fields),
                            _join_fields(prose_fields),
                            alive,
                        )
                        for entity_id, alive, sub_fields, prose_fields in rows
                    ]
                    _upsert_documents(conn, docs)
                    after_id = rows[-1][0]
                    if len(rows) < _FETCH_CHUNK:
                        break
                _write_signature(conn, etype, _db_max_id(db, etype))
            conn.execute("COMMIT")
        finally:
            conn.close()
    finally:
        _write_lock.release()


def _stale_detail(db: Session, path: Path) -> Tuple[List[str], int]:
    """返回 (水位落后的实体类型, 水位差值)：差值大时走全量重建，小时增量补齐一次即可。"""
    meta = _read_meta(path)
    current = _db_max_ids(db)
    stale = [etype for etype in _ENTITY_ORDER if current.get(etype, 0) > _sig_max_id(meta, etype)]
    gap = sum(max(0, current.get(etype, 0) - _sig_max_id(meta, etype)) for etype in _ENTITY_ORDER)
    return stale, gap


def _stale_types(db: Session, path: Path) -> List[str]:
    return _stale_detail(db, path)[0]


_rebuild_thread: Optional[threading.Thread] = None


def _schedule_rebuild() -> None:
    """后台全量重建（同一进程内只跑一个），期间搜索回退原 SQL 查询。"""
    global _rebuild_thread
    if _rebuild_thread is not None and _rebuild_thread.is_alive():
        return
    _rebuild_thread = threading.Thread(
        target=_rebuild_worker, name="atlas-search-index-rebuild", daemon=True
    )
    _rebuild_thread.start()


def _rebuild_worker() -> None:
    try:
        with SessionLocal() as db:
            rebuild_search_index(db)
    except Exception:
        logger.warning("搜索索引后台重建失败，搜索继续回退原 SQL 查询", exc_info=True)


def _ensure_ready(db: Session) -> bool:
    """索引可用时返回 True；否则返回 False（调用方回退原 SQL 搜索）。

    常规写入靠 Session 事件增量维护；这里按 `check_ttl_seconds` 做一次水位校验，
    兜住绕过 ORM 的写入（种子脚本、手工 SQL、其它进程），校验失败按原 SQL 搜索。
    """
    if not settings.search_index.enabled:
        return False
    path = resolve_search_index_path()
    if not path.is_file():
        return False
    ttl = float(settings.search_index.check_ttl_seconds)
    now = time.monotonic()
    with _state_lock:
        if _state["degraded"]:
            return False
        pending = set(_state["pending"])
        checked_at = float(_state["checked_at"])
    if pending:
        # 上次提交时索引正忙（例如正在全量重建），这里补写；写完前不信任索引
        try:
            _apply_delta(pending)
        except _IndexBusy:
            return False
        except Exception:
            logger.warning("搜索索引补偿写入失败，后续查询回退原 SQL 搜索", exc_info=True)
            with _state_lock:
                _state["degraded"] = True
            return False
        with _state_lock:
            _state["pending"] -= pending
            _state["checked_at"] = time.monotonic()
        return True
    if now - checked_at < ttl:
        return True
    try:
        if not _schema_ok(path):
            return False
        stale, gap = _stale_detail(db, path)
        if stale and gap > _MAX_INCREMENTAL_GAP:
            # 落后的行数太多（批量种子脚本等）：后台全量重建，本次请求先走原 SQL 搜索
            _schedule_rebuild()
            return False
        if stale:
            _incremental_sync(db, path, stale)
    except _IndexBusy:
        return False
    except Exception:
        logger.warning("搜索索引水位校验失败，后续查询回退原 SQL 搜索", exc_info=True)
        with _state_lock:
            _state["degraded"] = True
        return False
    with _state_lock:
        _state["checked_at"] = time.monotonic()
    return True


# ── 候选集查询 ──────────────────────────────────────────────────


def _read_posting(conn: sqlite3.Connection, token: str) -> Optional[Set[int]]:
    row = conn.execute("SELECT doc_ids FROM postings WHERE token = ?", (token,)).fetchone()
    if row is None:
        return None
    return _decode_keys(zlib.decompress(row[0]))


def _intersect_postings(conn: sqlite3.Connection, tokens: Sequence[str]) -> Set[int]:
    result: Optional[Set[int]] = None
    for token in tokens:
        keys = _read_posting(conn, token)
        if keys is None:
            return set()
        result = keys if result is None else (result & keys)
        if not result:
            return set()
    return result if result is not None else set()


def _uses_word_boundary(kw: str) -> bool:
    """与 `_prose_contains` 一致的判定：ASCII 且含字母数字的长文本关键词按词边界匹配。"""
    return kw.isascii() and any(ch.isalnum() for ch in kw)


def _query_candidate_keys(conn: sqlite3.Connection, keyword: str) -> Set[int]:
    """按关键词取候选 doc_key 集合（超集）。"""
    kw = keyword.lower()
    sub_tokens = [_TOKEN_PREFIX_SUB + kw[index : index + 2] for index in range(len(kw) - 1)]
    keys = _intersect_postings(conn, sub_tokens)
    if _uses_word_boundary(kw) and _WORD_RE.fullmatch(kw):
        # 纯 ASCII 词（字母/数字/下划线）在长文本里按词边界匹配，索引里按整词存储
        word_keys = _read_posting(conn, _TOKEN_PREFIX_WORD + kw)
        if word_keys:
            keys |= word_keys
    else:
        # 中文等非 ASCII 词、以及含连字符等非词字符的 ASCII 词：长文本按子串命中
        prose_tokens = [_TOKEN_PREFIX_PROSE + kw[index : index + 2] for index in range(len(kw) - 1)]
        keys |= _intersect_postings(conn, prose_tokens)
    return keys


def lookup_candidates(db: Session, keyword: str) -> Optional[Dict[str, List[int]]]:
    """各实体类型的候选 ID 列表；索引不可用时返回 None（调用方按原方式全表搜索）。"""
    kw = (keyword or "").strip().lower()
    if len(kw) < 2 or "\n" in kw:
        # 单字符没有 bigram；含换行的关键词会跨越字段拼接边界，交给原 SQL 搜索最稳
        return None
    if not _ensure_ready(db):
        return None
    path = resolve_search_index_path()
    try:
        conn = _connect_read(path)
    except sqlite3.Error:
        return None
    try:
        keys = _query_candidate_keys(conn, kw)
    except sqlite3.Error:
        logger.warning("搜索索引查询失败，回退原 SQL 搜索", exc_info=True)
        return None
    finally:
        conn.close()
    buckets: Dict[str, List[int]] = {etype: [] for etype in _ENTITY_ORDER}
    for key in keys:
        etype, entity_id = _key_entity(key)
        buckets[etype].append(entity_id)
    for bucket in buckets.values():
        bucket.sort()
    return buckets


# ── 状态查询 ────────────────────────────────────────────────────


def get_search_index_status(db: Session) -> SearchIndexStatus:
    """索引状态：是否可用、规模、水位是否落后于主库。"""
    enabled = bool(settings.search_index.enabled)
    path = resolve_search_index_path()
    if not path.is_file():
        return SearchIndexStatus(enabled=enabled, available=False)
    try:
        meta = _read_meta(path)
        if meta.get("schema_version") != str(_SCHEMA_VERSION):
            return SearchIndexStatus(enabled=enabled, available=False)
        conn = _connect_read(path)
        try:
            rows = conn.execute(
                "SELECT entity_type, COUNT(*) FROM documents GROUP BY entity_type"
            ).fetchall()
            token_count = int(conn.execute("SELECT COUNT(*) FROM postings").fetchone()[0])
        finally:
            conn.close()
    except sqlite3.Error:
        return SearchIndexStatus(enabled=enabled, available=False)
    entity_counts = {str(etype): int(count) for etype, count in rows}
    current = _db_max_ids(db)
    stale_types = [
        etype for etype in _ENTITY_ORDER if current.get(etype, 0) > _sig_max_id(meta, etype)
    ]
    return SearchIndexStatus(
        enabled=enabled,
        available=True,
        schema_version=_SCHEMA_VERSION,
        doc_count=sum(entity_counts.values()),
        token_count=token_count,
        size_bytes=path.stat().st_size,
        indexed_at=meta.get("indexed_at"),
        entity_counts=entity_counts,
        stale=bool(stale_types),
        stale_types=stale_types,
    )


# ── 启动预热 ────────────────────────────────────────────────────


def _index_doc_counts(path: Path) -> Optional[Dict[str, int]]:
    try:
        conn = _connect_read(path)
        try:
            rows = conn.execute(
                "SELECT entity_type, COUNT(*) FROM documents GROUP BY entity_type"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    return {str(etype): int(count) for etype, count in rows}


def _main_doc_counts(db: Session) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for etype in _ENTITY_ORDER:
        table = _ENTITY_MODELS[etype].__table__
        value = db.scalar(
            select(func.count()).select_from(table).where(table.c.is_deleted.is_(False))
        )
        counts[etype] = int(value or 0)
    return counts


def _warmup_worker() -> None:
    """启动预热：缺索引/损坏/文档数不符就全量重建，仅水位落后就增量补齐。"""
    try:
        with SessionLocal() as db:
            path = resolve_search_index_path()
            if not path.is_file() or not _schema_ok(path):
                rebuild_search_index(db)
                return
            if _index_doc_counts(path) != _main_doc_counts(db):
                # 索引与主库文档数对不上（例如离线种子脚本改过数据）：直接全量重建
                rebuild_search_index(db)
                return
            stale = _stale_types(db, path)
            if stale:
                _incremental_sync(db, path, stale)
            with _state_lock:
                _state["checked_at"] = time.monotonic()
    except Exception:
        logger.warning("搜索索引启动预热失败，搜索将回退原 SQL 查询", exc_info=True)


def warmup_search_index() -> None:
    """服务启动时在后台线程预热索引（缺索引就重建，水位落后就增量补齐）。"""
    if not settings.search_index.enabled or not settings.search_index.warmup_on_startup:
        return
    thread = threading.Thread(target=_warmup_worker, name="atlas-search-index-warmup", daemon=True)
    thread.start()


# ── 写入侧增量维护（Session 事件）────────────────────────────────

_INDEXED_MODELS: Dict[type, str] = {
    TableMeta: "table",
    ColumnMeta: "column",
    Classification: "classification",
    GlossaryTerm: "glossary_term",
    LineageProcess: "process",
}
# 表的关键词条件里含所属库名 / 数据源名：改名时要连带重算其下所有表的索引文档
_CASCADE_MODELS: Dict[type, str] = {
    DatabaseMeta: "database",
    DataSource: "data_source",
}

_PENDING_FLUSH_KEY = "atlas_search_index_pending_flush"
_PENDING_COMMIT_KEY = "atlas_search_index_pending_commit"


@event.listens_for(Session, "before_flush")
def _collect_changed(session: Session, flush_context: Any, instances: Any) -> None:
    pending: Optional[List[Tuple[str, Any]]] = session.info.get(_PENDING_FLUSH_KEY)
    for obj in list(session.new) + list(session.dirty) + list(session.deleted):
        marker = _INDEXED_MODELS.get(type(obj)) or _CASCADE_MODELS.get(type(obj))
        if marker is None:
            continue
        if pending is None:
            pending = []
            session.info[_PENDING_FLUSH_KEY] = pending
        pending.append((marker, obj))


@event.listens_for(Session, "after_flush_postexec")
def _resolve_changed(session: Session, flush_context: Any) -> None:
    pending = session.info.pop(_PENDING_FLUSH_KEY, None)
    if not pending:
        return
    resolved: Set[Tuple[str, int]] = session.info.setdefault(_PENDING_COMMIT_KEY, set())
    for marker, obj in pending:
        entity_id = getattr(obj, "id", None)
        if entity_id is not None:
            resolved.add((marker, int(entity_id)))


@event.listens_for(Session, "after_rollback")
def _drop_pending(session: Session) -> None:
    session.info.pop(_PENDING_FLUSH_KEY, None)
    session.info.pop(_PENDING_COMMIT_KEY, None)


@event.listens_for(Session, "after_commit")
def _apply_after_commit(session: Session) -> None:
    resolved: Optional[Set[Tuple[str, int]]] = session.info.pop(_PENDING_COMMIT_KEY, None)
    if not resolved:
        return
    try:
        _apply_delta(resolved)
    except _IndexBusy:
        # 重建/同步占用写入锁时先挂起，下次查询前 `_ensure_ready` 会补写
        with _state_lock:
            _state["pending"] |= resolved
    except Exception:
        logger.warning("搜索索引增量更新失败，后续查询回退原 SQL 搜索", exc_info=True)
        with _state_lock:
            _state["degraded"] = True


def _expand_cascade(db: Session, markers: Set[Tuple[str, int]]) -> Set[Tuple[str, int]]:
    """把库/数据源改名展开为其下所有表的索引更新。"""
    table_ids: Set[int] = set()
    for marker, entity_id in markers:
        if marker == "database":
            db_ids = [entity_id]
        elif marker == "data_source":
            db_ids = [
                int(row)
                for row in db.scalars(
                    select(DatabaseMeta.__table__.c.id).where(
                        DatabaseMeta.__table__.c.data_source_id == entity_id
                    )
                ).all()
            ]
        else:
            continue
        for chunk in _chunks(db_ids, _UPSERT_CHUNK):
            table_ids.update(
                int(row)
                for row in db.scalars(
                    select(TableMeta.__table__.c.id).where(
                        TableMeta.__table__.c.database_id.in_(list(chunk))
                    )
                ).all()
            )
    return {("table", table_id) for table_id in table_ids}


def _apply_delta(keys: Set[Tuple[str, int]]) -> None:
    """把一批已提交的实体变更写进索引：重算这些文档的倒排（删除也在其中）。"""
    if not settings.search_index.enabled or not keys:
        return
    path = resolve_search_index_path()
    if not path.is_file():
        return
    if not _write_lock.acquire(timeout=2.0):
        raise _IndexBusy()
    try:
        if not _schema_ok(path):
            return
        by_type: Dict[str, Set[int]] = {}
        for marker, entity_id in keys:
            if marker in _INDEXED_MODELS.values():
                by_type.setdefault(marker, set()).add(entity_id)
        db = SessionLocal()
        try:
            cascade_markers = {
                (marker, eid) for marker, eid in keys if marker in _CASCADE_MODELS.values()
            }
            for etype, entity_id in _expand_cascade(db, cascade_markers):
                by_type.setdefault(etype, set()).add(entity_id)
            docs: List[Tuple[int, str, str, bool]] = []
            for etype, id_set in by_type.items():
                found: Set[int] = set()
                for chunk in _chunks(sorted(id_set), _UPSERT_CHUNK):
                    rows = _fetch_rows(db, etype, ids=chunk)
                    for entity_id, alive, sub_fields, prose_fields in rows:
                        found.add(entity_id)
                        docs.append(
                            (
                                _make_key(etype, entity_id),
                                _join_fields(sub_fields),
                                _join_fields(prose_fields),
                                alive,
                            )
                        )
                # 主库已经查不到的行（物理删除）同样要从索引里移除
                for entity_id in id_set - found:
                    docs.append((_make_key(etype, entity_id), "", "", False))
            conn = _connect_write(path)
            conn.isolation_level = None
            try:
                # IMMEDIATE 先拿写锁：跨进程并发增量写入时读到的倒排一定是最新的
                conn.execute("BEGIN IMMEDIATE")
                _upsert_documents(conn, docs)
                for etype in by_type:
                    _write_signature(conn, etype, _db_max_id(db, etype))
                conn.execute("COMMIT")
            finally:
                conn.close()
        finally:
            db.close()
    finally:
        _write_lock.release()
    with _state_lock:
        _state["checked_at"] = time.monotonic()
