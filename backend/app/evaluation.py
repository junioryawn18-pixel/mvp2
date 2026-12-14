from collections.abc import Iterable
from datetime import date

VERDICT_GO = "GO"
VERDICT_MARGINAL = "MARGINAL"
VERDICT_UNKNOWN = "UNKNOWN"
VERDICT_NO_GO = "NO-GO"
SEVERITY = {VERDICT_GO: 0, VERDICT_MARGINAL: 1, VERDICT_UNKNOWN: 2, VERDICT_NO_GO: 3}


def worst(values: Iterable[str]) -> str:
    items = list(values)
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
    if value is None:
        return VERDICT_UNKNOWN, f"{label} is missing or unknown"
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


def add_months(source: date, months: int) -> date:
    month_index = source.year * 12 + source.month - 1 + months
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    import calendar
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, last_day)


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
