"""Regular expressions: dates, lengths of time, notice periods, governing law and signatures.

They propose values only from wording they recognize. Anything unclear is left for the model or
for a person. If a page says two different things, both are returned and the score drops.
"""

import re
from collections.abc import Iterator
from datetime import date
from typing import NamedTuple

from clearance.models import (
    DayBasis,
    Direction,
    NdaType,
    Party,
    SignedStatus,
    SurvivalBasis,
    normalize_name,
)


class Found(NamedTuple):
    field: str
    value: bool | int | date | str
    page: int
    quote: str


class Duration(NamedTuple):
    months: int | None  # set for months and years
    days: int | None  # set for days
    business: bool
    start: int
    end: int


class Signature(NamedTuple):
    party: Party
    name: str
    title: str | None
    signed_date: date | None
    page: int
    quote: str


# ---------- dates ----------

MONTH_NAMES = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)  # fmt: skip
_MONTH = r"(?P<{0}>" + "|".join(f"{m[:3]}(?:{m[3:]})?" for m in MONTH_NAMES) + r"|sept)\.?"
DATE = re.compile(
    r"\b(?:"
    r"(?P<y1>\d{4})-(?P<m1>\d{2})-(?P<d1>\d{2})"
    + rf"|{_MONTH.format('m2')}\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y2>\d{{4}})"
    + r"|(?P<d3>\d{1,2})(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?"
    + rf"{_MONTH.format('m3')},?\s+(?P<y3>\d{{4}})"
    + r"|(?P<m4>\d{1,2})/(?P<d4>\d{1,2})/(?P<y4>\d{4})"
    r")\b",
    re.IGNORECASE,
)


def find_dates(text: str) -> list[tuple[date, re.Match]]:
    """Every full date. 03/04/2021 is skipped because it could be March 4 or April 3."""
    found = []
    for match in DATE.finditer(text):
        form = next(n for n in "1234" if match[f"y{n}"])
        year, month, day = (match[f"{part}{form}"] for part in "ymd")
        if not month.isdigit():
            month = next(i for i, m in enumerate(MONTH_NAMES, 1) if m[:3] == month[:3].lower())
        year, month, day = int(year), int(month), int(day)
        if form == "4":
            if month <= 12 and day <= 12 and month != day:
                continue
            if month > 12:
                month, day = day, month
        try:
            found.append((date(year, month, day), match))
        except ValueError:  # for example February 30
            continue
    return found


# ---------- lengths of time ----------

NUMBERS = {
    word: number
    for number, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen".split(),
        1,
    )
} | {
    word: number * 10
    for number, word in enumerate(
        "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2
    )
}
_WORD = "(?:" + "|".join([*sorted(NUMBERS, key=len, reverse=True), "hundred"]) + ")"
DURATION = re.compile(
    rf"\b(?:(?P<words>{_WORD}(?:(?:\s*-\s*|\s+(?:and\s+)?){_WORD})*)[\s-]*)?"
    r"(?:\(?(?P<digits>\d{1,3})\)?[\s-]*)?"
    r"(?:(?:full|consecutive|calendar|(?P<business>business|working))\s+)?"
    r"(?P<unit>day|month|year)s?\b",
    re.IGNORECASE,
)


def _number(words: str) -> int:
    total = 0
    for word in re.findall(r"[a-z]+", words.lower()):
        total = (total or 1) * 100 if word == "hundred" else total + NUMBERS.get(word, 0)
    return total


def find_durations(text: str) -> list[Duration]:
    """Every length of time. "twenty-four (36) months" is skipped: the two numbers disagree."""
    found = []
    for match in DURATION.finditer(text):
        words = _number(match["words"]) if match["words"] else None
        digits = int(match["digits"]) if match["digits"] else None
        if (words is None and digits is None) or (words and digits is not None and words != digits):
            continue
        number = digits if digits is not None else words
        unit = match["unit"].lower()
        if number == 0:
            continue
        found.append(
            Duration(
                months=None if unit == "day" else number * (12 if unit == "year" else 1),
                days=number if unit == "day" else None,
                business=bool(match["business"]),
                start=match.start(),
                end=match.end(),
            )
        )
    return found


