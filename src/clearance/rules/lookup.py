"""Find the NDAs for a company name and pick the answer to lead with (A0, A15, A16, M1, M2)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from clearance.models import (
    NDA,
    AffiliateCoverage,
    AgreementEvent,
    Alias,
    Counterparty,
    ProtectionStatus,
    RelationshipStatus,
    ReviewStatus,
    SharingStatus,
    StatusResult,
    normalize_name,
)

from .status import apply_amendments, evaluate

# Most favorable first. Assumption: Needs Review ranks above Not Yet Effective.
RANK = {
    SharingStatus.ACTIVE: 0,
    SharingStatus.NEEDS_REVIEW: 1,
    SharingStatus.NOT_YET_EFFECTIVE: 2,
    SharingStatus.EXPIRED: 3,
    SharingStatus.TERMINATED: 3,
}


@dataclass(frozen=True)
class Answer:
    lead: StatusResult
    others: tuple[StatusResult, ...] = ()  # every other NDA found
    note: str | None = None  # for example an unknown relationship


def lookup(
    name: str,
    as_of: date,
    counterparties: Sequence[Counterparty],
    aliases: Sequence[Alias],
    ndas: Sequence[NDA],
    events: Sequence[AgreementEvent],
) -> Answer:
    """Answer for a company name on a date. Only a direct, confirmed parent is considered."""
    companies = {c.id: c for c in counterparties}
    found = _find_ids(name, counterparties, aliases)
    if len(found) > 1:
        names = ", ".join(sorted(companies[i].legal_name for i in found))
        reason = f"{name} matches more than one company: {names}"
        return Answer(_needs_review(None, as_of, "M2", reason, {}))
    no_nda = _needs_review(
        None, as_of, "A0", f"No NDA on file for {name} or its known names", {}
    ).model_copy(update={"sharing_status": SharingStatus.UNKNOWN})
    if not found:
        return Answer(no_nda)

    company = companies[found.pop()]
    parent = companies.get(company.parent_id)
    note = None
    if parent and company.relationship_status is not RelationshipStatus.CONFIRMED:
        note = (
            f"Unknown relationship: {parent.legal_name} may be the parent of "
            f"{company.legal_name}. This is not confirmed, so its NDAs are not used"
        )
        parent = None

    def evaluate_all(company_id: str) -> list[tuple[StatusResult, NDA]]:
        """Each NDA's result, with its terms on that date."""
        pairs = []
        for nda in ndas:
            if nda.counterparty_id == company_id:
                its_events = [e for e in events if e.nda_id == nda.nda_id]
                result = evaluate(nda, its_events, as_of)
                # Amendments on a Needs Review record may be unusable, so leave them out.
                if result.sharing_status is not SharingStatus.NEEDS_REVIEW:
                    nda, _ = apply_amendments(nda, its_events, as_of)
                pairs.append((result, nda))
        return pairs

    pairs = evaluate_all(company.id)
    has_own_active = any(r.sharing_status is SharingStatus.ACTIVE for r, _ in pairs)
    if parent and not has_own_active:
        pairs += [(_via_parent(r, nda, parent), nda) for r, nda in evaluate_all(parent.id)]
    if not pairs:
        return Answer(no_nda, note=note)

    pairs.sort(key=_most_favorable_first)
    results = [r for r, _ in pairs]
    active = [(r, nda) for r, nda in pairs if r.sharing_status is SharingStatus.ACTIVE]
    if len({" ".join((nda.purpose_scope or "").lower().split()) for _, nda in active}) > 1:
        scopes = "; ".join(f"{n.nda_id}: {n.purpose_scope or 'not recorded'}" for _, n in active)
        reason = f"Two or more Active NDAs with different scopes ({scopes})"
        dates = {f"{r.nda_id}_{key}": day for r, _ in active for key, day in r.dates_used.items()}
        return Answer(_needs_review(None, as_of, "M1", reason, dates), tuple(results), note)
    return Answer(results[0], tuple(results[1:]), note)


def _find_ids(
    name: str, counterparties: Sequence[Counterparty], aliases: Sequence[Alias]
) -> set[str]:
    key = normalize_name(name)
    if not key:  # for example "The Company"
        return set()
    found = {c.id for c in counterparties if c.normalized_name == key}
    found |= {a.counterparty_id for a in aliases if a.normalized_alias == key}
    if len(found) > 1:
        # "Apex Inc." and "Apex LLC" normalize the same way. The full name can tell them apart.
        full = name.strip().lower()
        exact = {c.id for c in counterparties if c.legal_name.lower() == full}
        return exact or found
    return found


def _via_parent(result: StatusResult, nda: NDA, parent: Counterparty) -> StatusResult:
    """A15 or A16: does the parent's NDA cover the subsidiary?"""
    clause = nda.evidence.get("affiliate_coverage")
    quote = f': "{clause.quote}" (page {clause.page})' if clause else ""
    if nda.affiliate_coverage is AffiliateCoverage.YES and nda.affiliate_confirmed_by:
        reason = (
            f"Covered via parent {parent.legal_name}. {result.status_reason}. "
            f"Affiliate wording confirmed by {nda.affiliate_confirmed_by}{quote}"
        )
        changes = {
            "rule_fired": f"A15 ({result.rule_fired})",
            "status_reason": reason,
            "via_parent": True,
        }
        return result.model_copy(update=changes)
    reason = (
        f"Parent NDA found ({parent.legal_name}), affiliate coverage not confirmed "
        f"(affiliate_coverage: {nda.affiliate_coverage}){quote}"
    )
    return _needs_review(result.nda_id, result.as_of, "A16", reason, result.dates_used)


def _most_favorable_first(pair: tuple[StatusResult, NDA]) -> tuple:
    """By status, then checked by a person, then latest end. No end date counts as latest."""
    result, nda = pair
    return (
        RANK[result.sharing_status],
        nda.review_status is not ReviewStatus.VERIFIED,
        -(result.computed_end_date or date.max).toordinal(),
        nda.nda_id,
    )


def _needs_review(
    nda_id: str | None, as_of: date, rule: str, reason: str, dates: dict[str, date]
) -> StatusResult:
    return StatusResult(
        nda_id=nda_id,
        as_of=as_of,
        sharing_status=SharingStatus.NEEDS_REVIEW,
        protection_status=ProtectionStatus.NEEDS_REVIEW,
        rule_fired=f"{rule} / B6",
        status_reason=reason,
        protection_reason=reason,
        dates_used=dates,
    )
