"""批量写入性能测试元数据：万张表 / 十万级字段。

只面向项目配置指向的 SQLite 数据库，使用独立的数据源与库，不改动演示数据：
- 6 个数据源（Hive / StarRocks / ClickHouse / MySQL / Oracle / PostgreSQL），共 24 个库，
  覆盖贴源、明细、汇总、应用、维度与业务库六类层次；
- 表名按数仓分层命名（如 dwd_trade_order_app_di），由业务域、业务实体、渠道范围与
  产出方式组合而成，中文展示名、描述、负责人、存储格式与行数估算均有业务含义；
- 字段由实体字段、层次公共字段、指标、维度与审计字段拼装，带中文注释、类型、
  字段说明与备注，可被搜索、详情与标签传播等接口直接消费。

默认 10000 张表、每表 12~24 个字段（约 18 万字段）。重复执行按 (表, 字段) 唯一键
幂等忽略已存在行；`--reset` 先清空本脚本写入的性能测试数据再重建。

从 backend 目录执行：
  cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/seed_perf_data.py

可选参数示例：
  ../.venv/bin/python ../scripts/seed_perf_data.py --tables 2000 --min-columns 10 --max-columns 20
  ../.venv/bin/python ../scripts/seed_perf_data.py --dry-run
  ../.venv/bin/python ../scripts/seed_perf_data.py --reset   # 先清空本脚本写入的性能测试数据
"""

from __future__ import annotations

import argparse
import random
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.session import RESOLVED_DB_URL, SessionLocal
from app.models.datasource import DatabaseMeta, DataSource
from app.models.table_meta import ColumnMeta, TableMeta

ColumnSpec = Tuple[str, str, str, Tuple[str, ...]]


def _c(name: str, data_type: str, comment: str, *tags: str) -> ColumnSpec:
    """构造一个列定义：字段名 / 类型 / 中文名 / 语义标签。"""
    return name, data_type, comment, tuple(tags)


@dataclass(frozen=True)
class EntitySpec:
    key: str
    label: str
    columns: Tuple[ColumnSpec, ...]


@dataclass(frozen=True)
class DomainSpec:
    key: str
    label: str
    entities: Tuple[str, ...]
    use_cases: Tuple[str, ...]


@dataclass(frozen=True)
class DatabaseSpec:
    name: str
    display_name: str
    owner: str
    description: str
    layers: Tuple[str, ...]
    domains: Tuple[str, ...]
    weight: int


@dataclass(frozen=True)
class SourceSpec:
    name: str
    source_type: str
    cluster_name: str
    host: str
    port: int
    owner: str
    description: str
    custom_attributes: Dict[str, Any]
    databases: Tuple[DatabaseSpec, ...]


@dataclass(frozen=True)
class TableCombo:
    layer: str
    domain_key: str
    entity_key: str
    scope_code: str
    qualifier_code: str


@dataclass
class _PreparedTable:
    name: str
    table_row: Dict[str, Any]
    col_specs: List[ColumnSpec]
    seq: int
    layer: str
    domain: DomainSpec
    entity: EntitySpec
    scope_label: str
    qualifier_label: str
    use_case: str
    db_name: str
    created_at: datetime
    updated_at: datetime


# ── 业务实体词表：真实字段名 / 类型 / 中文名 ─────────────────────

