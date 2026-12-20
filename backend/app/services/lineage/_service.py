from __future__ import annotations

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
    candidate_tagged_table_ids,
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
    # 用 Core 列投影取代全量 ORM 实体：任务清单只读展示字段，避免逐行实例化 1360 个 LineageProcess。
    stmt = select(
        LineageProcess.id,
        LineageProcess.name,
        LineageProcess.process_type,
        LineageProcess.owner,
        LineageProcess.description,
        LineageProcess.sql_text,
        LineageProcess.custom_attributes,
        LineageProcess.version,
        LineageProcess.created_at,
        LineageProcess.updated_at,
    )
    if keyword and keyword.strip():
        pat = f"%{keyword.strip()}%"
        stmt = stmt.where(
            LineageProcess.name.ilike(pat) | LineageProcess.description.ilike(pat)
        )
    proc_rows = db.execute(stmt.order_by(LineageProcess.id.asc())).all()

    # 连线只投影 3 列并 join table_meta（自动追加 is_deleted 条件），跳过已删除表上的残边。
    edge_rows = db.execute(
        select(LineageEdge.process_id, LineageEdge.direction, LineageEdge.table_id)
        .join(TableMeta, TableMeta.id == LineageEdge.table_id)
        .order_by(LineageEdge.id.asc())
    ).all()
    tables, dbs, _ = _qualified_table_maps(db, {row[2] for row in edge_rows})
    in_map: Dict[int, List[int]] = {}
    out_map: Dict[int, List[int]] = {}
    for process_id, edge_direction, table_id in edge_rows:
        if table_id not in tables:
            continue
        if edge_direction == "input":
            in_map.setdefault(process_id, []).append(table_id)
        else:
            out_map.setdefault(process_id, []).append(table_id)

    return [
        LineageProcessRead(
            id=row[0],
            name=row[1],
            process_type=row[2],
            owner=row[3],
            description=row[4],
            sql_text=row[5],
            custom_attributes=row[6],
            input_table_ids=in_map.get(row[0], []),
            output_table_ids=out_map.get(row[0], []),
            input_table_names=[_format_table_label(tables[tid], dbs) for tid in in_map.get(row[0], [])],
            output_table_names=[_format_table_label(tables[tid], dbs) for tid in out_map.get(row[0], [])],
            version=row[7],
            created_at=row[8],
            updated_at=row[9],
        )
        for row in proc_rows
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


class _ProcessBrief(NamedTuple):
    id: int
    name: str
    process_type: str
    owner: Optional[str]


_EDGE_COLUMNS = (
    LineageEdge.id,
    LineageEdge.process_id,
    LineageEdge.table_id,
    LineageEdge.direction,
)


def _valid_edge_query():
    """有效血缘边查询：join 两端实体，自动排除已删除的表/任务（及残边）。"""
    return (
        select(*_EDGE_COLUMNS)
        .join(LineageProcess, LineageProcess.id == LineageEdge.process_id)
        .join(TableMeta, TableMeta.id == LineageEdge.table_id)
        .where(
            LineageProcess.is_deleted.is_(False),
            TableMeta.is_deleted.is_(False),
        )
    )


def _load_process_briefs(db: Session, process_ids: Set[int]) -> Dict[int, _ProcessBrief]:
    if not process_ids:
        return {}
    return {
        row[0]: _ProcessBrief(row[0], row[1], row[2], row[3])
        for row in db.execute(
            select(
                LineageProcess.id,
                LineageProcess.name,
                LineageProcess.process_type,
                LineageProcess.owner,
            ).where(LineageProcess.id.in_(process_ids))
        ).all()
    }


def _collect_center_subgraph(
    db: Session,
    center_table_id: int,
    *,
    downward: bool,
    max_steps: int,
) -> Tuple[Set[str], Dict[int, Tuple[int, int, int, str]]]:
    """沿二分图逐层展开中心表的 N 层血缘子图。

    每层只按 ``lineage_edge.table_id`` / ``lineage_edge.process_id`` 索引批量查当前前沿的边，
    不再把全库 3660 条边与 1360 个任务整体读入内存后再过滤。
    """
    included_nodes: Set[str] = {f"table:{center_table_id}"}
    edge_rows: Dict[int, Tuple[int, int, int, str]] = {}

    def _expand_tables(table_ids: Set[int]) -> Set[int]:
        # 下游：table -> process 是 input 边；上游：table <- process 是 output 边
        if not table_ids:
            return set()
        rows = db.execute(
            _valid_edge_query().where(
                LineageEdge.table_id.in_(table_ids),
                LineageEdge.direction == ("input" if downward else "output"),
            )
        ).all()
        process_ids: Set[int] = set()
        for row in rows:
            edge_rows[row[0]] = row
            included_nodes.add(f"process:{row[1]}")
            process_ids.add(row[1])
        return process_ids

    def _expand_processes(process_ids: Set[int]) -> Set[int]:
        # 下游：process -> table 是 output 边；上游：process <- table 是 input 边
        if not process_ids:
            return set()
        rows = db.execute(
            _valid_edge_query().where(
                LineageEdge.process_id.in_(process_ids),
                LineageEdge.direction == ("output" if downward else "input"),
            )
        ).all()
        table_ids: Set[int] = set()
        for row in rows:
            edge_rows[row[0]] = row
            included_nodes.add(f"table:{row[2]}")
            table_ids.add(row[2])
        return table_ids

    visited: Set[str] = {f"table:{center_table_id}"}
    frontier_tables: Set[int] = {center_table_id}
    frontier_processes: Set[int] = set()
    for _step in range(max_steps):
        # 表/任务二分图：表前沿只通向任务，任务前沿只通向表，每层只需一次索引查询
        reached_processes = _expand_tables(frontier_tables)
        reached_tables = _expand_processes(frontier_processes)
        frontier_tables = set()
        frontier_processes = set()
        for pid in reached_processes:
            nid = f"process:{pid}"
            if nid not in visited:
                visited.add(nid)
                frontier_processes.add(pid)
        for tid in reached_tables:
            nid = f"table:{tid}"
            if nid not in visited:
                visited.add(nid)
                frontier_tables.add(tid)
        if not frontier_tables and not frontier_processes:
            break
    return included_nodes, edge_rows


def get_lineage_graph(
    db: Session,
    *,
    table_id: Optional[int] = None,
    direction: str = "both",
    depth: int = 3,
) -> LineageGraphResponse:
    if table_id is None:
        # 全局血缘图：只投影连线与节点必需列，避免大字段（sql_text 等）全量实例化
        valid_edges = db.execute(_valid_edge_query().order_by(LineageEdge.id.asc())).all()
        included_nodes: Set[str] = set()
        for _eid, process_id, tid, _direction in valid_edges:
            included_nodes.add(f"table:{tid}")
            included_nodes.add(f"process:{process_id}")
    else:
        _ensure_table(db, table_id)
        max_steps = max(1, min(depth, 5)) * 2  # 每层血缘包含 table->process->table 两跳
        included_nodes = {f"table:{table_id}"}
        edge_rows: Dict[int, Tuple[int, int, int, str]] = {}
        if direction in ("both", "downstream"):
            nodes, rows = _collect_center_subgraph(
                db, table_id, downward=True, max_steps=max_steps
            )
            included_nodes |= nodes
            edge_rows.update(rows)
        if direction in ("both", "upstream"):
            nodes, rows = _collect_center_subgraph(
                db, table_id, downward=False, max_steps=max_steps
            )
            included_nodes |= nodes
            edge_rows.update(rows)
        # 按边 ID 排序，保证输出顺序稳定
        valid_edges = [edge_rows[k] for k in sorted(edge_rows)]

    included_table_ids = {
        int(nid.split(":", 1)[1]) for nid in included_nodes if nid.startswith("table:")
    }
    included_process_ids = {
        int(nid.split(":", 1)[1]) for nid in included_nodes if nid.startswith("process:")
    }
    tables, dbs, dss = _qualified_table_maps(db, included_table_ids)
    procs = _load_process_briefs(db, included_process_ids)

    # 仅对候选表（直接打标表 + 其下游闭包）计算有效标签，不再为每张上图表各跑一次传播 BFS；
    # 非候选表必然无有效标签，结果与原逐表推导一致。快照内部自带跨请求缓存。
    tags_by_table: Dict[int, List[object]] = {}
    if included_table_ids:
        snap = build_propagation_snapshot(db, include_columns=False)
        candidates = candidate_tagged_table_ids(snap)
        tags_by_table = {
            eid: get_effective_tags_for_table(snap, eid)
            for eid in included_table_ids
            if eid in candidates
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
    for eid, process_id, tid, edge_direction in valid_edges:
        if edge_direction == "input":
            src, dst = f"table:{tid}", f"process:{process_id}"
        else:
            src, dst = f"process:{process_id}", f"table:{tid}"
        graph_edges.append(
            LineageGraphEdge(
                id=f"edge:{eid}",
                source=src,
                target=dst,
                direction=edge_direction,
                edge_id=eid,
            )
        )

    return LineageGraphResponse(
        center_table_id=table_id,
        nodes=nodes,
        edges=graph_edges,
    )
