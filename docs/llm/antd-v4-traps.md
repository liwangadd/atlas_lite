---
title: antd v4 陷阱清单
apply_to: frontend/src/**/*.{ts,tsx}
summary: antd 4.24.16 的 API 静默失效、表格表单行为和布局陷阱
---

# antd v4 陷阱清单

本项目使用 **4.24.16，不是 v5**。不支持的 prop 常被静默忽略。

## 1. 常见静默失效 API

| API / 行为 | 结论与替代 |
| --- | --- |
| 表格列 `hidden` | v4 不生效；通过列定义过滤控制显隐 |
| `Popconfirm description` | 不生效，只显示 `title`；多行确认改用 `Modal.confirm` |
| `Modal.confirm` 初始焦点 | 默认落在「确定」；破坏性确认必传 `autoFocusButton: "cancel"` |
| `Select` 受控为空 | 传 `value={undefined}` 会放弃受控；受控为空传 `value={null}` |
| `Drawer` 的关闭出口 | 关闭按钮、遮罩、Esc 均走 `onClose` |
| `Input.Search` 在 flex 中 | 内部 table/table-cell 易偏移；简洁搜索用普通 `Input` + `prefix` + `onPressEnter` |
| `Popover` 内 `autoFocus` | Portal 挂载位置会导致整页跳转；改用 `ref` + `focus({ preventScroll: true })` |
| `antd` 预设 Tag 配色 | 部分浅底深字不达 12px AA 对比度；统一使用 `TagBadge` 与 `--ui-*` 令牌 |
| `ConfigProvider theme` | v4 不支持 v5 的 `theme.token`；主题通过 `tokens.css` 与 `antd-v4-overrides.css` 控制 |

## 2. 布局陷阱

- `Button` 两个中文字符间默认插入空格；需要紧凑展示或省略号时包一层 `<span>`。
- `.ant-table-content` 未设 `scroll.x` 时无横向滚动；宽表显式设 `scroll={{ x: "max-content" }}`。
- 覆盖表格单元格 padding 时必须保留 `:not(.ant-table-measure-row)`。
