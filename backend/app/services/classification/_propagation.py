from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.models.classification import BlockedPropagation, Classification, EntityClassification
from app.models.datasource import DatabaseMeta
from app.models.lineage import LineageEdge, LineageProcess
from app.models.table_meta import ColumnMeta, TableMeta
from app.schemas.classification import EffectiveTagRead


class _ClsBrief(NamedTuple):
    id: int
    name: str
    color: str


class _AttachmentBrief(NamedTuple):
    id: int
    classification_id: int
    entity_type: str
    entity_id: int
    propagate_to_lineage: bool
    propagate_to_columns: bool
    attributes_json: Optional[Dict[str, Any]]


class _BlockBrief(NamedTuple):
    id: int
    classification_id: int
    entity_type: str
    entity_id: int
    source_entity_type: str
    source_entity_id: int
    reason: Optional[str]


@dataclass
class _PropagationSnapshot:
    # 快照会被进程内缓存跨 Session 复用，因此必须存纯数据而不是 ORM 实例（否则 Session 关闭后
    # 读取属性会触发 DetachedInstanceError）。
    cls_map: Dict[int, _ClsBrief]
    table_names: Dict[int, str]
    table_db_names: Dict[int, str]
    # 仅在 include_columns=True 且库内存在列级直接标签/屏蔽记录时才会填充，避免全表实例化 18 万列
    column_names: Dict[int, str]
    column_to_table: Dict[int, int]
    direct_by_entity: Dict[Tuple[str, int], List[_AttachmentBrief]]
    blocks_by_target: Dict[Tuple[str, int], Dict[Tuple[int, str, int], _BlockBrief]]
    # table_id -> list of (process_id, process_name, output_table_id)
    downstream_adj: Dict[int, List[Tuple[int, str, int]]] = field(default_factory=dict)


# 传播快照缓存：进程内按写入纪元 + TTL 复用；影响传播结果的实体写入会在下次 flush 前自增纪元。
# TTL 必须大于一次快照构建耗时，否则存进缓存时已过期导致永久 miss。
_CACHE_TTL_SECONDS = 30.0
_snapshot_cache: Dict[bool, Tuple[int, float, _PropagationSnapshot]] = {}
_snapshot_cache_lock = threading.Lock()
_snapshot_epoch = 0
_SNAPSHOT_MODELS = (
    Classification,
    DatabaseMeta,
    TableMeta,
    ColumnMeta,
    EntityClassification,
    BlockedPropagation,
    LineageProcess,
    LineageEdge,
)


@event.listens_for(Session, "before_flush")
def _bump_propagation_epoch_on_flush(session, flush_context, instances) -> None:
    global _snapshot_epoch
    changed = list(session.new) + list(session.dirty) + list(session.deleted)
    if any(isinstance(obj, _SNAPSHOT_MODELS) for obj in changed):
        _snapshot_epoch += 1


def build_propagation_snapshot(
    db: Session,
    *,
    include_columns: bool = True,
) -> _PropagationSnapshot:
    cached = _snapshot_cache.get(include_columns)
    now = time.monotonic()
    if cached is not None and cached[0] == _snapshot_epoch and now - cached[1] < _CACHE_TTL_SECONDS:
        return cached[2]
    # 并发请求只让一个线程构建快照，其余线程拿锁后复查缓存，避免重复全量计算（thundering herd）。
    with _snapshot_cache_lock:
        cached = _snapshot_cache.get(include_columns)
        now = time.monotonic()
        if (
            cached is not None
            and cached[0] == _snapshot_epoch
            and now - cached[1] < _CACHE_TTL_SECONDS
        ):
            return cached[2]
        epoch = _snapshot_epoch
        snap = _build_propagation_snapshot_uncached(db, include_columns=include_columns)
        # 时间戳必须在构建完成后再取，否则构建耗时 > TTL 时缓存写入即过期。
        _snapshot_cache[include_columns] = (epoch, time.monotonic(), snap)
        return snap


