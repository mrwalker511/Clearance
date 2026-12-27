"""Write the text of every PDF in the inventory, marked by page. Scanned pages go through OCR.

uv run python -m clearance.ingest.text inventory.csv OUTPUT_FOLDER

Writes one <sha256>.md per unique PDF. Files already in the output folder are kept, so an
interrupted run can be started again. To redo a file, delete its .md file first.
"""

import argparse
import csv
import hashlib
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
import yaml

from .pdf import read_pages

WEAK_WORD = 0.8  # words Tesseract is less sure of than this are listed in the file


@dataclass
class OcrPage:
    text: str
    quality: float
    weak_words: list[dict]  # for example {"word": "March’,", "confidence": 0.0}


def extract(data: bytes) -> tuple[dict[int, str], dict[int, OcrPage]]:
    """Return every page's text, and the OCR details of the scanned pages, by page number."""
    pages = dict(enumerate(read_pages(data), start=1))
    text = {number: page.text for number, page in pages.items()}
    scanned = [number for number, page in pages.items() if page.is_scan]
    ocr_pages = ocr(data, scanned) if scanned else {}
    text |= {number: page.text for number, page in ocr_pages.items()}
    return text, ocr_pages


def ocr(data: bytes, page_numbers: list[int]) -> dict[int, OcrPage]:
    """Run OCRmyPDF on these pages of a temporary copy."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder, "source.pdf")
        source.write_bytes(data)
        # Each page's text and word confidence are only in OCRmyPDF's working files, so keep
        # those, inside our own temporary folder.
        work = Path(folder, "work")
        work.mkdir()
        command = [
            "ocrmypdf", "--force-ocr", "--pages", ",".join(map(str, page_numbers)),
            "--rotate-pages", "--deskew", "--output-type", "none", "--keep-temporary-files",
            "--invalidate-digital-signatures",  # it refuses signed PDFs otherwise
            str(source), "-",
        ]  # fmt: skip
        env = os.environ | {"TMPDIR": str(work)}
        result = subprocess.run(
            command, env=env, capture_output=True, encoding="utf-8", errors="replace"
        )
        if result.returncode != 0:
            raise RuntimeError(f"OCRmyPDF failed: {result.stderr.strip()[-500:]}")
        return {number: _read_ocr_page(work, number) for number in page_numbers}


def _read_ocr_page(work: Path, number: int) -> OcrPage:
    found = list(work.glob(f"*/{number:06d}_ocr_hocr.hocr"))
    if len(found) != 1:
        raise RuntimeError(f"OCRmyPDF left no result for page {number}")
    words = read_words(found[0].read_text(encoding="utf-8"))
    if not words:
        return OcrPage(text="", quality=0.0, weak_words=[])
    return OcrPage(
        text=found[0].with_suffix(".txt").read_text(encoding="utf-8").strip(),
        # An average can hide one misread date, so the weak words are listed too.
        quality=round(sum(confidence for _, confidence in words) / len(words), 2),
        weak_words=[{"word": w, "confidence": c} for w, c in words if c < WEAK_WORD],
    )


def read_words(hocr: str) -> list[tuple[str, float]]:
    """Each word on the page, in order, with Tesseract's confidence in it from 0 to 1."""
    found = re.findall(r"x_wconf (\d+)[^>]*>(.*?)</span>", hocr, re.DOTALL)
    words = [
        (html.unescape(re.sub(r"<[^>]*>", "", word)).strip(), int(confidence) / 100)
        for confidence, word in found
    ]
    return [(word, confidence) for word, confidence in words if word]


def to_markdown(
    source: str, sha256: str, text: dict[int, str], ocr_pages: dict[int, OcrPage]
) -> str:
    front_matter = {
        "source_path": source,
        "sha256": sha256,
        "page_count": len(text),
        "ocr_used": bool(ocr_pages),
        # Pages that didn't need OCR have no score.
        "ocr_quality": {n: ocr_pages[n].quality if n in ocr_pages else None for n in text},
        "ocr_weak_words": {n: page.weak_words for n, page in ocr_pages.items() if page.weak_words},
    }
    header = yaml.safe_dump(front_matter, sort_keys=False, allow_unicode=True)
    parts = []
    for number, page in text.items():
        # Indent a line in the PDF that looks like our page heading, so it can't split a page.
        page = re.sub(r"^## Page", " ## Page", page, flags=re.MULTILINE)
        parts.append(f"## Page {number}\n\n{page}\n")
    return f"---\n{header}---\n" + "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the text of every PDF, marked by page.")
    parser.add_argument("inventory", type=Path, help="the CSV file from the inventory step")
    parser.add_argument("output", type=Path, help="folder for the .md files")
    args = parser.parse_args(argv)
    for tool in ("ocrmypdf", "tesseract"):
        if shutil.which(tool) is None:
            parser.error(f"{tool} was not found. See docs/setup.md")

    args.output.mkdir(parents=True, exist_ok=True)
    with args.inventory.open(newline="", encoding="utf-8") as file:
        rows = [row for row in csv.DictReader(file) if not row["duplicate_of"]]

    written = kept = failed = 0
    for row in rows:
        target = args.output / f"{row['sha256']}.md"
        try:
            if row["error"]:
                raise RuntimeError(row["error"])
            if target.exists():
                kept += 1
                continue
            data = Path(row["path"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != row["sha256"]:
                raise RuntimeError("file changed since the inventory, so run the inventory again")
            markdown = to_markdown(row["path"], row["sha256"], *extract(data))
        except (OSError, RuntimeError, pdfium.PdfiumError) as error:
            failed += 1
            print(f"FAILED {row['path']}: {error}", file=sys.stderr)
            continue
        # Rename at the end, so stopping halfway never leaves a partial file behind.
        partial = target.with_suffix(".partial")
        partial.write_text(markdown, encoding="utf-8")
        partial.replace(target)
        written += 1
    print(f"{written} written, {kept} already done, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    # Windows can't print every letter a file name may hold. Show a code for it, don't crash.
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())
