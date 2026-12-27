"""Sharing status (Table A) and protection status (Table B) for one NDA on one date.

Order: A1 and A14 (is the data good enough), A2 (has it started), apply amendments, A5 to A13
(by type), A3 and A4 (termination), then Table B. The first rule that decides wins.
A0, A15, A16 and M1 are about finding the right NDA, so they are in lookup.py.

Anything missing, unclear or contradictory becomes Needs Review. It is never ignored.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from clearance.models import (
    NDA,
    AgreementEvent,
    Direction,
    EventType,
    NdaType,
    ProtectionStatus,
    ReviewStatus,
    SharingStatus,
    SignedStatus,
    StatusResult,
    SurvivalBasis,
)
from clearance.models.files import NOTHING_TO_QUOTE

from .dates import add_months, earliest_protected_disclosure, notice_end, term_end

# A field below this needs a person to check it. Set it from the hand-labelled test set.
HIGH_CONFIDENCE = 0.90

ONE_WAY = "One-way NDA: it protects what they share with us, not what we share with them"
NO_DIRECTION = "Direction not recorded: this NDA may not protect what we share with them"
DIRECTION_WARNINGS = {Direction.THEY_DISCLOSE: ONE_WAY, None: NO_DIRECTION}

CHANGES = (EventType.AMENDMENT, EventType.RENEWAL)

# Fields each type needs, and fields that contradict it. An Evergreen NDA with a term, for
# example, was probably misread, and ignoring the term would show it as Active forever.
REQUIRED = {
    NdaType.EVERGREEN: (),
    NdaType.FIXED: ("term_months",),
    NdaType.AUTO_RENEW: ("term_months", "renewal_term_months"),
    NdaType.ENGAGEMENT: (),
}
CONTRADICTS = {
    NdaType.EVERGREEN: ("term_months", "outer_limit_months", "renewal_term_months"),
    NdaType.FIXED: ("outer_limit_months", "renewal_term_months"),
    NdaType.AUTO_RENEW: ("outer_limit_months",),
    NdaType.ENGAGEMENT: ("term_months", "renewal_term_months"),
}

# Fields an amendment can change here. Any other change (type or start date, for example)
# needs an attorney.
AMENDABLE = {
    "term_months", "outer_limit_months", "renewal_term_months", "nonrenewal_notice_days",
    "termination_notice_days", "day_basis", "survival_basis", "survival_months",
    "trade_secret_carveout", "affiliate_coverage", "purpose_scope", "governing_law",
    "direction", "our_entity",
}  # fmt: skip


@dataclass(frozen=True)
class _Sharing:
    status: SharingStatus
    rule: str
    reason: str
    dates: dict[str, date] = field(default_factory=dict)
    end: date | None = None
    renews: bool = False  # True: `end` is only the end of the current renewal period
    warning: str | None = None


def evaluate(nda: NDA, events: Iterable[AgreementEvent], as_of: date) -> StatusResult:
    """Return both statuses of one NDA on one date, with the rules, dates and reasons."""
    events = tuple(events)
    for event in events:
        if event.nda_id != nda.nda_id:
            raise ValueError(f"event {event.event_id} belongs to {event.nda_id}, not {nda.nda_id}")

    sharing, terms = _decide_sharing(nda, events, as_of)
    rule, protection, reason, dates = _decide_protection(terms, sharing, as_of)
    return StatusResult(
        nda_id=nda.nda_id,
        as_of=as_of,
        sharing_status=sharing.status,
        protection_status=protection,
        rule_fired=f"{sharing.rule} / {rule}",
        status_reason=sharing.reason,
        protection_reason=reason,
        dates_used=sharing.dates | dates,
        computed_end_date=sharing.end,
        survival_end_date=dates.get("survival_end_date"),
        protected_if_disclosed_on_or_after=dates.get("protected_if_disclosed_on_or_after"),
        warning=sharing.warning,
    )


def apply_amendments(
    nda: NDA, events: Iterable[AgreementEvent], on: date
) -> tuple[NDA, list[AgreementEvent]]:
    """Return the NDA's terms on a date, and the changes that made them, oldest first."""
    changes = sorted(
        (e for e in events if e.event_type in CHANGES and e.effective_date <= on),
        key=lambda e: e.effective_date,
    )
    for event in changes:
        nda = _amend(nda, event)
    return nda, changes


