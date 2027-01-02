"""Business-logic service modules with shared synthetic-data access guards."""

from fastapi import HTTPException

from app.core.config import Settings


def enforce_synthetic_access(
    *,
    include_synthetic: bool,
    settings: Settings,
    record_type: str | None = None,
) -> None:
    """Block synthetic/dev_sample access outside development and enforce explicit opt-in."""
    if include_synthetic and settings.environment != "development":
        raise HTTPException(
            status_code=403,
            detail="Synthetic development data is disabled outside the development environment.",
        )
    if record_type == "dev_sample" and not include_synthetic:
        raise HTTPException(
            status_code=422,
            detail=(
                "To query record_type='dev_sample', set include_synthetic=true "
                "(available only in the development environment)."
            ),
        )
