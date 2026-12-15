# Setup and usage guide

This guide covers the complete local workflow. For an overview of the
components, see [Architecture](./ARCHITECTURE.md); for errors, see
[Troubleshooting](./TROUBLESHOOTING.md).

## Prerequisites

### Docker option

- Docker Desktop on Windows/macOS, or Docker Engine plus the Compose plugin on
  Linux.
- Docker daemon running.
- Free host port 5173.
- Optional: OurAirports `runways.csv` if you want runway-based crosswind
  calculation.

### Manual development option

- Python 3.12.
- Node.js 20 and npm.
- Free host ports 5173 and 8000.
- Internet access for package installation and AWC weather requests.

The GitHub Actions workflow uses Python 3.12 and Node.js 20.

## Docker Compose workflow

From the repository root:

```powershell
docker compose up --build
```

Wait until PostgreSQL is healthy and the frontend is serving, then open
`http://localhost:5173`. To detach:

```powershell
docker compose up --build -d
docker compose ps
docker compose logs -f backend
```

The Compose network is private to Docker. Use
`http://localhost:5173/api/health` for the API health check through Nginx. API
port 8000 and the PostgreSQL port are not published to the host.

To supply optional runway data, download OurAirports `runways.csv` and place it
at `data/runways.csv` before starting Compose. The folder is mounted read-only
inside the backend at `/data`; the app reads open runway-end true headings.
The CSV is not bundled or tracked by Git.

Stop without deleting profile data:

```powershell
docker compose down
```

Delete containers **and** the local database volume (destructive):

```powershell
docker compose down --volumes
```

## Manual development workflow

Run the API and frontend in separate terminal windows.

### API (PowerShell)

```powershell
Set-Location .\backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt pytest ruff
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

When you omit `DATABASE_URL`, the API uses a SQLite file named `cleared.db`
relative to the backend working directory. Tables are initialized on startup.
The profile survives restarting the API as long as that file is retained.

For optional runway data, set an absolute path before starting Uvicorn:

```powershell
$env:OURAIRPORTS_RUNWAYS_CSV = (Resolve-Path ..\data\runways.csv).Path
```

### Frontend (PowerShell)

```powershell
Set-Location .\frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open `http://localhost:5173`. Vite forwards requests under `/api` to
`http://localhost:8000`.

### Verify the API

In a third PowerShell window:

```powershell
Invoke-RestMethod http://localhost:8000/api/health
Invoke-RestMethod http://localhost:8000/api/profile
```

The local API's OpenAPI UI is at `http://localhost:8000/docs`.

## Set up a profile

On the UI, open **Minimums & currency**. Choose your own conservative limits
and dates; do not treat defaults as a recommendation. Select **Save settings**.
The settings are written to the single profile row and should still be there
after a page reload or service restart.

Alternatively, update the profile from PowerShell:

```powershell
$profile = @{
  name = "Pilot"
  min_ceiling_ft = 3000
  min_visibility_sm = 5.0
  max_wind_kt = 20
  max_gust_kt = 25
  max_crosswind_kt = 10
  marginal_buffer_pct = 10
  flight_review_date = "2026-03-15"
  medical_expiry = "2027-01-31"
  passenger_currency_date = "2026-12-01"
  night_currency_date = $null
  ifr_currency_date = $null
} | ConvertTo-Json

Invoke-RestMethod `
  -Uri http://localhost:8000/api/profile `
  -Method Put `
  -ContentType "application/json" `
  -Body $profile
```

Use dates from actual pilot records. The example dates are placeholders only.

## Run a briefing

In the UI:

1. Enter a departure and destination, e.g. `ORD` and `KMDW`.
2. Choose a forecast window from 1 to 12 hours. The window starts at request
   time; the MVP has no planned departure time input.
3. Select passenger, night, and/or IFR options that match the planned flight.
4. Submit, then inspect the overall verdict and reasons, each airport's
   decoded checks, raw weather, and currency panel.

Equivalent direct request in PowerShell:

```powershell
$briefing = @{
  departure = "ORD"
  destination = "KMDW"
  window_hours = 2
  passengers = $false
  night = $false
  ifr = $false
} | ConvertTo-Json

