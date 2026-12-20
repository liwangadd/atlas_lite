---
title: 前端编码约定
apply_to: frontend/src/**/*.{ts,tsx,css}
summary: React 18 与 antd 4.24.16 的分层、共享组件、样式令牌和 Chrome 83 约束
---

# 前端编码约定

全局规则见根 `AGENTS.md`；接口语义见 `docs/llm/contracts.md`。

## 1. antd 版本与兼容基线

使用 **antd 4.24.16，不是 v5**；改组件、表格、表单前先读 `docs/llm/antd-v4-traps.md`。
浏览器兼容基线为 **Chrome 83**；改 CSS 前先读 `docs/llm/css-baseline.md`。

## 2. 目录职责

| 目录 | 职责 | 禁止 |
| --- | --- | --- |
| `api/` | 请求封装、接口类型（snake_case） | 业务编排 |
| `hooks/` | 可复用状态逻辑 | 页面私有逻辑 |
| `components/` | 通用 UI 与血缘图组件 | 业务页面 |
| `pages/` | 页面组合与编排 | 直接调 axios |
| `utils/` | 纯函数、枚举选项、错误格式化 | 有副作用的 UI |
| `app/` | 全局上下文（认证、Cmd+K 命令面板、路由） | 页面业务 |

## 3. 样式与令牌硬约束

- `main.tsx` 导入顺序即层叠顺序：antd CSS → `tokens.css` → `base.css` → `layout.css` → `ui-kit.css` → `pages/*.css` → `antd-v4-overrides.css`。
- 色值、字号、圆角、动效时长只进 `tokens.css`；其他样式文件一律 `var(--ui-*)`。
- 一个类名只在一个样式文件定义。
- **flex 容器禁 `gap`**，纵向用 `> * + * { margin-top }`，横向用 `margin-left`；换行流式容器用子项 `margin-bottom` + 容器负 `margin-bottom`。grid 容器可使用 `gap`。
- 禁止 `:focus-visible` 单独使用、`:has()`、`:is()`、`inset`、`aspect-ratio`。

## 4. 组件与交互规范

- `.tsx` 只导出 PascalCase 组件；常量、类型、Context 放 `.ts`。禁 `export *`。
- 破坏性确认（删除、清空、解绑关键血缘）统一用 `Modal.confirm` 并传 `autoFocusButton: "cancel"`。
- `Popconfirm` 不支持 `description`，多行说明改用 `Modal.confirm`。
- 表格空值统一显示 `—`（`EMPTY_TEXT`）；标签统一用 `TagBadge` 呈现直接/传播/屏蔽状态。
- 请求统一经 `api/requestFactory.ts`，错误提示统一用 `useMessageApi` + `getErrorMessage`。
- 全局搜索命令面板经 `CommandPaletteContext` 在顶栏或 `Cmd/Ctrl+K` 触发。
