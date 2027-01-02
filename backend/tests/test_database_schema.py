"""Unit metadata tests and rollback-safe PostgreSQL/PostGIS constraint tests."""

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import CheckConstraint, UniqueConstraint, inspect, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateIndex, CreateTable

import app.models  # noqa: F401 — registers all 6 models on Base.metadata
from app.core.config import Settings, get_settings
from app.database.base import Base
from app.database.connection import (
    create_db_engine,
    get_current_database,
    get_postgis_full_version,
)
from app.models import (
    City,
    DataSource,
    HeatPrediction,
    ModelVersion,
    SatelliteRecord,
    WeatherRecord,
)

EXPECTED_TABLES = {
    "cities",
    "data_sources",
    "model_versions",
    "weather_records",
    "satellite_records",
    "heat_predictions",
}

MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "0001_enable_postgis_and_core_tables.py"
)


# ---------------------------------------------------------------------------
# Offline metadata & DDL compilation tests (always run; no database required)
# ---------------------------------------------------------------------------


def test_metadata_contains_exact_six_core_tables() -> None:
    assert set(Base.metadata.tables.keys()) == EXPECTED_TABLES


def test_all_primary_keys_are_uuid() -> None:
    for table_name, table in Base.metadata.tables.items():
        pk_cols = list(table.primary_key.columns)
        assert len(pk_cols) == 1, f"{table_name} should have a single-column PK"
        assert isinstance(pk_cols[0].type, postgresql.UUID), f"{table_name}.id must be UUID"


def test_settings_keeps_database_url_optional_for_health_endpoint() -> None:
    settings = Settings(_env_file=None)
    assert settings.database_url is None
    assert settings.test_database_url is None


def test_weather_unique_constraint_uses_nulls_not_distinct() -> None:
    weather_table = Base.metadata.tables["weather_records"]
    unique_constraints = [
        c for c in weather_table.constraints if isinstance(c, UniqueConstraint)
    ]
    identity = next(c for c in unique_constraints if c.name == "uq_weather_records_identity")
    assert identity.dialect_options["postgresql"]["nulls_not_distinct"] is True

    ddl = str(CreateTable(weather_table).compile(dialect=postgresql.dialect()))
    assert "UNIQUE NULLS NOT DISTINCT" in ddl


def test_satellite_sentinel2_and_product_constraints_present_in_ddl() -> None:
    sat_table = Base.metadata.tables["satellite_records"]
    check_names = {c.name for c in sat_table.constraints if isinstance(c, CheckConstraint)}
    assert "ck_satellite_records_sentinel2_no_lst" in check_names
    assert "ck_satellite_records_product_values" in check_names
    assert "ck_satellite_records_synthetic_alignment" in check_names

    ddl = str(CreateTable(sat_table).compile(dialect=postgresql.dialect()))
    assert "Sentinel-2" in ddl
    assert "combined_lst_ndvi" in ddl


def test_prediction_lineage_ddl_uses_case_guards_and_snapshot_uri() -> None:
    pred_table = Base.metadata.tables["heat_predictions"]
    ddl = str(CreateTable(pred_table).compile(dialect=postgresql.dialect()))
    assert "CASE" in ddl
    assert "jsonb_typeof" in ddl
    assert "jsonb_array_length" in ddl
    assert "snapshot_id" in ddl
    assert "snapshot_uri" in ddl
    assert "snapshot_sha256" in ddl
    assert "ck_heat_predictions_lineage_synthetic_flag" in ddl
    assert "ck_heat_predictions_synthetic_alignment" in ddl


def test_migration_0001_lineage_sql_matches_orm_model() -> None:
    spec = importlib.util.spec_from_file_location("migration_0001", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    migration_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration_module)

    from app.models.heat_prediction import LINEAGE_REPRODUCIBLE_SQL

    assert migration_module.LINEAGE_REPRODUCIBLE_SQL == LINEAGE_REPRODUCIBLE_SQL


def test_expected_gist_spatial_indexes_compile() -> None:
    dialect = postgresql.dialect()
    expected_gist = {
        ("cities", "idx_cities_boundary_gist"),
        ("cities", "idx_cities_centroid_gist"),
        ("weather_records", "idx_weather_location_gist"),
        ("satellite_records", "idx_satellite_footprint_gist"),
        ("heat_predictions", "idx_predictions_area_gist"),
    }
    found: set[tuple[str, str]] = set()
    for table_name, table in Base.metadata.tables.items():
        for idx in table.indexes:
            compiled = str(CreateIndex(idx).compile(dialect=dialect))
            if "USING gist" in compiled:
                found.add((table_name, str(idx.name)))
    assert found == expected_gist