def _amend(nda: NDA, event: AgreementEvent) -> NDA:
    name = event.changed_field
    data = nda.model_dump()
    data[name] = event.new_value
    # The changed value now comes from the amendment, so its score and quote do too.
    for source in ("confidence", "evidence"):
        data[source].pop(name, None)
        if "new_value" in getattr(event, source):
            data[source][name] = event.model_dump()[source]["new_value"]
    if event.review_status is ReviewStatus.VERIFIED:
        data["confidence"][name] = 1.0  # a person checked it, whatever its score was
    if name == "affiliate_coverage":
        data["affiliate_confirmed_by"] = None  # the attorney confirmed the old wording
    return NDA.model_validate(data)


# ---------- A1 and A14: is the data good enough ----------


def _weak_fields(record: NDA | AgreementEvent, names: Iterable[str], checked: bool) -> list[str]:
    """Describe each field that is missing, or that is unsure and not checked by a person."""
    weak = []
    for name in names:
        value, score = getattr(record, name), record.confidence.get(name)
        if value is None:
            weak.append(f"{name} is missing")
        elif checked or (score is None and value == NOTHING_TO_QUOTE.get(name)):
            continue
        elif score is None:
            weak.append(f"{name} has no confidence score and is not checked")
        elif score < HIGH_CONFIDENCE:
            weak.append(f"{name} is not checked (confidence {score:.2f})")
    return weak


def _check_nda(nda: NDA, events: tuple[AgreementEvent, ...]) -> str | None:
    """A1 for the NDA itself. Return what is wrong, or None."""
    if nda.signed_status is not SignedStatus.FULLY:
        return f"The copy on file is not fully signed (signed_status: {nda.signed_status})"

    names = ["effective_date", "nda_type", "signed_status", *REQUIRED.get(nda.nda_type, ())]
    if nda.outer_limit_months is not None:
        names.append("outer_limit_months")
    notices = [e for e in events if e.on_file]
    if any(e.event_type is EventType.TERMINATION and not e.effective_date for e in notices):
        names += ["termination_notice_days", "day_basis"]
    if any(e.event_type is EventType.NON_RENEWAL for e in notices):
        if nda.nda_type not in (NdaType.AUTO_RENEW, None):
            return f"Non-renewal notice on file, but nda_type is {nda.nda_type}"
        names += ["nonrenewal_notice_days", "day_basis"]
    weak = _weak_fields(nda, dict.fromkeys(names), nda.review_status is ReviewStatus.VERIFIED)
    if weak:
        return "; ".join(weak)

    for name in CONTRADICTS[nda.nda_type]:
        if getattr(nda, name) is not None:
            return f"nda_type is {nda.nda_type}, but {name} is {getattr(nda, name)}"
    return None


