"""Data provenance registry for external providers and development sample datasets."""

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.heat_prediction import HeatPrediction
    from app.models.satellite_record import SatelliteRecord
    from app.models.weather_record import WeatherRecord


class DataSource(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Tracks origin, license, and real access status of every dataset ingested."""

    __tablename__ = "data_sources"
    __table_args__ = (
        CheckConstraint(
            "source_category IN ('weather', 'satellite', 'geospatial', 'community', 'synthetic')",
            name="category",
        ),
        CheckConstraint(
            "access_status IN ('verified', 'pending_access', 'manual_import', 'dev_only')",
            name="access_status",
        ),
    )

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    source_category: Mapped[str] = mapped_column(String(32), nullable=False)
    provider: Mapped[str] = mapped_column(String(150), nullable=False)
    access_status: Mapped[str] = mapped_column(String(32), nullable=False)
    license_info: Mapped[str | None] = mapped_column(String(255), nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    weather_records: Mapped[list["WeatherRecord"]] = relationship(back_populates="source")
    satellite_records: Mapped[list["SatelliteRecord"]] = relationship(back_populates="source")
    weather_predictions: Mapped[list["HeatPrediction"]] = relationship(
        back_populates="input_weather_source",
        foreign_keys="HeatPrediction.input_weather_source_id",
    )
    satellite_predictions: Mapped[list["HeatPrediction"]] = relationship(
        back_populates="input_satellite_source",
        foreign_keys="HeatPrediction.input_satellite_source_id",
    )
