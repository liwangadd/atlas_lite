from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import verify_password
from app.db.session import SessionLocal
from app.main import app
from app.models.user import User
from app.services.auth import ensure_initial_admin
from tests.conftest import auth_headers


def test_login_and_rbac(client):
    # 未认证拦截
    assert client.get("/api/v1/catalog/data-sources").status_code == 401

    # 错误密码
    bad = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    assert bad.status_code == 401

    # viewer 可读但不可写
    vh = auth_headers(client, "viewer", "viewer123")
    assert client.get("/api/v1/catalog/data-sources", headers=vh).status_code == 200
    assert (
        client.post(
            "/api/v1/catalog/data-sources",
            json={"name": "denied_ds", "source_type": "mysql"},
            headers=vh,
        ).status_code
        == 403
    )

    # steward 可写元数据
    sh = auth_headers(client, "steward", "steward123")
    r = client.get("/api/v1/auth/me", headers=sh)
    assert r.status_code == 200
    assert r.json()["role"] == "steward"


def test_full_catalog_lineage_propagation_glossary_audit_flow(client):
    ah = auth_headers(client, "admin", "admin123")

    # 1. 创建数据源 / 数据库 / 两张表（上下游）
    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_flow", "source_type": "mysql", "owner": "tester"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    ds_id = ds_r.json()["id"]

    # 重复创建触发 409
    dup_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_flow", "source_type": "mysql"},
        headers=ah,
    )
    assert dup_r.status_code == 409

    db_r = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_id, "name": "db_flow"},
        headers=ah,
    )
    assert db_r.status_code == 201, db_r.text
    db_id = db_r.json()["id"]

    t1 = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "src_user",
            "description": "源用户表",
            "columns": [
                {"name": "id", "data_type": "bigint", "is_primary_key": True, "is_nullable": False},
                {"name": "phone", "data_type": "varchar(32)", "comment": "手机号"},
            ],
        },
        headers=ah,
    )
    assert t1.status_code == 201, t1.text
    t1_id = t1.json()["id"]
    t1_ver = t1.json()["version"]

    # 乐观锁校验：旧版本冲突返回 409
    upd_ok = client.put(
        f"/api/v1/catalog/tables/{t1_id}",
        json={"description": "源用户表v2", "version": t1_ver},
        headers=ah,
    )
    assert upd_ok.status_code == 200
    upd_stale = client.put(
        f"/api/v1/catalog/tables/{t1_id}",
        json={"description": "源用户表stale", "version": t1_ver},
        headers=ah,
    )
    assert upd_stale.status_code == 409
    assert upd_stale.json()["code"] == "VERSION_CONFLICT"

    t2 = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "mid_user",
            "columns": [{"name": "id", "data_type": "bigint"}],
        },
        headers=ah,
    )
    t3 = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "dst_summary",
            "columns": [{"name": "cnt", "data_type": "bigint"}],
        },
        headers=ah,
    )
    assert t2.status_code == 201 and t3.status_code == 201
    t2_id, t3_id = t2.json()["id"], t3.json()["id"]

    # 2. 创建两跳血缘：t1 -> p1 -> t2 -> p2 -> t3
    p1 = client.post(
        "/api/v1/lineage/processes",
        json={"name": "etl_1", "process_type": "spark", "input_table_ids": [t1_id], "output_table_ids": [t2_id]},
        headers=ah,
    )
    p2 = client.post(
        "/api/v1/lineage/processes",
        json={"name": "etl_2", "process_type": "sql", "input_table_ids": [t2_id], "output_table_ids": [t3_id]},
        headers=ah,
    )
    assert p1.status_code == 201 and p2.status_code == 201

    graph = client.get(f"/api/v1/lineage/graph?table_id={t2_id}&direction=both&depth=2", headers=ah)
    assert graph.status_code == 200
    node_ids = {n["id"] for n in graph.json()["nodes"]}
    assert {f"table:{t1_id}", f"table:{t2_id}", f"table:{t3_id}"} <= node_ids

    # 3. 分类标签 + 双通道传播（血缘 + 字段）+ 单点屏蔽
    cls_r = client.post(
        "/api/v1/classifications",
        json={"name": "PII_FLOW", "color": "red"},
        headers=ah,
    )
    assert cls_r.status_code == 201
    cls_id = cls_r.json()["id"]

    att_r = client.post(
        "/api/v1/classifications/attach",
        json={
            "entity_type": "table",
            "entity_id": t1_id,
            "classification_id": cls_id,
            "propagate_to_lineage": True,
            "propagate_to_columns": True,
        },
        headers=ah,
    )
    assert att_r.status_code == 201

    # t1 字段继承标签
    t1_detail = client.get(f"/api/v1/catalog/tables/{t1_id}", headers=ah).json()
    assert any(tg["classification_name"] == "PII_FLOW" and tg["source"] == "propagated" for tg in t1_detail["columns"][1]["tags"])

    # t2 和 t3 都收到血缘传播标签
    t3_tags = client.get(f"/api/v1/classifications/entity/table/{t3_id}", headers=ah).json()
    assert any(tg["classification_name"] == "PII_FLOW" and not tg["blocked"] for tg in t3_tags)

    # 在 t2 屏蔽传播：t2 标记为 blocked，且 t3 不再收到来自 t1 的该标签
    blk_r = client.post(
        "/api/v1/classifications/blocks",
        json={
            "entity_type": "table",
            "entity_id": t2_id,
            "classification_id": cls_id,
            "source_entity_type": "table",
            "source_entity_id": t1_id,
            "reason": "脱敏完成",
        },
        headers=ah,
    )
    assert blk_r.status_code == 201
    blk_id = blk_r.json()["id"]

    t2_tags_after = client.get(f"/api/v1/classifications/entity/table/{t2_id}", headers=ah).json()
    assert any(tg["classification_name"] == "PII_FLOW" and tg["blocked"] for tg in t2_tags_after)
    t3_tags_after = client.get(f"/api/v1/classifications/entity/table/{t3_id}", headers=ah).json()
    assert not any(tg["classification_name"] == "PII_FLOW" for tg in t3_tags_after)

    # 解除屏蔽后恢复传播
    assert client.delete(f"/api/v1/classifications/blocks/{blk_id}", headers=ah).status_code == 204
    t3_tags_restored = client.get(f"/api/v1/classifications/entity/table/{t3_id}", headers=ah).json()
    assert any(tg["classification_name"] == "PII_FLOW" and not tg["blocked"] for tg in t3_tags_restored)

    # 4. 术语表关联
    gc = client.post("/api/v1/glossary/categories", json={"name": "测试域"}, headers=ah)
    assert gc.status_code == 201
    gt = client.post(
        "/api/v1/glossary/terms",
        json={"category_id": gc.json()["id"], "name": "活跃用户", "abbreviation": "DAU"},
        headers=ah,
    )
    assert gt.status_code == 201
    lnk = client.post(
        "/api/v1/glossary/links",
        json={"term_id": gt.json()["id"], "entity_type": "table", "entity_id": t3_id},
        headers=ah,
    )
    assert lnk.status_code == 201
    assert len(client.get(f"/api/v1/glossary/terms/{gt.json()['id']}", headers=ah).json()["linked_assets"]) == 1

    # 5. 搜索 & Facets & Quick Search
    sr = client.get("/api/v1/search?keyword=src_user", headers=ah)
    assert sr.status_code == 200 and sr.json()["total"] >= 1
    assert "entity_type" in sr.json()["facets"]
    qs = client.get("/api/v1/search/quick?keyword=DAU", headers=ah)
    assert qs.status_code == 200 and any(i["entity_type"] == "glossary_term" for i in qs.json())

    # 6. 收藏与保存搜索
    fav = client.post(
        "/api/v1/workspace/favorites/toggle",
        json={"entity_type": "table", "entity_id": t1_id},
        headers=ah,
    )
    assert fav.status_code == 200 and fav.json()["favorited"] is True
    fav_list = client.get("/api/v1/workspace/favorites", headers=ah).json()
    assert fav_list["total"] >= 1 and len(fav_list["items"]) >= 1
    ss = client.post(
        "/api/v1/workspace/saved-searches",
        json={"name": "敏感表", "keyword": "user", "filters_json": {"classification_id": str(cls_id)}},
        headers=ah,
    )
    assert ss.status_code == 201

    # 7. 审计日志留痕（含更新 diff）
    logs = client.get(f"/api/v1/audit/logs?entity_type=table&entity_id={t1_id}", headers=ah)
    assert logs.status_code == 200
    assert any(item["action"] == "update" and item["changes"] for item in logs.json()["items"])

    # 8. 软删除让位重建同名表
    assert client.delete(f"/api/v1/catalog/tables/{t3_id}", headers=ah).status_code == 204
    t3_recreate = client.post(
        "/api/v1/catalog/tables",
        json={"database_id": db_id, "name": "dst_summary", "columns": []},
        headers=ah,
    )
    assert t3_recreate.status_code == 201