ENTITY_SPECS: Tuple[EntitySpec, ...] = (
    EntitySpec(
        key="order",
        label="订单",
        columns=(
            _c("order_id", "bigint", "订单ID", "pk"),
            _c("order_no", "varchar(64)", "订单编号"),
            _c("user_id", "bigint", "下单用户ID"),
            _c("member_id", "bigint", "下单会员ID"),
            _c("order_status", "varchar(32)", "订单状态", "status"),
            _c("order_source", "varchar(32)", "订单来源"),
            _c("total_amount", "decimal(18,2)", "订单应付金额（元）", "amount"),
            _c("discount_amount", "decimal(18,2)", "优惠减免金额（元）", "amount"),
            _c("pay_amount", "decimal(18,2)", "实付金额（元）", "amount"),
            _c("coupon_id", "bigint", "使用的优惠券ID"),
            _c("order_time", "datetime", "下单时间", "date"),
            _c("pay_time", "datetime", "支付完成时间", "date"),
            _c("finish_time", "datetime", "订单完成时间", "date"),
            _c("receiver_phone", "varchar(32)", "收货人手机号", "pii"),
            _c("receiver_address", "varchar(255)", "收货详细地址", "pii"),
            _c("is_test", "tinyint(1)", "是否测试订单", "flag"),
        ),
    ),
    EntitySpec(
        key="order_item",
        label="订单明细",
        columns=(
            _c("order_item_id", "bigint", "订单明细ID", "pk"),
            _c("order_no", "varchar(64)", "订单编号"),
            _c("sku_id", "bigint", "商品SKU ID"),
            _c("sku_name", "varchar(128)", "商品SKU名称"),
            _c("product_id", "bigint", "商品ID"),
            _c("quantity", "bigint", "购买件数", "count"),
            _c("unit_price", "decimal(18,2)", "商品单价（元）", "amount"),
            _c("item_amount", "decimal(18,2)", "明细金额（元）", "amount"),
            _c("discount_amount", "decimal(18,2)", "明细优惠金额（元）", "amount"),
            _c("pay_amount", "decimal(18,2)", "明细实付金额（元）", "amount"),
            _c("warehouse_id", "bigint", "发货仓库ID"),
            _c("promotion_id", "bigint", "参加的营销活动ID"),
            _c("refund_status", "varchar(32)", "明细退款状态", "status"),
            _c("item_status", "varchar(32)", "明细状态", "status"),
            _c("delivery_time", "datetime", "明细发货时间", "date"),
        ),
    ),
    EntitySpec(
        key="payment",
        label="支付流水",
        columns=(
            _c("payment_id", "bigint", "支付流水ID", "pk"),
            _c("payment_no", "varchar(64)", "支付流水号"),
            _c("order_no", "varchar(64)", "订单编号"),
            _c("user_id", "bigint", "付款用户ID"),
            _c("pay_channel", "varchar(32)", "支付渠道"),
            _c("pay_scene", "varchar(32)", "支付场景"),
            _c("pay_amount", "decimal(18,2)", "支付金额（元）", "amount"),
            _c("currency_code", "char(3)", "币种代码"),
            _c("third_trade_no", "varchar(64)", "三方支付单号"),
            _c("pay_status", "varchar(32)", "支付状态", "status"),
            _c("paid_at", "datetime", "支付成功时间", "date"),
            _c("settle_amount", "decimal(18,2)", "清算金额（元）", "amount"),
            _c("fee_amount", "decimal(18,2)", "通道手续费（元）", "amount"),
            _c("client_ip", "varchar(64)", "客户端IP", "pii"),
            _c("device_id", "varchar(64)", "设备标识"),
            _c("bank_code", "varchar(32)", "银行编码"),
        ),
    ),
    EntitySpec(
        key="refund",
        label="退款单",
        columns=(
            _c("refund_id", "bigint", "退款单ID", "pk"),
            _c("refund_no", "varchar(64)", "退款单号"),
            _c("order_no", "varchar(64)", "订单编号"),
            _c("payment_no", "varchar(64)", "支付流水号"),
            _c("refund_amount", "decimal(18,2)", "退款金额（元）", "amount"),
            _c("refund_type", "varchar(32)", "退款类型"),
            _c("reason_code", "varchar(32)", "退款原因编码"),
            _c("refund_status", "varchar(32)", "退款状态", "status"),
            _c("refund_channel", "varchar(32)", "退款渠道"),
            _c("apply_time", "datetime", "申请时间", "date"),
            _c("audit_time", "datetime", "审核时间", "date"),
            _c("success_time", "datetime", "退款成功时间", "date"),
            _c("operator_name", "varchar(64)", "审核人"),
            _c("buyer_phone", "varchar(32)", "买家手机号", "pii"),
            _c("is_partial", "tinyint(1)", "是否部分退款", "flag"),
        ),
    ),
    EntitySpec(
        key="member",
        label="会员",
        columns=(
            _c("member_id", "bigint", "会员ID", "pk"),
            _c("member_no", "varchar(64)", "会员编号"),
            _c("user_id", "bigint", "关联用户ID"),
            _c("nickname", "varchar(64)", "会员昵称"),
            _c("mobile", "varchar(32)", "注册手机号", "pii"),
            _c("email", "varchar(128)", "注册邮箱", "pii"),
            _c("gender", "varchar(8)", "性别"),
            _c("birthday", "date", "出生日期", "date"),
            _c("register_channel", "varchar(32)", "注册渠道"),
            _c("register_time", "datetime", "注册时间", "date"),
            _c("member_level", "varchar(32)", "会员等级", "status"),
            _c("growth_value", "bigint", "成长值", "count"),
            _c("points_balance", "bigint", "积分余额", "count"),
            _c("city_name", "varchar(32)", "常驻城市"),
            _c("is_active", "tinyint(1)", "是否有效", "flag"),
        ),
    ),
    EntitySpec(
        key="coupon",
        label="优惠券",
        columns=(
            _c("coupon_id", "bigint", "优惠券ID", "pk"),
            _c("coupon_code", "varchar(64)", "优惠券编码"),
            _c("coupon_name", "varchar(128)", "优惠券名称"),
            _c("coupon_type", "varchar(32)", "优惠券类型"),
            _c("discount_amount", "decimal(18,2)", "券面额（元）", "amount"),
            _c("discount_rate", "decimal(8,4)", "折扣率", "rate"),
            _c("threshold_amount", "decimal(18,2)", "使用门槛金额（元）", "amount"),
            _c("total_qty", "bigint", "发行总量", "count"),
            _c("issued_qty", "bigint", "已发放数量", "count"),
            _c("used_qty", "bigint", "已核销数量", "count"),
            _c("valid_from", "datetime", "生效时间", "date"),
            _c("valid_to", "datetime", "失效时间", "date"),
            _c("coupon_status", "varchar(32)", "优惠券状态", "status"),
            _c("creator", "varchar(64)", "创建人"),
            _c("promotion_id", "bigint", "关联活动ID"),
        ),
    ),
    EntitySpec(
        key="promotion",
        label="营销活动",
        columns=(
            _c("promotion_id", "bigint", "营销活动ID", "pk"),
            _c("promotion_name", "varchar(128)", "活动名称"),
            _c("promotion_type", "varchar(32)", "活动类型"),
            _c("start_time", "datetime", "活动开始时间", "date"),
            _c("end_time", "datetime", "活动结束时间", "date"),
            _c("budget_amount", "decimal(18,2)", "活动预算（元）", "amount"),
            _c("actual_cost_amount", "decimal(18,2)", "实际花费（元）", "amount"),
            _c("participate_uv", "bigint", "参与人数", "count"),
            _c("order_count", "bigint", "带动订单量", "count"),
            _c("gmv_amount", "decimal(18,2)", "带动成交额（元）", "amount"),
            _c("promotion_status", "varchar(32)", "活动状态", "status"),
            _c("owner_name", "varchar(64)", "活动负责人"),
            _c("channel_code", "varchar(32)", "投放渠道"),
            _c("is_online", "tinyint(1)", "是否线上活动", "flag"),
        ),
    ),
    EntitySpec(
        key="product",
        label="商品",
        columns=(
            _c("product_id", "bigint", "商品ID", "pk"),
            _c("product_no", "varchar(64)", "商品编号"),
            _c("product_name", "varchar(128)", "商品名称"),
            _c("category_id", "bigint", "商品类目ID"),
            _c("category_name", "varchar(128)", "商品类目名称"),
            _c("brand_name", "varchar(64)", "品牌名称"),
            _c("product_status", "varchar(32)", "商品状态", "status"),
            _c("list_price", "decimal(18,2)", "挂牌价（元）", "amount"),
            _c("cost_price", "decimal(18,2)", "成本价（元）", "amount"),
            _c("supplier_id", "bigint", "供应商ID"),
            _c("launch_date", "date", "上架日期", "date"),
            _c("offline_date", "date", "下架日期", "date"),
            _c("sku_count", "bigint", "SKU数量", "count"),
            _c("is_virtual", "tinyint(1)", "是否虚拟商品", "flag"),
        ),
    ),
    EntitySpec(
        key="sku",
        label="商品SKU",
        columns=(
            _c("sku_id", "bigint", "商品SKU ID", "pk"),
            _c("sku_code", "varchar(64)", "SKU编码"),
            _c("sku_name", "varchar(128)", "SKU名称"),
            _c("product_id", "bigint", "所属商品ID"),
            _c("barcode", "varchar(64)", "商品条码"),
            _c("spec_name", "varchar(128)", "规格描述"),
            _c("unit", "varchar(16)", "计量单位"),
            _c("weight_gram", "decimal(12,2)", "重量（克）", "amount"),
            _c("volume_cm3", "decimal(12,2)", "体积（立方厘米）", "amount"),
            _c("list_price", "decimal(18,2)", "挂牌价（元）", "amount"),
            _c("cost_price", "decimal(18,2)", "成本价（元）", "amount"),
            _c("sku_status", "varchar(32)", "SKU状态", "status"),
            _c("shelf_life_days", "int", "保质期天数", "count"),
            _c("is_available", "tinyint(1)", "是否可售", "flag"),
        ),
    ),
    EntitySpec(
        key="inventory",
        label="库存",
        columns=(
            _c("inventory_id", "bigint", "库存记录ID", "pk"),
            _c("sku_id", "bigint", "商品SKU ID"),
            _c("warehouse_id", "bigint", "仓库ID"),
            _c("batch_no", "varchar(64)", "库存批次号"),
            _c("stock_qty", "bigint", "库存数量", "count"),
            _c("locked_qty", "bigint", "锁定数量", "count"),
            _c("available_qty", "bigint", "可用数量", "count"),
            _c("safety_stock", "bigint", "安全库存", "count"),
            _c("stock_status", "varchar(32)", "库存状态", "status"),
            _c("last_in_time", "datetime", "最近入库时间", "date"),
            _c("last_out_time", "datetime", "最近出库时间", "date"),
            _c("expiry_date", "date", "效期截止日期", "date"),
            _c("inventory_owner", "varchar(64)", "货主"),
            _c("stock_unit_cost", "decimal(18,2)", "库存单位成本（元）", "amount"),
        ),
    ),
    EntitySpec(
        key="warehouse",
        label="仓库",
        columns=(
            _c("warehouse_id", "bigint", "仓库ID", "pk"),
            _c("warehouse_code", "varchar(64)", "仓库编码"),
            _c("warehouse_name", "varchar(128)", "仓库名称"),
            _c("warehouse_type", "varchar(32)", "仓库类型"),
            _c("province_name", "varchar(32)", "所在省份"),
            _c("city_name", "varchar(32)", "所在城市"),
            _c("address", "varchar(255)", "仓库地址", "pii"),
            _c("manager_name", "varchar(64)", "仓库负责人"),
            _c("contact_phone", "varchar(32)", "联系电话", "pii"),
            _c("area_sqm", "decimal(12,2)", "仓库面积（平方米）"),
            _c("capacity_qty", "bigint", "设计容量", "count"),
            _c("warehouse_status", "varchar(32)", "仓库状态", "status"),
        ),
    ),
    EntitySpec(
        key="shipment",
        label="发货单",
        columns=(
            _c("shipment_id", "bigint", "发货单ID", "pk"),
            _c("shipment_no", "varchar(64)", "发货单号"),
            _c("order_no", "varchar(64)", "订单编号"),
            _c("warehouse_id", "bigint", "发货仓库ID"),
            _c("carrier_code", "varchar(32)", "承运商编码"),
            _c("carrier_name", "varchar(64)", "承运商名称"),
            _c("tracking_no", "varchar(64)", "运单号"),
            _c("ship_status", "varchar(32)", "发货状态", "status"),
            _c("ship_time", "datetime", "发货时间", "date"),
            _c("estimated_arrival_time", "datetime", "预计送达时间", "date"),
            _c("actual_arrival_time", "datetime", "实际送达时间", "date"),
            _c("package_count", "int", "包裹数量", "count"),
            _c("total_weight_gram", "decimal(12,2)", "总重量（克）", "amount"),
            _c("receiver_city", "varchar(32)", "收货城市"),
            _c("delivery_type", "varchar(32)", "配送方式"),
        ),
    ),
    EntitySpec(
        key="logistics_trace",
        label="物流轨迹",
        columns=(
            _c("trace_id", "bigint", "轨迹ID", "pk"),
            _c("tracking_no", "varchar(64)", "运单号"),
            _c("shipment_no", "varchar(64)", "发货单号"),
            _c("node_code", "varchar(32)", "节点编码"),
            _c("node_name", "varchar(128)", "节点名称"),
            _c("node_time", "datetime", "节点时间", "date"),
            _c("operator_name", "varchar(64)", "操作人"),
            _c("city_name", "varchar(32)", "所在城市"),
            _c("latitude", "decimal(10,6)", "纬度"),
            _c("longitude", "decimal(10,6)", "经度"),
            _c("trace_status", "varchar(32)", "轨迹状态", "status"),
            _c("remark_text", "varchar(255)", "轨迹备注"),
        ),
    ),
    EntitySpec(
        key="after_sale",
        label="售后工单",
        columns=(
            _c("after_sale_id", "bigint", "售后单ID", "pk"),
            _c("after_sale_no", "varchar(64)", "售后单号"),
            _c("order_no", "varchar(64)", "订单编号"),
            _c("refund_no", "varchar(64)", "退款单号"),
            _c("after_sale_type", "varchar(32)", "售后类型"),
            _c("reason_code", "varchar(32)", "售后原因编码"),
            _c("apply_amount", "decimal(18,2)", "申请金额（元）", "amount"),
            _c("approved_amount", "decimal(18,2)", "审核金额（元）", "amount"),
            _c("after_sale_status", "varchar(32)", "售后状态", "status"),
            _c("apply_time", "datetime", "申请时间", "date"),
            _c("finish_time", "datetime", "完成时间", "date"),
            _c("handler_name", "varchar(64)", "处理人"),
            _c("user_id", "bigint", "申请用户ID"),
            _c("evidence_url", "varchar(255)", "凭证图片地址"),
        ),
    ),
    EntitySpec(
        key="invoice",
        label="发票",
        columns=(
            _c("invoice_id", "bigint", "发票ID", "pk"),
            _c("invoice_no", "varchar(64)", "发票号码"),
            _c("invoice_code", "varchar(32)", "发票代码"),
            _c("order_no", "varchar(64)", "订单编号"),
            _c("buyer_name", "varchar(128)", "购方名称"),
            _c("buyer_tax_no", "varchar(32)", "购方税号", "pii"),
            _c("invoice_type", "varchar(32)", "发票类型"),
            _c("amount", "decimal(18,2)", "不含税金额（元）", "amount"),
            _c("tax_rate", "decimal(8,4)", "税率", "rate"),
            _c("tax_amount", "decimal(18,2)", "税额（元）", "amount"),
            _c("total_amount", "decimal(18,2)", "价税合计（元）", "amount"),
            _c("invoice_status", "varchar(32)", "开票状态", "status"),
            _c("issue_time", "datetime", "开票时间", "date"),
            _c("email", "varchar(128)", "接收邮箱", "pii"),
        ),
    ),
    EntitySpec(
        key="settlement",
        label="结算单",
        columns=(
            _c("settlement_id", "bigint", "结算单ID", "pk"),
            _c("settlement_no", "varchar(64)", "结算单号"),
            _c("merchant_id", "bigint", "商户ID"),
            _c("merchant_name", "varchar(128)", "商户名称"),
            _c("settle_period", "varchar(16)", "结算账期"),
            _c("order_count", "bigint", "结算订单数", "count"),
            _c("order_amount", "decimal(18,2)", "订单总金额（元）", "amount"),
            _c("commission_amount", "decimal(18,2)", "平台佣金（元）", "amount"),
            _c("settle_amount", "decimal(18,2)", "应结金额（元）", "amount"),
            _c("settle_status", "varchar(32)", "结算状态", "status"),
            _c("audit_time", "datetime", "审核时间", "date"),
            _c("paid_time", "datetime", "打款时间", "date"),
            _c("bank_account", "varchar(64)", "收款银行账号", "pii"),
            _c("bank_name", "varchar(64)", "开户行"),
        ),
    ),
    EntitySpec(
        key="ledger",
        label="总账凭证",
        columns=(
            _c("voucher_id", "bigint", "凭证ID", "pk"),
            _c("voucher_no", "varchar(64)", "凭证号"),
            _c("voucher_date", "date", "凭证日期", "date"),
            _c("accounting_period", "varchar(16)", "会计期间"),
            _c("company_code", "varchar(32)", "公司编码"),
            _c("account_code", "varchar(32)", "科目编码"),
            _c("account_name", "varchar(128)", "科目名称"),
            _c("debit_amount", "decimal(18,2)", "借方金额（元）", "amount"),
            _c("credit_amount", "decimal(18,2)", "贷方金额（元）", "amount"),
            _c("currency_code", "char(3)", "币种代码"),
            _c("summary_text", "varchar(255)", "凭证摘要"),
            _c("preparer", "varchar(64)", "制单人"),
            _c("auditor", "varchar(64)", "审核人"),
            _c("posting_status", "varchar(32)", "过账状态", "status"),
        ),
    ),
    EntitySpec(
        key="risk_event",
        label="风控事件",
        columns=(
            _c("event_id", "bigint", "风控事件ID", "pk"),
            _c("event_no", "varchar(64)", "事件编号"),
            _c("event_type", "varchar(32)", "事件类型"),
            _c("risk_level", "varchar(16)", "风险等级"),
            _c("user_id", "bigint", "关联用户ID"),
            _c("order_no", "varchar(64)", "订单编号"),
            _c("device_id", "varchar(64)", "设备标识"),
            _c("client_ip", "varchar(64)", "客户端IP", "pii"),
            _c("rule_code", "varchar(32)", "命中规则编码"),
            _c("risk_score", "decimal(8,4)", "风险评分", "rate"),
            _c("hit_rules", "varchar(255)", "命中规则集"),
            _c("decision", "varchar(32)", "处置结论"),
            _c("event_time", "datetime", "事件时间", "date"),
            _c("handle_status", "varchar(32)", "处置状态", "status"),
        ),
    ),
    EntitySpec(
        key="ad_campaign",
        label="广告计划",
        columns=(
            _c("campaign_id", "bigint", "广告计划ID", "pk"),
            _c("campaign_name", "varchar(128)", "广告计划名称"),
            _c("channel_code", "varchar(32)", "投放渠道"),
            _c("advertiser_name", "varchar(128)", "广告主名称"),
            _c("budget_amount", "decimal(18,2)", "计划预算（元）", "amount"),
            _c("spent_amount", "decimal(18,2)", "已消耗金额（元）", "amount"),
            _c("impression_count", "bigint", "曝光次数", "count"),
            _c("click_count", "bigint", "点击次数", "count"),
            _c("conversion_count", "bigint", "转化次数", "count"),
            _c("ctr_rate", "decimal(8,4)", "点击率", "rate"),
            _c("cpc_amount", "decimal(18,2)", "平均点击成本（元）", "amount"),
            _c("start_date", "date", "投放开始日期", "date"),
            _c("end_date", "date", "投放结束日期", "date"),
            _c("campaign_status", "varchar(32)", "计划状态", "status"),
            _c("owner_name", "varchar(64)", "优化师"),
        ),
    ),
    EntitySpec(
        key="content_article",
        label="内容文章",
        columns=(
            _c("article_id", "bigint", "文章ID", "pk"),
            _c("article_title", "varchar(255)", "文章标题"),
            _c("author_id", "bigint", "作者ID"),
            _c("author_name", "varchar(64)", "作者昵称"),
            _c("category_code", "varchar(32)", "内容分类编码"),
            _c("publish_time", "datetime", "发布时间", "date"),
            _c("view_count", "bigint", "阅读量", "count"),
            _c("like_count", "bigint", "点赞数", "count"),
            _c("comment_count", "bigint", "评论数", "count"),
            _c("share_count", "bigint", "分享数", "count"),
            _c("content_status", "varchar(32)", "内容状态", "status"),
            _c("cover_url", "varchar(255)", "封面地址"),
            _c("is_original", "tinyint(1)", "是否原创", "flag"),
        ),
    ),
    EntitySpec(
        key="ticket",
        label="客服工单",
        columns=(
            _c("ticket_id", "bigint", "客服工单ID", "pk"),
            _c("ticket_no", "varchar(64)", "工单编号"),
            _c("user_id", "bigint", "提交用户ID"),
            _c("channel_code", "varchar(32)", "来源渠道"),
            _c("category_code", "varchar(32)", "工单分类编码"),
            _c("priority", "varchar(16)", "优先级"),
            _c("ticket_status", "varchar(32)", "工单状态", "status"),
            _c("title", "varchar(255)", "工单标题"),
            _c("content_text", "varchar(512)", "问题描述"),
            _c("created_time", "datetime", "创建时间", "date"),
            _c("first_response_time", "datetime", "首次响应时间", "date"),
            _c("resolve_time", "datetime", "解决时间", "date"),
            _c("handler_name", "varchar(64)", "处理人"),
            _c("satisfaction_score", "decimal(4,2)", "满意度评分", "rate"),
            _c("is_escalated", "tinyint(1)", "是否升级", "flag"),
        ),
    ),
    EntitySpec(
        key="supplier",
        label="供应商",
        columns=(
            _c("supplier_id", "bigint", "供应商ID", "pk"),
            _c("supplier_code", "varchar(64)", "供应商编码"),
            _c("supplier_name", "varchar(128)", "供应商名称"),
            _c("supplier_type", "varchar(32)", "供应商类型"),
            _c("contact_name", "varchar(64)", "联系人"),
            _c("contact_phone", "varchar(32)", "联系电话", "pii"),
            _c("province_name", "varchar(32)", "所在省份"),
            _c("city_name", "varchar(32)", "所在城市"),
            _c("cooperation_level", "varchar(32)", "合作等级"),
            _c("cooperation_status", "varchar(32)", "合作状态", "status"),
            _c("settlement_period", "varchar(16)", "结算账期"),
            _c("bank_account", "varchar(64)", "收款银行账号", "pii"),
            _c("created_time", "datetime", "准入时间", "date"),
        ),
    ),
    EntitySpec(
        key="customs_declaration",
        label="报关单",
        columns=(
            _c("declaration_id", "bigint", "报关单ID", "pk"),
            _c("declaration_no", "varchar(64)", "报关单号"),
            _c("order_no", "varchar(64)", "订单编号"),
            _c("customs_code", "varchar(32)", "海关编码"),
            _c("customs_name", "varchar(128)", "海关名称"),
            _c("declare_amount", "decimal(18,2)", "申报金额（元）", "amount"),
            _c("currency_code", "char(3)", "币种代码"),
            _c("tax_amount", "decimal(18,2)", "关税金额（元）", "amount"),
            _c("declare_status", "varchar(32)", "报关状态", "status"),
            _c("declare_time", "datetime", "申报时间", "date"),
            _c("release_time", "datetime", "放行时间", "date"),
            _c("port_code", "varchar(32)", "口岸编码"),
            _c("port_name", "varchar(128)", "口岸名称"),
            _c("consignee_name", "varchar(128)", "收货人名称", "pii"),
            _c("shipping_method", "varchar(32)", "运输方式"),
        ),
    ),
    EntitySpec(
        key="live_room",
        label="直播间",
        columns=(
            _c("room_id", "bigint", "直播间ID", "pk"),
            _c("room_no", "varchar(64)", "直播间编号"),
            _c("room_title", "varchar(128)", "直播标题"),
            _c("anchor_id", "bigint", "主播ID"),
            _c("anchor_name", "varchar(64)", "主播昵称"),
            _c("start_time", "datetime", "开播时间", "date"),
            _c("end_time", "datetime", "下播时间", "date"),
            _c("viewer_uv", "bigint", "观看人数", "count"),
            _c("peak_online_count", "bigint", "在线峰值", "count"),
            _c("order_count", "bigint", "成交订单数", "count"),
            _c("gmv_amount", "decimal(18,2)", "直播成交额（元）", "amount"),
            _c("duration_minutes", "bigint", "直播时长（分钟）", "count"),
            _c("room_status", "varchar(32)", "直播状态", "status"),
            _c("channel_code", "varchar(32)", "引流渠道"),
        ),
    ),
)

