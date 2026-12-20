"""全量重建磁盘搜索索引（全局搜索的候选集预筛）。

索引是独立 SQLite 文件，不影响主库表结构；服务运行时也可以调用
`POST /api/v1/search/index/rebuild`（仅管理员）做同样的事。

从 backend 目录执行：
  cd backend && PYTHONPATH=. ../.venv/bin/python ../scripts/rebuild_search_index.py
  ../.venv/bin/python ../scripts/rebuild_search_index.py --status   # 只看状态不重建
  ../.venv/bin/python ../scripts/rebuild_search_index.py --status-after
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Optional

from app.core.config import resolve_search_index_path
from app.db.session import SessionLocal
from app.services.search import get_search_index_status, rebuild_search_index


def _status_dict() -> dict:
    db = SessionLocal()
    try:
        return get_search_index_status(db).model_dump()
    finally:
        db.close()


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="重建全局搜索的磁盘倒排索引")
    parser.add_argument("--status", action="store_true", help="只打印当前索引状态，不重建")
    parser.add_argument("--status-after", action="store_true", help="重建完成后打印状态与耗时")
    args = parser.parse_args(argv)

    print(f"索引文件: {resolve_search_index_path()}")
    if args.status:
        print(json.dumps(_status_dict(), ensure_ascii=False, indent=2))
        return 0

    db = SessionLocal()
    try:
        result = rebuild_search_index(db)
    finally:
        db.close()
    print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))
    if args.status_after:
        print(json.dumps(_status_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
