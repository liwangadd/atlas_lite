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
- `admin`：管理员（读写全部元数据，并可通过 IP 访问控制绑定/修改/解绑来源 IP 角色）
- `meta_mgr`：元数据管理员（读写全部元数据：目录/标签/血缘/术语/DDL 与批量导入导出/审计查看）
- `meta_reader`：元数据只读（只读元数据与导出；可维护本来源 IP 的个人收藏与保存搜索）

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
- 搜索结果项与快速搜索项额外返回 `table_display_name`（表自身及其字段结果均带所属表中文展示名），全局搜索页与命令面板在字段结果的副标题中直接展示该表中文展示名。
- 字段 `ColumnMeta` 含三个中文元数据字段：
  - `comment`：字段中文名（原「注释说明」，DDL 的 `COMMENT` 解析写入此处）；
  - `description`：字段说明，`TEXT` 长文本（不限制字符数），前端在字段表格中默认两行折叠、可展开查看全文；
  - `remark`：字段备注，`TEXT` 长文本（不限制字符数），展示方式同 `description`。
- `ColumnCreate` / `ColumnUpdate` / `ColumnRead` 均包含 `comment`、`description`、`remark`；批量导入导出（CSV / Excel / JSON）使用 `column_comment`、`column_description`、`column_remark` 列名。
- 搜索关键词匹配字段时同时覆盖 `comment`、`description`、`remark`，并匹配字段名与 `data_type`；**不匹配所属表名/表展示名**（按表名搜字段不得带出该表全部字段，表由表类型结果命中）。
- 字段名与 `data_type` 按子串匹配（`order` 可命中 `order_id`、`last_order_at`）；`comment` / `description` / `remark` 按词边界匹配：ASCII 关键词以字母数字下划线为词边界，不命中 `order_status`、`dwd_order_detail` 中的 `order`，中文等非 ASCII 关键词仍按子串匹配。
- 审计 diff 中字段实体的 `description` 标签为「字段说明」（表/数据源/数据库仍为「描述」），由 `ENTITY_FIELD_LABELS` 按 `entity_type` 覆盖。

## 6. 资产目录树懒加载契约

- `GET /api/v1/catalog/tree` 不传 `parent_key` 时只返回根层数据源节点（`children=[]`），不再一次返回整棵树。
- 传 `parent_key` 按层级返回直接子节点：`data_source:{id}` 返回该数据源下数据库节点，`database:{id}` 返回该数据库下表节点。
- 每个节点包含 `table_count`（该节点下数据表总数，数据源/数据库用于徽标与总数汇总，表节点为 0）与 `has_children`（是否仍有子节点，前端据此显示展开箭头）。
- `parent_key` 仅支持 `data_source:` 与 `database:` 前缀；格式非法返回 `422 INVALID_TREE_NODE`，节点不存在返回 `404 DATA_SOURCE_NOT_FOUND` / `DATABASE_NOT_FOUND`。

## 7. 全局搜索类型限定契约（Alfred 风格前缀）

- 搜索框（`Cmd/Ctrl+K` 命令面板与 `/search` 页）支持 `<类型关键字><空格或冒号><查询词>` 前缀语法，例如 `表 订单`、`table:订单`、`字段 手机号`、`术语 活跃用户`；解析规则由 `frontend/src/utils/searchScope.ts` 统一提供。
- 类型关键字（大小写不敏感，中英文别名等价）：
  - `table`（表）：`table` / `tbl` / `t` / `表` / `数据表`
  - `column`（字段）：`column` / `col` / `c` / `字段` / `列`
  - `glossary_term`（业务术语）：`term` / `glossary` / `g` / `术语` / `业务术语`
  - `classification`（分类标签）：`tag` / `cls` / `classification` / `标签` / `分类标签`
  - `process`（血缘任务）：`process` / `job` / `p` / `任务` / `血缘任务`
