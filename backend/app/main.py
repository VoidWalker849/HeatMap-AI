"""FastAPI application entry point for HeatMap-AI."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.cities import router as cities_router
from app.api.data_sources import router as data_sources_router
from app.api.environment import router as environment_router
from app.api.health import router as health_router
from app.api.weather import router as weather_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Starting %s v%s (environment=%s)",
            app_settings.app_name,
            app_settings.app_version,
            app_settings.environment,
        )
        yield
        logger.info("Shutting down %s", app_settings.app_name)

    app = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        description=(
            "Backend API for HeatMap-AI — urban heat intelligence and climate action "
            "platform for Bhubaneswar and Cuttack, Odisha, India."
        ),
        debug=app_settings.debug,
        lifespan=lifespan,
    )

    # Allow the separately developed React frontend to call this API during development.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    # Ensure endpoints using Depends(get_settings) see custom Settings passed to create_app().
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: app_settings

    # Keep route registration modular; domain routers are mounted under /api.
    app.include_router(health_router, prefix=app_settings.api_prefix)
    app.include_router(cities_router, prefix=app_settings.api_prefix)
    app.include_router(data_sources_router, prefix=app_settings.api_prefix)
    app.include_router(weather_router, prefix=app_settings.api_prefix)
    app.include_router(environment_router, prefix=app_settings.api_prefix)

    return app


app = create_app()
