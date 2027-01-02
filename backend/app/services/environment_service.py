"""Satellite remote-sensing and separated environmental indicator query service."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from geoalchemy2.functions import ST_AsGeoJSON
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.city import City
from app.models.data_source import DataSource
from app.models.satellite_record import SatelliteRecord
from app.models.weather_record import WeatherRecord
from app.schemas.city import GeoJSONMultiPolygon
from app.schemas.common import PaginatedResponse
from app.schemas.environment import (
    INDICATOR_SEPARATION_NOTE,
    SATELLITE_UNITS,
    CityLatestEnvironment,
    LatestEnvironmentResponse,
    SatelliteRecordResponse,
)
from app.schemas.weather import WEATHER_DATA_NOTE, WEATHER_UNITS
from app.services.weather_service import to_weather_response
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


def _to_satellite_response(row: dict[str, object]) -> SatelliteRecordResponse:
    record: SatelliteRecord = row["SatelliteRecord"]  # type: ignore[assignment]
    footprint_dict = parse_geojson(row["footprint_geojson"])  # type: ignore[arg-type]
    return SatelliteRecordResponse(
        id=record.id,
        city_id=record.city_id,
        city_code=str(row["city_code"]),
        city_name=str(row["city_name"]),
        source_id=record.source_id,
        source_code=str(row["source_code"]),
        source_name=str(row["source_name"]),
        source_access_status=str(row["source_access_status"]),
        sensor_name=record.sensor_name,  # type: ignore[arg-type]
        product_name=record.product_name,
        data_product_type=record.data_product_type,  # type: ignore[arg-type]
        record_type=record.record_type,  # type: ignore[arg-type]
        acquired_at=record.acquired_at,
        footprint=GeoJSONMultiPolygon.model_validate(footprint_dict) if footprint_dict else None,
        lst_c=_to_float(record.lst_c),
        lst_min_c=_to_float(record.lst_min_c),
        lst_max_c=_to_float(record.lst_max_c),
        ndvi_mean=_to_float(record.ndvi_mean),
        ndvi_min=_to_float(record.ndvi_min),
        ndvi_max=_to_float(record.ndvi_max),
        cloud_cover_pct=_to_float(record.cloud_cover_pct),
        spatial_resolution_m=_to_float(record.spatial_resolution_m),
        is_synthetic=record.is_synthetic,
        raster_ref=record.raster_ref,
        ingested_at=record.ingested_at,
    )


def _satellite_base_select():
    return (
        select(
            SatelliteRecord,
            City.code.label("city_code"),
            City.name.label("city_name"),
            DataSource.code.label("source_code"),
            DataSource.name.label("source_name"),
            DataSource.access_status.label("source_access_status"),
            ST_AsGeoJSON(SatelliteRecord.footprint).label("footprint_geojson"),
        )
        .join(City, SatelliteRecord.city_id == City.id)
        .join(DataSource, SatelliteRecord.source_id == DataSource.id)
    )


def _apply_sat_synthetic_filter(stmt, *, include_synthetic: bool):
    if not include_synthetic:
        stmt = stmt.where(
            SatelliteRecord.is_synthetic.is_(False),
            SatelliteRecord.record_type != "dev_sample",
        )
    return stmt


def list_satellite_indicators(
    db: Session,
    *,
    city_id: uuid.UUID | None = None,
    city_code: str | None = None,
    product_type: str | None = None,
    sensor_name: str | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    include_synthetic: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> PaginatedResponse[SatelliteRecordResponse]:
    """Return paginated satellite LST/NDVI records with strict sensor/product provenance."""
    start_utc = _normalize_utc(start_at)
    end_utc = _normalize_utc(end_at)

    stmt = _satellite_base_select()
    stmt = _apply_sat_synthetic_filter(stmt, include_synthetic=include_synthetic)
    if city_id is not None:
        stmt = stmt.where(SatelliteRecord.city_id == city_id)
    if city_code is not None:
        stmt = stmt.where(City.code == city_code.strip().lower())
    if product_type is not None:
        stmt = stmt.where(SatelliteRecord.data_product_type == product_type)
    if sensor_name is not None:
        stmt = stmt.where(SatelliteRecord.sensor_name == sensor_name)
    if start_utc is not None:
        stmt = stmt.where(SatelliteRecord.acquired_at >= start_utc)
    if end_utc is not None:
        stmt = stmt.where(SatelliteRecord.acquired_at <= end_utc)

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = (
        db.execute(
            stmt.order_by(SatelliteRecord.acquired_at.desc(), SatelliteRecord.ingested_at.desc())
            .limit(limit)
            .offset(offset)
        )
        .mappings()
        .all()
    )
    items = [_to_satellite_response(dict(row)) for row in rows]
    return build_paginated_response(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        meta={
            "include_synthetic": include_synthetic,
            "units": dict(SATELLITE_UNITS),
            "indicator_note": INDICATOR_SEPARATION_NOTE,
        },
    )


def get_latest_environment(
    db: Session,
    *,
    city_id: uuid.UUID | None = None,
    city_code: str | None = None,
    include_synthetic: bool = False,
) -> LatestEnvironmentResponse:
    """Return separate latest weather, LST, and NDVI summaries per tracked city."""
    city_stmt = select(City).order_by(City.name.asc())
    if city_id is not None:
        city_stmt = city_stmt.where(City.id == city_id)
    if city_code is not None:
        city_stmt = city_stmt.where(City.code == city_code.strip().lower())
    cities = db.execute(city_stmt).scalars().all()

    allowed_weather_types = ("observed", "dev_sample") if include_synthetic else ("observed",)
    items: list[CityLatestEnvironment] = []
    any_data = False

    for city in cities:
        # 1. Latest atmospheric observation
        w_stmt = (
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
            .where(
                WeatherRecord.city_id == city.id,
                WeatherRecord.record_type.in_(allowed_weather_types),
            )
        )
        if not include_synthetic:
            w_stmt = w_stmt.where(
                WeatherRecord.is_synthetic.is_(False),
                WeatherRecord.record_type != "dev_sample",
            )
        w_row = (
            db.execute(
                w_stmt.order_by(WeatherRecord.valid_at.desc(), WeatherRecord.ingested_at.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        weather_item = to_weather_response(dict(w_row)) if w_row is not None else None

        # 2. Latest satellite LST (defense in depth: explicitly exclude Sentinel-2)
        lst_stmt = _satellite_base_select().where(
            SatelliteRecord.city_id == city.id,
            SatelliteRecord.data_product_type.in_(("lst", "combined_lst_ndvi")),
            SatelliteRecord.sensor_name != "Sentinel-2",
            SatelliteRecord.lst_c.is_not(None),
        )
        lst_stmt = _apply_sat_synthetic_filter(lst_stmt, include_synthetic=include_synthetic)
        lst_row = (
            db.execute(
                lst_stmt.order_by(
                    SatelliteRecord.acquired_at.desc(),
                    SatelliteRecord.ingested_at.desc(),
                ).limit(1)
            )
            .mappings()
            .first()
        )
        lst_item = _to_satellite_response(dict(lst_row)) if lst_row is not None else None

        # 3. Latest satellite NDVI
        ndvi_stmt = _satellite_base_select().where(
            SatelliteRecord.city_id == city.id,
            SatelliteRecord.data_product_type.in_(("ndvi", "combined_lst_ndvi")),
            SatelliteRecord.ndvi_mean.is_not(None),
        )
        ndvi_stmt = _apply_sat_synthetic_filter(ndvi_stmt, include_synthetic=include_synthetic)
        ndvi_row = (
            db.execute(
                ndvi_stmt.order_by(
                    SatelliteRecord.acquired_at.desc(),
                    SatelliteRecord.ingested_at.desc(),
                ).limit(1)
            )
            .mappings()
            .first()
        )
        ndvi_item = _to_satellite_response(dict(ndvi_row)) if ndvi_row is not None else None

        if any((weather_item, lst_item, ndvi_item)):
            any_data = True

        items.append(
            CityLatestEnvironment(
                city_id=city.id,
                city_code=city.code,
                city_name=city.name,
                weather=weather_item,
                lst=lst_item,
                ndvi=ndvi_item,
            )
        )

    return LatestEnvironmentResponse(
        data_available=any_data,
        include_synthetic=include_synthetic,
        units={
            "weather": dict(WEATHER_UNITS),
            "satellite": dict(SATELLITE_UNITS),
        },
        items=items,
        message=(
            None
            if any_data
            else "No atmospheric or satellite environmental records are currently stored."
        ),
        meta={
            "indicator_note": INDICATOR_SEPARATION_NOTE,
            "data_note": WEATHER_DATA_NOTE,
        },
    )
