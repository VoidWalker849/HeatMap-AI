"""Satellite remote-sensing records for Land Surface Temperature (LST) and NDVI."""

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
    Text,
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


class SatelliteRecord(UUIDPrimaryKeyMixin, Base):
    """Remote-sensing summaries keeping LST sensors distinct from NDVI-only sensors."""

    __tablename__ = "satellite_records"
    __table_args__ = (
        CheckConstraint(
            "sensor_name IN ('Landsat-8', 'Landsat-9', 'MODIS', 'Sentinel-2', 'other')",
            name="sensor_name",
        ),
        CheckConstraint(
            "data_product_type IN ('lst', 'ndvi', 'combined_lst_ndvi', 'other')",
            name="product_type",
        ),
        CheckConstraint("record_type IN ('observed', 'dev_sample')", name="record_type"),
        CheckConstraint("lst_c IS NULL OR (lst_c BETWEEN -20 AND 85)", name="lst_c"),
        CheckConstraint("lst_min_c IS NULL OR (lst_min_c BETWEEN -20 AND 85)", name="lst_min_c"),
        CheckConstraint("lst_max_c IS NULL OR (lst_max_c BETWEEN -20 AND 85)", name="lst_max_c"),
        CheckConstraint("ndvi_mean IS NULL OR (ndvi_mean BETWEEN -1 AND 1)", name="ndvi_mean"),
        CheckConstraint("ndvi_min IS NULL OR (ndvi_min BETWEEN -1 AND 1)", name="ndvi_min"),
        CheckConstraint("ndvi_max IS NULL OR (ndvi_max BETWEEN -1 AND 1)", name="ndvi_max"),
        CheckConstraint(
            "cloud_cover_pct IS NULL OR (cloud_cover_pct BETWEEN 0 AND 100)",
            name="cloud_cover_pct",
        ),
        CheckConstraint(
            "spatial_resolution_m IS NULL OR spatial_resolution_m > 0",
            name="spatial_res_m",
        ),
        # Sentinel-2 MSI lacks a thermal infrared band and must NEVER be stored as an LST source.
        CheckConstraint(
            "sensor_name <> 'Sentinel-2' OR ("
            "data_product_type NOT IN ('lst', 'combined_lst_ndvi') "
            "AND lst_c IS NULL AND lst_min_c IS NULL AND lst_max_c IS NULL)",
            name="sentinel2_no_lst",
        ),
        # Keep product typing consistent with populated indicator columns.
        CheckConstraint(
            "(data_product_type <> 'ndvi' "
            "OR (lst_c IS NULL AND lst_min_c IS NULL AND lst_max_c IS NULL)) "
            "AND (data_product_type <> 'lst' "
            "OR (ndvi_mean IS NULL AND ndvi_min IS NULL AND ndvi_max IS NULL))",
            name="product_values",
        ),
        # Strict alignment between record_type and is_synthetic.
        CheckConstraint(
            "(record_type = 'dev_sample' AND is_synthetic = true) "
            "OR (record_type = 'observed' AND is_synthetic = false)",
            name="synthetic_alignment",
        ),
        UniqueConstraint(
            "city_id",
            "source_id",
            "sensor_name",
            "product_name",
            "record_type",
            "acquired_at",
            name="uq_satellite_records_identity",
        ),
        Index(
            "idx_satellite_city_product_acq",
            "city_id",
            "data_product_type",
            text("acquired_at DESC"),
        ),
        Index(
            "idx_satellite_city_sensor_acq",
            "city_id",
            "sensor_name",
            text("acquired_at DESC"),
        ),
        Index(
            "idx_satellite_footprint_gist",
            "footprint",
            postgresql_using="gist",
            postgresql_where=text("footprint IS NOT NULL"),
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
    sensor_name: Mapped[str] = mapped_column(String(64), nullable=False)
    product_name: Mapped[str] = mapped_column(String(100), nullable=False)
    data_product_type: Mapped[str] = mapped_column(String(32), nullable=False)
    record_type: Mapped[str] = mapped_column(String(32), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    footprint: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False),
        nullable=True,
    )

    lst_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    lst_min_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    lst_max_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    ndvi_mean: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    ndvi_min: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    ndvi_max: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)

    cloud_cover_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    spatial_resolution_m: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)

    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    raster_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    city: Mapped["City"] = relationship(back_populates="satellite_records")
    source: Mapped["DataSource"] = relationship(back_populates="satellite_records")
