"""City geographic reference model (Bhubaneswar, Cuttack)."""

from decimal import Decimal
from typing import TYPE_CHECKING

from geoalchemy2 import Geometry
from sqlalchemy import CheckConstraint, Index, Integer, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.heat_prediction import HeatPrediction
    from app.models.satellite_record import SatelliteRecord
    from app.models.weather_record import WeatherRecord


class City(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Master table storing city metadata and EPSG:4326 spatial boundaries/centroids."""

    __tablename__ = "cities"
    __table_args__ = (
        CheckConstraint("area_sq_km IS NULL OR area_sq_km > 0", name="area_sq_km_pos"),
        CheckConstraint("population IS NULL OR population >= 0", name="population_nonneg"),
        Index(
            "idx_cities_boundary_gist",
            "boundary",
            postgresql_using="gist",
            postgresql_where=text("boundary IS NOT NULL"),
        ),
        Index("idx_cities_centroid_gist", "centroid", postgresql_using="gist"),
    )

    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(100), nullable=False, server_default="Odisha")
    country: Mapped[str] = mapped_column(String(100), nullable=False, server_default="India")

    # Nullable until verified Bhubaneswar/Cuttack GeoJSON boundary polygons are imported.
    boundary: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False),
        nullable=True,
    )
    centroid: Mapped[object] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=False,
    )

    area_sq_km: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    population: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Display timezone hint only; all database timestamps are stored in UTC.
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, server_default="Asia/Kolkata")

    weather_records: Mapped[list["WeatherRecord"]] = relationship(back_populates="city")
    satellite_records: Mapped[list["SatelliteRecord"]] = relationship(back_populates="city")
    heat_predictions: Mapped[list["HeatPrediction"]] = relationship(back_populates="city")