# ---------- names ----------

_SUFFIX = (
    r"(?:incorporated|inc|l\.?l\.?c|limited|ltd|corporation|corp|company|co|plc|gmbh"
    r"|l\.?l\.?p|l\.?p)\b\.?"
)


def name_pattern(name: str) -> str:
    """Match a company name with any suffix, but not the start of a longer company name."""
    core = r"[\s,.&-]+".join(re.escape(word) for word in normalize_name(name).split())
    return rf"(?<!\w)(?i:{core})(?:,?\s+(?i:{_SUFFIX}))?(?!\w)(?![ ]+[A-Z])"


def find_name(names: list[str], pages: dict[int, str]) -> tuple[int, str] | None:
    """The page and exact text of the first mention of any of these names."""
    for page, text in pages.items():
        for name in names:
            if normalize_name(name) and (match := re.search(name_pattern(name), text)):
                return page, " ".join(match[0].split())
    return None


# ---------- signatures ----------

SIGNATURE = re.compile(
    r"(?:/s/|\b(?i:docusigned by:))\s*(?P<name>[A-Z][\w.'’-]*(?:[ \t]+[A-Z][\w.'’-]*){1,3})"
)
BLANK_SIGNATURE = re.compile(
    r"\b(?:By|Signature|Signed)\b[^\n:_]{0,40}:?[ \t]*_{3,}", re.IGNORECASE
)


def find_signatures(
    pages: dict[int, str], our_names: list[str], their_names: list[str]
) -> tuple[list[Signature], list[Found]]:
    """Signatures, and the signed status they prove.

    Each signature belongs to the closest company name before it. Two signatures from the same
    side do not make a fully signed copy, and neither does one next to a blank line.
    """
    signatures, unclear, blank = [], False, None
    for page, text in pages.items():
        names = [
            (match.start(), party)
            for party, known in ((Party.US, our_names), (Party.THEM, their_names))
            for name in known
            if normalize_name(name)
            for match in re.finditer(name_pattern(name), text)
        ]
        for match in SIGNATURE.finditer(text):
            before = [n for n in names if n[0] < match.start()]
            if not before:
                unclear = True
                continue
            line = text[match.start() :].split("\n\n")[0]
            line = line[: max(line.find("\n", match.end() - match.start()), 0) or None]
            dates = find_dates(line)
            title = re.match(r"\s*,\s*([A-Z][A-Za-z &-]+?)\s*(?:,|$)", line[len(match[0]) :])
            signatures.append(
                Signature(
                    party=max(before)[1],
                    name=match["name"].strip(),
                    title=title[1] if title else None,
                    signed_date=dates[0][0] if len(dates) == 1 else None,
                    page=page,
                    quote=" ".join(line.split()),
                )
            )
        if match := BLANK_SIGNATURE.search(text):
            blank = (page, " ".join(match[0].split()))

    parties = {s.party for s in signatures}
    if unclear or not (signatures or blank):
        return signatures, []
    if not signatures:
        return [], [Found("signed_status", SignedStatus.UNSIGNED.value, *blank)]
    status = SignedStatus.PARTIALLY if blank or len(parties) == 1 else SignedStatus.FULLY
    proof = next((s for s in signatures if s.party is Party.THEM), signatures[0])
    return signatures, [Found("signed_status", status.value, proof.page, proof.quote)]


# ---------- clauses ----------


def _sentences(text: str) -> Iterator[str]:
    """Split on a semicolon, or on a full stop before a capital. "Inc. The" splits too."""
    yield from re.split(r"(?<=[.;])\s+(?=[A-Z(\"“]|(?<=;\s)\w)", " ".join(text.split()))


def _has(pattern: str, text: str) -> re.Match | None:
    return re.search(pattern, text, re.IGNORECASE)


