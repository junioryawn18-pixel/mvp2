import math
from collections.abc import Iterable
from datetime import date

VERDICT_GO = "GO"
VERDICT_MARGINAL = "MARGINAL"
VERDICT_UNKNOWN = "UNKNOWN"
VERDICT_NO_GO = "NO-GO"
SEVERITY = {VERDICT_GO: 0, VERDICT_MARGINAL: 1, VERDICT_UNKNOWN: 2, VERDICT_NO_GO: 3}


def worst(values: Iterable[str]) -> str:
    items = list(values)
    if not items:
        return VERDICT_UNKNOWN
    return max(items, key=lambda value: SEVERITY[value])


def ceiling_status(value: float | None, minimum: float, buffer_pct: float) -> tuple[str, str | None]:
    if value is None:
        return VERDICT_UNKNOWN, "Ceiling is missing or unknown"
    if value < minimum:
        return VERDICT_NO_GO, f"Ceiling {value:.0f} ft is below minimum {minimum:.0f} ft"
    marginal_floor = minimum * (1 + buffer_pct / 100)
    if value <= marginal_floor:
        return VERDICT_MARGINAL, f"Ceiling {value:.0f} ft is within {buffer_pct:.0f}% of minimum {minimum:.0f} ft"
    return VERDICT_GO, None


def lower_limit_status(value: float | None, minimum: float, buffer_pct: float, label: str) -> tuple[str, str | None]:
    return visibility_status(value, minimum, buffer_pct, label)


def visibility_status(
    value: float | None,
    minimum: float,
    buffer_pct: float,
    label: str,
    operator: str = "exact",
) -> tuple[str, str | None]:
    if value is None:
        return VERDICT_UNKNOWN, f"{label} is missing or unknown"
    if operator == "greater-than":
        if value >= minimum * (1 + buffer_pct / 100):
            return VERDICT_GO, None
        if value >= minimum:
            return VERDICT_MARGINAL, f"{label} is greater than {value:.1f} SM and within the marginal buffer of {minimum:.1f} SM"
        return VERDICT_UNKNOWN, f"{label} is greater than {value:.1f} SM; minimum {minimum:.1f} SM cannot be confirmed"
    if operator == "less-than":
        if value <= minimum:
            return VERDICT_NO_GO, f"{label} is less than {value:.1f} SM, below minimum {minimum:.1f} SM"
        return VERDICT_UNKNOWN, f"{label} is less than {value:.1f} SM; a safe value cannot be confirmed against minimum {minimum:.1f} SM"
    if value < minimum:
        return VERDICT_NO_GO, f"{label} {value:.1f} SM is below minimum {minimum:.1f} SM"
    if value == minimum:
        return VERDICT_MARGINAL, f"{label} {value:.1f} SM is at minimum {minimum:.1f} SM"
    if value <= minimum * (1 + buffer_pct / 100):
        return VERDICT_MARGINAL, f"{label} {value:.1f} SM is within {buffer_pct:.0f}% of minimum {minimum:.1f} SM"
    return VERDICT_GO, None


def upper_limit_status(value: float | None, limit: float, buffer_pct: float, label: str) -> tuple[str, str | None]:
    if value is None:
        return VERDICT_UNKNOWN, f"{label} is missing or unknown"
    if value > limit:
        return VERDICT_NO_GO, f"{label} {value:.0f} kt is above limit {limit:.0f} kt"
    buffer_floor = limit * (1 - buffer_pct / 100)
    if value >= buffer_floor:
        return VERDICT_MARGINAL, f"{label} {value:.0f} kt is within {buffer_pct:.0f}% of limit {limit:.0f} kt"
    return VERDICT_GO, None


