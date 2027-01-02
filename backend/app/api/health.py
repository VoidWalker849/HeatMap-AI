"""Health check endpoints."""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings, get_settings
from app.database.connection import create_db_engine, get_engine
from app.schemas.common import DatabaseHealthResponse, HealthResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service health check",
    description=(
        "Returns basic runtime status information to confirm the API process is running. "
        "This endpoint intentionally does not depend on the database."
    ),
)
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service liveness metadata with a UTC ISO 8601 timestamp."""
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(timezone.utc),
    )


@router.get(
    "/health/db",
    response_model=DatabaseHealthResponse,
    responses={503: {"model": DatabaseHealthResponse}},
    summary="Database and PostGIS readiness check",
    description=(
        "Verifies PostgreSQL connectivity and that the PostGIS extension is enabled. "
        "Never exposes database credentials or connection strings."
    ),
)
def database_health_check(settings: Settings = Depends(get_settings)) -> JSONResponse:
    """Return database/PostGIS readiness without exposing connection details."""
    now_utc = datetime.now(timezone.utc)
    if not settings.database_url:
        payload = DatabaseHealthResponse(
            status="unavailable",
            database_configured=False,
            connected=False,
            postgis_enabled=False,
            message="Database is not configured.",
            timestamp=now_utc,
        )
        return JSONResponse(status_code=503, content=payload.model_dump(mode="json"))

    engine = None
    dispose_after = False
    try:
        if settings.database_url == get_settings().database_url:
            engine = get_engine()
        else:
            engine = create_db_engine(settings.database_url)
            dispose_after = True
        with engine.connect() as conn:
            conn.execute(text("SELECT 1")).scalar_one()
            postgis_installed = bool(
                conn.execute(
                    text("SELECT 1 FROM pg_extension WHERE extname = 'postgis'")
                ).scalar()
            )
    except (SQLAlchemyError, RuntimeError):
        logger.warning("Database readiness check failed.")
        payload = DatabaseHealthResponse(
            status="unavailable",
            database_configured=True,
            connected=False,
            postgis_enabled=False,
            message="Database connection is unavailable.",
            timestamp=now_utc,
        )
        return JSONResponse(status_code=503, content=payload.model_dump(mode="json"))
    finally:
        if dispose_after and engine is not None:
            engine.dispose()

    if not postgis_installed:
        payload = DatabaseHealthResponse(
            status="degraded",
            database_configured=True,
            connected=True,
            postgis_enabled=False,
            message="Database connected, but PostGIS extension is not enabled.",
            timestamp=now_utc,
        )
        return JSONResponse(status_code=503, content=payload.model_dump(mode="json"))

    payload = DatabaseHealthResponse(
        status="ok",
        database_configured=True,
        connected=True,
        postgis_enabled=True,
        message="Database and PostGIS are ready.",
        timestamp=now_utc,
    )
    return JSONResponse(status_code=200, content=payload.model_dump(mode="json"))
