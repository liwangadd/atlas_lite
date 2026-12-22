from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy.exc import IntegrityError

logger = logging.getLogger(__name__)


class AppError(Exception):
    status_code = 400
    code = "APP_ERROR"

    def __init__(
        self,
        detail: str,
        *,
        status_code: Optional[int] = None,
        code: Optional[str] = None,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code


class ValidationError(AppError):
    status_code = 422
    code = "VALIDATION_ERROR"


class NotFoundError(AppError):
    status_code = 404
    code = "NOT_FOUND"


class ConflictError(AppError):
    status_code = 409
    code = "CONFLICT"


class AuthenticationError(AppError):
    status_code = 401
    code = "AUTHENTICATION_ERROR"


class ForbiddenError(AppError):
    status_code = 403
    code = "FORBIDDEN"


# 唯一约束冲突映射：同时登记 MySQL 约束名和 SQLite 的「表.列」token
UNIQUE_CONFLICT_MAP: tuple[tuple[str, str, str], ...] = (
    ("uq_ip_role_binding_ip", "该 IP 已绑定访问角色", "IP_BINDING_EXISTS"),
    ("ip_role_binding.ip_address", "该 IP 已绑定访问角色", "IP_BINDING_EXISTS"),
    ("uq_data_source_name_slot", "数据源名称已存在", "DATA_SOURCE_EXISTS"),
    ("data_source.name", "数据源名称已存在", "DATA_SOURCE_EXISTS"),
    ("uq_database_meta_ds_name_slot", "该数据源下已存在同名数据库", "DATABASE_EXISTS"),
    ("database_meta.data_source_id", "该数据源下已存在同名数据库", "DATABASE_EXISTS"),
    ("uq_table_meta_db_name_slot", "该数据库下已存在同名表", "TABLE_EXISTS"),
    ("table_meta.database_id", "该数据库下已存在同名表", "TABLE_EXISTS"),
    ("uq_column_meta_table_name_slot", "该表下已存在同名字段", "COLUMN_EXISTS"),
    ("column_meta.table_id", "该表下已存在同名字段", "COLUMN_EXISTS"),
    ("uq_classification_name_slot", "分类标签名称已存在", "CLASSIFICATION_EXISTS"),
    ("classification.name", "分类标签名称已存在", "CLASSIFICATION_EXISTS"),
    ("uq_entity_classification_key", "该标签已挂载到当前资产", "TAG_ALREADY_ATTACHED"),
    ("entity_classification.entity_type", "该标签已挂载到当前资产", "TAG_ALREADY_ATTACHED"),
    ("uq_blocked_propagation_key", "已屏蔽该来源的标签传播", "PROPAGATION_ALREADY_BLOCKED"),
    ("blocked_propagation.entity_type", "已屏蔽该来源的标签传播", "PROPAGATION_ALREADY_BLOCKED"),
    ("uq_lineage_process_name_slot", "血缘任务名称已存在", "LINEAGE_PROCESS_EXISTS"),
    ("lineage_process.name", "血缘任务名称已存在", "LINEAGE_PROCESS_EXISTS"),
    ("uq_lineage_edge_key", "该血缘连接已存在", "LINEAGE_EDGE_EXISTS"),
    ("lineage_edge.process_id", "该血缘连接已存在", "LINEAGE_EDGE_EXISTS"),
    ("uq_glossary_category_parent_name_slot", "同级下已存在同名术语分类", "GLOSSARY_CATEGORY_EXISTS"),
    ("glossary_category.parent_key", "同级下已存在同名术语分类", "GLOSSARY_CATEGORY_EXISTS"),
    ("uq_glossary_term_cat_name_slot", "该分类下已存在同名术语", "GLOSSARY_TERM_EXISTS"),
    ("glossary_term.category_id", "该分类下已存在同名术语", "GLOSSARY_TERM_EXISTS"),
    ("uq_entity_term_link_key", "该术语已关联当前资产", "TERM_ALREADY_LINKED"),
    ("entity_term_link.term_id", "该术语已关联当前资产", "TERM_ALREADY_LINKED"),
    ("uq_favorite_asset_client_ip_key", "该资产已在收藏夹中", "FAVORITE_ALREADY_EXISTS"),
    ("favorite_asset.client_ip", "该资产已在收藏夹中", "FAVORITE_ALREADY_EXISTS"),
    ("uq_saved_search_client_ip_name", "已存在同名保存搜索", "SAVED_SEARCH_EXISTS"),
    ("saved_search.client_ip", "已存在同名保存搜索", "SAVED_SEARCH_EXISTS"),
)


def conflict_from_integrity(exc: IntegrityError) -> Optional[ConflictError]:
    orig = getattr(exc, "orig", None)
    orig_args = getattr(orig, "args", ()) or ()
    text = f"{exc} {' '.join(str(arg) for arg in orig_args)}".lower()
    for token, detail, code in UNIQUE_CONFLICT_MAP:
        if token in text:
            return ConflictError(detail, code=code)
    return None


def flush_or_conflict(db, *, fallback_detail: str = "数据冲突，请检查唯一性字段", fallback_code: str = "CONFLICT") -> None:
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        conflict = conflict_from_integrity(exc)
        if conflict is not None:
            raise conflict from exc
        logger.warning("[atlas] unhandled integrity error on flush", exc_info=True)
        raise ConflictError(fallback_detail, code=fallback_code) from exc


def commit_or_conflict(db, *, fallback_detail: str = "数据冲突，请检查唯一性字段", fallback_code: str = "CONFLICT") -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        conflict = conflict_from_integrity(exc)
        if conflict is not None:
            raise conflict from exc
        logger.warning("[atlas] unhandled integrity error", exc_info=True)
        raise ConflictError(fallback_detail, code=fallback_code) from exc
