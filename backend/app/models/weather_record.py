"""Atmospheric weather observations and external forecasts (separate from satellite LST)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from geoalchemy2 import Geometry
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.city import City
    from app.models.data_source import DataSource


class WeatherRecord(UUIDPrimaryKeyMixin, Base):
    """Time-series atmospheric measurements (air temperature, humidity, heat index, rain, wind)."""

    __tablename__ = "weather_records"
    __table_args__ = (
        CheckConstraint(
            "record_type IN ('observed', 'external_forecast', 'dev_sample')",
            name="record_type",
        ),
        CheckConstraint(
            "air_temp_c IS NULL OR (air_temp_c BETWEEN -10 AND 60)",
            name="air_temp_c",
        ),
        CheckConstraint(
            "relative_humidity_pct IS NULL OR (relative_humidity_pct BETWEEN 0 AND 100)",
            name="humidity_pct",
        ),
        CheckConstraint(
            "heat_index_c IS NULL OR (heat_index_c BETWEEN -10 AND 80)",
            name="heat_index_c",
        ),
        CheckConstraint("rainfall_mm IS NULL OR rainfall_mm >= 0", name="rainfall_mm"),
        CheckConstraint("wind_speed_ms IS NULL OR wind_speed_ms >= 0", name="wind_speed_ms"),
        CheckConstraint(
            "wind_direction_deg IS NULL OR (wind_direction_deg >= 0 AND wind_direction_deg < 360)",
            name="wind_dir_deg",
        ),
        # Clarify observed vs external forecast timestamps unambiguously.
        CheckConstraint(
            "record_type <> 'observed' OR forecast_issued_at IS NULL",
            name="observed_timestamps",
        ),
        CheckConstraint(
            "record_type <> 'external_forecast' "
            "OR (forecast_issued_at IS NOT NULL AND valid_at >= forecast_issued_at)",
            name="forecast_timestamps",
        ),
        # Strict alignment: real records can never be marked synthetic and vice versa.
        CheckConstraint(
            "(record_type = 'dev_sample' AND is_synthetic = true) "
            "OR (record_type IN ('observed', 'external_forecast') AND is_synthetic = false)",
            name="synthetic_alignment",
        ),
        # Native PostgreSQL 15+ constraint treating NULL station_code/forecast_issued_at as equal.
        UniqueConstraint(
            "city_id",
            "source_id",
            "record_type",
            "station_code",
            "valid_at",
            "forecast_issued_at",
            name="uq_weather_records_identity",
            postgresql_nulls_not_distinct=True,
        ),
        Index(
            "idx_weather_city_type_valid",
            "city_id",
            "record_type",
            text("valid_at DESC"),
        ),
        Index("idx_weather_city_valid", "city_id", text("valid_at DESC")),
        Index(
            "idx_weather_location_gist",
            "location",
            postgresql_using="gist",
            postgresql_where=text("location IS NOT NULL"),
        ),
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="RESTRICT"),
        nullable=False,
    )
    record_type: Mapped[str] = mapped_column(String(32), nullable=False)
    station_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # valid_at = when conditions apply; recorded_at = when measured/published;
    # forecast_issued_at = when external forecast run was issued; ingested_at = DB write time.
    valid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    forecast_issued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    location: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=True,
    )

    air_temp_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    relative_humidity_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    heat_index_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    heat_index_method: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rainfall_mm: Mapped[Decimal | None] = mapped_column(Numeric(7, 2), nullable=True)
    wind_speed_ms: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    wind_direction_deg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    city: Mapped["City"] = relationship(back_populates="weather_records")
    source: Mapped["DataSource"] = relationship(back_populates="weather_records")
