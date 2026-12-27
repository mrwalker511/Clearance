"""From the ingest text files to a record: a word OCR was unsure of must reach a person."""

import shutil
from datetime import date
from pathlib import Path

import pytest

from clearance.extract import config, extract_nda, read_text_file
from clearance.extract.quotes import weak_words_in
from clearance.extract.score import band
from clearance.ingest import text as ingest
from clearance.models import Counterparty, ReviewStatus, SharingStatus
from clearance.rules.status import HIGH_CONFIDENCE, evaluate

PDFS = Path(__file__).parents[1] / "fixtures" / "pdfs"
SIGNED = """NONDISCLOSURE AGREEMENT

This Agreement is effective as of March 7, 2016 between Example Corp and Globex Inc.

Example Corp
By: /s/ Jordan Sample

Globex Inc.
By: /s/ Robin Specimen"""

needs_ocr = pytest.mark.skipif(
    not (shutil.which("ocrmypdf") and shutil.which("tesseract")),
    reason="OCR tools missing. See docs/setup.md",
)


def save(folder, pages, ocr_pages) -> Path:
    """Write the file with the real ingest code, so the two sides can't drift apart."""
    path = folder / "a.md"
    path.write_text(ingest.to_markdown("/nda/a.pdf", "a" * 64, pages, ocr_pages), encoding="utf-8")
    return path


def test_reads_what_ingest_writes(tmp_path):
    words = [{"word": "7,", "confidence": 0.6}, {"word": "7,", "confidence": 0.2}]
    ocr_pages = {
        2: ingest.OcrPage("two", 0.95, []),
        3: ingest.OcrPage("three", 0.86, words),
        4: ingest.OcrPage("", 0.0, []),
    }
    file = read_text_file(save(tmp_path, {1: "one", 2: "two", 3: "three", 4: ""}, ocr_pages))
    assert file.pages == {1: "one", 2: "two", 3: "three", 4: ""}
    assert (file.source_path, file.sha256) == ("/nda/a.pdf", "a" * 64)
    assert file.poor_ocr_pages == {3, 4}  # page 1 has no score because it needed no OCR
    assert file.weak_words == {3: {"7,": 0.2}}


def test_a_file_without_the_weak_word_list_is_refused(tmp_path):
    path = save(tmp_path, {1: "one"}, {})
    path.write_text(
        path.read_text(encoding="utf-8").replace("ocr_weak_words: {}\n", ""), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="no ocr_weak_words.*run the text step again"):
        read_text_file(path)


def test_a_file_with_a_missing_page_is_refused(tmp_path):
    path = save(tmp_path, {1: "one", 2: "two"}, {})
    path.write_text(path.read_text(encoding="utf-8").split("## Page 2")[0], encoding="utf-8")
    with pytest.raises(ValueError, match="all of its 2 pages"):
        read_text_file(path)


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("as of March 7, 2016", 'OCR was unsure of "7," (0.40)'),
        ("March 7", 'OCR was unsure of "7," (0.40)'),  # stops partway through the word
        ("2016 between", None),
        ("", None),
    ],
)
def test_weak_words_in_a_quote(quote, expected):
    assert weak_words_in(quote, "effective as of\nMarch 7, 2016 between", {"7,": 0.4}) == expected


DATE_ANSWER = {"effective_date": ("2016-03-07", 1, "effective as of March 7, 2016")}


def test_a_date_with_a_weak_word_is_never_trusted(extract):
    """The pattern and the model agree, and the page scored well. The word is still in doubt."""
    trusted = extract({1: SIGNED}, DATE_ANSWER).nda
    assert trusted.confidence["effective_date"] >= HIGH_CONFIDENCE

    nda, _, tasks = extract({1: SIGNED}, DATE_ANSWER, weak_words={1: {"7,": 0.4}})
    assert nda.effective_date == date(2016, 3, 7)
    assert nda.confidence["effective_date"] < HIGH_CONFIDENCE  # what the rules engine checks
    assert nda.review_status is ReviewStatus.NEEDS_REVIEW
    [task] = [t for t in tasks if t.field_name == "effective_date"]
    assert 'OCR was unsure of "7," (0.40)' in task.reason


def test_a_weak_word_on_another_page_or_outside_the_quote_changes_nothing(extract):
    for weak_words in ({2: {"7,": 0.4}}, {1: {"between": 0.4}}):
        nda = extract({1: SIGNED, 2: "7,"}, DATE_ANSWER, weak_words=weak_words).nda
        assert nda.confidence["effective_date"] == config.BOTH_AGREE


@pytest.mark.parametrize("name", ["Jordan", "Robin"])
def test_a_weak_word_in_either_signature_puts_the_signed_status_in_doubt(extract, name):
    answers = {"signed_status": ("Fully", 1, "/s/ Robin Specimen")}
    assert extract({1: SIGNED}, answers).nda.confidence["signed_status"] == config.BOTH_AGREE
    nda, _, tasks = extract({1: SIGNED}, answers, weak_words={1: {name: 0.3}})
    assert nda.confidence["signed_status"] < HIGH_CONFIDENCE
    assert any(t.field_name == "signed_status" and f'"{name}"' in t.reason for t in tasks)


