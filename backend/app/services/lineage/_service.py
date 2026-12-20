from __future__ import annotations

from collections import deque
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, commit_or_conflict, flush_or_conflict
from app.models.datasource import DatabaseMeta, DataSource
from app.models.lineage import LineageEdge, LineageProcess
from app.models.table_meta import TableMeta
from app.schemas.lineage import (
    LineageEdgeCreate,
    LineageGraphEdge,
    LineageGraphNode,
    LineageGraphResponse,
    LineageProcessCreate,
    LineageProcessRead,
    LineageProcessUpdate,
)
from app.services._versioning import claim_version, mark_soft_deleted
from app.services.audit import compute_diff, record_audit
from app.services.classification import (
    build_propagation_snapshot,
    get_effective_tags_for_table,
)


def _ensure_process(db: Session, process_id: int) -> LineageProcess:
    proc = db.get(LineageProcess, process_id)
    if proc is None or proc.is_deleted:
        raise NotFoundError("血缘任务不存在", code="LINEAGE_PROCESS_NOT_FOUND")
    return proc


def _ensure_table(db: Session, table_id: int) -> TableMeta:
    t = db.get(TableMeta, table_id)
    if t is None or t.is_deleted:
        raise NotFoundError(f"表 ID={table_id} 不存在", code="TABLE_NOT_FOUND")
    return t


class _TableBrief(NamedTuple):
    id: int
    name: str
    database_id: int
    table_type: str
    owner: Optional[str]


class _DatabaseBrief(NamedTuple):
    id: int
    name: str
    data_source_id: int


class _DataSourceBrief(NamedTuple):
    id: int
    name: str
    source_type: str


def _qualified_table_maps(
    db: Session,
    table_ids: Optional[Set[int]] = None,
) -> Tuple[Dict[int, _TableBrief], Dict[int, _DatabaseBrief], Dict[int, _DataSourceBrief]]:
    # 只投影展示与连线判定需要的字段，避免万表场景把 TableMeta 的 ddl_sql 等大字段全量读入。
    # table_ids 给定时（如血缘图/任务详情）只回查涉及的表及其库/数据源，不再每次全表扫 1 万张表。
    t_stmt = select(
        TableMeta.id,
        TableMeta.name,
        TableMeta.database_id,
        TableMeta.table_type,
        TableMeta.owner,
    )
    if table_ids is not None:
        if not table_ids:
            return {}, {}, {}
        t_stmt = t_stmt.where(TableMeta.id.in_(table_ids))
    tables = {
        row[0]: _TableBrief(row[0], row[1], row[2], row[3], row[4])
        for row in db.execute(t_stmt).all()
    }
    db_ids = {t.database_id for t in tables.values()}
    dbs: Dict[int, _DatabaseBrief] = {}
    if db_ids:
        for did, dname, ds_id in db.execute(
            select(DatabaseMeta.id, DatabaseMeta.name, DatabaseMeta.data_source_id).where(
                DatabaseMeta.id.in_(db_ids)
            )
        ).all():
            dbs[did] = _DatabaseBrief(did, dname, ds_id)
    ds_ids = {d.data_source_id for d in dbs.values()}
    dss: Dict[int, _DataSourceBrief] = {}
    if ds_ids:
        for dsid, dsname, stype in db.execute(
            select(DataSource.id, DataSource.name, DataSource.source_type).where(
                DataSource.id.in_(ds_ids)
            )
        ).all():
            dss[dsid] = _DataSourceBrief(dsid, dsname, stype)
    return tables, dbs, dss


def _format_table_label(t: _TableBrief, dbs: Dict[int, _DatabaseBrief]) -> str:
    dm = dbs.get(t.database_id)
    return f"{dm.name}.{t.name}" if dm else t.name