ENTITY_BY_KEY: Dict[str, EntitySpec] = {e.key: e for e in ENTITY_SPECS}

# ── 业务域、渠道范围与数仓分层词表 ─────────────────────────────

DOMAIN_SPECS: Tuple[DomainSpec, ...] = (
    DomainSpec(
        "trade",
        "电商交易",
        ("order", "order_item", "refund"),
        ("订单履约跟踪", "交易经营分析", "商家对账", "大促复盘"),
    ),
    DomainSpec(
        "pay",
        "支付清算",
        ("payment", "refund", "settlement"),
        ("支付对账", "资金清分", "支付成功率监控", "通道成本分析"),
    ),
    DomainSpec(
        "crm",
        "会员增长",
        ("member", "coupon", "promotion"),
        ("会员分层运营", "生命周期价值分析", "流失预警", "积分权益核算"),
    ),
    DomainSpec(
        "mkt",
        "营销活动",
        ("promotion", "coupon", "ad_campaign"),
        ("活动效果复盘", "优惠券核销分析", "渠道投放归因", "预算消耗监控"),
    ),
    DomainSpec(
        "goods",
        "商品目录",
        ("product", "sku", "supplier"),
        ("商品结构分析", "类目经营看板", "供应商协同", "新品上架评估"),
    ),
    DomainSpec(
        "stock",
        "库存仓储",
        ("inventory", "warehouse", "sku"),
        ("库存周转分析", "缺货预警", "补货计划", "仓容规划"),
    ),
    DomainSpec(
        "logistics",
        "物流履约",
        ("shipment", "logistics_trace", "warehouse"),
        ("履约时效监控", "运费结算", "仓配调度", "异常件追踪"),
    ),
    DomainSpec(
        "service",
        "售后服务",
        ("after_sale", "ticket"),
        ("售后满意度分析", "工单时效考核", "投诉热点归因", "服务质量看板"),
    ),
    DomainSpec(
        "risk",
        "风控反欺诈",
        ("risk_event", "payment"),
        ("实时反欺诈", "交易风险评分", "黑名单识别", "规则命中复盘"),
    ),
    DomainSpec(
        "fin",
        "财务核算",
        ("ledger", "invoice", "settlement"),
        ("总账核算", "科目余额分析", "月度财务关账", "税务合规检查"),
    ),
    DomainSpec(
        "content",
        "内容社区",
        ("content_article", "live_room", "ticket"),
        ("内容互动分析", "创作者激励", "评论舆情监控", "内容审核复盘"),
    ),
    DomainSpec(
        "live",
        "直播电商",
        ("live_room", "order", "product"),
        ("直播间成交分析", "主播带货复盘", "场次排期优化", "货品结构调优"),
    ),
    DomainSpec(
        "cb",
        "跨境业务",
        ("customs_declaration", "shipment", "supplier"),
        ("跨境订单履约", "报关单核验", "海外仓调拨", "汇率损益分析"),
    ),
    DomainSpec(
        "supply",
        "供应链采购",
        ("supplier", "inventory", "warehouse"),
        ("采购计划管理", "供应商绩效评估", "到货及时率分析", "采购成本对比"),
    ),
)

