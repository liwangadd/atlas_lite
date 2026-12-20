from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppCfg(BaseModel):
    name: str = "Atlas Lite 数据库元数据管理平台"
    env: str = "local"
    api_v1_prefix: str = "/api/v1"
    health_check_path: str = "/health"
    docs_enabled: bool = True
    version: str = "0.1.0"
    max_upload_mb: int = 10
    max_export_rows: int = 5000


class ServerCfg(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8080


class DatabaseCfg(BaseModel):
    url: str = "sqlite:///./data/atlas.db"
    pool_size: int = 10
    max_overflow: int = 20
    pool_recycle: int = 3600
    pool_pre_ping: bool = True


class CorsCfg(BaseModel):
    allow_origins: List[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    allow_methods: List[str] = Field(default_factory=lambda: ["*"])
    allow_headers: List[str] = Field(default_factory=lambda: ["*"])
    allow_credentials: bool = True


class LoggingCfg(BaseModel):
    level: str = "INFO"
    dir: Optional[str] = None
    file_name: str = "app.log"
    max_bytes: int = 10 * 1024 * 1024
    backup_count: int = 5
    format: str = "%(asctime)s %(levelname)-5s [%(name)s] %(message)s"


class SearchIndexCfg(BaseModel):
    enabled: bool = True
    # 磁盘索引文件路径；相对路径按项目根目录解析，留空则落在主库同目录的 search_index.sqlite3
    path: Optional[str] = None
    warmup_on_startup: bool = True
    # 索引与主库水位比对的最小间隔（秒），避免每次搜索都查一次 max(id)
    check_ttl_seconds: int = 5


class SecurityCfg(BaseModel):
    secret_key: str = "CHANGE_ME_IN_PRODUCTION_ATLAS_LITE_SECRET"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 120
    initial_admin_username: str = "admin"
    initial_admin_password: str = "admin123"


def get_project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def resolve_config_path() -> Optional[Path]:
    configured = os.getenv("ATLAS_APP_CONFIG")
    if configured:
        configured_path = Path(configured).expanduser()
        if configured_path.is_absolute():
            return configured_path
        return get_project_root() / configured_path

    root = get_project_root()
    config_path = root / "config.yaml"
    if config_path.is_file():
        return config_path

    example_path = root / "config.example.yaml"
    if example_path.is_file():
        return example_path

    return None


class _YamlConfigSource:
    def __init__(self, _settings_cls: type[BaseSettings]) -> None:
        pass

    def __call__(self) -> Dict[str, Any]:
        path = resolve_config_path()
        if path and path.is_file():
            with path.open("r", encoding="utf-8") as file:
                return yaml.safe_load(file) or {}
        return {}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_",
        env_nested_delimiter="__",
        env_file=None,
        extra="ignore",
        case_sensitive=False,
    )

    app: AppCfg = AppCfg()
    server: ServerCfg = ServerCfg()
    database: DatabaseCfg = DatabaseCfg()
    cors: CorsCfg = CorsCfg()
    logging: LoggingCfg = LoggingCfg()
    security: SecurityCfg = SecurityCfg()
    search_index: SearchIndexCfg = SearchIndexCfg()

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        return (init_settings, env_settings, _YamlConfigSource(settings_cls))


def normalize_db_url(url: str) -> str:
    """将相对 SQLite 路径统一解析到项目根目录，避免从 backend/ 与根目录启动指向不同文件。"""
    if url.startswith("sqlite:///./"):
        rel = url[len("sqlite:///./") :]
        abs_path = (get_project_root() / rel).resolve()
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{abs_path}"
    return url


def resolve_search_index_path() -> Path:
    """磁盘搜索索引文件路径：配置优先，其次放在主库同目录（SQLite 同目录 / MySQL 用 data/）。"""
    configured = settings.search_index.path
    if configured:
        raw = Path(configured).expanduser()
        return raw if raw.is_absolute() else (get_project_root() / raw).resolve()
    db_url = normalize_db_url(settings.database.url)
    if db_url.startswith("sqlite:///"):
        return Path(db_url[len("sqlite:///") :]).resolve().parent / "search_index.sqlite3"
    return (get_project_root() / "data" / "search_index.sqlite3").resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
