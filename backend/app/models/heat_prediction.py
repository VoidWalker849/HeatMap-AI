"""Model-generated 7-day heat predictions with reproducible input-data provenance."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from geoalchemy2 import Geometry
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.city import City
    from app.models.data_source import DataSource
    from app.models.model_version import ModelVersion

# PostgreSQL does not guarantee AND/OR short-circuiting, so every jsonb_array_length()
# and string length check is guarded with CASE WHEN jsonb_typeof(...) = ... .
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


class HeatPrediction(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Stores 7-day ML forecasts with strict provenance and per-row confidence semantics.

    input_lineage must contain either:
      1. An immutable snapshot reference with non-empty strings:
         snapshot_id, snapshot_uri, and snapshot_sha256.
         To verify later, fetch snapshot_uri, compute SHA-256, and compare to snapshot_sha256.
      2. Non-empty record-ID arrays matching EVERY declared input source FK:
         weather_record_ids (if input_weather_source_id is set) and/or
         satellite_record_ids (if input_satellite_source_id is set).
    """

    __tablename__ = "heat_predictions"
    __table_args__ = (
        CheckConstraint("record_type IN ('ml_prediction', 'dev_sample')", name="record_type"),
        CheckConstraint("horizon_day BETWEEN 1 AND 7", name="horizon_day"),
        CheckConstraint("risk_score IS NULL OR (risk_score BETWEEN 0 AND 100)", name="risk_score"),
        CheckConstraint("risk_level IN ('low', 'moderate', 'high', 'extreme')", name="risk_level"),
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score BETWEEN 0 AND 1)",
            name="confidence_score",
        ),
        CheckConstraint(
            "input_window_start IS NULL OR input_window_end IS NULL "
            "OR input_window_end >= input_window_start",
            name="input_window",
        ),
        CheckConstraint(
            "(confidence_score IS NULL AND confidence_method IS NULL) "
            "OR (confidence_score IS NOT NULL AND confidence_method IS NOT NULL)",
            name="confidence_method",
        ),
        CheckConstraint(
            "(record_type = 'dev_sample' AND is_synthetic = true) "
            "OR (record_type = 'ml_prediction' AND is_synthetic = false)",
            name="synthetic_alignment",
        ),
        CheckConstraint(
            "(input_lineage ->> 'contains_synthetic_inputs') IS DISTINCT FROM 'true' "
            "OR is_synthetic = true",
            name="lineage_synthetic_flag",
        ),
        CheckConstraint(LINEAGE_REPRODUCIBLE_SQL, name="lineage_reproducible"),
        Index(
            "idx_predictions_city_valid_issued",
            "city_id",
            text("valid_for_at ASC"),
            text("issued_at DESC"),
        ),
        Index("idx_predictions_model_issued", "model_version_id", text("issued_at DESC")),
        Index(
            "idx_predictions_area_gist",
            "area_geom",
            postgresql_using="gist",
            postgresql_where=text("area_geom IS NOT NULL"),
        ),
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    model_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("model_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    input_weather_source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    input_satellite_source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="SET NULL"),
        nullable=True,
    )

    record_type: Mapped[str] = mapped_column(String(32), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_for_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    horizon_day: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    input_window_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    input_window_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    input_lineage: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    area_geom: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False),
        nullable=True,
    )

    predicted_air_temp_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    predicted_heat_index_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    predicted_lst_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    risk_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False)

    # Per-prediction uncertainty/confidence (distinct from offline ModelVersion.eval_metrics).
    confidence_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    confidence_method: Mapped[str | None] = mapped_column(String(64), nullable=True)

    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    city: Mapped["City"] = relationship(back_populates="heat_predictions")
    model_version: Mapped["ModelVersion"] = relationship(back_populates="heat_predictions")
    input_weather_source: Mapped["DataSource | None"] = relationship(
        back_populates="weather_predictions",
        foreign_keys=[input_weather_source_id],
    )
    input_satellite_source: Mapped["DataSource | None"] = relationship(
        back_populates="satellite_predictions",
        foreign_keys=[input_satellite_source_id],
    )
