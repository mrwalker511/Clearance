"""Termination and non-renewal letters: linked only when the company has exactly one NDA."""

from datetime import date

import pytest
from test_command import NDA_TEXT, add_text, folders, records, rows, run  # noqa: F401

from clearance.models import ReviewStatus, SharingStatus, load_event
from clearance.rules.status import evaluate

NDA = NDA_TEXT.replace(
    "Term. This Agreement remains in effect for a period of twenty-four (24) months.",
    "Term. This Agreement continues until terminated by either party upon thirty (30) days' "
    "prior written notice.",
)
LETTER = """NOTICE OF TERMINATION

RECEIVED May 4, 2020

May 1, 2020

Globex Inc. hereby terminates the Nondisclosure Agreement dated March 7, 2016 with Example Corp,
effective
June 30, 2020.

/s/ Robin Specimen"""


def events(folders):  # noqa: F811
    return [load_event(p)[0] for p in sorted((folders / "registry" / "events").glob("*.md"))]


def reason(folders):  # noqa: F811
    [row] = rows(folders, "not_loaded.csv")
    assert events(folders) == []
    assert all(nda.events == () for nda in records(folders).values())
    return row["reason"]


def test_a_letter_is_linked_but_decides_nothing_until_a_person_verifies_it(folders):  # noqa: F811
    add_text(folders, "a-letter.pdf", {1: LETTER}, sha="1")  # sorts before its NDA
    add_text(folders, "b.pdf", {1: NDA}, sha="2")
    assert run(folders) == 0
    [event], [nda] = events(folders), records(folders).values()
    assert (event.event_id, event.nda_id, nda.events) == ("E0001", "N0001", ("E0001",))
    assert event.notice_received_date == date(2020, 5, 4)
    assert event.notice_sent_date == date(2020, 5, 1)
    assert event.effective_date == date(2020, 6, 30)
    assert event.signed_status == "Fully"
    assert any("only NDA" in t["reason"] for t in rows(folders, "review_tasks.csv"))

    checked = nda.model_copy(update={"review_status": ReviewStatus.VERIFIED})
    day = date(2020, 7, 1)
    result = evaluate(checked, [event], day)
    assert result.sharing_status is SharingStatus.NEEDS_REVIEW
    assert "effective_date is not checked (confidence 0.75)" in result.status_reason
    assert "E0001" in result.status_reason

    # The attorney edits the file, as the review task says.
    [path] = (folders / "registry" / "events").glob("*.md")
    text = path.read_text(encoding="utf-8")
    assert "review_status: Unreviewed" in text
    path.write_text(text.replace("Unreviewed", "Verified"), encoding="utf-8")
    result = evaluate(checked, events(folders), day)
    assert (result.sharing_status, result.rule_fired[:2]) == (SharingStatus.TERMINATED, "A3")


def test_a_second_run_does_not_link_a_letter_twice(folders):  # noqa: F811
    add_text(folders, "a.pdf", {1: LETTER}, sha="1")
    add_text(folders, "b.pdf", {1: NDA}, sha="2")
    run(folders)
    before = {p: p.read_bytes() for p in (folders / "registry").rglob("*.*")}
    assert run(folders) == 0
    assert {p: p.read_bytes() for p in (folders / "registry").rglob("*.*")} == before


@pytest.mark.parametrize(
    ("ndas", "letter", "expected"),
    [
        ([], LETTER, "has 0 NDAs"),
        ([NDA, NDA], LETTER, "has 2 NDAs: N0001, N0002"),
        ([NDA], LETTER.replace("Globex Inc.", "Initech LLC"), "has 0 NDAs"),
        ([NDA], LETTER.replace("Globex Inc.", "Unheard Of Ltd"), "can't tell which company"),
        ([NDA], LETTER.replace("Example Corp", "Hooli Inc."), "can't tell which company"),
        ([NDA], LETTER.replace("March 7, 2016", "June 1, 2012"), "about an agreement dated"),
        ([NDA], LETTER.replace("2020", "2014"), "about an earlier agreement"),
    ],
)
def test_every_other_letter_goes_to_a_person(folders, ndas, letter, expected):  # noqa: F811
    for number, text in enumerate(ndas, 1):
        add_text(folders, f"{number}.pdf", {1: text})
    add_text(folders, "letter.pdf", {1: letter}, sha="a")
    assert run(folders) == 1
    assert expected in reason(folders)


def test_an_nda_that_failed_to_load_still_counts(folders):  # noqa: F811
    """Two companies are named, so it can't load. It may still be Globex's second NDA."""
    add_text(folders, "1.pdf", {1: NDA})
    add_text(
        folders, "2.pdf", {1: NDA.replace("and Globex Inc.", "and Globex Inc. and Hooli Inc.")}
    )
    add_text(folders, "letter.pdf", {1: LETTER}, sha="a")
    run(folders)
    assert len(records(folders)) == 1
    assert events(folders) == []
    assert any("is not loaded" in r["reason"] for r in rows(folders, "not_loaded.csv"))


def test_a_second_nda_found_later_asks_for_the_link_to_be_checked(folders):  # noqa: F811
    add_text(folders, "1.pdf", {1: NDA})
    add_text(folders, "letter.pdf", {1: LETTER}, sha="a")
    run(folders)
    add_text(folders, "2.pdf", {1: NDA})
    run(folders)
    assert any(
        t["nda_id"] == "N0002" and "E0001 is linked to N0001" in t["reason"]
        for t in rows(folders, "review_tasks.csv")
    )


def test_a_listed_event_with_no_file_keeps_its_id(folders):  # noqa: F811
    """Reusing E0007 would hide that the first E0007 is missing."""
    add_text(folders, "1.pdf", {1: NDA})
    run(folders)
    [path] = (folders / "registry" / "ndas").glob("*.md")
    text = path.read_text(encoding="utf-8")
    text = text.replace("nda_id: N0001\n", "nda_id: N0001 # an attorney's note\n")
    text = text.replace("events: []\n", "events:\n- E0007\n")
    path.write_text(text, encoding="utf-8", newline="\r\n")  # saved by a Windows editor
    add_text(folders, "letter.pdf", {1: LETTER}, sha="a")
    assert run(folders) == 0
    [nda] = records(folders).values()
    assert nda.events == ("E0007", "E0008")
    raw = path.read_bytes()
    assert b"# an attorney's note\r\n" in raw
    assert raw.count(b"\n") == raw.count(b"\r\n")


def test_two_end_dates_are_left_for_a_person(folders):  # noqa: F811
    add_text(folders, "1.pdf", {1: NDA})
    more = LETTER + "\n\nThe Agreement ends on July 31, 2020."
    add_text(folders, "letter.pdf", {1: more}, sha="a")
    run(folders)
    [event] = events(folders)
    assert event.effective_date is None
    assert any("more than one" in t["reason"] for t in rows(folders, "review_tasks.csv"))


def test_non_renewal(folders):  # noqa: F811
    add_text(folders, "1.pdf", {1: NDA})
    text = LETTER.replace("NOTICE OF TERMINATION", "NOTICE OF NON-RENEWAL")
    add_text(folders, "letter.pdf", {1: text.replace("terminates", "will not renew")}, sha="a")
    run(folders)
    [event] = events(folders)
    assert (event.event_type, event.notice_received_date) == ("Non-renewal", date(2020, 5, 4))
    assert event.effective_date is None
