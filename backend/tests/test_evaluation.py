from datetime import date

from app.evaluation import (
    VERDICT_GO,
    VERDICT_MARGINAL,
    VERDICT_NO_GO,
    VERDICT_UNKNOWN,
    add_months,
    ceiling_status,
    currency_status,
    lower_limit_status,
    upper_limit_status,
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
