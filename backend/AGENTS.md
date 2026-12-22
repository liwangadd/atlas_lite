---
title: 后端编码约定
apply_to: backend/**/*.py
summary: FastAPI 与 SQLAlchemy 2.0 的目录边界、四层模板、软删除/乐观锁、错误处理和测试规则
---

# 后端编码约定

全局规则见根 `AGENTS.md`；跨端字段和状态语义以 `docs/llm/contracts.md` 为准。

## 1. 目录边界

- `services/` 按业务域分包：`auth/`、`audit/`、`catalog/`、`classification/`、`lineage/`、`glossary/`、`search/`、`ingestion/`、`workspace/`。
- 公开 API 经域包 `__init__.py` 导出，实现模块用 `_` 前缀；跨域只能 `from app.services.<domain> import X`。
- `api/v1/` 一个资源域一个文件，子路由在 `router.py` 注册。端点只做参数解析 → 权限 → service → 响应，函数名加 `_endpoint`。
- `models/` 与 `schemas/` 所有公共类必须在各自 `__init__.py` 显式导出。

## 2. 工具与运行

- Python 3.9+；文件顶部写 `from __future__ import annotations`，类型用 `Optional[X]` / `List[X]` / `Dict[X]`，禁 `X | None`。
- import 顺序：标准库 → 第三方 → `app.*`，组内字母序。
- 结构变更必须生成 Alembic 迁移，禁止运行时 `Base.metadata.create_all()`。

## 3. Models 与软删除 / 乐观锁

- 基类顺序固定 `Base` 在前；使用 SQLAlchemy 2.0 `Mapped` / `mapped_column`，复用 `models/mixins.py`。
- 字段顺序：主键 → 业务字段 → 外键 → 时间戳；`String(n)` 显式给长度，外键加 `index=True`，每列写中文 `comment`。
- 可软删主表使用 `SoftDeleteMixin` + `uniq_slot`（在用恒为 `0`，软删写入本行 `id`），业务唯一键写 `UNIQUE(业务键, uniq_slot)`。
- 会话级过滤器（`app/db/session.py`）自动排除 `is_deleted=1`；查全量仅用 `include_deleted(stmt)`。
- 核心资产主表（数据源/库/表/标签/血缘任务/术语）含 `version` 乐观锁列，更新采用原子条件 UPDATE 比对并自增。

## 4. 错误与唯一约束

- 业务错误统一抛 `core/errors.py` 派生类，必带 `code="SCREAMING_SNAKE"`。
- 提交唯一约束冲突必须走 `commit_or_conflict` 或 `conflict_from_integrity`，并在 `UNIQUE_CONFLICT_MAP` 同时登记 MySQL 约束名和 SQLite `表.列` token。

## 5. 复用清单

- 基础设施：`core/errors.py`、`core/pagination.py`、`core/query_filters.py`、`core/client_ip.py`、`core/deps.py`、`core/request_context.py`。
- 业务设施：`services/audit.record_audit()`、`services/audit.compute_diff()`。
- 数据模板：`models/mixins.py`、`db/session.py` 的 `include_deleted`。
