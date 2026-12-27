"""The whole path, from pages to a Markdown file, with a fake model."""

from datetime import date

import pytest

from clearance.extract import write_nda
from clearance.extract.llm import FIELDS
from clearance.models import ReviewStatus, SignedStatus, SurvivalBasis, load_nda

SAMPLES = ["N1-acme", "N2-globex", "N3-initech", "N4-hooli", "N5-vandelay"]
NDA_TEXT = """MUTUAL NONDISCLOSURE AGREEMENT

This Agreement is effective as of March 3, 2021 between Example Corp and Globex Inc.

Term. This Agreement remains in effect for a period of twenty-four (24) months.

Survival. Obligations survive for two (2) years after termination of this Agreement.

Example Corp
By: /s/ Jordan Sample

Globex Inc.
By: /s/ Robin Specimen"""


def perfect_answers(nda):
    """What a model would say if it read the sample correctly."""
    return {
        name: (getattr(nda, name), nda.evidence[name].page, nda.evidence[name].quote)
        for name in FIELDS
        if name in nda.evidence
    }


@pytest.mark.parametrize("name", SAMPLES)
def test_each_sample_is_read_correctly_and_written(sample, extract, tmp_path, name):
    expected, pages = sample(name)
    nda, _, _ = extract(pages, perfect_answers(expected), nda_id=expected.nda_id)
    for field in (*FIELDS, "counterparty_id", "signatories"):
        if field in type(nda).model_fields:
            assert getattr(nda, field) == getattr(expected, field), field

    path = write_nda(nda, pages, tmp_path)
    assert load_nda(path) == (nda, pages)
    assert "status:" not in path.read_text(encoding="utf-8").replace("signed_status:", "").replace(
        "review_status:", ""
    )


@pytest.mark.parametrize("name", SAMPLES)
def test_patterns_alone_never_give_a_wrong_value(sample, extract, name):
    expected, pages = sample(name)
    nda, fields, _ = extract(pages, nda_id=expected.nda_id)
    for field in fields:
        if field.field_name in type(nda).model_fields:
            assert getattr(nda, field.field_name) == getattr(expected, field.field_name)
    assert nda.review_status is ReviewStatus.NEEDS_REVIEW


def test_a_record_both_sources_agree_on_does_not_need_review(sample, extract):
    expected, pages = sample("N2-globex")
    nda, _, tasks = extract(pages, perfect_answers(expected))
    assert nda.review_status is ReviewStatus.UNREVIEWED
    # Affiliate wording always needs an attorney, but does not hold up the record.
    assert [t.field_name for t in tasks] == ["affiliate_coverage"]


def test_a_made_up_quote_is_rejected_and_queued(extract):
    answers = {"governing_law": ("Delaware", 1, "governed by the laws of Delaware")}
    nda, _, tasks = extract({1: NDA_TEXT}, answers)
    assert nda.governing_law is None
    assert any(t.field_name == "governing_law" and "not found on page 1" in t.reason for t in tasks)


def test_an_invalid_value_is_rejected_and_queued(extract):
    nda, _, tasks = extract({1: NDA_TEXT}, {"nda_type": ("Forever", 1, "Term.")})
    assert nda.nda_type == "Fixed"  # from the pattern
    assert any(t.field_name == "nda_type" and "not valid" in t.reason for t in tasks)


def test_a_conflict_is_low_and_needs_review(extract):
    answers = {"term_months": (24, 1, "two (2) years after termination")}
    text = NDA_TEXT.replace("twenty-four (24)", "thirty-six (36)")
    nda, _, tasks = extract({1: text}, answers)
    assert (nda.term_months, nda.confidence["term_months"]) == (36, 0.3)
    assert nda.review_status is ReviewStatus.NEEDS_REVIEW
    assert any(t.field_name == "term_months" and "also found 24" in t.reason for t in tasks)


def test_poor_ocr_lowers_confidence(extract):
    date_answer = {"effective_date": ("2021-03-03", 1, "effective as of March 3, 2021")}
    good = extract({1: NDA_TEXT}, date_answer).nda
    poor = extract({1: NDA_TEXT}, date_answer, poor_ocr_pages=frozenset({1})).nda
    assert good.effective_date == poor.effective_date == date(2021, 3, 3)
    assert good.confidence["effective_date"] == 0.95
    assert poor.confidence["effective_date"] == 0.75


def test_a_missing_key_field_is_queued(extract):
    nda, _, tasks = extract({1: NDA_TEXT.replace("March 3, 2021", "the date of signature")}, {})
    assert nda.effective_date is None and nda.review_status is ReviewStatus.NEEDS_REVIEW
    assert ("effective_date", "Not found") in [(t.field_name, t.reason) for t in tasks]


