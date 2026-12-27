"""Read a termination or non-renewal letter. Patterns only: a person always checks the result.

A value found by pattern alone scores below what the rules engine trusts. So a linked letter moves
its NDA to Needs Review until an attorney sets the event's review_status to Verified.
"""

import re

from clearance.models import (
    NDA,
    AgreementEvent,
    EventType,
    Evidence,
    ReviewTask,
    SignedStatus,
)

from .patterns import SIGNATURE, find_dates
from .quotes import squash, weak_words_in
from .score import score
from .text_file import TextFile

# What comes right before a date says what the date is.
AGREEMENT_DATE = re.compile(
    r"\b(?:agreement|NDA)\b[^;]{0,120}?\b(?:dated|made|entered\s+into)(?:\s+(?:as\s+of|on))?\s*$",
    re.IGNORECASE,
)
RECEIVED = re.compile(
    r"(?:RECEIVED|^\s*(?i:(?:date\s+)?received))(?:\s+(?i:on))?[\s:]*$", re.MULTILINE
)
SENT = re.compile(r"^[ \t]*date[ \t]*:[ \t]*$", re.IGNORECASE | re.MULTILINE)
ENDS = re.compile(
    r"\beffective(?:\s+date)?(?:\s+of\s+termination)?(?:\s+(?:is|will\s+be|shall\s+be))?\s*:?"
    r"(?:\s*(?:as\s+of|on|from))?\s*$"
    r"|\b(?:terminat\w+|ends?|ending)\b[^.;]{0,80}\b(?:on|as\s+of)\s*$",
    re.IGNORECASE,
)

Values = dict[str, list[tuple[object, int, str]]]  # field name: value, page and quote


def read_letter(
    file: TextFile, event_type: EventType, event_id: str, nda: NDA, source_url: str
) -> tuple[AgreementEvent, list[ReviewTask]]:
    """Read the letter as an event of this NDA. Raises ValueError if it is about another one."""
    found = _find(file.pages, event_type, nda)
    evidence, confidence, values = {}, {}, {}
    problems: list[tuple[str | None, str]] = [
        (
            None,
            f"{event_type} {event_id} was linked because {nda.nda_id} is this company's only NDA. "
            f"Check the letter, then set review_status to Verified in the event's file",
        )
    ]
    for name, options in found.items():
        if len({value for value, _, _ in options}) > 1:
            dates = ", ".join(dict.fromkeys(str(value) for value, _, _ in options))
            problems.append((name, f"The letter gives more than one: {dates}"))
            continue
        value, page, quote = options[0]
        unsure = weak_words_in(quote, file.pages[page], file.weak_words.get(page, {}))
        points, reasons = score(name, value, [value], [], page in file.poor_ocr_pages, unsure)
        values[name], confidence[name] = value, points
        evidence[name] = Evidence(page=page, quote=quote)
        problems.append((name, f"{value}, confidence {points:.2f}: {'; '.join(reasons)}"))
    if "signed_status" not in values:
        problems.append(("signed_status", "No signature found in the text"))
    if "notice_received_date" not in values and "effective_date" not in values:
        problems.append(
            ("notice_received_date", "Not found. The rules need it to work out the end")
        )
    for page in sorted(file.poor_ocr_pages):
        if not file.pages[page]:
            problems.append((None, f"OCR could not read any words on page {page}"))

    event = AgreementEvent(
        event_id=event_id,
        nda_id=nda.nda_id,
        event_type=event_type,
        on_file=True,
        source_url=source_url,
        sha256=file.sha256,
        confidence=confidence,
        evidence=evidence,
        **values,
    )
    return event, [
        ReviewTask(id=f"{event_id}-{number}", nda_id=nda.nda_id, field_name=name, reason=reason)
        for number, (name, reason) in enumerate(problems, 1)
    ]


def _find(pages: dict[int, str], event_type: EventType, nda: NDA) -> Values:
    found: Values = {}
    for page, text in pages.items():
        for day, match in find_dates(text):
            before = text[: match.start()]
            if lead := AGREEMENT_DATE.search(before):
                if nda.effective_date and day != nda.effective_date:
                    raise ValueError(
                        f"the letter is about an agreement dated {day}, but {nda.nda_id} "
                        f"started {nda.effective_date}"
                    )
                continue
            if day == nda.effective_date:
                continue  # "the Agreement effective March 1, 2019"
            line = text[text.rfind("\n", 0, match.start()) + 1 :].split("\n")[0]
            if lead := RECEIVED.search(before):
                name = "notice_received_date"
            elif event_type is EventType.TERMINATION and (lead := ENDS.search(before)):
                name = "effective_date"
            elif (lead := SENT.search(before)) or line.strip(" .") == match[0]:
                name = "notice_sent_date"
            else:
                continue
            if nda.effective_date and day < nda.effective_date:
                raise ValueError(
                    f"the letter's date {day} is before {nda.nda_id} started, "
                    f"{nda.effective_date}, so it is about an earlier agreement"
                )
            start = lead.start() if lead else match.start()
            found.setdefault(name, []).append((day, page, squash(text[start : match.end()])))
        # One side sends a letter, so one signature is enough.
        if match := SIGNATURE.search(text):
            quote = (SignedStatus.FULLY.value, page, squash(match[0]))
            found.setdefault("signed_status", []).append(quote)
    return found