DOMAIN_BY_KEY: Dict[str, DomainSpec] = {d.key: d for d in DOMAIN_SPECS}

SCOPES: Tuple[Tuple[str, str], ...] = (
    ("all", "全渠道"),
    ("app", "App端"),
    ("web", "PC站"),
    ("mini", "小程序"),
    ("tmall", "天猫"),
    ("jd", "京东"),
    ("pdd", "拼多多"),
    ("douyin", "抖音"),
    ("offline", "线下门店"),
    ("pos", "POS收银"),
    ("overseas", "海外站点"),
    ("vip", "付费会员"),
    ("new", "新客"),
    ("b2b", "B2B分销"),
    ("enterprise", "企业客户"),
)

SCOPE_BY_CODE: Dict[str, str] = dict(SCOPES)

LAYER_LABELS: Dict[str, str] = {
    "ods": "贴源层",
    "dwd": "明细层",
    "dws": "汇总层",
    "ads": "应用层",
    "dim": "维度层",
    "app": "业务库",
}

LAYER_QUALIFIERS: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "ods": (
        ("df", "日全量"),
        ("di", "日增量"),
        ("hi", "小时增量"),
        ("cdc", "变更捕获"),
        ("snapshot", "每日快照"),
        ("full", "首次全量"),
        ("inc", "增量补数"),
        ("log", "操作日志"),
        ("archive", "历史归档"),
        ("verify", "核验表"),
    ),
    "dwd": (
        ("df", "日全量"),
        ("di", "日增量"),
        ("hi", "小时增量"),
        ("detail", "明细"),
        ("wide", "宽表"),
        ("clean", "清洗表"),
        ("snapshot", "每日快照"),
        ("latest", "最新分区"),
        ("log", "流水"),
    ),
    "dws": (
        ("agg_d", "日汇总"),
        ("agg_w", "周汇总"),
        ("agg_m", "月汇总"),
        ("agg_q", "季度汇总"),
        ("summary", "汇总表"),
        ("trend", "趋势"),
        ("cover", "覆盖度"),
        ("top", "排行"),
    ),
    "ads": (
        ("report_d", "日报表"),
        ("report_w", "周报表"),
        ("report_m", "月报表"),
        ("dash", "看板宽表"),
        ("mv", "物化视图"),
        ("theme", "专题表"),
        ("rank", "排行表"),
        ("view", "分析视图"),
    ),
    "dim": (
        ("dim", "维度表"),
        ("map", "映射表"),
        ("scd1", "拉链表"),
        ("scd2", "缓慢变化维"),
        ("snapshot", "全量快照"),
    ),
    "app": (
        ("main", "主表"),
        ("detail", "明细表"),
        ("item", "子表"),
        ("log", "流水表"),
        ("history", "历史表"),
        ("ext", "扩展表"),
        ("config", "配置表"),
        ("view", "查询视图"),
    ),
}

QUALIFIER_LABEL: Dict[str, Dict[str, str]] = {
    layer: dict(items) for layer, items in LAYER_QUALIFIERS.items()
}

OWNERS: Tuple[str, ...] = (
    "张伟",
    "王敏",
    "林数据",
    "李明",
    "赵磊",
    "周洁",
    "陈静",
    "孙磊",
    "吴敏",
    "郑浩",
    "冯雪",
    "何川",
)

SLA_TIERS: Tuple[str, ...] = ("P0", "P1", "P2")

# ── 层次公共字段 / 指标 / 维度 / 审计字段 ──────────────────────

