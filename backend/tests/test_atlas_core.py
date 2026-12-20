from __future__ import annotations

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
