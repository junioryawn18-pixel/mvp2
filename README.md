# Cleared

Cleared is a single-pilot, US-focused preflight planning aid. It brings airport
weather, pilot-defined minimums, and manually entered currency dates together
in one briefing. The stack is FastAPI/Python, React/Vite, and PostgreSQL for
containerized development.

> **Safety:** Cleared does not replace an official weather briefing or the
> applicable regulations. The pilot in command is solely responsible for the
> decision to fly. Verify every value and currency determination independently.
> This MVP is unauthenticated and is not suitable for public use with personal
> data.

## What it does

- Accepts departure and destination US airport identifiers (three-letter
  identifiers such as `ORD` are normalized to `KORD`).
- Requests METAR and TAF data from the Aviation Weather Center (AWC).
- Decodes selected METAR fields, checks observation age, and compares them with
  editable personal minimums.
- Evaluates the TAF groups that overlap the selected window (the window starts
  when the briefing is requested).
- Can calculate runway-based crosswind when an OurAirports runway CSV is
  configured; otherwise it explicitly assumes worst-case crosswind.
- Tracks flight review, medical, passenger, night, and instrument dates entered
  by the pilot.
- Shows an overall verdict, reasons, warnings, raw reports, and per-airport
  checks.

### Current MVP limits

The current implementation is intentionally incomplete and should not be
treated as a dispatch or regulatory-compliance system:

- The selected time window starts at request time; users cannot set a future
  departure clock time or route-time profile.
- Runway headings are optional and must be provided locally; if not configured,
  crosswind uses the reported wind/gust peak as a worst-case assumption.
- The API returns `UNABLE TO ASSESS` for an overall result containing unknown
  data; individual checks still use `UNKNOWN`.
- `CAVOK` visibility is treated as a lower bound and its ceiling is unknown,
  because it cannot confirm an arbitrary pilot ceiling minimum.
- Currency is entered manually. Rules are simplified and do not replace checking
  current FAA regulations or pilot records.
- Cloud deployment, authentication, user separation, logbook import, and
  NOTAMs are not implemented.

## Quick start: Docker Compose

Install Docker Desktop (Windows/macOS) or Docker Engine with the Compose plugin
(Linux), start the Docker daemon, then run from the repository root:

```powershell
docker compose up --build
```