def test_no_survival_clause_is_recorded_only_when_the_model_looked(extract):
    text = "\n".join(line for line in NDA_TEXT.splitlines() if "Survival" not in line)
    assert extract({1: text}, {}).nda.survival_basis is SurvivalBasis.NONE
    assert extract({1: text}).nda.survival_basis is None
    vague = text + "\n\nSome duties survive."
    assert extract({1: vague}, {}).nda.survival_basis is None


def test_an_unsigned_copy_is_flagged(extract):
    text = NDA_TEXT.replace("/s/ Jordan Sample", "_______").replace("/s/ Robin Specimen", "_______")
    nda, _, tasks = extract({1: text}, {"signed_status": ("Fully", 1, "By: _______")})
    assert nda.signed_status is SignedStatus.UNSIGNED
    assert nda.review_status is ReviewStatus.NEEDS_REVIEW
    assert "No signature found in the text" in [t.reason for t in tasks]


def test_engagement_end_date_keeps_its_quote_and_is_not_confirmed(extract):
    text = NDA_TEXT.replace(
        "remains in effect for a period of twenty-four (24) months",
        "continues until completion of Project Falcon. Project Falcon ends on June 30, 2022",
    )
    [engagement] = extract({1: text}).nda.engagements
    assert engagement.name == "Project Falcon"
    assert engagement.end_date == date(2022, 6, 30)
    assert engagement.end_date_evidence.quote == "ends on June 30, 2022"
    assert engagement.end_date_confirmed is False


def test_an_engagement_with_no_name_is_queued(extract):
    text = NDA_TEXT.replace(
        "remains in effect for a period of twenty-four (24) months",
        "continues until completion of the services. The services end on June 30, 2022",
    )
    nda, _, tasks = extract({1: text})
    assert nda.engagements == ()
    assert ("engagement_name", "Not found") in [(t.field_name, t.reason) for t in tasks]


def test_an_alias_finds_its_company(extract):
    nda = extract({1: NDA_TEXT.replace("Globex Inc.", "Globex Systems")}).nda
    assert (nda.counterparty_id, nda.counterparty) == ("C3", "Globex Systems")


@pytest.mark.parametrize("name", ["Umbrella Widgets", "Globex Canada"])
def test_an_unknown_company_is_an_error_not_a_guess(extract, name):
    text = NDA_TEXT.replace("Globex Inc.", name)
    with pytest.raises(ValueError, match="can't tell which company"):
        extract({1: text})
    with pytest.raises(ValueError, match="is not in counterparties.yaml"):
        extract({1: text}, {"counterparty": (name, 1, name)})


def test_the_model_naming_us_as_the_counterparty_is_rejected(extract):
    nda, _, tasks = extract({1: NDA_TEXT}, {"counterparty": ("Example Corp", 1, "Example Corp")})
    assert nda.counterparty_id == "C3"  # Globex, from the pattern
    assert nda.review_status is ReviewStatus.NEEDS_REVIEW
    assert any(t.field_name == "counterparty" and "our own company" in t.reason for t in tasks)


def test_naming_two_known_companies_lowers_confidence(extract):
    text = NDA_TEXT.replace("and Globex Inc.", "and Acme Robotics LLC, part of Acme Corporation.")
    nda = extract({1: text}, {"counterparty": ("Acme Robotics LLC", 1, "Acme Robotics LLC")}).nda
    assert (nda.counterparty_id, nda.confidence["counterparty"]) == ("C2", 0.3)
    assert nda.review_status is ReviewStatus.NEEDS_REVIEW


def test_other_documents_are_refused(extract):
    with pytest.raises(ValueError, match="not an NDA: Amendment"):
        extract({1: "FIRST AMENDMENT\n\n" + NDA_TEXT})


def test_the_writer_never_overwrites(extract, tmp_path):
    nda = extract({1: NDA_TEXT}).nda
    write_nda(nda, {1: NDA_TEXT}, tmp_path)
    with pytest.raises(FileExistsError):
        write_nda(nda, {1: NDA_TEXT}, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["N9-globex.md"]


def test_the_writer_leaves_nothing_behind_when_a_file_would_not_load(extract, tmp_path):
    nda = extract({1: NDA_TEXT}).nda
    with pytest.raises(ValueError):
        write_nda(nda, {1: "Different text"}, tmp_path)
    with pytest.raises(ValueError):  # page text that looks like a page heading
        write_nda(nda, {1: NDA_TEXT + "\n\n## Page 2\n\nmore"}, tmp_path)
    assert list(tmp_path.iterdir()) == []