LAYER_COLUMNS: Dict[str, Tuple[ColumnSpec, ...]] = {
    "ods": (
        _c("sync_time", "datetime", "同步写入时间", "date"),
        _c("source_db", "varchar(64)", "来源库名"),
        _c("source_table", "varchar(128)", "来源表名"),
        _c("binlog_file", "varchar(128)", "Binlog文件名"),
        _c("binlog_pos", "bigint", "Binlog位点", "count"),
        _c("sync_batch_no", "varchar(32)", "同步批次号"),
    ),
    "dwd": (
        _c("etl_time", "datetime", "ETL加工时间", "date"),
        _c("data_quality_flag", "varchar(16)", "数据质量标记", "status"),
        _c("dwd_batch_no", "varchar(32)", "明细加工批次号"),
        _c("source_record_id", "varchar(64)", "源系统记录ID"),
    ),
    "dws": (
        _c("stat_date", "date", "统计日期", "date"),
        _c("stat_week", "varchar(8)", "统计周"),
        _c("stat_month", "varchar(7)", "统计月份"),
        _c("stat_granularity", "varchar(16)", "统计粒度", "status"),
    ),
    "ads": (
        _c("report_date", "date", "报表日期", "date"),
        _c("dashboard_code", "varchar(64)", "看板编码"),
        _c("report_period", "varchar(16)", "报表周期", "status"),
        _c("publish_status", "varchar(16)", "发布状态", "status"),
    ),
    "dim": (
        _c("dim_version", "varchar(16)", "维度版本"),
        _c("is_current", "tinyint(1)", "是否当前版本", "flag"),
        _c("valid_from", "datetime", "生效时间", "date"),
        _c("valid_to", "datetime", "失效时间", "date"),
    ),
    "app": (
        _c("created_by", "varchar(64)", "创建人"),
        _c("updated_by", "varchar(64)", "最后修改人"),
        _c("create_time", "datetime", "记录创建时间", "date"),
        _c("update_time", "datetime", "记录更新时间", "date"),
        _c("is_deleted", "tinyint(1)", "是否逻辑删除", "flag"),
    ),
}

METRIC_COLUMNS: Tuple[ColumnSpec, ...] = (
    _c("order_count", "bigint", "订单量", "count"),
    _c("gmv_amount", "decimal(18,2)", "成交总额（元）", "amount"),
    _c("pay_amount", "decimal(18,2)", "实付总额（元）", "amount"),
    _c("refund_amount", "decimal(18,2)", "退款总额（元）", "amount"),
    _c("buyer_count", "bigint", "成交买家数", "count"),
    _c("customer_count", "bigint", "客户数", "count"),
    _c("avg_order_amount", "decimal(18,2)", "客单价（元）", "amount"),
    _c("conversion_rate", "decimal(8,4)", "转化率", "rate"),
    _c("yoy_rate", "decimal(8,4)", "同比增长率", "rate"),
    _c("mom_rate", "decimal(8,4)", "环比增长率", "rate"),
    _c("refund_rate", "decimal(8,4)", "退款率", "rate"),
    _c("cost_amount", "decimal(18,2)", "成本金额（元）", "amount"),
    _c("gross_profit_amount", "decimal(18,2)", "毛利额（元）", "amount"),
    _c("gross_profit_rate", "decimal(8,4)", "毛利率", "rate"),
    _c("pv_count", "bigint", "页面浏览量", "count"),
    _c("uv_count", "bigint", "独立访客数", "count"),
    _c("click_count", "bigint", "点击数", "count"),
    _c("new_customer_count", "bigint", "新客数", "count"),
    _c("repeat_purchase_rate", "decimal(8,4)", "复购率", "rate"),
    _c("stock_qty", "bigint", "库存数量", "count"),
    _c("turnover_days", "decimal(8,2)", "库存周转天数"),
    _c("avg_delivery_hours", "decimal(8,2)", "平均履约时长（小时）"),
    _c("satisfaction_score", "decimal(4,2)", "满意度得分", "rate"),
    _c("cancel_rate", "decimal(8,4)", "取消率", "rate"),
)

DIMENSION_COLUMNS: Tuple[ColumnSpec, ...] = (
    _c("channel_code", "varchar(32)", "渠道编码"),
    _c("channel_name", "varchar(64)", "渠道名称"),
    _c("province_name", "varchar(32)", "省份名称"),
    _c("city_name", "varchar(32)", "城市名称"),
    _c("region_name", "varchar(32)", "大区名称"),
    _c("currency_code", "char(3)", "币种代码"),
    _c("region_code", "varchar(16)", "行政区划编码"),
    _c("org_code", "varchar(32)", "组织编码"),
    _c("tenant_code", "varchar(32)", "租户编码"),
    _c("business_line", "varchar(32)", "业务线"),
    _c("scope_code", "varchar(32)", "数据范围编码"),
    _c("is_active", "tinyint(1)", "是否有效", "flag"),
)

AUDIT_COLUMNS: Tuple[ColumnSpec, ...] = (
    _c("etl_batch_no", "varchar(32)", "ETL批次号"),
    _c("source_system", "varchar(32)", "来源系统"),
    _c("create_time", "datetime", "记录创建时间", "date"),
    _c("update_time", "datetime", "记录更新时间", "date"),
    _c("is_deleted", "tinyint(1)", "是否逻辑删除", "flag"),
)

PARTITION_COLUMN: ColumnSpec = _c(
    "dt", "varchar(10)", "分区日期（yyyy-MM-dd）", "date", "partition"
)

# ── 数据源 / 数据库拓扑（权重决定表数量分配） ─────────────────────

SOURCE_SPECS: Tuple[SourceSpec, ...] = (
    SourceSpec(
        name="edw_hive_bench",
        source_type="hive",
        cluster_name="hadoop-edw-bench",
        host="hive-edw.bench.internal",
        port=10000,
        owner="林数据",
        description="离线数仓 Hive 集群（性能测试数据集）",
        custom_attributes={"env": "bench", "dataset": "atlas-perf"},
        databases=(
            DatabaseSpec(
                "ods_trade",
                "交易域贴源层",
                "林数据",
                "交易、支付业务库 T+1 同步的贴源表",
                ("ods",),
                ("trade", "pay"),
                6,
            ),
            DatabaseSpec(
                "ods_member",
                "会员域贴源层",
                "王敏",
                "会员、营销业务库 T+1 同步的贴源表",
                ("ods",),
                ("crm", "mkt"),
                5,
            ),
            DatabaseSpec(
                "ods_goods",
                "商品域贴源层",
                "李明",
                "商品、库存业务库 T+1 同步的贴源表",
                ("ods",),
                ("goods", "stock"),
                5,
            ),
            DatabaseSpec(
                "dwd_trade",
                "交易域明细层",
                "林数据",
                "交易、支付与履约清洗后的明细事实",
                ("dwd",),
                ("trade", "pay", "logistics"),
                6,
            ),
            DatabaseSpec(
                "dwd_member",
                "会员域明细层",
                "王敏",
                "会员、营销与服务域清洗后的明细事实",
                ("dwd",),
                ("crm", "mkt", "service"),
                5,
            ),
            DatabaseSpec(
                "dwd_goods",
                "商品域明细层",
                "李明",
                "商品、库存与履约域清洗后的明细事实",
                ("dwd",),
                ("goods", "stock", "logistics"),
                5,
            ),
            DatabaseSpec(
                "dws_trade",
                "交易域汇总层",
                "林数据",
                "面向交易与支付主题的日/周/月轻度汇总",
                ("dws",),
                ("trade", "pay", "fin"),
                5,
            ),
            DatabaseSpec(
                "dws_member",
                "会员域汇总层",
                "王敏",
                "面向会员与营销主题的日/周/月轻度汇总",
                ("dws",),
                ("crm", "mkt", "service"),
                4,
            ),
            DatabaseSpec(
                "dws_operation",
                "经营域汇总层",
                "周洁",
                "面向财务与供应链主题的日/周/月轻度汇总",
                ("dws",),
                ("fin", "logistics", "supply"),
                4,
            ),
            DatabaseSpec(
                "dim_public",
                "公共维度层",
                "林数据",
                "跨主题复用的公共维度、映射与缓慢变化维",
                ("dim",),
                ("trade", "crm", "goods", "fin"),
                3,
            ),
        ),
    ),
    SourceSpec(
        name="realtime_starrocks_bench",
        source_type="starrocks",
        cluster_name="sr-realtime-bench",
        host="sr-realtime.bench.internal",
        port=9030,
        owner="赵磊",
        description="实时分析型数仓 StarRocks 集群（性能测试数据集）",
        custom_attributes={"env": "bench", "dataset": "atlas-perf"},
        databases=(
            DatabaseSpec(
                "rt_trade",
                "实时交易明细",
                "赵磊",
                "实时交易与支付明细加工结果",
                ("dwd", "dws"),
                ("trade", "pay"),
                5,
            ),
            DatabaseSpec(
                "rt_crm",
                "实时会员明细",
                "王敏",
                "实时会员与营销明细加工结果",
                ("dwd", "dws"),
                ("crm", "mkt"),
                4,
            ),
            DatabaseSpec(
                "rt_risk",
                "实时风控事件",
                "郑浩",
                "实时风控事件与交易风险明细",
                ("dwd", "dws"),
                ("risk", "trade"),
                3,
            ),
        ),
    ),
    SourceSpec(
        name="olap_clickhouse_bench",
        source_type="clickhouse",
        cluster_name="ck-bi-bench",
        host="ck-bi.bench.internal",
        port=8123,
        owner="李明",
        description="实时与经营分析 ClickHouse 集群（性能测试数据集）",
        custom_attributes={"env": "bench", "dataset": "atlas-perf"},
        databases=(
            DatabaseSpec(
                "ads_operation",
                "经营分析应用层",
                "李明",
                "经营驾驶舱与管理看板承载库",
                ("ads",),
                ("trade", "fin", "crm"),
                5,
            ),
            DatabaseSpec(
                "ads_marketing",
                "营销分析应用层",
                "王敏",
                "营销投放与用户增长看板承载库",
                ("ads",),
                ("mkt", "crm", "live"),
                4,
            ),
            DatabaseSpec(
                "ads_supply",
                "供应链分析应用层",
                "周洁",
                "库存、物流与采购看板承载库",
                ("ads",),
                ("stock", "logistics", "supply"),
                3,
            ),
        ),
    ),
    SourceSpec(
        name="ecom_mysql_bench",
        source_type="mysql",
        cluster_name="prod-hz-bench",
        host="mysql-ecom.bench.internal",
        port=3306,
        owner="张伟",
        description="电商交易核心业务 MySQL 主库（性能测试数据集）",
        custom_attributes={"env": "bench", "dataset": "atlas-perf"},
        databases=(
            DatabaseSpec(
                "order_center",
                "订单中心业务库",
                "张伟",
                "订单与订单明细事务表",
                ("app",),
                ("trade", "pay"),
                5,
            ),
            DatabaseSpec(
                "payment_center",
                "支付中心业务库",
                "张伟",
                "支付、退款与结算事务表",
                ("app",),
                ("pay", "fin"),
                4,
            ),
            DatabaseSpec(
                "member_center",
                "会员中心业务库",
                "王敏",
                "会员、优惠券与营销活动事务表",
                ("app",),
                ("crm", "mkt"),
                4,
            ),
            DatabaseSpec(
                "product_center",
                "商品中心业务库",
                "李明",
                "商品、SKU 与库存事务表",
                ("app",),
                ("goods", "stock"),
                4,
            ),
        ),
    ),
    SourceSpec(
        name="finance_oracle_bench",
        source_type="oracle",
        cluster_name="erp-sh-bench",
        host="oracle-fin.bench.internal",
        port=1521,
        owner="周洁",
        description="财务 ERP 总账与核算主库（性能测试数据集）",
        custom_attributes={"env": "bench", "dataset": "atlas-perf"},
        databases=(
            DatabaseSpec(
                "fin_ledger",
                "财务总账库",
                "周洁",
                "总账凭证、发票与科目余额核算表",
                ("app",),
                ("fin", "pay"),
                4,
            ),
            DatabaseSpec(
                "fin_settlement",
                "结算对账库",
                "周洁",
                "商户结算与支付对账表",
                ("app",),
                ("fin", "pay"),
                3,
            ),
        ),
    ),
    SourceSpec(
        name="crossborder_pg_bench",
        source_type="postgresql",
        cluster_name="pg-cb-bench",
        host="pg-cb.bench.internal",
        port=5432,
        owner="陈静",
        description="跨境业务 PostgreSQL 生产库（性能测试数据集）",
        custom_attributes={"env": "bench", "dataset": "atlas-perf"},
        databases=(
            DatabaseSpec(
                "cb_order",
                "跨境订单库",
                "陈静",
                "跨境订单与售后事务表",
                ("app",),
                ("cb", "trade"),
                3,
            ),
            DatabaseSpec(
                "cb_customs",
                "跨境报关库",
                "陈静",
                "报关单与跨境履约事务表",
                ("app",),
                ("cb", "logistics"),
                3,
            ),
        ),
    ),
)

