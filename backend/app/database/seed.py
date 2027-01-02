r"""Idempotent reference-metadata seeder for HeatMap-AI.

Seeds ONLY:
  1. City reference rows (`bhubaneswar`, `cuttack`) with boundary = NULL.
  2. Data source registry rows with honest access_status values.

NEVER inserts synthetic weather, satellite, model, or prediction measurements.

Centroid coordinate source & accuracy:
  - Bhubaneswar: (lon=85.8245, lat=20.2961) — approximate public city-center reference
    point (~±0.5–2 km), NOT a survey-grade municipal polygon centroid.
  - Cuttack: (lon=85.8830, lat=20.4625) — approximate public city-center reference
    point (~±0.5–2 km), NOT a survey-grade municipal polygon centroid.
  Replace with verified polygon centroids once official/OSM municipal boundaries are loaded.

Usage (from backend/):
  .\.venv\Scripts\python.exe -m app.database.seed --target test
  .\.venv\Scripts\python.exe -m app.database.seed --target primary
"""

import argparse
from typing import Any

from geoalchemy2.elements import WKTElement
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.connection import create_db_engine, get_current_database
from app.models.city import City
from app.models.data_source import DataSource

REFERENCE_CITIES: list[dict[str, Any]] = [
    {
        "code": "bhubaneswar",
        "name": "Bhubaneswar",
        "state": "Odisha",
        "country": "India",
        "timezone": "Asia/Kolkata",
        # Approximate city-center reference coordinate (lon, lat); boundary stays NULL.
        "centroid_wkt": "POINT(85.8245 20.2961)",
    },
    {
        "code": "cuttack",
        "name": "Cuttack",
        "state": "Odisha",
        "country": "India",
        "timezone": "Asia/Kolkata",
        # Approximate city-center reference coordinate (lon, lat); boundary stays NULL.
        "centroid_wkt": "POINT(85.8830 20.4625)",
    },
]

REFERENCE_DATA_SOURCES: list[dict[str, Any]] = [
    {
        "code": "nasa_power",
        "name": "NASA POWER API",
        "source_category": "weather",
        "provider": "NASA Langley Research Center",
        "access_status": "pending_access",
        "license_info": "Public domain / NASA open data policy (verify at ingestion)",
        "url": "https://power.larc.nasa.gov/",
        "notes": (
            "Candidate historical/near-real-time atmospheric source (air temp, humidity, "
            "rainfall, wind). Has latency; NOT a live 7-day forecast API. "
            "Not yet integrated in this backend."
        ),
        "is_active": True,
    },
    {
        "code": "imd",
        "name": "India Meteorological Department (IMD)",
        "source_category": "weather",
        "provider": "India Meteorological Department",
        "access_status": "pending_access",
        "license_info": "Subject to official IMD data access terms",
        "url": "https://mausam.imd.gov.in/",
        "notes": (
            "Official Indian meteorological provider. Programmatic access and credentials "
            "are not verified or configured in this repository."
        ),
        "is_active": True,
    },
    {
        "code": "landsat_8_9",
        "name": "Landsat-8 / Landsat-9 (OLI & TIRS)",
        "source_category": "satellite",
        "provider": "USGS / NASA",
        "access_status": "pending_access",
        "license_info": "Public domain (verify product terms via USGS/GEE)",
        "url": "https://www.usgs.gov/landsat-missions",
        "notes": (
            "Thermal infrared (TIRS) supports Land Surface Temperature (LST, ~100 m native "
            "resampled to 30 m in Level-2); optical (OLI) supports NDVI (30 m). "
            "Cloud-affected; ~16-day revisit per satellite. Not yet integrated."
        ),
        "is_active": True,
    },
    {
        "code": "modis",
        "name": "MODIS (Terra / Aqua)",
        "source_category": "satellite",
        "provider": "NASA EOSDIS",
        "access_status": "pending_access",
        "license_info": "NASA Earthdata open data policy",
        "url": "https://modis.gsfc.nasa.gov/",
        "notes": (
            "Supports LST (~1 km thermal products) and NDVI (~250 m-1 km vegetation products). "
            "Store LST and NDVI products separately due to different resolutions. Not yet integrated."
        ),
        "is_active": True,
    },
    {
        "code": "sentinel_2",
        "name": "Sentinel-2 MSI",
        "source_category": "satellite",
        "provider": "ESA / Copernicus Programme",
        "access_status": "pending_access",
        "license_info": "Copernicus Sentinel open data terms",
        "url": "https://dataspace.copernicus.eu/",
        "notes": (
            "Optical/VNIR/SWIR sensor for NDVI (10 m) ONLY. "
            "Does NOT carry a thermal infrared band and CANNOT provide Land Surface Temperature (LST)."
        ),
        "is_active": True,
    },
    {
        "code": "osm",
        "name": "OpenStreetMap",
        "source_category": "geospatial",
        "provider": "OpenStreetMap contributors",
        "access_status": "pending_access",
        "license_info": "ODbL (attribution required)",
        "url": "https://www.openstreetmap.org/",
        "notes": (
            "Candidate source for future city boundary polygons, cooling centres, and green zones. "
            "No boundary GeoJSON has been verified or imported yet."
        ),
        "is_active": True,
    },
    {
        "code": "dev_sample",
        "name": "Development Sample Dataset",
        "source_category": "synthetic",
        "provider": "HeatMap-AI internal development",
        "access_status": "dev_only",
        "license_info": "Internal testing only",
        "url": None,
        "notes": (
            "Registry entry for explicitly labelled synthetic development/test fixtures only. "
            "Never represents real environmental observations and is excluded from public API responses."
        ),
        "is_active": True,
    },
]