def test_ddl_parse_import_and_export(client):
    ah = auth_headers(client, "admin", "admin123")
    ds_r = client.post("/api/v1/catalog/data-sources", json={"name": "ds_ddl", "source_type": "hive"}, headers=ah)
    db_r = client.post("/api/v1/catalog/databases", json={"data_source_id": ds_r.json()["id"], "name": "db_ddl"}, headers=ah)
    db_id = db_r.json()["id"]

    ddl = """
    CREATE EXTERNAL TABLE ods.ods_payment_log (
      pay_id BIGINT NOT NULL COMMENT '支付流水ID',
      order_id BIGINT NOT NULL COMMENT '订单ID',
      amount DECIMAL(12,2) COMMENT '金额',
      PRIMARY KEY (pay_id)
    ) COMMENT '支付流水表'
    PARTITIONED BY (dt STRING COMMENT '分区日期')
    STORED AS PARQUET;
    """
    parsed = client.post("/api/v1/ingestion/ddl/parse", json={"sql_text": ddl}, headers=ah)
    assert parsed.status_code == 200, parsed.text
    tables = parsed.json()["tables"]
    assert len(tables) == 1
    assert tables[0]["name"] == "ods_payment_log"
    assert tables[0]["table_type"] == "external"
    assert len(tables[0]["columns"]) == 4
    assert any(c["name"] == "dt" and c["is_partition_key"] for c in tables[0]["columns"])

    committed = client.post(
        "/api/v1/ingestion/ddl/commit",
        json={"database_id": db_id, "owner": "ddl_bot", "tables": tables},
        headers=ah,
    )
    assert committed.status_code == 200
    assert committed.json()["created_tables"] == 1
    assert committed.json()["created_columns"] == 4

    for fmt in ("json", "csv", "xlsx"):
        exp = client.get(f"/api/v1/ingestion/export?fmt={fmt}&database_id={db_id}", headers=ah)
        assert exp.status_code == 200
        assert len(exp.content) > 10


def test_table_display_name_and_column_detail_fields(client):
    ah = auth_headers(client, "admin", "admin123")
    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_cn_meta", "source_type": "mysql"},
        headers=ah,
    )
    db_r = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_r.json()["id"], "name": "db_cn_meta"},
        headers=ah,
    )
    db_id = db_r.json()["id"]

    t_r = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "t_cn_meta",
            "display_name": "中文展示表",
            "description": "用于验证中文展示名与字段扩展元数据",
            "columns": [
                {
                    "name": "col_id",
                    "data_type": "bigint",
                    "comment": "主键编号",
                    "description": "订单唯一编号，全局自增",
                    "remark": "禁止人工修改",
                }
            ],
        },
        headers=ah,
    )
    assert t_r.status_code == 201, t_r.text
    table = t_r.json()
    table_id = table["id"]
    col = table["columns"][0]
    assert col["comment"] == "主键编号"
    assert col["description"] == "订单唯一编号，全局自增"
    assert col["remark"] == "禁止人工修改"

    # 更新字段说明与备注（保持中文名）
    col_id = col["id"]
    upd = client.put(
        f"/api/v1/catalog/columns/{col_id}",
        json={"description": "更新后的字段说明", "remark": "更新后的备注"},
        headers=ah,
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["description"] == "更新后的字段说明"
    assert upd.json()["remark"] == "更新后的备注"
    assert upd.json()["comment"] == "主键编号"

    # 表详情与列表返回中文展示名
    detail = client.get(f"/api/v1/catalog/tables/{table_id}", headers=ah)
    assert detail.status_code == 200
    assert detail.json()["display_name"] == "中文展示表"

    # 全局搜索返回 display_name 且支持按字段说明/备注关键词命中
    sr = client.get("/api/v1/search?keyword=更新后的字段说明", headers=ah)
    assert sr.status_code == 200
    items = sr.json()["items"]
    assert any(i["entity_type"] == "column" and i["entity_id"] == col_id for i in items)
    table_sr = client.get("/api/v1/search?keyword=中文展示表", headers=ah)
    assert table_sr.status_code == 200
    assert any(
        i["entity_type"] == "table" and i["display_name"] == "中文展示表"
        for i in table_sr.json()["items"]
    )


def test_catalog_tree_lazy_loading(client):
    ah = auth_headers(client, "admin", "admin123")

    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_lazy_tree", "source_type": "mysql"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    ds_id = ds_r.json()["id"]

    db_r = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_id, "name": "db_lazy_tree"},
        headers=ah,
    )
    assert db_r.status_code == 201, db_r.text
    db_id = db_r.json()["id"]

    for name in ("tbl_lazy_a", "tbl_lazy_b"):
        t_r = client.post(
            "/api/v1/catalog/tables",
            json={"database_id": db_id, "name": name, "columns": []},
            headers=ah,
        )
        assert t_r.status_code == 201, t_r.text

    # 根层只返回数据源，不内嵌子节点，但带计数与子节点标记
    root_r = client.get("/api/v1/catalog/tree", headers=ah)
    assert root_r.status_code == 200, root_r.text
    root = root_r.json()
    assert all(node["node_type"] == "data_source" and node["children"] == [] for node in root)
    ds_node = next(node for node in root if node["key"] == f"data_source:{ds_id}")
    assert ds_node["has_children"] is True
    assert ds_node["table_count"] == 2

    # 展开数据源才返回数据库
    db_r2 = client.get(
        "/api/v1/catalog/tree",
        params={"parent_key": f"data_source:{ds_id}"},
        headers=ah,
    )
    assert db_r2.status_code == 200, db_r2.text
    db_nodes = db_r2.json()
    assert len(db_nodes) == 1
    db_node = db_nodes[0]
    assert db_node["key"] == f"database:{db_id}"
    assert db_node["children"] == []
    assert db_node["has_children"] is True
    assert db_node["table_count"] == 2

    # 展开数据库才返回表
    tbl_r = client.get(
        "/api/v1/catalog/tree",
        params={"parent_key": f"database:{db_id}"},
        headers=ah,
    )
    assert tbl_r.status_code == 200, tbl_r.text
    table_nodes = tbl_r.json()
    assert [n["title"] for n in table_nodes] == ["tbl_lazy_a", "tbl_lazy_b"]
    assert all(
        n["node_type"] == "table" and n["has_children"] is False and n["table_count"] == 0
        for n in table_nodes
    )

    # 非法标识与不存在的节点
    bad_r = client.get("/api/v1/catalog/tree", params={"parent_key": "foo:1"}, headers=ah)
    assert bad_r.status_code == 422
    assert bad_r.json()["code"] == "INVALID_TREE_NODE"
    missing_r = client.get(
        "/api/v1/catalog/tree",
        params={"parent_key": "data_source:999999"},
        headers=ah,
    )
    assert missing_r.status_code == 404
    assert missing_r.json()["code"] == "DATA_SOURCE_NOT_FOUND"


