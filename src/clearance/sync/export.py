"""Write one CSV per SharePoint list, for a person to import. Nothing is sent anywhere."""

import csv
import sqlite3
from pathlib import Path

from .index import TABLES

# CSV file name for each table. computed_at stays local: it would change every row on every run.
FILES = {table: f"{table}.csv" for table in TABLES}
Row = dict[str, str]


def list_rows(db: sqlite3.Connection, table: str) -> dict[str, Row]:
    """The rows of one list as CSV text, by key."""
    columns = [c for c in TABLES[table] if c != "computed_at"]
    rows = db.execute(f"SELECT {', '.join(columns)} FROM {table} ORDER BY {columns[0]}")
    return {str(row[0]): {c: _text(row[c]) for c in columns} for row in rows}


def _text(value: object) -> str:
    text = "" if value is None else str(value)
    # Names and quotes come from other companies' documents. Stop Excel running one as a formula.
    return f"'{text}" if text.startswith(("=", "+", "-", "@")) else text


def last_export(folder: Path, table: str) -> dict[str, Row]:
    path = folder / FILES[table]
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        return {row[TABLES[table][0]]: row for row in csv.DictReader(file)}


def describe_changes(table: str, old: dict[str, Row], new: dict[str, Row]) -> list[str]:
    """What differs from the last export, one line per change."""
    lines = []
    date_only = 0
    for key, row in new.items():
        if key not in old:
            values = ", ".join(f"{c}={v}" for c, v in row.items() if v)
            lines.append(f"  + {key}: {values}")
            continue
        changed = [c for c in row if row[c] != old[key].get(c, "")]
        if changed == ["status_as_of"]:
            date_only += 1
        elif changed:
            values = ", ".join(f"{c}: {old[key].get(c, '')!r} -> {row[c]!r}" for c in changed)
            lines.append(f"  ~ {key}: {values}")
    lines += [f"  - {key}: no longer in the index" for key in old if key not in new]
    if date_only:
        lines.append(f"  ~ {date_only} more with only a new status_as_of date")
    return [f"{table}: {len(new)} rows", *(lines or ["  no changes"])]


def write_files(db: sqlite3.Connection, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for table, name in FILES.items():
        columns = [c for c in TABLES[table] if c != "computed_at"]
        # utf-8-sig so Excel shows accented names correctly
        with (folder / name).open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, columns)
            writer.writeheader()
            writer.writerows(list_rows(db, table).values())
    target = sqlite3.connect(folder / "index.db")
    db.backup(target)
    target.close()