def _check_events(nda: NDA, events: tuple[AgreementEvent, ...]) -> tuple[str, str] | None:
    """A1 and A14 for the events. Return the rule and what is wrong, or None."""
    for event in events:
        if not event.on_file or event.event_type in CHANGES:
            continue
        # A stated termination date is enough. A sent date on its own is not.
        stated = event.event_type is EventType.TERMINATION and event.effective_date
        if not stated and event.notice_received_date is None:
            return "A1", f"{event.event_type} notice {event.event_id} has no received date"

    for event_id in nda.events:
        if event_id not in {e.event_id for e in events}:
            return "A14", f"Event {event_id} is listed in the NDA, not on file"
    for event in events:
        if not event.on_file:
            where = event.reference or "an unrecorded page"
            return "A14", f"{event.event_type} referenced on {where}, not on file"
        if event.signed_status is not SignedStatus.FULLY:
            return "A14", f"{_name(event)} is not fully signed ({event.signed_status})"

    changes = {}
    for event in events:
        if event.event_type in CHANGES:
            names = ["signed_status", "effective_date", "new_value"]
        elif event.event_type is EventType.TERMINATION and event.effective_date:
            names = ["signed_status", "effective_date"]
        else:
            names = ["signed_status", "notice_received_date"]
        # A check of the NDA does not cover its events. Each has its own review status.
        if weak := _weak_fields(event, names, event.review_status is ReviewStatus.VERIFIED):
            return "A1", f"{_name(event)}: {'; '.join(weak)}"
        if event.event_type not in CHANGES:
            continue
        if event.changed_field not in AMENDABLE:
            return "A1", f"{_name(event)} changes {event.changed_field or 'an unrecorded field'}"
        if not _is_valid_change(nda, event):
            return "A1", f"{_name(event)} sets {event.changed_field} to an invalid value"
        key = (event.effective_date, event.changed_field)
        if changes.setdefault(key, event.new_value) != event.new_value:
            return "A1", (
                f"Two changes effective {event.effective_date} set {event.changed_field} "
                "to different values"
            )
    return None


def _is_valid_change(nda: NDA, event: AgreementEvent) -> bool:
    # A YAML Yes arrives as true, which would count as 1 month.
    if isinstance(event.new_value, bool) and event.changed_field.endswith(("_months", "_days")):
        return False
    try:
        _amend(nda, event)
    except ValueError:
        return False
    return True


# ---------- Table A ----------


def _decide_sharing(
    nda: NDA, events: tuple[AgreementEvent, ...], as_of: date
) -> tuple[_Sharing, NDA]:
    """Return the sharing answer and the NDA's terms on that date."""
    start = nda.effective_date
    dates = {"effective_date": start} if start else {}

    def review(rule: str, reason: str) -> _Sharing:
        return _Sharing(SharingStatus.NEEDS_REVIEW, rule, reason, dates)

    if problem := _check_nda(nda, events):
        return review("A1", problem), nda
    if problem := _check_events(nda, events):
        return review(*problem), nda
    if as_of < start:
        reason = f"Not yet effective until {start}"
        return _Sharing(SharingStatus.NOT_YET_EFFECTIVE, "A2", reason, dates), nda

    terms, changes = apply_amendments(nda, events, as_of)
    if problem := _check_nda(terms, events):
        return review("A1", f"After amendments: {problem}"), terms

    if terms.nda_type is NdaType.EVERGREEN:
        sharing = _Sharing(SharingStatus.ACTIVE, "A5", f"Evergreen since {start}")
    elif terms.nda_type is NdaType.FIXED:
        sharing = _fixed(terms, as_of)
    elif terms.nda_type is NdaType.AUTO_RENEW:
        sharing = _auto_renew(nda, terms, events, as_of)
    else:
        sharing = _engagement(terms, as_of)

    for event in changes:
        dates[f"{event.event_id}_effective_date"] = event.effective_date
    sharing = replace(sharing, dates=dates | sharing.dates)
    sharing = _apply_termination(nda, events, as_of, sharing)
    if sharing.status is SharingStatus.ACTIVE and terms.direction in DIRECTION_WARNINGS:
        warning = DIRECTION_WARNINGS[terms.direction]
        if sharing.warning:
            warning = f"{sharing.warning}. {warning}"
        sharing = replace(sharing, warning=warning)
    if changes:
        notes = "; ".join(
            f"{_name(e)} effective {e.effective_date} set {e.changed_field} to {e.new_value}"
            for e in changes
        )
        sharing = replace(sharing, reason=f"{sharing.reason}. {notes}")
    return sharing, terms


def _fixed(terms: NDA, as_of: date) -> _Sharing:
    end = term_end(terms.effective_date, terms.term_months)
    reason = f"{terms.effective_date} plus {terms.term_months} months ends {end}"
    status, rule = (SharingStatus.ACTIVE, "A6") if as_of <= end else (SharingStatus.EXPIRED, "A7")
    return _Sharing(status, rule, reason, {"end_date": end}, end)