def seed_reference_data(session: Session) -> dict[str, int]:
    """Idempotently upsert city reference metadata and data_sources registry rows."""
    cities_inserted = 0
    cities_updated = 0
    sources_inserted = 0
    sources_updated = 0

    for city_data in REFERENCE_CITIES:
        existing = session.execute(
            select(City).where(City.code == city_data["code"])
        ).scalar_one_or_none()
        centroid = WKTElement(city_data["centroid_wkt"], srid=4326)
        if existing is None:
            session.add(
                City(
                    code=city_data["code"],
                    name=city_data["name"],
                    state=city_data["state"],
                    country=city_data["country"],
                    timezone=city_data["timezone"],
                    centroid=centroid,
                    # Intentionally NULL until verified municipal boundary polygons exist.
                    boundary=None,
                )
            )
            cities_inserted += 1
        else:
            existing.name = city_data["name"]
            existing.state = city_data["state"]
            existing.country = city_data["country"]
            existing.timezone = city_data["timezone"]
            # Preserve existing verified boundary if loaded later; only refresh centroid
            # while boundary is still absent.
            if existing.boundary is None:
                existing.centroid = centroid
            cities_updated += 1

    for src_data in REFERENCE_DATA_SOURCES:
        existing_src = session.execute(
            select(DataSource).where(DataSource.code == src_data["code"])
        ).scalar_one_or_none()
        if existing_src is None:
            session.add(DataSource(**src_data))
            sources_inserted += 1
        else:
            existing_src.name = src_data["name"]
            existing_src.source_category = src_data["source_category"]
            existing_src.provider = src_data["provider"]
            existing_src.access_status = src_data["access_status"]
            existing_src.license_info = src_data["license_info"]
            existing_src.url = src_data["url"]
            existing_src.notes = src_data["notes"]
            existing_src.is_active = src_data["is_active"]
            sources_updated += 1

    session.flush()
    return {
        "cities_inserted": cities_inserted,
        "cities_updated": cities_updated,
        "sources_inserted": sources_inserted,
        "sources_updated": sources_updated,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed idempotent HeatMap-AI reference metadata (cities & data_sources only)."
    )
    parser.add_argument(
        "--target",
        choices=("test", "primary"),
        required=True,
        help="Target database: 'test' (heatmap_ai_test) or 'primary' (heatmap_ai).",
    )
    args = parser.parse_args()

    settings = get_settings()
    if args.target == "test":
        db_url = settings.test_database_url
        expected_db = "heatmap_ai_test"
    else:
        db_url = settings.database_url
        expected_db = "heatmap_ai"

    if not db_url:
        raise RuntimeError(f"Database URL for target '{args.target}' is not configured in .env.")

    engine = create_db_engine(db_url)
    try:
        actual_db = get_current_database(engine)
        if actual_db != expected_db:
            raise RuntimeError(
                f"SAFETY ABORT: Expected database '{expected_db}' but connected to '{actual_db}'."
            )
        with Session(bind=engine) as session:
            summary = seed_reference_data(session)
            session.commit()
        print(f"Seeded reference metadata on '{actual_db}': {summary}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