DESCRIPTION_TEMPLATES: Tuple[str, ...] = (
    "{domain_label}{entity_label}的{comment}，位于{layer_label}，用于{use_case}。",
    "记录{domain_label}{entity_label}的{comment}，数据范围为{scope_label}，服务于{use_case}。",
    (
        "{domain_label}{entity_label}{scope_label}{qualifier_label}中的{comment}，"
        "归属 {db_name} 库，支撑{use_case}。"
    ),
    "{comment}，来源于{domain_label}{entity_label}业务过程，由{layer_label}统一加工，常用于{use_case}。",
)

REMARK_BY_TAG: Dict[str, str] = {
    "pii": "敏感字段（含个人信息）：跨系统同步、导出与看板展示前必须脱敏。",
    "amount": "金额单位为元，保留两位小数；退款按负数冲销，跨期差异需在结算口径中说明。",
    "rate": "比率类指标保留四位小数，分母为 0 时置空；同比/环比按自然日对齐。",
    "status": "枚举取值以业务字典为准，禁止在字段内堆叠多值。",
    "count": "按统计周期去重计数，空值按 0 补齐。",
    "date": "统一使用东八区时间；日期分区字段以 dt 为准。",
    "flag": "0=否，1=是。",
}

# 让表结构（updated_at）落在近一年内，便于排序与分页压测
SEED_BASE_TIME = datetime(2025, 12, 1, 9, 0, 0)
TABLE_TIME_STEP = timedelta(hours=1)

_LAYER_COLUMN_OFFSET: Dict[str, int] = {
    "ods": 4,
    "dwd": 2,
    "dws": 0,
    "ads": 1,
    "dim": -1,
    "app": 3,
}


# ── 工具函数 ──────────────────────────────────────────────────


