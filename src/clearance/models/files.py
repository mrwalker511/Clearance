"""Load the Markdown files: YAML front matter, then text under "## Page N" headings.

Loading fails unless every extracted value has a confidence and a quote found on its page.
"""

import re
from pathlib import Path

import yaml

from .enums import AffiliateCoverage, DayBasis, EndDateSource, SignedStatus, SurvivalBasis
from .schema import NDA, AgreementEvent, Alias, Counterparty, Evidence

NDA_FIELDS = (
    "counterparty", "our_entity", "nda_type", "direction", "effective_date", "term_months",
    "outer_limit_months", "renewal_term_months", "nonrenewal_notice_days",
    "termination_notice_days", "day_basis", "survival_basis", "survival_months",
    "trade_secret_carveout", "affiliate_coverage", "purpose_scope", "governing_law",
    "signed_status",
)  # fmt: skip
EVENT_FIELDS = (
    "effective_date", "notice_sent_date", "notice_received_date", "new_value", "signed_status",
)  # fmt: skip

# These mean "the document does not say", so there is nothing to quote.
NOTHING_TO_QUOTE = {
    "day_basis": DayBasis.CALENDAR,
    "survival_basis": SurvivalBasis.NONE,
    "trade_secret_carveout": False,
    "affiliate_coverage": AffiliateCoverage.UNCLEAR,
    "signed_status": SignedStatus.UNSIGNED,
}


def load_nda(path: Path) -> tuple[NDA, dict[int, str]]:
    """Return the NDA and its text by page number."""
    front_matter, pages = _split(path)
    nda = NDA.model_validate(front_matter)
    _check_values(nda, NDA_FIELDS, pages)
    for signatory in nda.signatories:
        _check_quote(f"signatory {signatory.name}", signatory.evidence, pages)
    for engagement in nda.engagements:
        if engagement.end_date_evidence:
            _check_quote(f"engagement {engagement.id}", engagement.end_date_evidence, pages)
        elif engagement.end_date_source is EndDateSource.NDA_TEXT:
            raise ValueError(f"engagement {engagement.id}: end date has no evidence")
    return nda, pages


def load_event(path: Path) -> tuple[AgreementEvent, dict[int, str]]:
    """Return the event and its text by page number."""
    front_matter, pages = _split(path)
    event = AgreementEvent.model_validate(front_matter)
    if event.on_file and not (event.source_url and event.sha256):
        raise ValueError("source_url and sha256 are required when the document is on file")
    _check_values(event, EVENT_FIELDS, pages)
    return event, pages


def load_counterparties(path: Path) -> tuple[list[Counterparty], list[Alias]]:
    """Return every known company, including those with no NDA, and their aliases."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    counterparties = [Counterparty.model_validate(c) for c in data["counterparties"]]
    aliases = [Alias.model_validate(a) for a in data["aliases"]]
    ids = {c.id for c in counterparties}
    for used in [c.parent_id for c in counterparties if c.parent_id] + [
        a.counterparty_id for a in aliases
    ]:
        if used not in ids:
            raise ValueError(f"company {used} is not in the file")
    return counterparties, aliases


def _split(path: Path) -> tuple[dict, dict[int, str]]:
    match = re.match(r"---\n(.*?)\n---\n(.*)", path.read_text(encoding="utf-8"), re.DOTALL)
    if match is None:
        raise ValueError("file must start with front matter between two '---' lines")
    parts = re.split(r"^## Page (\d+)$", match[2], flags=re.MULTILINE)
    pages = {int(n): text.strip() for n, text in zip(parts[1::2], parts[2::2], strict=True)}
    return yaml.safe_load(match[1]), pages


def _check_values(
    record: NDA | AgreementEvent, fields: tuple[str, ...], pages: dict[int, str]
) -> None:
    for name in fields:
        value = getattr(record, name)
        if value is None or value == NOTHING_TO_QUOTE.get(name):
            continue
        if name not in record.evidence:
            raise ValueError(f"{name} has no evidence (page and exact quote)")
        if name not in record.confidence:
            raise ValueError(f"{name} has no confidence score")
    for name, evidence in record.evidence.items():
        _check_quote(name, evidence, pages)


def _check_quote(name: str, evidence: Evidence, pages: dict[int, str]) -> None:
    """The quote must match exactly. Only differences in whitespace are ignored."""
    if evidence.handwriting_confirmed_by and evidence.page in pages:
        return
    page_text = " ".join(pages.get(evidence.page, "").split())
    if " ".join(evidence.quote.split()) not in page_text:
        raise ValueError(f"{name}: quote not found on page {evidence.page}")
