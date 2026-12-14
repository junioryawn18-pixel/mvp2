from datetime import UTC, date, datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.evaluation import (
    VERDICT_GO,
    VERDICT_NO_GO,
    VERDICT_UNKNOWN,
    add_months,
    ceiling_status,
    currency_status,
    lower_limit_status,
    upper_limit_status,
    worst,
)
from app.models import Profile
from app.schemas import BriefingRequest, ProfileOut, ProfileUpdate
from app.weather import normalize_icao, parse_metar

router = APIRouter()
DISCLAIMER = "Cleared is a planning aid only. It does not replace an official weather briefing, and the pilot in command is solely responsible for the decision to fly."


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


@router.get("/api/health")
def health():
    return {"status": "ok"}


@router.get("/api/profile", response_model=ProfileOut)
def read_profile(db: Session = Depends(get_db)):
    profile = get_profile(db)
    return ProfileOut.model_validate(profile)


@router.put("/api/profile", response_model=ProfileOut)
def update_profile(update: ProfileUpdate, db: Session = Depends(get_db)):
    profile = get_profile(db)
    for field, value in update.model_dump().items():
        setattr(profile, field, value)
    db.commit()
    db.refresh(profile)
    return ProfileOut.model_validate(profile)


async def fetch_weather(icao: str, kind: str) -> tuple[list[dict], str | None]:
    url = f"https://aviationweather.gov/api/data/{kind}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url, params={"ids": icao, "format": "json"})
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, list) or not data:
                return [], f"No {kind.upper()} observation was returned for {icao}"
            return data, None
    except Exception as exc:
        return [], f"Weather service unreachable for {icao}: {type(exc).__name__}"