def _chunks(items: Sequence[Any], size: int) -> List[Sequence[Any]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _validate_vocabulary() -> None:
    for domain in DOMAIN_SPECS:
        for entity_key in domain.entities:
            if entity_key not in ENTITY_BY_KEY:
                raise SystemExit(f"业务域 {domain.key} 引用了未知实体 {entity_key}")
    db_names: Set[str] = set()
    for src in SOURCE_SPECS:
        for db_spec in src.databases:
            if db_spec.name in db_names:
                raise SystemExit(f"数据库名重复：{db_spec.name}")
            db_names.add(db_spec.name)
            for layer in db_spec.layers:
                if layer not in LAYER_QUALIFIERS:
                    raise SystemExit(f"未知分层：{layer}")
            for domain_key in db_spec.domains:
                if domain_key not in DOMAIN_BY_KEY:
                    raise SystemExit(f"未知业务域：{domain_key}")


def _table_name(combo: TableCombo) -> str:
    if combo.layer == "app":
        return f"t_{combo.domain_key}_{combo.entity_key}_{combo.scope_code}_{combo.qualifier_code}"
    return (
        f"{combo.layer}_{combo.domain_key}_{combo.entity_key}_"
        f"{combo.scope_code}_{combo.qualifier_code}"
    )


def _table_combos(spec: DatabaseSpec) -> List[TableCombo]:
    combos: List[TableCombo] = []
    for layer in spec.layers:
        qualifiers = LAYER_QUALIFIERS[layer]
        for domain_key in spec.domains:
            domain = DOMAIN_BY_KEY[domain_key]
            for entity_key in domain.entities:
                for scope_code, _ in SCOPES:
                    for qualifier_code, _ in qualifiers:
                        combos.append(
                            TableCombo(
                                layer=layer,
                                domain_key=domain_key,
                                entity_key=entity_key,
                                scope_code=scope_code,
                                qualifier_code=qualifier_code,
                            )
                        )
    return combos


def _allocate_counts(total: int) -> Dict[str, int]:
    """按数据库权重分配表数量（最大余数法），返回 {数据库名: 表数量}。"""
    db_specs = [db for src in SOURCE_SPECS for db in src.databases]
    weight_total = sum(db.weight for db in db_specs)
    counts = [total * db.weight // weight_total for db in db_specs]
    leftover = total - sum(counts)
    order = sorted(
        range(len(db_specs)),
        key=lambda i: (-(total * db_specs[i].weight % weight_total), i),
    )
    for i in order[:leftover]:
        counts[i] += 1
    return {db_specs[i].name: counts[i] for i in range(len(db_specs))}


def _target_column_count(seq: int, layer: str, min_columns: int, max_columns: int) -> int:
    span = max_columns - min_columns + 1
    offset = _LAYER_COLUMN_OFFSET.get(layer, 0)
    return min_columns + (seq * 7 + offset) % span


def _select_columns(
    combo: TableCombo,
    entity: EntitySpec,
    target_count: int,
    *,
    seq: int,
    with_partition: bool,
) -> List[ColumnSpec]:
    entity_cols = list(entity.columns)
    pk_col = next((c for c in entity_cols if "pk" in c[3]), entity_cols[0])
    others = [c for c in entity_cols if c[0] != pk_col[0]]
    if others:
        rotate = seq % len(others)
        others = others[rotate:] + others[:rotate]

    if combo.layer in ("dws", "ads"):
        pool = (
            [pk_col]
            + others[:4]
            + list(LAYER_COLUMNS[combo.layer])
            + list(METRIC_COLUMNS)
            + others[4:]
            + list(DIMENSION_COLUMNS)
        )
    elif combo.layer == "app":
        pool = [pk_col] + others + list(DIMENSION_COLUMNS) + list(LAYER_COLUMNS[combo.layer])
    else:
        pool = [pk_col] + list(LAYER_COLUMNS[combo.layer]) + others + list(DIMENSION_COLUMNS)

    if combo.layer != "app":
        pool = pool + list(AUDIT_COLUMNS)
    if with_partition:
        pool = pool + [PARTITION_COLUMN]

    seen: Set[str] = set()
    deduped: List[ColumnSpec] = []
    for col in pool:
        if col[0] in seen:
            continue
        seen.add(col[0])
        deduped.append(col)
    if with_partition:
        regular = [col for col in deduped if col[0] != PARTITION_COLUMN[0]]
        deduped = regular[: target_count - 1] + [PARTITION_COLUMN]
    if len(deduped) < target_count:
        raise ValueError(f"列池不足：{entity.key} 仅 {len(deduped)} 个候选列，目标 {target_count}")
    return deduped[:target_count]


def _table_type(layer: str, qualifier_code: str, seq: int) -> str:
    """表类型跟命名语义对齐：mv→物化视图，view→视图，贴源层以外部表为主。"""
    if qualifier_code == "mv":
        return "materialized_view"
    if qualifier_code == "view":
        return "view"
    if layer == "ods":
        return "external" if seq % 5 else "table"
    return "table"


def _storage_format(source_type: str, layer: str, table_type: str, seq: int) -> str:
    if table_type == "view":
        return "VIEW"
    if table_type == "materialized_view":
        return "OLAP"
    if source_type == "hive":
        if layer == "ads":
            return "ORC"
        if layer in ("dwd", "dws"):
            return "ORC" if seq % 3 == 0 else "PARQUET"
        return "PARQUET"
    return {
        "starrocks": "OLAP",
        "clickhouse": "MergeTree",
        "mysql": "InnoDB",
        "oracle": "Oracle Heap",
        "postgresql": "Heap",
    }.get(source_type, "Heap")


def _row_count_estimate(layer: str, seq: int) -> int:
    if layer == "ods":
        base, span = 5_000_000, 60_000_000
    elif layer == "dwd":
        base, span = 1_000_000, 20_000_000
    elif layer == "dws":
        base, span = 20_000, 800_000
    elif layer == "ads":
        base, span = 5_000, 200_000
    elif layer == "dim":
        base, span = 1_000, 50_000
    else:
        base, span = 20_000, 5_000_000
    return base + (seq * 7919) % span


def _update_freq(combo: TableCombo) -> str:
    if combo.layer in ("ods", "dwd") and combo.qualifier_code in ("hi", "cdc"):
        return "hourly"
    if combo.layer == "dim":
        return "weekly"
    return "daily"


def _table_times(seq: int) -> Tuple[datetime, datetime]:
    updated_at = SEED_BASE_TIME + TABLE_TIME_STEP * seq
    created_at = updated_at - timedelta(days=30 + seq % 120, hours=seq % 24)
    return created_at, updated_at


def _ddl_sql(table_name: str, display_name: str, cols: Sequence[ColumnSpec]) -> str:
    lines: List[str] = []
    for name, data_type, comment, tags in cols[:10]:
        null_sql = " NOT NULL" if ("pk" in tags or "partition" in tags) else ""
        safe_comment = comment.replace("'", "''")
        lines.append(f"  {name} {data_type.upper()}{null_sql} COMMENT '{safe_comment}'")
    body = ",\n".join(lines)
    safe_display = display_name.replace("'", "''")
    return f"CREATE TABLE {table_name} (\n{body}\n) COMMENT='{safe_display}';"


def _remark_for_tags(tags: Tuple[str, ...]) -> Optional[str]:
    parts = [
        REMARK_BY_TAG[tag]
        for tag in ("pii", "amount", "rate", "status", "count", "date", "flag")
        if tag in tags
    ]
    if not parts:
        return None
    return "；".join(parts)


def _prepare_table(
    src: SourceSpec,
    db_spec: DatabaseSpec,
    db_id: int,
    combo: TableCombo,
    seq: int,
    *,
    with_partition: bool,
    args: argparse.Namespace,
) -> _PreparedTable:
    domain = DOMAIN_BY_KEY[combo.domain_key]
    entity = ENTITY_BY_KEY[combo.entity_key]
    scope_label = SCOPE_BY_CODE[combo.scope_code]
    qualifier_label = QUALIFIER_LABEL[combo.layer][combo.qualifier_code]
    use_case = domain.use_cases[seq % len(domain.use_cases)]
    name = _table_name(combo)
    display_name = f"{domain.label}{entity.label}{scope_label}{qualifier_label}"
    if not display_name.endswith("表"):
        display_name += "表"

    target_count = _target_column_count(seq, combo.layer, args.min_columns, args.max_columns)
    col_specs = _select_columns(combo, entity, target_count, seq=seq, with_partition=with_partition)
    has_pii = any("pii" in spec[3] for spec in col_specs)

    table_type = _table_type(combo.layer, combo.qualifier_code, seq)
    created_at, updated_at = _table_times(seq)
    description = (
        f"{domain.label}{entity.label}{scope_label}{qualifier_label}，"
        f"{LAYER_LABELS[combo.layer]}，归属 {db_spec.name} 库，用于{use_case}。"
    )
    ddl_sql = None
    if table_type != "view" and seq % 8 == 0:
        ddl_sql = _ddl_sql(name, display_name, col_specs)

    table_row: Dict[str, Any] = {
        "name": name,
        "display_name": display_name,
        "table_type": table_type,
        "owner": OWNERS[(seq * 3 + len(domain.key)) % len(OWNERS)],
        "description": description,
        "row_count_estimate": _row_count_estimate(combo.layer, seq),
        "storage_format": _storage_format(src.source_type, combo.layer, table_type, seq),
        "ddl_sql": ddl_sql,
        "custom_attributes": {
            "domain": domain.label,
            "subject": entity.label,
            "layer": LAYER_LABELS[combo.layer],
            "scope": scope_label,
            "update_freq": _update_freq(combo),
            "sla_tier": SLA_TIERS[seq % len(SLA_TIERS)],
            "contains_pii": "true" if has_pii else "false",
        },
        "database_id": db_id,
        "is_deleted": 0,
        "uniq_slot": 0,
        "version": 1,
        "created_at": created_at,
        "updated_at": updated_at,
    }
    return _PreparedTable(
        name=name,
        table_row=table_row,
        col_specs=col_specs,
        seq=seq,
        layer=combo.layer,
        domain=domain,
        entity=entity,
        scope_label=scope_label,
        qualifier_label=qualifier_label,
        use_case=use_case,
        db_name=db_spec.name,
        created_at=created_at,
        updated_at=updated_at,
    )


def _column_rows(prep: _PreparedTable, table_id: int) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for idx, (name, data_type, comment, tags) in enumerate(prep.col_specs, start=1):
        is_pk = "pk" in tags
        is_partition = "partition" in tags
        template = DESCRIPTION_TEMPLATES[(prep.seq + idx) % len(DESCRIPTION_TEMPLATES)]
        description = template.format(
            domain_label=prep.domain.label,
            entity_label=prep.entity.label,
            scope_label=prep.scope_label,
            qualifier_label=prep.qualifier_label,
            layer_label=LAYER_LABELS[prep.layer],
            db_name=prep.db_name,
            use_case=prep.use_case,
            comment=comment,
        )
        attrs: Dict[str, Any] = {}
        if "pii" in tags:
            attrs["pii"] = True
            attrs["mask_rule"] = "保留前 3 位与后 4 位"
        if "amount" in tags:
            attrs["unit"] = "CNY"
        if "rate" in tags:
            attrs["precision"] = 4
        rows.append(
            {
                "name": name,
                "data_type": data_type,
                "comment": comment,
                "description": description,
                "remark": _remark_for_tags(tags),
                "ordinal_position": idx,
                "is_primary_key": is_pk,
                "is_nullable": not (is_pk or is_partition),
                "is_partition_key": is_partition,
                "default_value": "0" if "flag" in tags else None,
                "custom_attributes": attrs or None,
                "table_id": table_id,
                "is_deleted": 0,
                "uniq_slot": 0,
                "created_at": prep.created_at + timedelta(seconds=idx),
                "updated_at": prep.updated_at + timedelta(seconds=idx),
            }
        )
    return rows


# ── 数据库准备与批量写入 ───────────────────────────────────────


def _reset_benchmark_data(db: Session) -> None:
    """只清空本脚本负责的 6 个性能测试数据源及其下游库/表/字段，不影响演示数据。"""
    source_names = [spec.name for spec in SOURCE_SPECS]
    ds_ids = [
        row[0]
        for row in db.execute(select(DataSource.id).where(DataSource.name.in_(source_names))).all()
    ]
    if not ds_ids:
        return
    db_ids = [
        row[0]
        for row in db.execute(
            select(DatabaseMeta.id).where(DatabaseMeta.data_source_id.in_(ds_ids))
        ).all()
    ]
    if db_ids:
        table_ids = [
            row[0]
            for row in db.execute(
                select(TableMeta.id).where(TableMeta.database_id.in_(db_ids))
            ).all()
        ]
        if table_ids:
            db.execute(ColumnMeta.__table__.delete().where(ColumnMeta.table_id.in_(table_ids)))
            db.execute(TableMeta.__table__.delete().where(TableMeta.id.in_(table_ids)))
        db.execute(DatabaseMeta.__table__.delete().where(DatabaseMeta.id.in_(db_ids)))
    db.execute(DataSource.__table__.delete().where(DataSource.id.in_(ds_ids)))
    db.commit()
    print(f"[perf-seed] 已清空性能测试数据：{len(ds_ids)} 个数据源 / {len(db_ids)} 个数据库")


def _ensure_containers(db: Session) -> Dict[Tuple[str, str], int]:
    """幂等创建性能测试用的数据源与数据库，返回 {(数据源名, 库名): 库ID}。"""
    ids: Dict[Tuple[str, str], int] = {}
    for src in SOURCE_SPECS:
        ds = db.execute(select(DataSource).where(DataSource.name == src.name)).scalar_one_or_none()
        if ds is None:
            ds = DataSource(
                name=src.name,
                source_type=src.source_type,
                cluster_name=src.cluster_name,
                host=src.host,
                port=src.port,
                owner=src.owner,
                description=src.description,
                custom_attributes=src.custom_attributes,
            )
            db.add(ds)
            db.flush()
        for db_spec in src.databases:
            dm = db.execute(
                select(DatabaseMeta).where(
                    DatabaseMeta.data_source_id == ds.id,
                    DatabaseMeta.name == db_spec.name,
                )
            ).scalar_one_or_none()
            if dm is None:
                dm = DatabaseMeta(
                    data_source_id=ds.id,
                    name=db_spec.name,
                    display_name=db_spec.display_name,
                    owner=db_spec.owner,
                    description=db_spec.description,
                    custom_attributes={"purpose": "performance-test"},
                )
                db.add(dm)
                db.flush()
            ids[(src.name, db_spec.name)] = dm.id
    db.commit()
    return ids


def _seed_database_tables(
    db: Session,
    src: SourceSpec,
    db_spec: DatabaseSpec,
    db_id: int,
    count: int,
    start_seq: int,
    args: argparse.Namespace,
) -> int:
    """向一个数据库写入 count 张表及其字段，返回写入的字段行数。"""
    combos = _table_combos(db_spec)
    if len(combos) < count:
        raise SystemExit(
            f"数据库 {db_spec.name} 只有 {len(combos)} 个有意义的命名组合，"
            f"无法生成 {count} 张不重复的表，请调低 --tables"
        )
    random.Random(f"atlas-perf::{db_spec.name}").shuffle(combos)
    selected = combos[:count]
    with_partition = src.source_type in ("hive", "starrocks", "clickhouse")

    column_total = 0
    for offset in range(0, count, args.table_batch):
        batch = selected[offset : offset + args.table_batch]
        prepared: List[_PreparedTable] = []
        for i, combo in enumerate(batch):
            prepared.append(
                _prepare_table(
                    src,
                    db_spec,
                    db_id,
                    combo,
                    start_seq + offset + i,
                    with_partition=with_partition,
                    args=args,
                )
            )

        db.execute(
            sqlite_insert(TableMeta.__table__).on_conflict_do_nothing(),
            [p.table_row for p in prepared],
        )
        db.commit()

        names = [p.name for p in prepared]
        found = db.execute(
            select(TableMeta.id, TableMeta.name).where(
                TableMeta.database_id == db_id,
                TableMeta.name.in_(names),
                TableMeta.is_deleted.is_(False),
            )
        ).all()
        id_by_name = {name: table_id for table_id, name in found}

        column_rows: List[Dict[str, Any]] = []
        for p in prepared:
            table_id = id_by_name.get(p.name)
            if table_id is None:
                continue
            column_rows.extend(_column_rows(p, table_id))
        for chunk in _chunks(column_rows, args.column_batch):
            db.execute(sqlite_insert(ColumnMeta.__table__).on_conflict_do_nothing(), chunk)
            db.commit()
        column_total += len(column_rows)
    return column_total


def _summary(db: Session, expected_tables: int, expected_columns: int) -> None:
    t = TableMeta.__table__
    c = ColumnMeta.__table__
    d = DatabaseMeta.__table__
    s = DataSource.__table__
    source_names = [spec.name for spec in SOURCE_SPECS]

    joined = t.join(d, t.c.database_id == d.c.id).join(s, d.c.data_source_id == s.c.id)
    actual_tables = int(
        db.execute(
            select(func.count(t.c.id))
            .select_from(joined)
            .where(s.c.name.in_(source_names), t.c.is_deleted.is_(False))
        ).scalar_one()
    )
    actual_columns = int(
        db.execute(
            select(func.count(c.c.id))
            .select_from(
                c.join(t, c.c.table_id == t.c.id)
                .join(d, t.c.database_id == d.c.id)
                .join(s, d.c.data_source_id == s.c.id)
            )
            .where(
                s.c.name.in_(source_names),
                t.c.is_deleted.is_(False),
                c.c.is_deleted.is_(False),
            )
        ).scalar_one()
    )
    print(
        f"[perf-seed] 校验：库内 {actual_tables} 张性能测试表 / {actual_columns} 个字段"
        f"（本次目标 {expected_tables} / {expected_columns}）"
    )
    rows = db.execute(
        select(s.c.name, func.count(t.c.id))
        .select_from(joined)
        .where(s.c.name.in_(source_names))
        .group_by(s.c.name)
        .order_by(s.c.name.asc())
    ).all()
    for name, counted in rows:
        print(f"[perf-seed]   {name}: {int(counted)} 张表")

    sample = db.execute(
        select(t.c.name, t.c.display_name, t.c.table_type, t.c.owner, t.c.description)
        .select_from(joined)
        .where(s.c.name.in_(source_names))
        .order_by(t.c.id.asc())
        .limit(3)
    ).all()
    for row in sample:
        print(
            f"[perf-seed] 样例：{row.name} | {row.display_name} | "
            f"{row.table_type} | {row.owner} | {row.description}"
        )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="向 SQLite 写入有业务语义的性能测试元数据")
    parser.add_argument("--tables", type=int, default=10000, help="表数量，默认 10000")
    parser.add_argument("--min-columns", type=int, default=12, help="每张表最少字段数，默认 12")
    parser.add_argument("--max-columns", type=int, default=24, help="每张表最多字段数，默认 24")
    parser.add_argument("--table-batch", type=int, default=100, help="每批处理的表数量，默认 100")
    parser.add_argument(
        "--column-batch", type=int, default=1000, help="单次写入的字段行数，默认 1000"
    )
    parser.add_argument("--dry-run", action="store_true", help="只打印规模规划，不写数据库")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="先清空本脚本写入的性能测试数据源/库/表/字段，再重新写入",
    )
    args = parser.parse_args()
    for name in ("tables", "min_columns", "max_columns", "table_batch", "column_batch"):
        if getattr(args, name) <= 0:
            parser.error(f"--{name.replace('_', '-')} 必须为正整数")
    if args.min_columns < 2:
        parser.error("--min-columns 至少为 2")
    if args.min_columns > args.max_columns:
        parser.error("--min-columns 不能大于 --max-columns")
    if args.max_columns > 40:
        parser.error("--max-columns 最大为 40")
    return args


