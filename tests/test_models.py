"""Bad records are rejected, and missing facts never count in our favor."""

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from clearance.models import (
    NDA,
    AffiliateCoverage,
    AgreementEvent,
    Alias,
    Counterparty,
    Engagement,
    ExtractedField,
    ReviewTask,
    SharingStatus,
    SignedStatus,
    StatusResult,
    load_counterparties,
    load_event,
    load_nda,
    normalize_name,
)

GLOBEX = (Path(__file__).parent / "fixtures/ndas/N2-globex.md").read_text(encoding="utf-8")


def load_edited(tmp_path, old, new):
    assert old in GLOBEX
    path = tmp_path / "edited.md"
    path.write_text(GLOBEX.replace(old, new, 1), encoding="utf-8")
    return load_nda(path)[0]


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('quote: "effective as of January', 'quote: "effective as of February', "quote not found"),
        ("effective_date: {page: 1", "effective_date: {page: 2", "quote not found"),
        ("effective_date: {page: 1", "effective_date: {page: 9", "quote not found"),
        ('"/s/ Jordan Sample,', '"/s/ Someone Else,', "signatory .* quote not found"),
        ('quote: "Globex Inc."', 'quote: "  "', "at least 1 character"),
        ("  term_months: {page: 2", "  owner: {page: 2", "term_months has no evidence"),
        ("  term_months: 0.91\n", "", "term_months has no confidence"),
        ("  term_months: 0.91\n", "  term_months: 1.2\n", "less than or equal to 1"),
        ("nda_type: Fixed\n", "nda_type: Fixed\nsharing_status: Active\n", "not permitted"),
        ("sha256: ", "sha256: x", "match pattern"),
        ("---\n", "", "must start with front matter"),
    ],
)
def test_bad_nda_file_is_rejected(tmp_path, old, new, message):
    with pytest.raises(ValueError, match=message):
        load_edited(tmp_path, old, new)


def test_unquoted_yaml_no_is_understood(tmp_path):
    nda = load_edited(tmp_path, 'affiliate_coverage: "No"', "affiliate_coverage: No")
    assert nda.affiliate_coverage is AffiliateCoverage.NO


def test_handwriting_needs_a_named_person_and_a_real_page(tmp_path):
    old = 'effective_date: {page: 1, quote: "effective as of January 15, 2022"'
    new = 'effective_date: {page: 1, quote: "Jan 15 2022"'
    with pytest.raises(ValueError, match="quote not found"):
        load_edited(tmp_path, old, new)
    confirmed = new + ", handwriting_confirmed_by: Sample Attorney"
    assert load_edited(tmp_path, old, confirmed).effective_date == date(2022, 1, 15)
    with pytest.raises(ValueError, match="quote not found on page 9"):
        load_edited(tmp_path, old, confirmed.replace("page: 1", "page: 9"))


def test_engagement_end_date_from_the_nda_needs_a_quote(tmp_path):
    engagement = (
        "engagements:\n  - {id: G9, name: X, counterparty_id: C3, end_date: 2024-01-14, "
        "end_date_source: NDA text%s}\nconfidence:\n"
    )
    evidence = ', end_date_evidence: {page: 2, quote: "%s"}'
    with pytest.raises(ValueError, match="G9: end date has no evidence"):
        load_edited(tmp_path, "confidence:\n", engagement % "")
    with pytest.raises(ValueError, match="G9: quote not found"):
        load_edited(tmp_path, "confidence:\n", engagement % evidence % "made up")
    nda = load_edited(tmp_path, "confidence:\n", engagement % evidence % "twenty-four (24) months")
    assert nda.engagements[0].end_date == date(2024, 1, 14)


def test_parent_must_be_a_listed_company(tmp_path):
    path = tmp_path / "counterparties.yaml"
    path.write_text(
        "counterparties: [{id: C2, legal_name: X, parent_id: C1}]\naliases: []\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="company C1 is not in the file"):
        load_counterparties(path)


def test_event_not_on_file_needs_no_document(tmp_path):
    path = tmp_path / "E9.md"
    text = "---\nevent_id: E9\nnda_id: N1\nevent_type: Amendment\non_file: false\n---\n"
    path.write_text(text, encoding="utf-8")
    assert load_event(path)[0].on_file is False
    path.write_text(text.replace("false", "true"), encoding="utf-8")
    with pytest.raises(ValueError, match="source_url and sha256"):
        load_event(path)


def test_missing_facts_never_count_in_our_favor():
    nda = NDA(nda_id="N9", counterparty_id="C9", counterparty="X", source_url="x", sha256="0" * 64)
    assert nda.signed_status is SignedStatus.UNSIGNED
    assert nda.affiliate_coverage is AffiliateCoverage.UNCLEAR
    assert nda.termination_notice_days is None
    assert Counterparty(id="C2", legal_name="X", parent_id="C1").relationship_status == "Unknown"
    engagement = Engagement(id="G9", name="X", counterparty_id="C9", end_date=date(2026, 1, 1))
    assert engagement.end_date_confirmed is False
    event = AgreementEvent(event_id="E9", nda_id="N9", event_type="Amendment", on_file=True)
    assert event.review_status == "Unreviewed"
    with pytest.raises(ValidationError, match="on_file"):
        AgreementEvent(event_id="E9", nda_id="N9", event_type="Amendment")


@pytest.mark.parametrize("missing", ["value", "page", "quote", "confidence"])
def test_extracted_field_needs_its_source(missing):
    record = {
        "nda_id": "N9",
        "field_name": "term_months",
        "value": 24,
        "page": 2,
        "quote": "24 months",
        "confidence": 0.9,
        "method": "Rule",
    }
    assert ExtractedField(**record).value == 24
    del record[missing]
    with pytest.raises(ValidationError, match=missing):
        ExtractedField(**record)


@pytest.mark.parametrize("missing", ["rule_fired", "status_reason", "dates_used"])
def test_status_result_must_explain_itself(missing):
    record = {
        "nda_id": "N1",
        "as_of": date(2026, 12, 22),
        "sharing_status": "Active",
        "protection_status": "Protected",
        "rule_fired": "A5 / B1",
        "status_reason": "Evergreen since 2014-05-01, no termination on file",
        "protection_reason": "NDA in force",
        "dates_used": {"effective_date": date(2014, 5, 1)},
    }
    assert StatusResult(**record).sharing_status is SharingStatus.ACTIVE
    del record[missing]
    with pytest.raises(ValidationError, match=missing):
        StatusResult(**record)


@pytest.mark.parametrize("name", ["ACME Corp.", "The Acme Corporation", "Acme, L.L.C."])
def test_names_normalize_the_same_way(name):
    assert normalize_name(name) == "acme"
    assert Counterparty(id="C1", legal_name=name).normalized_name == "acme"
    alias = Alias(counterparty_id="C1", alias=name, alias_type="Spelling")
    assert alias.normalized_alias == "acme"


def test_review_task_starts_open():
    assert ReviewTask(id="R1", nda_id="N1", reason="Low confidence").status == "Open"
