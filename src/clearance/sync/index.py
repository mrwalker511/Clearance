"""Build the local SQLite index from the Markdown files. The files stay the source of truth."""

import json
import sqlite3
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import yaml

import clearance.rules
from clearance.models import (
    NDA,
    AgreementEvent,
    Alias,
    Counterparty,
    ReviewStatus,
    ReviewTask,
    SharingStatus,
    StatusResult,
    load_counterparties,
    load_event,
    load_nda,
    normalize_name,
)

# The rules engine call this package expects. ENGINE is None until clearance.rules provides
# evaluate(). Sync never fills in a status of its own.
Evaluate = Callable[[NDA, list[AgreementEvent], date], StatusResult]
ENGINE: Evaluate | None = getattr(clearance.rules, "evaluate", None)

HIGH_CONFIDENCE = 0.9  # below this, an unchecked value goes to the review queue

# The record score is the lowest confidence among the fields that can change a status.
SCORED_FIELDS = (
    "counterparty", "nda_type", "effective_date", "term_months", "outer_limit_months",
    "renewal_term_months", "nonrenewal_notice_days", "termination_notice_days", "day_basis",
    "survival_basis", "survival_months", "signed_status",
)  # fmt: skip

# Copied as they are from the NDA record and from the rules engine's answer.
NDA_COLUMNS = (
    "nda_id", "counterparty_id", "counterparty", "our_entity", "nda_type", "direction",
    "effective_date", "term_months", "outer_limit_months", "renewal_term_months",
    "nonrenewal_notice_days", "termination_notice_days", "day_basis", "survival_basis",
    "survival_months", "trade_secret_carveout", "affiliate_coverage", "affiliate_confirmed_by",
    "purpose_scope", "governing_law", "signed_status", "review_status", "owner",
    "supersedes_nda_id", "source_url", "sha256",
)  # fmt: skip
STATUS_COLUMNS = (
    "sharing_status", "protection_status", "rule_fired", "status_reason", "protection_reason",
    "warning", "dates_used", "computed_end_date", "survival_end_date",
    "protected_if_disclosed_on_or_after",
)  # fmt: skip

# Every table and its columns. The first column is the key.
TABLES = {
    "counterparties": (
        "counterparty_id", "legal_name", "normalized_name", "parent_id", "relationship_status",
        "corp_status",
    ),
    "aliases": (
        "alias_id", "counterparty_id", "alias", "normalized_alias", "alias_type", "valid_from",
        "valid_to", "source",
    ),
    "ndas": (*NDA_COLUMNS, "min_confidence", "status_as_of", *STATUS_COLUMNS, "computed_at"),
    "events": (
        "event_id", "nda_id", "event_type", "effective_date", "notice_sent_date",
        "notice_received_date", "changed_field", "new_value", "on_file", "signed_status",
        "reference", "source_url", "sha256",
    ),
    "review_queue": (
        "id", "nda_id", "field_name", "reason", "assigned_to", "status", "resolution",
    ),
}  # fmt: skip


@dataclass
class Registry:
    counterparties: list[Counterparty]
    aliases: list[Alias]
    ndas: list[NDA]
    events: list[AgreementEvent]


def load_registry(folder: Path) -> Registry:
    """Load counterparties.yaml, ndas/*.md and events/*.md, and check that they fit together.

    Any problem stops the build. Skipping a bad file could hide a termination notice and
    leave an NDA showing as Active.
    """
    counterparties, aliases = load_counterparties(folder / "counterparties.yaml")
    problems: list[str] = []

    def load_all(subfolder: str, load: Callable) -> list:
        records = []
        for path in sorted((folder / subfolder).glob("*.md")):
            try:
                records.append(load(path)[0])
            except (ValueError, yaml.YAMLError) as error:
                problems.append(f"{path.name}: {error}")
        return records

    ndas = load_all("ndas", load_nda)
    events = load_all("events", load_event)
    if not ndas and not problems:
        problems.append(f"no NDA files in {folder / 'ndas'}")
    if not problems:  # a file that failed to load would cause misleading errors here
        problems = _link_problems(counterparties, aliases, ndas, events)
    if problems:
        raise ValueError("\n".join(problems))
    return Registry(counterparties, aliases, ndas, events)


def _link_problems(
    counterparties: list[Counterparty],
    aliases: list[Alias],
    ndas: list[NDA],
    events: list[AgreementEvent],
) -> list[str]:
    company_ids = [c.id for c in counterparties]
    nda_ids = [n.nda_id for n in ndas]
    event_ids = [e.event_id for e in events]
    alias_ids = [_alias_id(a) for a in aliases]
    problems = [
        f"{used} is used {count} times as an id"
        for ids in (company_ids, alias_ids, nda_ids, event_ids)
        for used, count in Counter(ids).items()
        if count > 1
    ]
    problems += [
        f"{n.nda_id}: company {n.counterparty_id} is not in counterparties.yaml"
        for n in ndas
        if n.counterparty_id not in company_ids
    ]
    listed = {(n.nda_id, event_id) for n in ndas for event_id in n.events}
    on_file = {(e.nda_id, e.event_id) for e in events}
    problems += [
        f"{nda_id}: lists event {event_id}, but no event file links back to it"
        for nda_id, event_id in sorted(listed - on_file)
    ]
    problems += [
        f"{event_id}: belongs to {nda_id}, but that NDA does not list it"
        for nda_id, event_id in sorted(on_file - listed)
    ]
    return problems


