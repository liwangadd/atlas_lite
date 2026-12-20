---
title: 开发与验证工作流
apply_to: '**/*'
summary: 改动落点对应的最小验证矩阵与测试运行规范
---

# 开发与验证工作流

## 验证触发矩阵

| 改动落点 | 必跑命令 |
| --- | --- |
| 后端 `app/` 或 `tests/` | `cd backend && ../.venv/bin/python -m pytest tests -q` |
| 前端 `.ts` / `.tsx` | `cd frontend && npx tsc --noEmit && npm run lint` |
| 前端样式 `.css` | `bash bin/check-consistency.sh`（重点看 `[8/8]`） |
| 跨端枚举 / 角色 / 错误码 | `bash bin/check-consistency.sh`（重点看 `[5/8]`） |
| 发布或收尾验收 | `bash bin/check-consistency.sh` + 后端 pytest + `cd frontend && npm run build` |

## 种子数据与数据库迁移

- 本地 SQLite 初始化：`./bin/run.sh seed`（自动执行 `alembic upgrade head` 并幂等写入演示数据）。
- 新增表或字段变更：`cd backend && ../.venv/bin/alembic revision --autogenerate -m "..."`，核对生成的迁移兼容 SQLite 与 MySQL。
- 性能测试数据：`cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/seed_perf_data.py`（默认 10000 张表 / 约 18 万字段，独立数据源可幂等重跑，`--reset` 清空后重建）。
- 全局搜索磁盘索引：服务启动时后台自动预热（缺索引就全量重建），也可手工执行 `cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/rebuild_search_index.py`；`GET /api/v1/search/index` 看状态与水位，`POST /api/v1/search/index/rebuild`（管理员）全量重建。
- 血缘测试数据：`cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/seed_lineage_data.py`（在 `*_bench` 数据源的表上随机生成 `src → ODS → DWD → DIM / DWS → ADS` 有向无环血缘，固定种子 20261220、幂等；`--reset` 只清空 `lbench_%` 任务与连线，`--dry-run` 只看计划）。
