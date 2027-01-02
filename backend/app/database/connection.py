"""Lazy SQLAlchemy engine/session management and PostgreSQL/PostGIS inspection helpers."""

from collections.abc import Generator
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def create_db_engine(database_url: str, *, echo: bool = False) -> Engine:
    """Create a SQLAlchemy engine configured for PostgreSQL with connection health pings."""
    if not database_url:
        raise ValueError("database_url must be a non-empty PostgreSQL connection string.")
    return create_engine(
        database_url,
        echo=echo,
        pool_pre_ping=True,
        future=True,
    )


@lru_cache
def get_engine() -> Engine:
    """Return the cached application Engine created lazily on first DB access."""
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set DATABASE_URL in backend/.env "
            "before opening a database session."
        )
    return create_db_engine(settings.database_url, echo=settings.debug)


def get_session_factory() -> sessionmaker[Session]:
    """Build a SQLAlchemy session factory bound to the lazily initialized engine."""
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy database session."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def get_current_database(engine: Engine) -> str:
    """Return the exact database name reported by PostgreSQL (SELECT current_database())."""
    with engine.connect() as conn:
        return str(conn.execute(text("SELECT current_database()")).scalar_one())


def get_postgres_version(engine: Engine) -> str:
    """Return the connected PostgreSQL server version string."""
    with engine.connect() as conn:
        return str(conn.execute(text("SELECT version()")).scalar_one())


def get_postgis_availability(engine: Engine) -> dict[str, Any] | None:
    """Inspect pg_available_extensions for PostGIS without modifying the database."""
    query = text(
        """
        SELECT name, default_version, installed_version
        FROM pg_available_extensions
        WHERE name = 'postgis'
        """
    )
    with engine.connect() as conn:
        row = conn.execute(query).mappings().first()
        return dict(row) if row is not None else None


def get_postgis_full_version(engine: Engine) -> str | None:
    """Return PostGIS_Full_Version() if the postgis extension is currently enabled."""
    with engine.connect() as conn:
        installed = conn.execute(
            text("SELECT 1 FROM pg_extension WHERE extname = 'postgis'")
        ).scalar()
        if not installed:
            return None
        return str(conn.execute(text("SELECT PostGIS_Full_Version()")).scalar_one())