def build_index(
    registry: Registry, as_of: date, evaluate: Evaluate | None = ENGINE
) -> sqlite3.Connection:
    """Return an in-memory index. Status columns stay empty when there is no rules engine."""
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    for table, columns in TABLES.items():
        db.execute(f"CREATE TABLE {table} ({columns[0]} PRIMARY KEY, {', '.join(columns[1:])})")

    for c in registry.counterparties:
        row = c.model_dump() | {"counterparty_id": c.id, "normalized_name": c.normalized_name}
        row["relationship_status"] = _relationship_label(c.parent_id, c.relationship_status)
        _insert(db, "counterparties", row)
    names: dict[str, set[str]] = {c.id: {c.normalized_name} for c in registry.counterparties}
    for a in registry.aliases:
        normalized = normalize_name(a.alias)
        names[a.counterparty_id].add(normalized)
        row = a.model_dump() | {"alias_id": _alias_id(a), "normalized_alias": normalized}
        _insert(db, "aliases", row)
    for e in registry.events:
        _insert(db, "events", e.model_dump())

    for nda in registry.ndas:
        events = [e for e in registry.events if e.nda_id == nda.nda_id]
        result = evaluate(nda, events, as_of) if evaluate else None
        row = nda.model_dump()
        scores = [nda.confidence[f] for f in SCORED_FIELDS if f in nda.confidence]
        row["min_confidence"] = min(scores, default=None)
        if result:
            row |= {column: getattr(result, column) for column in STATUS_COLUMNS}
            row |= {"status_as_of": result.as_of, "computed_at": datetime.now(UTC)}
        _insert(db, "ndas", row)
        for task in _review_tasks(nda, events, names[nda.counterparty_id], result):
            _insert(db, "review_queue", task.model_dump())
    db.commit()
    return db


def _alias_id(alias: Alias) -> str:
    return f"{alias.counterparty_id}: {alias.alias}"


def _relationship_label(parent_id: str | None, relationship_status: str) -> str | None:
    if parent_id is None:
        return None
    return "Confirmed" if relationship_status == "Confirmed" else "Unknown relationship"


def _review_tasks(
    nda: NDA, events: list[AgreementEvent], known_names: set[str], result: StatusResult | None
) -> list[ReviewTask]:
    """What a person must look at. Ids stay the same from one build to the next."""

    def task(key: str, reason: str, field: str | None = None) -> ReviewTask:
        return ReviewTask(
            id=f"{nda.nda_id}-{key}", nda_id=nda.nda_id, field_name=field, reason=reason
        )

    tasks = []
    if result and result.sharing_status == SharingStatus.NEEDS_REVIEW:
        tasks.append(task("sharing", f"{result.rule_fired}: {result.status_reason}"))
    elif result and result.protection_status == "Needs Review":
        tasks.append(task("protection", f"{result.rule_fired}: {result.protection_reason}"))
    if nda.review_status is ReviewStatus.NEEDS_REVIEW:
        tasks.append(task("marked", "Marked Needs Review in its file"))
    for name in dict.fromkeys((nda.counterparty, *nda.aliases)):
        if normalize_name(name) not in known_names:
            reason = f'The NDA uses the name "{name}", which is not in counterparties.yaml'
            tasks.append(task(f"name-{name}", reason, "counterparty"))
    if nda.review_status is not ReviewStatus.VERIFIED:
        for field, reason in _weak_values(nda):
            tasks.append(task(field, reason, field))
    # An event can arrive after its NDA was verified, so its values are always checked.
    for event in events:
        for field, reason in _weak_values(event):
            reason = f"{event.event_type} {event.event_id}: {reason}"
            tasks.append(task(f"{event.event_id}-{field}", reason, field))
    return tasks


def _weak_values(record: NDA | AgreementEvent) -> list[tuple[str, str]]:
    weak = []
    for field, score in record.confidence.items():
        if score < HIGH_CONFIDENCE:
            reason = f"{field} = {_cell(getattr(record, field, None))}, confidence {score}"
            if evidence := record.evidence.get(field):
                reason += f', page {evidence.page}: "{evidence.quote}"'
            weak.append((field, reason))
    return weak


def _insert(db: sqlite3.Connection, table: str, row: dict) -> None:
    columns = TABLES[table]
    marks = ", ".join("?" * len(columns))
    db.execute(f"INSERT INTO {table} VALUES ({marks})", [_cell(row.get(c)) for c in columns])


def _cell(value: object) -> str | int | float | None:
    """A value as it is stored and exported: ISO dates, Yes or No, plain text."""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, date):  # also covers datetime
        return value.isoformat()
    if isinstance(value, dict):
        return json.dumps(value, default=str)
    return str(value) if isinstance(value, str) else value
