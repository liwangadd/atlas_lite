from fastapi import APIRouter

from app.api.v1 import (
    audit,
    auth,
    catalog,
    classification,
    dashboard,
    glossary,
    ingestion,
    lineage,
    search,
    workspace,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(catalog.router)
api_router.include_router(classification.router)
api_router.include_router(lineage.router)
api_router.include_router(glossary.router)
api_router.include_router(search.router)
api_router.include_router(ingestion.router)
api_router.include_router(audit.router)
api_router.include_router(workspace.router)