def test_catalog_overview_and_table_list_optimization(client):
    ah = auth_headers(client, "admin", "admin123")

    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_overview_opt", "source_type": "mysql"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    ds_id = ds_r.json()["id"]
    db_r = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_id, "name": "db_overview_opt"},
        headers=ah,
    )
    assert db_r.status_code == 201, db_r.text
    db_id = db_r.json()["id"]

    def create_table(name: str, **extra):
        payload = {"database_id": db_id, "name": name, "columns": [], **extra}
        resp = client.post("/api/v1/catalog/tables", json=payload, headers=ah)
        assert resp.status_code == 201, resp.text
        return resp.json()["id"]

    alpha_id = create_table(
        "opt_alpha",
        display_name="订单表",
        description="订单明细数据",
        owner="alice",
        columns=[
            {"name": "id", "data_type": "bigint"},
            {"name": "amount", "data_type": "decimal(18,2)"},
        ],
    )
    beta_id = create_table("opt_beta", display_name="用户表", owner="bob")
    gamma_id = create_table("opt_gamma", description="支付流水", owner="alice")
    delta_id = create_table("opt_delta", display_name="订单汇总", owner="carol")

    cls_r = client.post(
        "/api/v1/classifications",
        json={"name": "OPT_TAG", "color": "green"},
        headers=ah,
    )
    assert cls_r.status_code == 201, cls_r.text
    cls_id = cls_r.json()["id"]
    att_r = client.post(
        "/api/v1/classifications/attach",
        json={
            "entity_type": "table",
            "entity_id": beta_id,
            "classification_id": cls_id,
            "propagate_to_lineage": True,
            "propagate_to_columns": False,
        },
        headers=ah,
    )
    assert att_r.status_code == 201, att_r.text
    proc_r = client.post(
        "/api/v1/lineage/processes",
        json={
            "name": "etl_opt_beta_delta",
            "process_type": "sql",
            "input_table_ids": [beta_id],
            "output_table_ids": [delta_id],
        },
        headers=ah,
    )
    assert proc_r.status_code == 201, proc_r.text

    # 概览接口与旧接口口径一致
    overview = client.get("/api/v1/catalog/overview", headers=ah)
    assert overview.status_code == 200, overview.text
    body = overview.json()
    dss = client.get("/api/v1/catalog/data-sources", headers=ah).json()
    dbs = client.get("/api/v1/catalog/databases", headers=ah).json()
    clss = client.get("/api/v1/classifications", headers=ah).json()
    root = client.get("/api/v1/catalog/tree", headers=ah).json()
    assert body["data_sources"] == dss
    assert body["databases"] == dbs
    assert body["classifications"] == clss
    assert body["data_source_count"] == len(dss)
    assert body["database_count"] == len(dbs)
    assert body["classification_count"] == len(clss)
    assert body["table_count"] == sum(item["table_count"] for item in dss)
    assert [n["key"] for n in body["tree_roots"]] == [n["key"] for n in root]
    assert [n["table_count"] for n in body["tree_roots"]] == [n["table_count"] for n in root]
    ds_node = next(n for n in body["tree_roots"] if n["id"] == ds_id)
    assert ds_node["table_count"] == 4 and ds_node["has_children"] is True

    # 列表：SQL 过滤 + 分页，当前页装配字段数/标签
    page1 = client.get(
        "/api/v1/catalog/tables",
        params={"database_id": db_id, "page": 1, "page_size": 2},
        headers=ah,
    )
    assert page1.status_code == 200, page1.text
    p1 = page1.json()
    assert p1["total"] == 4 and len(p1["items"]) == 2
    page2 = client.get(
        "/api/v1/catalog/tables",
        params={"database_id": db_id, "page": 2, "page_size": 2},
        headers=ah,
    ).json()
    assert page2["total"] == 4 and len(page2["items"]) == 2
    assert {i["id"] for i in p1["items"]} | {i["id"] for i in page2["items"]} == {
        alpha_id,
        beta_id,
        gamma_id,
        delta_id,
    }
    empty_page = client.get(
        "/api/v1/catalog/tables",
        params={"database_id": db_id, "page": 9, "page_size": 2},
        headers=ah,
    ).json()
    assert empty_page["items"] == [] and empty_page["total"] == 4

    kw = client.get(
        "/api/v1/catalog/tables",
        params={"database_id": db_id, "keyword": "订单", "page_size": 50},
        headers=ah,
    ).json()
    assert kw["total"] == 2
    assert {i["name"] for i in kw["items"]} == {"opt_alpha", "opt_delta"}
    alpha_item = next(i for i in kw["items"] if i["name"] == "opt_alpha")
    assert alpha_item["column_count"] == 2

    by_owner = client.get(
        "/api/v1/catalog/tables",
        params={"database_id": db_id, "owner": "alice", "page_size": 50},
        headers=ah,
    ).json()
    assert by_owner["total"] == 2
    assert {i["id"] for i in by_owner["items"]} == {alpha_id, gamma_id}

    by_ds = client.get(
        "/api/v1/catalog/tables",
        params={"data_source_id": ds_id, "page_size": 50},
        headers=ah,
    ).json()
    assert by_ds["total"] == 4

    # 分类筛选包含血缘传播生效标签，且仍按分页返回
    tagged = client.get(
        "/api/v1/catalog/tables",
        params={"database_id": db_id, "classification_id": cls_id, "page_size": 50},
        headers=ah,
    ).json()
    assert tagged["total"] == 2
    assert {i["id"] for i in tagged["items"]} == {beta_id, delta_id}

    # 软删表后：概览计数、直接打标计数与分类筛选同步回落
    del_r = client.delete(f"/api/v1/catalog/tables/{beta_id}", headers=ah)
    assert del_r.status_code == 204
    overview_after = client.get("/api/v1/catalog/overview", headers=ah).json()
    assert overview_after["table_count"] == body["table_count"] - 1
    cls_after = client.get("/api/v1/classifications", headers=ah).json()
    assert next(c for c in cls_after if c["id"] == cls_id)["attached_count"] == 0
    tagged_after = client.get(
        "/api/v1/catalog/tables",
        params={"database_id": db_id, "classification_id": cls_id, "page_size": 50},
        headers=ah,
    ).json()
    assert tagged_after["total"] == 0 and tagged_after["items"] == []


def test_search_type_scope(client):
    """全局搜索与快捷键搜索支持按实体类型限定（对应前端 Alfred 风格类型前缀）。"""
    ah = auth_headers(client, "admin", "admin123")

    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_scopeprobe", "source_type": "mysql"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    db_r = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_r.json()["id"], "name": "db_scopeprobe"},
        headers=ah,
    )
    assert db_r.status_code == 201, db_r.text
    tbl_r = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_r.json()["id"],
            "name": "scopeprobe_table",
            "description": "scopeprobe 演示表",
            "columns": [
                {"name": "scopeprobe_col", "data_type": "varchar(64)", "comment": "scopeprobe 列"},
                {"name": "scopeprobe_order_ref", "data_type": "bigint", "comment": "订单引用"},
                {
                    "name": "scopeprobe_pay_amt",
                    "data_type": "decimal(12,2)",
                    "comment": "实付金额",
                    "description": "订单实付金额",
                    "remark": "统计 GMV 时需过滤 order_status = 'TEST' 的测试单",
                },
            ],
        },
        headers=ah,
    )
    assert tbl_r.status_code == 201, tbl_r.text

    cls_r = client.post(
        "/api/v1/classifications",
        json={"name": "scopeprobe_tag", "color": "blue"},
        headers=ah,
    )
    assert cls_r.status_code == 201, cls_r.text

    gc_r = client.post("/api/v1/glossary/categories", json={"name": "scopeprobe 域"}, headers=ah)
    assert gc_r.status_code == 201, gc_r.text
    term_r = client.post(
        "/api/v1/glossary/terms",
        json={"category_id": gc_r.json()["id"], "name": "scopeprobe_term", "abbreviation": "SP"},
        headers=ah,
    )
    assert term_r.status_code == 201, term_r.text

    proc_r = client.post(
        "/api/v1/lineage/processes",
        json={"name": "scopeprobe_process", "process_type": "sql"},
        headers=ah,
    )
    assert proc_r.status_code == 201, proc_r.text

    # 同一关键词命中多种类型，未限定类型时返回多个桶
    all_r = client.get("/api/v1/search/quick", params={"keyword": "scopeprobe"}, headers=ah)
    assert all_r.status_code == 200, all_r.text
    assert len({i["entity_type"] for i in all_r.json()}) >= 4

    # 快捷搜索按类型限定：结果只含目标类型且非空
    for etype in ("table", "column", "classification", "glossary_term", "process"):
        q_r = client.get(
            "/api/v1/search/quick",
            params={"keyword": "scopeprobe", "entity_type": etype},
            headers=ah,
        )
        assert q_r.status_code == 200, q_r.text
        bucket = q_r.json()
        assert bucket and all(i["entity_type"] == etype for i in bucket), (etype, bucket)

    # 仅指定类型、关键词为空时按该类型浏览（Alfred 风格「表 + 空格」）
    tbl_only = client.get(
        "/api/v1/search/quick",
        params={"keyword": "", "entity_type": "table"},
        headers=ah,
    )
    assert tbl_only.status_code == 200, tbl_only.text
    assert tbl_only.json() and all(i["entity_type"] == "table" for i in tbl_only.json())

    # 字段搜索只匹配字段自身属性：按表名限定搜索字段不应带出该表全部字段
    tbl_name_cols = client.get(
        "/api/v1/search/quick",
        params={"keyword": "scopeprobe_table", "entity_type": "column"},
        headers=ah,
    )
    assert tbl_name_cols.status_code == 200, tbl_name_cols.text
    assert tbl_name_cols.json() == []
    tbl_name_sr = client.get(
        "/api/v1/search",
        params={"keyword": "scopeprobe_table"},
        headers=ah,
    )
    assert tbl_name_sr.status_code == 200, tbl_name_sr.text
    assert tbl_name_sr.json()["items"]
    assert all(i["entity_type"] == "table" for i in tbl_name_sr.json()["items"])

    # 长文本按词边界匹配：remark 里顺带提到的 order_status 不应让 pay_amt 命中关键词 order
    order_cols = client.get(
        "/api/v1/search/quick",
        params={"keyword": "order", "entity_type": "column"},
        headers=ah,
    )
    assert order_cols.status_code == 200, order_cols.text
    order_titles = [i["title"] for i in order_cols.json()]
    assert any(t.endswith(".scopeprobe_order_ref") for t in order_titles)
    assert not any(t.endswith(".scopeprobe_pay_amt") for t in order_titles)
    # 字段名仍按子串匹配：order 能命中 order_status 之类的标识符片段，此处验证中文关键词仍按子串命中注释
    zh_cols = client.get(
        "/api/v1/search/quick",
        params={"keyword": "实付", "entity_type": "column"},
        headers=ah,
    )
    assert zh_cols.status_code == 200, zh_cols.text
    assert any(i["title"].endswith(".scopeprobe_pay_amt") for i in zh_cols.json())

    # 全局搜索接口与快捷搜索保持一致的 entity_type 过滤语义
    col_sr = client.get(
        "/api/v1/search",
        params={"keyword": "scopeprobe", "entity_type": "column"},
        headers=ah,
    )
    assert col_sr.status_code == 200, col_sr.text
    assert col_sr.json()["total"] >= 1
    assert all(i["entity_type"] == "column" for i in col_sr.json()["items"])


