from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional

from sqlalchemy import and_, false, func, literal_column, or_, select
from sqlalchemy.orm import Session

from app.models.classification import Classification
from app.models.datasource import DatabaseMeta, DataSource
from app.models.glossary import GlossaryCategory, GlossaryTerm
from app.models.lineage import LineageEdge, LineageProcess
from app.models.table_meta import ColumnMeta, TableMeta
from app.schemas.search import FacetBucket, QuickSearchItem, SearchResponse, SearchResultItem
from app.services.classification import (
    build_propagation_snapshot,
    candidate_tagged_table_ids,
    get_effective_tags_for_table,
)
from app.services.search._index import lookup_candidates

_ENTITY_ORDER = ("table", "column", "classification", "glossary_term", "process")

# 候选集过大时不做 IN 下推：此时命中面已接近全表，全表扫描反而更省。
# 阈值取 60000：18 万字段实测 6 万候选约 1.2 倍收益，9 万候选已低于 1 倍（IN 列表开销追上扫描）
_MAX_INDEX_CANDIDATES = 60000
# 候选 ID 超过该数量时改写为字面量 IN 列表：SQLite 老版本绑定参数上限 999，
# MySQL 大 IN 列表用字面量也比上万绑定参数快（实测 0.42s → 0.21s）
_INLINE_IN_THRESHOLD = 900


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _ci_contains(column: Any, kw: str) -> Any:
    """大小写不敏感子串匹配，SQLite / MySQL 通用（lower(col) LIKE %kw%）。"""
    pattern = "%" + _escape_like(kw) + "%"
    return func.lower(column).like(pattern, escape="\\")


def _prose_contains(column: Any, kw: str) -> Any:
    """字段注释/说明/备注等长文本匹配：ASCII 词按词边界（不命中 order_status / dwd_order_detail），
    中文等非 ASCII 关键词按子串匹配。SQLite 走连接上注册的 regexp 函数，MySQL 8 原生 REGEXP。

    ASCII 词先用 `lower(col) LIKE %kw%` 做超集预筛再走 REGEXP 精筛：LIKE 命中是词边界命中的
    必要条件，因此语义等价，但把逐行回调的 Python 正则 UDF 调用量从 18 万行降到 0 行
    （万表场景 5 条查询 × 3 个长文本字段约 227 万次 re.search，占整条搜索耗时 80%）。
    """
    if kw.isascii() and any(ch.isalnum() for ch in kw):
        pattern = r"(?<![a-z0-9_])" + re.escape(kw) + r"(?![a-z0-9_])"
        return and_(
            _ci_contains(column, kw),
            func.lower(column).regexp_match(pattern),
        )
    return _ci_contains(column, kw)


def _id_in(id_column: Any, ids: List[int]) -> Any:
    """候选 ID 的 IN 条件；ID 多时改写字面量列表（ID 取自索引整数，无注入风险）。"""
    if len(ids) > _INLINE_IN_THRESHOLD:
        literal_list = ",".join(str(int(i)) for i in ids)
        return id_column.op("IN")(literal_column(f"({literal_list})"))
    return id_column.in_(ids)


def _restrict_by_candidates(
    condition: Any, id_column: Any, candidate_ids: Optional[List[int]]
) -> Any:
    """用磁盘索引给出的候选 ID 收窄关键词条件：候选集是超集，最终仍由 SQL 条件精确判定。"""
    if candidate_ids is None:
        return condition
    if not candidate_ids:
        return false()
    return and_(condition, _id_in(id_column, candidate_ids))


@dataclass
class _Branch:
    """单个实体类型的分支查询定义：FROM/JOIN、基础软删条件、关键词条件与结果筛选条件。"""

    entity_type: str
    from_clause: Any
    base_conditions: List[Any]
    kw_conditions: List[Any]
    filter_conditions: List[Any]
    filter_applicable: bool
    select_columns: List[Any]
    order_column: Any
    id_column: Any
    source_type_column: Optional[Any] = None
    owner_column: Optional[Any] = None
    table_id_column: Optional[Any] = None


