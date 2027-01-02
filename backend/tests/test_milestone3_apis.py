"""Milestone 3 API and rollback-safe PostgreSQL/PostGIS integration tests."""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.connection import create_db_engine, get_current_database, get_db
from app.database.seed import seed_reference_data
from app.main import create_app
from app.models.city import City
from app.models.data_source import DataSource
from app.models.heat_prediction import HeatPrediction
from app.models.model_version import ModelVersion
from app.models.satellite_record import SatelliteRecord
from app.models.weather_record import WeatherRecord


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
    """Provide a rollback-only SQLAlchemy session strictly bound to heatmap_ai_test."""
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


@pytest.fixture()
def api_client(db_session: Session) -> Any:
    """Create a FastAPI TestClient wired to the rollback-only heatmap_ai_test session."""
    app = create_app(Settings(_env_file=None, environment="development"))
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Offline tests (no DB required)
# ---------------------------------------------------------------------------


def test_health_db_returns_503_when_database_url_missing() -> None:
    app = create_app(Settings(_env_file=None, database_url=None))
    with TestClient(app) as client:
        res = client.get("/api/health/db")
    assert res.status_code == 503
    data = res.json()
    assert data["status"] == "unavailable"
    assert data["database_configured"] is False
    assert data["connected"] is False
    assert data["postgis_enabled"] is False


def test_sentinel2_lst_request_returns_422_with_explanation() -> None:
    app = create_app(Settings(_env_file=None, environment="development"))
    # Endpoint rejects Sentinel-2 + LST during validation before issuing DB queries.
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as client:
        res = client.get(
            "/api/environment/indicators",
            params={"sensor_name": "Sentinel-2", "product_type": "lst"},
        )
        res_combined = client.get(
            "/api/environment/indicators",
            params={"sensor_name": "Sentinel-2", "product_type": "combined_lst_ndvi"},
        )
    assert res.status_code == 422
    assert "thermal" in res.json()["error"]["message"].lower()
    assert res_combined.status_code == 422


def test_synthetic_data_blocked_outside_development_environment() -> None:
    for env_name in ("staging", "production"):
        app = create_app(Settings(_env_file=None, environment=env_name))
        app.dependency_overrides[get_db] = lambda: None
        with TestClient(app) as client:
            for path in (
                "/api/weather/current",
                "/api/weather/history",
                "/api/weather/forecast",
                "/api/environment/indicators",
                "/api/environment/latest",
            ):
                res = client.get(path, params={"include_synthetic": "true"})
                assert res.status_code == 403, f"{env_name} should block synthetic on {path}"


def test_dev_sample_record_type_requires_explicit_opt_in() -> None:
    app = create_app(Settings(_env_file=None, environment="development"))
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as client:
        res = client.get("/api/weather/history", params={"record_type": "dev_sample"})
    assert res.status_code == 422


