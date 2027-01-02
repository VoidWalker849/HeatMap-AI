"""SQLAlchemy ORM models for Milestone 2 core tables."""

from app.models.city import City
from app.models.data_source import DataSource
from app.models.heat_prediction import HeatPrediction
from app.models.model_version import ModelVersion
from app.models.satellite_record import SatelliteRecord
from app.models.weather_record import WeatherRecord

__all__ = [
    "City",
    "DataSource",
    "HeatPrediction",
    "ModelVersion",
    "SatelliteRecord",
    "WeatherRecord",
]
