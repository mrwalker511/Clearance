"""Date math. Every end date returned here is the last day that still counts."""

import calendar
from datetime import date, timedelta

from clearance.models import DayBasis


def add_months(day: date, months: int) -> date:
    """Add or subtract whole months. January 31 plus 1 month is the last day of February."""
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def term_end(start: date, months: int) -> date:
    """Last day of a term: 2022-01-15 plus 36 months ends 2025-01-14."""
    return add_months(start, months) - timedelta(days=1)


def notice_end(received: date, days: int, basis: DayBasis) -> date:
    """Last day of a notice period. Business days skip weekends only, not public holidays."""
    if basis is DayBasis.CALENDAR:
        return received + timedelta(days=days)
    day = received
    while days > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            days -= 1
    return day


def earliest_protected_disclosure(as_of: date, months: int) -> date:
    """Earliest disclosure date whose survival period still covers as_of.

    This is as_of minus the months, moved forward when a short month would make that a few
    days too generous: February 28 plus 1 month is March 28, which does not cover March 31.
    """
    day = add_months(as_of, -months)
    while add_months(day, months) < as_of:
        day += timedelta(days=1)
    return day