def test_operational_error_returns_clean_503_envelope() -> None:
    class BrokenSession:
        def execute(self, *_args: Any, **_kwargs: Any) -> Any:
            raise OperationalError("SELECT 1", {}, Exception("sensitive-db-password-hint"))

    app = create_app(Settings(_env_file=None, environment="development"))
    app.dependency_overrides[get_db] = lambda: BrokenSession()
    with TestClient(app) as client:
        res = client.get("/api/cities")
    assert res.status_code == 503
    body = res.json()
    assert body["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert "sensitive-db-password-hint" not in res.text


def test_validation_guards_for_date_range_pagination_and_horizon() -> None:
    app = create_app(Settings(_env_file=None, environment="development"))
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as client:
        r_dates = client.get(
            "/api/weather/history",
            params={
                "start_at": "2027-01-10T00:00:00Z",
                "end_at": "2027-01-01T00:00:00Z",
            },
        )
        r_limit = client.get("/api/weather/history", params={"limit": 501})
        r_horizon = client.get("/api/weather/forecast", params={"horizon_days": 10})
        r_uuid = client.get("/api/cities/not-a-uuid")

    assert r_dates.status_code == 422
    assert r_limit.status_code == 422
    assert r_horizon.status_code == 422
    assert r_uuid.status_code == 422


def test_openapi_exposes_all_milestone3_paths() -> None:
    app = create_app(Settings(_env_file=None, environment="development"))
    with TestClient(app) as client:
        paths = client.get("/openapi.json").json()["paths"]

    expected = {
        "/api/health",
        "/api/health/db",
        "/api/cities",
        "/api/cities/{city_id}",
        "/api/cities/by-code/{code}",
        "/api/data-sources",
        "/api/data-sources/{source_id}",
        "/api/weather/current",
        "/api/weather/history",
        "/api/weather/forecast",
        "/api/environment/indicators",
        "/api/environment/latest",
    }
    assert expected.issubset(paths.keys())


# ---------------------------------------------------------------------------
# Live PostgreSQL/PostGIS tests (rollback-only on heatmap_ai_test)
# ---------------------------------------------------------------------------


def test_live_health_db_endpoint_ok() -> None:
    settings = get_settings()
    if not settings.test_database_url:
        pytest.skip("TEST_DATABASE_URL is not configured in backend/.env.")

    app = create_app(
        Settings(
            _env_file=None,
            environment="development",
            database_url=settings.test_database_url,
        )
    )
    with TestClient(app) as client:
        res = client.get("/api/health/db")

    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["database_configured"] is True
    assert data["connected"] is True
    assert data["postgis_enabled"] is True
    assert "postgresql" not in res.text.lower()


def test_seed_reference_data_is_idempotent_and_inserts_no_measurements(
    db_session: Session,
) -> None:
    first = seed_reference_data(db_session)
    second = seed_reference_data(db_session)

    assert first["cities_inserted"] == 2
    assert first["sources_inserted"] == 7
    assert second["cities_inserted"] == 0
    assert second["cities_updated"] == 2
    assert second["sources_inserted"] == 0
    assert second["sources_updated"] == 7

    assert db_session.execute(select(func.count(City.id))).scalar_one() == 2
    assert db_session.execute(select(func.count(DataSource.id))).scalar_one() == 7
    assert db_session.execute(select(func.count(WeatherRecord.id))).scalar_one() == 0
    assert db_session.execute(select(func.count(SatelliteRecord.id))).scalar_one() == 0
    assert db_session.execute(select(func.count(ModelVersion.id))).scalar_one() == 0
    assert db_session.execute(select(func.count(HeatPrediction.id))).scalar_one() == 0

    cities = db_session.execute(select(City)).scalars().all()
    assert all(city.boundary is None for city in cities)


def test_cities_and_data_sources_endpoints(
    api_client: TestClient,
    db_session: Session,
) -> None:
    seed_reference_data(db_session)

    res = api_client.get("/api/cities")
    assert res.status_code == 200
    payload = res.json()
    assert payload["total"] == 2
    assert [c["code"] for c in payload["items"]] == ["bhubaneswar", "cuttack"]
    bbsr = payload["items"][0]
    assert bbsr["centroid"]["type"] == "Point"
    assert bbsr["boundary"] is None
    assert bbsr["has_boundary"] is False

    # Lookup by UUID and by code
    by_id = api_client.get(f"/api/cities/{bbsr['id']}")
    assert by_id.status_code == 200
    assert by_id.json()["code"] == "bhubaneswar"

    by_code = api_client.get("/api/cities/by-code/CUTTACK")
    assert by_code.status_code == 200
    assert by_code.json()["code"] == "cuttack"

    missing = api_client.get(f"/api/cities/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"

    # Data sources pagination & filter
    sources = api_client.get(
        "/api/data-sources",
        params={"source_category": "satellite", "limit": 2, "offset": 0},
    )
    assert sources.status_code == 200
    src_payload = sources.json()
    assert src_payload["total"] == 3
    assert len(src_payload["items"]) == 2
    assert src_payload["has_more"] is True

    first_src = src_payload["items"][0]
    one_src = api_client.get(f"/api/data-sources/{first_src['id']}")
    assert one_src.status_code == 200
    assert one_src.json()["code"] == first_src["code"]


def test_empty_weather_and_environment_endpoints_return_honest_empty_states(
    api_client: TestClient,
    db_session: Session,
) -> None:
    seed_reference_data(db_session)

    w_cur = api_client.get("/api/weather/current")
    assert w_cur.status_code == 200
    assert w_cur.json()["data_available"] is False
    assert w_cur.json()["items"] == []

    w_fc = api_client.get("/api/weather/forecast")
    assert w_fc.status_code == 200
    assert w_fc.json()["data_available"] is False
    assert w_fc.json()["items"] == []

    env_latest = api_client.get("/api/environment/latest")
    assert env_latest.status_code == 200
    assert env_latest.json()["data_available"] is False
    assert len(env_latest.json()["items"]) == 2
    assert all(
        item["weather"] is None and item["lst"] is None and item["ndvi"] is None
        for item in env_latest.json()["items"]
    )


def test_weather_and_environment_separation_provenance_and_synthetic_filtering(
    api_client: TestClient,
    db_session: Session,
) -> None:
    seed_reference_data(db_session)
    bbsr = db_session.execute(select(City).where(City.code == "bhubaneswar")).scalar_one()
    nasa_src = db_session.execute(select(DataSource).where(DataSource.code == "nasa_power")).scalar_one()
    sample_src = db_session.execute(select(DataSource).where(DataSource.code == "dev_sample")).scalar_one()
    landsat_src = db_session.execute(select(DataSource).where(DataSource.code == "landsat_8_9")).scalar_one()
    s2_src = db_session.execute(select(DataSource).where(DataSource.code == "sentinel_2")).scalar_one()

    now = datetime.now(timezone.utc)

    # Observed older + newer weather readings, synthetic newer reading, and two forecast runs
    db_session.add_all(
        [
            WeatherRecord(
                city_id=bbsr.id,
                source_id=nasa_src.id,
                record_type="observed",
                valid_at=now - timedelta(hours=3),
                recorded_at=now - timedelta(hours=2),
                air_temp_c=Decimal("34.00"),
                relative_humidity_pct=Decimal("55.00"),
                heat_index_c=Decimal("38.20"),
                heat_index_method="noaa_rothfusz",
                is_synthetic=False,
            ),
            WeatherRecord(
                city_id=bbsr.id,
                source_id=nasa_src.id,
                record_type="observed",
                valid_at=now - timedelta(hours=1),
                recorded_at=now - timedelta(minutes=30),
                air_temp_c=Decimal("36.50"),
                relative_humidity_pct=Decimal("52.00"),
                heat_index_c=Decimal("41.10"),
                heat_index_method="noaa_rothfusz",
                is_synthetic=False,
            ),
            WeatherRecord(
                city_id=bbsr.id,
                source_id=sample_src.id,
                record_type="dev_sample",
                valid_at=now - timedelta(minutes=10),
                air_temp_c=Decimal("49.99"),
                is_synthetic=True,
            ),
            WeatherRecord(
                city_id=bbsr.id,
                source_id=nasa_src.id,
                record_type="external_forecast",
                valid_at=now + timedelta(days=2),
                forecast_issued_at=now - timedelta(hours=12),
                air_temp_c=Decimal("37.00"),
                is_synthetic=False,
            ),
            WeatherRecord(
                city_id=bbsr.id,
                source_id=nasa_src.id,
                record_type="external_forecast",
                valid_at=now + timedelta(days=2),
                forecast_issued_at=now - timedelta(hours=1),
                air_temp_c=Decimal("38.40"),
                is_synthetic=False,
            ),
            WeatherRecord(
                city_id=bbsr.id,
                source_id=nasa_src.id,
                record_type="external_forecast",
                valid_at=now + timedelta(days=9),
                forecast_issued_at=now - timedelta(hours=1),
                air_temp_c=Decimal("39.00"),
                is_synthetic=False,
            ),
        ]
    )
    # Satellite: Landsat LST (valid) + Sentinel-2 NDVI (valid)
    db_session.add_all(
        [
            SatelliteRecord(
                city_id=bbsr.id,
                source_id=landsat_src.id,
                sensor_name="Landsat-9",
                product_name="LC09_L2SP_ST",
                data_product_type="lst",
                record_type="observed",
                acquired_at=now - timedelta(days=3),
                lst_c=Decimal("43.25"),
                spatial_resolution_m=Decimal("30.00"),
                is_synthetic=False,
            ),
            SatelliteRecord(
                city_id=bbsr.id,
                source_id=s2_src.id,
                sensor_name="Sentinel-2",
                product_name="S2_L2A_NDVI",
                data_product_type="ndvi",
                record_type="observed",
                acquired_at=now - timedelta(days=1),
                ndvi_mean=Decimal("0.4150"),
                spatial_resolution_m=Decimal("10.00"),
                is_synthetic=False,
            ),
        ]
    )
    db_session.flush()

    # Current weather excludes synthetic AND forecasts -> returns 36.50
    cur = api_client.get("/api/weather/current", params={"city_code": "bhubaneswar"}).json()
    assert cur["data_available"] is True
    assert len(cur["items"]) == 1
    assert cur["items"][0]["air_temp_c"] == 36.5
    assert cur["items"][0]["heat_index_c"] == 41.1
    assert cur["items"][0]["heat_index_method"] == "noaa_rothfusz"
    assert cur["items"][0]["is_synthetic"] is False
    assert "lst_c" not in cur["items"][0]

    # History pagination excludes synthetic by default
    hist = api_client.get(
        "/api/weather/history",
        params={"city_code": "bhubaneswar", "limit": 2, "offset": 0},
    ).json()
    assert hist["total"] == 5  # 2 observed + 3 external_forecast (excludes 1 dev_sample)
    assert all(item["is_synthetic"] is False for item in hist["items"])
    assert hist["has_more"] is True

    # Explicit opt-in in development includes dev_sample
    hist_syn = api_client.get(
        "/api/weather/history",
        params={
            "city_code": "bhubaneswar",
            "record_type": "dev_sample",
            "include_synthetic": "true",
        },
    ).json()
    assert hist_syn["total"] == 1
    assert hist_syn["items"][0]["is_synthetic"] is True

    # Forecast defaults to latest_issue_only=true and horizon_days=7 (excludes day +9)
    fc_latest = api_client.get(
        "/api/weather/forecast",
        params={"city_code": "bhubaneswar", "horizon_days": 7, "latest_issue_only": "true"},
    ).json()
    assert fc_latest["data_available"] is True
    assert len(fc_latest["items"]) == 1
    assert fc_latest["items"][0]["air_temp_c"] == 38.4

    fc_all = api_client.get(
        "/api/weather/forecast",
        params={"city_code": "bhubaneswar", "horizon_days": 7, "latest_issue_only": "false"},
    ).json()
    assert len(fc_all["items"]) == 2

    # Environment latest keeps weather, LST (Landsat-9), and NDVI (Sentinel-2) strictly separate
    latest = api_client.get("/api/environment/latest", params={"city_code": "bhubaneswar"}).json()
    assert latest["data_available"] is True
    bbsr_env = latest["items"][0]
    assert bbsr_env["weather"]["air_temp_c"] == 36.5
    assert bbsr_env["weather"]["heat_index_c"] == 41.1
    assert bbsr_env["lst"]["sensor_name"] == "Landsat-9"
    assert bbsr_env["lst"]["lst_c"] == 43.25
    assert bbsr_env["lst"]["ndvi_mean"] is None
    assert bbsr_env["ndvi"]["sensor_name"] == "Sentinel-2"
    assert bbsr_env["ndvi"]["ndvi_mean"] == 0.415
    assert bbsr_env["ndvi"]["lst_c"] is None
