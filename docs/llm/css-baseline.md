---
title: CSS 与浏览器兼容基线（Chrome 83）
apply_to: frontend/src/**/*.{css,tsx,ts}
summary: Chrome 83 下 flex gap 禁令、可用与禁用 CSS 能力、聚焦态写法
---

# CSS 与 Chrome 83 兼容基线

基线为 **Chrome 83.0.4103.116**。flex、grid、CSS 变量（`var()`）、`sticky`、`:focus-within` 可用。

## 1. flex 容器禁 `gap`

flex `gap` 从 Chrome 84 才支持，83 上静默失效；**grid `gap` 合法**。

- 纵向 flex 用 `.x > * + * { margin-top: Npx; }`，横向 flex 用 `.x > * + * { margin-left: Npx; }`。
- `flex-wrap` 多行容器用子项 `margin-bottom: Npx; margin-right: Npx;` 配合容器负 `margin-bottom` / `margin-right` 抵消。
- 裸文本节点不参与 `> * + *` 匹配；图标与文案间用图标的 `margin-right`。

## 2. 禁用 CSS 特性速查

| 能力 | 起始版本 | 83 上表现 |
| --- | --- | --- |
| flex `gap` | 84 | 子项无间距 |
| `content-visibility` | 85 | 声明无效 |
| `:focus-visible`、`::marker` | 86 | 整条规则丢弃 |
| `inset` | 87 | 四向定位声明无效（展开为 top/right/bottom/left） |
| `aspect-ratio`、`:is()`、`:where()` | 88 | 声明或整条规则无效 |
| `accent-color` | 93 | 声明无效 |
| `scrollbar-gutter` | 94 | 声明无效 |
| `:has()` | 105 | 整条规则丢弃 |
| `subgrid` | 117 | 声明无效 |

## 3. 聚焦态写法

纯聚焦态成对写：

```css
.x:focus { /* Chrome 83 兜底 */ }
.x:focus:not(:focus-visible) { /* 现代浏览器撤销鼠标聚焦 */ }
```
