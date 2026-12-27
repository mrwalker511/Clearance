"""Turn the pages of one NDA into a scored record and a list of things to review."""

from collections.abc import Callable
from datetime import date
from typing import NamedTuple

from pydantic import TypeAdapter, ValidationError

from clearance.models import (
    NDA,
    Alias,
    Counterparty,
    DayBasis,
    EndDateSource,
    Engagement,
    Evidence,
    ExtractedField,
    ExtractionMethod,
    NdaType,
    ReviewStatus,
    ReviewTask,
    Signatory,
    SurvivalBasis,
    normalize_name,
)
from clearance.models.files import NOTHING_TO_QUOTE

from .classify import DocType, classify
from .llm import FIELDS, ask_model
from .patterns import Found, find_fields, find_name, find_signatures
from .quotes import check_quote, weak_words_in
from .score import band, same, score

# A weak value here can change a status, so the whole record goes to review.
STATUS_FIELDS = {
    "counterparty", "nda_type", "effective_date", "term_months", "outer_limit_months",
    "renewal_term_months", "nonrenewal_notice_days", "termination_notice_days", "day_basis",
    "survival_basis", "survival_months", "signed_status", "engagement_end_date",
}  # fmt: skip
ALWAYS_NEEDED = ("effective_date", "nda_type", "survival_basis")
NEEDED_FOR_TYPE = {
    NdaType.FIXED: ("term_months",),
    NdaType.AUTO_RENEW: ("term_months", "renewal_term_months"),
    NdaType.ENGAGEMENT: ("engagement_name", "engagement_end_date"),
}
ENGAGEMENT_TYPES = {
    "engagement_name": str | None,
    "engagement_start_date": date | None,
    "engagement_end_date": date | None,
}

AskModel = Callable[[dict[int, str], list[str]], dict[str, dict]]


class Extraction(NamedTuple):
    nda: NDA
    fields: list[ExtractedField]
    tasks: list[ReviewTask]


def extract_nda(
    pages: dict[int, str],
    *,
    nda_id: str,
    source_url: str,
    sha256: str,
    our_names: list[str],
    counterparties: list[Counterparty],
    aliases: list[Alias],
    poor_ocr_pages: frozenset[int] = frozenset(),
    weak_words: dict[int, dict[str, float]] | None = None,
    ask: AskModel | None = ask_model,
) -> Extraction:
    """Read one NDA. Pass ask=None to use patterns only, which sends every record to review."""
    unread = ", ".join(str(n) for n in pages if n in poor_ocr_pages and not pages[n].strip())
    unread = f"OCR could not read any words on page {unread}" if unread else ""
    doc_type, unsigned = classify(pages)
    if doc_type is not DocType.NDA:
        raise ValueError(f"{nda_id} is not an NDA: {doc_type}" + (f". {unread}" if unread else ""))

    def unsure(page: int, quote: str) -> str | None:
        return weak_words_in(quote, pages.get(page, ""), (weak_words or {}).get(page, {}))

    problems: list[tuple[str | None, str]] = []  # field name and reason, for the review queue
    if unread:
        problems.append((None, f"{unread}, so a clause may be missing"))
    if unsigned:
        problems.append((None, "No signature found in the text"))

    from_model, rejected = _checked_answers(ask(pages, our_names) if ask else {}, pages, unsure)
    problems += rejected
    them = from_model.get("counterparty")
    if them and any(same(them.value, ours) for ours in our_names):
        del from_model["counterparty"]
        problems.append(("counterparty", "The model's value was rejected: that is our own company"))

    companies = _companies_named(pages, counterparties, aliases)
    company = _match_company(from_model.get("counterparty"), companies, counterparties, aliases)
    their_names = [company.legal_name]
    their_names += [a.alias for a in aliases if a.counterparty_id == company.id]

    found = find_fields(pages, our_names, their_names)
    signatures, signed = find_signatures(pages, our_names, their_names)
    found += signed + companies
    if us := find_name(our_names, pages):
        found.append(Found("our_entity", us[1], *us))
    if not any(f.field == "nda_type" for f in found):
        found += [f._replace(field="nda_type", value="Fixed") for f in found if _is_term(f)]
    if not any(f.field == "day_basis" and f.value == DayBasis.BUSINESS for f in found):
        found = [f for f in found if f.field != "day_basis"]  # calendar is already the default

    fields = []
    for name in FIELDS:
        rules = [f for f in found if f.field == name]
        model = from_model.get(name)
        if not rules and not model:
            continue
        # On a conflict, use the model's value only if a pattern found it too.
        # The company is the exception, because it was matched from the model's answer.
        chosen = rules[0] if rules else model
        if model and (name == "counterparty" or any(same(model.value, r.value) for r in rules)):
            chosen = next((r for r in rules if same(r.value, model.value)), model)
        # The signed status rests on every signature, not only the one it quotes.
        proof = [chosen, *signatures] if name == "signed_status" else [chosen]
        doubts = dict.fromkeys(filter(None, (unsure(p.page, p.quote) for p in proof)))
        # An unread page could change how the agreement ends. The rules engine always checks the
        # score of nda_type, so a low one stops it from trusting the record.
        if unread and name == "nda_type":
            doubts[unread] = None
        points, reasons = score(
            name,
            chosen.value,
            [r.value for r in rules],
            [model.value] if model else [],
            chosen.page in poor_ocr_pages,
            "; ".join(doubts) or None,
        )
        fields.append(
            ExtractedField(
                nda_id=nda_id,
                field_name=name,
                value=chosen.value,
                page=chosen.page,
                quote=chosen.quote,
                confidence=points,
                method=ExtractionMethod.LLM if chosen is model else ExtractionMethod.RULE,
            )
        )
        if band(points) != "High":
            problems.append((name, f"{band(points)} confidence {points:.2f}: {'; '.join(reasons)}"))

    values = {f.field_name: f.value for f in fields}
    # Record "no survival clause" only if the model looked, found none, and no wording hints at one.
    if (
        ask
        and not unread
        and "survival_basis" not in values
        and not any(name in ("survival_basis", "survival_months") for name, _ in problems)
        and not any("surviv" in text.lower() for text in pages.values())
    ):
        values["survival_basis"] = SurvivalBasis.NONE.value

    needed = [*ALWAYS_NEEDED, *NEEDED_FOR_TYPE.get(values.get("nda_type"), ())]
    if values.get("survival_basis") in (SurvivalBasis.FROM_END, SurvivalBasis.FROM_DISCLOSURE):
        needed.append("survival_months")
    problems += [(name, "Not found") for name in needed if name not in values]

    needs_review = any(name is None or name in STATUS_FIELDS for name, _ in problems)
    evidence = {f.field_name: Evidence(page=f.page, quote=f.quote) for f in fields}
    end_date_evidence = evidence.pop("engagement_end_date", None)
    nda = NDA(
        **{name: value for name, value in values.items() if name in NDA.model_fields},
        nda_id=nda_id,
        counterparty_id=company.id,
        review_status=ReviewStatus.NEEDS_REVIEW if needs_review else ReviewStatus.UNREVIEWED,
        source_url=source_url,
        sha256=sha256,
        engagements=_engagement(nda_id, company.id, values, end_date_evidence),
        signatories=[
            Signatory(
                nda_id=nda_id,
                party=s.party,
                name=s.name,
                title=s.title,
                signed_date=s.signed_date,
                evidence=Evidence(page=s.page, quote=s.quote),
            )
            for s in signatures
        ],
        confidence={f.field_name: f.confidence for f in fields},
        evidence=evidence,
    )
    tasks = [
        ReviewTask(id=f"{nda_id}-{number}", nda_id=nda_id, field_name=name, reason=reason)
        for number, (name, reason) in enumerate(problems, 1)
    ]
    return Extraction(nda, fields, tasks)


