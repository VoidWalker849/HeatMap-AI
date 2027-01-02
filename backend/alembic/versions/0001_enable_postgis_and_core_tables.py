"""Enable PostGIS and create Milestone 2 core tables.

Revision ID: 0001
Revises:
Create Date: 2026-12-31 00:00:00.000000
"""

from collections.abc import Sequence

import geoalchemy2
import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Self-contained copy of the CASE-safe provenance constraint so historical migrations
# remain immutable even if ORM models evolve later.
LINEAGE_REPRODUCIBLE_SQL = """
jsonb_typeof(input_lineage) = 'object'
AND (
    (
        CASE
            WHEN jsonb_typeof(input_lineage -> 'snapshot_id') = 'string'
            THEN length(btrim(input_lineage ->> 'snapshot_id')) > 0
            ELSE false
        END
        AND CASE
            WHEN jsonb_typeof(input_lineage -> 'snapshot_uri') = 'string'
            THEN length(btrim(input_lineage ->> 'snapshot_uri')) > 0
            ELSE false
        END
        AND CASE
            WHEN jsonb_typeof(input_lineage -> 'snapshot_sha256') = 'string'
            THEN length(btrim(input_lineage ->> 'snapshot_sha256')) > 0
            ELSE false
        END
    )
    OR (
        (input_weather_source_id IS NOT NULL OR input_satellite_source_id IS NOT NULL)
        AND (
            input_weather_source_id IS NULL
            OR CASE
                WHEN jsonb_typeof(input_lineage -> 'weather_record_ids') = 'array'
                THEN jsonb_array_length(input_lineage -> 'weather_record_ids') > 0
                ELSE false
            END
        )
        AND (
            input_satellite_source_id IS NULL
            OR CASE
                WHEN jsonb_typeof(input_lineage -> 'satellite_record_ids') = 'array'
                THEN jsonb_array_length(input_lineage -> 'satellite_record_ids') > 0
                ELSE false
            END
        )
    )
)
""".strip()