def test_search_sql_pushdown_filters_facets_and_pagination(client):
    """搜索过滤/分页/分面下推到 SQL 后的语义回归（含跨类型分页与分面忽略筛选）。"""
    ah = auth_headers(client, "admin", "admin123")

    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_pushdown", "source_type": "mysql"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    db_r = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_r.json()["id"], "name": "db_pushdown"},
        headers=ah,
    )
    assert db_r.status_code == 201, db_r.text
    tbl_r = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_r.json()["id"],
            "name": "pushdown_tbl",
            "columns": [
                {"name": "pushdown_col", "data_type": "varchar(32)", "comment": "演示列"}
            ],
        },
        headers=ah,
    )
    assert tbl_r.status_code == 201, tbl_r.text
    table_id = tbl_r.json()["id"]

    cls_r = client.post(
        "/api/v1/classifications",
        json={"name": "pushdown_tag", "color": "blue"},
        headers=ah,
    )
    assert cls_r.status_code == 201, cls_r.text
    cls_id = cls_r.json()["id"]
    att_r = client.post(
        "/api/v1/classifications/attach",
        json={
            "entity_type": "table",
            "entity_id": table_id,
            "classification_id": cls_id,
            "propagate_to_lineage": False,
            "propagate_to_columns": True,
        },
        headers=ah,
    )
    assert att_r.status_code == 201, att_r.text

    gc_r = client.post("/api/v1/glossary/categories", json={"name": "pushdown 域"}, headers=ah)
    assert gc_r.status_code == 201, gc_r.text
    term_r = client.post(
        "/api/v1/glossary/terms",
        json={"category_id": gc_r.json()["id"], "name": "pushdown_term"},
        headers=ah,
    )
    assert term_r.status_code == 201, term_r.text

    # 跨类型分页：按 table → column → classification → glossary_term 顺序切片
    page1 = client.get(
        "/api/v1/search",
        params={"keyword": "pushdown", "page": 1, "page_size": 2},
        headers=ah,
    )
    assert page1.status_code == 200, page1.text
    d1 = page1.json()
    assert d1["total"] == 4
    assert [i["entity_type"] for i in d1["items"]] == ["table", "column"]
    page2 = client.get(
        "/api/v1/search",
        params={"keyword": "pushdown", "page": 2, "page_size": 2},
        headers=ah,
    )
    assert [i["entity_type"] for i in page2.json()["items"]] == [
        "classification",
        "glossary_term",
    ]

    # 分面计数基于关键词命中集：加 entity_type 过滤后仍能看到其它类型桶
    filtered = client.get(
        "/api/v1/search",
        params={"keyword": "pushdown", "entity_type": "table"},
        headers=ah,
    )
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["total"] == 1
    entity_facet = {b["value"]: b["count"] for b in filtered.json()["facets"]["entity_type"]}
    assert entity_facet == {"table": 1, "column": 1, "classification": 1, "glossary_term": 1}

    # 标签筛选：表与字段走有效标签映射（列继承所属表标签），分类标签命中的是自己的 ID
    tagged = client.get(
        "/api/v1/search",
        params={"keyword": "pushdown", "classification_id": cls_id},
        headers=ah,
    )
    assert tagged.status_code == 200, tagged.text
    tagged_types = [i["entity_type"] for i in tagged.json()["items"]]
    assert tagged.json()["total"] == 3
    assert tagged_types == ["table", "column", "classification"]


def test_favorites_search_sort_pagination(client):
    ah = auth_headers(client, "admin", "admin123")

    # 清空既有收藏，隔离用例数据
    existing = client.get("/api/v1/workspace/favorites", params={"page_size": 200}, headers=ah)
    assert existing.status_code == 200
    for fav in existing.json()["items"]:
        del_r = client.delete(f"/api/v1/workspace/favorites/{fav['id']}", headers=ah)
        assert del_r.status_code == 204

    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_favpage", "source_type": "mysql"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    db_r = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_r.json()["id"], "name": "db_favpage"},
        headers=ah,
    )
    assert db_r.status_code == 201, db_r.text
    db_id = db_r.json()["id"]

    fav_ids = []
    for name, note in (("fav_alpha", "核心订单表"), ("fav_beta", "用户明细"), ("fav_gamma", None)):
        t_r = client.post(
            "/api/v1/catalog/tables",
            json={"database_id": db_id, "name": name, "columns": []},
            headers=ah,
        )
        assert t_r.status_code == 201, t_r.text
        f_r = client.post(
            "/api/v1/workspace/favorites",
            json={"entity_type": "table", "entity_id": t_r.json()["id"], "note": note},
            headers=ah,
        )
        assert f_r.status_code == 201, f_r.text
        fav_ids.append(f_r.json()["id"])

    db_fav = client.post(
        "/api/v1/workspace/favorites",
        json={"entity_type": "database", "entity_id": db_id, "note": "核心库"},
        headers=ah,
    )
    assert db_fav.status_code == 201, db_fav.text
    fav_ids.append(db_fav.json()["id"])

    # 分页 + type_counts 统计全部收藏，不受 keyword / entity_type / 分页影响
    p1 = client.get("/api/v1/workspace/favorites", params={"page": 1, "page_size": 2}, headers=ah)
    assert p1.status_code == 200, p1.text
    body1 = p1.json()
    assert body1["total"] == 4
    assert body1["page"] == 1 and body1["page_size"] == 2
    assert len(body1["items"]) == 2
    assert body1["type_counts"] == {"table": 3, "database": 1}
    # 默认按收藏时间倒序（同一时间按 id 倒序）
    assert [item["id"] for item in body1["items"]] == sorted(fav_ids, reverse=True)[:2]

    p2 = client.get(
        "/api/v1/workspace/favorites", params={"page": 2, "page_size": 2}, headers=ah
    ).json()
    assert p2["total"] == 4 and len(p2["items"]) == 2
    first_page_ids = {item["id"] for item in body1["items"]}
    second_page_ids = {item["id"] for item in p2["items"]}
    assert first_page_ids | second_page_ids == set(fav_ids)

    empty_page = client.get(
        "/api/v1/workspace/favorites", params={"page": 9, "page_size": 2}, headers=ah
    ).json()
    assert empty_page["items"] == [] and empty_page["total"] == 4

    # 最早收藏在前
    oldest = client.get(
        "/api/v1/workspace/favorites",
        params={"sort_by": "created_at", "sort_order": "asc", "page_size": 200},
        headers=ah,
    ).json()
    assert oldest["items"][0]["id"] == fav_ids[0]

    # 名称排序（不区分大小写）与倒序
    by_name = client.get(
        "/api/v1/workspace/favorites",
        params={"sort_by": "name", "sort_order": "asc", "page_size": 200},
        headers=ah,
    ).json()
    assert [i["entity_name"] for i in by_name["items"]] == [
        "db_favpage",
        "fav_alpha",
        "fav_beta",
        "fav_gamma",
    ]
    by_name_desc = client.get(
        "/api/v1/workspace/favorites",
        params={"sort_by": "name", "sort_order": "desc", "page_size": 200},
        headers=ah,
    ).json()
    assert [i["entity_name"] for i in by_name_desc["items"]] == [
        "fav_gamma",
        "fav_beta",
        "fav_alpha",
        "db_favpage",
    ]

    # 关键词匹配备注 / 名称，不区分大小写；type_counts 仍为全量
    kw_note = client.get(
        "/api/v1/workspace/favorites", params={"keyword": "核心"}, headers=ah
    ).json()
    assert kw_note["total"] == 2
    assert {i["entity_name"] for i in kw_note["items"]} == {"fav_alpha", "db_favpage"}
    assert kw_note["type_counts"] == {"table": 3, "database": 1}

    kw_upper = client.get(
        "/api/v1/workspace/favorites", params={"keyword": "FAV_BETA"}, headers=ah
    ).json()
    assert [i["entity_name"] for i in kw_upper["items"]] == ["fav_beta"]

    # 类型过滤与组合条件
    typed = client.get(
        "/api/v1/workspace/favorites", params={"entity_type": "database"}, headers=ah
    ).json()
    assert typed["total"] == 1 and typed["items"][0]["entity_name"] == "db_favpage"
    combo = client.get(
        "/api/v1/workspace/favorites",
        params={"entity_type": "table", "keyword": "核心"},
        headers=ah,
    ).json()
    assert combo["total"] == 1 and combo["items"][0]["entity_name"] == "fav_alpha"

    # 非法参数校验
    bad_sort = client.get("/api/v1/workspace/favorites", params={"sort_by": "oops"}, headers=ah)
    assert bad_sort.status_code == 422
    assert (
        client.get(
            "/api/v1/workspace/favorites", params={"entity_type": "column"}, headers=ah
        ).status_code
        == 422
    )
    assert (
        client.get("/api/v1/workspace/favorites", params={"page_size": 201}, headers=ah).status_code
        == 422
    )

    # 移除收藏后 total 与 type_counts 同步变化
    assert client.delete(f"/api/v1/workspace/favorites/{fav_ids[0]}", headers=ah).status_code == 204
    after = client.get("/api/v1/workspace/favorites", params={"page_size": 200}, headers=ah).json()
    assert after["total"] == 3
    assert after["type_counts"] == {"table": 2, "database": 1}


