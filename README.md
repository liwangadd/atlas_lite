# Atlas Lite — 简版数据库元数据管理平台

参考 Apache Atlas 基础核心能力构建的数据库元数据管理平台，工程架构与 LLM 协作文档规范对齐 `cadre-mgr`。

## 核心能力

- **资产目录与详情**：数据源/实例 → 数据库 → 表/视图 → 字段四级元模型，支持自定义 JSON 扩展属性、表结构内联编辑、负责人维护。
- **全局搜索与命令面板**：多维 Facet 组合筛选（类型、数据源、库、标签、负责人），支持 Alfred 风格类型前缀（`表 订单` / `字段 手机号` / `术语 活跃`），`Cmd/Ctrl+K` 全局快捷跳转；候选集由基于磁盘的倒排索引预筛，索引缺失时自动回退全表 SQL 搜索。
- **分类标签与双通道传播**：支持分级标签分类、表/列挂载、独立开关「向下游血缘传播」与「向子字段传播」、目标端只读溯源路径展示与单点屏蔽。
- **表级数据血缘**：`源表 → Process/Job → 目标表` 模型，在数据表详情页「数据血缘」模块查看当前表上下游（方向/深度可选），支持新增上下游血缘、任务详情抽屉与连线维护，前端自研 SVG + `dagre` 自动分层布局（缩放/平移/高亮/纵横切换/全屏/拖拽/小地图）。
- **业务术语表 Glossary**：分类树 + 术语定义 + 与表/列双向关联。
- **DDL 导入与批量导入导出**：粘贴 `CREATE TABLE` SQL 一键解析预览并入库；支持 Excel / CSV / JSON 导入导出。
- **变更审计 Audit**：增删改留痕、字段级前后快照 diff 查看。
- **收藏夹与保存搜索**：支持资产收藏与常用多维搜索条件保存。
- **轻量认证与角色权限**：JWT 登录，内置 `admin`（管理员）、`steward`（数据管家）、`viewer`（只读访客）。

## 快速开始

```bash
# 1. 准备开发依赖（创建 .venv、安装前后端依赖）
./bin/prepare-dev.sh

# 2. 初始化数据库迁移并写入演示数据
./bin/run.sh seed

# 3. 启动前后端开发服务
./bin/run.sh
```

默认地址：
- 前端工作台：`http://localhost:5173`
- 后端 API：`http://localhost:8080`
- Swagger 文档：`http://localhost:8080/docs`

默认演示账号：
- 管理员：`admin` / `admin123`
- 数据管家：`steward` / `steward123`
- 只读访客：`viewer` / `viewer123`

## 常用脚本

```bash
./bin/prepare-dev.sh [backend|frontend]
./bin/run.sh [backend|frontend|seed]
./bin/build.sh [backend|frontend]
./bin/package-offline.sh [--arch x64|arm64] [--glibc 2.28] [--python-version 3.9]
bash bin/check-consistency.sh

# 性能测试数据（默认 10000 张表 / 约 18 万字段，独立数据源，可重复执行）
cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/seed_perf_data.py

# 全局搜索磁盘索引：查看状态 / 全量重建（服务启动后也会后台自动预热）
cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/rebuild_search_index.py --status
cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/rebuild_search_index.py

# 基于现有表随机生成上下游血缘（固定种子 20261220，可幂等重跑；--reset 只清 lbench_* 任务与连线）
cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/seed_lineage_data.py
cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/seed_lineage_data.py --dry-run
cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/seed_lineage_data.py --reset
```

## 离线部署

在联网构建机生成离线安装包（包含后端 wheel、前端构建产物与版本锁定文件）：

```bash
./bin/package-offline.sh
```

默认输出到 `offline-release/`，同时生成同名目录与 `.tar.gz` 压缩包。目标机架构或 glibc 与
构建机不同时，用 `--arch` / `--glibc` 指定（如 `--arch arm64 --glibc 2.28`）。
完整的目标机安装、MySQL 迁移、后端启动与 Nginx 配置见
[docs/OFFLINE_DEPLOYMENT.md](docs/OFFLINE_DEPLOYMENT.md)。

## 文档导航

协作开发请优先阅读根目录 [AGENTS.md](AGENTS.md)（唯一入口）。
