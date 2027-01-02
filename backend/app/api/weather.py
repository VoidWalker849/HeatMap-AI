"""Atmospheric weather observation and external forecast endpoints."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.connection import get_db
from app.schemas.common import PaginatedResponse
from app.schemas.weather import (
    CurrentWeatherResponse,
    ForecastWeatherResponse,
    WeatherRecordResponse,
    WeatherRecordType,
)
from app.services import enforce_synthetic_access, weather_service
from app.utils.pagination import DEFAULT_LIMIT, MAX_LIMIT

router = APIRouter(prefix="/weather", tags=["Weather"])


@router.get(
    "/current",
    response_model=CurrentWeatherResponse,
    summary="Latest stored atmospheric observation per city",
    description=(
        "Returns the latest stored observed atmospheric reading per city "
        "(air temperature, humidity, heat index, rainfall, wind). "
        "Does NOT claim readings are live sensor streams and excludes satellite LST."
    ),
)
def get_current_weather(
    city_id: uuid.UUID | None = Query(default=None),
    city_code: str | None = Query(default=None, examples=["bhubaneswar"]),
    include_synthetic: bool = Query(
        default=False,
        description="Opt-in for synthetic dev_sample rows (allowed only in development).",
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CurrentWeatherResponse:
    enforce_synthetic_access(include_synthetic=include_synthetic, settings=settings)
    return weather_service.get_current_weather(
        db,
        city_id=city_id,
        city_code=city_code,
        include_synthetic=include_synthetic,
    )


@router.get(
    "/history",
    response_model=PaginatedResponse[WeatherRecordResponse],
    summary="Historical atmospheric weather time series",
    description="Returns paginated stored weather records ordered by valid_at descending.",
)
def get_weather_history(
    city_id: uuid.UUID | None = Query(default=None),
    city_code: str | None = Query(default=None, examples=["cuttack"]),
    start_at: datetime | None = Query(default=None, description="Inclusive ISO 8601 start time."),
    end_at: datetime | None = Query(default=None, description="Inclusive ISO 8601 end time."),
    record_type: WeatherRecordType | None = Query(default=None),
    source_code: str | None = Query(default=None),
    include_synthetic: bool = Query(
        default=False,
        description="Opt-in for synthetic dev_sample rows (allowed only in development).",
    ),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PaginatedResponse[WeatherRecordResponse]:
    enforce_synthetic_access(
        include_synthetic=include_synthetic,
        settings=settings,
        record_type=record_type,
    )
    if start_at is not None and end_at is not None and start_at > end_at:
        raise HTTPException(
            status_code=422,
            detail="start_at must be earlier than or equal to end_at.",
        )
    return weather_service.get_weather_history(
        db,
        city_id=city_id,
        city_code=city_code,
        start_at=start_at,
        end_at=end_at,
        record_type=record_type,
        source_code=source_code,
        include_synthetic=include_synthetic,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/forecast",
    response_model=ForecastWeatherResponse,
    summary="7-day external weather forecast",
    description=(
        "Returns stored external_forecast records for the next 1–7 days. "
        "External provider forecasts are kept separate from ML-generated heat_predictions."
    ),
)
def get_weather_forecast(
    city_id: uuid.UUID | None = Query(default=None),
    city_code: str | None = Query(default=None, examples=["bhubaneswar"]),
    horizon_days: int = Query(default=7, ge=1, le=7),
    latest_issue_only: bool = Query(
        default=True,
        description="When true, returns only the most recently issued forecast run per city.",
    ),
    include_synthetic: bool = Query(
        default=False,
        description="Opt-in for synthetic dev_sample rows (allowed only in development).",
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ForecastWeatherResponse:
    enforce_synthetic_access(include_synthetic=include_synthetic, settings=settings)
    return weather_service.get_weather_forecast(
        db,
        city_id=city_id,
        city_code=city_code,
        horizon_days=horizon_days,
        latest_issue_only=latest_issue_only,
        include_synthetic=include_synthetic,
    )
