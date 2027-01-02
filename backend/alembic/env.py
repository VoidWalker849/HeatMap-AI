"""Alembic migration environment configured for HeatMap-AI and PostGIS."""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import get_settings
from app.database.base import Base
import app.models  # noqa: F401 — ensure all ORM models register on Base.metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Never let Alembic autogenerate try to touch PostGIS extension-owned system tables.
POSTGIS_IGNORED_TABLES = {
    "spatial_ref_sys",
    "geometry_columns",
    "geography_columns",
    "raster_columns",
    "raster_overviews",
    "topology",
    "layer",
}


def include_object(
    object_: object,
    name: str | None,
    type_: str,
    reflected: bool,
    compare_to: object,
) -> bool:
    """Exclude PostGIS extension-managed tables from Alembic autogenerate comparisons."""
    if type_ == "table" and name in POSTGIS_IGNORED_TABLES:
        return False
    return True


def _resolve_database_url() -> str:
    """Read DATABASE_URL from process env first (allows safe test-DB overrides), then .env."""
    database_url = os.environ.get("DATABASE_URL") or get_settings().database_url
    if not database_url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set DATABASE_URL in backend/.env "
            "or in the environment before running Alembic."
        )
    return database_url


def run_migrations_offline() -> None:
    """Run migrations without opening a live DB connection (SQL script generation)."""
    url = _resolve_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_object=include_object,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against a live PostgreSQL/PostGIS database.

    Passes the URL directly to create_engine() so URL-encoded characters like '%40'
    in passwords never trigger configparser '%' interpolation errors.
    """
    database_url = _resolve_database_url()
    connectable = create_engine(database_url, poolclass=pool.NullPool, future=True)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
