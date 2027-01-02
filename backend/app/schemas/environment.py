"""Pydantic schemas for satellite remote-sensing indicators (LST vs NDVI)."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.city import GeoJSONMultiPolygon
from app.schemas.weather import WEATHER_UNITS, WeatherRecordResponse

SatelliteSensorName = Literal["Landsat-8", "Landsat-9", "MODIS", "Sentinel-2", "other"]
SatelliteProductType = Literal["lst", "ndvi", "combined_lst_ndvi", "other"]
SatelliteRecordType = Literal["observed", "dev_sample"]

SATELLITE_UNITS: dict[str, str] = {
    "lst_c": "°C",
    "lst_min_c": "°C",
    "lst_max_c": "°C",
    "ndvi_mean": "unitless (-1 to 1)",
    "ndvi_min": "unitless (-1 to 1)",
    "ndvi_max": "unitless (-1 to 1)",
    "cloud_cover_pct": "%",
    "spatial_resolution_m": "m",
}

INDICATOR_SEPARATION_NOTE = (
    "Satellite Land Surface Temperature (LST) measures radiometric surface skin temperature "
    "and is distinct from ambient air temperature and derived heat index. "
    "Sentinel-2 MSI provides optical NDVI only and never LST."
)


class SatelliteRecordResponse(BaseModel):
    """Single satellite remote-sensing summary record with sensor and product provenance."""

    id: uuid.UUID
    city_id: uuid.UUID
    city_code: str
    city_name: str
    source_id: uuid.UUID
    source_code: str
    source_name: str
    source_access_status: str
    sensor_name: SatelliteSensorName
    product_name: str
    data_product_type: SatelliteProductType
    record_type: SatelliteRecordType
    acquired_at: datetime = Field(description="UTC satellite overpass acquisition timestamp.")
    footprint: GeoJSONMultiPolygon | None = None
    lst_c: float | None = Field(default=None, description="Mean Land Surface Temperature in °C.")
    lst_min_c: float | None = Field(default=None, description="Minimum LST in °C.")
    lst_max_c: float | None = Field(default=None, description="Maximum LST in °C.")
    ndvi_mean: float | None = Field(default=None, description="Mean NDVI (-1 to 1).")
    ndvi_min: float | None = Field(default=None, description="Minimum NDVI (-1 to 1).")
    ndvi_max: float | None = Field(default=None, description="Maximum NDVI (-1 to 1).")
    cloud_cover_pct: float | None = Field(default=None, description="Scene cloud cover in %.")
    spatial_resolution_m: float | None = Field(default=None, description="Pixel resolution in metres.")
    is_synthetic: bool
    raster_ref: str | None = None
    ingested_at: datetime


class CityLatestEnvironment(BaseModel):
    """Latest environmental summary per city with strict separation of indicators."""

    city_id: uuid.UUID
    city_code: str
    city_name: str
    weather: WeatherRecordResponse | None = Field(
        default=None,
        description="Latest stored atmospheric observation (air temperature, humidity, heat index).",
    )
    lst: SatelliteRecordResponse | None = Field(
        default=None,
        description="Latest stored satellite LST summary (never from Sentinel-2).",
    )
    ndvi: SatelliteRecordResponse | None = Field(
        default=None,
        description="Latest stored satellite NDVI vegetation index summary.",
    )


class LatestEnvironmentResponse(BaseModel):
    """Latest combined view per city keeping atmospheric, LST, and NDVI data separate."""

    data_available: bool
    include_synthetic: bool
    units: dict[str, dict[str, str]] = Field(
        default_factory=lambda: {
            "weather": dict(WEATHER_UNITS),
            "satellite": dict(SATELLITE_UNITS),
        }
    )
    items: list[CityLatestEnvironment]
    message: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)