def test_favorites_list_does_not_scan_full_entity_tables(client):
    """收藏列表只按收藏引用的实体 ID 定向回查，禁止对 table_meta 等实体表做无范围全表扫描。"""
    from sqlalchemy import event

    from app.db.session import engine

    ah = auth_headers(client, "admin", "admin123")

    # 隔离用例：清空既有收藏
    existing = client.get("/api/v1/workspace/favorites", params={"page_size": 200}, headers=ah)
    assert existing.status_code == 200
    for fav in existing.json()["items"]:
        del_r = client.delete(f"/api/v1/workspace/favorites/{fav['id']}", headers=ah)
        assert del_r.status_code == 204

    ds_id = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_fav_scan", "source_type": "mysql"},
        headers=ah,
    ).json()["id"]
    db_id = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_id, "name": "db_fav_scan"},
        headers=ah,
    ).json()["id"]
    src_id = client.post(
        "/api/v1/catalog/tables",
        json={"database_id": db_id, "name": "fav_scan_src", "columns": []},
        headers=ah,
    ).json()["id"]
    dst_id = client.post(
        "/api/v1/catalog/tables",
        json={"database_id": db_id, "name": "fav_scan_dst", "columns": []},
        headers=ah,
    ).json()["id"]
    cls_id = client.post(
        "/api/v1/classifications", json={"name": "FAV_SCAN_TAG", "color": "red"}, headers=ah
    ).json()["id"]
    cat_r = client.post(
        "/api/v1/glossary/categories", json={"name": "收藏扫描分类"}, headers=ah
    )
    cat_id = cat_r.json()["id"]
    term_id = client.post(
        "/api/v1/glossary/terms",
        json={"category_id": cat_id, "name": "收藏扫描术语"},
        headers=ah,
    ).json()["id"]
    proc_id = client.post(
        "/api/v1/lineage/processes",
        json={
            "name": "etl_fav_scan",
            "process_type": "sql",
            "input_table_ids": [src_id],
            "output_table_ids": [dst_id],
        },
        headers=ah,
    ).json()["id"]

    for entity_type, entity_id in (
        ("table", src_id),
        ("database", db_id),
        ("classification", cls_id),
        ("glossary_term", term_id),
        ("process", proc_id),
    ):
        add_r = client.post(
            "/api/v1/workspace/favorites",
            json={"entity_type": entity_type, "entity_id": entity_id},
            headers=ah,
        )
        assert add_r.status_code == 201, add_r.text

    captured: list[str] = []

    def _on_exec(conn, cursor, statement, parameters, context, executemany):
        captured.append(" ".join(statement.split()).lower())

    event.listen(engine, "before_cursor_execute", _on_exec)
    try:
        resp = client.get(
            "/api/v1/workspace/favorites",
            params={"page": 1, "page_size": 8},
            headers=ah,
        )
    finally:
        event.remove(engine, "before_cursor_execute", _on_exec)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 5
    assert body["type_counts"] == {
        "table": 1,
        "database": 1,
        "classification": 1,
        "glossary_term": 1,
        "process": 1,
    }
    by_type = {item["entity_type"]: item for item in body["items"]}
    assert by_type["table"]["entity_name"] == "fav_scan_src"
    assert by_type["table"]["subtitle"] == "ds_fav_scan / db_fav_scan"
    assert by_type["database"]["entity_name"] == "db_fav_scan"
    assert by_type["database"]["subtitle"] == "ds_fav_scan"
    assert by_type["classification"]["entity_name"] == "FAV_SCAN_TAG"
    assert by_type["glossary_term"]["entity_name"] == "收藏扫描术语"
    assert by_type["process"]["entity_name"] == "etl_fav_scan"

    # 所有实体表查询都必须带主键范围条件，禁止无 WHERE 全表扫描
    scoped_tables = {
        "table_meta": ("table_meta.id in", "table_meta.id ="),
        "database_meta": ("database_meta.id in", "database_meta.id ="),
        "data_source": ("data_source.id in", "data_source.id ="),
        "classification": ("classification.id in", "classification.id ="),
        "glossary_term": ("glossary_term.id in", "glossary_term.id ="),
        "lineage_process": ("lineage_process.id in", "lineage_process.id ="),
    }
    for table, tokens in scoped_tables.items():
        sqls = [s for s in captured if f"from {table}" in s]
        assert sqls, f"未捕获到 {table} 查询"
        for sql in sqls:
            where = sql.split(" where ", 1)[1] if " where " in sql else ""
            assert any(token in where for token in tokens), (
                f"{table} 查询缺少主键范围条件：{sql}"
            )


def test_startup_creates_missing_admin(monkeypatch):
    username = "bootstrap_probe"
    monkeypatch.setattr(settings.security, "initial_admin_username", username)
    monkeypatch.setattr(settings.security, "initial_admin_password", "probe123")

    try:
        with TestClient(app) as c:
            resp = c.post(
                "/api/v1/auth/login",
                json={"username": username, "password": "probe123"},
            )
            assert resp.status_code == 200, resp.text
            assert resp.json()["user"]["role"] == "admin"
    finally:
        db = SessionLocal()
        try:
            db.query(User).filter(User.username == username).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()


