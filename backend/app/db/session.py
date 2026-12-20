from __future__ import annotations

from collections.abc import Generator
from typing import Optional

from sqlalchemy import Select, create_engine, event
from sqlalchemy.orm import (
    DeclarativeBase,
    ORMExecuteState,
    Session,
    sessionmaker,
    with_loader_criteria,
)

from app.core.config import normalize_db_url, settings


class Base(DeclarativeBase):
    pass


INCLUDE_DELETED_OPTION = "include_deleted"


def include_deleted(stmt: Select) -> Select:
    """声明该查询包含已软删除记录（唯一合法绕过方式）。"""
    return stmt.execution_options(**{INCLUDE_DELETED_OPTION: True})


_soft_delete_model_cache: Optional[tuple[type, ...]] = None


def _soft_delete_models() -> tuple[type, ...]:
    global _soft_delete_model_cache
    if _soft_delete_model_cache is None:
        _soft_delete_model_cache = tuple(
            mapper.class_
            for mapper in Base.registry.mappers
            if hasattr(mapper.class_, "is_deleted")
        )
    return _soft_delete_model_cache


@event.listens_for(Session, "do_orm_execute")
def _apply_soft_delete_filter(state: ORMExecuteState) -> None:
    if not state.is_select or not state.is_orm_statement:
        return
    if state.execution_options.get(INCLUDE_DELETED_OPTION):
        return
    stmt = state.statement
    for model in _soft_delete_models():
        stmt = stmt.options(
            with_loader_criteria(model, model.is_deleted.is_(False), include_aliases=True)
        )
    state.statement = stmt


def _engine_options(url: str) -> dict:
    db_cfg = settings.database
    options: dict = {"pool_pre_ping": db_cfg.pool_pre_ping}
    if url.startswith("sqlite"):
        options["connect_args"] = {"check_same_thread": False}
    else:
        options.update(
            {
                "pool_size": db_cfg.pool_size,
                "max_overflow": db_cfg.max_overflow,
                "pool_recycle": db_cfg.pool_recycle,
            }
        )
    return options


RESOLVED_DB_URL = normalize_db_url(settings.database.url)
engine = create_engine(RESOLVED_DB_URL, **_engine_options(RESOLVED_DB_URL))
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
