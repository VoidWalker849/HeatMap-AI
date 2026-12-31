# HeatMap-AI Backend

FastAPI backend for **HeatMap-AI**, an urban heat intelligence and climate action platform for Bhubaneswar and Cuttack, Odisha, India.

## Current Status — Milestone 1

Implemented:
- FastAPI application factory (`app/main.py`)
- Environment-based configuration (`app/core/config.py`)
- Structured logging (`app/core/logging.py`)
- Standardized JSON error handling (`app/core/exceptions.py`)
- CORS middleware for React/Vite integration
- Database-independent health check (`GET /api/health`)
- Initial Pytest test suite (`tests/test_health.py`)

Not yet implemented (planned for later milestones):
- PostgreSQL/PostGIS database connection, models, and Alembic migrations
- Domain APIs (cities, weather, heat, analytics, assistant, climate, community, alerts, rankings)
- Data ingestion pipelines and machine learning models
- Authentication/RBAC and rate limiting

## Local Setup (Windows PowerShell)

From the repository root:

```powershell
# 1. Create a virtual environment inside backend/
python -m venv backend\.venv

# 2. Install dependencies
backend\.venv\Scripts\python.exe -m pip install --upgrade pip
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 3. Optional: create a local .env file from the template
Copy-Item backend\.env.example backend\.env
```

## Running the Server

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Useful URLs while running:
- Health check: `http://127.0.0.1:8000/api/health`
- Interactive Swagger docs: `http://127.0.0.1:8000/docs`
- OpenAPI JSON schema: `http://127.0.0.1:8000/openapi.json`

## Running Tests

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -v
```