Open [http://localhost:5173](http://localhost:5173). To run in the background,
use `docker compose up --build -d`. The Compose stack starts PostgreSQL, the
backend, and an Nginx-served production frontend. PostgreSQL data is kept in the
named `cleared-db` volume across container restarts.

Useful container commands:

```powershell
docker compose ps
docker compose logs -f backend
docker compose logs -f frontend
docker compose down
```

`docker compose down` stops and removes containers but preserves the database
volume. **To intentionally erase the local profile and database**, run
`docker compose down --volumes`; this permanently deletes the Compose database
volume.

The Compose database credentials in [docker-compose.yml](./docker-compose.yml)
are development-only values. Do not reuse them for a deployed database.

To enable runway calculations in Compose, place the latest OurAirports
`runways.csv` in `data/runways.csv`. That directory is mounted read-only and
CSV files there are ignored by Git; the data is not bundled in the repository.

## Local development without Docker

Install Python 3.12, Node.js 20, and npm. Open two terminals at the repository
root.

### Terminal 1: API

PowerShell:

```powershell
Set-Location .\backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pytest ruff
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

If PowerShell prevents virtual-environment activation, either follow your
organization's approved execution policy or invoke the environment directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pytest ruff
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The local backend defaults to SQLite at `backend/cleared.db`; it creates the
database/table on startup. To use another database, set `DATABASE_URL` before
launching Uvicorn, for example:

```powershell
$env:DATABASE_URL = "sqlite:///./cleared.db"
```

For optional runway data, set `OURAIRPORTS_RUNWAYS_CSV` to an absolute path to
the downloaded OurAirports `runways.csv` before starting the API:

```powershell
$env:OURAIRPORTS_RUNWAYS_CSV = (Resolve-Path ..\data\runways.csv).Path
```

### Terminal 2: frontend

```powershell
Set-Location .\frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open [http://localhost:5173](http://localhost:5173). The Vite development
server forwards `/api` requests to `http://localhost:8000`.

### Linux/macOS shell equivalent

```bash
cd backend
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt pytest ruff
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

## First use

1. Open **Minimums & currency** and review the weather limits. The defaults are
   3,000 ft ceiling, 5.0 SM visibility, 20 kt wind, 25 kt gust, 10 kt
   crosswind, and a 10% marginal buffer.
2. Record your flight review and medical dates. Required but unset dates are
   reported as `UNKNOWN`, which prevents a `GO`.
3. Record other dates if they apply to the flight: passenger currency when
   carrying passengers, night currency for night flights with passengers, and
   instrument currency for IFR.
4. Return to **Briefing**, enter departure/destination, select the forecast
   window and flight options, and choose **Check flight**.
5. Review the verdict reasons, all weather checks, timestamps, raw METAR/TAF,
   currency statuses, and warnings. Resolve missing or conflicting data from
   authoritative sources; do not lower personal minimums merely to obtain a
   `GO`.

The browser UI does not store a separate user account. Settings are persisted
in the one local profile row. Do not run this unauthenticated application as a
shared public service.

## API reference

When running the API directly, interactive OpenAPI documentation is available
at [http://localhost:8000/docs](http://localhost:8000/docs).

| Method and path | Purpose |
| --- | --- |
| `GET /api/health` | Liveness response |
| `GET /api/profile` | Read the one pilot profile, creating it with defaults if absent |
| `PUT /api/profile` | Replace minimums and currency dates; validation errors return `422` |
| `POST /api/briefing` | Request weather and evaluate both airports and required currency |

Example briefing request:

```json
{
  "departure": "ORD",
  "destination": "KMDW",
  "window_hours": 2,
  "passengers": false,
  "night": false,
  "ifr": false
}
```

`window_hours` accepts 1–12 and is evaluated from the time the request arrives.
Airport identifiers must be three or four letters; three-letter US identifiers
are prefixed with `K`. A weather-service failure is returned as a briefing with
an `UNABLE TO ASSESS` overall verdict and an explanatory note, rather than a
false `GO`. Individual detail items retain `UNKNOWN` statuses. See
[the API implementation](./backend/app/api.py) and
[schemas](./backend/app/schemas.py) for the exact response and validation
details.

In the Docker setup, access the API through the frontend proxy, e.g.
`http://localhost:5173/api/health`. Only the local-development backend has
port 8000 directly available on the host by default.

## Tests and checks

Backend tests and lint:

```powershell
Set-Location .\backend
python -m pytest
python -m ruff check app tests
```

Frontend production build:

```powershell
Set-Location .\frontend
npm ci
npm run build
```

CI is defined in [`.github/workflows/ci.yml`](./.github/workflows/ci.yml).
For pull requests and pushes to `main`, it runs backend Ruff and pytest, then
installs the frontend from its lockfile and builds it. These tests are focused
checks; they do not constitute complete rule coverage or operational
certification.

## Documentation

- [Architecture and data flow](./docs/ARCHITECTURE.md)
- [Setup, use, and API operation](./docs/USAGE.md)
- [Troubleshooting](./docs/TROUBLESHOOTING.md)
- [AI-tool usage and review practices](./docs/AI-TOOLS.md)

## Optional runway dataset

The app does not download or bundle runway data. Download the OurAirports
`runways.csv` dataset from [ourairports.com/data](https://ourairports.com/data/)
and keep it at `data/runways.csv`. The API reads open runway-end true headings
from `airport_ident`, `le_heading_degT`, and `he_heading_degT`. In Docker
Compose, the data directory is mounted read-only at `/data`; in manual mode,
set `OURAIRPORTS_RUNWAYS_CSV` to the file path. Verify dataset provenance and
freshness yourself. If the file or an airport's runway headings are unavailable,
the briefing shows that it is assuming worst-case crosswind.

## Deployment status

There is no configured Google Cloud/Cloud Run deployment. Deployment requires a
GCP project, billing and APIs enabled, a managed database plan, secrets and
identity configuration, and deployment credentials. The app has no user
authentication, so it must not be exposed publicly with real personal data.

## License and external data

This repository currently has no declared open-source license. Weather data is
requested at runtime from the Aviation Weather Center; Cleared does not store
the returned weather reports in its database.