def list_processes(db: Session, *, keyword: Optional[str] = None) -> List[LineageProcessRead]:
    stmt = select(LineageProcess)
    if keyword and keyword.strip():
        pat = f"%{keyword.strip()}%"
        stmt = stmt.where(
            LineageProcess.name.ilike(pat) | LineageProcess.description.ilike(pat)
        )
    procs = db.execute(stmt.order_by(LineageProcess.id.asc())).scalars().all()
    edges = db.execute(select(LineageEdge)).scalars().all()
    tables, dbs, _ = _qualified_table_maps(db, {e.table_id for e in edges})
    in_map: Dict[int, List[int]] = {}
    out_map: Dict[int, List[int]] = {}
    for e in edges:
        if e.table_id not in tables:
            continue
        if e.direction == "input":
            in_map.setdefault(e.process_id, []).append(e.table_id)
        else:
            out_map.setdefault(e.process_id, []).append(e.table_id)

    return [
        LineageProcessRead(
            id=p.id,
            name=p.name,
            process_type=p.process_type,
            owner=p.owner,
            description=p.description,
            sql_text=p.sql_text,
            custom_attributes=p.custom_attributes,
            input_table_ids=in_map.get(p.id, []),
            output_table_ids=out_map.get(p.id, []),
            input_table_names=[_format_table_label(tables[tid], dbs) for tid in in_map.get(p.id, [])],
            output_table_names=[_format_table_label(tables[tid], dbs) for tid in out_map.get(p.id, [])],
            version=p.version,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in procs
    ]


def get_process(db: Session, process_id: int) -> LineageProcessRead:
    p = _ensure_process(db, process_id)
    edges = db.execute(select(LineageEdge).where(LineageEdge.process_id == process_id)).scalars().all()
    tables, dbs, _ = _qualified_table_maps(db, {e.table_id for e in edges})
    in_ids = [e.table_id for e in edges if e.direction == "input" and e.table_id in tables]
    out_ids = [e.table_id for e in edges if e.direction == "output" and e.table_id in tables]
    return LineageProcessRead(
        id=p.id,
        name=p.name,
        process_type=p.process_type,
        owner=p.owner,
        description=p.description,
        sql_text=p.sql_text,
        custom_attributes=p.custom_attributes,
        input_table_ids=in_ids,
        output_table_ids=out_ids,
        input_table_names=[_format_table_label(tables[tid], dbs) for tid in in_ids],
        output_table_names=[_format_table_label(tables[tid], dbs) for tid in out_ids],
        version=p.version,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _sync_process_edges(
    db: Session,
    process_id: int,
    input_ids: List[int],
    output_ids: List[int],
) -> None:
    existing = db.execute(select(LineageEdge).where(LineageEdge.process_id == process_id)).scalars().all()
    for e in existing:
        db.delete(e)
    db.flush()
    for tid in dict.fromkeys(input_ids):
        _ensure_table(db, tid)
        db.add(LineageEdge(process_id=process_id, table_id=tid, direction="input"))
    for tid in dict.fromkeys(output_ids):
        _ensure_table(db, tid)
        db.add(LineageEdge(process_id=process_id, table_id=tid, direction="output"))


def create_process(db: Session, payload: LineageProcessCreate) -> LineageProcessRead:
    proc = LineageProcess(
        name=payload.name.strip(),
        process_type=payload.process_type,
        owner=payload.owner,
        description=payload.description,
        sql_text=payload.sql_text,
        custom_attributes=payload.custom_attributes,
    )
    db.add(proc)
    flush_or_conflict(db, fallback_detail="血缘任务名称冲突", fallback_code="LINEAGE_PROCESS_EXISTS")
    _sync_process_edges(db, proc.id, payload.input_table_ids, payload.output_table_ids)
    record_audit(
        db,
        action="create",
        entity_type="process",
        entity_id=proc.id,
        entity_label=proc.name,
        summary=f"新建血缘任务「{proc.name}」",
    )
    commit_or_conflict(db, fallback_detail="血缘任务名称冲突", fallback_code="LINEAGE_PROCESS_EXISTS")
    return get_process(db, proc.id)


def update_process(
    db: Session, process_id: int, payload: LineageProcessUpdate
) -> LineageProcessRead:
    proc = _ensure_process(db, process_id)
    before = {
        "name": proc.name,
        "process_type": proc.process_type,
        "owner": proc.owner,
        "description": proc.description,
        "sql_text": proc.sql_text,
    }
    data = payload.model_dump(exclude_unset=True)
    expected_version = data.pop("version", None)
    input_ids = data.pop("input_table_ids", None)
    output_ids = data.pop("output_table_ids", None)
    claim_version(db, LineageProcess, process_id, expected_version, entity_label="血缘任务")
    for k, v in data.items():
        setattr(proc, k, v.strip() if isinstance(v, str) and k == "name" else v)
    if input_ids is not None or output_ids is not None:
        cur_edges = db.execute(select(LineageEdge).where(LineageEdge.process_id == process_id)).scalars().all()
        final_in = input_ids if input_ids is not None else [e.table_id for e in cur_edges if e.direction == "input"]
        final_out = output_ids if output_ids is not None else [e.table_id for e in cur_edges if e.direction == "output"]
        _sync_process_edges(db, process_id, final_in, final_out)
    after = {
        "name": proc.name,
        "process_type": proc.process_type,
        "owner": proc.owner,
        "description": proc.description,
        "sql_text": proc.sql_text,
    }
    record_audit(
        db,
        action="update",
        entity_type="process",
        entity_id=proc.id,
        entity_label=proc.name,
        summary=f"更新血缘任务「{proc.name}」",
        changes=compute_diff(before, after),
    )
    commit_or_conflict(db, fallback_detail="更新血缘任务冲突", fallback_code="LINEAGE_PROCESS_CONFLICT")
    return get_process(db, process_id)


def delete_process(db: Session, process_id: int) -> None:
    proc = _ensure_process(db, process_id)
    for e in db.execute(select(LineageEdge).where(LineageEdge.process_id == process_id)).scalars().all():
        db.delete(e)
    mark_soft_deleted(proc)
    record_audit(
        db,
        action="delete",
        entity_type="process",
        entity_id=proc.id,
        entity_label=proc.name,
        summary=f"删除血缘任务「{proc.name}」",
    )
    db.commit()


def create_edge(db: Session, payload: LineageEdgeCreate) -> LineageEdge:
    proc = _ensure_process(db, payload.process_id)
    t = _ensure_table(db, payload.table_id)
    edge = LineageEdge(
        process_id=payload.process_id,
        table_id=payload.table_id,
        direction=payload.direction,
    )
    db.add(edge)
    flush_or_conflict(db, fallback_detail="该血缘连线已存在", fallback_code="LINEAGE_EDGE_EXISTS")
    record_audit(
        db,
        action="create",
        entity_type="process",
        entity_id=proc.id,
        entity_label=proc.name,
        summary=f"添加血缘连线：{t.name} ({payload.direction}) {proc.name}",
    )
    commit_or_conflict(db, fallback_detail="该血缘连线已存在", fallback_code="LINEAGE_EDGE_EXISTS")
    db.refresh(edge)
    return edge


def delete_edge(db: Session, edge_id: int) -> None:
    edge = db.get(LineageEdge, edge_id)
    if edge is None:
        raise NotFoundError("血缘连线不存在", code="LINEAGE_EDGE_NOT_FOUND")
    record_audit(
        db,
        action="delete",
        entity_type="process",
        entity_id=edge.process_id,
        summary=f"移除血缘连线 ID={edge.id}",
    )
    db.delete(edge)
    db.commit()


def get_lineage_graph(
    db: Session,
    *,
    table_id: Optional[int] = None,
    direction: str = "both",
    depth: int = 3,
) -> LineageGraphResponse:
    edges = db.execute(select(LineageEdge)).scalars().all()
    # 只回查血缘边涉及的表（及中心表），血缘边通常只有几十条，避免每次全表扫 1 万张表。
    edge_table_ids = {e.table_id for e in edges}
    if table_id is not None:
        edge_table_ids.add(table_id)
    tables, dbs, dss = _qualified_table_maps(db, edge_table_ids)
    procs = {p.id: p for p in db.execute(select(LineageProcess)).scalars().all()}

    valid_edges = [e for e in edges if e.process_id in procs and e.table_id in tables]

    # 构建二分图邻接表：node_id ("table:1" | "process:2")
    fwd: Dict[str, List[Tuple[str, LineageEdge]]] = {}
    bwd: Dict[str, List[Tuple[str, LineageEdge]]] = {}
    for e in valid_edges:
        t_nid = f"table:{e.table_id}"
        p_nid = f"process:{e.process_id}"
        if e.direction == "input":
            # table -> process
            fwd.setdefault(t_nid, []).append((p_nid, e))
            bwd.setdefault(p_nid, []).append((t_nid, e))
        else:
            # process -> table
            fwd.setdefault(p_nid, []).append((t_nid, e))
            bwd.setdefault(t_nid, []).append((p_nid, e))

    included_nodes: Set[str] = set()
    included_edge_ids: Set[int] = set()

    if table_id is None:
        # 全局血缘图：仅包含参与了血缘边的节点
        for e in valid_edges:
            included_nodes.add(f"table:{e.table_id}")
            included_nodes.add(f"process:{e.process_id}")
            included_edge_ids.add(e.id)
    else:
        _ensure_table(db, table_id)
        center = f"table:{table_id}"
        included_nodes.add(center)
        max_steps = max(1, min(depth, 5)) * 2  # 每层血缘包含 table->process->table 两跳

        if direction in ("both", "downstream"):
            q: deque[Tuple[str, int]] = deque([(center, 0)])
            vis: Set[str] = {center}
            while q:
                cur, d = q.popleft()
                if d >= max_steps:
                    continue
                for nxt, e in fwd.get(cur, []):
                    included_nodes.add(nxt)
                    included_edge_ids.add(e.id)
                    if nxt not in vis:
                        vis.add(nxt)
                        q.append((nxt, d + 1))

        if direction in ("both", "upstream"):
            q = deque([(center, 0)])
            vis = {center}
            while q:
                cur, d = q.popleft()
                if d >= max_steps:
                    continue
                for nxt, e in bwd.get(cur, []):
                    included_nodes.add(nxt)
                    included_edge_ids.add(e.id)
                    if nxt not in vis:
                        vis.add(nxt)
                        q.append((nxt, d + 1))

    # 仅对裁剪后真正上图的表计算有效标签（含传播/屏蔽 BFS），不再为全库 1 万张表逐个推导。
    included_table_ids = sorted(
        int(nid.split(":", 1)[1]) for nid in included_nodes if nid.startswith("table:")
    )
    tags_by_table: Dict[int, List[object]] = {}
    if included_table_ids:
        snap = build_propagation_snapshot(db, include_columns=False)
        tags_by_table = {
            eid: get_effective_tags_for_table(snap, eid) for eid in included_table_ids
        }

    nodes: List[LineageGraphNode] = []
    for nid in sorted(included_nodes):
        ntype, raw_id = nid.split(":", 1)
        eid = int(raw_id)
        if ntype == "table":
            t = tables[eid]
            dm = dbs.get(t.database_id)
            ds = dss.get(dm.data_source_id) if dm else None
            t_tags = [
                {
                    "name": tg.classification_name,
                    "color": tg.color,
                    "source": tg.source,
                }
                for tg in tags_by_table.get(eid, [])
                if not tg.blocked
            ]
            nodes.append(
                LineageGraphNode(
                    id=nid,
                    node_type="table",
                    entity_id=eid,
                    label=t.name,
                    subtitle=f"{ds.name} / {dm.name}" if (ds and dm) else (dm.name if dm else ""),
                    table_type=t.table_type,
                    source_type=ds.source_type if ds else None,
                    owner=t.owner,
                    is_center=(table_id == eid),
                    tags=t_tags,
                )
            )
        else:
            p = procs[eid]
            nodes.append(
                LineageGraphNode(
                    id=nid,
                    node_type="process",
                    entity_id=eid,
                    label=p.name,
                    subtitle=p.process_type.upper(),
                    process_type=p.process_type,
                    owner=p.owner,
                    is_center=False,
                )
            )

    graph_edges: List[LineageGraphEdge] = []
    for e in valid_edges:
        if e.id not in included_edge_ids:
            continue
        if e.direction == "input":
            src, dst = f"table:{e.table_id}", f"process:{e.process_id}"
        else:
            src, dst = f"process:{e.process_id}", f"table:{e.table_id}"
        graph_edges.append(
            LineageGraphEdge(
                id=f"edge:{e.id}",
                source=src,
                target=dst,
                direction=e.direction,
                edge_id=e.id,
            )
        )

    return LineageGraphResponse(
        center_table_id=table_id,
        nodes=nodes,
        edges=graph_edges,
    )
