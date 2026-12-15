import asyncio
import csv
import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.evaluation import (
    VERDICT_GO,
    VERDICT_NO_GO,
    VERDICT_UNKNOWN,
    add_days,
    add_months,
    currency_status,
    evaluate_weather_conditions,
    worst,
)
from app.models import Profile
from app.schemas import BriefingRequest, ProfileOut, ProfileUpdate
from app.weather import load_runway_headings, normalize_icao, parse_metar, parse_taf

router = APIRouter()
logger = logging.getLogger(__name__)
DISCLAIMER = "Cleared is a planning aid only. It does not replace an official weather briefing, and the pilot in command is solely responsible for the decision to fly."
WEATHER_TIMEOUT_SECONDS = 10.0
VERDICT_LABELS = {VERDICT_UNKNOWN: "UNABLE TO ASSESS"}


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_profile(db: Session) -> Profile:
    profile = db.query(Profile).first()
    if profile is None:
        profile = Profile()
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


def profile_minimums(profile: Profile) -> dict[str, Any]:
    return {
        "min_ceiling_ft": profile.min_ceiling_ft,
        "min_visibility_sm": float(profile.min_visibility_sm),
        "max_wind_kt": profile.max_wind_kt,
        "max_gust_kt": profile.max_gust_kt,
        "max_crosswind_kt": profile.max_crosswind_kt,
        "marginal_buffer_pct": profile.marginal_buffer_pct,
    }


def _raw_report(row: dict | None, key: str) -> str | None:
    if not row:
        return None
    value = row.get(key)
    return value.strip() if isinstance(value, str) and value.strip() else None


def _observation_time(row: dict | None, raw_metar: str | None, now: datetime) -> datetime | None:
    if row:
        value = row.get("obsTime")
        if isinstance(value, (int, float)):
            try:
                return datetime.fromtimestamp(value, tz=UTC)
            except (OverflowError, OSError, ValueError):
                return None
        if isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value)
                return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
            except ValueError:
                pass
    if raw_metar:
        parsed_time = parse_metar(raw_metar, now)["observation_time"]
        if parsed_time:
            return datetime.fromisoformat(parsed_time)
    return None


async def fetch_weather(
    icao: str,
    kind: str,
    client: httpx.AsyncClient,
) -> tuple[list[dict], str | None]:
    url = f"https://aviationweather.gov/api/data/{kind}"
    try:
        response = await client.get(url, params={"ids": icao, "format": "json"})
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, list):
            logger.warning("Weather service returned an unexpected %s response for %s", kind, icao)
            return [], f"Weather service returned an unexpected {kind.upper()} response for {icao}"
        rows = [row for row in data if isinstance(row, dict)]
        if not rows:
            logger.warning("Weather service returned no %s report for %s", kind, icao)
            return [], f"No {kind.upper()} report was returned for {icao}"
        return rows, None
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Weather request failed for %s (%s): %s", icao, kind, exc)
        return [], f"Weather service unavailable for {icao} ({kind.upper()})"


def _runway_data(icao: str) -> tuple[list[dict], str | None]:
    csv_path = os.getenv("OURAIRPORTS_RUNWAYS_CSV")
    if not csv_path:
        return [], "Runway data unavailable: worst-case crosswind assumed."
    try:
        headings = load_runway_headings(csv_path, icao)
    except (csv.Error, OSError, UnicodeError, ValueError) as exc:
        logger.warning("Could not read runway data for %s from %s: %s", icao, csv_path, exc)
        return [], "Runway data could not be read: worst-case crosswind assumed."
    if not headings:
        return [], f"No open runway headings found for {icao}: worst-case crosswind assumed."
    return headings, None


