from datetime import date

import pytest

from clearance.extract.patterns import find_dates, find_durations, find_fields, find_signatures


def fields(text):
    found = find_fields({1: text}, ["Example Corp"], ["Globex Inc."])
    return {(f.field, f.value) for f in found}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("May 1, 2014", [date(2014, 5, 1)]),
        ("this 1st day of May, 2014", [date(2014, 5, 1)]),
        ("2014-05-01", [date(2014, 5, 1)]),
        ("Sept. 3, 2020", [date(2020, 9, 3)]),
        ("12/25/2020", [date(2020, 12, 25)]),
        ("03/04/2021", []),  # March 4 or April 3?
        ("February 30, 2020", []),
        ("May 2014", []),
    ],
)
def test_dates(text, expected):
    assert [d for d, _ in find_dates(text)] == expected


@pytest.mark.parametrize(
    ("text", "months", "days"),
    [
        ("twenty-four (24) months", 24, None),
        ("two (2) years", 24, None),
        ("a one-year term", 12, None),
        ("a 36-month period", 36, None),
        ("one hundred eighty (180) days", None, 180),
        ("ninety days", None, 90),
        ("one hundred and twenty months", 120, None),
    ],
)
def test_durations(text, months, days):
    [found] = find_durations(text)
    assert (found.months, found.days) == (months, days)


def test_a_duration_whose_words_and_digits_disagree_is_skipped():
    assert find_durations("twenty-four (36) months") == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('dated May 1, 2020 (the "Effective Date")', {("effective_date", date(2020, 5, 1))}),
        ("The Effective Date is May 1, 2020.", {("effective_date", date(2020, 5, 1))}),
        ("This Agreement is made as of May 1, 2020.", {("effective_date", date(2020, 5, 1))}),
        ("It refers to a letter of May 1, 2020.", set()),
        ("Term: 24 months from the Effective Date.", {("term_months", 24)}),
        ("This Agreement expires two (2) years from the Effective Date.", {("term_months", 24)}),
        (
            "This Agreement shall remain in full force and effect for a period of 18 months.",
            {("term_months", 18)},
        ),
        (
            "It ends on completion of the work and in no event later than 24 months.",
            {("outer_limit_months", 24)},
        ),
        # Counted from signing, not from the effective date, so it is left for the model.
        ("It ends in no event later than 24 months after signing.", set()),
    ],
)
def test_dates_and_terms_in_clauses(text, expected):
    assert fields(text) == expected


def test_how_long_obligations_last_is_not_the_term():
    text = (
        "The obligations of confidentiality shall remain in effect for a period of five (5) years."
    )
    assert fields(text) == set()


@pytest.mark.parametrize(
    "text",
    [
        "It supersedes the agreement effective as of June 1, 2015.",
        "The parties' prior agreement had a term of twelve (12) months.",
        "This non-solicitation clause remains in effect for a period of 12 months.",
    ],
)
def test_other_agreements_and_restrictions_are_ignored(text):
    assert fields(text) == set()


@pytest.mark.parametrize(
    ("text", "basis", "months"),
    [
        ("Duties survive any termination of this Agreement for two (2) years.", "From end", 24),
        (
            "It is held in confidence for 3 years from the date of disclosure.",
            "From disclosure",
            36,
        ),
        ("Its obligations last five years following expiration.", "From end", 60),
    ],
)
def test_survival(text, basis, months):
    assert fields(text) == {("survival_basis", basis), ("survival_months", months)}


@pytest.mark.parametrize(
    ("text", "field", "days"),
    [
        ("Either party may terminate on 30 days' prior written notice.", "termination", 30),
        (
            "It shall automatically renew for successive one (1) year terms unless terminated by "
            "either party upon sixty (60) days' notice prior to the end of the current term.",
            "nonrenewal",
            60,
        ),
    ],
)
def test_notice_periods(text, field, days):
    assert (f"{field}_notice_days", days) in fields(text)
    assert len([f for f, _ in fields(text) if f.endswith("notice_days")]) == 1


@pytest.mark.parametrize(
    "text",
    [
        "Either party may terminate if a breach is not cured within 30 days after notice.",
        "It shall give five (5) days' notice before any court ends the matter.",
        "Materials are returned within ten (10) days after written notice.",
    ],
)
def test_other_notices_are_ignored(text):
    assert not [f for f, _ in fields(text) if f.endswith("notice_days")]


@pytest.mark.parametrize(
    ("text", "place"),
    [
        ("This Agreement is governed by the laws of the State of New York.", "New York"),
        ("Governed by and construed under the laws of England and Wales.", "England and Wales"),
    ],
)
def test_governing_law(text, place):
    assert ("governing_law", place) in fields(text)


def test_export_laws_are_not_the_governing_law():
    assert fields("Each party follows the export laws of the United States.") == set()


def test_a_trade_secret_carveout_does_not_make_everything_perpetual():
    text = (
        "Obligations survive for three (3) years after termination, except that trade secrets "
        "are protected indefinitely."
    )
    assert fields(text) == {
        ("survival_basis", "From end"),
        ("survival_months", 36),
        ("trade_secret_carveout", True),
    }


US, THEM = "Example Corp\nBy: ", "\n\nGlobex Inc.\nBy: "


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (f"{US}/s/ Jordan Sample{THEM}/s/ Robin Specimen", "Fully"),
        (f"{US}/s/ Jordan Sample{THEM}____________", "Partially"),
        (f"{US}/s/ Jordan Sample\nBy: /s/ Pat Second", "Partially"),  # both on our side
        (f"{US}____________{THEM}____________", "Unsigned"),
        ("By: /s/ Jordan Sample\nBy: /s/ Robin Specimen", None),  # whose signatures?
        ("No signature block", None),
    ],
)
def test_signed_status(text, expected):
    _, status = find_signatures({1: text}, ["Example Corp"], ["Globex Inc."])
    assert [f.value for f in status] == ([expected] if expected else [])