# ---------------------------------------------------------------------------
# Live PostgreSQL/PostGIS constraint tests (run ONLY on heatmap_ai_test)
# ---------------------------------------------------------------------------


def _get_verified_test_engine() -> Any:
    test_url = get_settings().test_database_url
    if not test_url:
        pytest.skip("TEST_DATABASE_URL is not configured in backend/.env.")

    engine = create_db_engine(test_url)
    current_db = get_current_database(engine)
    if current_db != "heatmap_ai_test":
        engine.dispose()
        pytest.fail(
            f"SAFETY ABORT: TEST_DATABASE_URL connected to '{current_db}', "
            "expected 'heatmap_ai_test'."
        )
    return engine


@pytest.fixture()
def db_session() -> Any:
    """Provide a rollback-only SQLAlchemy session bound strictly to heatmap_ai_test."""
    engine = _get_verified_test_engine()
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
        engine.dispose()


def _seed_core_refs(session: Session) -> tuple[City, DataSource, DataSource, ModelVersion]:
    city = City(
        code=f"test_bbsr_{uuid.uuid4().hex[:8]}",
        name="Bhubaneswar",
        centroid="SRID=4326;POINT(85.8245 20.2961)",
    )
    weather_src = DataSource(
        code=f"weather_src_{uuid.uuid4().hex[:8]}",
        name="Test Weather Source",
        source_category="weather",
        provider="Test",
        access_status="dev_only",
    )
    sat_src = DataSource(
        code=f"sat_src_{uuid.uuid4().hex[:8]}",
        name="Test Satellite Source",
        source_category="satellite",
        provider="Test",
        access_status="dev_only",
    )
    model = ModelVersion(
        name="rf_heat_risk",
        version=f"v0-test-{uuid.uuid4().hex[:8]}",
        task_type="classification",
        algorithm="random_forest",
        target_variable="risk_level",
        horizon_days=7,
    )
    session.add_all([city, weather_src, sat_src, model])
    session.flush()
    return city, weather_src, sat_src, model


def _assert_rejected(session: Session, obj: object, expected_constraint_fragment: str) -> None:
    savepoint = session.begin_nested()
    try:
        session.add(obj)
        with pytest.raises(IntegrityError) as exc_info:
            session.flush()
        error_text = str(exc_info.value.orig)
        assert expected_constraint_fragment in error_text, (
            f"Expected constraint '{expected_constraint_fragment}' in error: {error_text}"
        )
    finally:
        savepoint.rollback()


def test_live_postgis_and_tables_exist(db_session: Session) -> None:
    engine = db_session.get_bind().engine
    postgis_version = get_postgis_full_version(engine)
    assert postgis_version is not None
    assert "POSTGIS=" in postgis_version

    existing_tables = set(inspect(db_session.get_bind()).get_table_names())
    assert EXPECTED_TABLES.issubset(existing_tables)


def test_live_weather_constraints_and_nulls_not_distinct(db_session: Session) -> None:
    city, weather_src, _, _ = _seed_core_refs(db_session)
    now = datetime.now(timezone.utc)

    # Valid observed row with NULL station_code and NULL forecast_issued_at
    obs = WeatherRecord(
        city_id=city.id,
        source_id=weather_src.id,
        record_type="observed",
        valid_at=now,
        air_temp_c=Decimal("36.50"),
        is_synthetic=False,
    )
    db_session.add(obs)
    db_session.flush()

    # Duplicate observed row with NULL station_code & forecast_issued_at must be rejected
    _assert_rejected(
        db_session,
        WeatherRecord(
            city_id=city.id,
            source_id=weather_src.id,
            record_type="observed",
            valid_at=now,
            air_temp_c=Decimal("37.00"),
            is_synthetic=False,
        ),
        "uq_weather_records_identity",
    )

    # Invalid synthetic combinations
    _assert_rejected(
        db_session,
        WeatherRecord(
            city_id=city.id,
            source_id=weather_src.id,
            record_type="observed",
            valid_at=now + timedelta(hours=1),
            is_synthetic=True,
        ),
        "ck_weather_records_synthetic_alignment",
    )
    _assert_rejected(
        db_session,
        WeatherRecord(
            city_id=city.id,
            source_id=weather_src.id,
            record_type="external_forecast",
            valid_at=now + timedelta(hours=2),
            forecast_issued_at=now,
            is_synthetic=True,
        ),
        "ck_weather_records_synthetic_alignment",
    )
    _assert_rejected(
        db_session,
        WeatherRecord(
            city_id=city.id,
            source_id=weather_src.id,
            record_type="dev_sample",
            valid_at=now + timedelta(hours=3),
            is_synthetic=False,
        ),
        "ck_weather_records_synthetic_alignment",
    )

    # Timestamp rules
    _assert_rejected(
        db_session,
        WeatherRecord(
            city_id=city.id,
            source_id=weather_src.id,
            record_type="observed",
            valid_at=now + timedelta(hours=4),
            forecast_issued_at=now,
            is_synthetic=False,
        ),
        "ck_weather_records_observed_timestamps",
    )
    _assert_rejected(
        db_session,
        WeatherRecord(
            city_id=city.id,
            source_id=weather_src.id,
            record_type="external_forecast",
            valid_at=now - timedelta(hours=1),
            forecast_issued_at=now,
            is_synthetic=False,
        ),
        "ck_weather_records_forecast_timestamps",
    )


