"""Names, aliases, parents (A0, A15, A16) and several NDAs for one company (M1). All made up."""

from datetime import date
from pathlib import Path

import pytest

from clearance.models import NDA, Alias, Counterparty, load_counterparties, load_event, load_nda
from clearance.rules import lookup

FIXTURES = Path(__file__).parent.parent / "fixtures"
TODAY = date(2026, 12, 22)

COMPANIES, ALIASES = load_counterparties(FIXTURES / "counterparties.yaml")
NDAS = [load_nda(p)[0] for p in sorted((FIXTURES / "ndas").glob("*.md"))]
EVENTS = [load_event(p)[0] for p in sorted((FIXTURES / "events").glob("*.md"))]
ACME = next(n for n in NDAS if n.nda_id == "N1")


def search(name, ndas=NDAS, companies=COMPANIES, aliases=ALIASES, events=EVENTS, as_of=TODAY):
    return lookup(name, as_of, companies, aliases, ndas, events)


def acme(**changes):
    return NDA.model_validate(ACME.model_dump() | changes)


def outcome(result):
    return result.sharing_status, result.protection_status, result.rule_fired


@pytest.mark.parametrize("name", ["Initrode", "The Company", "", "Soylent Robotics"])
def test_a0_no_nda(name):
    answer = search(name)
    assert outcome(answer.lead) == ("Unknown", "Needs Review", "A0 / B6")
    assert answer.lead.status_reason == f"No NDA on file for {name} or its known names"
    assert answer.lead.nda_id is None
    assert (answer.others, answer.note) == ((), None)


@pytest.mark.parametrize("name", ["Globex Inc.", "globex", "GLOBEX SYSTEMS"])
def test_found_by_name_or_alias(name):
    lead = search(name).lead
    assert (lead.nda_id, lead.rule_fired) == ("N2", "A7 / B3")


def test_a15_covered_via_parent():
    lead = search("Acme Robotics").lead
    assert outcome(lead) == ("Active", "Protected", "A15 (A5 / B1)")
    assert (lead.nda_id, lead.via_parent) == ("N1", True)
    assert "Covered via parent Acme Corporation" in lead.status_reason
    assert "confirmed by Sample Attorney" in lead.status_reason
    assert '"each party and its Affiliates" (page 1)' in lead.status_reason
    assert search("Acme").lead.via_parent is False


def test_a15_keeps_the_one_way_warning():
    lead = search("Acme Robotics", ndas=[acme(direction="One-way (they disclose)")]).lead
    assert lead.warning.startswith("One-way NDA")


def test_a15_takes_the_parents_status_even_when_it_is_not_active():
    expired = acme(nda_type="Fixed", term_months=12, confidence={})
    lead = search("Acme Robotics", ndas=[expired]).lead
    assert outcome(lead) == ("Expired", "Lapsed", "A15 (A7 / B2)")


@pytest.mark.parametrize(
    "changes",
    [
        {"affiliate_confirmed_by": None},
        {"affiliate_coverage": "Unclear"},
        {"affiliate_coverage": "No"},
    ],
)
def test_a16_affiliate_coverage_not_confirmed(changes):
    lead = search("Acme Robotics", ndas=[acme(**changes)]).lead
    assert outcome(lead) == ("Needs Review", "Needs Review", "A16 / B6")
    assert "affiliate coverage not confirmed" in lead.status_reason
    assert lead.via_parent is False


def test_a16_amended_affiliate_wording_needs_a_new_confirmation():
    event = EVENTS[0].model_copy(
        update={
            "nda_id": "N1",
            "changed_field": "affiliate_coverage",
            "new_value": "Yes",
        }
    )
    lead = search("Acme Robotics", ndas=[ACME], events=[event]).lead
    assert lead.rule_fired == "A16 / B6"


def test_a16_from_the_sample_files():
    assert search("Hooli Labs").lead.rule_fired == "A16 / B6"


def test_a_confirmed_parent_nda_is_used_even_if_another_is_not_confirmed():
    unconfirmed = acme(nda_id="N0", affiliate_confirmed_by=None)
    answer = search("Acme Robotics", ndas=[unconfirmed, ACME])
    assert (answer.lead.nda_id, answer.lead.sharing_status) == ("N1", "Active")
    assert [r.rule_fired for r in answer.others] == ["A16 / B6"]


def test_unknown_relationship_is_never_a_match():
    answer = search("Vandelay Export")
    assert answer.lead.rule_fired == "A0 / B6"
    assert answer.note.startswith("Unknown relationship: Vandelay Imports")


def test_a_subsidiarys_nda_never_covers_its_parent():
    only_sub = acme(counterparty_id="C2")
    assert search("Acme", ndas=[only_sub]).lead.rule_fired == "A0 / B6"


def test_own_active_nda_comes_before_the_parents():
    own = acme(nda_id="N8", counterparty_id="C2", purpose_scope="something else")
    answer = search("Acme Robotics", ndas=[ACME, own])
    assert (answer.lead.nda_id, answer.lead.via_parent, answer.others) == ("N8", False, ())


def test_own_expired_nda_is_listed_under_the_parents_active_one():
    own = acme(nda_id="N8", counterparty_id="C2", nda_type="Fixed", term_months=12)
    answer = search("Acme Robotics", ndas=[ACME, own])
    assert answer.lead.rule_fired == "A15 (A5 / B1)"
    assert [r.nda_id for r in answer.others] == ["N8"]


def test_m1_two_active_ndas_with_different_scopes():
    answer = search("Acme", ndas=[ACME, acme(nda_id="N8", purpose_scope="acquisition talks")])
    assert outcome(answer.lead) == ("Needs Review", "Needs Review", "M1 / B6")
    assert "N8: acquisition talks" in answer.lead.status_reason
    assert answer.lead.dates_used["N8_effective_date"] == date(2014, 5, 1)
    assert {r.nda_id for r in answer.others} == {"N1", "N8"}


def test_several_ndas_lead_with_active_then_checked_then_latest_end():
    ndas = [
        acme(nda_id="expired", nda_type="Fixed", term_months=12),
        acme(nda_id="future", effective_date=date(2027, 6, 1)),
        acme(nda_id="unsigned", signed_status="Unsigned"),
        acme(nda_id="unchecked", review_status="Unreviewed"),
        acme(nda_id="fixed", nda_type="Fixed", term_months=240),
        acme(nda_id="evergreen"),
    ]
    answer = search("Acme", ndas=ndas)
    assert [r.nda_id for r in (answer.lead, *answer.others)] == [
        "evergreen", "fixed", "unchecked", "unsigned", "future", "expired",
    ]  # fmt: skip


def test_m2_a_name_that_fits_two_companies_is_never_guessed():
    companies = [
        Counterparty(id="C1", legal_name="Apex Inc."),
        Counterparty(id="C2", legal_name="Apex LLC"),
    ]
    lead = search("Apex", companies=companies, aliases=[]).lead
    assert outcome(lead) == ("Needs Review", "Needs Review", "M2 / B6")
    assert "Apex Inc., Apex LLC" in lead.status_reason
    assert search("apex inc.", companies=companies, aliases=[]).lead.nda_id == "N1"
    alias = Alias(counterparty_id="C1", alias="Zenith", alias_type="DBA")
    both = [alias, alias.model_copy(update={"counterparty_id": "C2"})]
    assert search("Zenith", companies=companies, aliases=both).lead.rule_fired == "M2 / B6"


def test_unusable_amendment_does_not_break_the_search():
    broken = EVENTS[0].model_copy(update={"effective_date": None})
    answer = search("Globex", events=[broken])
    assert answer.lead.rule_fired == "A1 / B6"
