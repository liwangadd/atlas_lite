---
title: 常见反模式与踩坑记录
apply_to: '**/*'
summary: 按症状检索；新增条目须含「症状 → 根因 → 正确做法 → 可执行确认点」四段
---

# 常见反模式与踩坑记录

先扫标题，命中症状再读正文。

## SQLite 与 MySQL 唯一约束错误文本差异

- **症状**：重复创建同名数据源/表/标签时，SQLite 返回 409，MySQL 却返回 500。
- **根因**：SQLite 报错格式为 `UNIQUE constraint failed: table.col`，MySQL 为 `Duplicate entry ... for key 'uq_xxx'`。
- **正确做法**：在 `backend/app/core/errors.py` 的 `UNIQUE_CONFLICT_MAP` 中同时登记 MySQL 约束名和 SQLite `表.列` token。
- **可执行确认点**：检查 `backend/app/core/errors.py` 的 `UNIQUE_CONFLICT_MAP` 并运行 `pytest tests/test_catalog.py`。

## Python 3.9 运行时联合类型语法报错

- **症状**：FastAPI 启动或 Pydantic 解析 schema 时报 `TypeError: unsupported operand type(s) for |`。
- **根因**：Python 3.9 不支持 `X | None` 运行时注解求值。
- **正确做法**：文件顶部统一加 `from __future__ import annotations`，所有可空类型使用 `Optional[X]`。
- **可执行确认点**：`grep -rn " | None" backend/app` 应为空。

## React 17+ 原生 onWheel 为 passive，滚轮缩放无法阻止页面滚动

- **症状**：血缘图画布滚轮缩放时，页面同时上下滚动，`e.preventDefault()` 调用无效并出现浏览器 console 警告 `Unable to preventDefault inside passive event listener`。
- **根因**：React 17+ 将根容器上的 `wheel` 监听注册为 passive，无法在合成事件里阻止默认滚动行为。
- **正确做法**：在 `useEffect` 中通过 `el.addEventListener("wheel", handler, { passive: false })` 原生绑定事件，并在清理函数中 `removeEventListener`；不要用 JSX 的 `onWheel` 做 `preventDefault`。
- **可执行确认点**：在 `LineageGraph.tsx` 中搜索 `passive: false` 与对应的清理函数，并在浏览器控制台确认滚轮缩放时无 passive 警告且页面不滚动。

## 派生状态用 effect 重置导致首帧旧偏移闪烁

- **症状**：切换血缘图布局方向或重跑布局后，画布先闪现上一轮的节点拖拽偏移，再跳回新布局。
- **根因**：把拖拽偏移存在 `useState`，再用 `useEffect` 在 `fitKey` 变化时异步清空；React 提交首帧时旧状态仍在，异步清理晚一拍。
- **正确做法**：拖拽偏移与当前布局的 `fitKey` 绑定存储（如 `{ fitKey, offsets }`），渲染时只在 `fitKey` 匹配时使用；不通过 `useEffect` 重置派生状态。
- **可执行确认点**：检查 `LineageGraph.tsx` 中 `offsets` 的消费处有 `fitKey` 相等判断，且组件内不存在用于清空偏移的 `useEffect`。

## Hook 每次渲染返回新对象导致页面无限请求

- **症状**：打开任意列表页（如 `/catalog`、`/classifications`）后网络面板持续刷新，同一接口每几秒被请求数十次，后端 CPU 被打满直至无响应；页面本身看起来仍在加载。
- **根因**：`useMessageApi()` 等 Hook 直接 `return { success, error, warning }`，每次渲染都是新对象；页面把它写进 `useCallback` 依赖，`useCallback` 随之重建，监听该回调的 `useEffect` 再次触发请求，请求后 `setState` 又触发渲染，形成 `render → useCallback 重建 → useEffect 重跑 → setState → render` 的死循环。
- **正确做法**：凡是被放进依赖数组的 Hook 返回值，必须用 `useMemo` 固定引用（或用 `useRef` / 模块级单例）；`useCallback` 内部的函数只依赖稳定引用。
- **可执行确认点**：检查 `frontend/src/hooks/useMessageApi.ts` 返回值为 `useMemo(..., [])`；在任一页面停留 3 秒后 `performance.getEntriesByType("resource")` 中 `/api/v1/` 记录数不再增长。