- 前缀关键字必须以空白或 `:` / `：` 与查询词分隔；未跟分隔符时按普通关键词处理。仅输入前缀加空格（如 `表 `）时按该类型浏览全部资产。
- 命令面板支持 `Tab` 补全唯一类型前缀（如 `t` → `table `），`↑/↓` 切换结果，回车打开当前项；无结果或点击「查看全部结果」时跳转 `/search?keyword=...&entity_type=...`（空值省略）。
- 快捷搜索接口 `GET /api/v1/search/quick` 支持 `entity_type` 查询参数（取值同 `ENTITY_TYPES`），与 `GET /api/v1/search` 的 `entity_type` 过滤语义一致；`keyword` 可为空，仅按类型浏览。
- 搜索结果跳转：`column` 结果借助 `table_id` 进入 `/tables/{table_id}?column_id={entity_id}`（全局搜索页 `buildEntityPath` 与快捷搜索 `path` 一致）；表详情页在字段结构模块把对应字段行滚入可视区并闪烁三次后恢复常态，不保留常驻高亮。
- `process`（血缘任务）无独立页面：搜索结果通过 `table_id` 返回该任务关联的首张表（`LineageEdge` 中最小的 `table_id`），前端跳转 `/tables/{table_id}?tab=lineage`；任务未关联任何表时 `table_id` 为 `null`，快捷搜索兜底回 `/catalog`。
- 全局搜索页提交时把类型前缀归并到筛选状态 `entity_type`，输入框只保留查询词；筛选芯片与左侧「资产类型」Facet 同步高亮，保存搜索时以生效的 `keyword` 与 `entity_type` 落库。

## 8. 我的收藏列表契约

- `GET /api/v1/workspace/favorites` 返回分页结构，支持以下查询参数：
  - `page` / `page_size`（默认 20，`page >= 1`，`page_size` 取 1..200）；
  - `keyword`：可选，去除首尾空白后不区分大小写子串匹配 `entity_name` / `subtitle` / `note` / `entity_type`；
  - `entity_type`：可选，取值 `table` / `database` / `classification` / `glossary_term` / `process`，非法值返回 `422`；
  - `sort_by`：`created_at`（默认）或 `name`；`sort_order`：`desc`（默认）或 `asc`，非法值返回 `422`。
- 响应体：`{ items: FavoriteRead[], total: number, page: number, page_size: number, type_counts: Record<string, number> }`。
- `FavoriteRead.table_id`：可定位到具体数据表的收藏才返回该表 ID（`table` 取自身；`process` 取其关联的首张表），其余类型为 `null`；前端「我的收藏」用 `buildEntityPath(entity_type, entity_id, table_id)` 跳转，`process` 因此进入对应表详情页的血缘模块。
- `items` 为按筛选与排序后的当前页数据，`total` 为筛选后的总条数；`FavoriteRead` / `SavedSearchRead` 均含 `client_ip`（收藏/保存搜索按来源 IP 隔离）；`type_counts` 统计当前来源 IP 全部收藏按 `entity_type` 的数量，不受 `keyword` / `entity_type` 与分页影响，用于前端类型筛选芯片计数与「全部」总数。
- 排序语义：`created_at` 按 `(created_at, id)`，`name` 按 `(entity_name.casefold(), id)`，`sort_order=desc` 时整体反转。
- 前端「我的收藏」页的关键词搜索（300ms 防抖 + 回车立即提交）、类型筛选、排序与分页均调用该接口；移除收藏后若当前页为空则回退上一页。

## 9. 资产目录概览接口契约

- `GET /api/v1/catalog/overview` 供资产目录页进入时一次性拉取顶部统计与导航数据，响应体包含：
  - `data_source_count` / `database_count` / `table_count` / `classification_count`：顶部四个统计数，分别等于 `data_sources` 项数、`databases` 项数、各数据源 `table_count` 之和、`classifications` 项数；
  - `data_sources`：与 `GET /api/v1/catalog/data-sources` 相同的数据源列表；
  - `databases`：与 `GET /api/v1/catalog/databases` 相同的数据库列表；
  - `classifications`：与 `GET /api/v1/classifications` 相同的分类标签列表；
  - `tree_roots`：与 `GET /api/v1/catalog/tree` 不传 `parent_key` 时相同的根层数据源节点列表。
- `GET /api/v1/catalog/tree`（含懒加载子节点）保持原契约不变；`GET /api/v1/catalog/tables` 的筛选、排序与分页语义保持不变，当前页结果仅装配当前页的表字段数、标签与术语。
- `ClassificationRead.attached_count`（分类标签直接打标数）仅统计仍然有效的表 / 字段上的打标记录，不包含已软删除实体残留的关联；沿血缘或字段传播生效的标签不计入该数量。

## 10. 分类标签资产列表契约

