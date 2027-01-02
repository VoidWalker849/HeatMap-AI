"""Satellite remote-sensing and separated environmental indicator endpoints."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.connection import get_db
from app.schemas.common import PaginatedResponse
from app.schemas.environment import (
    LatestEnvironmentResponse,
    SatelliteProductType,
    SatelliteRecordResponse,
    SatelliteSensorName,
)
from app.services import enforce_synthetic_access, environment_service
from app.utils.pagination import DEFAULT_LIMIT, MAX_LIMIT

router = APIRouter(prefix="/environment", tags=["Environment"])


@router.get(
    "/indicators",
    response_model=PaginatedResponse[SatelliteRecordResponse],
    summary="List satellite environmental indicators (LST & NDVI)",
    description=(
        "Returns paginated satellite remote-sensing summaries. "
        "Sentinel-2 MSI provides optical NDVI only and does NOT provide thermal LST."
    ),
)
def list_indicators(
    city_id: uuid.UUID | None = Query(default=None),
    city_code: str | None = Query(default=None, examples=["bhubaneswar"]),
    product_type: SatelliteProductType | None = Query(default=None),
    sensor_name: SatelliteSensorName | None = Query(default=None),
    start_at: datetime | None = Query(default=None, description="Inclusive ISO 8601 start time."),
    end_at: datetime | None = Query(default=None, description="Inclusive ISO 8601 end time."),
    include_synthetic: bool = Query(
        default=False,
        description="Opt-in for synthetic dev_sample rows (allowed only in development).",
    ),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PaginatedResponse[SatelliteRecordResponse]:
    enforce_synthetic_access(include_synthetic=include_synthetic, settings=settings)

    if sensor_name == "Sentinel-2" and product_type in ("lst", "combined_lst_ndvi"):
        raise HTTPException(
            status_code=422,
            detail=(
                "Sentinel-2 MSI does not have a thermal infrared band and cannot provide "
                "Land Surface Temperature (LST). Request product_type='ndvi' or query a "
                "thermal-capable sensor such as Landsat-8, Landsat-9, or MODIS."
            ),
        )
    if start_at is not None and end_at is not None and start_at > end_at:
        raise HTTPException(
            status_code=422,
            detail="start_at must be earlier than or equal to end_at.",
        )

    return environment_service.list_satellite_indicators(
        db,
        city_id=city_id,
        city_code=city_code,
        product_type=product_type,
        sensor_name=sensor_name,
        start_at=start_at,
        end_at=end_at,
        include_synthetic=include_synthetic,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/latest",
    response_model=LatestEnvironmentResponse,
    summary="Latest separated environmental summary per city",
    description=(
        "Returns three distinct blocks per city: latest atmospheric weather observation, "
        "latest satellite LST summary (never Sentinel-2), and latest satellite NDVI summary."
    ),
)
def get_latest_environment(
    city_id: uuid.UUID | None = Query(default=None),
    city_code: str | None = Query(default=None, examples=["cuttack"]),
    include_synthetic: bool = Query(
        default=False,
        description="Opt-in for synthetic dev_sample rows (allowed only in development).",
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LatestEnvironmentResponse:
    enforce_synthetic_access(include_synthetic=include_synthetic, settings=settings)
    return environment_service.get_latest_environment(
        db,
        city_id=city_id,
        city_code=city_code,
        include_synthetic=include_synthetic,
    )