def test_live_satellite_sensor_and_product_constraints(db_session: Session) -> None:
    city, _, sat_src, _ = _seed_core_refs(db_session)
    now = datetime.now(timezone.utc)

    # Valid Sentinel-2 NDVI record
    db_session.add(
        SatelliteRecord(
            city_id=city.id,
            source_id=sat_src.id,
            sensor_name="Sentinel-2",
            product_name="S2_L2A_NDVI",
            data_product_type="ndvi",
            record_type="observed",
            acquired_at=now,
            ndvi_mean=Decimal("0.4200"),
            spatial_resolution_m=Decimal("10.00"),
            is_synthetic=False,
        )
    )
    db_session.flush()

    # Sentinel-2 must NEVER store LST
    _assert_rejected(
        db_session,
        SatelliteRecord(
            city_id=city.id,
            source_id=sat_src.id,
            sensor_name="Sentinel-2",
            product_name="S2_FAKE_LST",
            data_product_type="lst",
            record_type="observed",
            acquired_at=now + timedelta(days=1),
            lst_c=Decimal("41.20"),
            is_synthetic=False,
        ),
        "ck_satellite_records_sentinel2_no_lst",
    )

    # NDVI product must not carry LST even on Landsat-9
    _assert_rejected(
        db_session,
        SatelliteRecord(
            city_id=city.id,
            source_id=sat_src.id,
            sensor_name="Landsat-9",
            product_name="LC09_NDVI",
            data_product_type="ndvi",
            record_type="observed",
            acquired_at=now + timedelta(days=2),
            lst_c=Decimal("39.00"),
            ndvi_mean=Decimal("0.3500"),
            is_synthetic=False,
        ),
        "ck_satellite_records_product_values",
    )

    # Synthetic alignment
    _assert_rejected(
        db_session,
        SatelliteRecord(
            city_id=city.id,
            source_id=sat_src.id,
            sensor_name="MODIS",
            product_name="MOD11A1_LST",
            data_product_type="lst",
            record_type="dev_sample",
            acquired_at=now + timedelta(days=3),
            lst_c=Decimal("42.00"),
            is_synthetic=False,
        ),
        "ck_satellite_records_synthetic_alignment",
    )


