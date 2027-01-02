"""Helpers for converting PostGIS ST_AsGeoJSON output into structured GeoJSON objects."""

import json
from typing import Any


def parse_geojson(raw_geojson: str | None) -> dict[str, Any] | None:
    """Parse a PostGIS ST_AsGeoJSON string into a JSON dict, returning None for NULL."""
    if raw_geojson is None:
        return None
    parsed = json.loads(raw_geojson)
    if not isinstance(parsed, dict) or "type" not in parsed or "coordinates" not in parsed:
        raise ValueError("Invalid GeoJSON object returned from PostGIS.")
    return parsed
