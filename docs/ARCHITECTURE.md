# Architecture

## System overview

Cleared is a small, single-pilot web application. The browser handles the form
and presentation; FastAPI validates requests, retrieves weather, invokes
domain rules, and reads/writes the single profile row.

```mermaid
flowchart LR
    Pilot[ Pilot's browser ]
    UI[ React + Vite UI ]
    API[ FastAPI ]
    Eval[ Pure evaluation functions ]
    AWC[ Aviation Weather Center API ]
    DB[(SQL database)]
    Nginx[ Nginx static server and /api proxy ]

    Pilot -->|local dev :5173| UI
    UI -->|/api during local dev| API
    API -->|METAR and TAF requests| AWC
    API --> Eval
    API --> DB
    Pilot -->|Compose :5173| Nginx
    Nginx --> UI
    Nginx -->|/api/*| API
```

The diagram shows the intended request flow. In Compose, Nginx serves the
production bundle and proxies API paths to the backend service. In local
development, Vite serves the UI and proxies API paths to `localhost:8000`.

## Runtime services

| Service | Implementation | Responsibility |
| --- | --- | --- |
| Frontend | React 18, Vite, CSS | Airport/options form, profile settings, verdict and detail cards |
| API | Python 3.12, FastAPI, Pydantic | Input validation, profile endpoints, weather requests, response assembly |
| Domain rules | `backend/app/evaluation.py` | Pure status functions and calendar-month/currency helpers |
| METAR decoder | `backend/app/weather.py` | Identifier normalization, selected METAR-field decoding |
| Database | PostgreSQL 16 in Compose; SQLite by default for local API development | One pilot profile and their manually entered minimums/currency dates |
| Static web server | Nginx in frontend container | Serves compiled frontend assets and forwards `/api/` requests |

Compose binds host port 5173 to the frontend. The backend is exposed only to the
Compose network on port 8000. PostgreSQL listens on the internal network; its
data is stored in the `cleared-db` named volume. Compose waits for the database
health check before starting the API.

## Repository map

```text
backend/
  app/
    api.py            HTTP endpoints, AWC calls, response assembly
    database.py       SQLAlchemy engine/session and startup table creation
    evaluation.py     Pure status and currency helpers
    models.py         SQLAlchemy Profile model
    schemas.py        Pydantic request/response validation
    weather.py        ICAO normalization and METAR parsing
  tests/              Focused evaluation and parsing tests
frontend/
  src/main.jsx        React briefing, results, and profile-settings screens
  src/styles.css      Responsive styles
  vite.config.js      Development proxy
  nginx.conf          Compose static serving and API proxy
.github/workflows/ci.yml
docker-compose.yml
```

## Briefing request flow

1. The browser posts departure, destination, window, and passenger/night/IFR
   options to `POST /api/briefing`.
2. Pydantic checks field types and the 1–12 hour window. The API normalizes
   three-letter US airport identifiers by adding `K`.
3. For each airport, the API requests AWC METAR and TAF JSON, using a ten-second
   timeout per request.
4. If METAR data is missing or the service fails, the airport receives an
   unknown status and a note. Otherwise the METAR raw text is decoded for
   observation timestamp, wind, visibility, ceiling, and a basic flight
   category.
5. The API compares values with the saved profile and calculates currency
   statuses for required items.
6. The overall status is the highest severity among the available checks:
   `GO`, `MARGINAL`, `UNKNOWN`, `NO-GO`.
7. The JSON response includes reasons, warnings, airport detail, currency
   detail, and the safety disclaimer. The UI presents these fields.

AWC data is fetched at request time and is not persisted. The database contains
only the single pilot's profile fields; it does not contain accounts or flight
logs.

## Data model and storage

`Profile` is currently a singleton-by-convention SQLAlchemy row. It contains:

- name;
- minimum ceiling and visibility;
- maximum steady wind, gust, crosswind, and marginal buffer;
- flight review, medical expiry, passenger, night, and instrument dates.

`get_profile` creates a default row when one does not exist. The API does not
currently enforce uniqueness or user identity. SQLite is the local default
(`sqlite:///./cleared.db`, relative to the backend process working directory).
Compose sets `DATABASE_URL` to PostgreSQL. SQLAlchemy creates tables at API
startup; there are no Alembic migrations yet.

## Decision behavior in this version

- Ceiling below the configured minimum is `NO-GO`; from the minimum through the
  upper marginal-buffer boundary it is `MARGINAL`.
- Visibility below the configured minimum is `NO-GO`; exactly at the minimum
  and through the buffer is `MARGINAL`.
- Wind, gust, and calculated-assumption crosswind above a maximum are `NO-GO`;
  values within the configured lower buffer are `MARGINAL`.
- Missing required weather is `UNKNOWN`.
- METARs older than 90 minutes contribute `UNKNOWN`.
- Required unset currency is `UNKNOWN`; expired required currency is `NO-GO`;
  currency expiring within 30 days is a warning.
- Passenger, night, and instrument currency are conditional on request options.
  Flight review and medical are always checked.

`evaluation.py` intentionally contains no database, network, or current-clock
access. The API supplies current dates and the values to evaluate.

## Boundaries and limitations

This implementation is a prototype, not an aviation decision authority:

- The selected `window_hours` is validated but is not yet applied to TAF
  forecast groups. TAF is displayed as raw text only.
- Runway data is not loaded, so no runway-end/headwind calculation occurs.
  Crosswind uses a conservative peak-wind assumption and reports that
  limitation.
- METAR decoding is a small parser, not a complete METAR standard
  implementation. New or unusual formats can yield unknown or incorrect
  decoded values; compare with the raw report.
- `UNKNOWN` is currently the API label where the product requirements call for
  “UNABLE TO ASSESS.”
- Currency rules are simplified and manually entered; no logbook, certificate
  class, age-based medical calculation, or non-US regulatory support exists.
- There is no authentication, authorization, CSRF strategy, rate limiting, or
  multi-user isolation. CORS is limited to the two local development origins.
- Compose credentials are for local development only. No Cloud Run deployment
  is configured.

## Extension points

Add TAF group parsing and time-window filtering in a dedicated weather module,
then feed only the stated forecast fields into pure evaluation functions.
Runway-aware crosswind should use a verified runway dataset and true headings
consistent with AWC wind directions. Persistent schema evolution should use
migrations before adding profile fields or multi-user storage.
