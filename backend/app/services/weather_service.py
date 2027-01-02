"""Atmospheric weather query service (current, history, and 7-day external forecasts)."""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from geoalchemy2.functions import ST_AsGeoJSON
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.city import City
from app.models.data_source import DataSource
from app.models.weather_record import WeatherRecord
from app.schemas.city import GeoJSONPoint
from app.schemas.common import PaginatedResponse
from app.schemas.weather import (
    WEATHER_DATA_NOTE,
    WEATHER_UNITS,
    CurrentWeatherResponse,
    ForecastWeatherResponse,
    WeatherRecordResponse,
)
from app.utils.geojson import parse_geojson
from app.utils.pagination import build_paginated_response


def _to_float(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _normalize_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def to_weather_response(row: dict[str, object]) -> WeatherRecordResponse:
    """Map a joined WeatherRecord/City/DataSource SQL row into a response schema."""
    record: WeatherRecord = row["WeatherRecord"]  # type: ignore[assignment]
    location_dict = parse_geojson(row["location_geojson"])  # type: ignore[arg-type]
    return WeatherRecordResponse(
        id=record.id,
        city_id=record.city_id,
        city_code=str(row["city_code"]),
        city_name=str(row["city_name"]),
        source_id=record.source_id,
        source_code=str(row["source_code"]),
        source_name=str(row["source_name"]),
        source_access_status=str(row["source_access_status"]),
        record_type=record.record_type,  # type: ignore[arg-type]
        station_code=record.station_code,
        valid_at=record.valid_at,
        recorded_at=record.recorded_at,
        forecast_issued_at=record.forecast_issued_at,
        location=GeoJSONPoint.model_validate(location_dict) if location_dict else None,
        air_temp_c=_to_float(record.air_temp_c),
        relative_humidity_pct=_to_float(record.relative_humidity_pct),
        heat_index_c=_to_float(record.heat_index_c),
        heat_index_method=record.heat_index_method,
        rainfall_mm=_to_float(record.rainfall_mm),
        wind_speed_ms=_to_float(record.wind_speed_ms),
        wind_direction_deg=_to_float(record.wind_direction_deg),
        is_synthetic=record.is_synthetic,
        ingested_at=record.ingested_at,
    )


def _weather_base_select():
    return (
        select(
            WeatherRecord,
            City.code.label("city_code"),
            City.name.label("city_name"),
            DataSource.code.label("source_code"),
            DataSource.name.label("source_name"),
            DataSource.access_status.label("source_access_status"),
            ST_AsGeoJSON(WeatherRecord.location).label("location_geojson"),
        )
        .join(City, WeatherRecord.city_id == City.id)
        .join(DataSource, WeatherRecord.source_id == DataSource.id)
    )


def _apply_city_filter(stmt, *, city_id: uuid.UUID | None, city_code: str | None):
    if city_id is not None:
        stmt = stmt.where(WeatherRecord.city_id == city_id)
    if city_code is not None:
        stmt = stmt.where(City.code == city_code.strip().lower())
    return stmt


def _apply_synthetic_filter(stmt, *, include_synthetic: bool):
    if not include_synthetic:
        stmt = stmt.where(
            WeatherRecord.is_synthetic.is_(False),
            WeatherRecord.record_type != "dev_sample",
        )
    return stmt


def get_current_weather(
    db: Session,
    *,
    city_id: uuid.UUID | None = None,
    city_code: str | None = None,
    include_synthetic: bool = False,
) -> CurrentWeatherResponse:
    """Return the latest stored observed atmospheric record per city (never LST or forecasts)."""
    allowed_types = ("observed", "dev_sample") if include_synthetic else ("observed",)
    stmt = _weather_base_select().where(WeatherRecord.record_type.in_(allowed_types))
    stmt = _apply_city_filter(stmt, city_id=city_id, city_code=city_code)
    stmt = _apply_synthetic_filter(stmt, include_synthetic=include_synthetic)
    stmt = stmt.distinct(WeatherRecord.city_id).order_by(
        WeatherRecord.city_id.asc(),
        WeatherRecord.valid_at.desc(),
        WeatherRecord.ingested_at.desc(),
    )

    rows = db.execute(stmt).mappings().all()
    items = [to_weather_response(dict(row)) for row in rows]
    items.sort(key=lambda item: item.city_name)

    return CurrentWeatherResponse(
        data_available=bool(items),
        include_synthetic=include_synthetic,
        units=dict(WEATHER_UNITS),
        items=items,
        message=(
            None
            if items
            else "No observed weather records are currently stored for the requested city scope."
        ),
        meta={
            "record_types_queried": list(allowed_types),
            "data_note": WEATHER_DATA_NOTE,
        },
    )


def get_weather_history(
    db: Session,
    *,
    city_id: uuid.UUID | None = None,
    city_code: str | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    record_type: str | None = None,
    source_code: str | None = None,
    include_synthetic: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> PaginatedResponse[WeatherRecordResponse]:
    """Return paginated time-series weather records ordered by valid_at descending."""
    start_utc = _normalize_utc(start_at)
    end_utc = _normalize_utc(end_at)

    stmt = _weather_base_select()
    stmt = _apply_city_filter(stmt, city_id=city_id, city_code=city_code)
    stmt = _apply_synthetic_filter(stmt, include_synthetic=include_synthetic)
    if start_utc is not None:
        stmt = stmt.where(WeatherRecord.valid_at >= start_utc)
    if end_utc is not None:
        stmt = stmt.where(WeatherRecord.valid_at <= end_utc)
    if record_type is not None:
        stmt = stmt.where(WeatherRecord.record_type == record_type)
    if source_code is not None:
        stmt = stmt.where(DataSource.code == source_code.strip().lower())

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = (
        db.execute(
            stmt.order_by(WeatherRecord.valid_at.desc(), WeatherRecord.ingested_at.desc())
            .limit(limit)
            .offset(offset)
        )
        .mappings()
        .all()
    )
    items = [to_weather_response(dict(row)) for row in rows]
    return build_paginated_response(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        meta={
            "include_synthetic": include_synthetic,
            "units": dict(WEATHER_UNITS),
            "data_note": WEATHER_DATA_NOTE,
        },
    )


def get_weather_forecast(
    db: Session,
    *,
    city_id: uuid.UUID | None = None,
    city_code: str | None = None,
    horizon_days: int = 7,
    latest_issue_only: bool = True,
    include_synthetic: bool = False,
    reference_now: datetime | None = None,
) -> ForecastWeatherResponse:
    """Return up to 7 days of stored external_forecast records (separate from ML predictions)."""
    now_utc = _normalize_utc(reference_now) or datetime.now(timezone.utc)
    horizon_end = now_utc + timedelta(days=horizon_days)

    allowed_types = (
        ("external_forecast", "dev_sample")
        if include_synthetic
        else ("external_forecast",)
    )
    stmt = _weather_base_select().where(
        WeatherRecord.record_type.in_(allowed_types),
        WeatherRecord.valid_at >= now_utc,
        WeatherRecord.valid_at <= horizon_end,
    )
    stmt = _apply_city_filter(stmt, city_id=city_id, city_code=city_code)
    stmt = _apply_synthetic_filter(stmt, include_synthetic=include_synthetic)

    if latest_issue_only:
        latest_issue_subq = (
            select(
                WeatherRecord.city_id.label("li_city_id"),
                func.max(WeatherRecord.forecast_issued_at).label("max_issued_at"),
            )
            .where(
                WeatherRecord.record_type == "external_forecast",
                WeatherRecord.is_synthetic.is_(False),
                WeatherRecord.valid_at >= now_utc,
                WeatherRecord.valid_at <= horizon_end,
            )
            .group_by(WeatherRecord.city_id)
            .subquery()
        )
        stmt = stmt.outerjoin(
            latest_issue_subq,
            WeatherRecord.city_id == latest_issue_subq.c.li_city_id,
        )
        if include_synthetic:
            stmt = stmt.where(
                or_(
                    WeatherRecord.record_type == "dev_sample",
                    and_(
                        WeatherRecord.record_type == "external_forecast",
                        WeatherRecord.forecast_issued_at == latest_issue_subq.c.max_issued_at,
                    ),
                )
            )
        else:
            stmt = stmt.where(
                WeatherRecord.forecast_issued_at == latest_issue_subq.c.max_issued_at
            )

    rows = (
        db.execute(stmt.order_by(City.name.asc(), WeatherRecord.valid_at.asc()))
        .mappings()
        .all()
    )
    items = [to_weather_response(dict(row)) for row in rows]
    return ForecastWeatherResponse(
        data_available=bool(items),
        include_synthetic=include_synthetic,
        horizon_days=horizon_days,
        latest_issue_only=latest_issue_only,
        units=dict(WEATHER_UNITS),
        items=items,
        message=(
            None
            if items
            else (
                "No external weather forecast records are currently stored for this window. "
                "External forecast ingestion is scheduled for Milestone 4."
            )
        ),
        meta={
            "window_start": now_utc.isoformat(),
            "window_end": horizon_end.isoformat(),
            "forecast_kind": "external_provider_forecast",
            "note": (
                "Returns external provider forecasts stored in weather_records only. "
                "ML-generated predictions belong to heat_predictions (Milestone 5)."
            ),
        },
    )
