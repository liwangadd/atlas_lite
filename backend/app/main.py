from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.client_ip import normalize_ip
from app.core.config import settings
from app.core.errors import AppError
from app.core.logging_setup import setup_logging
from app.core.request_context import (
    RequestContext,
    reset_request_context,
    set_request_context,
)
from app.db.session import SessionLocal
from app.services.access import ensure_bootstrap_admin_ips

setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_application: FastAPI):
    """服务启动时确保配置的引导管理员 IP 已绑定，避免全新库无可用管理入口。"""
    with SessionLocal() as db:
        ensure_bootstrap_admin_ips(db)
    yield


def create_app() -> FastAPI:
    docs_url = "/docs" if settings.app.docs_enabled else None
    redoc_url = "/redoc" if settings.app.docs_enabled else None
    openapi_url = "/openapi.json" if settings.app.docs_enabled else None

    application = FastAPI(
        title=settings.app.name,
        version=settings.app.version,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors.allow_origins,
        allow_credentials=settings.cors.allow_credentials,
        allow_methods=settings.cors.allow_methods,
        allow_headers=settings.cors.allow_headers,
    )

    @application.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        client_ip = normalize_ip(request.client.host if request.client else None)
        token = set_request_context(
            RequestContext(
                actor_ip=client_ip,
                request_method=request.method,
                request_path=request.url.path,
            )
        )
        try:
            return await call_next(request)
        finally:
            reset_request_context(token)

    @application.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "code": exc.code},
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError):
        messages = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err.get("loc", []) if p != "body")
            msg = err.get("msg", "参数错误")
            messages.append(f"{loc}: {msg}" if loc else msg)
        return JSONResponse(
            status_code=422,
            content={"detail": "；".join(messages) or "请求参数校验失败", "code": "VALIDATION_ERROR"},
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled server error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "服务器内部错误", "code": "INTERNAL_SERVER_ERROR"},
        )

    @application.get(settings.app.health_check_path)
    def health_check():
        return {"status": "ok", "app": settings.app.name, "version": settings.app.version}

    application.include_router(api_router, prefix=settings.app.api_v1_prefix)
    return application


app = create_app()
