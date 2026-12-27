"""Only the same normalized name, or its confirmed parent, counts as a match."""

from datetime import date

import pytest

from clearance.sync.search import search


@pytest.fixture
def find(build):
    db = build(date(2026, 12, 27))
    return lambda query: search(db, query)


@pytest.mark.parametrize(
    ("query", "company"),
    [
        ("acme, corp.", "C1"),  # case, punctuation and suffix
        ("GLOBEX", "C3"),
        ("Globex Systems", "C3"),  # alias
        ("Soylent Robotics", "C9"),  # no known parent, so it stands alone
    ],
)
def test_same_name_is_a_match(find, query, company):
    (hit,) = find(query)
    assert (hit.counterparty_id, hit.is_match, hit.relationship) == (company, True, None)


def test_confirmed_parent_is_a_match(find):
    own, parent = find("Acme Robotics")
    assert (own.counterparty_id, own.is_match) == ("C2", True)
    assert (parent.counterparty_id, parent.relationship) == ("C1", "Confirmed parent")
    assert parent.is_match


def test_unconfirmed_parent_is_shown_but_never_a_match(find):
    own, parent = find("Vandelay Export")
    assert (own.counterparty_id, own.is_match) == ("C8", True)
    assert (parent.counterparty_id, parent.relationship) == ("C7", "Unknown relationship")
    assert not parent.is_match


@pytest.mark.parametrize(
    ("query", "company"),
    [("Globx", "C3"), ("Globex Sytems", "C3"), ("Initech", "C4"), ("Acme Robotix", "C2")],
)
def test_similar_name_is_shown_but_never_a_match(find, query, company):
    hits = find(query)
    assert hits[0].counterparty_id == company
    assert not any(hit.is_match for hit in hits)  # including the parent of a similar name


def test_partial_name_lists_every_company_that_has_it(find):
    assert {"C7", "C8"} <= {hit.counterparty_id for hit in find("Vandelay")}


@pytest.mark.parametrize("query", ["Initrode", "", "Inc.", "The Company"])
def test_nothing_found(find, query):
    assert find(query) == []