def test_live_prediction_provenance_synthetic_and_confidence_constraints(
    db_session: Session,
) -> None:
    city, weather_src, sat_src, model = _seed_core_refs(db_session)
    now = datetime.now(timezone.utc)
    fake_wid = str(uuid.uuid4())
    fake_sid = str(uuid.uuid4())

    # Valid combined weather + satellite prediction with both non-empty arrays
    db_session.add(
        HeatPrediction(
            city_id=city.id,
            model_version_id=model.id,
            input_weather_source_id=weather_src.id,
            input_satellite_source_id=sat_src.id,
            record_type="ml_prediction",
            issued_at=now,
            valid_for_at=now + timedelta(days=1),
            horizon_day=1,
            input_lineage={
                "weather_record_ids": [fake_wid],
                "satellite_record_ids": [fake_sid],
                "contains_synthetic_inputs": False,
            },
            risk_level="high",
            confidence_score=Decimal("0.780"),
            confidence_method="rf_max_class_prob",
            is_synthetic=False,
        )
    )
    # Valid snapshot-based prediction (id + uri + sha256)
    db_session.add(
        HeatPrediction(
            city_id=city.id,
            model_version_id=model.id,
            record_type="ml_prediction",
            issued_at=now,
            valid_for_at=now + timedelta(days=2),
            horizon_day=2,
            input_lineage={
                "snapshot_id": "snap-bbsr-20261231-v1",
                "snapshot_uri": "data/snapshots/snap-bbsr-20261231-v1.parquet",
                "snapshot_sha256": "a" * 64,
                "contains_synthetic_inputs": False,
            },
            risk_level="moderate",
            is_synthetic=False,
        )
    )
    db_session.flush()

    # Missing satellite_record_ids when both sources are declared
    _assert_rejected(
        db_session,
        HeatPrediction(
            city_id=city.id,
            model_version_id=model.id,
            input_weather_source_id=weather_src.id,
            input_satellite_source_id=sat_src.id,
            record_type="ml_prediction",
            issued_at=now,
            valid_for_at=now + timedelta(days=3),
            horizon_day=3,
            input_lineage={"weather_record_ids": [fake_wid]},
            risk_level="high",
            is_synthetic=False,
        ),
        "ck_heat_predictions_lineage_reproducible",
    )

    # Non-array JSONB value must fail cleanly as CheckViolation (no JSONB type error)
    _assert_rejected(
        db_session,
        HeatPrediction(
            city_id=city.id,
            model_version_id=model.id,
            input_weather_source_id=weather_src.id,
            record_type="ml_prediction",
            issued_at=now,
            valid_for_at=now + timedelta(days=3),
            horizon_day=3,
            input_lineage={"weather_record_ids": "not-an-array"},
            risk_level="high",
            is_synthetic=False,
        ),
        "ck_heat_predictions_lineage_reproducible",
    )

    # Snapshot missing snapshot_uri must be rejected
    _assert_rejected(
        db_session,
        HeatPrediction(
            city_id=city.id,
            model_version_id=model.id,
            record_type="ml_prediction",
            issued_at=now,
            valid_for_at=now + timedelta(days=4),
            horizon_day=4,
            input_lineage={
                "snapshot_id": "snap-missing-uri",
                "snapshot_sha256": "b" * 64,
            },
            risk_level="moderate",
            is_synthetic=False,
        ),
        "ck_heat_predictions_lineage_reproducible",
    )

    # Synthetic alignment & lineage synthetic flag
    _assert_rejected(
        db_session,
        HeatPrediction(
            city_id=city.id,
            model_version_id=model.id,
            input_weather_source_id=weather_src.id,
            record_type="ml_prediction",
            issued_at=now,
            valid_for_at=now + timedelta(days=5),
            horizon_day=5,
            input_lineage={"weather_record_ids": [fake_wid], "contains_synthetic_inputs": True},
            risk_level="low",
            is_synthetic=False,
        ),
        "ck_heat_predictions_lineage_synthetic_flag",
    )
    _assert_rejected(
        db_session,
        HeatPrediction(
            city_id=city.id,
            model_version_id=model.id,
            input_weather_source_id=weather_src.id,
            record_type="dev_sample",
            issued_at=now,
            valid_for_at=now + timedelta(days=6),
            horizon_day=6,
            input_lineage={"weather_record_ids": [fake_wid]},
            risk_level="low",
            is_synthetic=False,
        ),
        "ck_heat_predictions_synthetic_alignment",
    )
    _assert_rejected(
        db_session,
        HeatPrediction(
            city_id=city.id,
            model_version_id=model.id,
            input_weather_source_id=weather_src.id,
            record_type="ml_prediction",
            issued_at=now,
            valid_for_at=now + timedelta(days=7),
            horizon_day=7,
            input_lineage={"weather_record_ids": [fake_wid]},
            risk_level="low",
            is_synthetic=True,
        ),
        "ck_heat_predictions_synthetic_alignment",
    )

    # Confidence score without method must be rejected
    _assert_rejected(
        db_session,
        HeatPrediction(
            city_id=city.id,
            model_version_id=model.id,
            input_weather_source_id=weather_src.id,
            record_type="ml_prediction",
            issued_at=now,
            valid_for_at=now + timedelta(days=7),
            horizon_day=7,
            input_lineage={"weather_record_ids": [fake_wid]},
            risk_level="high",
            confidence_score=Decimal("0.650"),
            is_synthetic=False,
        ),
        "ck_heat_predictions_confidence_method",
    )
