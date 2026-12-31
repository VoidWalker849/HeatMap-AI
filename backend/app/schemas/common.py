"""Shared Pydantic schemas used across API endpoints."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Response schema for the database-independent liveness health check."""

    status: str = Field(examples=["ok"])
    app_name: str = Field(examples=["HeatMap-AI API"])
    version: str = Field(examples=["0.1.0"])
    environment: str = Field(examples=["development"])
    timestamp: datetime = Field(description="Current UTC timestamp in ISO 8601 format.")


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