def _build_propagation_snapshot_uncached(
    db: Session,
    *,
    include_columns: bool = True,
) -> _PropagationSnapshot:
    # 全部用 Core 列投影而不是 ORM 实体：万表场景下逐行构造 ORM 对象比取元组慢 3~5 倍，
    # 也避免把 ddl_sql / description / custom_attributes 等大字段读入。
    cls_map = {
        cid: _ClsBrief(cid, cname, ccolor)
        for cid, cname, ccolor in db.execute(
            select(Classification.id, Classification.name, Classification.color)
        ).all()
    }
    db_map = {
        did: dname
        for did, dname in db.execute(select(DatabaseMeta.id, DatabaseMeta.name)).all()
    }
    table_names: Dict[int, str] = {}
    table_db_names: Dict[int, str] = {}
    for tid, db_id, tname in db.execute(
        select(TableMeta.id, TableMeta.database_id, TableMeta.name)
    ).all():
        db_name = db_map.get(db_id, "")
        table_db_names[tid] = db_name
        table_names[tid] = f"{db_name}.{tname}" if db_name else tname

    direct_by_entity: Dict[Tuple[str, int], List[_AttachmentBrief]] = {}
    for att in db.execute(select(EntityClassification)).scalars().all():
        if att.classification_id not in cls_map:
            continue
        direct_by_entity.setdefault((att.entity_type, att.entity_id), []).append(
            _AttachmentBrief(
                id=att.id,
                classification_id=att.classification_id,
                entity_type=att.entity_type,
                entity_id=att.entity_id,
                propagate_to_lineage=att.propagate_to_lineage,
                propagate_to_columns=att.propagate_to_columns,
                attributes_json=att.attributes_json,
            )
        )

    blocks_by_target: Dict[Tuple[str, int], Dict[Tuple[int, str, int], _BlockBrief]] = {}
    for blk in db.execute(select(BlockedPropagation)).scalars().all():
        key = (blk.entity_type, blk.entity_id)
        blocks_by_target.setdefault(key, {})[
            (blk.classification_id, blk.source_entity_type, blk.source_entity_id)
        ] = _BlockBrief(
            id=blk.id,
            classification_id=blk.classification_id,
            entity_type=blk.entity_type,
            entity_id=blk.entity_id,
            source_entity_type=blk.source_entity_type,
            source_entity_id=blk.source_entity_id,
            reason=blk.reason,
        )

    column_names: Dict[int, str] = {}
    column_to_table: Dict[int, int] = {}
    # 不再全量加载 column_meta（万表场景 18 万行）：仅当确有列级直接标签/屏蔽记录时才按 ID 回查，
    # 列名与所在表通常已由调用方（表详情页/字段写入返回值）直接传入 get_effective_tags_for_column。
    if include_columns:
        column_ids: Set[int] = set()
        for (etype, eid) in direct_by_entity:
            if etype == "column":
                column_ids.add(eid)
        for (etype, eid) in blocks_by_target:
            if etype == "column":
                column_ids.add(eid)
        if column_ids:
            for col_id, table_id, col_name in db.execute(
                select(ColumnMeta.id, ColumnMeta.table_id, ColumnMeta.name).where(
                    ColumnMeta.id.in_(column_ids),
                    ColumnMeta.is_deleted.is_(False),
                )
            ).all():
                tname = table_names.get(table_id, "")
                column_names[col_id] = f"{tname}.{col_name}" if tname else col_name
                column_to_table[col_id] = table_id

    proc_names = {
        pid: pname
        for pid, pname in db.execute(select(LineageProcess.id, LineageProcess.name)).all()
    }
    edges = db.execute(select(LineageEdge)).scalars().all()
    inputs_by_proc: Dict[int, List[int]] = {}
    outputs_by_proc: Dict[int, List[int]] = {}
    for e in edges:
        if e.process_id not in proc_names or e.table_id not in table_names:
            continue
        if e.direction == "input":
            inputs_by_proc.setdefault(e.process_id, []).append(e.table_id)
        elif e.direction == "output":
            outputs_by_proc.setdefault(e.process_id, []).append(e.table_id)

    downstream_adj: Dict[int, List[Tuple[int, str, int]]] = {}
    for proc_id, in_tables in inputs_by_proc.items():
        out_tables = outputs_by_proc.get(proc_id, [])
        pname = proc_names[proc_id]
        for src_tid in in_tables:
            for dst_tid in out_tables:
                if src_tid == dst_tid:
                    continue
                downstream_adj.setdefault(src_tid, []).append((proc_id, pname, dst_tid))

    return _PropagationSnapshot(
        cls_map=cls_map,
        table_names=table_names,
        table_db_names=table_db_names,
        column_names=column_names,
        column_to_table=column_to_table,
        direct_by_entity=direct_by_entity,
        blocks_by_target=blocks_by_target,
        downstream_adj=downstream_adj,
    )


