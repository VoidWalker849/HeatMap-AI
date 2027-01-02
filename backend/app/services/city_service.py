"""City metadata query service with PostGIS GeoJSON serialization."""

import uuid

from geoalchemy2.functions import ST_AsGeoJSON
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.city import City
from app.schemas.city import CityListResponse, CityResponse, GeoJSONMultiPolygon, GeoJSONPoint
from app.utils.geojson import parse_geojson


def _to_city_response(
    city: City,
    centroid_geojson: str | None,
    boundary_geojson: str | None,
    has_boundary: bool,
) -> CityResponse:
    centroid_dict = parse_geojson(centroid_geojson)
    if centroid_dict is None:
        raise ValueError(f"City '{city.code}' is missing a valid centroid geometry.")

    boundary_dict = parse_geojson(boundary_geojson)
    return CityResponse(
        id=city.id,
        code=city.code,
        name=city.name,
        state=city.state,
        country=city.country,
        timezone=city.timezone,
        area_sq_km=float(city.area_sq_km) if city.area_sq_km is not None else None,
        population=city.population,
        centroid=GeoJSONPoint.model_validate(centroid_dict),
        boundary=GeoJSONMultiPolygon.model_validate(boundary_dict) if boundary_dict else None,
        has_boundary=has_boundary,
        created_at=city.created_at,
        updated_at=city.updated_at,
    )


def _base_city_select(*, include_boundary: bool):
    boundary_expr = (
        ST_AsGeoJSON(City.boundary).label("boundary_geojson")
        if include_boundary
        else None
    )
    columns = [
        City,
        ST_AsGeoJSON(City.centroid).label("centroid_geojson"),
        City.boundary.is_not(None).label("has_boundary"),
    ]
    if boundary_expr is not None:
        columns.append(boundary_expr)
    return select(*columns)


def list_cities(db: Session, *, include_boundary: bool = True) -> CityListResponse:
    """Return all tracked cities ordered by name for individual or twin-city selection."""
    stmt = _base_city_select(include_boundary=include_boundary).order_by(City.name.asc())
    rows = db.execute(stmt).mappings().all()
    items = [
        _to_city_response(
            city=row["City"],
            centroid_geojson=row["centroid_geojson"],
            boundary_geojson=row.get("boundary_geojson") if include_boundary else None,
            has_boundary=bool(row["has_boundary"]),
        )
        for row in rows
    ]
    return CityListResponse(
        items=items,
        total=len(items),
        meta={
            "srid": 4326,
            "centroid_note": (
                "Seeded centroids are approximate public city-center reference points "
                "until verified municipal boundary polygons are imported."
            ),
            "twin_city_supported": len(items) >= 2,
        },
    )


def get_city_by_id(
    db: Session,
    city_id: uuid.UUID,
    *,
    include_boundary: bool = True,
) -> CityResponse | None:
    """Return a single city by UUID primary key, or None if missing."""
    stmt = _base_city_select(include_boundary=include_boundary).where(City.id == city_id)
    row = db.execute(stmt).mappings().first()
    if row is None:
        return None
    return _to_city_response(
        city=row["City"],
        centroid_geojson=row["centroid_geojson"],
        boundary_geojson=row.get("boundary_geojson") if include_boundary else None,
        has_boundary=bool(row["has_boundary"]),
    )


def get_city_by_code(
    db: Session,
    code: str,
    *,
    include_boundary: bool = True,
) -> CityResponse | None:
    """Return a single city by normalized code (e.g. 'bhubaneswar', 'cuttack')."""
    normalized = code.strip().lower()
    stmt = _base_city_select(include_boundary=include_boundary).where(City.code == normalized)
    row = db.execute(stmt).mappings().first()
    if row is None:
        return None
    return _to_city_response(
        city=row["City"],
        centroid_geojson=row["centroid_geojson"],
        boundary_geojson=row.get("boundary_geojson") if include_boundary else None,
        has_boundary=bool(row["has_boundary"]),
    )