def test_the_weak_word_limit_is_below_high():
    assert band(config.WEAK_WORD_LIMIT) != "High"
    assert config.WEAK_WORD_LIMIT < HIGH_CONFIDENCE


TERM = "\n\nTerm. This Agreement remains in effect for a period of twenty-four (24) months."
FULL_ANSWERS = DATE_ANSWER | {
    "nda_type": ("Fixed", 1, "for a period of twenty-four (24) months"),
    "term_months": (24, 1, "for a period of twenty-four (24) months"),
    "signed_status": ("Fully", 1, "/s/ Robin Specimen"),
}


def test_an_unreadable_page_stops_the_rules_engine_from_saying_active(extract):
    """Page 1 reads perfectly. Page 2 could hold a clause that changes the answer."""
    pages = {1: SIGNED + TERM, 2: ""}
    during_term = date(2017, 1, 1)

    blank = extract(pages, FULL_ANSWERS).nda  # a blank page that needed no OCR
    assert evaluate(blank, [], during_term).sharing_status is SharingStatus.ACTIVE

    nda, _, tasks = extract(pages, FULL_ANSWERS, poor_ocr_pages=frozenset({2}))
    result = evaluate(nda, [], during_term)
    assert (result.sharing_status, result.rule_fired[:2]) == (SharingStatus.NEEDS_REVIEW, "A1")
    assert nda.review_status is ReviewStatus.NEEDS_REVIEW
    assert nda.survival_basis is None  # not "the NDA has no survival clause"
    assert any(t.field_name is None and "any words on page 2" in t.reason for t in tasks)


def test_a_poor_page_with_words_is_not_called_unreadable(extract):
    pages = {1: SIGNED + TERM, 2: "Schedule A"}
    nda, _, tasks = extract(pages, FULL_ANSWERS, poor_ocr_pages=frozenset({2}))
    assert nda.confidence["nda_type"] == config.BOTH_AGREE
    assert not any("could not read" in t.reason for t in tasks)


def test_an_unreadable_first_page_is_named_in_the_error(extract):
    with pytest.raises(ValueError, match="could not read any words on page 1"):
        extract({1: "", 2: "Term."}, {}, poor_ocr_pages=frozenset({1}))


@pytest.fixture(scope="module")
def poor_scan(tmp_path_factory):
    pages, ocr_pages = ingest.extract((PDFS / "poor-scan-initech.pdf").read_bytes())
    return read_text_file(save(tmp_path_factory.mktemp("scan"), pages, ocr_pages))


@needs_ocr
@pytest.mark.parametrize(
    "answer",
    [
        None,  # patterns only
        {},  # the model finds no date
        {"value": "2016-03-01", "from": "effective", "to": "2016"},  # it guesses the lost day
        {"value": "2016-03-01", "quote": "effective as of March 1, 2016"},  # it repairs the quote
        {"value": "2016", "from": "effective", "to": "2016"},
    ],
)
def test_no_date_from_the_misread_line_is_accepted(poor_scan, answer):
    """The scan says "March 1, 2016", but OCR lost the 1."""
    assert poor_scan.poor_ocr_pages == {1}
    [line] = [line for line in poor_scan.pages[1].splitlines() if "effective as of" in line]
    assert "March 1, 2016" not in line
    [weak_word] = [w for w in poor_scan.weak_words[1] if w.startswith("March")]

    reply = {}
    if answer:
        quote = answer.get("quote") or line[line.index("effective") : line.index("2016") + 4]
        reply = {"effective_date": {"value": answer["value"], "page": 1, "quote": quote}}
    nda, _, tasks = extract_nda(
        poor_scan.pages,
        nda_id="N9",
        source_url="https://sharepoint.example.com/made-up.pdf",
        sha256=poor_scan.sha256,
        our_names=["Example Corp"],
        counterparties=[Counterparty(id="C1", legal_name="Initech LLC")],
        aliases=[],
        poor_ocr_pages=poor_scan.poor_ocr_pages,
        weak_words=poor_scan.weak_words,
        ask=None if answer is None else lambda pages, our_names: reply,
    )
    assert nda.effective_date is None
    assert nda.review_status is ReviewStatus.NEEDS_REVIEW
    reasons = [t.reason for t in tasks if t.field_name == "effective_date"]
    assert reasons
    if answer and answer["value"] == "2016-03-01" and "quote" not in answer:
        assert any(weak_word in reason for reason in reasons)
    # The company's name was hard to read too, so it is not trusted either.
    assert nda.confidence["counterparty"] < HIGH_CONFIDENCE
