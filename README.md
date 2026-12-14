# Cleared

Cleared is a single-pilot preflight planning app for combining US airport weather, personal minimums, and currency. It has a FastAPI backend, a React/Vite frontend, and PostgreSQL for local containerized development.

## Features

- Retrieves METAR and TAF data from the Aviation Weather Center.
- Compares decoded weather against editable personal minimums.
- Tracks flight review, medical, passenger, night, and instrument currency.
- Returns a combined briefing verdict and plain-language reasons.

This MVP is not a substitute for an official briefing. TAF forecast-period evaluation and runway-based crosswind calculations are not yet implemented; verify weather and currency independently before every flight.

## Run locally

```bash
docker compose up --build
```

Open http://localhost:5173.

## Development

Backend:

```bash
cd backend
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

Tests:

```bash
cd backend
pytest
ruff check app tests
```

## Continuous integration

The GitHub Actions workflow runs the backend lint and test suite, then installs frontend dependencies from the lockfile and builds the production bundle on pull requests and pushes to `main`.

## API

- `GET /api/health` — liveness check
- `GET /api/profile` and `PUT /api/profile` — read and update minimums/currency
- `POST /api/briefing` — evaluate departure and destination

The API docs are available at `/docs` when the backend is running.

## Deployment

No Google Cloud deployment is configured for this repository yet. A Cloud Run deployment requires a Google Cloud project, enabled billing and APIs, and deployment credentials. Do not expose this unauthenticated, single-pilot MVP publicly with real personal data.

Cleared is a planning aid only. It does not replace an official weather briefing, and the pilot in command is solely responsible for the decision to fly.
