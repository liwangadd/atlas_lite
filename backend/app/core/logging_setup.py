from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.core.config import get_project_root, settings


def setup_logging() -> None:
    cfg = settings.logging
    level = getattr(logging, cfg.level.upper(), logging.INFO)
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if cfg.dir:
        log_dir = Path(cfg.dir)
        if not log_dir.is_absolute():
            log_dir = get_project_root() / log_dir
        log_dir.mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(
                log_dir / cfg.file_name,
                maxBytes=cfg.max_bytes,
                backupCount=cfg.backup_count,
                encoding="utf-8",
            )
        )
    logging.basicConfig(level=level, format=cfg.format, handlers=handlers, force=True)
