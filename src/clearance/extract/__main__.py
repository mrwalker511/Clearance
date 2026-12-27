"""Turn the text files from ingest into NDA records.

uv run python -m clearance.extract TEXT_FOLDER REGISTRY --pdf-folder FOLDER \\
    --base-url https://... --our-name "Example Corp"

REGISTRY holds counterparties.yaml. This adds:
- ndas/<nda_id>-<name>.md for each new NDA. A PDF that already has a record is left alone.
- events/<event_id>-<name>.md for each termination or non-renewal letter, if the company has
  exactly one NDA. Any other letter is left for a person.
- review_tasks.csv: what a person must check, and why. New tasks are added at the end.
- not_loaded.csv: every file with no record, and why. Written again on each run.
"""

import argparse
import csv
import re
import sys
from collections.abc import Iterable
from http.client import HTTPException
from pathlib import Path
from unicodedata import normalize
from urllib.parse import quote

import yaml

from clearance.models import (
    EventType,
    ReviewTask,
    load_counterparties,
    load_event,
    load_nda,
    normalize_name,
)

from .classify import DocType, classify
from .letters import read_letter
from .llm import ask_model
from .pipeline import companies_named, extract_nda
from .text_file import TextFile, read_text_file
from .writer import write_event, write_nda

EVENTS = (DocType.AMENDMENT, DocType.RENEWAL, DocType.TERMINATION, DocType.NON_RENEWAL)
TASK_COLUMNS = ("id", "nda_id", "field_name", "reason")
NOT_LOADED_COLUMNS = ("source_path", "sha256", "doc_type", "reason")


LETTERS = {
    DocType.TERMINATION: EventType.TERMINATION,
    DocType.NON_RENEWAL: EventType.NON_RENEWAL,
}


def next_id(letter: str, used: Iterable[str]) -> str:
    """The number after the highest one used: N0001, then N0002."""
    numbers = [int(m[1]) for m in (re.fullmatch(rf"{letter}(\d+)", i) for i in used) if m]
    return f"{letter}{max(numbers, default=0) + 1:04d}"


def _load(load, path: Path):
    try:
        return load(path)[0]
    except (ValueError, yaml.YAMLError) as error:
        raise ValueError(f"fix {path} first: {error}") from error


def source_link(source_path: str, pdf_folder: Path, base_url: str) -> str:
    """The PDF's SharePoint link, if SharePoint has the same folders as pdf_folder."""
    relative = Path(source_path).relative_to(pdf_folder.resolve()).as_posix()
    # macOS can split an accented letter in two. SharePoint links use the single letter.
    return f"{base_url.rstrip('/')}/{quote(normalize('NFC', relative))}"


def read_folder(folder: Path) -> tuple[list[TextFile], list[dict]]:
    """Every text file in order of its PDF's path, and a not_loaded row for each bad one."""
    files, bad = [], []
    for path in folder.glob("*.md"):
        try:
            files.append(read_text_file(path))
        except (ValueError, yaml.YAMLError) as error:
            bad.append({"source_path": str(path), "reason": str(error)})
    return sorted(files, key=lambda f: f.source_path), bad


def _company_ids(file: TextFile, counterparties: list, aliases: list) -> set[str]:
    """Every known company the document names."""
    named = {
        normalize_name(str(f.value)) for f in companies_named(file.pages, counterparties, aliases)
    }
    ids = {c.id for c in counterparties if c.normalized_name in named}
    return ids | {a.counterparty_id for a in aliases if a.normalized_alias in named}


def add_tasks(path: Path, tasks: list[ReviewTask]) -> None:
    is_new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, TASK_COLUMNS, extrasaction="ignore")
        if is_new:
            writer.writeheader()
        writer.writerows(_safe(task.model_dump()) for task in tasks)


