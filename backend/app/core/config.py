"""Environment-based application settings powered by Pydantic Settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Always resolve backend/.env regardless of the directory where uvicorn is launched.
BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE_PATH = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables or backend/.env."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE_PATH,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = Field(default="HeatMap-AI API", description="Human-readable API name.")
    app_version: str = Field(default="0.1.0", description="Current backend version.")
    environment: Literal["development", "staging", "production"] = Field(
        default="development",
        description="Deployment environment name.",
    )
    debug: bool = Field(default=False, description="Enable debug-mode details where safe.")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Root logging level.",
    )
    api_prefix: str = Field(default="/api", description="Base URL prefix for API routers.")

    host: str = Field(default="127.0.0.1", description="Server bind host for local runs.")
    port: int = Field(default=8000, ge=1, le=65535, description="Server bind port.")

    # Stored as a comma-separated string so .env files stay simple and readable.
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        description="Comma-separated list of allowed frontend origins.",
    )

    # Optional so Milestone 1 /api/health and unit tests remain DB-independent.
    database_url: str | None = Field(
        default=None,
        description="PostgreSQL/PostGIS SQLAlchemy connection URL for the primary database.",
    )
    test_database_url: str | None = Field(
        default=None,
        description="Disposable PostgreSQL/PostGIS connection URL for migration/schema tests.",
    )

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list of strings."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance so .env is parsed once per process."""
    return Settings()
