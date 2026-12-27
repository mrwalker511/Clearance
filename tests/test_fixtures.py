"""Every made-up sample file loads, validates and covers the case it is meant to cover."""

from datetime import date
from pathlib import Path

import pytest

from clearance.models import (
    EventType,
    NdaType,
    SurvivalBasis,
    load_counterparties,
    load_event,
    load_nda,
)

FIXTURES = Path(__file__).parent / "fixtures"
NDA_PATHS = sorted((FIXTURES / "ndas").glob("*.md"))
EVENT_PATHS = sorted((FIXTURES / "events").glob("*.md"))


@pytest.mark.parametrize("path", NDA_PATHS, ids=lambda p: p.stem)
def test_nda_file_is_valid(path):
    nda, pages = load_nda(path)
    assert path.stem.startswith(f"{nda.nda_id}-")
    assert pages


@pytest.mark.parametrize("path", EVENT_PATHS, ids=lambda p: p.stem)
def test_event_file_is_valid(path):
    event, pages = load_event(path)
    assert path.stem.startswith(f"{event.event_id}-")
    assert pages


def test_five_ndas_cover_the_required_cases():
    ndas = [load_nda(p)[0] for p in NDA_PATHS]
    assert {n.nda_id: n.nda_type for n in ndas} == {
        "N1": NdaType.EVERGREEN,
        "N2": NdaType.FIXED,
        "N3": NdaType.ENGAGEMENT,
        "N4": NdaType.AUTO_RENEW,
        "N5": NdaType.EVERGREEN,  # terminated by event E2
    }


def test_ndas_and_events_link_both_ways():
    ndas = [load_nda(p)[0] for p in NDA_PATHS]
    events = [load_event(p)[0] for p in EVENT_PATHS]
    from_ndas = {(n.nda_id, event_id) for n in ndas for event_id in n.events}
    assert from_ndas == {(e.nda_id, e.event_id) for e in events} == {("N2", "E1"), ("N5", "E2")}


def test_companies_match_the_ndas():
    companies, aliases = load_counterparties(FIXTURES / "counterparties.yaml")
    names = {c.id: c.legal_name for c in companies}
    ndas = [load_nda(p)[0] for p in NDA_PATHS]
    assert all(names[n.counterparty_id] == n.counterparty for n in ndas)
    known = {(a.counterparty_id, a.alias) for a in aliases}
    assert known == {(n.counterparty_id, alias) for n in ndas for alias in n.aliases}
    # C2 has a confirmed parent and C8 does not. Neither has an NDA of its own.
    status = {c.id: c.relationship_status for c in companies}
    assert (status["C2"], status["C8"]) == ("Confirmed", "Unknown")
    assert not {"C2", "C8"} & {n.counterparty_id for n in ndas}


def test_globex_matches_the_plan():
    nda, _ = load_nda(FIXTURES / "ndas/N2-globex.md")
    event, _ = load_event(FIXTURES / "events/E1-globex-amendment.md")
    assert (nda.effective_date, nda.term_months) == (date(2022, 1, 15), 24)
    assert (nda.survival_basis, nda.survival_months) == (SurvivalBasis.FROM_DISCLOSURE, 60)
    assert (event.changed_field, event.new_value) == ("term_months", 36)
    assert event.effective_date == date(2023, 11, 1)


def test_terminated_nda_has_a_received_notice():
    nda, _ = load_nda(FIXTURES / "ndas/N5-vandelay.md")
    event, _ = load_event(FIXTURES / "events/E2-vandelay-termination.md")
    assert event.event_type is EventType.TERMINATION
    assert event.notice_received_date == date(2026, 10, 1)
    assert nda.termination_notice_days == 30
    assert nda.survival_basis is SurvivalBasis.NONE  # looked for and not found
