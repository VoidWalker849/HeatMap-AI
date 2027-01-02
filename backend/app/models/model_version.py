"""Machine learning model version metadata and offline validation metrics."""

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.heat_prediction import HeatPrediction


class ModelVersion(UUIDPrimaryKeyMixin, Base):
    """Stores trained model metadata and offline evaluation metrics (not per-row confidence)."""

    __tablename__ = "model_versions"
    __table_args__ = (
        CheckConstraint("task_type IN ('regression', 'classification', 'hybrid')", name="task_type"),
        CheckConstraint("horizon_days BETWEEN 1 AND 7", name="horizon_days"),
        Index("idx_model_versions_target_prod", "target_variable", "is_production"),
    )

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(100), nullable=False)
    target_variable: Mapped[str] = mapped_column(String(64), nullable=False)
    horizon_days: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    hyperparams: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    # Offline test/validation accuracy (MAE, RMSE, R2 or Precision, Recall, F1, confusion matrix).
    eval_metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    training_data_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    data_cutoff_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    is_production: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    trained_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    artifact_path: Mapped[str | None] = mapped_column(Text, nullable=True)

    heat_predictions: Mapped[list["HeatPrediction"]] = relationship(back_populates="model_version")
