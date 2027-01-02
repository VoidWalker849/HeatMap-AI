# HeatMap-AI Backend

FastAPI backend for **HeatMap-AI**, an urban heat intelligence and climate action platform for Bhubaneswar and Cuttack, Odisha, India.

## Current Status — Milestone 3 (City, Weather & Environmental APIs)

Implemented:
- FastAPI application factory (`app/main.py`)
- Environment-based configuration (`app/core/config.py`)
- Structured logging (`app/core/logging.py`)
- Standardized JSON error handling (`app/core/exceptions.py`, including clean `503` for DB outages)
- CORS middleware for React/Vite integration
- Database-independent health check (`GET /api/health`) and DB/PostGIS readiness check (`GET /api/health/db`)
- SQLAlchemy 2.x + GeoAlchemy2 PostGIS base and lazy session manager (`app/database/`)
- Six core ORM models (`app/models/`): `cities`, `data_sources`, `model_versions`, `weather_records`, `satellite_records`, `heat_predictions`
- Alembic configuration and initial PostGIS migration (`alembic/versions/0001_enable_postgis_and_core_tables.py`)
- Idempotent reference metadata seed script (`app/database/seed.py`) — Bhubaneswar/Cuttack centroids (`boundary = NULL`) and honest `data_sources` registry rows only (zero fake measurements)
- REST APIs (`app/api/` + `app/services/` + `app/schemas/`):
  - `GET /api/cities`, `GET /api/cities/{city_id}`, `GET /api/cities/by-code/{code}`
  - `GET /api/data-sources`, `GET /api/data-sources/{source_id}`
  - `GET /api/weather/current`, `GET /api/weather/history`, `GET /api/weather/forecast`
  - `GET /api/environment/indicators`, `GET /api/environment/latest`
- Strict separation of air temperature, heat index, and satellite LST (Sentinel-2 LST queries return HTTP `422`)
- Synthetic data excluded by default and blocked (`403`) outside `ENVIRONMENT=development`
- Automated Milestone 1, 2, and 3 test suites (`tests/`)

Not yet implemented (planned for later milestones):
- External data ingestion pipelines (NASA POWER, Landsat/MODIS/Sentinel-2, OSM, IMD if accessible) — **Milestone 4**
- Evaluation of **Open-Meteo** (access terms, attribution, and suitability) for 7-day external weather forecasts — **Milestone 4**
- Heat intelligence overview/map/history/risk endpoints — **Milestone 4**
- Machine learning pipeline & `/api/analytics/*` — **Milestone 5**
- Action, community, auth, and alert tables/APIs — **Milestones 6–8**

## Reference Metadata Seeding

`app/database/seed.py` seeds **only** `cities` (`bhubaneswar`, `cuttack`) and `data_sources` registry rows (no synthetic weather or satellite records). City `boundary` polygons remain `NULL` until verified GeoJSON boundaries are loaded.

Seeded centroid coordinates are approximate public city-center reference points (~±0.5–2 km), not survey-grade municipal polygon centroids:
- Bhubaneswar: `(lon=85.8245, lat=20.2961)`
- Cuttack: `(lon=85.8830, lat=20.4625)`

Always test against `heatmap_ai_test` before seeding `heatmap_ai`:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.database.seed --target test
.\.venv\Scripts\python.exe -m app.database.seed --target primary
```

## Milestone 3 API Quick Reference

All endpoints live under `/api` (inspect full schemas at `http://127.0.0.1:8000/docs`).

- `GET /api/health` — DB-independent liveness check
- `GET /api/health/db` — PostgreSQL + PostGIS readiness check (`200` or `503`, never exposes credentials)
- `GET /api/cities?include_boundary=true` — List cities with RFC 7946 GeoJSON `centroid` and nullable `boundary`
- `GET /api/cities/{city_id}` — Fetch city by UUID
- `GET /api/cities/by-code/{code}` — Fetch city by code (`bhubaneswar`, `cuttack`)
- `GET /api/data-sources?source_category=&access_status=&limit=50&offset=0` — Paginated provider provenance registry
- `GET /api/data-sources/{source_id}` — Fetch one provider record by UUID
- `GET /api/weather/current?city_code=bhubaneswar` — Latest **stored observed** atmospheric reading per city (not live sensor streams; no satellite LST)
- `GET /api/weather/history?city_code=cuttack&start_at=&end_at=&record_type=&limit=50&offset=0` — Paginated atmospheric time series
- `GET /api/weather/forecast?city_code=bhubaneswar&horizon_days=7&latest_issue_only=true` — Next 1–7 days of stored `external_forecast` rows (distinct from ML `heat_predictions`)
- `GET /api/environment/indicators?city_code=&product_type=&sensor_name=&limit=50&offset=0` — Paginated satellite LST/NDVI summaries (`Sentinel-2` + `lst`/`combined_lst_ndvi` returns HTTP `422`)
- `GET /api/environment/latest?city_code=` — Separate latest `weather`, `lst`, and `ndvi` blocks per city