## 顶层 Suspense 包裹 Routes 导致首次进入懒加载路由时整页闪白

- **症状**：首次点击左侧菜单进入尚未访问过的页面时，侧边栏与顶栏整块消失、全屏出现加载态，视觉上等同整页刷新；之后再次进入同一页面不再出现。
- **根因**：`App.tsx` 最外层用 `<Suspense fallback={<PageLoading />}>` 包住整个 `<Routes>`。懒加载子路由首次挂起时，会命中这个最外层边界，把 `ProtectedLayout` / `AppShell`（侧栏、顶栏）一并替换成 fallback。
- **正确做法**：Suspense 边界放在路由内容区内：`ProtectedLayout` 返回 `<AppShell><Suspense fallback={<PageLoading />}><Outlet /></Suspense></AppShell>`；登录页单独包 `<Suspense>`。顶层 `Routes` 不包 Suspense。
- **可执行确认点**：`frontend/src/App.tsx` 中 `App` 函数内不出现 `<Suspense>`，`ProtectedLayout` 的 `Suspense` 只包 `<Outlet />`；用 Playwright 首次点击每个菜单并用 `requestAnimationFrame` 采样，`.app-shell` 的 `display` 与宽高始终非零，`.page-loading-box` 只出现在 `.app-content` 内。

## antd Tree 长节点文本把图标挤到上一行

- **症状**：资产目录的目录树中，数据库表名较长（如 `ads_exec_dashboard_mv`）时，表图标独占一行、表名掉到下一行，节点高度由 24px 变成 48px。
- **根因**：antd 4 Tree 的 `.ant-tree-node-content-wrapper` 是 `display: block` 且 `flex: 0 1 auto`，父级 `.ant-tree-treenode` 是 flex 行；标题文本会在 wrapper 内换行，wrapper 宽度被压到图标宽度。树容器没有横向滚动，只能压缩内容。
- **正确做法**：在树滚动容器上设 `overflow: auto`（父卡片用 `display: flex; flex-direction: column` 让 header 固定、body 收缩滚动）；`.ant-tree` 设 `width: max-content; min-width: 100%`；节点内容 wrapper 设 `flex: none; white-space: nowrap`，`.ant-tree-title` 设 `white-space: nowrap`。
- **可执行确认点**：在 `/catalog` 展开 `olap_clickhouse → ads_bi`，长表名节点高度保持 28px 以内、图标与标题 `getBoundingClientRect().top` 同行走；`.catalog-tree-body` 的 `scrollWidth > clientWidth` 且可横向滚动。

## 传播快照缓存 TTL 小于构建耗时导致永久 miss

- **症状**：万表场景下 `GET /catalog/tables/{id}` 每次 5~15s，连续请求也不变快；传播快照缓存看似已加，实际一次未命中。
- **根因**：缓存写入时用的是构建**开始前**的 `time.monotonic()`，而构建本身耗时（4.8s）大于 `_CACHE_TTL_SECONDS`（2.0s），存入的瞬间已经过期；并发请求也无锁，多个请求同时各自全量重算（thundering herd）。
- **正确做法**：TTL 必须显著大于一次构建耗时（如 30s，配合 `before_flush` 纪元失效），时间戳在构建**完成后**再取；用 `threading.Lock` 双检锁保证同一时刻只有一个线程构建。更根本的是别在快照里全量实例化 `column_meta`：列名由调用方（详情页已有字段行）传入即可。
- **可执行确认点**：连续两次调用 `build_propagation_snapshot(db)`，第二次应为毫秒级；`backend/tests/test_atlas_core.py::test_detail_terms_lineage_do_not_scan_full_column_table` 断言没有无 WHERE 范围条件的 `column_meta` 查询。

