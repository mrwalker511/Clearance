import pytest

from clearance.extract import DocType, classify

SIGNED = "\n\nSigned for Example Corp: /s/ Jordan Sample"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("MUTUAL NONDISCLOSURE AGREEMENT\n\nThis Agreement is made", DocType.NDA),
        ("Confidentiality Agreement", DocType.NDA),
        ("Globex Inc.\n1 Sample St\nTest Town\nUSA\nNON-DISCLOSURE AGREEMENT", DocType.NDA),
        ("FIRST AMENDMENT\nto the Nondisclosure Agreement", DocType.AMENDMENT),
        ("NONDISCLOSURE AGREEMENT\nAmendment No. 2", DocType.AMENDMENT),
        ("RENEWAL OF NONDISCLOSURE AGREEMENT", DocType.RENEWAL),
        ("NOTICE OF TERMINATION", DocType.TERMINATION),
        ("Dear Sam,\n\nWe hereby terminate the Nondisclosure Agreement.", DocType.TERMINATION),
        ("March 1\nSam Sample\nTest Town\nRe: Termination of NDA", DocType.TERMINATION),
        ("NOTICE OF NON-RENEWAL\nof the Nondisclosure Agreement", DocType.NON_RENEWAL),
        ("DRAFT\nNONDISCLOSURE AGREEMENT", DocType.DRAFT),
        ("MASTER SERVICES AGREEMENT\nSee also the nondisclosure agreement", DocType.NOT_AN_NDA),
        ("INVOICE 1234", DocType.NOT_AN_NDA),
    ],
)
def test_document_type(text, expected):
    assert classify({1: text})[0] is expected


def test_clauses_in_the_body_do_not_change_the_type():
    text = "NONDISCLOSURE AGREEMENT\nThis Agreement lasts until termination,\nrenewal or amendment."
    assert classify({1: text})[0] is DocType.NDA


def test_draft_watermark_on_a_later_page():
    assert classify({1: "NONDISCLOSURE AGREEMENT", 2: "DRAFT\nTerm."})[0] is DocType.DRAFT


def test_unsigned_copies_are_flagged():
    title = "NONDISCLOSURE AGREEMENT"
    assert classify({1: title + SIGNED})[1] is False
    assert classify({1: title + "\n\nBy: ____________"})[1] is True


def test_a_docusign_envelope_id_alone_is_not_a_signature():
    # The id is stamped on every page before anyone signs.
    assert classify({1: "DocuSign Envelope ID: 1234-ABCD\nNONDISCLOSURE AGREEMENT"})[1] is True
