"""为性能基准表随机生成表级血缘（lineage_process + lineage_edge）。

数据特征：
- 只使用 6 个 `*_bench` 性能测试数据源下的表（表 ID 1..10000，名称带数仓分层前缀），
  不触碰演示数据里的 10 个血缘任务与其真实业务链路；
- 按「源表(t_*) → ODS → DWD → DIM / DWS → ADS」的层次生成有向无环图，
  每个 Process 有 1~2 个输入表、1~2 个输出表（DWS 任务可额外带一个 DIM 输入）；
- 生成结果完全确定（固定随机种子 + 顺序编号），重复执行幂等；`--reset` 只清空
  本脚本写入的 `lbench_` 任务及其连线。

从 backend 目录执行：
  cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/seed_lineage_data.py --dry-run
  cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/seed_lineage_data.py --reset
"""

from __future__ import annotations

import argparse
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from sqlalchemy import delete, func, insert, select
from sqlalchemy.engine import Connection, Engine

from app.core.config import normalize_db_url, settings
from app.db.session import engine as app_engine
from app.models.datasource import DatabaseMeta, DataSource
from app.models.lineage import LineageEdge, LineageProcess
from app.models.table_meta import TableMeta

PREFIX = "lbench_"
DATASET = "atlas-lineage-bench"

LAYER_ORDER = ("src", "ods", "dwd", "dim", "dws", "ads")
LAYER_PREFIX = {
    "src": "t_",
    "ods": "ods_",
    "dwd": "dwd_",
    "dim": "dim_",
    "dws": "dws_",
    "ads": "ads_",
}

# 每层的任务类型：贴源抽取用 etl / spark，汇总用 sql，看板用 bi。
PROCESS_TYPES = {
    "src_to_ods": "etl",
    "ods_to_dwd": "spark",
    "dwd_to_dim": "sql",
    "dwd_to_dws": "sql",
    "dws_to_ads": "bi",
}


@dataclass(frozen=True)
class TableRef:
    id: int
    name: str
    owner: Optional[str]
    database: str
    data_source: str
    source_type: str
    layer: str
    domain: str


@dataclass
class ProcessSpec:
    name: str
    process_type: str
    owner: Optional[str]
    description: str
    sql_text: str
    stage: str
    inputs: List[int]
    outputs: List[int]

    @property
    def custom_attributes(self) -> Dict[str, str]:
        return {"dataset": DATASET, "stage": self.stage, "generator": "seed_lineage_data.py"}


def _layer_of(name: str) -> Optional[str]:
    for layer in LAYER_ORDER:
        if name.startswith(LAYER_PREFIX[layer]):
            return layer
    return None


def _domain_of(name: str) -> str:
    parts = name.split("_")
    return parts[1] if len(parts) > 1 else parts[0]


def _load_tables(conn: Connection) -> Dict[str, List[TableRef]]:
    """加载 6 个性能基准数据源下的表，按数仓分层分组。"""
    bench_ds_ids = [
        row[0]
        for row in conn.execute(select(DataSource.id, DataSource.name)).all()
        if str(row[1]).endswith("_bench")
    ]
    if not bench_ds_ids:
        return {layer: [] for layer in LAYER_ORDER}

    rows = conn.execute(
        select(
            TableMeta.id,
            TableMeta.name,
            TableMeta.owner,
            DatabaseMeta.name,
            DataSource.name,
            DataSource.source_type,
            DataSource.id,
        )
        .select_from(TableMeta)
        .join(DatabaseMeta, DatabaseMeta.id == TableMeta.database_id)
        .join(DataSource, DataSource.id == DatabaseMeta.data_source_id)
        .where(TableMeta.is_deleted.is_(False), DataSource.id.in_(bench_ds_ids))
        .order_by(TableMeta.id.asc())
    ).all()

    pools: Dict[str, List[TableRef]] = {layer: [] for layer in LAYER_ORDER}
    for tid, name, owner, db_name, ds_name, source_type, _ds_id in rows:
        layer = _layer_of(str(name))
        if layer is None:
            continue
        pools[layer].append(
            TableRef(
                id=int(tid),
                name=str(name),
                owner=owner,
                database=str(db_name),
                data_source=str(ds_name),
                source_type=str(source_type),
                layer=layer,
                domain=_domain_of(str(name)),
            )
        )
    return pools


def _pick_inputs(
    rng: random.Random,
    pool: Sequence[TableRef],
    domain: str,
    count: int,
) -> List[TableRef]:
    """优先选同业务域（表名第二段）的表，域内不足时回落到整层池。"""
    same = [t for t in pool if t.domain == domain]
    candidates = same if len(same) >= count else list(pool)
    if len(candidates) < count:
        count = len(candidates)
    return rng.sample(candidates, count)


