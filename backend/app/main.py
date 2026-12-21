from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.v1.router import api_v1_router
from app.core.config import get_app_metadata, get_settings
from app.core.database import reset_db_state
from app.core.errors import register_exception_handlers


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Validate required runtime configuration (including DATABASE_URL) on app startup (W-03).
    get_settings()
    try:
        yield
    finally:
        reset_db_state()


def create_app() -> FastAPI:
    metadata = get_app_metadata()
    app = FastAPI(
        title=f"{metadata.project_name} API",
        version=metadata.project_version,
        description="FULLSTACK-500 Store Simulator Backend (Architecture v1.2.2)",
        lifespan=_lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=metadata.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    # Expose both GET /health (M0 requirement) and GET /api/v1/health (API_SPECIFICATION.md)
    app.include_router(health_router)
    app.include_router(api_v1_router)

    return app


app = create_app()