def _evaluate_current_weather(
    icao: str,
    row: dict | None,
    minimums: dict,
    runways: list[dict],
    now: datetime,
) -> tuple[dict, list[str], list[str]]:
    raw = _raw_report(row, "rawOb") or _raw_report(row, "raw_text")
    decoded = parse_metar(raw, now) if raw else {}
    evaluation = evaluate_weather_conditions(decoded, minimums, runways, strict=True)
    checks = evaluation["checks"]
    reasons = [f"{icao}: {reason}" for reason in evaluation["reasons"]]
    warnings = []

    observation_time = _observation_time(row, raw, now)
    if observation_time is None:
        freshness_status = VERDICT_UNKNOWN
        age_minutes = None
        freshness_reason = f"{icao}: METAR observation time is missing or unparseable"
    else:
        age_minutes = round((now - observation_time).total_seconds() / 60)
        if age_minutes > 90:
            freshness_status = VERDICT_UNKNOWN
            freshness_reason = f"{icao}: METAR is {age_minutes} minutes old (maximum age 90 minutes)"
            warnings.append(freshness_reason)
        elif age_minutes < -5:
            freshness_status = VERDICT_UNKNOWN
            freshness_reason = f"{icao}: METAR observation time is unexpectedly in the future"
        else:
            freshness_status = VERDICT_GO
            freshness_reason = None

    checks.append({
        "item": "METAR freshness",
        "actual": age_minutes,
        "limit": 90,
        "status": freshness_status,
        "reason": freshness_reason,
        "unit": "minutes",
    })
    if freshness_reason:
        reasons.append(freshness_reason)
    statuses = [evaluation["status"], freshness_status]
    runway_note = next(
        (check.get("note") for check in checks if check["item"] == "Crosswind"),
        None,
    )
    if runway_note:
        warnings.append(f"{icao}: {runway_note}")
    return {
        "raw_metar": raw,
        "decoded": decoded,
        "checks": checks,
        "status": worst(statuses),
        "reasons": reasons,
        "warnings": warnings,
        "runway_note": runway_note,
    }, reasons, warnings


def _serialize_period(period: dict, minimums: dict, runways: list[dict]) -> dict:
    strict = period["type"] in {"BASE", "FM", "BECMG prevailing"}
    evaluation = evaluate_weather_conditions(
        period["conditions"],
        minimums,
        runway_headings=runways,
        strict=strict,
    )
    return {
        "type": period["type"],
        "start": period["start"].isoformat(),
        "end": period["end"].isoformat(),
        "raw": period["raw"],
        "decoded": period["conditions"],
        "status": evaluation["status"],
        "checks": evaluation["checks"],
        "reasons": evaluation["reasons"],
    }


@router.get("/api/health")
def health():
    return {"status": "ok"}


@router.get("/api/profile", response_model=ProfileOut)
def read_profile(db: Session = Depends(get_db)):
    return ProfileOut.model_validate(get_profile(db))


@router.put("/api/profile", response_model=ProfileOut)
def update_profile(update: ProfileUpdate, db: Session = Depends(get_db)):
    profile = get_profile(db)
    for field, value in update.model_dump().items():
        setattr(profile, field, value)
    db.commit()
    db.refresh(profile)
    return ProfileOut.model_validate(profile)


