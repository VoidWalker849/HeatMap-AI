"""Data source provenance registry endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.common import PaginatedResponse
from app.schemas.data_source import AccessStatus, DataSourceResponse, SourceCategory
from app.services import data_source_service
from app.utils.pagination import DEFAULT_LIMIT, MAX_LIMIT

router = APIRouter(prefix="/data-sources", tags=["Data Sources"])


@router.get(
    "",
    response_model=PaginatedResponse[DataSourceResponse],
    summary="List registered data sources",
    description=(
        "Returns registered external providers and internal dev-only entries with "
        "their honest access_status."
    ),
)
def list_data_sources(
    source_category: SourceCategory | None = Query(default=None),
    access_status: AccessStatus | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[DataSourceResponse]:
    return data_source_service.list_data_sources(
        db,
        source_category=source_category,
        access_status=access_status,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{source_id}",
    response_model=DataSourceResponse,
    summary="Get data source by UUID",
)
def get_data_source(
    source_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> DataSourceResponse:
    source = data_source_service.get_data_source_by_id(db, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail=f"Data source '{source_id}' was not found.")
    return source
