"""Turn the text files from ingest into NDA records.

uv run python -m clearance.extract TEXT_FOLDER REGISTRY --pdf-folder FOLDER \\
    --base-url https://... --our-name "Example Corp"

REGISTRY holds counterparties.yaml. This adds:
- ndas/<nda_id>-<name>.md for each new NDA. A PDF that already has a record is left alone.
- review_tasks.csv: what a person must check, and why. New tasks are added at the end.
- not_loaded.csv: every file with no record, and why. Written again on each run.
"""

import argparse
import csv
import re
import sys
from http.client import HTTPException
from pathlib import Path
from unicodedata import normalize
from urllib.parse import quote

import yaml

from clearance.models import ReviewTask, load_counterparties, load_event, load_nda

from .classify import DocType, classify
from .llm import ask_model
from .pipeline import extract_nda
from .text_file import TextFile, read_text_file
from .writer import write_nda

EVENTS = (DocType.AMENDMENT, DocType.RENEWAL, DocType.TERMINATION, DocType.NON_RENEWAL)
TASK_COLUMNS = ("id", "nda_id", "field_name", "reason")
NOT_LOADED_COLUMNS = ("source_path", "sha256", "doc_type", "reason")


def existing_records(registry: Path) -> tuple[set[str], int]:
    """The hash of every PDF with a record, and the highest NDA number used."""
    hashes, highest = set(), 0
    for path in sorted((registry / "ndas").glob("*.md")):
        nda = _load(load_nda, path)
        hashes.add(nda.sha256)
        if match := re.fullmatch(r"N(\d+)", nda.nda_id):
            highest = max(highest, int(match[1]))
    for path in sorted((registry / "events").glob("*.md")):
        hashes.add(_load(load_event, path).sha256)
    return hashes, highest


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
        done, number = existing_records(args.registry)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    files, not_loaded = read_folder(args.text_folder)
    written = kept = 0
    for file in files:
        if file.sha256 in done:
            kept += 1
            continue
        try:
            nda, _, tasks = extract_nda(
                file.pages,
                nda_id=f"N{number + 1:04d}",
                source_url=source_link(file.source_path, args.pdf_folder, args.base_url),
                sha256=file.sha256,
                our_names=args.our_name,
                counterparties=counterparties,
                aliases=aliases,
                poor_ocr_pages=file.poor_ocr_pages,
                weak_words=file.weak_words,
                ask=None if args.no_model else ask_model,
            )
            write_nda(nda, file.pages, args.registry / "ndas")
        except (OSError, ValueError, RuntimeError, HTTPException) as error:
            if isinstance(error.__cause__, ConnectionRefusedError):  # every file would fail
                print(f"STOPPED: {error}. Start it, then run this again", file=sys.stderr)
                return 1
            row = {"source_path": file.source_path, "sha256": file.sha256, "reason": str(error)}
            not_loaded.append(row | {"doc_type": classify(file.pages)[0].value})
            continue
        add_tasks(args.registry / "review_tasks.csv", tasks)
        number += 1
        written += 1
        print(f"{nda.nda_id} {file.source_path}")

    with (args.registry / "not_loaded.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, NOT_LOADED_COLUMNS)
        writer.writeheader()
        writer.writerows(map(_safe, not_loaded))
    print(f"{written} written, {kept} already done, {len(not_loaded)} not loaded")
    events = [row for row in not_loaded if row.get("doc_type") in EVENTS]
    if events:
        print(
            f"WARNING: {len(events)} amendments, renewals or notices need an event file made by "
            "hand. Until then, their NDAs can show the wrong status:",
            file=sys.stderr,
        )
        for row in events:
            print(f"  {row['doc_type']}: {row['source_path']}", file=sys.stderr)
    return 1 if not_loaded else 0


if __name__ == "__main__":
    # Windows can't print every letter a file name may hold. Show a code for it, don't crash.
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())
