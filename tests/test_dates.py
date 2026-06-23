"""Regression #10: deterministic periods (Mon-Sun, days/weeks)."""
from datetime import date

from src.tools.notion_reader import resolve_period

FRIDAY = date(2026, 2, 27)


def test_last_week():
    assert resolve_period("last_week", FRIDAY) == ("2026-02-16", "2026-02-22")


def test_days_weeks_months_and_unknown():
    assert resolve_period("3 weeks", FRIDAY) == ("2026-02-06", "2026-02-27")
    assert resolve_period("february", FRIDAY) == ("2026-02-01", "2026-02-28")
    assert resolve_period("last month", date(2026, 6, 2)) == ("2026-05-01", "2026-05-31")
    assert resolve_period("this month", date(2026, 6, 2)) == ("2026-06-01", "2026-06-02")
    assert resolve_period("granny's month", FRIDAY) is None