## 进程内快照缓存持有 ORM 实例导致 DetachedInstanceError

- **症状**：`get_table_detail` 在第二次请求时抛 `sqlalchemy.orm.exc.DetachedInstanceError: Instance <EntityClassification> is not bound to a Session`。
- **根因**：`_PropagationSnapshot` 存的是 `EntityClassification` / `BlockedPropagation` / `Classification` 等 ORM 对象，进程内缓存被后续请求（新 Session）复用；首次请求的 Session 关闭后，再读这些对象属性就会尝试刷新并报错。
- **正确做法**：被进程内缓存跨请求复用的结构必须存纯数据（`NamedTuple` / `dataclass` 字段快照，如 `_AttachmentBrief` / `_BlockBrief` / `_ClsBrief`），不持有任何 ORM 实例或 lazy 关系。
- **可执行确认点**：`backend/app/services/classification/_propagation.py` 的 `_PropagationSnapshot` 字段类型不含 `app.models.*` 类；`pytest tests -q` 全绿（`test_full_catalog_lineage_propagation_glossary_audit_flow` 连续多次请求详情）。

## 全局搜索慢：长文本词边界匹配走逐行正则 UDF 且同一谓词重复扫描

- **症状**：万表 / 18 万字段场景下 `GET /api/v1/search?keyword=delivery_type&entity_type=column` 需 7~8s（搜 `order`、`a` 等高频词更慢），CPU 打满，并发时同一进程的其他接口一起变慢；`entity_type=table` 也耗时 4~5s。
- **根因**：`_prose_contains` 对 ASCII 词用 `lower(col) REGEXP 词边界` 匹配 `comment` / `description` / `remark` 三个长文本字段，SQLite 的 REGEXP 是 Python UDF，每行每列回调一次 `re.search(pattern, value)`（每次还走 `re._compile`）；列分支的「总数 COUNT + 当前页 + table_id/source_type/owner 三个分面」各自全表扫描一遍，同一谓词被重复求值 5 次；搜索还无条件调 `compute_table_tag_ids_map` 遍历全库 10,018 张表算传播标签。
- **正确做法**：① ASCII 词先 `lower(col) LIKE %kw%` 超集预筛、再 `REGEXP` 精筛（LIKE 是词边界命中的必要条件，语义等价，UDF 调用量降到 0）；② 每个分支只聚合一次（列分支 `GROUP BY table_id, source_type, owner`），总数与三个分面都从这次结果派生；③ 标签只对「直接打标表 + 其血缘下游闭包」求值（`candidate_tagged_table_ids`），不再遍历全库表；④ SQLite 的 `regexp` UDF 用 `functools.lru_cache` 缓存编译后的正则。
- **可执行确认点**：`backend/tests/test_atlas_core.py::test_search_column_branch_single_scan_and_like_prefilter`（断言 column 分支 SQL 同时含 `LIKE` 与 `REGEXP` 且 LIKE 在前、每次搜索 `column_meta` SQL ≤4 条）与 `test_search_only_computes_tags_for_candidate_tables`；`backend/tests/test_atlas_core.py::test_search_type_scope` 仍验证 `order` 不命中 `order_status`。实测同场景 7.4s → 约 1s。

## 收藏列表慢：解析收藏实体时无条件全表扫描 table_meta