# Sentences about how long information is protected, not how long the agreement runs.
SURVIVAL = (
    r"surviv|obligation|protected|in\s+(?:strict\s+)?confidence"
    r"|confidential\w*\s+(?:shall|will)|each\s+disclosure"
)
RENEWS = r"(?:automatic\w*|auto)[\s-]+(?:be\s+)?(?:renew|extend)|renews?\s+automatic"
NOT_RENEW = r"\bnot\s+(?:be\s+)?(?:automatic\w*\s+)?(?:renew|extend)"
# Sentences about another agreement, or about hiring and competing.
OTHER_TERMS = (
    r"supersede|\breplaces\b|\b(?:prior|previous|earlier|existing)\s+(?:\w+\s+)?agreement"
    r"|solicit|compet|restriction|exclusiv"
)
# Notices that have nothing to do with ending or renewing the NDA.
OTHER_NOTICE = r"\bcure\b|\bbreach|\bdefault|subpoena|court|compel|legally\s+required"


def find_fields(pages: dict[int, str], our_names: list[str], their_names: list[str]) -> list[Found]:
    """Every value the patterns recognize. The same field can appear more than once."""
    found: list[Found] = []
    fallback_dates: list[Found] = []
    for page, text in pages.items():
        for sentence in _sentences(text):
            if _has(OTHER_TERMS, sentence):
                continue

            def add(field: str, value: object, quote: str, page: int = page) -> None:
                found.append(Found(field, value, page, quote.strip()))

            _dates(sentence, add, fallback_dates, page)
            _term(sentence, add)
            _notices(sentence, add)
            _survival(sentence, add)
            _type(sentence, add)
            _other(sentence, add, our_names, their_names)
        if page == min(pages) and (
            title := _has(
                r"\bmutual\s+(?:non-?\s?disclosure|confidentiality)(?:\s+agreement)?", text[:300]
            )
        ):
            add("direction", Direction.MUTUAL.value, " ".join(title[0].split()))
    if not any(f.field == "effective_date" for f in found):
        found += fallback_dates
    return found


def _dates(sentence, add, fallback_dates, page) -> None:
    for day, match in find_dates(sentence):
        before, after = sentence[: match.start()], sentence[match.end() :]
        lead = _has(
            r"(?:\beffective(?:\s+date)?[\"”']?\)?\s*(?:(?:is|means|shall\s+be|as\s+of|on|from|:)\s*)*"
            r"(?:the\s+|this\s+)*)$",
            before,
        )
        tail = _has(r"^\s*\(?(?:the\s+)?[\"“']?effective\s+date", after)
        if lead or tail:
            start = lead.start() if lead else match.start()
            add("effective_date", day, sentence[start : match.end() + (tail.end() if tail else 0)])
        elif lead := _has(r"\b(?:entered\s+into|made)\b[\w\s]{0,30}$", before):
            quote = sentence[lead.start() : match.end()]
            fallback_dates.append(Found("effective_date", day, page, quote))
        if _has(r"\b(?:engagement|project|services)\b", before):
            if lead := _has(r"\b(?:begin|start|commenc)\w*\s+(?:on\s+)?$", before):
                add("engagement_start_date", day, sentence[lead.start() : match.end()])
            elif lead := _has(r"\b(?:end|conclud|complet)\w*\s+(?:on|by)\s+$", before):
                add("engagement_end_date", day, sentence[lead.start() : match.end()])


