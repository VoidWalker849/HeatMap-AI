"""Query service for the data source provenance registry."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.schemas.common import PaginatedResponse
from app.schemas.data_source import DataSourceResponse
from app.utils.pagination import build_paginated_response


def list_data_sources(
    db: Session,
    *,
    source_category: str | None = None,
    access_status: str | None = None,
    is_active: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> PaginatedResponse[DataSourceResponse]:
    """List registered data sources with optional category, status, and active filters."""
    stmt = select(DataSource)
    if source_category is not None:
        stmt = stmt.where(DataSource.source_category == source_category)
    if access_status is not None:
        stmt = stmt.where(DataSource.access_status == access_status)
    if is_active is not None:
        stmt = stmt.where(DataSource.is_active.is_(is_active))

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = (
        db.execute(stmt.order_by(DataSource.code.asc()).limit(limit).offset(offset))
        .scalars()
        .all()
    )
    items = [DataSourceResponse.model_validate(row) for row in rows]
    return build_paginated_response(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        meta={
            "note": (
                "access_status reflects verified integration state in this backend. "
                "pending_access sources are not yet connected."
            )
        },
    )


def get_data_source_by_id(db: Session, source_id: uuid.UUID) -> DataSourceResponse | None:
    """Fetch one registered data source by UUID primary key."""
    row = db.execute(select(DataSource).where(DataSource.id == source_id)).scalar_one_or_none()
    if row is None:
        return None
    return DataSourceResponse.model_validate(row)