- **症状**：万表场景下 `GET /api/v1/workspace/favorites` 每次 0.5~0.9s（并发时 >1s），前端「我的收藏」首屏约 1.7s，排序 / 筛选 / 搜索每次交互同样慢；`POST /workspace/favorites` 也被拖慢到 ~0.6s；但 `favorite_asset` 只有几条记录。
- **根因**：`services/workspace/_service.py` 的 `_resolve_favorites` 每次调用都用 `select(TableMeta)`（以及 DataSource / DatabaseMeta / Classification / GlossaryTerm / LineageProcess）无条件全表加载成 ORM 对象再建 map；`list_favorites` 即使只要当前页 8 条、只用到 `id / name / database_id` 三列，也要把 10,018 张表的 17 列（含 `ddl_sql`、`custom_attributes` JSON）全部取回并实例化，单这一步占接口耗时 ~90%。前端开发态 `<React.StrictMode>` 双发请求且只用 `cancelled` 标记丢弃响应、不 abort，放大了等待时间。
- **正确做法**：① `_resolve_favorites` 先按收藏行收集 `entity_type → set(entity_id)`，再对每类实体只做 `select(Model.id, Model.name, ...).where(Model.id.in_(ids))` 的定向查询（表再按需补 `database_id`、库按需补 `data_source_id`），只取元组不做 ORM 实例化；未命中时保持原兜底文案（`#id` / `entity_type`）；② `add_favorite` 复用同一函数自动受益；③ 前端页面级列表请求改 `AbortController`，条件变化时 abort 在途请求（`fetchFavorites` 透传 `signal`），并在 cleanup 中 abort。
- **可执行确认点**：`backend/tests/test_atlas_core.py::test_favorites_list_does_not_scan_full_entity_tables`（监听 `before_cursor_execute`，断言六张实体表查询都带主键 `IN`/`=` 范围条件）；`cd backend && ../.venv/bin/python -m pytest tests -q` 全绿；万表库实测接口 0.5~0.9s → 约 13~34ms，`list_favorites` 进程内 400ms → 7~9ms。

## 血缘图/任务清单全量加载 ORM 导致中心表查询被全库数据拖慢

- **症状**：万表库写入千级血缘任务后，`GET /api/v1/lineage/graph?table_id=...&depth=3`（仅 6 个节点）耗时从 ~35ms 涨到 560~650ms，`GET /api/v1/lineage/processes` 耗时 750~1000ms、返回 1MB+；并发 10 时全局图 p50 约 8s。增加血缘数据本身不应影响单表邻域的查询延迟。
- **根因**：`services/lineage/_service.py` 的 `get_lineage_graph` 每次都用 `select(LineageEdge)` / `select(LineageProcess)` 全量加载 3660 条边与 1360 个任务（包含 `sql_text`、`description`、`custom_attributes` 大字段）成 ORM 对象，再在 Python 里裁剪中心表的邻域；`list_processes` 同样全量加载边与任务，并逐行实例化。`build_propagation_snapshot` 也把 `lineage_edge` 整表实例化为 ORM 行。
- **正确做法**：① 中心表子图按 `lineage_edge.table_id IN / process_id IN` 逐层索引查询（`_collect_center_subgraph`），只加载图上任务且只投影 `id / name / process_type / owner`；② 全局图使用 join `lineage_process` + `table_meta` 的 Core 边查询（`_valid_edge_query`）过滤软删；③ `list_processes` 使用 Core 列投影，连线只取 `process_id / direction / table_id` 并 join `table_meta`；④ 传播快照的边查询只投影 3 列，不再实例化 ORM；⑤ 有效标签只对 `candidate_tagged_table_ids(snap)` 候选表求值。
- **可执行确认点**：`backend/tests/test_atlas_core.py::test_lineage_graph_queries_are_index_scoped_and_skip_big_columns`（监听 `before_cursor_execute`，断言中心表图每条 `lineage_edge` 查询都带 `table_id in` / `process_id in`、全局图 join 两端实体、所有血缘图查询的 `lineage_process` 投影不含 `sql_text`、任务清单连线只投影 3 列）。实测 3638 条边 / 1350 个任务下：中心表图 438ms → 约 50ms，全局图 870ms → 约 400ms，任务清单 485ms → 约 330ms。

## 血缘大图用 dagre 布局导致 4382 节点首屏卡顿 13 秒

