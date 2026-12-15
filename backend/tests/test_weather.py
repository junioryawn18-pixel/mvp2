from datetime import datetime

import pytest

from app.weather import load_runway_headings, normalize_icao, parse_metar, parse_taf


def test_normalizes_three_letter_code():
    assert normalize_icao("ord") == "KORD"


def test_rejects_bad_identifier():
    with pytest.raises(ValueError):
        normalize_icao("X")


def test_parses_standard_metar():
    raw = "KORD 141651Z 18012G20KT 10SM FEW250 28/16 A2992"
    parsed = parse_metar(raw, datetime.fromisoformat("2026-12-14T17:00:00+00:00"))
    assert parsed["wind_direction"] == 180
    assert parsed["wind_speed"] == 12
    assert parsed["wind_gust"] == 20
    assert parsed["visibility"] == 10
    assert parsed["flight_category"] == "VFR"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("KORD 141651Z 18012KT 10+SM SCT020", 10.0),
        ("KORD 141651Z 18012KT 1/2SM SCT020", 0.5),
        ("KORD 141651Z 18012KT 1 1/4SM SCT020", 1.25),
    ],
)
def test_parses_visibility_forms(raw, expected):
    parsed = parse_metar(raw, datetime.fromisoformat("2026-12-14T17:00:00+00:00"))
    assert parsed["visibility"] == expected


def test_clear_sky_and_calm_wind_are_reported_values():
    parsed = parse_metar(
        "KORD 141651Z 00000KT 10SM CLR 05/02 A3000",
        datetime.fromisoformat("2026-12-14T17:00:00+00:00"),
    )
    assert parsed["wind_speed"] == 0
    assert parsed["ceiling"] is None
    assert parsed["ceiling_known"] is True
    assert parsed["flight_category"] == "VFR"


def test_cavok_visibility_and_ceiling_remain_conservative():
    parsed = parse_metar(
        "KORD 141651Z 18005KT CAVOK 05/02 A3000",
        datetime.fromisoformat("2026-12-14T17:00:00+00:00"),
    )
    assert parsed["visibility"] == 6.2
    assert parsed["visibility_operator"] == "greater-than"
    assert parsed["ceiling_known"] is False


def test_missing_sky_report_is_unknown_not_clear():
    parsed = parse_metar(
        "KORD 141651Z 18005KT 10SM 05/02 A3000",
        datetime.fromisoformat("2026-12-14T17:00:00+00:00"),
    )
    assert parsed["ceiling_known"] is False
    assert parsed["flight_category"] == "UNKNOWN"


def test_observation_day_rolls_back_across_month_boundary():
    parsed = parse_metar(
        "KORD 312350Z 18005KT 10SM CLR",
        datetime.fromisoformat("2026-04-01T00:30:00+00:00"),
    )
    assert parsed["observation_time"] == "2026-03-31T23:50:00+00:00"


def test_taf_periods_include_only_explicit_temporary_fields():
    raw = (
        "TAF KORD 141500Z 1415/1421 18010KT P6SM SCT030 "
        "TEMPO 1417/1419 3SM BKN020 "
        "FM141900 24008KT 5SM SCT040"
    )
    parsed = parse_taf(raw, datetime.fromisoformat("2026-12-14T16:00:00+00:00"))
    assert parsed["valid_from"].isoformat() == "2026-12-14T15:00:00+00:00"
    tempo = next(period for period in parsed["periods"] if period["type"] == "TEMPO")
    assert tempo["start"].isoformat() == "2026-12-14T17:00:00+00:00"
    assert tempo["end"].isoformat() == "2026-12-14T19:00:00+00:00"
    assert tempo["conditions"]["visibility"] == 3
    assert tempo["conditions"]["ceiling"] == 2000
    assert tempo["conditions"]["wind_speed"] is None


def test_taf_retains_unparseable_stated_sky_field():
    parsed = parse_taf(
        "TAF KORD 141500Z 1415/1421 18010KT P6SM "
        "TEMPO 1417/1419 P6SM BKN///",
        datetime.fromisoformat("2026-12-14T16:00:00+00:00"),
    )
    tempo = next(period for period in parsed["periods"] if period["type"] == "TEMPO")
    assert tempo["conditions"]["ceiling"] is None
    assert "sky" in tempo["conditions"]["reported_fields"]


def test_becmg_merge_preserves_unspecified_prevailing_fields():
    raw = (
        "TAF KORD 141500Z 1415/1421 18010KT P6SM SCT030 "
        "BECMG 1417/1419 3SM"
    )
    parsed = parse_taf(raw, datetime.fromisoformat("2026-12-14T16:00:00+00:00"))
    prevailing = next(
        period for period in parsed["periods"]
        if period["type"] == "BECMG prevailing"
    )
    assert prevailing["conditions"]["visibility"] == 3
    assert prevailing["conditions"]["wind_speed"] == 10
    assert prevailing["conditions"]["ceiling"] is None


def test_taf_validity_supports_24_hour_end_time():
    parsed = parse_taf(
        "TAF KORD 142000Z 1420/1524 18010KT P6SM SKC",
        datetime.fromisoformat("2026-12-14T20:00:00+00:00"),
    )
    assert parsed["valid_to"].isoformat() == "2026-12-16T00:00:00+00:00"


def test_runway_headings_load_both_open_runway_ends(tmp_path):
    runway_csv = tmp_path / "runways.csv"
    runway_csv.write_text(
        "airport_ident,closed,le_ident,le_heading_degT,he_ident,he_heading_degT\n"
        "KORD,0,09L,90,27R,270\n"
        "KORD,1,09R,90,27L,270\n",
        encoding="utf-8",
    )
    assert load_runway_headings(str(runway_csv), "KORD") == [
        {"identifier": "09L", "heading": 90.0},
        {"identifier": "27R", "heading": 270.0},
    ]