def test_ensure_initial_admin_is_idempotent(monkeypatch):
    username = "bootstrap_idempotent"
    monkeypatch.setattr(settings.security, "initial_admin_username", username)
    monkeypatch.setattr(settings.security, "initial_admin_password", "probe123")

    db = SessionLocal()
    try:
        created = ensure_initial_admin(db)
        assert created is not None
        assert created.role == "admin"
        assert verify_password("probe123", created.password_hash)
        assert ensure_initial_admin(db) is None

        # 已存在管理员时，即使配置密码变化也不覆盖原密码
        monkeypatch.setattr(settings.security, "initial_admin_password", "changed456")
        assert ensure_initial_admin(db) is None
        db.expire_all()
        stored = db.query(User).filter(User.username == username).one()
        assert verify_password("probe123", stored.password_hash)
    finally:
        db.query(User).filter(User.username == username).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_detail_terms_lineage_do_not_scan_full_column_table(client):
    """详情页/术语/血缘不得对 column_meta 做无范围全表扫描（万表场景 18 万行会拖垮加载）。"""
    from sqlalchemy import event

    from app.db.session import engine
    from app.services.catalog import get_table_detail
    from app.services.classification import _propagation
    from app.services.glossary import list_terms
    from app.services.lineage import get_lineage_graph

    ah = auth_headers(client, "admin", "admin123")
    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_sql_guard", "source_type": "mysql"},
        headers=ah,
    )
    db_id = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_r.json()["id"], "name": "db_sql_guard"},
        headers=ah,
    ).json()["id"]
    t1_r = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "guard_src",
            "columns": [
                {"name": "id", "data_type": "bigint"},
                {"name": "phone", "data_type": "varchar(32)"},
            ],
        },
        headers=ah,
    )
    assert t1_r.status_code == 201, t1_r.text
    t1_body = t1_r.json()
    t1_id = t1_body["id"]
    phone_col_id = next(c["id"] for c in t1_body["columns"] if c["name"] == "phone")
    t2_id = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "guard_dst",
            "columns": [{"name": "phone", "data_type": "varchar(32)"}],
        },
        headers=ah,
    ).json()["id"]
    assert (
        client.post(
            "/api/v1/lineage/processes",
            json={
                "name": "etl_sql_guard",
                "process_type": "sql",
                "input_table_ids": [t1_id],
                "output_table_ids": [t2_id],
            },
            headers=ah,
        ).status_code
        == 201
    )
    cls_id = client.post(
        "/api/v1/classifications", json={"name": "SQL_GUARD_TAG", "color": "red"}, headers=ah
    ).json()["id"]
    col_cls_id = client.post(
        "/api/v1/classifications", json={"name": "SQL_GUARD_COL_TAG", "color": "blue"}, headers=ah
    ).json()["id"]
    # 表级传播（沿血缘 + 向字段）+ 列级直接挂载（另一标签），覆盖快照里的列级回查分支
    assert (
        client.post(
            "/api/v1/classifications/attach",
            json={
                "entity_type": "table",
                "entity_id": t1_id,
                "classification_id": cls_id,
                "propagate_to_lineage": True,
                "propagate_to_columns": True,
            },
            headers=ah,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/classifications/attach",
            json={
                "entity_type": "column",
                "entity_id": phone_col_id,
                "classification_id": col_cls_id,
                "propagate_to_lineage": False,
                "propagate_to_columns": False,
            },
            headers=ah,
        ).status_code
        == 201
    )
    cat_id = client.post(
        "/api/v1/glossary/categories", json={"name": "字段口径"}, headers=ah
    ).json()["id"]
    term_id = client.post(
        "/api/v1/glossary/terms",
        json={"category_id": cat_id, "name": "手机号", "abbreviation": "PHONE"},
        headers=ah,
    ).json()["id"]
    assert (
        client.post(
            "/api/v1/glossary/links",
            json={"term_id": term_id, "entity_type": "column", "entity_id": phone_col_id},
            headers=ah,
        ).status_code
        == 201
    )

    captured: list[str] = []

    def _on_exec(conn, cursor, statement, parameters, context, executemany):
        captured.append(" ".join(statement.split()).lower())

    _propagation._snapshot_cache.clear()
    event.listen(engine, "before_cursor_execute", _on_exec)
    db = SessionLocal()
    try:
        detail = get_table_detail(db, t1_id, user_id=1)
        terms = list_terms(db)
        graph = get_lineage_graph(db, table_id=t1_id, direction="both", depth=3)
    finally:
        db.close()
        event.remove(engine, "before_cursor_execute", _on_exec)

    # 语义保持：表详情仍拿到字段级传播标签，术语含列级关联，血缘节点带标签
    phone = next(c for c in detail.columns if c.name == "phone")
    assert any(
        tg.source == "direct" and tg.classification_name == "SQL_GUARD_COL_TAG"
        for tg in phone.tags
    )
    assert any(
        tg.source == "propagated" and tg.propagation_path[-1].endswith(".guard_src.phone")
        for tg in phone.tags
    )
    linked = next(t for t in terms if t.id == term_id)
    assert linked.linked_assets and linked.linked_assets[0].entity_name == "guard_src.phone"
    node = next(n for n in graph.nodes if n.id == f"table:{t1_id}")
    assert any(tag["name"] == "SQL_GUARD_TAG" for tag in node.tags)

    # 所有 column_meta 查询都必须带 table_id/id 范围条件，禁止全表扫描
    col_sqls = [s for s in captured if "from column_meta" in s]
    assert col_sqls
    for sql in col_sqls:
        where = sql.split(" where ", 1)[1] if " where " in sql else ""
        assert (
            "column_meta.table_id =" in where
            or "column_meta.table_id in" in where
            or "column_meta.id in" in where
            or "column_meta.id =" in where
        ), f"column_meta 查询缺少范围条件：{sql}"


def test_search_column_branch_single_scan_and_like_prefilter(client):
    """全局搜索列分支：长文本先用 LIKE 超集预筛再 REGEXP 精筛，且总数/分面合并为一次扫描。"""
    from sqlalchemy import event

    from app.db.session import engine

    ah = auth_headers(client, "admin", "admin123")
    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_search_perf", "source_type": "mysql"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    db_id = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_r.json()["id"], "name": "db_search_perf"},
        headers=ah,
    ).json()["id"]
    tbl_r = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "perf_search_tbl",
            "columns": [
                {
                    "name": "perf_order_id",
                    "data_type": "bigint",
                    "comment": "订单编号",
                },
                {
                    "name": "perf_remark_only",
                    "data_type": "varchar(32)",
                    "comment": "备注列",
                    "remark": "统计时需过滤 order_status = 'TEST' 的测试单",
                },
                {
                    "name": "perf_note_col",
                    "data_type": "varchar(32)",
                    "comment": "说明列",
                    "description": "按履约 delivery_type 拆分统计",
                },
            ],
        },
        headers=ah,
    )
    assert tbl_r.status_code == 201, tbl_r.text

    captured: list[str] = []

    def _on_exec(conn, cursor, statement, parameters, context, executemany):
        captured.append(" ".join(statement.split()).lower())

    event.listen(engine, "before_cursor_execute", _on_exec)
    try:
        r = client.get(
            "/api/v1/search",
            params={"keyword": "order", "entity_type": "column", "page_size": 12},
            headers=ah,
        )
        order_resp = r.json()
        r2 = client.get(
            "/api/v1/search",
            params={"keyword": "delivery_type", "entity_type": "column", "page_size": 12},
            headers=ah,
        )
        delivery_resp = r2.json()
    finally:
        event.remove(engine, "before_cursor_execute", _on_exec)

    # 词边界语义保持：order 命中 perf_order_id（字段名子串），不命中 remark 里的 order_status
    order_titles = [i["title"] for i in order_resp["items"]]
    assert any(t.endswith(".perf_order_id") for t in order_titles), order_titles
    assert not any(t.endswith(".perf_remark_only") for t in order_titles), order_titles
    # delivery_type 只在 description 中命中，按词边界命中
    assert [i["title"] for i in delivery_resp["items"]] == ["perf_search_tbl.perf_note_col"]

    # 每次搜索对 column_meta 只应有「聚合 + 当前页」2 条 SQL（总数/三个 facet 共用一次聚合）
    col_sqls = [s for s in captured if " from column_meta " in s]
    assert 2 <= len(col_sqls) <= 4, col_sqls
    for sql in col_sqls:
        assert "column_meta.comment) like" in sql, sql
        assert "regexp" in sql, sql
        assert sql.index("column_meta.comment) like") < sql.index("regexp"), sql