def _print_plan(counts_by_db: Dict[str, int], args: argparse.Namespace) -> None:
    print(
        f"[perf-seed] 规划（dry-run）：{len(SOURCE_SPECS)} 个数据源 / "
        f"{sum(len(s.databases) for s in SOURCE_SPECS)} 个数据库 / "
        f"{args.tables} 张表 / 每表 {args.min_columns}~{args.max_columns} 个字段"
    )
    for src in SOURCE_SPECS:
        total = sum(counts_by_db[db.name] for db in src.databases)
        print(f"[perf-seed]   {src.name}: {total} 张表")
    first = SOURCE_SPECS[0].databases[0]
    combos = _table_combos(first)
    sample = combos[:5]
    print(f"[perf-seed]   {first.name} 候选命名组合 {len(combos)} 个，示例：")
    for combo in sample:
        print(f"[perf-seed]     {_table_name(combo)}")


def main() -> int:
    if not RESOLVED_DB_URL.startswith("sqlite"):
        raise SystemExit(f"本脚本仅支持 SQLite，当前数据库为：{RESOLVED_DB_URL}")

    args = _parse_args()
    _validate_vocabulary()
    counts_by_db = _allocate_counts(args.tables)
    if args.dry_run:
        _print_plan(counts_by_db, args)
        return 0

    started = time.perf_counter()
    db: Session = SessionLocal()
    try:
        if args.reset:
            _reset_benchmark_data(db)
        db_ids = _ensure_containers(db)
        print(
            f"[perf-seed] 开始写入 {args.tables} 张表，每表 "
            f"{args.min_columns}~{args.max_columns} 个字段"
        )
        total_tables = 0
        total_columns = 0
        seq = 0
        for src in SOURCE_SPECS:
            src_tables = 0
            src_columns = 0
            for db_spec in src.databases:
                count = counts_by_db[db_spec.name]
                if count <= 0:
                    continue
                db_id = db_ids[(src.name, db_spec.name)]
                column_count = _seed_database_tables(db, src, db_spec, db_id, count, seq, args)
                seq += count
                src_tables += count
                src_columns += column_count
            total_tables += src_tables
            total_columns += src_columns
            print(
                f"[perf-seed] {src.name}：{src_tables} 张表 / {src_columns} 个字段",
                flush=True,
            )
        _summary(db, total_tables, total_columns)
        print(f"[perf-seed] 完成，耗时 {time.perf_counter() - started:.1f} 秒")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