- `GET /api/v1/classifications/{cls_id}/assets` 返回分页结构 `{ items: TaggedAssetItem[], total: number, page: number, page_size: number }`，参数与第 1 节通用分页一致（`page` 默认 1，`page_size` 默认 20，取 1..200）。
- 仅返回该标签下有效的**直接挂载**资产（表 / 字段），沿血缘或字段传播生效的标签不在列表内；已软删除的表 / 字段不进入 `items`，也不计入 `total`。
- `items` 按挂载记录顺序切片；`total` 为过滤软删后的可见资产总数。前端「分类标签」页右侧表格据此分页，并支持切换每页条数（10 / 20 / 50 / 100）。

## 11. 数据表详情页血缘模块契约

- 数据血缘不设一级菜单与独立工作台页面，仅在数据表详情页 `/tables/{id}?tab=lineage` 展示当前表的上下游邻域。
- 查看参数：方向可选 `both`（双向，默认）/ `upstream`（仅上游）/ `downstream`（仅下游），深度 1..5（默认 3），分别透传给 `GET /api/v1/lineage/graph` 的 `direction` 与 `depth`。
- 新增血缘：`POST /api/v1/lineage/processes`，当前表固定为链路一端——「新增上游血缘」时当前表写入 `output_table_ids`，选择的对端表写入 `input_table_ids`；「新增下游血缘」时当前表写入 `input_table_ids`，对端表写入 `output_table_ids`。表单的源表/目标表下拉走 `GET /api/v1/catalog/tables?keyword=...` 远程搜索（展示 `database_name.name`），不再一次拉取全量表列表。
- 连线删除：图上悬停连线可删除，确认后调用 `DELETE /api/v1/lineage/edges/{edge_id}`，成功后刷新当前表详情（上下游计数）与血缘图。
- 任务节点点击：调用 `GET /api/v1/lineage/processes/{process_id}`，以抽屉展示任务类型、负责人、描述、输入/输出表（可点击跳转对应表详情血缘模块）与转换 SQL。
- 后端血缘接口（中心表图、任务列表、任务详情、任务/连线增删）保留不变；`GET /api/v1/lineage/graph` 不传 `table_id` 的全局图能力仍可用，但前端不再提供全局入口。

## 12. IP 角色访问控制契约

- 平台已移除登录、密码、JWT 与用户账号；所有 `/api/v1/**` 请求按来源 IP 决定角色，来源 IP 取 `request.client.host` 并归一化（IPv4-mapped IPv6 还原为 IPv4）。
- 角色绑定表 `ip_role_binding`：`ip_address` 唯一，`role` 取 `USER_ROLES`（`admin` / `meta_mgr` / `meta_reader`），可带 `remark`。
- 未绑定 IP 访问任意业务接口返回 `403`，错误码 `IP_NOT_BOUND`；角色无权执行返回 `403`，错误码 `PERMISSION_DENIED`。
- 启动时 `ensure_bootstrap_admin_ips` 将配置 `access.bootstrap_admin_ips` 中的 IP 绑定为 `admin`（已存在绑定时不覆盖其角色）；生产环境应配置实际管理员来源 IP，经反向代理部署时须由代理/uvicorn 透传真实客户端 IP。
- 当前身份查询：`GET /api/v1/access/me` 返回 `{ ip, role }`，前端据此显示当前 IP、角色与编辑类操作可用性。
- IP 绑定管理（仅 `admin`）：
  - `GET /api/v1/access/bindings` 返回全部绑定（按 `id` 升序）；
  - `POST /api/v1/access/bindings` 传 `{ ip_address, role, remark? }` 新建绑定，重复 IP 返回 `409 IP_BINDING_EXISTS`，非法 IP 返回 `422`；
  - `PUT /api/v1/access/bindings/{binding_id}` 传 `{ role, remark? }` 修改角色与备注，不存在返回 `404 IP_BINDING_NOT_FOUND`；
  - `DELETE /api/v1/access/bindings/{binding_id}` 解绑，成功后返回 `204`，不存在返回 `404 IP_BINDING_NOT_FOUND`。
- 审计日志 `actor_name` 与 `actor_ip` 记录来源 IP；打标/屏蔽/术语关联的 `created_by` 也记录来源 IP。
- 历史收藏与保存搜索迁移时以 `legacy-user-{原 user_id}` 作为 `client_ip` 保留；新数据按当前来源 IP 归属。