def _row_to_item(
    entity_type: str,
    row: Mapping[str, Any],
    active_tags: Dict[int, List[Any]],
) -> SearchResultItem:
    if entity_type == "table":
        ds_name = row["ds_name"]
        db_name = row["db_name"]
        if ds_name and db_name:
            subtitle = f"{ds_name} / {db_name}"
        elif db_name:
            subtitle = db_name
        else:
            subtitle = ""
        entity_id = int(row["id"])
        return SearchResultItem(
            entity_type="table",
            entity_id=entity_id,
            title=row["name"],
            subtitle=subtitle,
            display_name=row["display_name"],
            description=row["description"],
            table_id=entity_id,
            data_source_name=ds_name,
            database_name=db_name,
            source_type=row["source_type"],
            table_type=row["table_type"],
            owner=row["owner"],
            tags=[
                {"name": tg.classification_name, "color": tg.color, "source": tg.source}
                for tg in active_tags.get(entity_id, [])
            ],
        )
    if entity_type == "column":
        ds_name = row["ds_name"]
        db_name = row["db_name"]
        return SearchResultItem(
            entity_type="column",
            entity_id=int(row["id"]),
            title=f"{row['table_name']}.{row['name']}",
            subtitle=f"{ds_name or ''} / {db_name or ''} · {row['data_type']}",
            display_name=row["comment"],
            description=row["description"] or row["remark"],
            table_id=int(row["table_id"]),
            data_source_name=ds_name,
            database_name=db_name,
            source_type=row["source_type"],
            owner=row["owner"],
            tags=[],
        )
    if entity_type == "classification":
        return SearchResultItem(
            entity_type="classification",
            entity_id=int(row["id"]),
            title=row["name"],
            subtitle="分类标签",
            description=row["description"],
            tags=[{"name": row["name"], "color": row["color"], "source": "direct"}],
        )
    if entity_type == "glossary_term":
        return SearchResultItem(
            entity_type="glossary_term",
            entity_id=int(row["id"]),
            title=row["name"],
            subtitle=f"业务术语 · {row['category_name'] or ''}",
            description=row["short_description"] or row["long_description"],
            owner=row["owner"],
        )
    raw_table_id = row.get("table_id")
    return SearchResultItem(
        entity_type="process",
        entity_id=int(row["id"]),
        title=row["name"],
        subtitle=f"血缘任务 · {(row['process_type'] or '').upper()}",
        description=row["description"],
        table_id=int(raw_table_id) if raw_table_id is not None else None,
        owner=row["owner"],
    )


@dataclass
class _BranchStats:
    """单个分支在「基础条件 + 关键词条件」下的聚合结果：分面与结果总数共用同一次扫描。"""

    total: int = 0
    source_counts: Counter = field(default_factory=Counter)
    owner_counts: Counter = field(default_factory=Counter)
    tag_counts: Counter = field(default_factory=Counter)


