"""Reject any value that its quote does not prove."""

import re
from datetime import date

from clearance.models import normalize_name

from .patterns import find_dates, find_durations

DATE_FIELDS = {"effective_date", "engagement_start_date", "engagement_end_date"}
MONTH_FIELDS = {"term_months", "outer_limit_months", "renewal_term_months", "survival_months"}
DAY_FIELDS = {"nonrenewal_notice_days", "termination_notice_days"}
NAME_FIELDS = {"counterparty", "our_entity", "governing_law", "engagement_name", "purpose_scope"}


def squash(text: str) -> str:
    """Line breaks and repeated spaces are the only differences allowed in a quote."""
    return " ".join(text.split())


def check_quote(
    field: str, value: object, page: int | None, quote: str, pages: dict[int, str]
) -> str | None:
    """Return why the value is rejected, or None if the quote is on the page and supports it."""
    if not squash(quote):
        return "no quote given"
    if page not in pages:
        return f"page {page} does not exist"
    if squash(quote) not in squash(pages[page]):
        return f"quote not found on page {page}"
    if not _supports(field, value, squash(quote)):
        return f"the quote does not contain the value {value}"
    return None


def weak_words_in(quote: str, page: str, weak_words: dict[str, float]) -> str | None:
    """Name the words in this quote that OCR was unsure of, or return None if there are none.

    A quote can start or stop partway through a word, so compare the page's whole words.
    """
    text, quote = squash(page), squash(quote)
    found = {}
    for match in re.finditer(re.escape(quote), text) if quote else ():
        start = text.rfind(" ", 0, match.start()) + 1
        end = text.find(" ", match.end())
        for word in text[start : end if end != -1 else None].split():
            if word in weak_words:
                found[word] = weak_words[word]
    if not found:
        return None
    return "OCR was unsure of " + ", ".join(f'"{w}" ({score:.2f})' for w, score in found.items())


def _supports(field: str, value: object, quote: str) -> bool:
    if field in DATE_FIELDS:
        return isinstance(value, date) and value in [d for d, _ in find_dates(quote)]
    if field in MONTH_FIELDS:
        return value in [d.months for d in find_durations(quote)]
    if field in DAY_FIELDS:
        return value in [d.days for d in find_durations(quote)]
    if field in NAME_FIELDS:
        name = normalize_name(str(value))
        return bool(name) and f" {name} " in f" {normalize_name(quote)} "
    return True  # a choice such as Mutual or Fixed is not copied word for word
