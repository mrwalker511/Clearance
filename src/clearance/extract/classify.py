"""Decide what kind of document this is, by keywords. Also flags copies with no signature."""

import re
from enum import StrEnum
from itertools import takewhile

from .patterns import SIGNATURE


class DocType(StrEnum):
    NDA = "NDA"
    AMENDMENT = "Amendment"
    RENEWAL = "Renewal"
    TERMINATION = "Termination"
    # Not a termination: the NDA runs to the end of its period. The shared EventType has it too.
    NON_RENEWAL = "Non-renewal"
    DRAFT = "Draft"
    NOT_AN_NDA = "Not an NDA"


NDA_NAME = (
    r"non-?\s?disclosure|confidentiality\s+(?:and\s+\S+\s+)?agreement"
    r"|confidential\s+disclosure\s+agreement|\bNDA\b"
)
# Checked in this order against the title lines, because an amendment also names the NDA.
TITLES = (
    (DocType.NON_RENEWAL, r"non-?\s?renewal|not\s+to\s+renew"),
    (DocType.TERMINATION, r"\bterminat(?:ion|ing|e)\b"),
    (DocType.AMENDMENT, r"\bamendment\b|\baddendum\b"),
    (DocType.RENEWAL, r"\brenewal\b|\bextension\b"),
    (DocType.NDA, NDA_NAME),
)
# A letter may have no title.
LETTERS = (
    (DocType.NON_RENEWAL, r"\b(?:elects?|decided|intends?)\s+not\s+to\s+renew\b"),
    (DocType.TERMINATION, r"\bhereby\s+terminates?\b"),
)


def classify(pages: dict[int, str]) -> tuple[DocType, bool]:
    """Return the document type, and True if no signature was found in the text."""
    unsigned = not any(SIGNATURE.search(text) for text in pages.values())
    return _doc_type(pages), unsigned


def _doc_type(pages: dict[int, str]) -> DocType:
    first = pages[min(pages)] if pages else ""
    # A watermark is in capitals and can be on any page.
    if any(re.search(r"\bDRAFT\b", text) for text in pages.values()) or re.search(
        r"for discussion purposes only", first, re.IGNORECASE
    ):
        return DocType.DRAFT

    lines = [line.strip() for line in first.splitlines() if line.strip()]
    subjects = [line for line in lines if re.match(r"(?:re|subject)\s*:", line, re.IGNORECASE)]
    # The title ends where the first sentence starts.
    heading = list(takewhile(lambda line: not line.startswith("This "), lines[:3]))
    title = "\n".join(line[:100] for line in heading + subjects)
    for doc_type, pattern in TITLES:
        if re.search(pattern, title, re.IGNORECASE):
            # "Services Agreement", with an NDA only mentioned on the next line, is not an NDA.
            name = next((line for line in heading if re.search(r"agreement", line, re.I)), "")
            if doc_type is DocType.NDA and name and not re.search(NDA_NAME, name, re.IGNORECASE):
                return DocType.NOT_AN_NDA
            return doc_type
    for doc_type, pattern in LETTERS:
        if re.search(pattern, first, re.IGNORECASE) and re.search(NDA_NAME, first, re.IGNORECASE):
            return doc_type
    # A letterhead can push the title down the page. Another contract's title rules it out.
    if not re.search(r"\bagreement\b", title, re.IGNORECASE) and re.search(
        NDA_NAME, first[:800], re.IGNORECASE
    ):
        return DocType.NDA
    return DocType.NOT_AN_NDA
