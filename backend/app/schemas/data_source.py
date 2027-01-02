"""Pydantic schemas for data provenance registry endpoints."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SourceCategory = Literal["weather", "satellite", "geospatial", "community", "synthetic"]
AccessStatus = Literal["verified", "pending_access", "manual_import", "dev_only"]


class DataSourceResponse(BaseModel):
    """Public metadata describing a data provider and its real access status."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str = Field(examples=["nasa_power"])
    name: str = Field(examples=["NASA POWER Agroclimatology API"])
    source_category: SourceCategory
    provider: str = Field(examples=["NASA Langley Research Center"])
    access_status: AccessStatus
    license_info: str | None = None
    url: str | None = None
    notes: str | None = None
    is_active: bool
    created_at: datetime