def _compute_lineage_propagated_to_table(
    snap: _PropagationSnapshot,
    target_table_id: int,
) -> List[EffectiveTagRead]:
    """从所有带 propagate_to_lineage=True 的上游表执行 BFS，计算到达 target_table_id 的传播标签。"""
    results: List[EffectiveTagRead] = []
    # 记录 (classification_id, src_table_id) 避免重复路径
    seen_keys: Set[Tuple[int, int]] = set()
    target_blocks = snap.blocks_by_target.get(("table", target_table_id), {})

    for (etype, eid), attachments in snap.direct_by_entity.items():
        if etype != "table" or eid == target_table_id:
            continue
        if eid not in snap.table_names:
            continue
        lineage_atts = [a for a in attachments if a.propagate_to_lineage]
        if not lineage_atts:
            continue
        # 对该源表执行一次 BFS（遇到某标签在该节点被屏蔽时，不再沿该节点继续扩散该标签）
        for att in lineage_atts:
            cls = snap.cls_map.get(att.classification_id)
            if cls is None:
                continue
            key = (cls.id, eid)
            if key in seen_keys:
                continue
            queue: deque[Tuple[int, List[str]]] = deque()
            queue.append((eid, [snap.table_names[eid]]))
            visited: Set[int] = {eid}
            found_path: Optional[List[str]] = None
            found_blocked: Optional[BlockedPropagation] = None
            while queue:
                cur_tid, path = queue.popleft()
                for _proc_id, pname, nxt_tid in snap.downstream_adj.get(cur_tid, []):
                    nxt_path = path + [pname, snap.table_names[nxt_tid]]
                    if nxt_tid == target_table_id:
                        found_path = nxt_path
                        found_blocked = target_blocks.get((cls.id, "table", eid))
                        break
                    # 如果中间节点屏蔽了该来源标签，则停止向更下游传播
                    mid_blocks = snap.blocks_by_target.get(("table", nxt_tid), {})
                    if (cls.id, "table", eid) in mid_blocks:
                        continue
                    if nxt_tid not in visited:
                        visited.add(nxt_tid)
                        queue.append((nxt_tid, nxt_path))
                if found_path is not None:
                    break
            if found_path is not None:
                seen_keys.add(key)
                results.append(
                    EffectiveTagRead(
                        classification_id=cls.id,
                        classification_name=cls.name,
                        color=cls.color,
                        source="propagated",
                        blocked=found_blocked is not None,
                        block_id=found_blocked.id if found_blocked else None,
                        block_reason=found_blocked.reason if found_blocked else None,
                        attributes_json=att.attributes_json,
                        propagate_to_lineage=att.propagate_to_lineage,
                        propagate_to_columns=att.propagate_to_columns,
                        source_entity_type="table",
                        source_entity_id=eid,
                        source_entity_name=snap.table_names[eid],
                        propagation_path=found_path,
                    )
                )
    return results


def get_effective_tags_for_table(
    snap: _PropagationSnapshot,
    table_id: int,
) -> List[EffectiveTagRead]:
    out: List[EffectiveTagRead] = []
    direct_cls_ids: Set[int] = set()
    tname = snap.table_names.get(table_id, str(table_id))
    for att in snap.direct_by_entity.get(("table", table_id), []):
        cls = snap.cls_map.get(att.classification_id)
        if cls is None:
            continue
        direct_cls_ids.add(cls.id)
        out.append(
            EffectiveTagRead(
                classification_id=cls.id,
                classification_name=cls.name,
                color=cls.color,
                source="direct",
                blocked=False,
                attachment_id=att.id,
                attributes_json=att.attributes_json,
                propagate_to_lineage=att.propagate_to_lineage,
                propagate_to_columns=att.propagate_to_columns,
                source_entity_type="table",
                source_entity_id=table_id,
                source_entity_name=tname,
                propagation_path=[tname],
            )
        )
    for ptag in _compute_lineage_propagated_to_table(snap, table_id):
        # 若目标表已有同名直接标签，仍保留传播记录以便查看/屏蔽；如只需展示可直接标注来源
        if ptag.classification_id in direct_cls_ids and not ptag.blocked:
            continue
        out.append(ptag)
    return out