def _build_processes(
    pools: Dict[str, List[TableRef]],
    rng: random.Random,
    args: argparse.Namespace,
) -> List[ProcessSpec]:
    seq = 0
    specs: List[ProcessSpec] = []

    def next_name(stage: str) -> str:
        nonlocal seq
        seq += 1
        return f"{PREFIX}{stage}_{seq:05d}"

    def emit(stage: str, outputs: Sequence[TableRef], inputs: Sequence[TableRef]) -> None:
        out_names = "、".join(t.name for t in outputs)
        in_names = "、".join(t.name for t in inputs)
        label = {
            "src_to_ods": "贴源同步",
            "ods_to_dwd": "明细清洗",
            "dwd_to_dim": "维度构建",
            "dwd_to_dws": "汇总聚合",
            "dws_to_ads": "看板同步",
        }[stage]
        specs.append(
            ProcessSpec(
                name=next_name(stage),
                process_type=PROCESS_TYPES[stage],
                owner=outputs[0].owner or inputs[0].owner,
                description=f"性能基准血缘（{label}）：{in_names} → {out_names}",
                sql_text=(
                    f"-- 由 seed_lineage_data.py 生成的{label}任务\n"
                    f"INSERT OVERWRITE TABLE {outputs[0].name}\n"
                    f"SELECT * FROM {inputs[0].name}"
                    + "".join(f"\nJOIN {t.name} ON 1 = 1" for t in inputs[1:])
                    + ";"
                ),
                stage=stage,
                inputs=[t.id for t in inputs],
                outputs=[t.id for t in outputs],
            )
        )

    # 1) 源表 -> ODS
    ods_pool = pools["ods"]
    src_pool = pools["src"]
    if ods_pool and src_pool:
        for ods in rng.sample(ods_pool, min(args.src_to_ods, len(ods_pool))):
            count = 2 if rng.random() < 0.6 else 1
            inputs = _pick_inputs(rng, src_pool, ods.domain, count)
            if inputs:
                emit("src_to_ods", [ods], inputs)

    # 2) ODS -> DWD
    dwd_pool = pools["dwd"]
    if dwd_pool and ods_pool:
        for dwd in rng.sample(dwd_pool, min(args.ods_to_dwd, len(dwd_pool))):
            count = 2 if rng.random() < 0.5 else 1
            inputs = _pick_inputs(rng, ods_pool, dwd.domain, count)
            if inputs:
                emit("ods_to_dwd", [dwd], inputs)

    # 3) DWD -> DIM
    dim_pool = pools["dim"]
    if dim_pool and dwd_pool:
        for dim in rng.sample(dim_pool, min(args.dwd_to_dim, len(dim_pool))):
            count = 2 if rng.random() < 0.4 else 1
            inputs = _pick_inputs(rng, dwd_pool, dim.domain, count)
            if inputs:
                emit("dwd_to_dim", [dim], inputs)

    # 4) DWD (+DIM) -> DWS
    dws_pool = pools["dws"]
    if dws_pool and dwd_pool:
        for dws in rng.sample(dws_pool, min(args.dwd_to_dws, len(dws_pool))):
            count = 2 if rng.random() < 0.5 else 1
            inputs = _pick_inputs(rng, dwd_pool, dws.domain, count)
            if not inputs:
                continue
            if dim_pool and rng.random() < 0.6:
                dims = _pick_inputs(rng, dim_pool, dws.domain, 1)
                if dims:
                    inputs = inputs + dims
            emit("dwd_to_dws", [dws], inputs)

    # 5) DWS -> ADS（15% 的任务一次产出两张看板表）
    ads_pool = pools["ads"]
    if ads_pool and dws_pool:
        for ads in rng.sample(ads_pool, min(args.dws_to_ads, len(ads_pool))):
            count = 2 if rng.random() < 0.5 else 1
            inputs = _pick_inputs(rng, dws_pool, ads.domain, count)
            if not inputs:
                continue
            outputs = [ads]
            if rng.random() < 0.15:
                others = [t for t in ads_pool if t.id != ads.id and t.domain == ads.domain]
                if others:
                    outputs.append(rng.choice(others))
            emit("dws_to_ads", outputs, inputs)

    return specs


def _count_existing(conn: Connection) -> Tuple[int, int]:
    proc_count = int(
        conn.execute(
            select(func.count(LineageProcess.id)).where(LineageProcess.name.like(f"{PREFIX}%"))
        ).scalar_one()
    )
    edge_count = int(
        conn.execute(
            select(func.count(LineageEdge.id)).where(
                LineageEdge.process_id.in_(
                    select(LineageProcess.id).where(LineageProcess.name.like(f"{PREFIX}%"))
                )
            )
        ).scalar_one()
    )
    return proc_count, edge_count


def _reset(conn: Connection) -> Tuple[int, int]:
    proc_ids = [
        row[0]
        for row in conn.execute(
            select(LineageProcess.id).where(LineageProcess.name.like(f"{PREFIX}%"))
        ).all()
    ]
    if not proc_ids:
        return 0, 0
    edge_count = int(
        conn.execute(delete(LineageEdge).where(LineageEdge.process_id.in_(proc_ids))).rowcount or 0
    )
    proc_count = int(
        conn.execute(delete(LineageProcess).where(LineageProcess.id.in_(proc_ids))).rowcount or 0
    )
    return proc_count, edge_count


