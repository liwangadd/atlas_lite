from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.classification import BlockedPropagation, Classification, EntityClassification
from app.models.datasource import DatabaseMeta
from app.models.lineage import LineageEdge, LineageProcess
from app.models.table_meta import ColumnMeta, TableMeta
from app.schemas.classification import EffectiveTagRead


@dataclass
class _PropagationSnapshot:
    cls_map: Dict[int, Classification]
    table_names: Dict[int, str]
    table_db_names: Dict[int, str]
    column_names: Dict[int, str]
    column_to_table: Dict[int, int]
    direct_by_entity: Dict[Tuple[str, int], List[EntityClassification]]
    blocks_by_target: Dict[Tuple[str, int], Dict[Tuple[int, str, int], BlockedPropagation]]
    # table_id -> list of (process_id, process_name, output_table_id)
    downstream_adj: Dict[int, List[Tuple[int, str, int]]] = field(default_factory=dict)


def build_propagation_snapshot(db: Session) -> _PropagationSnapshot:
    cls_map = {c.id: c for c in db.execute(select(Classification)).scalars().all()}
    db_map = {d.id: d.name for d in db.execute(select(DatabaseMeta)).scalars().all()}
    tables = db.execute(select(TableMeta)).scalars().all()
    table_names: Dict[int, str] = {}
    table_db_names: Dict[int, str] = {}
    for t in tables:
        db_name = db_map.get(t.database_id, "")
        table_db_names[t.id] = db_name
        table_names[t.id] = f"{db_name}.{t.name}" if db_name else t.name

    columns = db.execute(select(ColumnMeta)).scalars().all()
    column_names: Dict[int, str] = {}
    column_to_table: Dict[int, int] = {}
    for col in columns:
        tname = table_names.get(col.table_id, "")
        column_names[col.id] = f"{tname}.{col.name}" if tname else col.name
        column_to_table[col.id] = col.table_id

    direct_by_entity: Dict[Tuple[str, int], List[EntityClassification]] = {}
    for att in db.execute(select(EntityClassification)).scalars().all():
        if att.classification_id not in cls_map:
            continue
        direct_by_entity.setdefault((att.entity_type, att.entity_id), []).append(att)

    blocks_by_target: Dict[Tuple[str, int], Dict[Tuple[int, str, int], BlockedPropagation]] = {}
    for blk in db.execute(select(BlockedPropagation)).scalars().all():
        key = (blk.entity_type, blk.entity_id)
        blocks_by_target.setdefault(key, {})[
            (blk.classification_id, blk.source_entity_type, blk.source_entity_id)
        ] = blk

    proc_names = {p.id: p.name for p in db.execute(select(LineageProcess)).scalars().all()}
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
    parent_table_tags: Optional[List[EffectiveTagRead]] = None,
) -> List[EffectiveTagRead]:
    out: List[EffectiveTagRead] = []
    direct_cls_ids: Set[int] = set()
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

    table_id = snap.column_to_table.get(column_id)
    if table_id is not None:
        ptags = (
            parent_table_tags
            if parent_table_tags is not None
            else get_effective_tags_for_table(snap, table_id)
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


def compute_table_tag_ids_map(
    db: Session,
) -> Tuple[_PropagationSnapshot, Dict[int, List[EffectiveTagRead]]]:
    snap = build_propagation_snapshot(db)
    tags_by_table: Dict[int, List[EffectiveTagRead]] = {}
    for tid in snap.table_names:
        tags_by_table[tid] = get_effective_tags_for_table(snap, tid)
    return snap, tags_by_table