def get_effective_tags_for_column(
    snap: _PropagationSnapshot,
    column_id: int,
    *,
    column_name: Optional[str] = None,
    table_id: Optional[int] = None,
    parent_table_tags: Optional[List[EffectiveTagRead]] = None,
) -> List[EffectiveTagRead]:
    """计算字段级有效标签。

    ``column_name`` / ``table_id`` 可由调用方直接传入（如详情页已加载字段行），
    避免传播快照为全库字段建立 name / table 映射（万表场景 18 万行 ORM 实例化）。
    """
    out: List[EffectiveTagRead] = []
    direct_cls_ids: Set[int] = set()
    if column_name is not None:
        tname = snap.table_names.get(table_id, "") if table_id is not None else ""
        cname = f"{tname}.{column_name}" if tname else column_name
    else:
        cname = snap.column_names.get(column_id, str(column_id))
    col_blocks = snap.blocks_by_target.get(("column", column_id), {})

    for att in snap.direct_by_entity.get(("column", column_id), []):
        cls = snap.cls_map.get(att.classification_id)
        if cls is None:
            continue
        direct_cls_ids.add(cls.id)
        out.append(
            EffectiveTagRead(
                classification_id=cls.id,
                classification_name=cls.name,
                color=cls.color,
                source="direct",
                blocked=False,
                attachment_id=att.id,
                attributes_json=att.attributes_json,
                propagate_to_lineage=att.propagate_to_lineage,
                propagate_to_columns=att.propagate_to_columns,
                source_entity_type="column",
                source_entity_id=column_id,
                source_entity_name=cname,
                propagation_path=[cname],
            )
        )

    resolved_table_id = table_id if table_id is not None else snap.column_to_table.get(column_id)
    if resolved_table_id is not None:
        ptags = (
            parent_table_tags
            if parent_table_tags is not None
            else get_effective_tags_for_table(snap, resolved_table_id)
        )
        for ttag in ptags:
            if ttag.blocked or not ttag.propagate_to_columns:
                continue
            if ttag.classification_id in direct_cls_ids:
                continue
            blk = col_blocks.get(
                (ttag.classification_id, ttag.source_entity_type, ttag.source_entity_id)
            )
            out.append(
                EffectiveTagRead(
                    classification_id=ttag.classification_id,
                    classification_name=ttag.classification_name,
                    color=ttag.color,
                    source="propagated",
                    blocked=blk is not None,
                    block_id=blk.id if blk else None,
                    block_reason=blk.reason if blk else None,
                    attributes_json=ttag.attributes_json,
                    propagate_to_lineage=False,
                    propagate_to_columns=True,
                    source_entity_type=ttag.source_entity_type,
                    source_entity_id=ttag.source_entity_id,
                    source_entity_name=ttag.source_entity_name,
                    propagation_path=ttag.propagation_path + [cname],
                )
            )
    return out


def candidate_tagged_table_ids(snap: _PropagationSnapshot) -> Set[int]:
    """可能带有效标签的表集合：直接挂载标签的表 + 带血缘传播标签的源表的下游闭包。

    表只有「自身有直接标签」或「位于某个带 propagate_to_lineage 标签的上游表下游」才可能拿到
    有效标签，因此按候选集求值即可（万表场景仅十几张），不必逐表跑全量 BFS（约 0.55s/请求）。
    返回的是超集：中间节点屏蔽只影响单个标签，仍由 get_effective_tags_for_table 精算。
    """
    candidates: Set[int] = set()
    queue: deque[int] = deque()
    for (etype, eid), attachments in snap.direct_by_entity.items():
        if etype != "table" or eid not in snap.table_names:
            continue
        candidates.add(eid)
        if any(a.propagate_to_lineage for a in attachments) and eid not in queue:
            queue.append(eid)
    while queue:
        cur = queue.popleft()
        for _proc_id, _pname, nxt_tid in snap.downstream_adj.get(cur, []):
            if nxt_tid in snap.table_names and nxt_tid not in candidates:
                candidates.add(nxt_tid)
                queue.append(nxt_tid)
    return candidates


def compute_table_tag_ids_map(
    db: Session,
    *,
    include_columns: bool = True,
    table_ids: Optional[Iterable[int]] = None,
) -> Tuple[_PropagationSnapshot, Dict[int, List[EffectiveTagRead]]]:
    """计算表的有效标签映射；``table_ids`` 给定时只计算这些表（其余表按无标签处理）。"""
    snap = build_propagation_snapshot(db, include_columns=include_columns)
    target_ids = snap.table_names.keys() if table_ids is None else table_ids
    tags_by_table: Dict[int, List[EffectiveTagRead]] = {}
    for tid in target_ids:
        if tid in snap.table_names:
            tags_by_table[tid] = get_effective_tags_for_table(snap, tid)
    return snap, tags_by_table