def evaluate_weather_conditions(
    conditions: dict,
    minimums: dict,
    runway_headings: list[dict] | None = None,
    strict: bool = True,
) -> dict:
    checks = []
    reasons = []
    statuses = []
    reported_fields = set(conditions.get("reported_fields", []))

    def add_check(item: str, actual, limit, status: str, reason: str | None, note: str | None = None):
        check = {"item": item, "actual": actual, "limit": limit, "status": status, "reason": reason}
        if note:
            check["note"] = note
        checks.append(check)
        statuses.append(status)
        if reason and status != VERDICT_GO:
            reasons.append(reason)

    ceiling_present = conditions.get("ceiling_known", False)
    if strict or "sky" in reported_fields or ceiling_present or conditions.get("ceiling") is not None:
        if not ceiling_present:
            status, reason = VERDICT_UNKNOWN, (
                f"Ceiling is missing or unknown (minimum {minimums['min_ceiling_ft']:.0f} ft)"
            )
            note = None
        elif conditions.get("ceiling") is None:
            status, reason = VERDICT_GO, None
            note = "No ceiling reported in the sky condition"
        else:
            status, reason = ceiling_status(
                conditions["ceiling"],
                minimums["min_ceiling_ft"],
                minimums["marginal_buffer_pct"],
            )
            note = None
        add_check("Ceiling", conditions.get("ceiling"), minimums["min_ceiling_ft"], status, reason, note)

    visibility_present = conditions.get("visibility") is not None or "visibility" in reported_fields
    if strict or visibility_present:
        if conditions.get("visibility") is None:
            status = VERDICT_UNKNOWN
            reason = f"Visibility is missing or unknown (minimum {minimums['min_visibility_sm']:.1f} SM)"
        else:
            status, reason = visibility_status(
                conditions["visibility"],
                minimums["min_visibility_sm"],
                minimums["marginal_buffer_pct"],
                "Visibility",
                conditions.get("visibility_operator", "exact"),
            )
        add_check("Visibility", conditions.get("visibility"), minimums["min_visibility_sm"], status, reason)

    wind_present = conditions.get("wind_speed") is not None or "wind" in reported_fields
    if strict or wind_present:
        if conditions.get("wind_speed") is None:
            status = VERDICT_UNKNOWN
            reason = f"Wind is missing or unknown (maximum {minimums['max_wind_kt']} kt)"
        else:
            status, reason = upper_limit_status(
                conditions["wind_speed"],
                minimums["max_wind_kt"],
                minimums["marginal_buffer_pct"],
                "Wind",
            )
        add_check("Wind", conditions.get("wind_speed"), minimums["max_wind_kt"], status, reason)

    gust_present = conditions.get("wind_gust") is not None or "wind_gust" in reported_fields
    if strict or gust_present:
        gust_value = conditions.get("wind_gust")
        gust_note = None
        if gust_value is None and strict and wind_present:
            gust_value = conditions["wind_speed"]
            gust_note = "No gust reported; steady wind used as the known lower bound."
        if gust_value is None:
            status = VERDICT_UNKNOWN
            reason = f"Gust is missing or unknown (maximum {minimums['max_gust_kt']} kt)"
        else:
            status, reason = upper_limit_status(
                gust_value,
                minimums["max_gust_kt"],
                minimums["marginal_buffer_pct"],
                "Gust",
            )
        add_check("Gust", gust_value, minimums["max_gust_kt"], status, reason, gust_note)

    if strict or wind_present:
        speed = conditions.get("wind_speed")
        gust = conditions.get("wind_gust")
        peak_speed = max(speed or 0, gust or 0)
        note = None
        crosswind = None
        if speed is None:
            note = "Wind is missing; crosswind cannot be assessed."
        elif conditions.get("variable_wind") or conditions.get("wind_direction") is None:
            crosswind = peak_speed
            note = "Variable or unknown wind direction: worst-case crosswind assumed."
        elif runway_headings:
            candidates = []
            for runway in runway_headings:
                delta = math.radians(conditions["wind_direction"] - runway["heading"])
                headwind = speed * math.cos(delta)
                crosswind_component = peak_speed * abs(math.sin(delta))
                candidates.append((crosswind_component, -headwind, runway, headwind))
            crosswind, _, best_runway, headwind = min(candidates, key=lambda row: (row[0], row[1]))
            wind_component = "headwind" if headwind >= 0 else "tailwind"
            note = (
                f"Best runway end {best_runway['identifier']}: "
                f"{abs(headwind):.0f} kt {wind_component}; crosswind uses peak wind/gust."
            )
        else:
            crosswind = peak_speed
            note = "Runway data unavailable: worst-case crosswind assumed."
        status, reason = upper_limit_status(
            crosswind,
            minimums["max_crosswind_kt"],
            minimums["marginal_buffer_pct"],
            "Crosswind",
        )
        if crosswind is None:
            reason = f"Crosswind cannot be assessed (maximum {minimums['max_crosswind_kt']} kt)"
        if not statuses:
            reason = "No evaluable weather fields are reported in this forecast group"
        add_check("Crosswind", crosswind, minimums["max_crosswind_kt"], status, reason, note)

    if not statuses:
        reasons.append("No evaluable weather fields are reported in this forecast group")
    return {
        "status": worst(statuses) if statuses else VERDICT_UNKNOWN,
        "checks": checks,
        "reasons": reasons,
    }


def add_months(source: date, months: int) -> date:
    month_index = source.year * 12 + source.month - 1 + months
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    import calendar
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, last_day)


def add_days(source: date, days: int) -> date | None:
    ordinal = source.toordinal() + days
    if ordinal < date.min.toordinal() or ordinal > date.max.toordinal():
        return None
    return date.fromordinal(ordinal)


def currency_status(label: str, expiry: date | None, today: date, required: bool) -> dict:
    if not required:
        return {"item": label, "status": "NOT REQUIRED", "expiry": None, "days_remaining": None, "reason": "Not required for this flight"}
    if expiry is None:
        return {"item": label, "status": "UNKNOWN", "expiry": None, "days_remaining": None, "reason": f"{label} is not recorded"}
    days = (expiry - today).days
    if days < 0:
        return {"item": label, "status": "EXPIRED", "expiry": expiry.isoformat(), "days_remaining": days, "reason": f"{label} expired on {expiry.isoformat()}"}
    if days <= 30:
        return {"item": label, "status": "DUE SOON", "expiry": expiry.isoformat(), "days_remaining": days, "reason": f"{label} expires in {days} days"}
    return {"item": label, "status": "CURRENT", "expiry": expiry.isoformat(), "days_remaining": days, "reason": f"{label} is current"}
