# 离线部署说明

本文说明如何在无法访问互联网的目标服务器上部署 atlas-lite。

## 1. 部署方式

推荐在一台可以联网的构建机上生成离线包，再通过 U 盘或内网把压缩包传到目标服务器。

```text
浏览器 → Nginx → FastAPI/Uvicorn → SQLite / MySQL 8
```

目标服务器运行时不需要 Node.js、npm 或前端 `node_modules`。离线包已经携带前端构建产物
`frontend/dist` 和后端全部 Python wheel，只需要目标机具备 Python 3.9+ 与 Nginx。

## 2. 构建离线安装包

构建机需要具备：

- Python 3.9 或更高版本（与目标机主版本保持一致）；
- Node.js 与 npm；
- 可访问 Python 包索引和 npm registry；
- 与目标机相同的操作系统 / CPU 架构（Linux 目标机不要在 macOS 上直接用默认路径打包，
  见下方 `--arch` / `--glibc`）。

在项目根目录执行：

```bash
./bin/package-offline.sh
```

默认输出到 `offline-release/`，同时生成目录副本和压缩包：

```text
offline-release/
├── atlas-lite-offline-YYYYMMDDHHMMSS/
└── atlas-lite-offline-YYYYMMDDHHMMSS.tar.gz
```

也可以指定输出目录与包名：

```bash
./bin/package-offline.sh /tmp/releases atlas-lite-prod-20261220
```

脚本会完成以下工作：

1. 执行 `npm ci` 并按锁定版本 `npm run build`（`SKIP_NPM_CI=1` 可复用现有 `node_modules`）；
2. 在临时虚拟环境中安装 `backend/requirements.txt`，冻结出精确版本的
   `backend/requirements.lock.txt`；
3. 把后端依赖收集为 `backend/wheels/` 下的 wheel 包；
4. 用 `compileall` 检查后端 `app/` 与 `alembic/` 源码语法；
5. 组装后端源码、Alembic 迁移、`frontend/dist`、`config.example.yaml` 与本说明；
6. 生成 `PACKAGE_INFO.txt` 与 `SHA256SUMS` 校验文件。

### 2.1 目标机架构与 glibc

`backend/wheels/` 中的 wheel 与平台绑定。目标机与构建机不一致时显式指定参数：

```bash
# 目标机为 aarch64（统信/麒麟常见）、glibc 2.28
./bin/package-offline.sh --arch arm64 --glibc 2.28

# 目标机为 x86_64、Python 3.9
./bin/package-offline.sh --arch x64 --python-version 3.9 --abi cp39

# musllinux 等 --arch/--glibc 表达不了的场景（低层逃生口）
./bin/package-offline.sh --target-platform musllinux_1_2_x86_64 --auto-fallback
```

- `--arch` / `--glibc` 都给出或只给一个时，后端 wheel 走「按平台标签下载」路径；两者都不给时
  使用本地 `pip wheel` 构建当前平台 wheel。
- `--glibc` 是平台标签的**上界**（pip 的 `--platform` 是精确标签过滤而非兼容区间），
  必须填目标机的最低 glibc；跨架构打包时必须显式给出。
- `--python-version` / `--abi` 只在下载路径生效，默认取构建机 Python 的
  `major.minor` 与 `cp<major><minor>`。
- 可用 `./bin/package-offline.sh --help` 查看完整参数说明。

## 3. 复制到目标服务器

以 `/opt/atlas-lite` 为例：

```bash
mkdir -p /opt/atlas-lite
tar -xzf atlas-lite-offline-*.tar.gz -C /opt/atlas-lite --strip-components=1
cd /opt/atlas-lite
```

校验文件完整性：

```bash
sha256sum -c SHA256SUMS
# 没有 sha256sum 的系统：
shasum -a 256 -c SHA256SUMS
```

离线包目录结构：

```text
backend/
  app/               后端源码
  alembic/           Alembic 迁移脚本
  alembic.ini
  requirements.txt
  requirements.lock.txt
  wheels/            后端依赖离线 wheel
frontend/dist/       前端静态文件
config.example.yaml  配置模板
PACKAGE_INFO.txt     构建信息与目标平台
OFFLINE_DEPLOYMENT.md
SHA256SUMS
```

## 4. 准备运行环境

目标机需要 Python 3.9+ 与 `venv` 模块（Debian/Ubuntu 系可 `apt install python3-venv`），
以及 Nginx：

```bash
sudo apt update
sudo apt install -y python3-venv nginx
```

如需使用 MySQL 8，另行安装并保证 Python 依赖中的 `pymysql` 已随 wheel 提供（离线包已包含）。

## 5. 安装后端依赖

在目标服务器重新创建虚拟环境，不要复制构建机或其他机器的 `.venv`：

```bash
cd /opt/atlas-lite
python3 -m venv .venv
.venv/bin/python -m pip install \
  --no-index \
  --find-links ./backend/wheels \
  -r backend/requirements.lock.txt
```

> 如果目标机 glibc / CPU 架构与 wheel 不匹配，pip 会报找不到可用版本；此时需在构建机上
> 用对应 `--arch` / `--glibc` 重新打包，或手动补齐对应平台 wheel 到 `backend/wheels/`。

## 6. 配置

复制配置模板并按实际环境修改：

```bash
cp config.example.yaml config.yaml
```

配置优先级为 `环境变量 > config.yaml > 默认值`，环境变量前缀 `ATLAS_`，嵌套用双下划线，
例如 `ATLAS_DATABASE__URL`。也可以用 `ATLAS_APP_CONFIG` 指定配置文件路径。

### 6.1 数据库

开发默认使用 SQLite（`sqlite:///./data/atlas.db`，相对项目根的 `data/`，首次访问自动建目录）。
生产建议切换为 MySQL 8：

