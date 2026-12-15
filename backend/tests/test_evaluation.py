from datetime import date

from app.evaluation import (
    VERDICT_GO,
    VERDICT_MARGINAL,
    VERDICT_NO_GO,
    VERDICT_UNKNOWN,
    add_days,
    add_months,
    ceiling_status,
    currency_status,
    evaluate_weather_conditions,
    lower_limit_status,
    upper_limit_status,
    visibility_status,
)


def test_ceiling_boundaries():
    assert ceiling_status(2999, 3000, 10)[0] == VERDICT_NO_GO
    assert ceiling_status(3000, 3000, 10)[0] == VERDICT_MARGINAL
    assert ceiling_status(3300, 3000, 10)[0] == VERDICT_MARGINAL
    assert ceiling_status(3301, 3000, 10)[0] == VERDICT_GO


def test_visibility_boundaries():
    assert lower_limit_status(4.9, 5.0, 10, "Visibility")[0] == VERDICT_NO_GO
    assert lower_limit_status(5.0, 5.0, 10, "Visibility")[0] == VERDICT_MARGINAL
    assert lower_limit_status(5.5, 5.0, 10, "Visibility")[0] == VERDICT_MARGINAL
    assert lower_limit_status(5.51, 5.0, 10, "Visibility")[0] == VERDICT_GO


def test_wind_boundaries():
    assert upper_limit_status(18, 20, 10, "Wind")[0] == VERDICT_MARGINAL
    assert upper_limit_status(20, 20, 10, "Wind")[0] == VERDICT_MARGINAL
    assert upper_limit_status(21, 20, 10, "Wind")[0] == VERDICT_NO_GO
    assert upper_limit_status(None, 20, 10, "Wind")[0] == VERDICT_UNKNOWN


def test_currency_expiry_and_due_soon():
    today = date(2026, 1, 1)
    assert currency_status("Medical", date(2025, 12, 31), today, True)["status"] == "EXPIRED"
    assert currency_status("Medical", date(2026, 1, 21), today, True)["status"] == "DUE SOON"
    assert currency_status("Medical", None, today, True)["status"] == "UNKNOWN"
    assert currency_status("Night", date(2026, 1, 1), today, False)["status"] == "NOT REQUIRED"


def test_calendar_month_end():
    assert add_months(date(2025, 3, 10), 24) == date(2027, 3, 31)
    assert add_days(date.max, 90) is None


def test_qualified_visibility_is_not_overstated():
    assert visibility_status(6, 5, 10, "Visibility", "greater-than")[0] == VERDICT_GO
    assert visibility_status(6, 6, 10, "Visibility", "greater-than")[0] == VERDICT_MARGINAL
    assert visibility_status(6, 7, 10, "Visibility", "greater-than")[0] == VERDICT_UNKNOWN
    assert visibility_status(0.25, 0.5, 10, "Visibility", "less-than")[0] == VERDICT_NO_GO


def test_weather_evaluator_accepts_reported_clear_sky_within_limits():
    result = evaluate_weather_conditions(
        {
            "ceiling": None,
            "ceiling_known": True,
            "visibility": 10,
            "wind_speed": 5,
            "wind_gust": None,
            "wind_direction": 180,
            "variable_wind": False,
        },
        {
            "min_ceiling_ft": 3000,
            "min_visibility_sm": 5,
            "max_wind_kt": 20,
            "max_gust_kt": 25,
            "max_crosswind_kt": 10,
            "marginal_buffer_pct": 10,
        },
        runway_headings=[{"identifier": "18", "heading": 180}],
    )
    assert result["status"] == VERDICT_GO
    assert next(check for check in result["checks"] if check["item"] == "Ceiling")["status"] == VERDICT_GO
    assert "headwind" in next(check for check in result["checks"] if check["item"] == "Crosswind")["note"]


def test_weather_modifier_only_evaluates_fields_it_reports():
    result = evaluate_weather_conditions(
        {"visibility": 3, "visibility_operator": "exact"},
        {
            "min_ceiling_ft": 3000,
            "min_visibility_sm": 5,
            "max_wind_kt": 20,
            "max_gust_kt": 25,
            "max_crosswind_kt": 10,
            "marginal_buffer_pct": 10,
        },
        strict=False,
    )
    assert result["status"] == VERDICT_NO_GO
    assert [check["item"] for check in result["checks"]] == ["Visibility"]


def test_weather_modifier_reports_unknown_for_stated_unparseable_sky():
    result = evaluate_weather_conditions(
        {
            "visibility": 10,
            "visibility_operator": "exact",
            "ceiling": None,
            "ceiling_known": False,
            "reported_fields": ["visibility", "sky"],
        },
        {
            "min_ceiling_ft": 3000,
            "min_visibility_sm": 5,
            "max_wind_kt": 20,
            "max_gust_kt": 25,
            "max_crosswind_kt": 10,
            "marginal_buffer_pct": 10,
        },
        strict=False,
    )
    assert result["status"] == VERDICT_UNKNOWN
    assert next(check for check in result["checks"] if check["item"] == "Ceiling")[
        "status"
    ] == VERDICT_UNKNOWN