def _term(sentence, add) -> None:
    if _has(SURVIVAL, sentence):
        return
    renews = _has(r"\b(?:renew|extend)\w*", sentence)
    for d in find_durations(sentence):
        if d.months is None:
            continue
        before, after = sentence[: d.start], sentence[d.end :]
        cap = _has(
            r"\b(?:no|not)\s+later\s+than\s+$|\bnot\s+(?:to\s+)?exceed\s+$|\bmaximum\s+of\s+$"
            r"|\bin\s+no\s+event\b.{0,40}\b(?:than|beyond|exceed)\s+$",
            before,
        )
        if cap:
            tail = _has(r"^\s+(?:after|from|following)\s+(?:the\s+)?effective\s+date", after)
            if tail or not _has(r"^\W*\s*(?:before|prior|after|from|following|notice)", after):
                add(
                    "outer_limit_months",
                    d.months,
                    sentence[cap.start() : d.end + (tail.end() if tail else 0)],
                )
        elif renews and renews.start() < d.start and _has(RENEWS, before):
            lead = _has(
                r"\b(?:successive|additional|further|consecutive|for)\b[\w\s]{0,30}$", before
            )
            if lead and not _has(r"^\W*\s*(?:prior|before|written|notice)", after):
                add("renewal_term_months", d.months, sentence[lead.start() : d.end])
        elif lead := _has(
            r"\bterm\s*:\s*$|\bterm\b[^,.;]{0,40}\s(?:of|is|be|for)\s+(?:an?\s+)?(?:period\s+of\s+)?$"
            r"|\b(?:effect|force|valid|continues?|remains?)\b[^,.;]{0,40}\bfor\s+(?:an?\s+)?"
            r"(?:initial\s+)?(?:(?:period|term)\s+of\s+)?$",
            before,
        ):
            add("term_months", d.months, sentence[lead.start() : d.end])
        elif (lead := _has(r"\b(?:expires?|terminates?|ends?)\s+$", before)) and (
            tail := _has(r"^\s+(?:after|from|following)\s+(?:the\s+)?effective\s+date", after)
        ):
            add("term_months", d.months, sentence[lead.start() : d.end + tail.end()])


def _notices(sentence, add) -> None:
    if not _has(r"\bnotice|\bnotify", sentence) or _has(OTHER_NOTICE, sentence):
        return
    renews = _has(r"\brenew|\bnon-?\s?renew|\bextend", sentence)
    for d in find_durations(sentence):
        if d.days is None:
            continue
        before, after = sentence[: d.start], sentence[d.end :]
        verbs = list(re.finditer(r"renew|\bterminat|\bends?\b|\bcancel", before, re.IGNORECASE))
        if not verbs:
            continue
        tail = _has(
            r"^['’]?\s*(?:(?:prior|advance|written)\s+)*notice"
            r"|^\s+(?:after|before|prior\s+to|from|following)\b[^,.;]*",
            after,
        )
        if not tail:
            continue
        before_end = _has(
            r"(?:prior\s+to|before)\b[^,.;]*\b(?:ends?|expir\w+|anniversary|renewal|term)\b", after
        )
        if "renew" in verbs[-1][0].lower() or (renews and before_end):
            field = "nonrenewal_notice_days"
        elif renews and not before_end and len(verbs) > 1:
            continue  # one sentence covers both kinds of notice, so it is not clear which this is
        else:
            field = "termination_notice_days"
        quote = sentence[d.start : d.end + tail.end()]
        add(field, d.days, quote)
        # Calendar is what a file says by default. It matters only if another notice differs.
        basis = DayBasis.BUSINESS if d.business else DayBasis.CALENDAR
        add("day_basis", basis.value, quote)


