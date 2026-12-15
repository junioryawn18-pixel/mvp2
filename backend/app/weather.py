import calendar
import csv
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ICAO_RE = re.compile(r"^[A-Z]{4}$")
WIND_RE = re.compile(r"^(VRB|\d{3})(\d{2,3})(?:G(\d{2,3}))?KT$")
VISIBILITY_RE = re.compile(r"^(P|M)?(10\+|\d+\s+\d+/\d+|\d+/\d+|\d+)SM$")
CLOUD_RE = re.compile(r"^(FEW|SCT|BKN|OVC|VV)(\d{3}|////)(?:CB|TCU)?$")
TAF_MARKER_RE = re.compile(r"^FM(\d{2})(\d{2})(\d{2})$")
TAF_DATE_RANGE_RE = re.compile(r"^(\d{2})(\d{2})/(\d{2})(\d{2})$")


def normalize_icao(value: str) -> str:
    value = value.strip().upper()
    if re.fullmatch(r"[A-Z]{3}", value):
        value = "K" + value
    if not ICAO_RE.fullmatch(value):
        raise ValueError("Enter a valid US ICAO airport code (for example KORD) or 3-letter code (ORD)")
    return value


def parse_fraction(value: str) -> float | None:
    value = value.strip()
    if "/" not in value:
        try:
            return float(value)
        except ValueError:
            return None
    whole = 0.0
    if " " in value:
        left, value = value.split(None, 1)
        try:
            whole = float(left)
        except ValueError:
            return None
    numerator, denominator = value.split("/", 1)
    if not numerator.isdigit() or not denominator.isdigit() or int(denominator) == 0:
        return None
    return whole + float(numerator) / float(denominator)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _resolve_day_time(
    day: int,
    hour: int,
    minute: int,
    reference_time: datetime,
    earliest: datetime | None = None,
) -> datetime | None:
    reference_time = _as_utc(reference_time)
    candidates = []
    for offset in (-2, -1, 0, 1, 2):
        month_index = reference_time.year * 12 + reference_time.month - 1 + offset
        year, month_zero = divmod(month_index, 12)
        month = month_zero + 1
        if day > calendar.monthrange(year, month)[1]:
            continue
        try:
            if hour == 24:
                candidate = (
                    datetime(year, month, day, tzinfo=UTC)
                    + timedelta(days=1, minutes=minute)
                )
            else:
                candidate = datetime(year, month, day, hour, minute, tzinfo=UTC)
        except ValueError:
            continue
        if earliest is None or candidate >= _as_utc(earliest):
            candidates.append(candidate)
    if not candidates:
        return None
    if earliest is not None:
        return min(candidates, key=lambda value: value - _as_utc(earliest))
    return min(candidates, key=lambda value: abs(value - reference_time))


def parse_observation(raw: str, reference_time: datetime | None = None) -> datetime | None:
    reference_time = reference_time or datetime.now(UTC)
    match = re.search(r"\b(\d{2})(\d{2})(\d{2})Z\b", raw)
    if not match:
        return None
    day, hour, minute = map(int, match.groups())
    return _resolve_day_time(day, hour, minute, reference_time)


def _parse_visibility_token(token: str) -> tuple[float, str] | None:
    match = VISIBILITY_RE.fullmatch(token.upper())
    if not match:
        return None
    qualifier, value_token = match.groups()
    if value_token == "10+":
        value = 10.0
    else:
        value = parse_fraction(value_token)
    if value is None:
        return None
    operator = "greater-than" if qualifier == "P" or value_token == "10+" else "exact"
    if qualifier == "M":
        operator = "less-than"
    return value, operator


def _empty_conditions() -> dict[str, Any]:
    return {
        "wind_direction": None,
        "wind_speed": None,
        "wind_gust": None,
        "variable_wind": False,
        "visibility": None,
        "visibility_operator": "exact",
        "ceiling": None,
        "ceiling_known": False,
        "cloud_raw": None,
    }