```yaml
database:
  url: "mysql+pymysql://atlas:CHANGE_ME@127.0.0.1:3306/atlas_meta?charset=utf8mb4"
  pool_size: 10
  max_overflow: 20
  pool_recycle: 3600
  pool_pre_ping: true
```

初始化 MySQL 8（示例）：

```sql
CREATE DATABASE atlas_meta CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'atlas'@'localhost' IDENTIFIED BY '强密码';
GRANT ALL PRIVILEGES ON atlas_meta.* TO 'atlas'@'localhost';
FLUSH PRIVILEGES;
```

### 6.2 访问控制配置

平台已移除登录，按请求方来源 IP 绑定角色（`admin` / `meta_mgr` / `meta_reader`）。上线前
在 `config.yaml` 中配置允许的管理员来源 IP：

```yaml
access:
  bootstrap_admin_ips:
    - "127.0.0.1"
    - "10.0.0.18"
```

引导管理员 IP 由后端启动时的 `ensure_bootstrap_admin_ips` 自动绑定为 `admin`（仅当该 IP
尚未绑定时），已存在绑定不会覆盖其角色。其余来源 IP 需由已绑定 `admin` 的来源访问页面
「IP 访问控制」或调用 `POST /api/v1/access/bindings` 绑定角色；未绑定 IP 的请求返回
`403 IP_NOT_BOUND`。
若后端位于反向代理之后，请确保代理/uvicorn 透传真实客户端 IP，否则所有请求都会呈现为代理 IP。

如果希望生产环境关闭 Swagger/ReDoc/OpenAPI 文档，将 `app.docs_enabled` 置为 `false`。

## 7. 数据库迁移

首次部署或升级前先备份数据库（MySQL 示例）：

```bash
mysqldump -h 127.0.0.1 -P 3306 -u root -p \
  --single-transaction --routines --events atlas_meta > atlas_meta_backup.sql
```

执行迁移（`alembic.ini` 位于 `backend/`，迁移脚本读取 `config.yaml` 的数据库配置）：

```bash
cd /opt/atlas-lite/backend
../.venv/bin/alembic upgrade head
```

空数据库会由 Alembic 创建项目表结构。已有其他系统数据库不能假定结构兼容，建议新建独立库；
如果已有本项目表但没有 `alembic_version` 记录，应先备份并人工核对结构后再确定基线版本。

## 8. 启动后端

生产环境不要使用开发脚本中的 `--reload`。手工验证可执行：

```bash
cd /opt/atlas-lite/backend
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8080
```

后端默认从项目根目录读取 `config.yaml`（`app/core/config.py` 按源码位置解析项目根），
所以从 `backend/` 目录启动也能读到 `/opt/atlas-lite/config.yaml`。

建议使用 systemd 管理：

```ini
[Unit]
Description=atlas-lite backend
After=network.target

[Service]
WorkingDirectory=/opt/atlas-lite/backend
Environment=ATLAS_APP_CONFIG=/opt/atlas-lite/config.yaml
ExecStart=/opt/atlas-lite/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8080
Restart=on-failure
User=atlas

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now atlas-lite
sudo systemctl status atlas-lite
```

## 9. 配置 Nginx

前端产物在 `/opt/atlas-lite/frontend/dist`，前端默认请求同源的 `/api/v1`，无需构建时注入
API 地址（若构建时设置了 `VITE_API_BASE_URL`，则以构建值为准）。

```bash
sudo mkdir -p /var/www/atlas-lite
sudo cp -R /opt/atlas-lite/frontend/dist /var/www/atlas-lite/
```

`/etc/nginx/sites-available/atlas-lite.conf`：

```nginx
server {
    listen 8000;
    server_name _;

    root /var/www/atlas-lite/dist;
    index index.html;

    location /api/ {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host:$server_port;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    location /health {
        proxy_pass http://127.0.0.1:8080;
    }

    # 文档路由与 /api 一样代理到后端，避免被下方 SPA 回退接管后返回空白页
    location /docs {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    location /redoc {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    location /openapi.json {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    location / {
        try_files $uri $uri/ /index.html;
    }
}
```

启用并重载：

```bash
sudo ln -s /etc/nginx/sites-available/atlas-lite.conf /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

说明：

- 若 `app.docs_enabled` 置为 `false`，应删除 `/docs`、`/redoc`、`/openapi.json` 三个 location；
- Swagger/ReDoc 页面默认从 CDN 加载静态资源，完全离线环境需把 swagger-ui 静态资源随包提供
  或改用内网镜像，否则页面无法渲染（`/openapi.json` 本身可访问）。

## 10. 部署验证

```bash
curl http://127.0.0.1:8080/health
curl http://<服务器地址>:8000/health

curl -o /dev/null -w "%{http_code}\n" http://<服务器地址>:8000/docs
curl -o /dev/null -w "%{http_code}\n" http://<服务器地址>:8000/openapi.json
```

浏览器访问 `http://<服务器地址>:8000/`，至少验证本机来源 IP 已绑定管理员角色、资产目录、搜索、表详情、标签、血缘、导入导出与 IP 访问控制等核心流程。`/health` 只验证后端进程可响应，数据库连通性应通过业务接口与后端日志确认。

## 11. 升级流程

1. 在联网构建机生成新的离线包并校验 `SHA256SUMS`；
2. 在目标服务器备份数据库与当前应用目录；
3. 停止后端服务；
4. 解压新版本并替换应用文件（保留 `config.yaml` 与 `data/`）；
5. 用新的 `.venv` 安装离线 wheel（见第 5 节）；
6. 执行 `alembic upgrade head`；
7. 启动后端并完成第 10 节验证；
8. 若迁移失败，依据备份与迁移记录回滚，不要直接删除生产表。