def _survival(sentence, add) -> None:
    if not _has(SURVIVAL, sentence):
        return
    trade_secret = _has(r"\btrade\s+secrets?\b", sentence)
    if trade_secret and (
        tail := _has(r"\b(?:as|so)\s+long\s+as\b[^.;]*|\bindefinitely|\bperpetu\w+", sentence)
    ):
        start, end = min(trade_secret.start(), tail.start()), max(trade_secret.end(), tail.end())
        add("trade_secret_carveout", True, sentence[start:end])
    # Only the trade secrets may last forever, so do not read this as all information.
    forever = _has(r"\b(?:indefinitely|perpetual(?:ly)?|in\s+perpetuity)\b", sentence)
    if forever and not trade_secret:
        lead = _has(r"\bsurviv\w*\b", sentence[: forever.start()])
        start = lead.start() if lead else forever.start()
        add("survival_basis", SurvivalBasis.PERPETUAL.value, sentence[start : forever.end()])
    for d in find_durations(sentence):
        if d.months is None:
            continue
        after = sentence[d.end :]
        disclosed = _has(
            r"^\s+(?:from|after|following)\s+(?:the\s+)?(?:date\s+of\s+)?(?:\w+\s+){0,3}?"
            r"(?:disclosures?|disclosed|receipt)\b",
            after,
        )
        ended = _has(
            r"^\s+(?:from|after|following)\s+(?:the\s+)?(?:\w+\s+){0,4}?"
            r"(?:terminat\w+|expir\w+|ends?\b)(?:\s+of\s+(?:this|the)\s+agreement)?",
            after,
        )
        # "survive any termination of this Agreement for two years"
        survives = _has(
            r"\bsurviv\w*\b[^,.;]{0,40}\b(?:terminat|expir)\w+[^,.;]{0,40}\bfor\b[^,.;]{0,20}$",
            sentence[: d.start],
        )
        if survives and not disclosed:
            quote = sentence[survives.start() : d.end]
            add("survival_basis", SurvivalBasis.FROM_END.value, quote)
            add("survival_months", d.months, quote)
        elif tail := disclosed or ended:
            basis = SurvivalBasis.FROM_DISCLOSURE if disclosed else SurvivalBasis.FROM_END
            quote = sentence[d.start : d.end + tail.end()]
            add("survival_basis", basis.value, quote)
            add("survival_months", d.months, quote)


def _type(sentence, add) -> None:
    if _has(SURVIVAL, sentence):
        return
    if (renews := _has(rf"(?:{RENEWS})[^,.;]*", sentence)) and not _has(NOT_RENEW, sentence):
        add("nda_type", NdaType.AUTO_RENEW.value, renews[0])
    if match := _has(
        r"\buntil\s+(?:the\s+)?(?:completion|conclusion|end|termination)\s+of\s+(?:the\s+)?"
        r"(?P<what>project\s+\w+|engagement|project|services|discussions|evaluation|transaction)",
        sentence,
    ):
        add("nda_type", NdaType.ENGAGEMENT.value, match[0])
        if re.fullmatch(r"Project\s+[A-Z]\w*", match["what"]):
            add("engagement_name", match["what"], match[0])
    if match := _has(
        r"\b(?:shall\s+|will\s+)?(?:continues?|remains?)\b[^,.;]{0,40}\buntil\s+(?:it\s+is\s+)?"
        r"terminated(?:\s+by\s+(?:either|any)\s+party)?"
        r"|\bno\s+fixed\s+(?:end\s+date|term|expiration)"
        r"|\b(?:continues?|remains?)\s+(?:in\s+(?:full\s+force\s+and\s+)?effect\s+)?indefinitely",
        sentence,
    ):
        add("nda_type", NdaType.EVERGREEN.value, match[0])


def _other(sentence, add, our_names, their_names) -> None:
    if match := _has(
        r"\b(?:governed|construed)\b.*?\blaws\s+of\s+(?:the\s+)?"
        r"(?:(?:state|commonwealth|province)\s+of\s+)?"
        r"(?P<place>(?-i:[A-Z][a-z]+(?:\s+(?:and\s+)?[A-Z][a-z]+){0,2}))",
        sentence,
    ):
        quote = match[0][_has(r"\blaws\s+of\b(?!.*\blaws\s+of\b)", match[0]).start() :]
        add("governing_law", match["place"], quote)
    if match := _has(r"\bdisclosed\s+by\s+(.{2,80}?)\s+to\s+", sentence):
        for names, direction in (
            (our_names, Direction.WE_DISCLOSE),
            (their_names, Direction.THEY_DISCLOSE),
        ):
            if find_name(names, {1: match[1]}):
                add("direction", direction.value, match[0])
