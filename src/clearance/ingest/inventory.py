"""List every PDF in a folder. Reads the files and never changes them.

uv run python -m clearance.ingest.inventory FOLDER inventory.csv
"""

import argparse
import csv
import hashlib
import sys
from collections import Counter
from pathlib import Path

import pypdfium2 as pdfium

from .pdf import read_pages

COLUMNS = (
    "path", "size_bytes", "sha256", "page_count", "has_text_layer", "scanned_pages",
    "duplicate_of", "error",
)  # fmt: skip


def find_files(folder: Path) -> list[Path]:
    """Every file under the folder, in a fixed order. Folders we can't open are reported."""

    def report(error: OSError) -> None:
        print(f"SKIPPED FOLDER {error.filename}: {error.strerror}", file=sys.stderr)

    return sorted(
        parent / name
        for parent, _, names in folder.resolve().walk(on_error=report)
        for name in names
        if not name.startswith(".")  # macOS leaves "._name.pdf" files on shared drives
    )


def make_inventory(pdfs: list[Path]) -> list[dict]:
    """One row per PDF. A file that can't be read gets an error, and the rest carry on."""
    rows = []
    first_seen: dict[str, Path] = {}
    for path in pdfs:
        row = dict.fromkeys(COLUMNS, "") | {"path": path}
        rows.append(row)
        try:
            data = path.read_bytes()
            row["size_bytes"] = len(data)
            row["sha256"] = hashlib.sha256(data).hexdigest()
            original = first_seen.setdefault(row["sha256"], path)
            if original != path:
                row["duplicate_of"] = original
            pages = read_pages(data)
        except (OSError, pdfium.PdfiumError) as error:
            row["error"] = str(error)
            continue
        row["page_count"] = len(pages)
        row["has_text_layer"] = any(page.text for page in pages)
        row["scanned_pages"] = sum(page.is_scan for page in pages)
    return rows


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="List every PDF in a folder.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path, help="the CSV file to write")
    args = parser.parse_args(argv)
    if not args.folder.is_dir():
        parser.error(f"{args.folder} is not a folder")

    files = find_files(args.folder)
    pdfs = [path for path in files if path.suffix.lower() == ".pdf"]
    rows = make_inventory(pdfs)
    with args.output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    unique = [row for row in rows if not row["duplicate_of"]]
    print(f"{len(rows)} PDFs: {len(rows) - len(unique)} exact duplicates, {len(unique)} unique")
    print(f"Unique PDFs with scanned pages: {sum(bool(row['scanned_pages']) for row in unique)}")
    print(f"Unique PDFs that can't be read: {sum(bool(row['error']) for row in unique)}")
    others = Counter(p.suffix.lower() or "none" for p in files if p.suffix.lower() != ".pdf")
    if others:
        print("Other file types, not listed:", dict(others.most_common()))


if __name__ == "__main__":
    # Windows can't print every letter a file name may hold. Show a code for it, don't crash.
    sys.stdout.reconfigure(errors="backslashreplace")
    main()
