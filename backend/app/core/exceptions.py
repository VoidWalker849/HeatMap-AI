"""Centralized exception handlers returning consistent JSON error responses."""

import logging
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.common import ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def _status_code_label(status_code: int) -> str:
    """Convert an HTTP status code into an uppercase identifier such as NOT_FOUND."""
    try:
        return HTTPStatus(status_code).name
    except ValueError:
        return f"HTTP_{status_code}"


def _build_error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    path: str,
    details: Any | None = None,
) -> JSONResponse:
    """Serialize a standardized ErrorResponse payload to JSON."""
    payload = ErrorResponse(
        error=ErrorDetail(
            code=code,
            message=message,
            status_code=status_code,
            path=path,
            timestamp=_utc_now(),
            details=details,
        )
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


def register_exception_handlers(app: FastAPI) -> None:
    """Attach global error handlers to the FastAPI application."""

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        details = None if isinstance(exc.detail, str) else exc.detail
        return _build_error_response(
            status_code=exc.status_code,
            code=_status_code_label(exc.status_code),
            message=message,
            path=request.url.path,
            details=details,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        sanitized_errors = [
            {
                "field": ".".join(str(part) for part in err.get("loc", ())),
                "message": err.get("msg", "Invalid value."),
                "type": err.get("type", "value_error"),
            }
            for err in exc.errors()
        ]
        return _build_error_response(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Request validation failed.",
            path=request.url.path,
            details=sanitized_errors,
        )

    @app.exception_handler(OperationalError)
    async def database_unavailable_handler(
        request: Request,
        _exc: OperationalError,
    ) -> JSONResponse:
        logger.error("Database unavailable on %s %s", request.method, request.url.path)
        return _build_error_response(
            status_code=503,
            code="SERVICE_UNAVAILABLE",
            message="The database service is temporarily unavailable.",
            path=request.url.path,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return _build_error_response(
            status_code=500,
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal server error occurred.",
            path=request.url.path,
        )
