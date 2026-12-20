from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

_TMP_DB_DIR = tempfile.mkdtemp(prefix="atlas-test-")
_TMP_DB_PATH = Path(_TMP_DB_DIR) / "test.db"
os.environ["ATLAS_DATABASE__URL"] = f"sqlite:///{_TMP_DB_PATH}"
os.environ["ATLAS_SECURITY__SECRET_KEY"] = "test-secret-key-for-pytest-atlas-lite-2026-min32"
# 测试里按用例显式 rebuild（启动预热是后台线程，会与用例写入竞争）
os.environ["ATLAS_SEARCH_INDEX__WARMUP_ON_STARTUP"] = "false"

from app.core.config import get_settings

get_settings.cache_clear()

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.user import User


def _run_migrations() -> None:
    cfg_path = Path(__file__).resolve().parents[1] / "alembic.ini"
    cfg = Config(str(cfg_path))
    command.upgrade(cfg, "head")


_run_migrations()


@pytest.fixture(scope="session")
def _seed_users():
    db = SessionLocal()
    try:
        for username, name, pwd, role in (
            ("admin", "管理员", "admin123", "admin"),
            ("steward", "数据管家", "steward123", "steward"),
            ("viewer", "访客", "viewer123", "viewer"),
        ):
            if db.query(User).filter(User.username == username).first() is None:
                db.add(
                    User(
                        username=username,
                        display_name=name,
                        password_hash=hash_password(pwd),
                        role=role,
                        is_active=True,
                    )
                )
        db.commit()
    finally:
        db.close()


@pytest.fixture()
def client(_seed_users):
    with TestClient(app) as c:
        yield c


def auth_headers(client: TestClient, username: str = "admin", password: str = "admin123") -> dict:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