Invoke-RestMethod `
  -Uri http://localhost:8000/api/briefing `
  -Method Post `
  -ContentType "application/json" `
  -Body $briefing
```

If using Compose, call the proxied API at
`http://localhost:5173/api/briefing`. A successful HTTP response can still
contain `UNABLE TO ASSESS` when required weather is missing, malformed, stale,
or outside the TAF validity window. This is intentional fail-cautious behavior,
not an assessment that conditions are safe.

## Forecast and runway checks

The backend fetches METAR and TAF reports for both airports concurrently. Each
weather HTTP call has a ten-second timeout. It evaluates METAR conditions plus
TAF periods overlapping request time through the selected forecast end. TAF
groups that do not overlap this window are not evaluated. For TEMPO, BECMG, and
PROB groups, only fields actually stated in the group are checked; unstated
fields are not treated as clear.

Runway-aware crosswind is optional. When an OurAirports `runways.csv` path is
configured, the API calculates crosswind from steady wind/gust against each
open runway end and selects the end with the lowest peak crosswind. Otherwise,
or if the wind is variable, the peak wind/gust is treated as worst-case
crosswind and the briefing explains the assumption. The dataset is not
downloaded automatically; see [README's runway section](../README.md#optional-runway-dataset).

## Read statuses

The most severe status from weather and required currency determines the
overall verdict. Severity order:

1. `GO`
2. `MARGINAL`
3. `UNKNOWN`
4. `NO-GO`

`MARGINAL` means a known value is at/near a configured threshold. `UNKNOWN`
means required information is absent, unparseable, or stale. In this version,
the aggregate API/UI label is `UNABLE TO ASSESS`; individual check statuses
remain `UNKNOWN`.

Currency requirements are flight-option dependent:

- flight review and medical are always required;
- passenger currency is required with passengers;
- night currency is required at night when passengers are carried;
- instrument currency is required for IFR.

Currency expiring within 30 days creates a warning, not by itself a blocking
status. Unset required dates are unknown; expired required flight review or
medical are no-go.

## Run checks locally

Backend:

```powershell
Set-Location .\backend
python -m pytest
python -m ruff check app tests
```

Frontend:

```powershell
Set-Location .\frontend
npm ci
npm run build
```

CI runs those backend checks and the frontend production build. It does not
currently run a frontend ESLint check.

## Configuration and persistence

| Setting | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./cleared.db` | SQLAlchemy URL; Compose overrides it to point at PostgreSQL |
| `OURAIRPORTS_RUNWAYS_CSV` | unset locally; `/data/runways.csv` in Compose | Optional path to the OurAirports runway-end heading CSV |

No weather reports are saved by the app. In manual mode, the SQLite file is
local to the backend directory. In Compose, profile data is stored in the
`cleared-db` named volume. Protect the host and Docker volume like other
personal data.

## Current API routes

| Route | Request/response |
| --- | --- |
| `GET /api/health` | `{"status":"ok"}` when the API is live |
| `GET /api/profile` | Profile fields, with defaults inserted on first read |
| `PUT /api/profile` | Full profile update; invalid ranges/dates return `422` |
| `POST /api/briefing` | Departure, destination, window, and flight flags; returns verdict and detail |

Detailed schemas are served by FastAPI at `/openapi.json` and `/docs` when the
API port is available directly.

## Scope and known gaps

The forecast window starts at request time, not a planned departure time.
Weather decoding covers selected report patterns, not the entire METAR/TAF
standard. `CAVOK` cannot prove an arbitrary ceiling minimum, so its ceiling
remains unknown. Runway data is optional and its provenance/freshness is the
operator's responsibility. For all flight planning, check official briefing
sources and applicable rules separately.
