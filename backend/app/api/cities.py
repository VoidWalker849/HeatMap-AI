"""City metadata endpoints (Bhubaneswar, Cuttack, and twin-city selection)."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.city import CityListResponse, CityResponse
from app.services import city_service

router = APIRouter(prefix="/cities", tags=["Cities"])


@router.get(
    "",
    response_model=CityListResponse,
    summary="List tracked cities",
    description="Returns tracked cities with GeoJSON centroids and nullable verified boundaries.",
)
def list_cities(
    include_boundary: bool = Query(
        default=True,
        description="Include GeoJSON MultiPolygon boundary when available.",
    ),
    db: Session = Depends(get_db),
) -> CityListResponse:
    return city_service.list_cities(db, include_boundary=include_boundary)


@router.get(
    "/by-code/{code}",
    response_model=CityResponse,
    summary="Get city by stable code",
    description="Convenience lookup by city code such as 'bhubaneswar' or 'cuttack'.",
)
def get_city_by_code(
    code: str,
    include_boundary: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> CityResponse:
    city = city_service.get_city_by_code(db, code, include_boundary=include_boundary)
    if city is None:
        raise HTTPException(status_code=404, detail=f"City with code '{code}' was not found.")
    return city


@router.get(
    "/{city_id}",
    response_model=CityResponse,
    summary="Get city by UUID",
    description="Returns a single city record by its UUID primary key.",
)
def get_city(
    city_id: uuid.UUID,
    include_boundary: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> CityResponse:
    city = city_service.get_city_by_id(db, city_id, include_boundary=include_boundary)
    if city is None:
        raise HTTPException(status_code=404, detail=f"City '{city_id}' was not found.")
    return city