def _parse_conditions(text: str) -> dict[str, Any]:
    conditions = _empty_conditions()
    tokens = text.upper().split()
    cloud_layers = []
    reported_fields = set()

    for index, token in enumerate(tokens):
        wind_match = WIND_RE.fullmatch(token)
        if wind_match:
            direction, speed, gust = wind_match.groups()
            conditions["variable_wind"] = direction == "VRB"
            conditions["wind_direction"] = None if direction == "VRB" else int(direction)
            conditions["wind_speed"] = int(speed)
            conditions["wind_gust"] = int(gust) if gust is not None else None
            reported_fields.add("wind")
            if gust is not None:
                reported_fields.add("wind_gust")
            continue
        if token.endswith("KT"):
            reported_fields.add("wind")

        visibility_token = token
        if (
            index + 1 < len(tokens)
            and re.fullmatch(r"\d+", token)
            and re.fullmatch(r"\d+/\d+SM", tokens[index + 1])
        ):
            visibility_token = f"{token} {tokens[index + 1]}"
        elif index > 0 and re.fullmatch(r"\d+/\d+SM", token) and re.fullmatch(r"\d+", tokens[index - 1]):
            continue
        parsed_visibility = _parse_visibility_token(visibility_token)
        if parsed_visibility:
            conditions["visibility"], conditions["visibility_operator"] = parsed_visibility
            reported_fields.add("visibility")
            continue
        if token.endswith("SM"):
            reported_fields.add("visibility")

        cloud_match = CLOUD_RE.fullmatch(token)
        if cloud_match:
            kind, height = cloud_match.groups()
            if height == "////":
                conditions["ceiling_known"] = False
                cloud_layers.append(token)
                reported_fields.add("sky")
                continue
            conditions["ceiling_known"] = True
            cloud_layers.append(token)
            reported_fields.add("sky")
            if kind in ("BKN", "OVC", "VV"):
                cloud_height = int(height) * 100
                if conditions["ceiling"] is None or cloud_height < conditions["ceiling"]:
                    conditions["ceiling"] = cloud_height
            continue
        if token.startswith(("FEW", "SCT", "BKN", "OVC", "VV")):
            reported_fields.add("sky")

        if token in {"SKC", "CLR", "NSC", "NCD", "CAVOK"}:
            conditions["ceiling_known"] = True
            cloud_layers.append(token)
            reported_fields.add("sky")
            if token == "CAVOK":
                conditions["ceiling_known"] = False
            if token == "CAVOK" and conditions["visibility"] is None:
                conditions["visibility"] = 6.2
                conditions["visibility_operator"] = "greater-than"
                reported_fields.add("visibility")

    conditions["cloud_raw"] = " ".join(cloud_layers) or None
    conditions["reported_fields"] = sorted(reported_fields)
    return conditions


def _flight_category(conditions: dict[str, Any]) -> str:
    visibility = conditions["visibility"]
    ceiling = conditions["ceiling"]
    if visibility is None or not conditions["ceiling_known"]:
        return "UNKNOWN"

    categories = ["VFR"]
    if ceiling is not None:
        categories.append(
            "LIFR" if ceiling < 500 else
            "IFR" if ceiling < 1000 else
            "MVFR" if ceiling < 3000 else "VFR"
        )
    categories.append(
        "LIFR" if visibility < 1 else
        "IFR" if visibility < 3 else
        "MVFR" if visibility < 5 else "VFR"
    )
    severity = {"VFR": 0, "MVFR": 1, "IFR": 2, "LIFR": 3}
    return max(categories, key=severity.get)


def parse_metar(raw: str, reference_time: datetime | None = None) -> dict[str, Any]:
    conditions = _parse_conditions(raw)
    observed_at = parse_observation(raw, reference_time)
    conditions.update({
        "raw": raw,
        "observation_time": observed_at.isoformat() if observed_at else None,
        "flight_category": _flight_category(conditions),
    })
    return conditions


