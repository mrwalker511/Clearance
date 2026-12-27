from datetime import date

import pytest

from clearance.extract import config
from clearance.extract.quotes import check_quote
from clearance.extract.score import band, score

PAGES = {1: "Effective as of May 1,\n2014.", 2: "a term of twenty-four (24) months"}


def test_a_line_break_in_the_page_is_allowed():
    assert check_quote("effective_date", date(2014, 5, 1), 1, "as of May 1, 2014", PAGES) is None


@pytest.mark.parametrize(
    ("field", "value", "page", "quote"),
    [
        ("term_months", 24, 1, "twenty-four (24) months"),  # on page 2, not page 1
        ("term_months", 24, 3, "twenty-four (24) months"),  # no such page
        ("term_months", 24, None, "twenty-four (24) months"),
        ("term_months", 24, 2, "Twenty-four (24) months"),  # not character for character
        ("term_months", 24, 2, " "),
        ("term_months", 36, 2, "twenty-four (24) months"),  # real quote, wrong value
        ("effective_date", date(2014, 5, 2), 1, "May 1, 2014"),
        ("governing_law", "Delaware", 2, "a term of"),
    ],
)
def test_unproven_values_are_rejected(field, value, page, quote):
    assert check_quote(field, value, page, quote, PAGES)


def test_only_agreement_between_pattern_and_model_is_high():
    def points(rules, model, poor_ocr=False):
        return score("term_months", 24, rules, model, poor_ocr)[0]

    assert band(points([24], [24])) == "High"
    assert band(points([24], [])) == "Medium"
    assert band(points([], [24])) == "Medium"
    assert band(points([24], [36])) == "Low"
    assert band(points([24, 36], [24])) == "Low"
    assert band(points([24], [24], poor_ocr=True)) == "Medium"


def test_implausible_values_are_never_high():
    assert band(score("term_months", 240, [240], [240], False)[0]) == "Low"
    old = date(1994, 1, 1)
    assert band(score("effective_date", old, [old], [old], False)[0]) == "Low"


def test_bands_follow_the_config(monkeypatch):
    assert [band(0.9), band(0.89), band(0.6), band(0.59)] == ["High", "Medium", "Medium", "Low"]
    monkeypatch.setattr(config, "HIGH", 0.97)
    assert band(0.95) == "Medium"
