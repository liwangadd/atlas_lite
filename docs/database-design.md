# 数据库设计（atlas-lite）

双库兼容 SQLite（开发默认）与 MySQL 8。结构变更只走 Alembic 迁移（`backend/alembic/versions/`）。

## 核心表清单

| 表名 | 用途 | 软删除 / 乐观锁 | 业务唯一约束 |
| --- | --- | --- | --- |
| `users` | 用户账号与角色（`admin`/`steward`/`viewer`） | - | `uq_users_username` |
| `data_source` | 数据源/集群实例 | `is_deleted` + `uniq_slot` + `version` | `uq_data_source_name_slot (name, uniq_slot)` |
| `database_meta` | 数据库 | `is_deleted` + `uniq_slot` + `version` | `uq_database_meta_ds_name_slot (data_source_id, name, uniq_slot)` |
| `table_meta` | 表 / 视图 / 外部表 / 物化视图 | `is_deleted` + `uniq_slot` + `version` | `uq_table_meta_db_name_slot (database_id, name, uniq_slot)` |
| `column_meta` | 字段元信息（`comment` 中文名、`description` 字段说明、`remark` 备注） | `is_deleted` + `uniq_slot` | `uq_column_meta_table_name_slot (table_id, name, uniq_slot)` |
| `classification` | 分类标签定义（支持 `parent_id` 分级） | `is_deleted` + `uniq_slot` + `version` | `uq_classification_name_slot (name, uniq_slot)` |
| `entity_classification` | 实体直接挂载标签（含双通道传播开关） | 物理删除 | `uq_entity_classification_key (entity_type, entity_id, classification_id)` |
| `blocked_propagation` | 目标节点对传播标签的单点屏蔽 | 物理删除 | `uq_blocked_propagation_key (entity_type, entity_id, classification_id, source_entity_type, source_entity_id)` |
| `lineage_process` | 血缘处理任务/作业节点 | `is_deleted` + `uniq_slot` + `version` | `uq_lineage_process_name_slot (name, uniq_slot)` |
| `lineage_edge` | 表 ↔ Process 有向边（`input` / `output`） | 物理删除 | `uq_lineage_edge_key (process_id, direction, table_id)` |
| `glossary_category` | 业务术语分类树 | `is_deleted` + `uniq_slot` | `uq_glossary_category_parent_name_slot (parent_key, name, uniq_slot)` |
| `glossary_term` | 业务术语词条 | `is_deleted` + `uniq_slot` + `version` | `uq_glossary_term_cat_name_slot (category_id, name, uniq_slot)` |
| `entity_term_link` | 术语与表/列的双向关联 | 物理删除 | `uq_entity_term_link_key (term_id, entity_type, entity_id)` |
| `audit_log` | 不可变变更审计日志（含字段级 diff） | 只追加 | - |
| `favorite_asset` | 用户个人资产收藏 | 物理删除 | `uq_favorite_asset_key (user_id, entity_type, entity_id)` |
| `saved_search` | 用户保存的多维搜索条件 | 物理删除 | `uq_saved_search_user_name (user_id, name)` |

## 非主库的磁盘索引

全局搜索的候选集预筛使用独立的磁盘倒排索引文件（默认 `data/search_index.sqlite3`，配置项 `search_index.path`），
**不落任何主库表结构、不走 Alembic**；索引可随时全量重建，缺失或损坏时搜索自动回退原 SQL 查询。
契约见 `docs/llm/contracts.md` 第 11 节。

## 设计要点

- 软删除表删行时将 `is_deleted=1`、`deleted_at=now()`、`uniq_slot=id`，保证同名资产可重建。
- `glossary_category.parent_key` 对根节点恒为 `0`，避免 SQLite / MySQL 在 UNIQUE 约束中将多个 `NULL` 视为互不相等。
- `custom_attributes`、`attributes_json`、`filters_json`、`changes` 均使用 SQLAlchemy `JSON` 类型，双库原生兼容。