def _date_range(
    token: str,
    reference_time: datetime,
    earliest: datetime | None = None,
) -> tuple[datetime, datetime] | None:
    match = TAF_DATE_RANGE_RE.fullmatch(token)
    if not match:
        return None
    start_day, start_hour, end_day, end_hour = map(int, match.groups())
    start = _resolve_day_time(start_day, start_hour, 0, reference_time, earliest)
    if start is None:
        return None
    end = _resolve_day_time(end_day, end_hour, 0, reference_time, start + timedelta(minutes=1))
    if end is None:
        return None
    return start, end


def parse_taf(raw: str, reference_time: datetime | None = None) -> dict[str, Any]:
    reference_time = _as_utc(reference_time or datetime.now(UTC))
    tokens = raw.upper().split()
    issue_index = next((i for i, token in enumerate(tokens) if re.fullmatch(r"\d{6}Z", token)), None)
    issue_time = None
    if issue_index is not None:
        issue = re.fullmatch(r"(\d{2})(\d{2})(\d{2})Z", tokens[issue_index])
        issue_time = _resolve_day_time(*map(int, issue.groups()), reference_time)
    anchor = issue_time or reference_time

    valid_index = next(
        (i for i, token in enumerate(tokens) if TAF_DATE_RANGE_RE.fullmatch(token)),
        None,
    )
    if valid_index is None:
        return {"issued_at": issue_time, "valid_from": None, "valid_to": None, "periods": []}
    validity = _date_range(tokens[valid_index], anchor)
    if validity is None:
        return {"issued_at": issue_time, "valid_from": None, "valid_to": None, "periods": []}
    valid_from, valid_to = validity

    markers: list[dict[str, Any]] = []
    index = valid_index + 1
    while index < len(tokens):
        token = tokens[index]
        fm_match = TAF_MARKER_RE.fullmatch(token)
        if fm_match:
            day, hour, minute = map(int, fm_match.groups())
            start = _resolve_day_time(day, hour, minute, anchor, valid_from)
            markers.append({"index": index, "kind": "FM", "start": start})
            index += 1
            continue
        if token in {"TEMPO", "BECMG", "PROB30", "PROB40"}:
            kind = token
            date_index = index + 1
            if kind.startswith("PROB") and date_index < len(tokens) and tokens[date_index] == "TEMPO":
                kind = f"{kind} TEMPO"
                date_index += 1
            period_range = _date_range(tokens[date_index], anchor, valid_from) if date_index < len(tokens) else None
            if period_range:
                markers.append({
                    "index": index,
                    "kind": kind,
                    "start": period_range[0],
                    "end": period_range[1],
                    "date_index": date_index,
                })
                index = date_index + 1
                continue
        index += 1

    for marker_index, marker in enumerate(markers):
        start_index = marker["date_index"] + 1 if "date_index" in marker else marker["index"] + 1
        end_index = markers[marker_index + 1]["index"] if marker_index + 1 < len(markers) else len(tokens)
        marker["raw_conditions"] = " ".join(tokens[start_index:end_index])
        marker["conditions"] = _parse_conditions(marker["raw_conditions"])

    prevailing = [marker for marker in markers if marker["kind"] in {"FM", "BECMG"}]
    temporary = [marker for marker in markers if marker["kind"] not in {"FM", "BECMG"}]
    periods: list[dict[str, Any]] = []

    first_change = prevailing[0] if prevailing else None
    base_end = valid_to
    if first_change:
        base_end = first_change["start"] if first_change["kind"] == "FM" else first_change["end"]
    base_tokens_end = markers[0]["index"] if markers else len(tokens)
    base_fields = _parse_conditions(" ".join(tokens[valid_index + 1:base_tokens_end]))
    if base_end > valid_from:
        periods.append({
            "type": "BASE",
            "start": valid_from,
            "end": base_end,
            "conditions": base_fields,
            "raw": " ".join(tokens[valid_index + 1:base_tokens_end]),
        })

    current_state = base_fields
    cursor = base_end
    for event_index, event in enumerate(prevailing):
        next_event = prevailing[event_index + 1] if event_index + 1 < len(prevailing) else None
        next_start = next_event["start"] if next_event else valid_to
        if event["kind"] == "FM":
            start = event["start"]
            if start < valid_to and next_start > start:
                periods.append({
                    "type": "FM",
                    "start": start,
                    "end": next_start,
                    "conditions": event["conditions"],
                    "raw": event["raw_conditions"],
                })
                current_state = event["conditions"]
                cursor = next_start
        else:
            start, end = event["start"], event["end"]
            if cursor < end and start < end:
                periods.append({
                    "type": "BECMG prevailing",
                    "start": cursor,
                    "end": end,
                    "conditions": current_state,
                    "raw": "",
                })
            if start < end:
                periods.append({
                    "type": "BECMG",
                    "start": start,
                    "end": end,
                    "conditions": event["conditions"],
                    "raw": event["raw_conditions"],
                })
            changed_fields = set(event["conditions"]["reported_fields"])
            if "wind" in changed_fields:
                for field in ("wind_direction", "wind_speed", "wind_gust", "variable_wind"):
                    current_state[field] = event["conditions"][field]
            if "visibility" in changed_fields:
                for field in ("visibility", "visibility_operator"):
                    current_state[field] = event["conditions"][field]
            if "sky" in changed_fields:
                for field in ("ceiling", "ceiling_known", "cloud_raw"):
                    current_state[field] = event["conditions"][field]
            current_state["reported_fields"] = sorted(
                set(current_state.get("reported_fields", [])) | changed_fields
            )
            cursor = end
            if end < next_start:
                periods.append({
                    "type": "BECMG prevailing",
                    "start": end,
                    "end": next_start,
                    "conditions": current_state,
                    "raw": event["raw_conditions"],
                })
                cursor = next_start

    if not prevailing and base_end < valid_to:
        periods.append({
            "type": "BASE",
            "start": base_end,
            "end": valid_to,
            "conditions": base_fields,
            "raw": "",
        })
    elif prevailing and cursor < valid_to:
        periods.append({
            "type": prevailing[-1]["kind"] if prevailing[-1]["kind"] == "FM" else "BECMG prevailing",
            "start": cursor,
            "end": valid_to,
            "conditions": current_state,
            "raw": "",
        })

    for marker in temporary:
        start, end = marker["start"], marker["end"]
        if start < end:
            periods.append({
                "type": marker["kind"],
                "start": start,
                "end": end,
                "conditions": marker["conditions"],
                "raw": marker["raw_conditions"],
            })

    periods.sort(key=lambda period: (period["start"], period["end"], period["type"]))
    return {
        "issued_at": issue_time,
        "valid_from": valid_from,
        "valid_to": valid_to,
        "periods": periods,
    }


def load_runway_headings(csv_path: str | None, airport: str) -> list[dict[str, Any]]:
    if not csv_path:
        return []
    headings = []
    with Path(csv_path).open(newline="", encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            if row.get("airport_ident", "").strip().upper() != airport:
                continue
            if row.get("closed", "").strip().lower() in {"1", "true", "yes"}:
                continue
            for end in ("le", "he"):
                identifier = row.get(f"{end}_ident", "").strip()
                heading = row.get(f"{end}_heading_degT", "").strip()
                if not identifier or not heading:
                    continue
                try:
                    heading_degrees = float(heading)
                except ValueError:
                    continue
                if 0 <= heading_degrees <= 360:
                    headings.append({
                        "identifier": identifier,
                        "heading": heading_degrees % 360,
                    })
    return headings
