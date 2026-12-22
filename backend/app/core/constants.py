from __future__ import annotations

# ── 跨端同步枚举（与 frontend/src/utils/metaOptions.ts、docs/llm/contracts.md 保持一致）──

USER_ROLES = (
    "admin",
    "meta_mgr",
    "meta_reader",
)

DATA_SOURCE_TYPES = (
    "mysql",
    "postgresql",
    "hive",
    "clickhouse",
    "oracle",
    "starrocks",
    "doris",
    "other",
)

TABLE_TYPES = (
    "table",
    "view",
    "external",
    "materialized_view",
)

ENTITY_TYPES = (
    "data_source",
    "database",
    "table",
    "column",
    "process",
    "classification",
    "glossary_term",
)

PROCESS_TYPES = (
    "sql",
    "spark",
    "flink",
    "etl",
    "bi",
    "manual",
)

LINEAGE_DIRECTIONS = (
    "input",
    "output",
)

AUDIT_ACTIONS = (
    "create",
    "update",
    "delete",
    "attach_tag",
    "detach_tag",
    "block_propagation",
    "unblock_propagation",
    "link_term",
    "unlink_term",
    "import_ddl",
    "import_batch",
)

ROLE_LABELS = {
    "admin": "管理员",
    "meta_mgr": "元数据管理员",
    "meta_reader": "元数据只读",
}
