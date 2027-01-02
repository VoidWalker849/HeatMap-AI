"""Pydantic schemas for city metadata and RFC 7946 GeoJSON geometries."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class GeoJSONPoint(BaseModel):
    """RFC 7946 GeoJSON Point in EPSG:4326 [longitude, latitude] order."""

    type: Literal["Point"] = "Point"
    coordinates: list[float] = Field(
        min_length=2,
        max_length=2,
        examples=[[85.8245, 20.2961]],
    )


class GeoJSONMultiPolygon(BaseModel):
    """RFC 7946 GeoJSON MultiPolygon in EPSG:4326 coordinates."""

    type: Literal["MultiPolygon"] = "MultiPolygon"
    coordinates: list[Any]


class CityResponse(BaseModel):
    """City metadata returned to the frontend and MapLibre GL JS layers."""

    id: uuid.UUID
    code: str = Field(examples=["bhubaneswar"])
    name: str = Field(examples=["Bhubaneswar"])
    state: str = Field(examples=["Odisha"])
    country: str = Field(examples=["India"])
    timezone: str = Field(examples=["Asia/Kolkata"])
    area_sq_km: float | None = Field(default=None)
    population: int | None = Field(default=None)
    centroid: GeoJSONPoint
    boundary: GeoJSONMultiPolygon | None = Field(
        default=None,
        description="Verified municipal MultiPolygon boundary, or null until verified data is loaded.",
    )
    has_boundary: bool = Field(
        description="Indicates whether a verified municipal boundary polygon is stored.",
    )
    created_at: datetime
    updated_at: datetime


class CityListResponse(BaseModel):
    """List wrapper for tracked cities (individual and twin-city selection)."""

    items: list[CityResponse]
    total: int = Field(ge=0)
    meta: dict[str, Any] = Field(default_factory=dict)
