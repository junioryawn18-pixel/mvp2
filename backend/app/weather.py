import re
from datetime import UTC, datetime
from typing import Any

ICAO_RE = re.compile(r"^[A-Z]{4}$")


def normalize_icao(value: str) -> str:
    value = value.strip().upper()
    if re.fullmatch(r"[A-Z]{3}", value):
        value = "K" + value
    if not ICAO_RE.fullmatch(value):
        raise ValueError("Enter a valid US ICAO airport code (for example KORD) or 3-letter code (ORD)")
    return value


def parse_fraction(value: str) -> float | None:
    if "/" not in value:
        return float(value) if value.replace(".", "").isdigit() else None
    a, b = value.split("/", 1)
    if not b.isdigit() or int(b) == 0:
        return None
    whole = 0.0
    if " " in a:
        left, a = a.split(" ", 1)
        whole = float(left)
    return whole + float(a) / float(b)


def parse_observation(raw: str) -> datetime | None:
    match = re.search(r"\b(\d{2})(\d{2})(\d{2})Z\b", raw)
    if not match:
        return None
    day, hour, minute = map(int, match.groups())
    now = datetime.now(UTC)
    try:
        return datetime(now.year, now.month, day, hour, minute, tzinfo=UTC)
    except ValueError:
        return None


def parse_visibility(token: str) -> float | None:
    token = token.upper()
    if token == "10+":
        return 10.0
    token = token.replace("SM", "")
    return parse_fraction(token)


def parse_metar(raw: str) -> dict[str, Any]:
    result: dict[str, Any] = {
        "raw": raw,
        "observation_time": None,
        "wind_direction": None,
        "wind_speed": None,
        "wind_gust": None,
        "variable_wind": False,
        "visibility": None,
        "ceiling": None,
        "flight_category": "UNKNOWN",
        "cloud_raw": None,
    }
    observed = parse_observation(raw)
    if observed:
        result["observation_time"] = observed.isoformat()

    wind_match = re.search(r"\b(VRB|\d{3})(\d{2,3})(G(\d{2,3}))?KT\b", raw)
    if wind_match:
        direction, speed = wind_match.group(1), int(wind_match.group(2))
        result["variable_wind"] = direction == "VRB"
        result["wind_direction"] = None if direction == "VRB" else int(direction)
        result["wind_speed"] = 0 if speed == 0 else speed
        result["wind_gust"] = int(wind_match.group(4)) if wind_match.group(4) else speed

    vis_match = re.search(r"\b(?:P|M)?(\d+(?:/\d+)?(?:\s\d+/\d+)?|10\+)SM\b", raw)
    if vis_match:
        result["visibility"] = parse_visibility(vis_match.group(1))

    cloud_layers = re.findall(r"\b(BKN|OVC|VV)(\d{3}|\d{4})(?:CB|TCU)?\b", raw)
    has_cloud_report = bool(re.search(r"\b(FEW|SCT|BKN|OVC|VV|SKC|CLR|NSC)\d{0,4}\b", raw))
    clear_sky_report = bool(re.search(r"\b(SKC|CLR|NSC|CAVOK)\b", raw))
    if cloud_layers:
        heights = [int(height) * 100 for kind, height in cloud_layers if kind in ("BKN", "OVC", "VV")]
        result["ceiling"] = min(heights) if heights else None
        result["cloud_raw"] = " ".join(match.group(0) for match in re.finditer(r"\b(?:FEW|SCT|BKN|OVC|VV)\d{3,4}(?:CB|TCU)?\b", raw))

    vis = result["visibility"]
    ceiling = result["ceiling"]
    if vis is None or (ceiling is None and not has_cloud_report and not clear_sky_report):
        category = "UNKNOWN"
    else:
        if ceiling is not None and ceiling < 1000:
            category = "IFR" if ceiling >= 500 or (vis is not None and vis >= 1) else "LIFR"
        elif ceiling is not None and ceiling < 3000:
            category = "MVFR"
        elif vis is not None and vis < 3:
            category = "IFR"
        elif vis is not None and vis < 5:
            category = "MVFR"
        else:
            category = "VFR"
    result["flight_category"] = category
    return result
