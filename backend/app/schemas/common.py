"""Shared Pydantic schemas used across API endpoints."""

from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class HealthResponse(BaseModel):
    """Response schema for the database-independent liveness health check."""

    status: str = Field(examples=["ok"])
    app_name: str = Field(examples=["HeatMap-AI API"])
    version: str = Field(examples=["0.1.0"])
    environment: str = Field(examples=["development"])
    timestamp: datetime = Field(description="Current UTC timestamp in ISO 8601 format.")


class DatabaseHealthResponse(BaseModel):
    """Response schema for database/PostGIS readiness checks (no secrets exposed)."""

    status: str = Field(examples=["ok"])
    database_configured: bool = Field(examples=[True])
    connected: bool = Field(examples=[True])
    postgis_enabled: bool = Field(examples=[True])
    message: str = Field(examples=["Database and PostGIS are ready."])
    timestamp: datetime = Field(description="Current UTC timestamp in ISO 8601 format.")


class PaginatedResponse(BaseModel, Generic[T]):
    """Consistent paginated list response envelope for React/Axios integration."""

    items: list[T]
    total: int = Field(ge=0, description="Total matching records before limit/offset.")
    limit: int = Field(ge=1, description="Maximum items requested per page.")
    offset: int = Field(ge=0, description="Number of matching records skipped.")
    has_more: bool = Field(description="True when additional records exist past this page.")
    meta: dict[str, Any] = Field(
        default_factory=dict,
        description="Endpoint-specific provenance, units, or interpretation metadata.",
    )


class ErrorDetail(BaseModel):
    """Structured error information returned on HTTP and validation failures."""

    code: str = Field(examples=["NOT_FOUND"])
    message: str = Field(examples=["Not Found"])
    status_code: int = Field(examples=[404])
    path: str = Field(examples=["/api/unknown"])
    timestamp: datetime = Field(description="UTC timestamp when the error occurred.")
    details: Any | None = Field(default=None, description="Optional validation or extra details.")


class ErrorResponse(BaseModel):
    """Top-level error wrapper returned consistently by the API."""

    error: ErrorDetail