def _collect_branch_stats(
    db: Session,
    branch: _Branch,
    tag_ids_by_table: Dict[int, List[int]],
    cls_name_map: Dict[int, str],
) -> _BranchStats:
    """按「基础条件 + 关键词条件」聚合单个分支：总数、数据源类型、负责人与分类标签计数。

    原先同一分支要扫 3~5 遍（总数 / 数据源 facet / 负责人 facet / 标签 facet / 当前页），
    这里合并成一次扫描：字段分支按 (table_id, source_type, owner) 分组聚合，
    其余分支直接取 id 与分组列后在 Python 汇总。

    标签分面依赖实时 BFS 推导的有效标签：SQL 侧只返回命中记录 ID / 父表分组计数，
    再与有效标签映射合并（有效标签本身不落库、不建表）。
    """
    stats = _BranchStats()
    where = list(branch.base_conditions) + list(branch.kw_conditions)
    etype = branch.entity_type

    if etype == "column":
        rows = db.execute(
            select(
                branch.table_id_column,
                branch.source_type_column,
                branch.owner_column,
                func.count(),
            )
            .select_from(branch.from_clause)
            .where(*where)
            .group_by(branch.table_id_column, branch.source_type_column, branch.owner_column)
        ).all()
        for table_id, source_type, owner, cnt in rows:
            matched = int(cnt)
            stats.total += matched
            if source_type is not None:
                stats.source_counts[source_type] += matched
            if owner is not None:
                stats.owner_counts[owner] += matched
            for cid in set(tag_ids_by_table.get(int(table_id), [])):
                if cid in cls_name_map:
                    stats.tag_counts[cid] += matched
        return stats

    if etype == "table":
        rows = db.execute(
            select(branch.id_column, branch.source_type_column, branch.owner_column)
            .select_from(branch.from_clause)
            .where(*where)
        ).all()
        stats.total = len(rows)
        for table_id, source_type, owner in rows:
            if source_type is not None:
                stats.source_counts[source_type] += 1
            if owner is not None:
                stats.owner_counts[owner] += 1
            for cid in set(tag_ids_by_table.get(int(table_id), [])):
                if cid in cls_name_map:
                    stats.tag_counts[cid] += 1
        return stats

    if etype == "classification":
        cls_ids = db.scalars(
            select(branch.id_column).select_from(branch.from_clause).where(*where)
        ).all()
        stats.total = len(cls_ids)
        for cid_val in cls_ids:
            cid = int(cid_val)
            if cid in cls_name_map:
                stats.tag_counts[cid] += 1
        return stats

    # 业务术语 / 血缘任务：数据量小，取 (id, owner) 后在 Python 汇总总数与负责人 facet
    if branch.owner_column is not None:
        rows = db.execute(
            select(branch.id_column, branch.owner_column)
            .select_from(branch.from_clause)
            .where(*where)
        ).all()
        stats.total = len(rows)
        for _src_id, owner in rows:
            if owner is not None:
                stats.owner_counts[owner] += 1
        return stats

    cnt = db.scalar(select(func.count()).select_from(branch.from_clause).where(*where))
    stats.total = int(cnt or 0)
    return stats


