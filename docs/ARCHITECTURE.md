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
    weather.py        ICAO normalization, METAR/TAF parsing, optional runway CSV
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
3. The API requests METAR and TAF JSON for both airports concurrently, using a
   ten-second timeout per request.
4. If a METAR is missing or its request fails, its checks are unknown with a
   visible reason. Otherwise the raw METAR is decoded for observation
   timestamp, wind, visibility, sky/ceiling, and a basic flight category.
5. TAF groups are parsed and only periods overlapping request time through the
   selected 1–12-hour window are evaluated. Temporary/probability groups are
   evaluated only for fields they explicitly report.
6. If `OURAIRPORTS_RUNWAYS_CSV` points to a valid OurAirports `runways.csv`,
   open runway-end true headings are used to find the runway end with the
   lowest peak crosswind and report its headwind/tailwind. Missing runway data
   or variable wind uses a worst-case crosswind assumption.
7. The API compares weather with the saved profile, checks METAR age, and
   calculates the required currency statuses.
8. The overall result is the highest severity:
   `GO`, `MARGINAL`, `UNKNOWN`, `NO-GO`. The public overall label for
   `UNKNOWN` is `UNABLE TO ASSESS`.
9. The JSON response includes reasons, warnings, airport checks, overlapping
   TAF period details, currency details, and the safety disclaimer.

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
- Missing/unparseable observation times contribute `UNKNOWN`.
- A selected window with missing TAF, unparsable TAF dates, or TAF coverage gaps
  contributes `UNKNOWN`.
- Only TAF forecast groups overlapping the request-time window are returned
  and evaluated. `TEMPO`, `BECMG`, and `PROB` groups check only their stated
  fields; prevailing groups also need the required weather fields to be
  reported.
- Crosswind uses the peak of steady wind and reported gust. When a runway CSV
  is configured, the candidate runway end with the lowest peak crosswind is
  selected. Otherwise or with variable wind, the peak is assumed as
  worst-case crosswind.
- Required unset currency is `UNKNOWN`; expired required currency is `NO-GO`;
  currency expiring within 30 days is a warning.
- Passenger, night, and instrument currency are conditional on request options.
  Flight review and medical are always checked.

`evaluation.py` intentionally contains no database, network, or current-clock
access. The API supplies current dates and the values to evaluate. The overall
severity ranking is internal; the API translates aggregate `UNKNOWN` to the
public label `UNABLE TO ASSESS`.

## Boundaries and limitations

This implementation is a prototype, not an aviation decision authority:

- A forecast window starts when the briefing request is received. The request
  does not accept a planned takeoff timestamp or route segment times.
- Runway data is optional and is not included in the repository. Without a
  valid local dataset, runway-based wind is not calculated and the UI surfaces
  the worst-case assumption.
- METAR decoding is a small parser, not a complete METAR standard
  implementation. New or unusual formats can yield unknown or incorrect
  decoded values; compare with the raw report. `CAVOK` visibility is treated as
  a lower bound and ceiling is unknown because CAVOK cannot establish any
  arbitrary personal ceiling minimum.
- The UI displays overall unknown results as `UNABLE TO ASSESS`; the API
  returns that exact string for the aggregate verdict while retaining
  `UNKNOWN` for individual checks.
- Currency rules are simplified and manually entered; no logbook, certificate
  class, age-based medical calculation, or non-US regulatory support exists.
- There is no authentication, authorization, CSRF strategy, rate limiting, or
  multi-user isolation. CORS is limited to the two local development origins.
- Compose credentials are for local development only. No Cloud Run deployment
  is configured.

## Extension points

TAF parsing and optional runway lookup are implemented in `weather.py`; keep
their pure parsing/calculation boundaries separate from HTTP and persistence.
Future work includes planned-departure-time and route-segment weather, using a
verified runway dataset and true headings consistent with AWC wind directions.
Persistent schema evolution should use migrations before adding profile fields
or multi-user storage.
