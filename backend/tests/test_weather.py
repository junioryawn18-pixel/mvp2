import pytest

from app.weather import normalize_icao, parse_metar


def test_normalizes_three_letter_code():
    assert normalize_icao("ord") == "KORD"


def test_rejects_bad_identifier():
    with pytest.raises(ValueError):
        normalize_icao("X")


def test_parses_standard_metar():
    raw = "KORD 141651Z 18012G20KT 10SM FEW250 28/16 A2992"
    parsed = parse_metar(raw)
    assert parsed["wind_direction"] == 180
    assert parsed["wind_speed"] == 12
    assert parsed["wind_gust"] == 20
    assert parsed["visibility"] == 10
    assert parsed["flight_category"] == "VFR"
