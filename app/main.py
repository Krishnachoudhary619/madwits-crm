import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.backup_status import router as backup_status_router
from app.api.health import router as health_router
from app.api.v1.router import api_router
from app.api.v2 import api_v2_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.db.session import wait_for_database

logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.app_env != "test":
        wait_for_database()
        logger.info("Database connection is ready")
    yield


def create_app() -> FastAPI:
    docs_enabled = settings.app_env != "production"
    application = FastAPI(
        title=settings.app_name,
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(backup_status_router)
    application.include_router(api_router, prefix="/api/v1")
    application.include_router(api_v2_router, prefix="/api/v2")
    return application


app = create_app()
