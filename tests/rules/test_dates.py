"""Date conventions from the plan."""

from datetime import date

import pytest

from clearance.models import DayBasis
from clearance.rules.dates import (
    add_months,
    earliest_protected_disclosure,
    notice_end,
    term_end,
)


@pytest.mark.parametrize(
    ("start", "months", "expected"),
    [
        (date(2022, 1, 15), 36, date(2025, 1, 15)),
        (date(2025, 1, 31), 1, date(2025, 2, 28)),
        (date(2024, 2, 29), 12, date(2025, 2, 28)),
        (date(2025, 1, 15), -1, date(2024, 12, 15)),
        (date(2025, 6, 30), 6, date(2025, 12, 30)),
    ],
)
def test_add_months(start, months, expected):
    assert add_months(start, months) == expected


def test_term_ends_the_day_before_the_anniversary():
    assert term_end(date(2022, 1, 15), 36) == date(2025, 1, 14)


@pytest.mark.parametrize(
    ("received", "days", "basis", "expected"),
    [
        (date(2026, 10, 1), 30, DayBasis.CALENDAR, date(2026, 10, 31)),
        (date(2026, 12, 4), 10, DayBasis.BUSINESS, date(2026, 12, 18)),  # from a Friday
        (date(2026, 12, 5), 1, DayBasis.BUSINESS, date(2026, 12, 7)),  # from a Saturday
        (date(2026, 12, 4), 0, DayBasis.BUSINESS, date(2026, 12, 4)),
    ],
)
def test_notice_end(received, days, basis, expected):
    assert notice_end(received, days, basis) == expected


@pytest.mark.parametrize(
    ("as_of", "months", "expected"),
    [
        (date(2026, 12, 22), 60, date(2021, 12, 22)),
        (date(2025, 3, 31), 1, date(2025, 3, 1)),  # Feb 28 + 1 month is only Mar 28
        (date(2028, 2, 29), 12, date(2027, 3, 1)),
    ],
)
def test_earliest_protected_disclosure(as_of, months, expected):
    assert earliest_protected_disclosure(as_of, months) == expected