def _safe(row: dict) -> dict:
    """Text from a document must not run as a formula when a person opens the file in Excel."""
    return {k: f"'{v}" if str(v).startswith(("=", "+", "-", "@")) else v for k, v in row.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m clearance.extract", description="Turn text files into NDA records."
    )
    parser.add_argument("text_folder", type=Path, help="the .md files from the text step")
    parser.add_argument("registry", type=Path, help="holds counterparties.yaml and ndas/")
    parser.add_argument(
        "--pdf-folder", type=Path, required=True, help="the folder given to the inventory step"
    )
    parser.add_argument(
        "--base-url", required=True, help="the SharePoint address of that same folder"
    )
    parser.add_argument(
        "--our-name", action="append", required=True, help="our company's name; can be repeated"
    )
    parser.add_argument(
        "--no-model", action="store_true", help="patterns only; every record goes to review"
    )
    args = parser.parse_args(argv)
    if not args.base_url.startswith("https://"):
        parser.error("--base-url must start with https://")
    if not args.text_folder.is_dir():
        parser.error(f"{args.text_folder} is not a folder")
    try:
        counterparties, aliases = load_counterparties(args.registry / "counterparties.yaml")
        # Every NDA by id, with its file. Letters are linked to these.
        ndas = {}
        for path in sorted((args.registry / "ndas").glob("*.md")):
            nda = _load(load_nda, path)
            ndas[nda.nda_id] = (nda, path)
        events = {
            event.event_id: event
            for event in (
                _load(load_event, path) for path in sorted((args.registry / "events").glob("*.md"))
            )
        }
    except (OSError, ValueError) as error:
        parser.error(str(error))

    done = {nda.sha256 for nda, _ in ndas.values()} | {event.sha256 for event in events.values()}
    files, not_loaded = read_folder(args.text_folder)
    letters: list[tuple[TextFile, DocType]] = []
    failed_ndas: list[TextFile] = []
    written = linked = kept = 0

    def leave_out(file: TextFile, doc_type: DocType, reason: object) -> None:
        row = {"source_path": file.source_path, "sha256": file.sha256}
        not_loaded.append(row | {"doc_type": doc_type.value, "reason": str(reason)})

    for file in files:
        if file.sha256 in done:
            kept += 1
            continue
        try:
            nda, _, tasks = extract_nda(
                file.pages,
                nda_id=next_id("N", [*ndas, *(e.nda_id for e in events.values())]),
                source_url=source_link(file.source_path, args.pdf_folder, args.base_url),
                sha256=file.sha256,
                our_names=args.our_name,
                counterparties=counterparties,
                aliases=aliases,
                poor_ocr_pages=file.poor_ocr_pages,
                weak_words=file.weak_words,
                ask=None if args.no_model else ask_model,
            )
            path = write_nda(nda, file.pages, args.registry / "ndas")
        except (OSError, ValueError, RuntimeError, HTTPException) as error:
            if isinstance(error.__cause__, ConnectionRefusedError):  # every file would fail
                print(f"STOPPED: {error}. Start it, then run this again", file=sys.stderr)
                return 1
            doc_type = classify(file.pages)[0]
            if doc_type in LETTERS:
                letters.append((file, doc_type))
                continue
            if doc_type is DocType.NDA:
                failed_ndas.append(file)
            leave_out(file, doc_type, error)
            continue
        # A letter linked when this company had one NDA may be about the new one.
        tasks += [
            ReviewTask(
                id=f"{nda.nda_id}-{e.event_id}",
                nda_id=nda.nda_id,
                reason=f"{e.event_type} {e.event_id} is linked to {e.nda_id}, the same company's "
                "other NDA. Check which one it is about",
            )
            for e in events.values()
            if e.nda_id in ndas and ndas[e.nda_id][0].counterparty_id == nda.counterparty_id
        ]
        add_tasks(args.registry / "review_tasks.csv", tasks)
        ndas[nda.nda_id] = (nda, path)
        written += 1
        print(f"{nda.nda_id} {file.source_path}")

    # Letters come last, so that every NDA is counted first.
    for file, doc_type in letters:
        try:
            company_ids = _company_ids(file, counterparties, aliases)
            if len(company_ids) != 1:
                named = ", ".join(sorted(company_ids)) or "none"
                raise ValueError(f"can't tell which company this is from. Known companies: {named}")
            theirs = [n for n, (nda, _) in ndas.items() if nda.counterparty_id in company_ids]
            if len(theirs) != 1:
                raise ValueError(
                    f"the company has {len(theirs)} NDAs: {', '.join(theirs) or 'none'}"
                )
            for other in failed_ndas:
                if company_ids & _company_ids(other, counterparties, aliases):
                    raise ValueError(
                        f"another NDA of this company is not loaded: {other.source_path}"
                    )
            nda, path = ndas[theirs[0]]
            link = source_link(file.source_path, args.pdf_folder, args.base_url)
            # An NDA can list an event that has no file yet. Its id is taken too.
            listed = [event_id for other, _ in ndas.values() for event_id in other.events]
            event_id = next_id("E", [*events, *listed])
            event, tasks = read_letter(file, LETTERS[doc_type], event_id, nda, link)
            write_event(event, path, file.pages, args.registry / "events")
        except (OSError, ValueError) as error:
            leave_out(file, doc_type, error)
            continue
        add_tasks(args.registry / "review_tasks.csv", tasks)
        events[event.event_id] = event
        linked += 1
        print(f"{event.event_id} {file.source_path}: {event.event_type} of {nda.nda_id}")

    with (args.registry / "not_loaded.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, NOT_LOADED_COLUMNS)
        writer.writeheader()
        writer.writerows(map(_safe, not_loaded))
    print(
        f"{written} NDAs written, {linked} letters linked, {kept} already done, "
        f"{len(not_loaded)} not loaded"
    )
    by_hand = [row for row in not_loaded if row.get("doc_type") in EVENTS]
    if by_hand:
        print(
            f"WARNING: {len(by_hand)} amendments, renewals or notices need an event file made by "
            "hand. Until then, their NDAs can show the wrong status:",
            file=sys.stderr,
        )
        for row in by_hand:
            print(f"  {row['doc_type']}: {row['source_path']}", file=sys.stderr)
    return 1 if not_loaded else 0


if __name__ == "__main__":
    # Windows can't print every letter a file name may hold. Show a code for it, don't crash.
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())
