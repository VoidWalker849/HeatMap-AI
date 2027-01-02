"""Shared pagination constants and response-building utilities."""

from collections.abc import Sequence
from typing import Any, TypeVar

from app.schemas.common import PaginatedResponse

DEFAULT_LIMIT = 50
MAX_LIMIT = 500

T = TypeVar("T")


def build_paginated_response(
    *,
    items: Sequence[T],
    total: int,
    limit: int,
    offset: int,
    meta: dict[str, Any] | None = None,
) -> PaginatedResponse[T]:
    """Assemble a consistent PaginatedResponse envelope with has_more calculation."""
    return PaginatedResponse[T](
        items=list(items),
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
        meta=meta or {},
    )
