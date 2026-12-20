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
