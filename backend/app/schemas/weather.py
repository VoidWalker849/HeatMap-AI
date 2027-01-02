"""Pydantic schemas for atmospheric weather observations and external forecasts."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.city import GeoJSONPoint

WeatherRecordType = Literal["observed", "external_forecast", "dev_sample"]

WEATHER_UNITS: dict[str, str] = {
    "air_temp_c": "°C",
    "relative_humidity_pct": "%",
    "heat_index_c": "°C",
    "rainfall_mm": "mm",
    "wind_speed_ms": "m/s",
    "wind_direction_deg": "deg",
}

WEATHER_DATA_NOTE = (
    "Stored atmospheric records reflect their valid_at/recorded_at timestamps "
    "and are not guaranteed to be live sensor streams. Air temperature and heat index "
    "are distinct from satellite Land Surface Temperature (LST)."
)


class WeatherRecordResponse(BaseModel):
    """Single atmospheric weather record with explicit timestamps and source attribution."""

    id: uuid.UUID
    city_id: uuid.UUID
    city_code: str
    city_name: str
    source_id: uuid.UUID
    source_code: str
    source_name: str
    source_access_status: str
    record_type: WeatherRecordType
    station_code: str | None = None
    valid_at: datetime = Field(description="UTC timestamp for which these weather values apply.")
    recorded_at: datetime | None = Field(
        default=None,
        description="UTC timestamp when the observation was measured or published.",
    )
    forecast_issued_at: datetime | None = Field(
        default=None,
        description="UTC timestamp when an external forecast run was generated.",
    )
    location: GeoJSONPoint | None = None
    air_temp_c: float | None = Field(default=None, description="Ambient air temperature (~2 m) in °C.")
    relative_humidity_pct: float | None = Field(default=None, description="Relative humidity in %.")
    heat_index_c: float | None = Field(
        default=None,
        description="Derived feels-like heat index in °C (distinct from air temp and satellite LST).",
    )
    heat_index_method: str | None = Field(
        default=None,
        description="Formula/provider method used to calculate heat_index_c.",
    )
    rainfall_mm: float | None = Field(default=None, description="Rainfall accumulation in mm.")
    wind_speed_ms: float | None = Field(default=None, description="Wind speed in m/s.")
    wind_direction_deg: float | None = Field(default=None, description="Wind direction in degrees (0-359).")
    is_synthetic: bool
    ingested_at: datetime


class CurrentWeatherResponse(BaseModel):
    """Latest stored observed atmospheric record per city (never satellite LST)."""

    data_available: bool
    include_synthetic: bool
    units: dict[str, str] = Field(default_factory=lambda: dict(WEATHER_UNITS))
    items: list[WeatherRecordResponse]
    message: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class ForecastWeatherResponse(BaseModel):
    """Next 7 days of external weather forecast records (distinct from ML heat_predictions)."""

    data_available: bool
    include_synthetic: bool
    horizon_days: int = Field(ge=1, le=7)
    latest_issue_only: bool
    units: dict[str, str] = Field(default_factory=lambda: dict(WEATHER_UNITS))
    items: list[WeatherRecordResponse]
    message: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)
