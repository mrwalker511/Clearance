"""Find companies by name in the index. This never decides a status."""

import sqlite3
from dataclasses import dataclass
from difflib import SequenceMatcher

from clearance.models import normalize_name

SIMILAR = 0.8  # assumption: tune this on real names


@dataclass(frozen=True)
class Hit:
    counterparty_id: str
    legal_name: str
    matched_name: str  # the legal name or alias that was found
    score: float  # 1.0 means the same name once normalized
    relationship: str | None = None  # "Confirmed parent" or "Unknown relationship"

    @property
    def is_match(self) -> bool:
        """False for a similar name or an unconfirmed parent. A person must check those."""
        return self.score == 1.0 and self.relationship != "Unknown relationship"


def search(db: sqlite3.Connection, query: str) -> list[Hit]:
    """Companies with this name, else those with a similar name. Each is followed by its parent."""
    key = normalize_name(query)
    if not key:
        return []
    best: dict[str, Hit] = {}
    for row in db.execute(
        "SELECT counterparty_id, legal_name, legal_name AS name, normalized_name AS normalized"
        " FROM counterparties UNION ALL"
        " SELECT counterparty_id, legal_name, alias, normalized_alias"
        " FROM aliases JOIN counterparties USING (counterparty_id)"
    ):
        score = _score(key, row["normalized"])
        found = best.get(row["counterparty_id"])
        if score >= SIMILAR and (found is None or score > found.score):
            best[row["counterparty_id"]] = Hit(
                row["counterparty_id"], row["legal_name"], row["name"], score
            )
    hits = sorted(best.values(), key=lambda h: (-h.score, h.legal_name))
    if hits and hits[0].score == 1.0:
        hits = [h for h in hits if h.score == 1.0]
    return [h for hit in hits for h in (hit, *_parent(db, hit))]


def _score(key: str, name: str) -> float:
    if key == name:
        return 1.0
    ratio = SequenceMatcher(None, key, name).ratio()
    # "vandelay" should still find "vandelay imports", but only as a similar name.
    return max(ratio, SIMILAR) if set(key.split()) <= set(name.split()) else ratio


def _parent(db: sqlite3.Connection, hit: Hit) -> list[Hit]:
    row = db.execute(
        "SELECT p.counterparty_id, p.legal_name, c.relationship_status"
        " FROM counterparties c JOIN counterparties p ON p.counterparty_id = c.parent_id"
        " WHERE c.counterparty_id = ?",
        (hit.counterparty_id,),
    ).fetchone()
    if row is None:
        return []
    confirmed = row["relationship_status"] == "Confirmed"
    label = "Confirmed parent" if confirmed else "Unknown relationship"
    return [Hit(row["counterparty_id"], row["legal_name"], hit.matched_name, hit.score, label)]
