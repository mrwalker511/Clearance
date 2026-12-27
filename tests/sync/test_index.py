"""The index holds every record, takes status only from the rules engine, and fails loudly."""

import json
from datetime import date

import pytest

from clearance.sync.index import TABLES, load_registry

TODAY = date(2026, 12, 27)


def rows(db, table):
    return {row[0]: dict(row) for row in db.execute(f"SELECT * FROM {table}")}


def test_every_fixture_is_in_the_index(build):
    db = build(TODAY)
    counts = {table: len(rows(db, table)) for table in TABLES}
    assert counts == {
        "counterparties": 9, "aliases": 2, "ndas": 5, "events": 2, "review_queue": 1,
    }  # fmt: skip


def test_status_and_its_date_come_from_the_rules_engine(build):
    n2 = rows(build(date(2025, 3, 1)), "ndas")["N2"]
    assert (n2["sharing_status"], n2["rule_fired"]) == ("Active", "FAKE")
    assert n2["status_reason"] == "canned answer, 1 events"  # the engine was given E1
    assert n2["status_as_of"] == "2025-03-01"
    assert json.loads(n2["dates_used"]) == {"effective_date": "2022-01-15"}


def test_no_rules_engine_means_blank_status(build):
    db = build(TODAY, evaluate=None)
    for nda in rows(db, "ndas").values():
        assert nda["sharing_status"] is None
        assert nda["protection_status"] is None
        assert nda["status_as_of"] is None


def test_values_are_stored_as_readable_text(build):
    ndas = rows(build(TODAY), "ndas")
    assert ndas["N4"]["trade_secret_carveout"] == "Yes"
    assert ndas["N5"]["survival_basis"] == "None"  # looked for, no clause
    assert ndas["N5"]["survival_months"] is None  # nothing extracted
    assert ndas["N2"]["min_confidence"] == 0.74


def test_unconfirmed_parent_is_labelled(build):
    companies = rows(build(TODAY), "counterparties")
    labels = {key: companies[key]["relationship_status"] for key in ("C1", "C2", "C8")}
    assert labels == {"C1": None, "C2": "Confirmed", "C8": "Unknown relationship"}


def test_needs_review_status_is_queued_with_its_rule(build):
    assert rows(build(TODAY), "review_queue")["N3-sharing"]["reason"].startswith("FAKE: ")


def test_low_confidence_is_queued_until_the_nda_is_verified(build, edit):
    # N2 has survival values at 0.74, but a person verified it.
    assert "N2-survival_months" not in rows(build(TODAY), "review_queue")
    edit("ndas/N2-globex.md", "review_status: Verified", "review_status: Unreviewed")
    task = rows(build(TODAY), "review_queue")["N2-survival_months"]
    assert task["status"] == "Open"
    assert task["reason"] == (
        "survival_months = 60, confidence 0.74, page 2: "
        '"five (5) years from the date of each disclosure"'
    )


def test_low_confidence_event_is_queued_even_if_its_nda_is_verified(build, edit):
    edit("events/E2-vandelay-termination.md", "date: 0.92", "date: 0.5")
    assert "N5-E2-notice_received_date" in rows(build(TODAY), "review_queue")


def test_confidence_of_exactly_the_threshold_is_not_queued(build, edit):
    edit("ndas/N3-initech.md", "nda_type: 0.92", "nda_type: 0.9")
    assert "N3-nda_type" not in rows(build(TODAY), "review_queue")


def test_name_missing_from_the_company_file_is_queued_once(build, edit):
    edit("ndas/N1-acme.md", "aliases: [ACME Corp]", "aliases: [Zenith Tools, Zenith Tools]")
    queue = rows(build(TODAY), "review_queue")
    assert "Zenith Tools" in queue["N1-name-Zenith Tools"]["reason"]


@pytest.mark.parametrize(
    ("name", "old", "new", "message"),
    [
        ("ndas/N1-acme.md", "May 1, 2014 between", "June 1 between", "N1-acme.md: effective_date"),
        ("ndas/N1-acme.md", "nda_type:", "sharing_status: Active\nnda_type:", "sharing_status"),
        ("ndas/N1-acme.md", "counterparty_id: C1", "counterparty_id: C99", "company C99"),
        ("ndas/N5-vandelay.md", "events: [E2]\n", "", "E2: belongs to N5"),
        ("ndas/N1-acme.md", "nda_id: N1", "nda_id: N2", "N2 is used 2 times"),
        ("counterparties.yaml", "C3, alias: Globex Systems", "C1, alias: ACME Corp", "2 times"),
    ],
)
def test_a_bad_file_stops_the_build(registry_dir, edit, name, old, new, message):
    edit(name, old, new)
    with pytest.raises(ValueError, match=message):
        load_registry(registry_dir)


def test_a_missing_termination_file_stops_the_build(registry_dir):
    (registry_dir / "events/E2-vandelay-termination.md").unlink()
    with pytest.raises(ValueError, match="N5: lists event E2"):
        load_registry(registry_dir)


def test_a_folder_with_no_ndas_stops_the_build(registry_dir):
    for path in (registry_dir / "ndas").glob("*.md"):
        path.unlink()
    with pytest.raises(ValueError, match="no NDA files"):
        load_registry(registry_dir)
