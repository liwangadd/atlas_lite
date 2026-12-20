# AGENTS.md

> 编码智能体入口。这里只放常驻硬约束、文档路由和验证命令；实现细节在对应专题文档。

## 1. 项目与版本

`atlas-lite` 是简版数据库元数据管理平台（参考 Apache Atlas 核心能力与 `cadre-mgr` 架构规范）。业务文案、注释和 docstring 用中文；API 与数据库字段用 snake_case。

| 端 | 技术栈 | 硬约束 |
| --- | --- | --- |
| 后端 | FastAPI + SQLAlchemy 2.0 + Alembic | Python 3.9+：顶部 `from __future__ import annotations`，用 `Optional[X]`，禁 `X \| None`；结构变更只走 Alembic |
| 前端 | React 18 + TypeScript + Vite | antd 4.24.16，**不是 v5**；Chrome 83 CSS 基线，flex 容器禁 `gap` |
| 数据 | SQLite（开发默认）/ MySQL 8 | 禁止运行时建表、改表；唯一约束与枚举须兼容两种数据库 |

脚本按语言分目录：`bin/` 放 `.sh` 入口与 `bin/lib/` 公共库，`scripts/` 放 Python 种子与一致性校验脚本。

## 2. 硬不变量

1. **破坏性操作先征得用户同意**：破坏性 git、删表/列、回卷已发布迁移、移动共享代码路径等。
2. **提交消息全英文**：subject 与正文均用 Conventional Commits；其他业务文本用中文。
3. **单向分层**：后端 `api → services → models/schemas`，共享设施进 `app/core`；前端 `pages → hooks/api/components/utils`。禁止页面直写 axios、路由拼 SQL。
4. **目录即边界**：服务按业务域分包，公开 API 经域包 `__init__.py` 导出；禁止跨域 import 内部 `_` 模块。
5. **先复用再扩展**：先查端内「复用清单」并搜索实现；优先扩展既有同层文件，不建影子实现。
6. **跨端同步**：字段、错误码、枚举、角色权限、分页和日期变更必须两端及 `docs/llm/contracts.md` 同步。
7. **样式合规**：色值只进 `tokens.css`；布局写 CSS 类；flex 容器禁 `gap`；一个类名只在一个样式文件定义；`main.tsx` 的导入顺序就是层叠顺序。
8. **文件格式**：文本用 LF + UTF-8 无 BOM；禁硬编码 Windows 盘符；`.sh` 保留可执行位。

## 3. 文档分层与加载

| 层级 | 文档 | 加载时机 |
| --- | --- | --- |
| L0 常驻 | 本文件 | 每个任务 |
| L1 端内规范 | `backend/AGENTS.md` / `frontend/AGENTS.md` | 改对应端时读对应一份 |
| L1 按需专题 | `docs/llm/antd-v4-traps.md` | 改 antd 组件、表格、表单 |
|  | `docs/llm/css-baseline.md` | 改 CSS、布局、浏览器兼容 |
|  | `docs/llm/contracts.md` | 改接口字段、错误码、枚举、传播语义、审计 |
|  | `docs/llm/workflow.md` | 选择验证项、提交、改测试结构 |
|  | `docs/llm/anti-patterns.md` | **先扫标题，命中症状才读条目** |
| L2 业务事实 | `docs/database-design.md` | 改表结构、唯一约束、迁移任务时读取 |

通常加载 L0 + 一份端内规范；命中专题再补一份。

## 4. 验证命令

| 用途 | 命令 | 通过判据 |
| --- | --- | --- |
| 前端类型 | `cd frontend && npx tsc --noEmit` | 无输出 |
| 前端格式 | `cd frontend && npm run format:check` | 通过 |
| 前端 lint | `cd frontend && npm run lint` | 0 error |
| 前端构建 | `cd frontend && npm run build` | 构建成功生成 `dist/` |
| 后端单域 | `cd backend && ../.venv/bin/python -m pytest tests/test_<module>.py` | 全绿 |
| 后端全量 | `cd backend && ../.venv/bin/python -m pytest tests -q` | 全绿 |
| 规则校验 | `bash bin/check-consistency.sh` | 末行「一致性检查通过」 |

## 5. 权威顺序与维护

冲突时：**代码事实 > 本文件 > L1 > L2**；规则缺失时沿用同层现有模式。一项规则只在一个文档完整展开，其他位置只留结论和链接。

- 契约归 `docs/llm/contracts.md`，验证选择归 `docs/llm/workflow.md`，其余端内规则归对应 `AGENTS.md`。
- L1 必须有 frontmatter（`title` / `apply_to` / `summary`）。
- 踩坑按 `docs/llm/anti-patterns.md` 四段回写：「症状 → 根因 → 正确做法 → 可执行确认点」。