def _auto_renew(nda: NDA, terms: NDA, events: tuple[AgreementEvent, ...], as_of: date) -> _Sharing:
    def period_covering(day: date) -> date:
        """End of the first period that ends on or after a day."""
        end = term_end(terms.effective_date, terms.term_months)
        while end < day:
            start = end + timedelta(days=1)
            # Each renewal is as long as the terms in force when it began.
            then, _ = apply_amendments(nda, events, min(start, as_of))
            end = term_end(start, then.renewal_term_months)
        return end

    notices = [e for e in events if e.event_type is EventType.NON_RENEWAL]
    if not notices:
        end = period_covering(as_of)
        reason = (
            f"Renews every {terms.renewal_term_months} months, no notice of non-renewal on file. "
            f"The current period ends {end}"
        )
        return _Sharing(SharingStatus.ACTIVE, "A8", reason, {"period_end": end}, end, renews=True)

    received = min(e.notice_received_date for e in notices)
    then, _ = apply_amendments(nda, events, min(received, as_of))
    # A notice that comes too late for this period stops the renewal after the next one.
    in_time_for = notice_end(received, then.nonrenewal_notice_days, then.day_basis)
    end = period_covering(in_time_for)
    reason = (
        f"Notice of non-renewal received {received}, {then.nonrenewal_notice_days} "
        f"{then.day_basis} days required. The final period ends {end}"
    )
    dates = {"nonrenewal_notice_received_date": received, "end_date": end}
    if as_of <= end:
        return _Sharing(SharingStatus.ACTIVE, "A9", reason, dates, end, warning=f"Ending on {end}")
    return _Sharing(SharingStatus.EXPIRED, "A9", reason, dates, end)


def _engagement(terms: NDA, as_of: date) -> _Sharing:
    outer, dates = None, {}
    if terms.outer_limit_months is not None:
        outer = term_end(terms.effective_date, terms.outer_limit_months)
        dates["outer_limit_date"] = outer

    engagements = terms.engagements
    if engagements and all(e.end_date and e.end_date_confirmed for e in engagements):
        end = max(e.end_date for e in engagements)
        reason = "; ".join(
            f"{e.name} ends {e.end_date} (source: {e.end_date_source or 'not recorded'})"
            for e in engagements
        )
        if outer:
            end = min(end, outer)
            reason += f"; outer limit {outer}"
        status = SharingStatus.ACTIVE if as_of <= end else SharingStatus.EXPIRED
        return _Sharing(status, "A10", reason, dates | {"end_date": end}, end)

    unknown = "Engagement end not recorded"
    if unconfirmed := [e for e in engagements if e.end_date and not e.end_date_confirmed]:
        listed = ", ".join(f"{e.name} {e.end_date}" for e in unconfirmed)
        unknown = f"Engagement end not confirmed ({listed})"
    if outer is None:
        return _Sharing(SharingStatus.NEEDS_REVIEW, "A11", unknown)
    if as_of > outer:
        reason = (
            f"Outer limit passed: {terms.effective_date} plus {terms.outer_limit_months} months "
            f"ended {outer}"
        )
        return _Sharing(SharingStatus.EXPIRED, "A12", reason, dates, outer)
    reason = f"{unknown}. Ends no later than {outer}"
    return _Sharing(SharingStatus.NEEDS_REVIEW, "A13", reason, dates)