def upgrade() -> None:
    """Verify PostGIS server availability, enable it, and create the six core tables."""
    if not context.is_offline_mode():
        bind = op.get_bind()
        postgis_available = bind.execute(
            sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'postgis'")
        ).scalar()
        if not postgis_available:
            raise RuntimeError(
                "PostGIS extension is not installed/available on this PostgreSQL server. "
                "Install PostGIS before running migration 0001."
            )

    op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS postgis"))

    # 1. cities
    op.create_table(
        "cities",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("state", sa.String(length=100), server_default="Odisha", nullable=False),
        sa.Column("country", sa.String(length=100), server_default="India", nullable=False),
        sa.Column(
            "boundary",
            geoalchemy2.Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column(
            "centroid",
            geoalchemy2.Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("area_sq_km", sa.Numeric(precision=10, scale=3), nullable=True),
        sa.Column("population", sa.Integer(), nullable=True),
        sa.Column("timezone", sa.String(length=64), server_default="Asia/Kolkata", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_cities"),
        sa.UniqueConstraint("code", name="uq_cities_code"),
        sa.CheckConstraint("area_sq_km IS NULL OR area_sq_km > 0", name="ck_cities_area_sq_km_pos"),
        sa.CheckConstraint(
            "population IS NULL OR population >= 0",
            name="ck_cities_population_nonneg",
        ),
    )
    op.create_index(
        "idx_cities_boundary_gist",
        "cities",
        ["boundary"],
        postgresql_using="gist",
        postgresql_where=sa.text("boundary IS NOT NULL"),
    )
    op.create_index("idx_cities_centroid_gist", "cities", ["centroid"], postgresql_using="gist")

    # 2. data_sources
    op.create_table(
        "data_sources",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("source_category", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=150), nullable=False),
        sa.Column("access_status", sa.String(length=32), nullable=False),
        sa.Column("license_info", sa.String(length=255), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_data_sources"),
        sa.UniqueConstraint("code", name="uq_data_sources_code"),
        sa.CheckConstraint(
            "source_category IN ('weather', 'satellite', 'geospatial', 'community', 'synthetic')",
            name="ck_data_sources_category",
        ),
        sa.CheckConstraint(
            "access_status IN ('verified', 'pending_access', 'manual_import', 'dev_only')",
            name="ck_data_sources_access_status",
        ),
    )

    # 3. model_versions
    op.create_table(
        "model_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("task_type", sa.String(length=32), nullable=False),
        sa.Column("algorithm", sa.String(length=100), nullable=False),
        sa.Column("target_variable", sa.String(length=64), nullable=False),
        sa.Column("horizon_days", sa.SmallInteger(), nullable=False),
        sa.Column("hyperparams", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("eval_metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "training_data_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("data_cutoff_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_production", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("trained_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("artifact_path", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_model_versions"),
        sa.UniqueConstraint("version", name="uq_model_versions_version"),
        sa.CheckConstraint(
            "task_type IN ('regression', 'classification', 'hybrid')",
            name="ck_model_versions_task_type",
        ),
        sa.CheckConstraint("horizon_days BETWEEN 1 AND 7", name="ck_model_versions_horizon_days"),
    )
    op.create_index(
        "idx_model_versions_target_prod",
        "model_versions",
        ["target_variable", "is_production"],
    )

    # 4. weather_records
    op.create_table(
        "weather_records",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("city_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("record_type", sa.String(length=32), nullable=False),
        sa.Column("station_code", sa.String(length=64), nullable=True),
        sa.Column("valid_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("forecast_issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "location",
            geoalchemy2.Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column("air_temp_c", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("relative_humidity_pct", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("heat_index_c", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("heat_index_method", sa.String(length=64), nullable=True),
        sa.Column("rainfall_mm", sa.Numeric(precision=7, scale=2), nullable=True),
        sa.Column("wind_speed_ms", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("wind_direction_deg", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_weather_records"),
        sa.ForeignKeyConstraint(
            ["city_id"],
            ["cities.id"],
            name="fk_weather_records_city_id_cities",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_sources.id"],
            name="fk_weather_records_source_id_data_sources",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "city_id",
            "source_id",
            "record_type",
            "station_code",
            "valid_at",
            "forecast_issued_at",
            name="uq_weather_records_identity",
            postgresql_nulls_not_distinct=True,
        ),
        sa.CheckConstraint(
            "record_type IN ('observed', 'external_forecast', 'dev_sample')",
            name="ck_weather_records_record_type",
        ),
        sa.CheckConstraint(
            "air_temp_c IS NULL OR (air_temp_c BETWEEN -10 AND 60)",
            name="ck_weather_records_air_temp_c",
        ),
        sa.CheckConstraint(
            "relative_humidity_pct IS NULL OR (relative_humidity_pct BETWEEN 0 AND 100)",
            name="ck_weather_records_humidity_pct",
        ),
        sa.CheckConstraint(
            "heat_index_c IS NULL OR (heat_index_c BETWEEN -10 AND 80)",
            name="ck_weather_records_heat_index_c",
        ),
        sa.CheckConstraint(
            "rainfall_mm IS NULL OR rainfall_mm >= 0",
            name="ck_weather_records_rainfall_mm",
        ),
        sa.CheckConstraint(
            "wind_speed_ms IS NULL OR wind_speed_ms >= 0",
            name="ck_weather_records_wind_speed_ms",
        ),
        sa.CheckConstraint(
            "wind_direction_deg IS NULL OR (wind_direction_deg >= 0 AND wind_direction_deg < 360)",
            name="ck_weather_records_wind_dir_deg",
        ),
        sa.CheckConstraint(
            "record_type <> 'observed' OR forecast_issued_at IS NULL",
            name="ck_weather_records_observed_timestamps",
        ),
        sa.CheckConstraint(
            "record_type <> 'external_forecast' "
            "OR (forecast_issued_at IS NOT NULL AND valid_at >= forecast_issued_at)",
            name="ck_weather_records_forecast_timestamps",
        ),
        sa.CheckConstraint(
            "(record_type = 'dev_sample' AND is_synthetic = true) "
            "OR (record_type IN ('observed', 'external_forecast') AND is_synthetic = false)",
            name="ck_weather_records_synthetic_alignment",
        ),
    )
    op.create_index(
        "idx_weather_city_type_valid",
        "weather_records",
        ["city_id", "record_type", sa.text("valid_at DESC")],
    )
    op.create_index(
        "idx_weather_city_valid",
        "weather_records",
        ["city_id", sa.text("valid_at DESC")],
    )
    op.create_index(
        "idx_weather_location_gist",
        "weather_records",
        ["location"],
        postgresql_using="gist",
        postgresql_where=sa.text("location IS NOT NULL"),
    )

    # 5. satellite_records
    op.create_table(
        "satellite_records",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("city_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sensor_name", sa.String(length=64), nullable=False),
        sa.Column("product_name", sa.String(length=100), nullable=False),
        sa.Column("data_product_type", sa.String(length=32), nullable=False),
        sa.Column("record_type", sa.String(length=32), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "footprint",
            geoalchemy2.Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column("lst_c", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("lst_min_c", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("lst_max_c", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("ndvi_mean", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("ndvi_min", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("ndvi_max", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("cloud_cover_pct", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("spatial_resolution_m", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("raster_ref", sa.Text(), nullable=True),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_satellite_records"),
        sa.ForeignKeyConstraint(
            ["city_id"],
            ["cities.id"],
            name="fk_satellite_records_city_id_cities",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["data_sources.id"],
            name="fk_satellite_records_source_id_data_sources",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "city_id",
            "source_id",
            "sensor_name",
            "product_name",
            "record_type",
            "acquired_at",
            name="uq_satellite_records_identity",
        ),
        sa.CheckConstraint(
            "sensor_name IN ('Landsat-8', 'Landsat-9', 'MODIS', 'Sentinel-2', 'other')",
            name="ck_satellite_records_sensor_name",
        ),
        sa.CheckConstraint(
            "data_product_type IN ('lst', 'ndvi', 'combined_lst_ndvi', 'other')",
            name="ck_satellite_records_product_type",
        ),
        sa.CheckConstraint(
            "record_type IN ('observed', 'dev_sample')",
            name="ck_satellite_records_record_type",
        ),
        sa.CheckConstraint(
            "lst_c IS NULL OR (lst_c BETWEEN -20 AND 85)",
            name="ck_satellite_records_lst_c",
        ),
        sa.CheckConstraint(
            "lst_min_c IS NULL OR (lst_min_c BETWEEN -20 AND 85)",
            name="ck_satellite_records_lst_min_c",
        ),
        sa.CheckConstraint(
            "lst_max_c IS NULL OR (lst_max_c BETWEEN -20 AND 85)",
            name="ck_satellite_records_lst_max_c",
        ),
        sa.CheckConstraint(
            "ndvi_mean IS NULL OR (ndvi_mean BETWEEN -1 AND 1)",
            name="ck_satellite_records_ndvi_mean",
        ),
        sa.CheckConstraint(
            "ndvi_min IS NULL OR (ndvi_min BETWEEN -1 AND 1)",
            name="ck_satellite_records_ndvi_min",
        ),
        sa.CheckConstraint(
            "ndvi_max IS NULL OR (ndvi_max BETWEEN -1 AND 1)",
            name="ck_satellite_records_ndvi_max",
        ),
        sa.CheckConstraint(
            "cloud_cover_pct IS NULL OR (cloud_cover_pct BETWEEN 0 AND 100)",
            name="ck_satellite_records_cloud_cover_pct",
        ),
        sa.CheckConstraint(
            "spatial_resolution_m IS NULL OR spatial_resolution_m > 0",
            name="ck_satellite_records_spatial_res_m",
        ),
        sa.CheckConstraint(
            "sensor_name <> 'Sentinel-2' OR ("
            "data_product_type NOT IN ('lst', 'combined_lst_ndvi') "
            "AND lst_c IS NULL AND lst_min_c IS NULL AND lst_max_c IS NULL)",
            name="ck_satellite_records_sentinel2_no_lst",
        ),
        sa.CheckConstraint(
            "(data_product_type <> 'ndvi' "
            "OR (lst_c IS NULL AND lst_min_c IS NULL AND lst_max_c IS NULL)) "
            "AND (data_product_type <> 'lst' "
            "OR (ndvi_mean IS NULL AND ndvi_min IS NULL AND ndvi_max IS NULL))",
            name="ck_satellite_records_product_values",
        ),
        sa.CheckConstraint(
            "(record_type = 'dev_sample' AND is_synthetic = true) "
            "OR (record_type = 'observed' AND is_synthetic = false)",
            name="ck_satellite_records_synthetic_alignment",
        ),
    )
    op.create_index(
        "idx_satellite_city_product_acq",
        "satellite_records",
        ["city_id", "data_product_type", sa.text("acquired_at DESC")],
    )
    op.create_index(
        "idx_satellite_city_sensor_acq",
        "satellite_records",
        ["city_id", "sensor_name", sa.text("acquired_at DESC")],
    )
    op.create_index(
        "idx_satellite_footprint_gist",
        "satellite_records",
        ["footprint"],
        postgresql_using="gist",
        postgresql_where=sa.text("footprint IS NOT NULL"),
    )

    # 6. heat_predictions
    op.create_table(
        "heat_predictions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("city_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("model_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("input_weather_source_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("input_satellite_source_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("record_type", sa.String(length=32), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_for_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("horizon_day", sa.SmallInteger(), nullable=False),
        sa.Column("input_window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("input_window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("input_lineage", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "area_geom",
            geoalchemy2.Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column("predicted_air_temp_c", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("predicted_heat_index_c", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("predicted_lst_c", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("risk_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("risk_level", sa.String(length=20), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("confidence_method", sa.String(length=64), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_heat_predictions"),
        sa.ForeignKeyConstraint(
            ["city_id"],
            ["cities.id"],
            name="fk_heat_predictions_city_id_cities",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["model_version_id"],
            ["model_versions.id"],
            name="fk_heat_predictions_model_version_id_model_versions",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["input_weather_source_id"],
            ["data_sources.id"],
            name="fk_heat_predictions_input_weather_source_id_data_sources",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["input_satellite_source_id"],
            ["data_sources.id"],
            name="fk_heat_predictions_input_satellite_source_id_data_sources",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "record_type IN ('ml_prediction', 'dev_sample')",
            name="ck_heat_predictions_record_type",
        ),
        sa.CheckConstraint(
            "horizon_day BETWEEN 1 AND 7",
            name="ck_heat_predictions_horizon_day",
        ),
        sa.CheckConstraint(
            "risk_score IS NULL OR (risk_score BETWEEN 0 AND 100)",
            name="ck_heat_predictions_risk_score",
        ),
        sa.CheckConstraint(
            "risk_level IN ('low', 'moderate', 'high', 'extreme')",
            name="ck_heat_predictions_risk_level",
        ),
        sa.CheckConstraint(
            "confidence_score IS NULL OR (confidence_score BETWEEN 0 AND 1)",
            name="ck_heat_predictions_confidence_score",
        ),
        sa.CheckConstraint(
            "input_window_start IS NULL OR input_window_end IS NULL "
            "OR input_window_end >= input_window_start",
            name="ck_heat_predictions_input_window",
        ),
        sa.CheckConstraint(
            "(confidence_score IS NULL AND confidence_method IS NULL) "
            "OR (confidence_score IS NOT NULL AND confidence_method IS NOT NULL)",
            name="ck_heat_predictions_confidence_method",
        ),
        sa.CheckConstraint(
            "(record_type = 'dev_sample' AND is_synthetic = true) "
            "OR (record_type = 'ml_prediction' AND is_synthetic = false)",
            name="ck_heat_predictions_synthetic_alignment",
        ),
        sa.CheckConstraint(
            "(input_lineage ->> 'contains_synthetic_inputs') IS DISTINCT FROM 'true' "
            "OR is_synthetic = true",
            name="ck_heat_predictions_lineage_synthetic_flag",
        ),
        sa.CheckConstraint(
            LINEAGE_REPRODUCIBLE_SQL,
            name="ck_heat_predictions_lineage_reproducible",
        ),
    )
    op.create_index(
        "idx_predictions_city_valid_issued",
        "heat_predictions",
        ["city_id", sa.text("valid_for_at ASC"), sa.text("issued_at DESC")],
    )
    op.create_index(
        "idx_predictions_model_issued",
        "heat_predictions",
        ["model_version_id", sa.text("issued_at DESC")],
    )
    op.create_index(
        "idx_predictions_area_gist",
        "heat_predictions",
        ["area_geom"],
        postgresql_using="gist",
        postgresql_where=sa.text("area_geom IS NOT NULL"),
    )


def downgrade() -> None:
    """Drop Milestone 2 core tables.

    SAFETY WARNING: Never run downgrade against `heatmap_ai` or any database
    containing data to preserve. Only execute against disposable `heatmap_ai_test`
    after verifying `SELECT current_database() == 'heatmap_ai_test'`.
    The PostGIS extension itself is intentionally left installed.
    """
    op.drop_index("idx_predictions_area_gist", table_name="heat_predictions")
    op.drop_index("idx_predictions_model_issued", table_name="heat_predictions")
    op.drop_index("idx_predictions_city_valid_issued", table_name="heat_predictions")
    op.drop_table("heat_predictions")

    op.drop_index("idx_satellite_footprint_gist", table_name="satellite_records")
    op.drop_index("idx_satellite_city_sensor_acq", table_name="satellite_records")
    op.drop_index("idx_satellite_city_product_acq", table_name="satellite_records")
    op.drop_table("satellite_records")

    op.drop_index("idx_weather_location_gist", table_name="weather_records")
    op.drop_index("idx_weather_city_valid", table_name="weather_records")
    op.drop_index("idx_weather_city_type_valid", table_name="weather_records")
    op.drop_table("weather_records")

    op.drop_index("idx_model_versions_target_prod", table_name="model_versions")
    op.drop_table("model_versions")

    op.drop_table("data_sources")

    op.drop_index("idx_cities_centroid_gist", table_name="cities")
    op.drop_index("idx_cities_boundary_gist", table_name="cities")
    op.drop_table("cities")