- **症状**：生成 1350 个血缘任务后打开「数据血缘」全局页，页面卡在加载态约 22s 才渲染出图；profile 显示 `dagre.layout` 单次耗时约 13.3s（4382 节点 / 3660 条边）。
- **根因**：`components/LineageGraph.tsx` 对所有图无条件走 `dagre` 分层布局，dagre 的交叉最小化是较重算法，节点数上万级时超线性增长；而万级全量血缘图只需要「能看清分层方向」，不需要精细的最小交叉优化。
- **正确做法**：在 `LineageGraph.tsx` 里按节点数分流：`>= 600` 节点走 O(V+E) 的 `computeLayeredLayout`（Kahn 拓扑序 + 最长路径分层 + 同层前驱重心排序，异常有环数据统一放到最后一层防止丢节点），小图（表详情中心表视图）仍走 dagre 精细布局；全局血缘工作台已下线，表详情页只展示当前表的上下游邻域。
- **可执行确认点**：`grep -n "LARGE_GRAPH_NODE_THRESHOLD\|computeLayeredLayout" frontend/src/components/LineageGraph.tsx`；无头 Chrome 直接渲染 `LineageGraph` 4382 节点全量图，首屏 < 5s（实测约 3.1s，原 23s；该大图路径仍由 `LineageGraph` 保留以支持任意超大子图）。

## 全局搜索仍慢：关键词命中集只能靠全表 LIKE/REGEXP 扫描，且搜索请求串上重建成本

- **症状**：万表 / 18 万字段场景下，压掉逐行正则 UDF 与重复扫描后，`GET /api/v1/search?keyword=delivery_type&entity_type=column` 仍需约 0.9~1.4s；`entity_type=table` 约 0.9s；并发时同一进程其它接口一起变慢。命中越少反而越慢（因为候选面只看全表扫描才知道）。
- **根因**：候选集（「哪些字段可能命中」）与精确判定（`lower(col) LIKE` + 词边界 `REGEXP`）是同一次全表扫描；18 万字段里只有 258 个命中，也要扫完 18 万行。搜索请求上一旦再叠一次「主库 max(id) 水位查询」或「同步写索引」，会把索引收益吃光。
- **正确做法**：① 磁盘倒排索引只做**超集预筛**：`n:`（字段名/类型 bigram）、`p:`（长文本 bigram）、`w:`（长文本 ASCII 整词），候选 ID 以 `column_meta.id IN (...)` 下推，精确判定仍交回原 SQL——命中语义零变化；② 搜索请求路径上只读索引文件、不查主库（水位校验按 `check_ttl_seconds` 节流）；③ 写入侧用 SQLAlchemy Session `before_flush` / `after_commit` 事件增量维护（含库/数据源改名级联、软删除），绕过 ORM 的写入靠水位校验兜底（落后多则后台全量重建）；④ 索引缺失/损坏/候选超上限时一律回退原 SQL 搜索；⑤ 候选集大于 60000 时该类不下推（18 万字段实测：2.5 万候选 ~2.7 倍，6 万 ~1.2 倍，9 万已小于 1 倍——阈值定在收益翻转点之前）。
- **可执行确认点**：`backend/tests/test_atlas_core.py::test_search_index_narrows_sql_and_keeps_hit_semantics`（断言 column 分支 SQL 带 `column_meta.id in (`，且与关闭索引时的响应 JSON 完全相等）、`test_search_index_incremental_sync_on_commit`（新增/改名/软删即时生效）、`test_search_falls_back_when_index_missing_or_disabled`（索引关闭结果一致）；开索引/关索引各跑 18 组关键词的结果逐字节比对一致；实测 `delivery_type`/column 1.27s → 0.06s（约 20 倍）、`配送方式` 0.90s → 0.04s、`dwd_trade_order`/table 0.84s → 0.06s、`gmv_amount` 0.91s → 0.15s。