def _apply_termination(
    nda: NDA, events: tuple[AgreementEvent, ...], as_of: date, sharing: _Sharing
) -> _Sharing:
    """A3 and A4, using the earliest termination."""
    found = []
    for event in events:
        if event.event_type is not EventType.TERMINATION:
            continue
        received = event.notice_received_date
        dates = {"notice_received_date": received} if received else {}
        if event.effective_date:
            end, how = event.effective_date, f"stated termination date {event.effective_date}"
            if received:
                how = f"notice received {received}, {how}"
        else:
            # The notice period is the one in force when the notice arrived.
            then, _ = apply_amendments(nda, events, min(received, as_of))
            days = then.termination_notice_days
            end = notice_end(received, days, then.day_basis)
            how = f"notice received {received} plus {days} {then.day_basis} days is {end}"
        found.append((end, f"{_name(event)}: {how}", dates | {"termination_date": end}))

    if not found:
        if sharing.rule == "A5":
            return replace(sharing, reason=f"{sharing.reason}, no termination on file")
        return sharing
    end, how, dates = min(found, key=lambda f: f[0])

    if sharing.end and not sharing.renews and end > sharing.end:
        return sharing  # it ends, or ended, on its own first
    dates = sharing.dates | dates
    if as_of > end:
        return _Sharing(SharingStatus.TERMINATED, "A3", how, dates, end)
    if sharing.status is SharingStatus.NEEDS_REVIEW:  # engagement end unknown (decision 5)
        return replace(sharing, reason=f"{sharing.reason}. {how}", dates=dates)
    return _Sharing(
        SharingStatus.ACTIVE,
        "A4",
        f"{sharing.reason}. {how}",
        dates,
        end,
        warning=f"Terminating on {end}",
    )


# ---------- Table B ----------


def _decide_protection(
    terms: NDA, sharing: _Sharing, as_of: date
) -> tuple[str, ProtectionStatus, str, dict[str, date]]:
    """Return the rule, status, reason and dates."""
    review = ProtectionStatus.NEEDS_REVIEW
    if sharing.status is SharingStatus.ACTIVE:
        return "B1", ProtectionStatus.PROTECTED, "NDA in force", {}
    if sharing.status is SharingStatus.NOT_YET_EFFECTIVE:
        return "B7", review, sharing.reason, {}
    if sharing.status is SharingStatus.NEEDS_REVIEW:
        return "B6", review, sharing.reason, {}

    basis, months, end = terms.survival_basis, terms.survival_months, sharing.end
    names = ["survival_basis"]
    if basis in (SurvivalBasis.FROM_END, SurvivalBasis.FROM_DISCLOSURE):
        names.append("survival_months")
    if weak := _weak_fields(terms, names, terms.review_status is ReviewStatus.VERIFIED):
        return "B8", review, "; ".join(weak), {}
    carveout = ". Trade secrets have their own carve-out" if terms.trade_secret_carveout else ""

    if basis is SurvivalBasis.FROM_END:
        until = add_months(end, months)
        status = ProtectionStatus.PROTECTED if as_of <= until else ProtectionStatus.LAPSED
        reason = f"Ended {end}, plus {months} months of survival is {until}{carveout}"
        return "B2", status, reason, {"survival_end_date": until}

    if basis is SurvivalBasis.FROM_DISCLOSURE:
        status = ProtectionStatus.DEPENDS_ON_DISCLOSURE_DATE
        cutoff = earliest_protected_disclosure(as_of, months)
        if cutoff > end:
            reason = (
                f"Survival is {months} months from each disclosure. The NDA ended {end}, so that "
                f"period has run out for everything shared under it{carveout}"
            )
            return "B3", status, reason, {}
        reason = (
            f"Information shared on or after {cutoff} is still protected "
            f"({months} months from each disclosure, NDA ended {end})"
        )
        if cutoff <= terms.effective_date:
            reason += ". That is everything shared under this NDA"
        dates = {"protected_if_disclosed_on_or_after": cutoff}
        return "B3", status, reason + carveout, dates

    if basis is SurvivalBasis.PERPETUAL:
        clause = terms.evidence.get("survival_basis")
        quote = f'"{clause.quote}" (page {clause.page})' if clause else "clause not quoted on file"
        return "B4", ProtectionStatus.PROTECTED, f"Survival has no end: {quote}{carveout}", {}

    return "B5", review, f"No survival term found{carveout}", {}


def _name(event: AgreementEvent) -> str:
    return f"{event.event_type} {event.event_id}"