def test_search_only_computes_tags_for_candidate_tables(client):
    """搜索的标签计算只针对「直接打标表 + 其血缘下游闭包」，不得遍历全库所有表。"""
    from app.db.session import SessionLocal
    from app.services.classification import (
        build_propagation_snapshot,
        candidate_tagged_table_ids,
        get_effective_tags_for_table,
    )

    ah = auth_headers(client, "admin", "admin123")
    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_tag_cand", "source_type": "mysql"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    db_id = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_r.json()["id"], "name": "db_tag_cand"},
        headers=ah,
    ).json()["id"]
    src_id = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "cand_src",
            "columns": [
                {"name": "cand_src_col", "data_type": "bigint", "comment": "candkw 源字段"}
            ],
        },
        headers=ah,
    ).json()["id"]
    dst_id = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "cand_dst",
            "columns": [
                {"name": "cand_dst_col", "data_type": "bigint", "comment": "candkw 目标字段"}
            ],
        },
        headers=ah,
    ).json()["id"]
    plain_id = client.post(
        "/api/v1/catalog/tables",
        json={"database_id": db_id, "name": "cand_plain", "columns": []},
        headers=ah,
    ).json()["id"]
    assert (
        client.post(
            "/api/v1/lineage/processes",
            json={
                "name": "etl_cand",
                "process_type": "sql",
                "input_table_ids": [src_id],
                "output_table_ids": [dst_id],
            },
            headers=ah,
        ).status_code
        == 201
    )
    cls_id = client.post(
        "/api/v1/classifications", json={"name": "CAND_TAG", "color": "purple"}, headers=ah
    ).json()["id"]
    assert (
        client.post(
            "/api/v1/classifications/attach",
            json={
                "entity_type": "table",
                "entity_id": src_id,
                "classification_id": cls_id,
                "propagate_to_lineage": True,
                "propagate_to_columns": True,
            },
            headers=ah,
        ).status_code
        == 201
    )

    db = SessionLocal()
    try:
        snap = build_propagation_snapshot(db, include_columns=False)
        candidates = candidate_tagged_table_ids(snap)
        # 直接打标表与其下游表都在候选集内；无标签的孤立表不在
        assert src_id in candidates and dst_id in candidates
        assert plain_id not in candidates
        # 候选集内的有效标签结果与逐表精算一致
        dst_tags = get_effective_tags_for_table(snap, dst_id)
        assert any(tg.classification_id == cls_id and not tg.blocked for tg in dst_tags)
    finally:
        db.close()

    # 搜索结果的标签分面仍按传播后的有效标签计数（下游表计 1）
    resp = client.get(
        "/api/v1/search",
        params={"keyword": "candkw", "entity_type": "column", "page_size": 12},
        headers=ah,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 2
    tag_facet = {int(b["value"]): b["count"] for b in body["facets"]["classification_id"]}
    assert tag_facet.get(cls_id) == 2, body["facets"]["classification_id"]


def test_lineage_graph_queries_are_index_scoped_and_skip_big_columns(client):
    """血缘图/任务清单不得全量扫 lineage_edge / lineage_process，且不读取 sql_text 大字段。"""
    from sqlalchemy import event

    from app.db.session import engine

    ah = auth_headers(client, "admin", "admin123")
    ds_id = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_lineage_q", "source_type": "mysql"},
        headers=ah,
    ).json()["id"]
    db_id = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_id, "name": "db_lineage_q"},
        headers=ah,
    ).json()["id"]

    def create_table(name: str) -> int:
        r = client.post(
            "/api/v1/catalog/tables",
            json={"database_id": db_id, "name": name, "columns": []},
            headers=ah,
        )
        assert r.status_code == 201, r.text
        return r.json()["id"]

    t0, t1, t2 = (create_table(n) for n in ("lq_src", "lq_mid", "lq_dst"))
    for pname, src, dst in (("etl_lq_1", t0, t1), ("etl_lq_2", t1, t2)):
        r = client.post(
            "/api/v1/lineage/processes",
            json={
                "name": pname,
                "process_type": "sql",
                "sql_text": "select 1",
                "input_table_ids": [src],
                "output_table_ids": [dst],
            },
            headers=ah,
        )
        assert r.status_code == 201, r.text

    # 预热传播快照（快照自身按 TTL 全量重建一次，不属于单次图查询的成本）
    warm = client.get(
        f"/api/v1/lineage/graph?table_id={t1}&direction=both&depth=2", headers=ah
    )
    assert warm.status_code == 200, warm.text

    captured: list[str] = []

    def _on_exec(conn, cursor, statement, parameters, context, executemany):
        captured.append(" ".join(statement.split()).lower())

    event.listen(engine, "before_cursor_execute", _on_exec)
    try:
        graph = client.get(
            f"/api/v1/lineage/graph?table_id={t1}&direction=both&depth=2", headers=ah
        )
        assert graph.status_code == 200, graph.text
        center_captured = list(captured)
        captured.clear()
        global_graph = client.get("/api/v1/lineage/graph", headers=ah)
        assert global_graph.status_code == 200, global_graph.text
        global_captured = list(captured)
        captured.clear()
        procs = client.get("/api/v1/lineage/processes", headers=ah)
        assert procs.status_code == 200, procs.text
        list_captured = list(captured)
    finally:
        event.remove(engine, "before_cursor_execute", _on_exec)

    body = graph.json()
    node_ids = {n["id"] for n in body["nodes"]}
    assert {f"table:{t0}", f"table:{t1}", f"table:{t2}"} <= node_ids
    assert next(n for n in body["nodes"] if n["id"] == f"table:{t1}")["is_center"] is True

    # 1) 中心表子图：每条 lineage_edge 查询都必须按 table_id / process_id 索引范围过滤
    center_edge_sqls = [s for s in center_captured if " from lineage_edge" in s]
    assert center_edge_sqls
    for sql in center_edge_sqls:
        assert "lineage_edge.table_id in" in sql or "lineage_edge.process_id in" in sql, (
            f"中心表血缘图查边缺少索引范围条件：{sql}"
        )
    # 中心表子图只回查图上任务，不回查 sql_text 大字段
    center_proc_sqls = [s for s in center_captured if " from lineage_process" in s]
    assert center_proc_sqls
    for sql in center_proc_sqls:
        assert "sql_text" not in sql.split(" from ", 1)[0], f"中心表血缘图读取了大字段：{sql}"
        assert "lineage_process.id in" in sql, f"血缘图查任务缺少主键范围条件：{sql}"

    # 2) 全局血缘图：边查询必须 join 两端实体过滤已删除记录，且不读取 lineage_process 大字段
    global_edge_sqls = [s for s in global_captured if " from lineage_edge" in s]
    assert global_edge_sqls
    for sql in global_edge_sqls:
        assert "join lineage_process" in sql and "join table_meta" in sql, (
            f"全局血缘图查边缺少实体过滤：{sql}"
        )
    global_proc_sqls = [s for s in global_captured if " from lineage_process" in s]
    for sql in global_proc_sqls:
        assert "sql_text" not in sql.split(" from ", 1)[0], f"全局血缘图读取了大字段：{sql}"

    # 3) 任务清单：Core 列投影（显式列名），连线按表范围过滤后只取 3 列
    list_edge_sqls = [s for s in list_captured if " from lineage_edge" in s]
    assert list_edge_sqls
    for sql in list_edge_sqls:
        assert "lineage_edge.created_at" not in sql, f"任务清单仍加载 ORM 实体列：{sql}"
        assert "lineage_edge.process_id, lineage_edge.direction, lineage_edge.table_id" in sql, sql
    list_proc_sqls = [s for s in list_captured if " from lineage_process" in s]
    assert list_proc_sqls
    assert any("order by lineage_process.id asc" in s for s in list_proc_sqls)


def test_classification_assets_pagination(client):
    """分类标签资产列表走后端分页，total 只计软删过滤后的可见资产。"""
    ah = auth_headers(client, "admin", "admin123")

    ds_id = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_cls_page", "source_type": "mysql"},
        headers=ah,
    ).json()["id"]
    db_id = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_id, "name": "db_cls_page"},
        headers=ah,
    ).json()["id"]
    table_ids = [
        client.post(
            "/api/v1/catalog/tables",
            json={
                "database_id": db_id,
                "name": f"t_cls_page_{i}",
                "columns": [{"name": f"col_{i}", "data_type": "varchar(32)"}],
            },
            headers=ah,
        ).json()["id"]
        for i in range(3)
    ]
    cls_id = client.post(
        "/api/v1/classifications",
        json={"name": "CLS_PAGE_TAG", "color": "blue"},
        headers=ah,
    ).json()["id"]
    for tid in table_ids:
        assert (
            client.post(
                "/api/v1/classifications/attach",
                json={"entity_type": "table", "entity_id": tid, "classification_id": cls_id},
                headers=ah,
            ).status_code
            == 201
        )

    url = f"/api/v1/classifications/{cls_id}/assets"
    first = client.get(url, params={"page": 1, "page_size": 2}, headers=ah)
    assert first.status_code == 200
    body = first.json()
    assert body["total"] == 3 and body["page"] == 1 and body["page_size"] == 2
    assert len(body["items"]) == 2

    second = client.get(url, params={"page": 2, "page_size": 2}, headers=ah).json()
    assert len(second["items"]) == 1
    assert {i["entity_id"] for i in body["items"]}.isdisjoint(
        {i["entity_id"] for i in second["items"]}
    )

    # 越界页返回空列表，但总数不变
    beyond = client.get(url, params={"page": 9, "page_size": 2}, headers=ah).json()
    assert beyond["items"] == [] and beyond["total"] == 3

    # 默认分页参数与非法参数
    default = client.get(url, headers=ah).json()
    assert default["page"] == 1 and default["page_size"] == 20 and default["total"] == 3
    assert client.get(url, params={"page": 0}, headers=ah).status_code == 422
    assert client.get(url, params={"page_size": 201}, headers=ah).status_code == 422

    # 字段直接挂载也算一项；软删表后其表级与字段级挂载都不再计入
    col = client.get(f"/api/v1/catalog/tables/{table_ids[0]}", headers=ah).json()["columns"][0]
    assert (
        client.post(
            "/api/v1/classifications/attach",
            json={"entity_type": "column", "entity_id": col["id"], "classification_id": cls_id},
            headers=ah,
        ).status_code
        == 201
    )
    assert client.get(url, headers=ah).json()["total"] == 4

    assert client.delete(f"/api/v1/catalog/tables/{table_ids[0]}", headers=ah).status_code == 204
    after = client.get(url, params={"page_size": 10}, headers=ah).json()
    assert after["total"] == 2
    assert all(i["table_id"] != table_ids[0] for i in after["items"])


