---
title: 跨端契约
apply_to: backend/app/schemas/**/*.py,frontend/src/api/**/*.ts,frontend/src/utils/metaOptions.ts
summary: API 分页/错误码/枚举/角色权限、双通道标签传播、血缘模型与审计契约
---

# 跨端契约

## 1. API 约定

- 前缀：`/api/v1`；字段全 `snake_case`。
- 分页参数：`page`（默认 1，>=1）、`page_size`（默认 20，1..200）。
- 分页响应：`{ items: T[], total: number, page: number, page_size: number }`。
- 错误响应：`{ detail: string, code: string }`。

## 2. 枚举与角色权限（与 `backend/app/core/constants.py`、`frontend/src/utils/metaOptions.ts` 同步）

### 角色 (`USER_ROLES`)
- `admin`：管理员（全部读写、用户与配置、破坏性删除、导入导出）
- `steward`：数据管家（元数据/标签/血缘/术语/DDL 导入读写、审计查看）
- `viewer`：只读访客（浏览目录、搜索、血缘、术语、个人收藏与保存搜索）

### 数据源类型 (`DATA_SOURCE_TYPES`)
- `mysql` / `postgresql` / `hive` / `clickhouse` / `oracle` / `starrocks` / `doris` / `other`

### 表类型 (`TABLE_TYPES`)
- `table`（物理表）/ `view`（视图）/ `external`（外部表）/ `materialized_view`（物化视图）

### 实体类型 (`ENTITY_TYPES`)
- `data_source` / `database` / `table` / `column` / `process` / `classification` / `glossary_term`

### 血缘任务类型 (`PROCESS_TYPES`)
- `sql` / `spark` / `flink` / `etl` / `bi` / `manual`

### 血缘边方向 (`LINEAGE_DIRECTIONS`)
- `input`（源表 → Process）
- `output`（Process → 目标表）

### 审计动作 (`AUDIT_ACTIONS`)
- `create` / `update` / `delete` / `attach_tag` / `detach_tag` / `block_propagation` / `unblock_propagation` / `link_term` / `unlink_term` / `import_ddl` / `import_batch`

## 3. 标签双通道传播契约

- 直接挂载记录存储在 `entity_classification`，包含 `propagate_to_lineage: bool` 与 `propagate_to_columns: bool`。
- 读取表/字段标签时，后端实时执行 BFS 推导有效标签列表，每条返回含：
  - `source`: `"direct"` | `"propagated"`
  - `blocked`: `bool`（是否被目标节点屏蔽）
  - `source_entity_type` / `source_entity_id` / `source_entity_name`
  - `propagation_path`: `str[]`（例如 `["ods.ods_order", "etl_dwd_order", "dwd.dwd_order_detail"]`）
- 屏蔽记录存储在 `blocked_propagation`，屏蔽表级下游传播会阻断该标签从该节点继续向下游扩散，但不影响其他无屏蔽分支；屏蔽列级传播仅影响该字段。

## 4. 软删除与乐观锁

- 带 `SoftDeleteMixin` 的主表删除只置 `is_deleted=True`、`deleted_at=now()`、`uniq_slot=id`。
- 核心更新请求支持可选 `version` 字段；传入且与当前版本不符时返回 `409 VERSION_CONFLICT`。

## 5. 表与字段中文元数据契约

- 表 `display_name` 为「中文展示名」：资产目录表名旁、目录树节点、全局搜索/快速搜索结果与表详情标题区均展示；搜索结果项与快速搜索项通过 `display_name` 字段返回。
- 字段 `ColumnMeta` 含三个中文元数据字段：
  - `comment`：字段中文名（原「注释说明」，DDL 的 `COMMENT` 解析写入此处）；
  - `description`：字段说明，长文本，最多 512 字符，前端在字段表格中默认两行折叠、可展开查看全文；
  - `remark`：字段备注，长文本，最多 512 字符，展示方式同 `description`。
- `ColumnCreate` / `ColumnUpdate` / `ColumnRead` 均包含 `comment`、`description`、`remark`；批量导入导出（CSV / Excel / JSON）使用 `column_comment`、`column_description`、`column_remark` 列名。
- 搜索关键词匹配字段时同时覆盖 `comment`、`description`、`remark`。
- 审计 diff 中字段实体的 `description` 标签为「字段说明」（表/数据源/数据库仍为「描述」），由 `ENTITY_FIELD_LABELS` 按 `entity_type` 覆盖。