@router.post("/api/briefing")
async def briefing(request: BriefingRequest, db: Session = Depends(get_db)):
    try:
        departure = normalize_icao(request.departure)
        destination = normalize_icao(request.destination)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    profile = get_profile(db)
    minimums = profile_minimums(profile)
    now = datetime.now(UTC)
    window_end = now + timedelta(hours=request.window_hours)
    airports = [departure, destination]
    weather_data: dict[tuple[str, str], tuple[list[dict], str | None]] = {}

    async with httpx.AsyncClient(timeout=WEATHER_TIMEOUT_SECONDS) as client:
        results = await asyncio.gather(
            *(fetch_weather(icao, kind, client) for icao in airports for kind in ("metar", "taf"))
        )
    for key, result in zip(
        ((icao, kind) for icao in airports for kind in ("metar", "taf")),
        results,
        strict=True,
    ):
        weather_data[key] = result

    airport_details = []
    all_statuses = []
    all_reasons = []
    all_warnings = []

    for icao in airports:
        metar_rows, metar_error = weather_data[(icao, "metar")]
        taf_rows, taf_error = weather_data[(icao, "taf")]
        metar_row = metar_rows[0] if metar_rows else None
        runway_headings, runway_error = _runway_data(icao)

        current, current_reasons, current_warnings = _evaluate_current_weather(
            icao,
            metar_row,
            minimums,
            runway_headings,
            now,
        )
        airport_statuses = [current["status"]]
        airport_reasons = list(current_reasons)
        airport_warnings = list(current_warnings)
        airport_note_parts = []
        if metar_error:
            current["status"] = VERDICT_UNKNOWN
            airport_statuses.append(VERDICT_UNKNOWN)
            airport_reasons.append(f"{icao}: {metar_error}")
            airport_note_parts.append(metar_error)
        if runway_error:
            airport_note_parts.append(runway_error)

        taf_raws = [
            raw for row in taf_rows
            if (raw := _raw_report(row, "rawTAF") or _raw_report(row, "raw_text"))
        ]
        raw_taf = "\n".join(taf_raws) or None
        taf_periods = []
        if taf_error or not raw_taf:
            reason = f"{icao}: {taf_error or 'TAF report is missing'}"
            airport_statuses.append(VERDICT_UNKNOWN)
            airport_reasons.append(reason)
            airport_note_parts.append(reason)
        else:
            taf = parse_taf(raw_taf, now)
            overlapping_periods = [
                period for period in taf["periods"]
                if period["end"] > now and period["start"] < window_end
            ]
            taf_periods = [
                _serialize_period(period, minimums, runway_headings)
                for period in overlapping_periods
            ]
            if taf["valid_from"] is None or taf["valid_to"] is None or not overlapping_periods:
                reason = f"{icao}: no parseable TAF period overlaps the selected {request.window_hours}-hour window"
                airport_statuses.append(VERDICT_UNKNOWN)
                airport_reasons.append(reason)
                airport_note_parts.append(reason)
            else:
                if taf["valid_from"] > now or taf["valid_to"] < window_end:
                    reason = f"{icao}: TAF does not cover the complete selected forecast window"
                    airport_statuses.append(VERDICT_UNKNOWN)
                    airport_reasons.append(reason)
                    airport_note_parts.append(reason)
                for period in taf_periods:
                    airport_statuses.append(period["status"])
                    airport_reasons.extend(
                        f"{icao} {period['type']}: {reason}"
                        for reason in period["reasons"]
                    )

        airport_status = worst(airport_statuses)
        all_statuses.append(airport_status)
        all_reasons.extend(airport_reasons)
        all_warnings.extend(airport_warnings)
        airport_details.append({
            "airport": icao,
            "status": airport_status,
            "raw_metar": current["raw_metar"],
            "raw_taf": raw_taf,
            "decoded": current["decoded"],
            "checks": current["checks"],
            "taf_periods": taf_periods,
            "note": " ".join(dict.fromkeys(airport_note_parts)) or current["runway_note"],
        })

    today = now.date()
    review_expiry = add_months(profile.flight_review_date, 24) if profile.flight_review_date else None
    passenger_expiry = add_days(profile.passenger_currency_date, 90) if profile.passenger_currency_date else None
    night_expiry = add_days(profile.night_currency_date, 90) if profile.night_currency_date else None
    instrument_expiry = add_months(profile.ifr_currency_date, 6) if profile.ifr_currency_date else None
    currency_items = [
        currency_status("Flight review", review_expiry, today, True),
        currency_status("Medical", profile.medical_expiry, today, True),
        currency_status("Passenger currency", passenger_expiry, today, request.passengers),
        currency_status("Night currency", night_expiry, today, request.night and request.passengers),
        currency_status("Instrument currency", instrument_expiry, today, request.ifr),
    ]

    currency_statuses = []
    for item in currency_items:
        if item["status"] == "EXPIRED":
            currency_statuses.append(VERDICT_NO_GO)
            all_reasons.append(item["reason"])
        elif item["status"] == "UNKNOWN":
            currency_statuses.append(VERDICT_UNKNOWN)
            all_reasons.append(item["reason"])
        elif item["status"] == "DUE SOON":
            all_warnings.append(item["reason"])

    verdict = worst(all_statuses + currency_statuses)
    return {
        "verdict": VERDICT_LABELS.get(verdict, verdict),
        "reasons": all_reasons,
        "warnings": all_warnings,
        "airport_details": airport_details,
        "currency_items": currency_items,
        "disclaimer": DISCLAIMER,
    }