def _build_facets(
    facet_branches: List[_Branch],
    branch_stats: Dict[str, _BranchStats],
    cls_name_map: Dict[int, str],
) -> Dict[str, List[FacetBucket]]:
    """把各分支的关键词命中集聚合结果合并为分面（忽略其它筛选条件，切换分面时仍可看到其它桶计数）。"""
    entity_counter: Counter = Counter()
    entity_order: List[str] = []
    source_counter: Counter = Counter()
    owner_counter: Counter = Counter()
    tag_counter: Counter = Counter()

    for branch in facet_branches:
        etype = branch.entity_type
        entity_order.append(etype)
        stats = branch_stats.get(etype)
        if stats is None:
            continue
        entity_counter[etype] = stats.total
        source_counter.update(stats.source_counts)
        owner_counter.update(stats.owner_counts)
        tag_counter.update(stats.tag_counts)

    branch_index = {et: idx for idx, et in enumerate(entity_order)}
    entity_items = [(et, entity_counter[et]) for et in entity_order if entity_counter[et] > 0]
    entity_items.sort(key=lambda kv: (-kv[1], branch_index[kv[0]]))

    return {
        "entity_type": [FacetBucket(value=et, label=et, count=cnt) for et, cnt in entity_items],
        "source_type": [
            FacetBucket(value=value, label=value, count=cnt)
            for value, cnt in sorted(source_counter.items(), key=lambda kv: (-kv[1], str(kv[0])))
        ],
        "owner": [
            FacetBucket(value=value, label=value, count=cnt)
            for value, cnt in sorted(owner_counter.items(), key=lambda kv: (-kv[1], str(kv[0])))[
                :10
            ]
        ],
        "classification_id": [
            FacetBucket(value=str(cid), label=cls_name_map.get(cid, str(cid)), count=cnt)
            for cid, cnt in sorted(tag_counter.items(), key=lambda kv: (-kv[1], kv[0]))[:12]
        ],
    }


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
    include_facets: bool = True,
) -> SearchResponse:
    kw = (keyword or "").strip().lower()
    et_filter = (entity_type or "").strip() or None

    # 有效标签（含传播/屏蔽）需实时 BFS 推导：仅表级结果/标签筛选/分面需要，纯快捷搜索可跳过
    need_table_tags = (
        include_facets or classification_id is not None or et_filter is None or et_filter == "table"
    )
    tags_by_table: Dict[int, List[Any]] = {}
    if need_table_tags:
        # 只有「自身有直接标签」或「位于带血缘传播标签上游表的下游」的表才可能有有效标签：
        # 按候选集求值（万表场景十几张，约 0.01s），不再遍历全部 10,018 张表（约 0.55s/请求）。
        snap = build_propagation_snapshot(db, include_columns=False)
        tags_by_table = {
            tid: get_effective_tags_for_table(snap, tid) for tid in candidate_tagged_table_ids(snap)
        }
    active_tags: Dict[int, List[Any]] = {
        tid: [tg for tg in tgs if not tg.blocked] for tid, tgs in tags_by_table.items()
    }
    tag_ids_by_table: Dict[int, List[int]] = {}
    for tid, tgs in active_tags.items():
        seen: set[int] = set()
        ids: List[int] = []
        for tg in tgs:
            if tg.classification_id not in seen:
                seen.add(tg.classification_id)
                ids.append(tg.classification_id)
        tag_ids_by_table[tid] = ids

    tag_matched_table_ids: List[int] = []
    if kw:
        tag_matched_table_ids = [
            tid
            for tid, tgs in active_tags.items()
            if any(kw in (tg.classification_name or "").lower() for tg in tgs)
        ]
    # 磁盘倒排索引只做「超集预筛」：命中候选交回 SQL 精确判定；索引不可用时为 None，退回全表搜索
    candidate_ids: Optional[Dict[str, List[int]]] = None
    if kw:
        candidate_ids = lookup_candidates(db, kw)
        if candidate_ids is not None:
            candidate_ids = {
                etype: (ids if len(ids) <= _MAX_INDEX_CANDIDATES else None)
                for etype, ids in candidate_ids.items()
            }

    def _candidates(etype: str) -> Optional[List[int]]:
        if candidate_ids is None:
            return None
        return candidate_ids.get(etype)

    tagged_table_ids: List[int] = []
    if classification_id is not None and active_tags:
        tagged_table_ids = [
            tid for tid, tids in tag_ids_by_table.items() if classification_id in tids
        ]

    # 统一使用 Core 表对象显式拼 SQL，软删除条件显式写入，避免全量加载实体
    t = TableMeta.__table__
    c = ColumnMeta.__table__
    cls = Classification.__table__
    term = GlossaryTerm.__table__
    cat = GlossaryCategory.__table__
    proc = LineageProcess.__table__
    dm = DatabaseMeta.__table__
    ds = DataSource.__table__

    def _table_from() -> Any:
        return t.outerjoin(
            dm, and_(t.c.database_id == dm.c.id, dm.c.is_deleted.is_(False))
        ).outerjoin(ds, and_(dm.c.data_source_id == ds.c.id, ds.c.is_deleted.is_(False)))

    def _column_from() -> Any:
        return (
            c.join(t, and_(c.c.table_id == t.c.id, t.c.is_deleted.is_(False)))
            .outerjoin(dm, and_(t.c.database_id == dm.c.id, dm.c.is_deleted.is_(False)))
            .outerjoin(ds, and_(dm.c.data_source_id == ds.c.id, ds.c.is_deleted.is_(False)))
        )

    branches: Dict[str, _Branch] = {}

    # ── 表 ──
    table_kw: List[Any] = []
    if kw:
        field_hit = _restrict_by_candidates(
            or_(
                _ci_contains(t.c.name, kw),
                _ci_contains(t.c.display_name, kw),
                _ci_contains(t.c.description, kw),
                _ci_contains(t.c.owner, kw),
                _ci_contains(dm.c.name, kw),
                _ci_contains(ds.c.name, kw),
            ),
            t.c.id,
            _candidates("table"),
        )
        # 标签名命中来自实时传播推导，索引未收录，单独并进来
        table_kw.append(
            or_(field_hit, t.c.id.in_(tag_matched_table_ids))
            if tag_matched_table_ids
            else field_hit
        )
    table_filters: List[Any] = []
    if source_type:
        table_filters.append(ds.c.source_type == source_type)
    if data_source_id is not None:
        table_filters.append(ds.c.id == data_source_id)
    if database_id is not None:
        table_filters.append(dm.c.id == database_id)
    if owner:
        table_filters.append(t.c.owner == owner)
    if classification_id is not None:
        table_filters.append(t.c.id.in_(tagged_table_ids) if tagged_table_ids else false())
    branches["table"] = _Branch(
        entity_type="table",
        from_clause=_table_from(),
        base_conditions=[t.c.is_deleted.is_(False)],
        kw_conditions=table_kw,
        filter_conditions=table_filters,
        filter_applicable=True,
        select_columns=[
            t.c.id.label("id"),
            t.c.name.label("name"),
            t.c.display_name.label("display_name"),
            t.c.description.label("description"),
            t.c.owner.label("owner"),
            t.c.table_type.label("table_type"),
            ds.c.name.label("ds_name"),
            dm.c.name.label("db_name"),
            ds.c.source_type.label("source_type"),
        ],
        order_column=t.c.id,
        id_column=t.c.id,
        source_type_column=ds.c.source_type,
        owner_column=t.c.owner,
    )

    # ── 字段（有关键词或显式指定 column 类型时参与搜索） ──
    column_kw: List[Any] = []
    if kw:
        column_kw.append(
            _restrict_by_candidates(
                or_(
                    _ci_contains(c.c.name, kw),
                    _ci_contains(c.c.data_type, kw),
                    _prose_contains(c.c.comment, kw),
                    _prose_contains(c.c.description, kw),
                    _prose_contains(c.c.remark, kw),
                ),
                c.c.id,
                _candidates("column"),
            )
        )
    column_filters: List[Any] = []
    if source_type:
        column_filters.append(ds.c.source_type == source_type)
    if data_source_id is not None:
        column_filters.append(ds.c.id == data_source_id)
    if database_id is not None:
        column_filters.append(dm.c.id == database_id)
    if owner:
        column_filters.append(t.c.owner == owner)
    if classification_id is not None:
        column_filters.append(c.c.table_id.in_(tagged_table_ids) if tagged_table_ids else false())
    branches["column"] = _Branch(
        entity_type="column",
        from_clause=_column_from(),
        base_conditions=[c.c.is_deleted.is_(False)],
        kw_conditions=column_kw,
        filter_conditions=column_filters,
        filter_applicable=True,
        select_columns=[
            c.c.id.label("id"),
            c.c.name.label("name"),
            c.c.comment.label("comment"),
            c.c.description.label("description"),
            c.c.remark.label("remark"),
            c.c.data_type.label("data_type"),
            t.c.id.label("table_id"),
            t.c.name.label("table_name"),
            t.c.owner.label("owner"),
            ds.c.name.label("ds_name"),
            dm.c.name.label("db_name"),
            ds.c.source_type.label("source_type"),
        ],
        order_column=c.c.id,
        id_column=c.c.id,
        source_type_column=ds.c.source_type,
        owner_column=t.c.owner,
        table_id_column=c.c.table_id,
    )

    # ── 分类标签 ──
    cls_kw: List[Any] = []
    if kw:
        cls_kw.append(
            _restrict_by_candidates(
                or_(_ci_contains(cls.c.name, kw), _ci_contains(cls.c.description, kw)),
                cls.c.id,
                _candidates("classification"),
            )
        )
    cls_filter_applicable = not (
        bool(source_type) or data_source_id is not None or database_id is not None or bool(owner)
    )
    cls_filters: List[Any] = []
    if cls_filter_applicable and classification_id is not None:
        cls_filters.append(cls.c.id == classification_id)
    branches["classification"] = _Branch(
        entity_type="classification",
        from_clause=cls,
        base_conditions=[cls.c.is_deleted.is_(False)],
        kw_conditions=cls_kw,
        filter_conditions=cls_filters,
        filter_applicable=cls_filter_applicable,
        select_columns=[
            cls.c.id.label("id"),
            cls.c.name.label("name"),
            cls.c.description.label("description"),
            cls.c.color.label("color"),
        ],
        order_column=cls.c.id,
        id_column=cls.c.id,
    )

    # ── 业务术语 ──
    term_kw: List[Any] = []
    if kw:
        term_kw.append(
            _restrict_by_candidates(
                or_(
                    _ci_contains(term.c.name, kw),
                    _ci_contains(term.c.abbreviation, kw),
                    _ci_contains(term.c.short_description, kw),
                    _ci_contains(term.c.long_description, kw),
                ),
                term.c.id,
                _candidates("glossary_term"),
            )
        )
    term_filter_applicable = not (
        bool(source_type)
        or data_source_id is not None
        or database_id is not None
        or classification_id is not None
    )
    term_filters: List[Any] = []
    if term_filter_applicable and owner:
        term_filters.append(term.c.owner == owner)
    branches["glossary_term"] = _Branch(
        entity_type="glossary_term",
        from_clause=term.outerjoin(
            cat, and_(term.c.category_id == cat.c.id, cat.c.is_deleted.is_(False))
        ),
        base_conditions=[term.c.is_deleted.is_(False)],
        kw_conditions=term_kw,
        filter_conditions=term_filters,
        filter_applicable=term_filter_applicable,
        select_columns=[
            term.c.id.label("id"),
            term.c.name.label("name"),
            term.c.short_description.label("short_description"),
            term.c.long_description.label("long_description"),
            term.c.owner.label("owner"),
            cat.c.name.label("category_name"),
        ],
        order_column=term.c.id,
        id_column=term.c.id,
        owner_column=term.c.owner,
    )

    # ── 血缘任务 ──
    proc_kw: List[Any] = []
    if kw:
        proc_kw.append(
            _restrict_by_candidates(
                or_(
                    _ci_contains(proc.c.name, kw),
                    _ci_contains(proc.c.description, kw),
                    _ci_contains(proc.c.owner, kw),
                    _ci_contains(proc.c.process_type, kw),
                ),
                proc.c.id,
                _candidates("process"),
            )
        )
    proc_filter_applicable = not (
        bool(source_type)
        or data_source_id is not None
        or database_id is not None
        or classification_id is not None
    )
    proc_filters: List[Any] = []
    if proc_filter_applicable and owner:
        proc_filters.append(proc.c.owner == owner)
    # 血缘任务没有独立页面：附带其关联的首张表，前端据此跳转该表详情页的血缘模块
    edge_tbl = LineageEdge.__table__
    proc_table_id = (
        select(func.min(edge_tbl.c.table_id))
        .where(edge_tbl.c.process_id == proc.c.id)
        .correlate(proc)
        .scalar_subquery()
        .label("table_id")
    )
    branches["process"] = _Branch(
        entity_type="process",
        from_clause=proc,
        base_conditions=[proc.c.is_deleted.is_(False)],
        kw_conditions=proc_kw,
        filter_conditions=proc_filters,
        filter_applicable=proc_filter_applicable,
        select_columns=[
            proc.c.id.label("id"),
            proc.c.name.label("name"),
            proc.c.process_type.label("process_type"),
            proc.c.description.label("description"),
            proc.c.owner.label("owner"),
            proc_table_id,
        ],
        order_column=proc.c.id,
        id_column=proc.c.id,
        owner_column=proc.c.owner,
    )

    # 参与关键词命中集的分支：表始终参与；其余类型在有关键词或显式指定该类型时参与
    facet_branches: List[_Branch] = [branches["table"]]
    for etype in _ENTITY_ORDER[1:]:
        if kw or et_filter == etype:
            facet_branches.append(branches[etype])

    result_branches: List[_Branch] = [
        b
        for b in facet_branches
        if b.filter_applicable and (not et_filter or b.entity_type == et_filter)
    ]

    # 1) 关键词命中集聚合：每个分支只扫一次，同时得到分面计数与「无筛选条件时的结果总数」
    branch_stats: Dict[str, _BranchStats] = {}
    cls_name_map: Dict[int, str] = {}
    if include_facets:
        cls_rows = db.execute(select(cls.c.id, cls.c.name).where(cls.c.is_deleted.is_(False))).all()
        cls_name_map = {int(cid): cname for cid, cname in cls_rows}
        for branch in facet_branches:
            branch_stats[branch.entity_type] = _collect_branch_stats(
                db, branch, tag_ids_by_table, cls_name_map
            )

    # 结果总数：无附加筛选的分支直接复用上面的聚合结果，避免同一谓词再扫一遍
    result_counts: Dict[str, int] = {}
    for branch in result_branches:
        stats = branch_stats.get(branch.entity_type)
        if stats is not None and not branch.filter_conditions:
            result_counts[branch.entity_type] = stats.total
            continue
        where = (
            list(branch.base_conditions)
            + list(branch.kw_conditions)
            + list(branch.filter_conditions)
        )
        cnt = db.scalar(select(func.count()).select_from(branch.from_clause).where(*where))
        result_counts[branch.entity_type] = int(cnt or 0)
    total = sum(result_counts.values())

    # 2) 当前页：按固定类型顺序跳过前序分支，目标分支用 SQL LIMIT/OFFSET 取行
    page_items: List[SearchResultItem] = []
    offset = (page - 1) * page_size
    remaining = page_size
    if remaining > 0:
        for branch in result_branches:
            branch_count = result_counts.get(branch.entity_type, 0)
            if offset >= branch_count:
                offset -= branch_count
                continue
            take = min(remaining, branch_count - offset)
            where = (
                list(branch.base_conditions)
                + list(branch.kw_conditions)
                + list(branch.filter_conditions)
            )
            stmt = (
                select(*branch.select_columns)
                .select_from(branch.from_clause)
                .where(*where)
                .order_by(branch.order_column)
                .limit(take)
                .offset(offset)
            )
            for row in db.execute(stmt).mappings().all():
                page_items.append(_row_to_item(branch.entity_type, row, active_tags))
            remaining -= take
            offset = 0
            if remaining <= 0:
                break

    # 3) 分面：基于关键词命中集聚合（忽略其它筛选条件，切换分面时仍可看到其它桶计数）
    if include_facets:
        facets = _build_facets(facet_branches, branch_stats, cls_name_map)
    else:
        facets = {"entity_type": [], "source_type": [], "owner": [], "classification_id": []}

    return SearchResponse(
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
        facets=facets,
    )


def quick_search(
    db: Session,
    keyword: str,
    entity_type: Optional[str] = None,
    limit: int = 12,
) -> List[QuickSearchItem]:
    """快捷搜索：支持与全局搜索一致的 entity_type 类型过滤（对应前端 Alfred 风格类型前缀）。"""
    resp = search_assets(
        db,
        keyword=keyword,
        entity_type=entity_type,
        page=1,
        page_size=limit,
        include_facets=False,
    )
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
        elif item.entity_type == "process" and item.table_id:
            path = f"/tables/{item.table_id}?tab=lineage"
        else:
            path = "/catalog"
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