## Local Setup (Windows PowerShell)

From the repository root:

```powershell
# 1. Create a virtual environment inside backend/
python -m venv backend\.venv

# 2. Install dependencies
backend\.venv\Scripts\python.exe -m pip install --upgrade pip
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 3. Create a local .env file from the template and set your PostgreSQL password privately
Copy-Item backend\.env.example backend\.env
notepad backend\.env
```

In `backend/.env`, set (do not commit `.env`, and URL-encode special characters like `@` as `%40`):

```env
DATABASE_URL=postgresql+psycopg://postgres:YOUR_LOCAL_PASSWORD@localhost:5432/heatmap_ai
TEST_DATABASE_URL=postgresql+psycopg://postgres:YOUR_LOCAL_PASSWORD@localhost:5432/heatmap_ai_test
```

## PostgreSQL / PostGIS Verification & Migrations

```powershell
$psql = "C:\Program Files\PostgreSQL\19\bin\psql.exe"

# 1. Check PostgreSQL version and whether heatmap_ai / heatmap_ai_test already exist
& $psql -U postgres -d postgres -c "SELECT version();"
& $psql -U postgres -d postgres -c "SELECT datname FROM pg_database WHERE datname IN ('heatmap_ai', 'heatmap_ai_test');"

# 2. Create ONLY missing databases (never overwrite existing ones)
# & $psql -U postgres -d postgres -c "CREATE DATABASE heatmap_ai;"
# & $psql -U postgres -d postgres -c "CREATE DATABASE heatmap_ai_test;"

# 3. Confirm PostGIS extension is installed on the server BEFORE migrating
& $psql -U postgres -d heatmap_ai -c "SELECT name, default_version, installed_version FROM pg_available_extensions WHERE name = 'postgis';"
```

### Safe Round-Trip Migration Test (`heatmap_ai_test` ONLY)

Never run `alembic downgrade` against `heatmap_ai`. Always verify `current_database() == 'heatmap_ai_test'`, check `$LASTEXITCODE`, and clean up `$env:DATABASE_URL` in `finally`:

```powershell
Set-Location backend
try {
    $env:DATABASE_URL = (Select-String -Path .env -Pattern '^TEST_DATABASE_URL=').Line.Split('=', 2)[1]
    if (-not $env:DATABASE_URL) { throw "TEST_DATABASE_URL is missing in backend\.env." }

    function Assert-TestDb {
        $db = .\.venv\Scripts\python.exe -c "import os; from sqlalchemy import create_engine, text; e = create_engine(os.environ['DATABASE_URL']); print(e.connect().execute(text('SELECT current_database()')).scalar_one())"
        if ($LASTEXITCODE -ne 0 -or $db.Trim() -ne 'heatmap_ai_test') {
            throw "SAFETY ABORT: Expected 'heatmap_ai_test', got '$db'."
        }
    }

    Assert-TestDb
    .\.venv\Scripts\python.exe -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head (test) failed." }

    Assert-TestDb
    .\.venv\Scripts\python.exe -m alembic downgrade base
    if ($LASTEXITCODE -ne 0) { throw "alembic downgrade base (test) failed." }

    Assert-TestDb
    .\.venv\Scripts\python.exe -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head (test round-trip) failed." }
} finally {
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
}
```

### Forward-Only Migration on `heatmap_ai`

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head (heatmap_ai) failed." }
.\.venv\Scripts\python.exe -m alembic current
```

## Snapshot Provenance Convention (`heat_predictions.input_lineage`)

When a prediction uses a reproducible dataset snapshot instead of inline `weather_record_ids` / `satellite_record_ids`, `input_lineage` must contain all three non-empty strings:

- `snapshot_id`: stable unique identifier for the immutable snapshot (for example `snap-bhubaneswar-20260410-v1`).
- `snapshot_uri`: retrievable immutable storage location (for example a versioned local path or object-storage URI such as `s3://bucket/snapshots/<snapshot_id>.parquet`).
- `snapshot_sha256`: lowercase hex SHA-256 digest of the exact snapshot file bytes.

To retrieve and verify a snapshot later: fetch the artifact at `snapshot_uri`, compute its SHA-256 hash (`Get-FileHash <path> -Algorithm SHA256` on PowerShell), and confirm it exactly matches `snapshot_sha256` before trusting or re-running inference.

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