def test_search_index_status_rebuild_and_rbac(client):
    """磁盘搜索索引：状态可读、重建仅管理员、重建结果与主库规模一致。"""
    ah = auth_headers(client, "admin", "admin123")
    vh = auth_headers(client, "viewer", "viewer123")
    sh = auth_headers(client, "steward", "steward123")

    ah = auth_headers(client, "admin", "admin123")
    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_idx_status", "source_type": "mysql"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    db_id = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_r.json()["id"], "name": "db_idx_status"},
        headers=ah,
    ).json()["id"]
    tbl_r = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "idxstatus_tbl",
            "columns": [
                {"name": "idxstatus_col", "data_type": "varchar(32)", "comment": "索引状态探针"}
            ],
        },
        headers=ah,
    )
    assert tbl_r.status_code == 201, tbl_r.text

    # 状态：任何登录用户可读；重建：只有 admin 可以
    st_v = client.get("/api/v1/search/index", headers=vh)
    assert st_v.status_code == 200, st_v.text
    assert st_v.json()["enabled"] is True
    assert client.post("/api/v1/search/index/rebuild", headers=vh).status_code == 403
    assert client.post("/api/v1/search/index/rebuild", headers=sh).status_code == 403

    rebuilt = client.post("/api/v1/search/index/rebuild", headers=ah)
    assert rebuilt.status_code == 200, rebuilt.text
    body = rebuilt.json()
    # 索引文档数 = 主库中未软删的表/字段/标签/术语/任务数
    assert body["doc_count"] >= 2
    assert body["token_count"] > 0
    assert body["size_bytes"] > 0
    assert body["duration_ms"] >= 0
    assert body["entity_counts"]["table"] >= 1
    assert body["entity_counts"]["column"] >= 1
    assert set(body["entity_counts"]) == {
        "table",
        "column",
        "classification",
        "glossary_term",
        "process",
    }

    st = client.get("/api/v1/search/index", headers=vh)
    assert st.status_code == 200, st.text
    st_body = st.json()
    assert st_body["available"] is True
    assert st_body["doc_count"] == body["doc_count"]
    assert st_body["token_count"] == body["token_count"]
    assert st_body["stale"] is False and st_body["stale_types"] == []
    assert st_body["indexed_at"]


def test_search_index_narrows_sql_and_keeps_hit_semantics(client):
    """建索引后搜索下推候选 ID（column_meta.id IN），命中结果与非索引搜索逐字段一致。"""
    from sqlalchemy import event

    from app.core.config import settings
    from app.db.session import engine

    ah = auth_headers(client, "admin", "admin123")
    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_idx_narrow", "source_type": "mysql"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    db_id = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_r.json()["id"], "name": "db_idx_narrow"},
        headers=ah,
    ).json()["id"]
    tbl_r = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "idxnarrow_tbl",
            "columns": [
                {"name": "idxnarrow_order", "data_type": "bigint", "comment": "订单编号"},
                {
                    "name": "idxnarrow_note",
                    "data_type": "varchar(32)",
                    "comment": "说明列",
                    "description": "按履约 delivery_type 拆分统计",
                },
                {
                    "name": "idxnarrow_remark",
                    "data_type": "varchar(32)",
                    "comment": "备注列",
                    "remark": "统计时需过滤 order_status = 'TEST' 的测试单",
                },
            ],
        },
        headers=ah,
    )
    assert tbl_r.status_code == 201, tbl_r.text

    rebuilt = client.post("/api/v1/search/index/rebuild", headers=ah)
    assert rebuilt.status_code == 200, rebuilt.text

    captured: list[str] = []

    def _on_exec(conn, cursor, statement, parameters, context, executemany):
        captured.append(" ".join(statement.split()).lower())

    event.listen(engine, "before_cursor_execute", _on_exec)
    try:
        indexed_col = client.get(
            "/api/v1/search",
            params={"keyword": "delivery_type", "entity_type": "column", "page_size": 12},
            headers=ah,
        )
        assert indexed_col.status_code == 200, indexed_col.text
        col_sqls = [s for s in captured if " from column_meta " in s]
        indexed_col_body = indexed_col.json()
    finally:
        event.remove(engine, "before_cursor_execute", _on_exec)

    # 候选集下推：column 分支每条 SQL 都带 column_meta.id IN (...)
    assert col_sqls
    for sql in col_sqls:
        assert "column_meta.id in (" in sql, sql
        # 词边界语义保持不变：LIKE 超集预筛在 REGEXP 精筛之前
        assert sql.index("column_meta.comment) like") < sql.index("regexp"), sql

    # 命中语义与关闭索引时逐字段一致（词边界：order 不命中 order_status）
    original = settings.search_index.enabled
    settings.search_index.enabled = False
    try:
        plain_col = client.get(
            "/api/v1/search",
            params={"keyword": "delivery_type", "entity_type": "column", "page_size": 12},
            headers=ah,
        )
        plain_order = client.get(
            "/api/v1/search",
            params={"keyword": "order", "entity_type": "column", "page_size": 12},
            headers=ah,
        )
    finally:
        settings.search_index.enabled = original
    assert indexed_col_body == plain_col.json()

    indexed_order = client.get(
        "/api/v1/search",
        params={"keyword": "order", "entity_type": "column", "page_size": 12},
        headers=ah,
    )
    assert indexed_order.json() == plain_order.json()
    order_titles = [i["title"] for i in indexed_order.json()["items"]]
    assert any(t.endswith(".idxnarrow_order") for t in order_titles), order_titles
    assert not any(t.endswith(".idxnarrow_remark") for t in order_titles), order_titles


def test_search_index_incremental_sync_on_commit(client):
    """写入提交后自动增量维护索引：新增/改名/软删都立刻反映到搜索结果，无需重建。"""
    ah = auth_headers(client, "admin", "admin123")
    rebuilt = client.post("/api/v1/search/index/rebuild", headers=ah)
    assert rebuilt.status_code == 200, rebuilt.text

    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_idx_sync", "source_type": "mysql"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    db_id = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_r.json()["id"], "name": "db_idx_sync"},
        headers=ah,
    ).json()["id"]
    tbl_r = client.post(
        "/api/v1/catalog/tables",
        json={
            "database_id": db_id,
            "name": "idxsync_tbl",
            "columns": [
                {
                    "name": "idxsync_col",
                    "data_type": "varchar(32)",
                    "comment": "idxprobe 落盘探针",
                }
            ],
        },
        headers=ah,
    )
    assert tbl_r.status_code == 201, tbl_r.text
    table = tbl_r.json()
    col_id = table["columns"][0]["id"]

    def _search(keyword: str, etype: str = "column"):
        r = client.get(
            "/api/v1/search",
            params={"keyword": keyword, "entity_type": etype, "page_size": 50},
            headers=ah,
        )
        assert r.status_code == 200, r.text
        return [(i["entity_type"], i["entity_id"]) for i in r.json()["items"]]

    # 新增的表与字段已进索引（跨类型 + 类型内都能命中）
    assert ("column", col_id) in _search("idxprobe")
    assert ("table", table["id"]) in _search("idxsync_tbl", "table")

    # 字段改名后旧关键词不再命中、新关键词命中
    upd = client.put(
        f"/api/v1/catalog/columns/{col_id}",
        json={"comment": "idxprobe2 改名后的探针"},
        headers=ah,
    )
    assert upd.status_code == 200, upd.text
    assert ("column", col_id) not in _search("idxprobe")
    assert ("column", col_id) in _search("idxprobe2")

    # 软删表（连带字段）后立即从索引消失
    assert client.delete(f"/api/v1/catalog/tables/{table['id']}", headers=ah).status_code == 204
    assert ("column", col_id) not in _search("idxprobe2")
    assert ("table", table["id"]) not in _search("idxsync_tbl", "table")


def test_search_falls_back_when_index_missing_or_disabled(client):
    """索引缺失或被配置关闭时，搜索仍返回与有索引时一致的结果（只牺牲速度）。"""
    from app.core.config import settings

    ah = auth_headers(client, "admin", "admin123")
    ds_r = client.post(
        "/api/v1/catalog/data-sources",
        json={"name": "ds_idx_fallback", "source_type": "mysql"},
        headers=ah,
    )
    assert ds_r.status_code == 201, ds_r.text
    db_id = client.post(
        "/api/v1/catalog/databases",
        json={"data_source_id": ds_r.json()["id"], "name": "db_idx_fallback"},
        headers=ah,
    ).json()["id"]
    assert (
        client.post(
            "/api/v1/catalog/tables",
            json={
                "database_id": db_id,
                "name": "idxfallback_tbl",
                "columns": [
                    {
                        "name": "idxfallback_col",
                        "data_type": "varchar(32)",
                        "comment": "idxfallback 探针",
                    }
                ],
            },
            headers=ah,
        ).status_code
        == 201
    )

    assert client.post("/api/v1/search/index/rebuild", headers=ah).status_code == 200
    with_index = client.get(
        "/api/v1/search",
        params={"keyword": "idxfallback", "page_size": 50},
        headers=ah,
    ).json()

    original = settings.search_index.enabled
    settings.search_index.enabled = False
    try:
        disabled = client.get(
            "/api/v1/search",
            params={"keyword": "idxfallback", "page_size": 50},
            headers=ah,
        ).json()
        status = client.get("/api/v1/search/index", headers=ah).json()
    finally:
        settings.search_index.enabled = original

    assert with_index == disabled
    assert status["enabled"] is False
    assert with_index["total"] >= 2