@router.post("/api/briefing")
async def briefing(request: BriefingRequest, db: Session = Depends(get_db)):
    try:
        departure = normalize_icao(request.departure)
        destination = normalize_icao(request.destination)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    profile = get_profile(db)
    airport_details = []
    all_statuses = []
    all_reasons = []
    all_warnings = []

    for icao in (departure, destination):
        metar_rows, metar_error = await fetch_weather(icao, "metar")
        taf_rows, taf_error = await fetch_weather(icao, "taf")
        if metar_error or not metar_rows:
            airport_details.append({
                "airport": icao,
                "raw_metar": None,
                "raw_taf": "\n".join(row.get("rawTAF", row.get("rawOb", "")) for row in taf_rows) if taf_rows else None,
                "decoded": {},
                "checks": [],
                "taf_periods": [],
                "note": metar_error or "No METAR observation was returned",
            })
            all_statuses.append(VERDICT_UNKNOWN)
            all_reasons.append(f"{icao}: weather observation unavailable")
            continue

        raw = metar_rows[0].get("rawOb") or metar_rows[0].get("raw_text") or ""
        parsed = parse_metar(raw)
        checks = []
        statuses = []
        reasons = []

        observed_at = parsed["observation_time"]
        if observed_at:
            try:
                observed_dt = datetime.fromisoformat(observed_at)
                age_minutes = (datetime.now(UTC) - observed_dt).total_seconds() / 60
                if age_minutes > 90:
                    statuses.append(VERDICT_UNKNOWN)
                    stale_reason = f"METAR observation is {int(age_minutes)} minutes old"
                    reasons.append(stale_reason)
                    all_warnings.append(f"{icao}: {stale_reason}")
            except (TypeError, ValueError):
                statuses.append(VERDICT_UNKNOWN)
                reasons.append("METAR observation time is unparseable")

        status, reason = ceiling_status(parsed["ceiling"], profile.min_ceiling_ft, profile.marginal_buffer_pct)
        statuses.append(status)
        checks.append({"item": "Ceiling", "actual": parsed["ceiling"], "limit": profile.min_ceiling_ft, "status": status, "reason": reason})
        if reason:
            reasons.append(reason)

        status, reason = lower_limit_status(parsed["visibility"], float(profile.min_visibility_sm), profile.marginal_buffer_pct, "Visibility")
        statuses.append(status)
        checks.append({"item": "Visibility", "actual": parsed["visibility"], "limit": float(profile.min_visibility_sm), "status": status, "reason": reason})
        if reason:
            reasons.append(reason)

        status, reason = upper_limit_status(parsed["wind_speed"], profile.max_wind_kt, profile.marginal_buffer_pct, "Wind")
        statuses.append(status)
        checks.append({"item": "Wind", "actual": parsed["wind_speed"], "limit": profile.max_wind_kt, "status": status, "reason": reason})
        if reason:
            reasons.append(reason)

        status, reason = upper_limit_status(parsed["wind_gust"], profile.max_gust_kt, profile.marginal_buffer_pct, "Gust")
        statuses.append(status)
        checks.append({"item": "Gust", "actual": parsed["wind_gust"], "limit": profile.max_gust_kt, "status": status, "reason": reason})
        if reason:
            reasons.append(reason)

        # Without runway data or with variable wind, the safe crosswind is worst-case.
        if parsed["variable_wind"]:
            crosswind = parsed["wind_gust"] if parsed["wind_gust"] is not None else parsed["wind_speed"]
            crosswind_note = "Variable wind: worst-case crosswind assumed."
        else:
            crosswind = parsed["wind_gust"] if parsed["wind_gust"] is not None else parsed["wind_speed"]
            crosswind_note = "Runway data unavailable: worst-case crosswind assumed."
        status, reason = upper_limit_status(crosswind, profile.max_crosswind_kt, profile.marginal_buffer_pct, "Crosswind")
        statuses.append(status)
        checks.append({"item": "Crosswind", "actual": crosswind, "limit": profile.max_crosswind_kt, "status": status, "reason": reason, "note": crosswind_note})
        if reason:
            reasons.append(reason)

        airport_status = worst(statuses)
        all_statuses.append(airport_status)
        all_reasons.extend([f"{icao}: {reason}" for reason in reasons if reason and status != VERDICT_GO])

        airport_details.append({
            "airport": icao,
            "raw_metar": raw,
            "raw_taf": "\n".join(row.get("rawTAF", row.get("rawOb", "")) for row in taf_rows) if taf_rows else None,
            "decoded": parsed,
            "checks": checks,
            "taf_periods": [],
            "note": taf_error or crosswind_note,
        })

    today = date.today()
    review_expiry = None
    if profile.flight_review_date:
        review_expiry = add_months(profile.flight_review_date, 24)
    review = currency_status("Flight review", review_expiry, today, True)

    passenger_expiry = profile.passenger_currency_date
    passenger_expiry = passenger_expiry.fromordinal(passenger_expiry.toordinal() + 90) if passenger_expiry else None
    passenger = currency_status("Passenger currency", passenger_expiry, today, request.passengers)

    night_expiry = profile.night_currency_date
    night_expiry = night_expiry.fromordinal(night_expiry.toordinal() + 90) if night_expiry else None
    night = currency_status("Night currency", night_expiry, today, request.night and request.passengers)

    instrument_expiry = None
    if profile.ifr_currency_date:
        instrument_expiry = add_months(profile.ifr_currency_date, 6)
    instrument = currency_status("Instrument currency", instrument_expiry, today, request.ifr)

    medical = currency_status("Medical", profile.medical_expiry, today, True)
    currency_items = [review, medical, passenger, night, instrument]

    currency_statuses = []
    for item in currency_items:
        if item["status"] in ("EXPIRED", "UNKNOWN"):
            currency_statuses.append(VERDICT_UNKNOWN if item["status"] == "UNKNOWN" else VERDICT_NO_GO)
            all_reasons.append(item["reason"])
        elif item["status"] == "DUE SOON":
            all_warnings.append(item["reason"])

    verdict = worst(all_statuses + currency_statuses)
    # Due soon warnings never change verdict.
    if verdict == VERDICT_GO and all_warnings:
        verdict = VERDICT_GO

    return {
        "verdict": verdict,
        "reasons": all_reasons,
        "warnings": all_warnings,
        "airport_details": airport_details,
        "currency_items": currency_items,
        "disclaimer": DISCLAIMER,
    }
