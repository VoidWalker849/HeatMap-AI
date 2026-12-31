"""Tests for the Milestone 1 FastAPI foundation."""

from datetime import datetime

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app, create_app

client = TestClient(app)


def test_health_endpoint_returns_ok_and_utc_timestamp() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["app_name"] == "HeatMap-AI API"
    assert data["version"] == "0.1.0"
    assert data["environment"] == "development"

    parsed_timestamp = datetime.fromisoformat(data["timestamp"])
    assert parsed_timestamp.tzinfo is not None
    assert parsed_timestamp.utcoffset().total_seconds() == 0


def test_not_found_uses_standard_error_envelope() -> None:
    response = client.get("/api/nonexistent-endpoint")

    assert response.status_code == 404
    data = response.json()
    assert "error" in data
    error = data["error"]
    assert error["code"] == "NOT_FOUND"
    assert error["status_code"] == 404
    assert error["path"] == "/api/nonexistent-endpoint"
    assert "message" in error
    assert datetime.fromisoformat(error["timestamp"]).tzinfo is not None


def test_openapi_schema_includes_health_endpoint() -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "HeatMap-AI API"
    assert "/api/health" in schema["paths"]


def test_swagger_docs_page_loads() -> None:
    response = client.get("/docs")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_cors_allows_configured_origin_and_blocks_unknown_origin() -> None:
    test_settings = Settings(
        cors_origins="http://localhost:5173, http://127.0.0.1:5173",
    )
    test_client = TestClient(create_app(test_settings))

    allowed_response = test_client.get(
        "/api/health",
        headers={"Origin": "http://localhost:5173"},
    )
    assert allowed_response.status_code == 200
    assert allowed_response.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked_response = test_client.get(
        "/api/health",
        headers={"Origin": "https://untrusted.example.com"},
    )
    assert blocked_response.status_code == 200
    assert "access-control-allow-origin" not in blocked_response.headers


def test_settings_parses_comma_separated_cors_origins() -> None:
    settings = Settings(
        cors_origins=" http://localhost:5173 , , https://app.example.com ",
    )
    assert settings.cors_origins_list == [
        "http://localhost:5173",
        "https://app.example.com",
    ]