def _checked_answers(
    answers: dict[str, dict],
    pages: dict[int, str],
    unsure: Callable[[int, str], str | None],
) -> tuple[dict[str, Found], list[tuple[str, str]]]:
    """Keep the model's answers that have the right type and a quote that proves them."""
    kept, rejected = {}, []
    for name in FIELDS:
        answer = answers.get(name) or {}
        raw = answer.get("value")
        if raw is None:
            continue
        field_type = (
            ENGAGEMENT_TYPES[name] if name in ENGAGEMENT_TYPES else NDA.__annotations__[name]
        )
        try:
            value = TypeAdapter(field_type).validate_python(raw)
        except ValidationError:
            rejected.append((name, f"The model's value was rejected: {raw!r} is not valid"))
            continue
        if value == NOTHING_TO_QUOTE.get(name):
            continue  # "the document does not say"
        problem = check_quote(name, value, answer.get("page"), answer.get("quote") or "", pages)
        if problem:
            doubt = unsure(answer.get("page"), answer.get("quote") or "")
            problem += f"; {doubt}" if doubt else ""
            rejected.append((name, f"The model's value {raw!r} was rejected: {problem}"))
            continue
        kept[name] = Found(name, value, answer["page"], " ".join(answer["quote"].split()))
    return kept, rejected


def _companies_named(
    pages: dict[int, str], counterparties: list[Counterparty], aliases: list[Alias]
) -> list[Found]:
    """Each known company the document names, once."""
    found = []
    for company in counterparties:
        names = [company.legal_name, *(a.alias for a in aliases if a.counterparty_id == company.id)]
        if match := find_name(names, pages):
            found.append(Found("counterparty", match[1], *match))
    return found


def _match_company(
    from_model: Found | None,
    companies: list[Found],
    counterparties: list[Counterparty],
    aliases: list[Alias],
) -> Counterparty:
    """The one known company this NDA is with. Never guess: a wrong match is a wrong answer."""
    if not from_model and len(companies) != 1:
        names = ", ".join(str(c.value) for c in companies) or "none"
        raise ValueError(f"can't tell which company this NDA is with. Known companies: {names}")
    name = str((from_model or companies[0]).value)
    key = normalize_name(name)
    ids = {c.id for c in counterparties if c.normalized_name == key}
    ids |= {a.counterparty_id for a in aliases if a.normalized_alias == key}
    if len(ids) != 1:
        problem = "matches several companies" if ids else "is not"
        raise ValueError(f"{name} {problem} in counterparties.yaml. Fix that file, then run again")
    return next(c for c in counterparties if c.id in ids)


def _is_term(found: Found) -> bool:
    return found.field == "term_months"


def _engagement(
    nda_id: str, counterparty_id: str, values: dict, end_date_evidence: Evidence | None
) -> list[Engagement]:
    if values.get("nda_type") != NdaType.ENGAGEMENT or "engagement_name" not in values:
        return []
    return [
        Engagement(
            id=f"{nda_id}-G1",
            name=values["engagement_name"],
            counterparty_id=counterparty_id,
            start_date=values.get("engagement_start_date"),
            end_date=values.get("engagement_end_date"),
            end_date_confirmed=False,  # only a person can confirm it
            end_date_source=EndDateSource.NDA_TEXT if end_date_evidence else None,
            end_date_evidence=end_date_evidence,
        )
    ]