def _insert(conn: Connection, specs: Sequence[ProcessSpec]) -> Tuple[int, int]:
    max_proc_id = int(
        conn.execute(select(func.coalesce(func.max(LineageProcess.id), 0))).scalar_one()
    )
    max_edge_id = int(conn.execute(select(func.coalesce(func.max(LineageEdge.id), 0))).scalar_one())

    proc_rows: List[Dict[str, object]] = []
    edge_rows: List[Dict[str, object]] = []
    edge_id = max_edge_id
    for offset, spec in enumerate(specs, start=1):
        proc_id = max_proc_id + offset
        proc_rows.append(
            {
                "id": proc_id,
                "name": spec.name,
                "process_type": spec.process_type,
                "owner": spec.owner,
                "description": spec.description,
                "sql_text": spec.sql_text,
                "custom_attributes": spec.custom_attributes,
                "is_deleted": False,
                "uniq_slot": 0,
                "version": 1,
            }
        )
        for table_id in spec.inputs:
            edge_id += 1
            edge_rows.append(
                {"id": edge_id, "direction": "input", "process_id": proc_id, "table_id": table_id}
            )
        for table_id in spec.outputs:
            edge_id += 1
            edge_rows.append(
                {"id": edge_id, "direction": "output", "process_id": proc_id, "table_id": table_id}
            )

    if proc_rows:
        conn.execute(insert(LineageProcess.__table__), proc_rows)
    if edge_rows:
        conn.execute(insert(LineageEdge.__table__), edge_rows)
    return len(proc_rows), len(edge_rows)


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="为性能基准表随机生成表级血缘")
    parser.add_argument("--src-to-ods", type=int, default=250, help="源表→ODS 的 Process 数")
    parser.add_argument("--ods-to-dwd", type=int, default=400, help="ODS→DWD 的 Process 数")
    parser.add_argument("--dwd-to-dim", type=int, default=50, help="DWD→DIM 的 Process 数")
    parser.add_argument("--dwd-to-dws", type=int, default=350, help="DWD(+DIM)→DWS 的 Process 数")
    parser.add_argument("--dws-to-ads", type=int, default=300, help="DWS→ADS 的 Process 数")
    parser.add_argument("--seed", type=int, default=20261220, help="随机种子（默认 20261220）")
    parser.add_argument("--reset", action="store_true", help="先清空 lbench_ 血缘任务与连线再重建")
    parser.add_argument("--dry-run", action="store_true", help="只打印生成计划，不写数据库")
    parser.add_argument("--target-url", default=None, help="目标数据库连接串（默认取 config.yaml）")
    args = parser.parse_args(argv)
    for name in ("src_to_ods", "ods_to_dwd", "dwd_to_dim", "dwd_to_dws", "dws_to_ads"):
        if getattr(args, name) < 0:
            parser.error(f"--{name.replace('_', '-')} 不能为负数")
    return args


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    url = normalize_db_url(args.target_url or settings.database.url)
    engine: Engine = app_engine if args.target_url is None else None  # type: ignore[assignment]
    if engine is None:
        from sqlalchemy import create_engine

        engine = create_engine(url)

    rng = random.Random(args.seed)
    with engine.connect() as conn:
        pools = _load_tables(conn)
        sizes = {layer: len(pools[layer]) for layer in LAYER_ORDER}
        print(f"[lineage-seed] 基准表池：{sizes}")

        specs = _build_processes(pools, rng, args)
        proc_count = len(specs)
        edge_count = sum(len(s.inputs) + len(s.outputs) for s in specs)
        print(
            f"[lineage-seed] 规划：{proc_count} 个血缘任务 / {edge_count} 条连线"
            f"（seed={args.seed}）"
        )
        if args.dry_run:
            for spec in specs[:5]:
                print(f"  {spec.name} [{spec.process_type}] in={spec.inputs} out={spec.outputs}")
            print("  ...")
            return 0

        existing_procs, existing_edges = _count_existing(conn)
        if args.reset and (existing_procs or existing_edges):
            deleted_procs, deleted_edges = _reset(conn)
            conn.commit()
            print(f"[lineage-seed] 已清空 {deleted_procs} 个血缘任务 / {deleted_edges} 条连线")
        elif existing_procs:
            print(
                f"[lineage-seed] 已存在 {existing_procs} 个 {PREFIX}* 任务 / "
                f"{existing_edges} 条连线，如需重建请加 --reset"
            )
            return 0

        inserted_procs, inserted_edges = _insert(conn, specs)
        conn.commit()
        print(f"[lineage-seed] 已写入 {inserted_procs} 个血缘任务 / {inserted_edges} 条连线")

        left = [s.name for s in specs if not s.inputs or not s.outputs]
        if left:
            print(f"[lineage-seed] 异常任务（缺输入或输出）：{left[:5]}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
