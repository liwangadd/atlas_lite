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

from app.core.config import get_settings

get_settings.cache_clear()

from app.db.session import SessionLocal
from app.main import app
from app.models.access import IpRoleBinding

ADMIN_IP = "10.20.30.1"
MGR_IP = "10.20.30.2"
READER_IP = "10.20.30.3"
UNBOUND_IP = "10.20.30.4"


def _run_migrations() -> None:
    cfg_path = Path(__file__).resolve().parents[1] / "alembic.ini"
    cfg = Config(str(cfg_path))
    command.upgrade(cfg, "head")


_run_migrations()


@pytest.fixture(scope="session")
def _seed_ip_bindings():
    db = SessionLocal()
    try:
        for ip, role in (
            (ADMIN_IP, "admin"),
            (MGR_IP, "meta_mgr"),
            (READER_IP, "meta_reader"),
        ):
            existing = (
                db.query(IpRoleBinding).filter(IpRoleBinding.ip_address == ip).one_or_none()
            )
            if existing is None:
                db.add(IpRoleBinding(ip_address=ip, role=role, remark="pytest"))
        db.commit()
    finally:
        db.close()


@pytest.fixture()
def client(_seed_ip_bindings):
    with TestClient(app, client=(ADMIN_IP, 50000)) as c:
        yield c
