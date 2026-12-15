# Troubleshooting

Start by identifying the run mode (Docker Compose or manual), then check the
service logs and health endpoint. Do not interpret an error, missing report,
`UNKNOWN` check, or `UNABLE TO ASSESS` verdict as evidence that conditions are
safe.

## Docker Compose

### `docker compose` cannot connect to Docker

Typical message: it cannot connect to the Docker API or Docker Desktop engine.

1. Start Docker Desktop (or the Docker Engine service).
2. Wait for the daemon to report ready.
3. From the repository root, run `docker info`.
4. Retry `docker compose up --build`.

The Compose file assumes the Linux container engine is available.

### Frontend does not load at `localhost:5173`

Check:

```powershell
docker compose ps
docker compose logs --tail 100 frontend
docker compose logs --tail 100 backend
```

Confirm the frontend container is running and port 5173 is not already occupied.
If another process owns the port, stop that specific process or change the
published host port in `docker-compose.yml`, then open the new port.

### API unavailable behind the UI

Check that all three services are healthy/running:

```powershell
docker compose ps
docker compose logs -f db
docker compose logs -f backend
```

The backend waits for PostgreSQL's health check. Test
`http://localhost:5173/api/health`. In Compose, port 8000 is internal; testing
`http://localhost:8000` from the host will not work unless the compose file is
intentionally changed to publish it.

### Profile seems to reset

Compose should retain database state in the named `cleared-db` volume. Check
that you are restarting the same Compose project and did not run
`docker compose down --volumes`. That command deletes the database volume.

Manual mode stores SQLite relative to the backend process working directory.
Always start the API from `backend` to consistently use `backend/cleared.db`.
Changing the working directory or setting `DATABASE_URL` points it elsewhere.

## Manual development

### `py -3.12` cannot find Python

Install Python 3.12 and ensure the Python launcher recognizes it:

```powershell
py -0p
```

The CI job uses Python 3.12. If using another version locally, environment
differences can expose dependency or SQLAlchemy compatibility problems.

### PowerShell refuses to activate `.venv`

Use your organization's allowed execution policy, or skip activation and call
the environment executable directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pytest ruff
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### Port 8000 or 5173 is already in use

Find the listening process, stop that specific process if appropriate, or
choose another port. If you change Vite's port, update the Vite config/CORS
origins consistently; the API currently allows only
`http://localhost:5173` and `http://127.0.0.1:5173`.

### Frontend shows a network error or API proxy error

1. Start the backend first and check `http://localhost:8000/api/health`.
2. Start the Vite server and use its printed URL.
3. Check `frontend/vite.config.js` points `/api` to the backend address.
4. Inspect the browser's Network tab and the backend terminal for details.

### Python module import errors

Run the API from the `backend` directory after installing its requirements:

```powershell
Set-Location .\backend
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

For tests, run `python -m pytest` from `backend`; the test `conftest.py` adds
that directory to the import path.

## Briefing results

### Result is `NO-GO`

Read each reason and each airport's check table. The overall result is the
strictest status from either airport and required currency. Verify the raw
METAR and your saved limits. Do not edit minimums simply to make the status
change.

### Overall verdict is `UNABLE TO ASSESS`

Possible causes include:

- flight review or medical date not entered;
- an applicable passenger, night, or instrument date is missing;
- METAR/TAF data is unavailable, unparseable, or has no period overlapping the
  selected window;
- a METAR observation time is missing or older than 90 minutes;
- the TAF does not cover the complete selected forecast window.

`UNABLE TO ASSESS` is the overall verdict label. Individual failed or
incomplete weather/currency checks use `UNKNOWN`. Use official sources to
verify missing information.

### Weather service returns no report or fails

Check internet access and try the briefing again. The backend logs identify the
airport and METAR/TAF request that failed. The four calls for two airports are
made concurrently, each with a ten-second timeout. An AWC failure returns a
briefing with unknown weather and a note rather than a false `GO`. A successful
HTTP status does not mean every report was available.

### METAR/TAF looks different from the values

Raw reports are included so the pilot can compare them. This decoder handles
selected common patterns, not the complete METAR/TAF standards. Unrecognized or
missing elements must be treated cautiously. Only TAF periods that overlap
request time through the selected window are evaluated; temporary/probability
groups check only fields they state. The window does not accept a future planned
departure time.

### Crosswind seems too conservative

If runway headings are not configured, the current implementation reports a
worst-case assumption from the steady wind/gust peak instead of calculating
wind across a selected runway. To enable runway lookup, place OurAirports
`runways.csv` at `data/runways.csv` for Compose or set
`OURAIRPORTS_RUNWAYS_CSV` to an absolute path for manual mode. Check dataset
freshness, runway selection, and aircraft limits independently.

If the backend log says the runway CSV could not be read, verify the path,
permissions, CSV header names, and that the file is mounted into the backend
container at `/data/runways.csv`.

### Saving settings fails with `422`

Check that all numeric minimums are within the API's allowed bounds and dates
are valid ISO calendar dates (`YYYY-MM-DD`). Empty dates should be left unset.
The supported field ranges are in `backend/app/schemas.py`.

## Build, tests, and CI

### `npm ci` fails

Run it from `frontend`, ensure Node.js 20/npm are installed, and check network
access. `npm ci` uses `frontend/package-lock.json`; it will fail if the manifest
and lockfile disagree.

### Frontend build fails

Run from `frontend`:

```powershell
npm ci
npm run build
```

Read the first reported Vite/JavaScript error. The CI workflow currently
validates the production build; it does not run the frontend `lint` script.
The `lint` script currently has no ESLint configuration file, so it is not a
supported check yet.

### Backend lint or tests fail

Run from `backend`:

```powershell
python -m pip install -r requirements.txt pytest ruff
python -m ruff check app tests
python -m pytest -vv
```

Compare with the Python 3.12 version used in GitHub Actions. A failed
test should include the first assertion failure and its traceback. The API
tests mock AWC responses; they do not prove live AWC availability or complete
aviation rule coverage.

### CI fails on GitHub

Open the failing Actions job and inspect its first error. The backend job
installs requirements, runs Ruff, then pytest. The frontend job uses Node 20,
`npm ci`, and `npm run build`. Reproduce the failing job's commands locally
from the corresponding `backend` or `frontend` directory.

## Ask for help with useful diagnostics

Include:

- whether you used Docker or manual mode;
- operating system and Python/Node versions;
- exact command and the full relevant error text;
- `docker compose ps` and a bounded `docker compose logs --tail 100 <service>`
  output when using Docker;
- whether `/api/health` works and whether weather requests are failing.

Do not include credentials, tokens, private personal data, or sensitive flight
records in a bug report. Raw weather may contain operational context; redact it
when necessary.
