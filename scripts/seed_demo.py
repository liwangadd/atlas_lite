"""幂等演示数据种子脚本：在执行 Alembic 迁移后调用。"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.access import IpRoleBinding
from app.models.audit import AuditLog
from app.models.classification import BlockedPropagation, Classification, EntityClassification
from app.models.datasource import DatabaseMeta, DataSource
from app.models.glossary import EntityTermLink, GlossaryCategory, GlossaryTerm
from app.models.lineage import LineageEdge, LineageProcess
from app.models.table_meta import ColumnMeta, TableMeta
from app.models.user_pref import FavoriteAsset, SavedSearch


def _get_or_create_binding(db, ip_address: str, role: str, remark: str) -> IpRoleBinding:
    row = db.execute(
        select(IpRoleBinding).where(IpRoleBinding.ip_address == ip_address)
    ).scalar_one_or_none()
    if row is None:
        row = IpRoleBinding(ip_address=ip_address, role=role, remark=remark)
        db.add(row)
        db.flush()
    return row


def _get_or_create_ds(db, name: str, source_type: str, **kwargs) -> DataSource:
    ds = db.execute(select(DataSource).where(DataSource.name == name)).scalar_one_or_none()
    if ds is None:
        ds = DataSource(name=name, source_type=source_type, **kwargs)
        db.add(ds)
        db.flush()
    return ds


def _get_or_create_db(db, ds_id: int, name: str, **kwargs) -> DatabaseMeta:
    dm = db.execute(
        select(DatabaseMeta).where(DatabaseMeta.data_source_id == ds_id, DatabaseMeta.name == name)
    ).scalar_one_or_none()
    if dm is None:
        dm = DatabaseMeta(data_source_id=ds_id, name=name, **kwargs)
        db.add(dm)
        db.flush()
    return dm


def _get_or_create_table(db, db_id: int, name: str, columns: list[dict], **kwargs) -> TableMeta:
    t = db.execute(
        select(TableMeta).where(TableMeta.database_id == db_id, TableMeta.name == name)
    ).scalar_one_or_none()
    if t is None:
        t = TableMeta(database_id=db_id, name=name, **kwargs)
        db.add(t)
        db.flush()
        for idx, c in enumerate(columns, start=1):
            db.add(ColumnMeta(table_id=t.id, ordinal_position=idx, **c))
        db.flush()
    return t


def _get_or_create_cls(db, name: str, **kwargs) -> Classification:
    c = db.execute(select(Classification).where(Classification.name == name)).scalar_one_or_none()
    if c is None:
        c = Classification(name=name, **kwargs)
        db.add(c)
        db.flush()
    return c


def _ensure_tag(db, entity_type: str, entity_id: int, cls_id: int, **kwargs) -> None:
    ex = db.execute(
        select(EntityClassification).where(
            EntityClassification.entity_type == entity_type,
            EntityClassification.entity_id == entity_id,
            EntityClassification.classification_id == cls_id,
        )
    ).scalar_one_or_none()
    if ex is None:
        db.add(
            EntityClassification(
                entity_type=entity_type,
                entity_id=entity_id,
                classification_id=cls_id,
                created_by="admin",
                **kwargs,
            )
        )


def _ensure_block(
    db,
    entity_type: str,
    entity_id: int,
    cls_id: int,
    src_type: str,
    src_id: int,
    reason: str,
    created_by: str = "127.0.0.1",
) -> None:
    ex = db.execute(
        select(BlockedPropagation).where(
            BlockedPropagation.entity_type == entity_type,
            BlockedPropagation.entity_id == entity_id,
            BlockedPropagation.classification_id == cls_id,
            BlockedPropagation.source_entity_type == src_type,
            BlockedPropagation.source_entity_id == src_id,
        )
    ).scalar_one_or_none()
    if ex is None:
        db.add(
            BlockedPropagation(
                entity_type=entity_type,
                entity_id=entity_id,
                classification_id=cls_id,
                source_entity_type=src_type,
                source_entity_id=src_id,
                reason=reason,
                created_by=created_by,
            )
        )


def _get_or_create_proc(db, name: str, in_tables: list[TableMeta], out_tables: list[TableMeta], **kwargs) -> LineageProcess:
    p = db.execute(select(LineageProcess).where(LineageProcess.name == name)).scalar_one_or_none()
    if p is None:
        p = LineageProcess(name=name, **kwargs)
        db.add(p)
        db.flush()
        for t in in_tables:
            db.add(LineageEdge(process_id=p.id, table_id=t.id, direction="input"))
        for t in out_tables:
            db.add(LineageEdge(process_id=p.id, table_id=t.id, direction="output"))
        db.flush()
    return p


def _get_or_create_gcat(db, name: str, parent_id=None, description: str = "") -> GlossaryCategory:
    pkey = parent_id or 0
    c = db.execute(
        select(GlossaryCategory).where(
            GlossaryCategory.parent_key == pkey, GlossaryCategory.name == name
        )
    ).scalar_one_or_none()
    if c is None:
        c = GlossaryCategory(name=name, parent_id=parent_id, parent_key=pkey, description=description)
        db.add(c)
        db.flush()
    return c


def _get_or_create_term(db, category_id: int, name: str, **kwargs) -> GlossaryTerm:
    t = db.execute(
        select(GlossaryTerm).where(GlossaryTerm.category_id == category_id, GlossaryTerm.name == name)
    ).scalar_one_or_none()
    if t is None:
        t = GlossaryTerm(category_id=category_id, name=name, **kwargs)
        db.add(t)
        db.flush()
    return t


def _ensure_term_link(
    db,
    term_id: int,
    entity_type: str,
    entity_id: int,
    created_by: str = "127.0.0.1",
) -> None:
    ex = db.execute(
        select(EntityTermLink).where(
            EntityTermLink.term_id == term_id,
            EntityTermLink.entity_type == entity_type,
            EntityTermLink.entity_id == entity_id,
        )
    ).scalar_one_or_none()
    if ex is None:
        db.add(
            EntityTermLink(
                term_id=term_id,
                entity_type=entity_type,
                entity_id=entity_id,
                created_by=created_by,
            )
        )


def _get_table(db, database_id: int, name: str) -> TableMeta:
    return db.execute(
        select(TableMeta).where(TableMeta.database_id == database_id, TableMeta.name == name)
    ).scalar_one()


def _get_column(db, table_id: int, name: str) -> ColumnMeta:
    return db.execute(
        select(ColumnMeta).where(ColumnMeta.table_id == table_id, ColumnMeta.name == name)
    ).scalar_one()


def _ensure_column_details(
    db,
    table_id: int,
    name: str,
    *,
    description: Optional[str] = None,
    remark: Optional[str] = None,
) -> None:
    """幂等补全字段说明与备注，便于演示长文本折叠展示。"""
    col = _get_column(db, table_id, name)
    if description and not col.description:
        col.description = description
    if remark and not col.remark:
        col.remark = remark


def _ensure_favorite(db, client_ip: str, entity_type: str, entity_id: int, note: str) -> None:
    ex = db.execute(
        select(FavoriteAsset).where(
            FavoriteAsset.client_ip == client_ip,
            FavoriteAsset.entity_type == entity_type,
            FavoriteAsset.entity_id == entity_id,
        )
    ).scalar_one_or_none()
    if ex is None:
        db.add(
            FavoriteAsset(
                client_ip=client_ip,
                entity_type=entity_type,
                entity_id=entity_id,
                note=note,
            )
        )


def _ensure_saved_search(
    db, client_ip: str, name: str, keyword: str, filters_json: dict
) -> None:
    ex = db.execute(
        select(SavedSearch).where(SavedSearch.client_ip == client_ip, SavedSearch.name == name)
    ).scalar_one_or_none()
    if ex is None:
        db.add(
            SavedSearch(
                client_ip=client_ip,
                name=name,
                keyword=keyword,
                filters_json=filters_json,
            )
        )


def _ensure_audit(
    db,
    *,
    actor_id: int,
    actor_name: str,
    action: str,
    entity_type: str,
    entity_id: int,
    entity_label: str,
    summary: str,
    changes: Optional[list] = None,
    minutes_ago: int = 0,
) -> None:
    ex = db.execute(
        select(AuditLog).where(
            AuditLog.action == action,
            AuditLog.entity_type == entity_type,
            AuditLog.entity_id == entity_id,
            AuditLog.summary == summary,
        )
    ).scalar_one_or_none()
    if ex is None:
        db.add(
            AuditLog(
                actor_id=actor_id,
                actor_name=actor_name,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                entity_label=entity_label,
                summary=summary,
                changes=changes,
                created_at=datetime.now() - timedelta(minutes=minutes_ago),
            )
        )


def _seed_review_dataset(
    db, *, admin: IpRoleBinding, steward: IpRoleBinding, viewer: IpRoleBinding
) -> None:
    """补充跨数据源审阅数据集：CRM / 实时数仓 / 财务，覆盖目录、搜索、血缘、标签、术语、审计与工作区。"""
    c_sec = _get_or_create_cls(db, "安全分级")
    c_pii = _get_or_create_cls(db, "PII敏感")
    c_conf = _get_or_create_cls(db, "核心机密")
    c_pub = _get_or_create_cls(db, "公开数据")
    c_trade = _get_or_create_cls(db, "交易域")
    c_user_dom = _get_or_create_cls(db, "用户域")

    c_quality = _get_or_create_cls(
        db,
        "质量分级",
        color="slate",
        description="按 SLA 时效与产出质量划分的数据治理等级",
    )
    c_sla1 = _get_or_create_cls(
        db,
        "SLA 一级",
        color="orange",
        parent_id=c_quality.id,
        description="每日 07:00 前必须产出，延误触发 P0 告警",
        attribute_defs=[
            {"name": "sla_hour", "type": "string", "required": False},
            {"name": "alert_channel", "type": "string", "required": False},
        ],
    )
    c_sla2 = _get_or_create_cls(
        db,
        "SLA 二级",
        color="cyan",
        parent_id=c_quality.id,
        description="每日 09:00 前产出，延误触发 P1 告警",
    )
    c_fin = _get_or_create_cls(
        db,
        "财务敏感",
        color="indigo",
        parent_id=c_sec.id,
        description="总账凭证、科目余额等财务核算敏感数据",
    )

    base_dbs = {d.name: d for d in db.execute(select(DatabaseMeta)).scalars().all()}
    db_trade = base_dbs["trade_core"]
    db_ods = base_dbs["ods"]
    db_dwd = base_dbs["dwd"]
    db_dws = base_dbs["dws"]

    # 1) 数据源与数据库：补充 PostgreSQL / StarRocks / Oracle 三种类型
    ds_crm = _get_or_create_ds(
        db,
        "prod_pg_crm",
        "postgresql",
        cluster_name="prod-sh-b",
        host="pg-crm.internal",
        port=5432,
        owner="王敏",
        description="客户关系管理 CRM 生产库",
        custom_attributes={"env": "production", "sla": "P1", "region": "cn-shanghai"},
    )
    ds_rt = _get_or_create_ds(
        db,
        "ods_starrocks",
        "starrocks",
        cluster_name="sr-realtime-01",
        host="sr-realtime.internal",
        port=9030,
        owner="赵磊",
        description="实时分析型数仓 StarRocks 集群",
        custom_attributes={"env": "production", "query_engine": "starrocks"},
    )
    ds_fin = _get_or_create_ds(
        db,
        "erp_oracle_fin",
        "oracle",
        cluster_name="erp-sh-01",
        host="oracle-erp.internal",
        port=1521,
        owner="周洁",
        description="财务 ERP 总账与核算主库",
        custom_attributes={"env": "production", "compliance": "SOX"},
    )

    db_crm = _get_or_create_db(
        db,
        ds_crm.id,
        "crm_core",
        display_name="CRM 核心库",
        owner="王敏",
        description="客户主档、会员等级与销售线索事务数据",
    )
    db_rt = _get_or_create_db(
        db,
        ds_rt.id,
        "rt_dw",
        display_name="实时数仓层",
        owner="赵磊",
        description="实时指标与看板物化视图",
    )
    db_fin = _get_or_create_db(
        db,
        ds_fin.id,
        "fin_ledger",
        display_name="财务总账库",
        owner="周洁",
        description="总账凭证、科目余额与财务报表数据",
    )

    # 2) CRM（PostgreSQL）表
    t_customer = _get_or_create_table(
        db,
        db_crm.id,
        "customer_profile",
        display_name="客户主档案表",
        table_type="table",
        owner="王敏",
        description="CRM 客户主档，涵盖实名信息、联系方式与会员等级",
        row_count_estimate=2150000,
        storage_format="Heap",
        custom_attributes={"tier": "gold", "contains_pii": "true", "sync_freq": "5min"},
        ddl_sql=(
            "CREATE TABLE crm_core.customer_profile (\n"
            "  customer_id BIGINT NOT NULL COMMENT '客户唯一ID',\n"
            "  full_name VARCHAR(64) NOT NULL COMMENT '客户姓名',\n"
            "  id_card_no VARCHAR(32) COMMENT '身份证号',\n"
            "  mobile VARCHAR(20) NOT NULL COMMENT '手机号',\n"
            "  email VARCHAR(128) COMMENT '邮箱',\n"
            "  city VARCHAR(64) COMMENT '常驻城市',\n"
            "  member_level VARCHAR(32) COMMENT '会员等级编码',\n"
            "  register_at TIMESTAMP NOT NULL COMMENT '注册时间',\n"
            "  updated_at TIMESTAMP NOT NULL COMMENT '最近更新时间',\n"
            "  PRIMARY KEY (customer_id)\n"
            ");"
        ),
        columns=[
            {"name": "customer_id", "data_type": "bigint", "comment": "客户唯一ID", "is_primary_key": True, "is_nullable": False},
            {"name": "full_name", "data_type": "varchar(64)", "comment": "客户姓名（脱敏展示）", "is_nullable": False},
            {"name": "id_card_no", "data_type": "varchar(32)", "comment": "身份证号（敏感）", "is_nullable": True},
            {"name": "mobile", "data_type": "varchar(20)", "comment": "手机号", "is_nullable": False},
            {"name": "email", "data_type": "varchar(128)", "comment": "邮箱", "is_nullable": True},
            {"name": "city", "data_type": "varchar(64)", "comment": "常驻城市", "is_nullable": True},
            {"name": "member_level", "data_type": "varchar(32)", "comment": "会员等级编码", "is_nullable": True},
            {"name": "register_at", "data_type": "timestamp", "comment": "注册时间", "is_nullable": False},
            {"name": "updated_at", "data_type": "timestamp", "comment": "最近更新时间", "is_nullable": False},
        ],
    )
    t_member = _get_or_create_table(
        db,
        db_crm.id,
        "member_level",
        display_name="会员等级表",
        table_type="table",
        owner="王敏",
        description="会员等级与权益折扣配置表",
        row_count_estimate=12,
        storage_format="Heap",
        custom_attributes={"tier": "gold", "maintain": "crm"},
        columns=[
            {"name": "level_code", "data_type": "varchar(32)", "comment": "会员等级编码", "is_primary_key": True, "is_nullable": False},
            {"name": "level_name", "data_type": "varchar(64)", "comment": "会员等级名称", "is_nullable": False},
            {"name": "discount_rate", "data_type": "decimal(4,2)", "comment": "权益折扣率", "is_nullable": False},
            {"name": "min_gmv", "data_type": "decimal(16,2)", "comment": "升级所需累计成交额", "is_nullable": False},
            {"name": "description", "data_type": "varchar(255)", "comment": "等级权益说明", "is_nullable": True},
        ],
    )
    t_lead = _get_or_create_table(
        db,
        db_crm.id,
        "sales_lead",
        display_name="销售线索表",
        table_type="table",
        owner="王敏",
        description="市场活动线索与销售跟进记录",
        row_count_estimate=380000,
        storage_format="Heap",
        custom_attributes={"tier": "silver", "retention_days": "730"},
        columns=[
            {"name": "lead_id", "data_type": "bigint", "comment": "线索ID", "is_primary_key": True, "is_nullable": False},
            {"name": "customer_id", "data_type": "bigint", "comment": "关联客户ID", "is_nullable": True},
            {"name": "source_channel", "data_type": "varchar(64)", "comment": "线索来源渠道", "is_nullable": True},
            {"name": "status", "data_type": "varchar(32)", "comment": "线索跟进状态", "is_nullable": False},
            {"name": "owner_name", "data_type": "varchar(64)", "comment": "线索负责人", "is_nullable": True},
            {"name": "created_at", "data_type": "timestamp", "comment": "线索创建时间", "is_nullable": False},
        ],
    )
    t_v360 = _get_or_create_table(
        db,
        db_crm.id,
        "v_customer_360",
        display_name="客户 360 视图",
        table_type="view",
        owner="王敏",
        description="整合客户主档、会员等级与最近成交的客户 360 视图",
        row_count_estimate=2150000,
        storage_format="VIEW",
        custom_attributes={"tier": "gold", "refresh": "realtime"},
        columns=[
            {"name": "customer_id", "data_type": "bigint", "comment": "客户唯一ID", "is_nullable": True},
            {"name": "full_name", "data_type": "varchar(64)", "comment": "客户姓名", "is_nullable": True},
            {"name": "city", "data_type": "varchar(64)", "comment": "常驻城市", "is_nullable": True},
            {"name": "member_level", "data_type": "varchar(64)", "comment": "会员等级名称", "is_nullable": True},
            {"name": "total_gmv", "data_type": "decimal(16,2)", "comment": "累计成交金额", "is_nullable": True},
            {"name": "last_order_at", "data_type": "timestamp", "comment": "最近成交时间", "is_nullable": True},
        ],
    )

    # 3) Hive 贴源 / 明细 / 汇总层，承接 CRM 客户链路
    t_ods_customer = _get_or_create_table(
        db,
        db_ods.id,
        "ods_customer_df",
        display_name="客户全量贴源表",
        table_type="external",
        owner="林数据",
        description="每日全量同步自 prod_pg_crm.crm_core.customer_profile",
        row_count_estimate=2150000,
        storage_format="PARQUET",
        custom_attributes={"tier": "silver", "sla_hour": "07:00"},
        columns=[
            {"name": "customer_id", "data_type": "bigint", "comment": "客户唯一ID", "is_primary_key": True, "is_nullable": False},
            {"name": "full_name", "data_type": "string", "comment": "客户姓名", "is_nullable": False},
            {"name": "id_card_no", "data_type": "string", "comment": "身份证号（敏感）", "is_nullable": True},
            {"name": "mobile", "data_type": "string", "comment": "手机号", "is_nullable": False},
            {"name": "email", "data_type": "string", "comment": "邮箱", "is_nullable": True},
            {"name": "city", "data_type": "string", "comment": "常驻城市", "is_nullable": True},
            {"name": "member_level", "data_type": "string", "comment": "会员等级编码", "is_nullable": True},
            {"name": "register_at", "data_type": "timestamp", "comment": "注册时间", "is_nullable": False},
            {"name": "dt", "data_type": "string", "comment": "分区日期 yyyy-MM-dd", "is_partition_key": True, "is_nullable": False},
        ],
    )
    t_dwd_customer = _get_or_create_table(
        db,
        db_dwd.id,
        "dwd_customer_profile_di",
        display_name="客户档案明细宽表",
        table_type="table",
        owner="林数据",
        description="关联会员等级并完成手机号/邮箱脱敏的客户明细宽表",
        row_count_estimate=2100000,
        storage_format="PARQUET",
        custom_attributes={"tier": "silver", "sla_hour": "07:30"},
        columns=[
            {"name": "customer_id", "data_type": "bigint", "comment": "客户唯一ID", "is_primary_key": True, "is_nullable": False},
            {"name": "full_name", "data_type": "string", "comment": "客户姓名", "is_nullable": False},
            {"name": "mobile_masked", "data_type": "string", "comment": "脱敏手机号", "is_nullable": False},
            {"name": "email_masked", "data_type": "string", "comment": "脱敏邮箱", "is_nullable": True},
            {"name": "city", "data_type": "string", "comment": "常驻城市", "is_nullable": True},
            {"name": "member_level_name", "data_type": "string", "comment": "会员等级名称", "is_nullable": True},
            {"name": "discount_rate", "data_type": "decimal(4,2)", "comment": "权益折扣率", "is_nullable": True},
            {"name": "order_cnt", "data_type": "bigint", "comment": "近 30 天成交订单数", "is_nullable": False},
            {"name": "total_gmv", "data_type": "decimal(16,2)", "comment": "近 30 天成交金额", "is_nullable": False},
            {"name": "last_order_at", "data_type": "timestamp", "comment": "最近成交时间", "is_nullable": True},
            {"name": "dt", "data_type": "string", "comment": "统计日期", "is_partition_key": True, "is_nullable": False},
        ],
    )
    t_dws_customer = _get_or_create_table(
        db,
        db_dws.id,
        "dws_customer_value_daily",
        display_name="客户价值日汇总表",
        table_type="table",
        owner="林数据",
        description="按会员等级与日期汇总的客户价值与订单贡献（已聚合去标识化）",
        row_count_estimate=640000,
        storage_format="ORC",
        custom_attributes={"tier": "silver", "sla_hour": "08:00"},
        columns=[
            {"name": "dt", "data_type": "string", "comment": "统计日期", "is_primary_key": True, "is_nullable": False},
            {"name": "member_level", "data_type": "string", "comment": "会员等级", "is_primary_key": True, "is_nullable": False},
            {"name": "customer_cnt", "data_type": "bigint", "comment": "客户数", "is_nullable": False},
            {"name": "order_cnt", "data_type": "bigint", "comment": "成交订单数", "is_nullable": False},
            {"name": "total_gmv", "data_type": "decimal(16,2)", "comment": "成交总额", "is_nullable": False},
            {"name": "avg_order_amount", "data_type": "decimal(12,2)", "comment": "平均客单价", "is_nullable": False},
            {"name": "repurchase_rate", "data_type": "decimal(6,4)", "comment": "会员复购率", "is_nullable": True},
        ],
    )

    # 4) StarRocks 应用层
    t_ads_member = _get_or_create_table(
        db,
        db_rt.id,
        "ads_member_growth_dashboard",
        display_name="会员增长看板宽表",
        table_type="materialized_view",
        owner="赵磊",
        description="面向会员增长看板的会员规模、活跃与复购指标",
        row_count_estimate=3650,
        storage_format="OLAP",
        custom_attributes={"tier": "gold", "refresh": "5min"},
        columns=[
            {"name": "stat_date", "data_type": "Date", "comment": "统计日期", "is_primary_key": True, "is_nullable": False},
            {"name": "member_level", "data_type": "String", "comment": "会员等级", "is_primary_key": True, "is_nullable": False},
            {"name": "new_members", "data_type": "bigint", "comment": "新增会员数", "is_nullable": False},
            {"name": "active_members", "data_type": "bigint", "comment": "活跃会员数", "is_nullable": False},
            {"name": "repurchase_rate", "data_type": "Decimal(6,4)", "comment": "会员复购率", "is_nullable": True},
            {"name": "gmv", "data_type": "Decimal(16,2)", "comment": "GMV 金额", "is_nullable": False},
        ],
    )

    # 5) Oracle 财务表
    t_gl_voucher = _get_or_create_table(
        db,
        db_fin.id,
        "gl_voucher",
        display_name="记账凭证表",
        table_type="table",
        owner="周洁",
        description="财务总账记账凭证分录，按会计期间归集",
        row_count_estimate=5200000,
        storage_format="Oracle Heap",
        custom_attributes={"compliance": "SOX", "period": "monthly"},
        columns=[
            {"name": "voucher_id", "data_type": "bigint", "comment": "凭证分录ID", "is_primary_key": True, "is_nullable": False},
            {"name": "voucher_no", "data_type": "varchar(64)", "comment": "凭证编号", "is_nullable": False},
            {"name": "period", "data_type": "varchar(16)", "comment": "会计期间 yyyy-MM", "is_nullable": False},
            {"name": "account_code", "data_type": "varchar(32)", "comment": "会计科目编码", "is_nullable": False},
            {"name": "amount", "data_type": "decimal(18,2)", "comment": "分录金额", "is_nullable": False},
            {"name": "direction", "data_type": "varchar(8)", "comment": "借贷方向：借/贷", "is_nullable": False},
            {"name": "post_date", "data_type": "date", "comment": "过账日期", "is_nullable": False},
        ],
    )
    t_gl_balance = _get_or_create_table(
        db,
        db_fin.id,
        "gl_balance",
        display_name="科目余额表",
        table_type="table",
        owner="周洁",
        description="按会计期间与科目汇总的借贷方余额",
        row_count_estimate=86000,
        storage_format="Oracle Heap",
        custom_attributes={"compliance": "SOX", "period": "monthly"},
        ddl_sql=(
            "CREATE TABLE fin_ledger.gl_balance (\n"
            "  period VARCHAR(16) NOT NULL COMMENT '会计期间 yyyy-MM',\n"
            "  account_code VARCHAR(32) NOT NULL COMMENT '会计科目编码',\n"
            "  account_name VARCHAR(128) COMMENT '科目名称',\n"
            "  debit_amount DECIMAL(18,2) COMMENT '借方余额',\n"
            "  credit_amount DECIMAL(18,2) COMMENT '贷方余额',\n"
            "  currency VARCHAR(8) COMMENT '币种',\n"
            "  balance_direction VARCHAR(8) COMMENT '余额方向：借/贷',\n"
            "  PRIMARY KEY (period, account_code)\n"
            ");"
        ),
        columns=[
            {"name": "period", "data_type": "varchar(16)", "comment": "会计期间 yyyy-MM", "is_primary_key": True, "is_nullable": False},
            {"name": "account_code", "data_type": "varchar(32)", "comment": "会计科目编码", "is_primary_key": True, "is_nullable": False},
            {"name": "account_name", "data_type": "varchar(128)", "comment": "科目名称", "is_nullable": True},
            {"name": "debit_amount", "data_type": "decimal(18,2)", "comment": "借方余额", "is_nullable": False},
            {"name": "credit_amount", "data_type": "decimal(18,2)", "comment": "贷方余额", "is_nullable": False},
            {"name": "currency", "data_type": "varchar(8)", "comment": "币种", "is_nullable": True},
            {"name": "balance_direction", "data_type": "varchar(8)", "comment": "余额方向：借/贷", "is_nullable": True},
        ],
    )

    _ensure_column_details(
        db,
        t_customer.id,
        "id_card_no",
        description="客户实名认证使用的居民身份证号码，仅在身份核验与合规审计场景使用。",
        remark="最高敏感级别：全链路禁止明文展示，导出与接口返回均需脱敏为后 4 位。",
    )
    _ensure_column_details(
        db,
        t_dwd_customer.id,
        "mobile_masked",
        description=(
            "由客户主档手机号派生得到的脱敏手机号，格式为“前 3 位 + **** + 后 4 位”。"
            "该字段在 DWD 明细层统一生成，供下游汇总层与看板直接复用，避免各任务重复实现脱敏逻辑导致口径不一致；"
            "由于脱敏后不可逆，无法用于用户触达与精确关联，需要关联用户时请改用 customer_id。"
        ),
        remark="保留格式后仍属于个人可识别信息衍生物，仅允许在内部受控环境使用。",
    )
    _ensure_column_details(
        db,
        t_gl_voucher.id,
        "direction",
        description="记账分录的借贷方向，取值“借”或“贷”，与会计科目余额方向共同决定科目余额的计算公式。",
        remark="枚举值受财务系统约束，禁止新增其他取值；历史数据中曾有“D/C”缩写，已在 ETL 中统一转换。",
    )

    # 6) 血缘任务：CRM 客户链路
    _get_or_create_proc(
        db,
        "sync_crm_customer_to_ods",
        [t_customer],
        [t_ods_customer],
        process_type="etl",
        owner="林数据",
        description="DataX 每 5 分钟从 CRM 客户主档同步至 ODS",
    )
    _get_or_create_proc(
        db,
        "spark_build_dwd_customer_profile",
        [t_ods_customer, t_member],
        [t_dwd_customer],
        process_type="spark",
        owner="林数据",
        description="关联会员等级并脱敏手机号/邮箱，生成客户明细宽表",
        sql_text=(
            "INSERT OVERWRITE TABLE dwd.dwd_customer_profile_di PARTITION (dt='${bizdate}')\n"
            "SELECT c.customer_id, c.full_name,\n"
            "       CONCAT(SUBSTR(c.mobile, 1, 3), '****', SUBSTR(c.mobile, -4)) AS mobile_masked,\n"
            "       CONCAT(SUBSTR(c.email, 1, 2), '***') AS email_masked,\n"
            "       c.city, m.level_name AS member_level_name, m.discount_rate,\n"
            "       COALESCE(o.order_cnt, 0) AS order_cnt, COALESCE(o.total_gmv, 0) AS total_gmv,\n"
            "       o.last_order_at\n"
            "FROM ods.ods_customer_df c\n"
            "LEFT JOIN crm_core.member_level m ON c.member_level = m.level_code\n"
            "LEFT JOIN dws.dws_customer_order_30d o ON c.customer_id = o.customer_id\n"
            "WHERE c.dt = '${bizdate}';"
        ),
    )
    _get_or_create_proc(
        db,
        "sql_agg_dws_customer_value",
        [t_dwd_customer],
        [t_dws_customer],
        process_type="sql",
        owner="林数据",
        description="按日期与会员等级汇总客户数、订单数与复购率",
        sql_text=(
            "SELECT dt, member_level_name AS member_level,\n"
            "       COUNT(DISTINCT customer_id) AS customer_cnt,\n"
            "       SUM(order_cnt) AS order_cnt,\n"
            "       SUM(total_gmv) AS total_gmv,\n"
            "       SUM(total_gmv) / NULLIF(SUM(order_cnt), 0) AS avg_order_amount\n"
            "FROM dwd.dwd_customer_profile_di\n"
            "GROUP BY dt, member_level_name;"
        ),
    )
    proc_ads_member = _get_or_create_proc(
        db,
        "bi_sync_ads_member_growth_mv",
        [t_dws_customer],
        [t_ads_member],
        process_type="bi",
        owner="赵磊",
        description="同步客户价值日汇总至 StarRocks 会员增长看板物化视图",
    )

    # 7) 标签挂载、列级标签与传播屏蔽
    _ensure_tag(
        db,
        "table",
        t_customer.id,
        c_pii.id,
        propagate_to_lineage=True,
        propagate_to_columns=True,
        attributes_json={"mask_rule": "姓名保留首字、手机号保留前3后4、身份证仅展示后4位"},
    )
    _ensure_tag(db, "table", t_customer.id, c_user_dom.id, propagate_to_lineage=True, propagate_to_columns=False)
    _ensure_tag(
        db,
        "table",
        t_lead.id,
        c_conf.id,
        propagate_to_lineage=False,
        propagate_to_columns=False,
        attributes_json={"retention_days": "730"},
    )
    _ensure_tag(db, "table", t_v360.id, c_user_dom.id, propagate_to_lineage=False, propagate_to_columns=False)
    _ensure_tag(db, "table", t_v360.id, c_sla2.id, propagate_to_lineage=False, propagate_to_columns=False)
    _ensure_tag(
        db,
        "table",
        t_ods_customer.id,
        c_sla1.id,
        propagate_to_lineage=True,
        propagate_to_columns=False,
        attributes_json={"sla_hour": "07:00"},
    )
    _ensure_tag(
        db,
        "table",
        t_dws_customer.id,
        c_sla1.id,
        propagate_to_lineage=False,
        propagate_to_columns=False,
        attributes_json={"sla_hour": "08:00"},
    )
    _ensure_tag(db, "table", t_ads_member.id, c_pub.id, propagate_to_lineage=False, propagate_to_columns=False)
    _ensure_tag(db, "table", t_gl_voucher.id, c_fin.id, propagate_to_lineage=True, propagate_to_columns=False)
    _ensure_tag(db, "table", t_gl_balance.id, c_fin.id, propagate_to_lineage=True, propagate_to_columns=False)

    # 列级直接标签：id_card_no / mobile 覆盖表级传播，pay_amount / debit_amount 为财务敏感字段
    _ensure_tag(
        db,
        "column",
        _get_column(db, t_customer.id, "id_card_no").id,
        c_pii.id,
        propagate_to_lineage=False,
        propagate_to_columns=False,
        attributes_json={"mask_rule": "仅展示后4位"},
    )
    t_user = _get_table(db, db_trade.id, "t_user")
    _ensure_tag(
        db,
        "column",
        _get_column(db, t_user.id, "mobile").id,
        c_pii.id,
        propagate_to_lineage=False,
        propagate_to_columns=False,
        attributes_json={"mask_rule": "手机号保留前3后4"},
    )
    t_order = _get_table(db, db_trade.id, "t_order")
    _ensure_tag(
        db,
        "column",
        _get_column(db, t_order.id, "pay_amount").id,
        c_fin.id,
        propagate_to_lineage=False,
        propagate_to_columns=False,
    )
    _ensure_tag(
        db,
        "column",
        _get_column(db, t_gl_balance.id, "debit_amount").id,
        c_fin.id,
        propagate_to_lineage=False,
        propagate_to_columns=False,
    )

    # 在客户价值日汇总表上屏蔽来自客户主档的 PII 传播（已按会员等级聚合）
    _ensure_block(
        db,
        "table",
        t_dws_customer.id,
        c_pii.id,
        "table",
        t_customer.id,
        "已按会员等级聚合，不含个人明细",
    )

    # 8) 业务术语：客户运营与财务口径
    gc_customer = _get_or_create_gcat(db, "客户运营指标", description="客户增长、活跃与生命周期核心口径")
    gc_fin = _get_or_create_gcat(db, "财务指标", description="财务核算与经营分析口径")

    term_clv = _get_or_create_term(
        db,
        gc_customer.id,
        "客户终身价值（CLV）",
        abbreviation="CLV",
        short_description="单个客户生命周期内贡献的累计成交金额",
        long_description="按客户注册至今累计成交金额扣除退款后的净额统计，并按会员等级分层观察客户价值结构。",
        usage_example="SUM(total_gmv) / COUNT(DISTINCT customer_id)",
        owner="赵磊",
    )
    term_rep = _get_or_create_term(
        db,
        gc_customer.id,
        "会员复购率",
        abbreviation="Repurchase Rate",
        short_description="统计周期内产生 2 次及以上有效订单的会员占比",
        long_description="以自然月为周期，复购会员数 / 当月有成交会员数；按会员等级拆分观察。",
        usage_example="repurchase_members / NULLIF(active_members, 0)",
        owner="王敏",
    )
    term_amau = _get_or_create_term(
        db,
        gc_customer.id,
        "活跃会员数",
        abbreviation="AMAU",
        short_description="当月至少产生一次有效成交的会员数",
        long_description="按自然月去重统计，排除测试订单与全额退款订单。",
        usage_example="COUNT(DISTINCT customer_id) WHERE order_cnt >= 1",
        owner="赵磊",
    )
    term_rev = _get_or_create_term(
        db,
        gc_fin.id,
        "营业收入",
        abbreviation="Revenue",
        short_description="会计期间内确认的主营业务收入净额",
        long_description="按权责发生制确认，取科目余额表中收入类科目的贷方净发生额，剔除内部抵消。",
        usage_example="SUM(CASE WHEN balance_direction = '贷' THEN credit_amount - debit_amount ELSE 0 END)",
        owner="周洁",
    )
    term_debt = _get_or_create_term(
        db,
        gc_fin.id,
        "资产负债率",
        abbreviation="Debt Ratio",
        short_description="期末负债总额与资产总额之比",
        long_description="反映企业长期偿债能力；按会计期间从科目余额表汇总计算。",
        usage_example="total_liability / NULLIF(total_asset, 0)",
        owner="周洁",
    )

    _ensure_term_link(db, term_clv.id, "table", t_dws_customer.id)
    _ensure_term_link(db, term_clv.id, "column", _get_column(db, t_dws_customer.id, "total_gmv").id)
    _ensure_term_link(db, term_rep.id, "table", t_ads_member.id)
    _ensure_term_link(db, term_rep.id, "column", _get_column(db, t_ads_member.id, "repurchase_rate").id)
    _ensure_term_link(db, term_amau.id, "table", t_ads_member.id)
    _ensure_term_link(db, term_rev.id, "table", t_gl_balance.id)
    _ensure_term_link(db, term_rev.id, "column", _get_column(db, t_gl_balance.id, "credit_amount").id)
    _ensure_term_link(db, term_debt.id, "table", t_gl_balance.id)

    # 9) 收藏与保存搜索：覆盖多种实体与筛选组合
    _ensure_favorite(db, admin.ip_address, "table", t_customer.id, "CRM 客户主档，隐私巡检重点")
    _ensure_favorite(db, admin.ip_address, "table", t_dws_customer.id, "客户价值日汇总核心表")
    _ensure_favorite(db, admin.ip_address, "database", db_crm.id, "CRM 核心库")
    _ensure_favorite(db, admin.ip_address, "classification", c_pii.id, "合规重点标签")
    _ensure_favorite(db, admin.ip_address, "glossary_term", term_clv.id, "客户价值核心口径")
    _ensure_favorite(db, admin.ip_address, "process", proc_ads_member.id, "会员增长看板同步任务")
    _ensure_favorite(db, steward.ip_address, "table", t_dwd_customer.id, "客户明细宽表巡检")
    _ensure_favorite(db, viewer.ip_address, "table", t_ads_member.id, "会员增长看板")

    _ensure_saved_search(
        db, admin.ip_address, "客户域 Hive 资产", "", {"classification_id": str(c_user_dom.id), "source_type": "hive"}
    )
    _ensure_saved_search(db, admin.ip_address, "财务敏感资产", "", {"classification_id": str(c_fin.id)})
    _ensure_saved_search(db, admin.ip_address, "PostgreSQL 客户表", "", {"source_type": "postgresql"})
    _ensure_saved_search(
        db, admin.ip_address, "订单关键词（交易域）", "order", {"classification_id": str(c_trade.id)}
    )
    _ensure_saved_search(db, admin.ip_address, "负责人：赵磊", "", {"owner": "赵磊"})
    _ensure_saved_search(db, steward.ip_address, "SLA 一级资产", "", {"classification_id": str(c_sla1.id)})
    _ensure_saved_search(db, viewer.ip_address, "ClickHouse 表", "", {"source_type": "clickhouse"})

    # 10) 示例审计日志（含字段级前后快照 diff）
    _ensure_audit(
        db,
        actor_id=admin.id,
        actor_name=admin.ip_address,
        action="create",
        entity_type="data_source",
        entity_id=ds_crm.id,
        entity_label="prod_pg_crm",
        summary="新建数据源「prod_pg_crm」（PostgreSQL）",
        minutes_ago=600,
    )
    _ensure_audit(
        db,
        actor_id=admin.id,
        actor_name=admin.ip_address,
        action="create",
        entity_type="database",
        entity_id=db_crm.id,
        entity_label="crm_core",
        summary="新建数据库「crm_core」（所属数据源 prod_pg_crm）",
        minutes_ago=540,
    )
    _ensure_audit(
        db,
        actor_id=admin.id,
        actor_name=admin.ip_address,
        action="import_batch",
        entity_type="database",
        entity_id=db_crm.id,
        entity_label="crm_core",
        summary="导入元数据至「crm_core」：新增 4 表、更新 0 表、跳过 0 表",
        changes=[
            {
                "field": "tables",
                "label": "新增表",
                "before": None,
                "after": "customer_profile、member_level、sales_lead、v_customer_360",
            }
        ],
        minutes_ago=480,
    )
    _ensure_audit(
        db,
        actor_id=admin.id,
        actor_name=admin.ip_address,
        action="import_ddl",
        entity_type="table",
        entity_id=t_customer.id,
        entity_label="crm_core.customer_profile",
        summary="通过 DDL 解析导入表「crm_core.customer_profile」（含 9 个字段）",
        changes=[{"field": "table_type", "label": "表类型", "before": None, "after": "物理表"}],
        minutes_ago=420,
    )
    _ensure_audit(
        db,
        actor_id=steward.id,
        actor_name=steward.ip_address,
        action="update",
        entity_type="table",
        entity_id=t_customer.id,
        entity_label="crm_core.customer_profile",
        summary="更新表「crm_core.customer_profile」",
        changes=[
            {
                "field": "description",
                "label": "描述",
                "before": "CRM 客户原始档案（历史版本）",
                "after": "CRM 客户主档，涵盖实名信息、联系方式与会员等级",
            },
            {
                "field": "custom_attributes",
                "label": "自定义属性",
                "before": {"tier": "silver", "contains_pii": "true"},
                "after": {"tier": "gold", "contains_pii": "true", "sync_freq": "5min"},
            },
        ],
        minutes_ago=360,
    )
    _ensure_audit(
        db,
        actor_id=steward.id,
        actor_name=steward.ip_address,
        action="attach_tag",
        entity_type="table",
        entity_id=t_customer.id,
        entity_label="crm_core.customer_profile",
        summary="挂载标签「PII敏感」（血缘传播=开，字段传播=开）",
        minutes_ago=300,
    )
    _ensure_audit(
        db,
        actor_id=steward.id,
        actor_name=steward.ip_address,
        action="update",
        entity_type="table",
        entity_id=t_customer.id,
        entity_label="PII敏感",
        summary="更新标签「PII敏感」的传播与属性配置",
        changes=[
            {"field": "propagate_to_columns", "label": "向子字段传播", "before": False, "after": True},
            {
                "field": "attributes_json",
                "label": "标签属性",
                "before": None,
                "after": {"mask_rule": "姓名保留首字、手机号保留前3后4、身份证仅展示后4位"},
            },
        ],
        minutes_ago=240,
    )
    _ensure_audit(
        db,
        actor_id=steward.id,
        actor_name=steward.ip_address,
        action="block_propagation",
        entity_type="table",
        entity_id=t_dws_customer.id,
        entity_label="dws_customer_value_daily",
        summary="屏蔽传播标签「PII敏感」（原因：已按会员等级聚合，不含个人明细）",
        minutes_ago=180,
    )
    _ensure_audit(
        db,
        actor_id=steward.id,
        actor_name=steward.ip_address,
        action="link_term",
        entity_type="table",
        entity_id=t_dws_customer.id,
        entity_label="dws_customer_value_daily",
        summary="关联业务术语「客户终身价值（CLV）」",
        minutes_ago=120,
    )
    _ensure_audit(
        db,
        actor_id=steward.id,
        actor_name=steward.ip_address,
        action="update",
        entity_type="glossary_term",
        entity_id=term_clv.id,
        entity_label="客户终身价值（CLV）",
        summary="更新业务术语「客户终身价值（CLV）」",
        changes=[
            {
                "field": "short_description",
                "label": "简短摘要",
                "before": "客户生命周期内的累计成交金额",
                "after": "单个客户生命周期内贡献的累计成交金额",
            }
        ],
        minutes_ago=60,
    )
    _ensure_audit(
        db,
        actor_id=admin.id,
        actor_name=admin.ip_address,
        action="import_ddl",
        entity_type="table",
        entity_id=t_gl_balance.id,
        entity_label="fin_ledger.gl_balance",
        summary="通过 DDL 解析导入表「fin_ledger.gl_balance」（含 7 个字段）",
        changes=[{"field": "table_type", "label": "表类型", "before": None, "after": "物理表"}],
        minutes_ago=30,
    )


def run_seed() -> None:
    db = SessionLocal()
    try:
        admin = _get_or_create_binding(db, "127.0.0.1", "admin", "本机管理员")
        steward = _get_or_create_binding(db, "10.10.0.2", "meta_mgr", "元数据管理员示例")
        viewer = _get_or_create_binding(db, "10.10.0.3", "meta_reader", "元数据只读示例")

        # 1. 数据源与数据库
        ds_mysql = _get_or_create_ds(
            db, "prod_mysql_trade", "mysql",
            cluster_name="prod-hz-a", host="mysql-trade.internal", port=3306,
            owner="张伟", description="交易核心业务 MySQL 主库",
            custom_attributes={"env": "production", "sla": "P0", "region": "cn-hangzhou"},
        )
        ds_hive = _get_or_create_ds(
            db, "edw_hive_cluster", "hive",
            cluster_name="hadoop-edw-01", host="hive-hs2.internal", port=10000,
            owner="林数据", description="企业离线数据仓库 Hive 集群",
            custom_attributes={"env": "production", "retention_days": 365},
        )
        ds_ck = _get_or_create_ds(
            db, "olap_clickhouse", "clickhouse",
            cluster_name="ck-bi-01", host="ck-bi.internal", port=8123,
            owner="李明", description="实时与经营分析 ClickHouse 集群",
            custom_attributes={"env": "production", "qps_tier": "high"},
        )

        db_trade = _get_or_create_db(db, ds_mysql.id, "trade_core", display_name="交易核心库", owner="张伟", description="订单、支付、用户基础事务表")
        db_ods = _get_or_create_db(db, ds_hive.id, "ods", display_name="贴源层 ODS", owner="林数据", description="业务库 T+1 同步原始表")
        db_dwd = _get_or_create_db(db, ds_hive.id, "dwd", display_name="明细层 DWD", owner="林数据", description="清洗关联后的标准明细事实表")
        db_dws = _get_or_create_db(db, ds_hive.id, "dws", display_name="汇总层 DWS", owner="林数据", description="面向主题的日/月轻度汇总表")
        db_ads = _get_or_create_db(db, ds_ck.id, "ads_bi", display_name="应用层 ADS", owner="李明", description="经营驾驶舱与看板宽表")

        # 2. 表与字段
        t_users = _get_or_create_table(
            db, db_trade.id, "t_user",
            display_name="用户基础表", table_type="table", owner="张伟",
            description="注册用户核心档案，包含手机号与实名脱敏标识",
            row_count_estimate=4850000, storage_format="InnoDB",
            custom_attributes={"tier": "gold", "update_freq": "realtime"},
            ddl_sql="CREATE TABLE t_user (\n  user_id BIGINT NOT NULL COMMENT '用户ID',\n  mobile VARCHAR(20) NOT NULL COMMENT '手机号',\n  email VARCHAR(128) COMMENT '邮箱',\n  city VARCHAR(64) COMMENT '常驻城市',\n  register_at DATETIME NOT NULL COMMENT '注册时间',\n  PRIMARY KEY (user_id)\n) ENGINE=InnoDB COMMENT='用户基础表';",
            columns=[
                {"name": "user_id", "data_type": "bigint", "comment": "用户唯一ID", "is_primary_key": True, "is_nullable": False},
                {"name": "mobile", "data_type": "varchar(20)", "comment": "注册手机号（敏感）", "is_primary_key": False, "is_nullable": False},
                {"name": "email", "data_type": "varchar(128)", "comment": "电子邮箱", "is_primary_key": False, "is_nullable": True},
                {"name": "city", "data_type": "varchar(64)", "comment": "常驻城市", "is_primary_key": False, "is_nullable": True},
                {"name": "register_at", "data_type": "datetime", "comment": "注册时间", "is_primary_key": False, "is_nullable": False},
            ],
        )
        t_orders = _get_or_create_table(
            db, db_trade.id, "t_order",
            display_name="订单主表", table_type="table", owner="张伟",
            description="商城交易订单主记录表，覆盖下单、支付与退款状态",
            row_count_estimate=32600000, storage_format="InnoDB",
            custom_attributes={"tier": "gold", "update_freq": "realtime"},
            columns=[
                {"name": "order_id", "data_type": "bigint", "comment": "订单号", "is_primary_key": True, "is_nullable": False},
                {"name": "user_id", "data_type": "bigint", "comment": "买家用户ID", "is_primary_key": False, "is_nullable": False},
                {"name": "pay_amount", "data_type": "decimal(12,2)", "comment": "实付金额（元）", "is_primary_key": False, "is_nullable": False},
                {"name": "order_status", "data_type": "varchar(32)", "comment": "订单状态", "is_primary_key": False, "is_nullable": False},
                {"name": "channel", "data_type": "varchar(32)", "comment": "下单渠道", "is_primary_key": False, "is_nullable": True},
                {"name": "created_at", "data_type": "datetime", "comment": "下单时间", "is_primary_key": False, "is_nullable": False},
            ],
        )
        t_ods_user = _get_or_create_table(
            db, db_ods.id, "ods_user_df",
            display_name="用户全量贴源表", table_type="external", owner="林数据",
            description="每日全量同步自 prod_mysql_trade.trade_core.t_user",
            row_count_estimate=4850000, storage_format="PARQUET",
            columns=[
                {"name": "user_id", "data_type": "bigint", "comment": "用户ID", "is_primary_key": True, "is_nullable": False},
                {"name": "mobile", "data_type": "string", "comment": "手机号", "is_primary_key": False, "is_nullable": False},
                {"name": "email", "data_type": "string", "comment": "邮箱", "is_primary_key": False, "is_nullable": True},
                {"name": "city", "data_type": "string", "comment": "常驻城市", "is_primary_key": False, "is_nullable": True},
                {"name": "dt", "data_type": "string", "comment": "分区日期 yyyy-MM-dd", "is_partition_key": True, "is_nullable": False},
            ],
        )
        t_ods_order = _get_or_create_table(
            db, db_ods.id, "ods_order_inc",
            display_name="订单增量贴源表", table_type="external", owner="林数据",
            description="每日增量同步自 prod_mysql_trade.trade_core.t_order",
            row_count_estimate=920000, storage_format="PARQUET",
            columns=[
                {"name": "order_id", "data_type": "bigint", "comment": "订单号", "is_primary_key": True, "is_nullable": False},
                {"name": "user_id", "data_type": "bigint", "comment": "用户ID", "is_primary_key": False, "is_nullable": False},
                {"name": "pay_amount", "data_type": "decimal(12,2)", "comment": "实付金额", "is_primary_key": False, "is_nullable": False},
                {"name": "order_status", "data_type": "string", "comment": "订单状态", "is_primary_key": False, "is_nullable": False},
                {"name": "channel", "data_type": "string", "comment": "渠道", "is_primary_key": False, "is_nullable": True},
                {"name": "dt", "data_type": "string", "comment": "分区日期", "is_partition_key": True, "is_nullable": False},
            ],
        )
        t_dwd_order = _get_or_create_table(
            db, db_dwd.id, "dwd_trade_order_detail_di",
            display_name="交易订单明细宽表", table_type="table", owner="林数据",
            description="关联订单与用户地域维度的标准明细表，已剔除测试订单",
            row_count_estimate=910000, storage_format="PARQUET",
            custom_attributes={"tier": "silver", "sla_hour": "07:00"},
            columns=[
                {"name": "order_id", "data_type": "bigint", "comment": "订单号", "is_primary_key": True, "is_nullable": False},
                {"name": "user_id", "data_type": "bigint", "comment": "用户ID", "is_primary_key": False, "is_nullable": False},
                {"name": "user_city", "data_type": "string", "comment": "用户常驻城市", "is_primary_key": False, "is_nullable": True},
                {"name": "pay_amount", "data_type": "decimal(12,2)", "comment": "实付金额", "is_primary_key": False, "is_nullable": False},
                {"name": "channel", "data_type": "string", "comment": "渠道", "is_primary_key": False, "is_nullable": True},
                {"name": "dt", "data_type": "string", "comment": "统计日期", "is_partition_key": True, "is_nullable": False},
            ],
        )
        t_dws_daily = _get_or_create_table(
            db, db_dws.id, "dws_trade_gmv_daily",
            display_name="交易 GMV 日汇总表", table_type="table", owner="林数据",
            description="按日期与渠道汇总的订单量、GMV 与活跃买家数（已去标识化聚合）",
            row_count_estimate=18000, storage_format="ORC",
            columns=[
                {"name": "dt", "data_type": "string", "comment": "统计日期", "is_primary_key": True, "is_nullable": False},
                {"name": "channel", "data_type": "string", "comment": "渠道", "is_primary_key": True, "is_nullable": False},
                {"name": "order_cnt", "data_type": "bigint", "comment": "成交订单数", "is_nullable": False},
                {"name": "gmv_amount", "data_type": "decimal(16,2)", "comment": "成交总额 GMV", "is_nullable": False},
                {"name": "buyer_uv", "data_type": "bigint", "comment": "成交买家去重数", "is_nullable": False},
            ],
        )
        t_ads_exec = _get_or_create_table(
            db, db_ads.id, "ads_exec_dashboard_mv",
            display_name="经营驾驶舱宽表", table_type="materialized_view", owner="李明",
            description="面向管理层 BI 看板的日/周/月经营指标汇总物化视图",
            row_count_estimate=12000, storage_format="MergeTree",
            columns=[
                {"name": "stat_date", "data_type": "Date", "comment": "统计日期", "is_primary_key": True, "is_nullable": False},
                {"name": "channel", "data_type": "String", "comment": "渠道名称", "is_primary_key": True, "is_nullable": False},
                {"name": "gmv", "data_type": "Decimal(16,2)", "comment": "GMV 金额", "is_nullable": False},
                {"name": "aov", "data_type": "Decimal(12,2)", "comment": "客单价", "is_nullable": False},
            ],
        )
        t_ads_user_profile = _get_or_create_table(
            db, db_ads.id, "ads_user_retention_view",
            display_name="用户留存分析视图", table_type="view", owner="李明",
            description="按注册城市统计 7 日/30 日复购留存",
            row_count_estimate=4500, storage_format="VIEW",
            columns=[
                {"name": "city", "data_type": "String", "comment": "城市", "is_nullable": True},
                {"name": "d7_retention", "data_type": "Float64", "comment": "7日留存率", "is_nullable": True},
                {"name": "d30_retention", "data_type": "Float64", "comment": "30日留存率", "is_nullable": True},
            ],
        )

        _ensure_column_details(
            db,
            t_users.id,
            "mobile",
            description="用户在注册环节填写的 11 位手机号，登录与消息触达的唯一凭证；跨系统同步时按安全规范做脱敏处理。",
            remark="PII 敏感字段：对外导出与看板展示前必须脱敏，保留前 3 位与后 4 位；历史数据中偶见境外号码带国际区号前缀。",
        )
        _ensure_column_details(
            db,
            t_orders.id,
            "pay_amount",
            description="订单实际支付金额（单位：元），等于商品应付金额扣除优惠券、满减与积分抵扣后的实付部分，不含运费。",
            remark="财务核对口径：与支付流水表 pay_id 一一对应；退款订单以负数冲销，统计 GMV 时需过滤 order_status = 'TEST' 的测试单。",
        )
        _ensure_column_details(
            db,
            t_dwd_order.id,
            "user_city",
            description=(
                "下单用户在下单时刻的常驻城市，来源于用户全量贴源表的 city 字段按 dt 分区关联补齐。"
                "该字段用于交易域经营分析中的地域维度切分，支撑省市成交额、客单价与购买频次的下钻对比；"
                "当用户资料缺失或城市为空时，以“未知”占位，保证汇总口径不丢失成交记录。"
                "由于用户可能跨城市迁移，同一 user_id 在不同日期的 user_city 可能发生变化，"
                "因此历史分区一律使用下单当日快照，不允许用最新维表回刷历史数据。"
                "取值采用国家统计局行政区划名称，直辖市合并到市级（如“北京”“上海”），"
                "海外及港澳台地区统一映射为“境外”，不在本字段中单独建维度。"
                "若下游需要区县粒度，请改用地址明细表关联，不要在本字段上追加区县后缀，"
                "否则会破坏与地域维表的等值关联，也会导致跨任务口径不一致。"
                "本字段不承载任何个人身份信息，可安全用于跨域共享与看板展示。"
            ),
            remark=(
                "只读维度字段，由 spark_build_dwd_order_detail 任务写入；如需调整映射规则请在任务中修改并重跑对应分区。"
                "历史分区禁止回刷：2019 年之前的城市编码曾使用三位旧码，已在 2020 年统一迁移为现行名称，"
                "如需对比跨年数据请先通过 dim_city_mapping 做一次映射。"
            ),
        )
        _ensure_column_details(
            db,
            t_dws_daily.id,
            "gmv_amount",
            description="按统计日期与渠道汇总的成交总额（GMV），已剔除测试订单与全额退款订单，用于日/月经营看板趋势分析。",
            remark="去标识化聚合结果，不含个人明细；与财务实收存在跨期退款差异属正常现象。",
        )
        _ensure_column_details(
            db,
            t_ads_exec.id,
            "aov",
            description="客单价 = 成交总额 / 成交订单数，反映单笔订单的平均支付金额，按日期与渠道粒度计算。",
            remark="分母为 0 时展示为空，不做除零兜底；口径变更需同步业务术语表。",
        )

        # 3. 分级分类标签
        c_sec = _get_or_create_cls(db, "安全分级", color="blue", description="数据安全与合规分类根标签")
        c_pii = _get_or_create_cls(
            db, "PII敏感", color="red", parent_id=c_sec.id,
            description="包含个人可识别信息（手机号、邮箱、证件等），须严格脱敏管控",
            attribute_defs=[{"name": "mask_rule", "type": "string", "required": False}],
        )
        c_conf = _get_or_create_cls(db, "核心机密", color="orange", parent_id=c_sec.id, description="涉及核心经营财务指标，仅授权角色可见")
        c_pub = _get_or_create_cls(db, "公开数据", color="green", parent_id=c_sec.id, description="去标识化汇总或可对外共享的指标")

        c_domain = _get_or_create_cls(db, "业务域", color="purple", description="按业务线划分的资产域")
        c_trade = _get_or_create_cls(db, "交易域", color="indigo", parent_id=c_domain.id, description="下单、支付、退款、履约相关资产")
        c_user_dom = _get_or_create_cls(db, "用户域", color="cyan", parent_id=c_domain.id, description="用户档案、行为、留存相关资产")

        # 4. 血缘任务（多跳 DAG）
        _get_or_create_proc(
            db, "sync_mysql_user_to_ods", [t_users], [t_ods_user],
            process_type="etl", owner="林数据", description="DataX 每日 01:00 全量抽取用户表至 ODS",
        )
        _get_or_create_proc(
            db, "sync_mysql_order_to_ods", [t_orders], [t_ods_order],
            process_type="etl", owner="林数据", description="DataX 每日 01:30 增量抽取订单表至 ODS",
        )
        _get_or_create_proc(
            db, "spark_build_dwd_order_detail", [t_ods_user, t_ods_order], [t_dwd_order],
            process_type="spark", owner="林数据", description="清洗测试订单并关联用户城市维度生成 DWD 明细表",
            sql_text="INSERT OVERWRITE TABLE dwd.dwd_trade_order_detail_di PARTITION (dt='${bizdate}')\nSELECT o.order_id, o.user_id, u.city AS user_city, o.pay_amount, o.channel\nFROM ods.ods_order_inc o\nLEFT JOIN ods.ods_user_df u ON o.user_id = u.user_id AND u.dt='${bizdate}'\nWHERE o.dt='${bizdate}' AND o.order_status != 'TEST';",
        )
        _get_or_create_proc(
            db, "sql_agg_dws_trade_gmv", [t_dwd_order], [t_dws_daily],
            process_type="sql", owner="林数据", description="按天和渠道聚合成交订单量与 GMV",
            sql_text="SELECT dt, channel, COUNT(1) AS order_cnt, SUM(pay_amount) AS gmv_amount, COUNT(DISTINCT user_id) AS buyer_uv\nFROM dwd.dwd_trade_order_detail_di GROUP BY dt, channel;",
        )
        _get_or_create_proc(
            db, "bi_sync_ads_exec_mv", [t_dws_daily], [t_ads_exec],
            process_type="bi", owner="李明", description="同步 DWS 日汇总指标至 ClickHouse 经营驾驶舱物化视图",
        )
        _get_or_create_proc(
            db, "flink_user_retention_job", [t_dwd_order], [t_ads_user_profile],
            process_type="flink", owner="李明", description="计算各城市 7 日/30 日复购留存指标",
        )

        # 5. 标签挂载与双通道传播 + 1 条屏蔽示例
        _ensure_tag(
            db, "table", t_users.id, c_pii.id,
            propagate_to_lineage=True, propagate_to_columns=True,
            attributes_json={"mask_rule": "手机号保留前3后4"},
        )
        _ensure_tag(
            db, "table", t_users.id, c_user_dom.id,
            propagate_to_lineage=True, propagate_to_columns=False,
        )
        _ensure_tag(
            db, "table", t_orders.id, c_conf.id,
            propagate_to_lineage=True, propagate_to_columns=False,
        )
        _ensure_tag(
            db, "table", t_orders.id, c_trade.id,
            propagate_to_lineage=True, propagate_to_columns=False,
        )
        _ensure_tag(
            db, "table", t_ads_exec.id, c_pub.id,
            propagate_to_lineage=False, propagate_to_columns=False,
        )
        # 在 dws_trade_gmv_daily 上屏蔽来自 t_user 的 PII 敏感传播（已完成去标识化聚合！）
        _ensure_block(
            db, "table", t_dws_daily.id, c_pii.id, "table", t_users.id,
            "已按渠道和日期做去标识化聚合，不含任何个人明文信息",
        )

        # 6. 业务术语表 Glossary
        gc_trade = _get_or_create_gcat(db, "交易指标", description="电商交易与订单核心业务口径")
        gc_user = _get_or_create_gcat(db, "用户指标", description="用户增长与留存核心口径")
        term_gmv = _get_or_create_term(
            db, gc_trade.id, "成交总额（GMV）", abbreviation="GMV",
            short_description="统计周期内所有已支付订单实付金额汇总",
            long_description="剔除测试订单与未支付取消订单后的成交总金额，不含运费券补贴。与财务实收差异在于未扣除跨期退款。",
            usage_example="SUM(pay_amount) WHERE order_status IN ('PAID', 'COMPLETED')",
            owner="李明",
        )
        term_aov = _get_or_create_term(
            db, gc_trade.id, "客单价", abbreviation="AOV",
            short_description="平均每笔成交订单的支付金额",
            long_description="GMV 除以成交订单总数。",
            usage_example="gmv_amount / NULLIF(order_cnt, 0)",
            owner="李明",
        )
        term_ret = _get_or_create_term(
            db, gc_user.id, "7日留存率", abbreviation="D7 Retention",
            short_description="首次下单用户第 7 日再次下单的比例",
            long_description="以用户首单日期为基准 cohort，计算第 7 天仍有有效订单的用户占比。",
            owner="林数据",
        )
        _ensure_term_link(db, term_gmv.id, "table", t_dws_daily.id)
        _ensure_term_link(db, term_gmv.id, "table", t_ads_exec.id)
        _ensure_term_link(db, term_aov.id, "table", t_ads_exec.id)
        _ensure_term_link(db, term_ret.id, "table", t_ads_user_profile.id)

        # 7. 默认收藏与保存搜索（绑定 admin）
        if not db.execute(select(FavoriteAsset).where(FavoriteAsset.client_ip == admin.ip_address)).first():
            db.add(FavoriteAsset(client_ip=admin.ip_address, entity_type="table", entity_id=t_dwd_order.id, note="每日巡检重点明细表"))
            db.add(FavoriteAsset(client_ip=admin.ip_address, entity_type="table", entity_id=t_ads_exec.id, note="高管看板数据源"))
        if not db.execute(select(SavedSearch).where(SavedSearch.client_ip == admin.ip_address)).first():
            db.add(SavedSearch(client_ip=admin.ip_address, name="所有 PII 敏感资产", keyword="", filters_json={"classification_id": str(c_pii.id)}))
            db.add(SavedSearch(client_ip=admin.ip_address, name="ClickHouse 经营分析表", keyword="", filters_json={"source_type": "clickhouse"}))

        # 8. 示例审计日志
        if not db.execute(select(AuditLog)).first():
            db.add(AuditLog(actor_id=admin.id, actor_name=admin.ip_address, action="create", entity_type="table", entity_id=t_dwd_order.id, entity_label="dwd.dwd_trade_order_detail_di", summary="初始化创建表「dwd.dwd_trade_order_detail_di」（含 6 个字段）"))
            db.add(AuditLog(actor_id=admin.id, actor_name=steward.ip_address, action="attach_tag", entity_type="table", entity_id=t_users.id, entity_label="t_user", summary="挂载标签「PII敏感」（血缘传播=开，字段传播=开）"))
            db.add(AuditLog(actor_id=admin.id, actor_name=steward.ip_address, action="block_propagation", entity_type="table", entity_id=t_dws_daily.id, entity_label="dws_trade_gmv_daily", summary="屏蔽传播标签「PII敏感」（原因：已按渠道和日期做去标识化聚合）"))
            db.add(AuditLog(actor_id=admin.id, actor_name=steward.ip_address, action="link_term", entity_type="table", entity_id=t_dws_daily.id, entity_label="dws_trade_gmv_daily", summary="关联业务术语「成交总额（GMV）」"))

        # 9. 审阅数据集（CRM / 实时数仓 / 财务）
        _seed_review_dataset(db, admin=admin, steward=steward, viewer=viewer)

        db.commit()
        print("[atlas] 演示数据初始化完成（幂等）。")
    finally:
        db.close()


if __name__ == "__main__":
    run_seed()
