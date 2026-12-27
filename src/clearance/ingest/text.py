"""Write the text of every PDF in the inventory, marked by page. Scanned pages go through OCR.

uv run python -m clearance.ingest.text inventory.csv OUTPUT_FOLDER

Writes one <sha256>.md per unique PDF. Files already in the output folder are kept, so an
interrupted run can be started again. To redo a file, delete its .md file first.
"""

import argparse
import csv
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pypdfium2 as pdfium
import yaml

from .pdf import read_pages


def extract(data: bytes) -> tuple[dict[int, str], dict[int, float | None]]:
    """Return the text and the OCR quality by page number. Quality is None if OCR wasn't used."""
    pages = dict(enumerate(read_pages(data), start=1))
    text = {number: page.text for number, page in pages.items()}
    quality: dict[int, float | None] = dict.fromkeys(pages)
    scanned = [number for number, page in pages.items() if page.is_scan]
    if scanned:
        for number, (page_text, page_quality) in ocr(data, scanned).items():
            text[number] = page_text
            quality[number] = page_quality
    return text, quality


def ocr(data: bytes, page_numbers: list[int]) -> dict[int, tuple[str, float]]:
    """Run OCRmyPDF on these pages of a temporary copy. Return each page's text and quality."""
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
        result = subprocess.run(command, env=env, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"OCRmyPDF failed: {result.stderr.strip()[-500:]}")
        return {number: _read_ocr_page(work, number) for number in page_numbers}


def _read_ocr_page(work: Path, number: int) -> tuple[str, float]:
    found = list(work.glob(f"*/{number:06d}_ocr_hocr.hocr"))
    if len(found) != 1:
        raise RuntimeError(f"OCRmyPDF left no result for page {number}")
    quality = ocr_quality(found[0].read_text(encoding="utf-8"))
    text = found[0].with_suffix(".txt").read_text(encoding="utf-8").strip() if quality else ""
    return text, quality


def ocr_quality(hocr: str) -> float:
    """Tesseract's average confidence in the page's words, 0 to 1. No words scores 0."""
    words = re.findall(r"x_wconf (\d+)[^>]*>(.*?)</span>", hocr, re.DOTALL)
    scores = [int(score) for score, word in words if re.sub(r"<[^>]*>", "", word).strip()]
    return round(sum(scores) / len(scores) / 100, 2) if scores else 0.0


def to_markdown(
    source: str, sha256: str, text: dict[int, str], quality: dict[int, float | None]
) -> str:
    front_matter = {
        "source_path": source,
        "sha256": sha256,
        "page_count": len(text),
        "ocr_used": any(score is not None for score in quality.values()),
        "ocr_quality": quality,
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
            parser.error(f"{tool} is not installed. Run: brew install tesseract ocrmypdf")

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
    sys.exit(main())
