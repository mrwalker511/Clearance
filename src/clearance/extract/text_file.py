"""Read the .md files written by clearance.ingest.text."""

import re
from pathlib import Path
from typing import NamedTuple

import yaml

from . import config

KEYS = ("source_path", "sha256", "page_count", "ocr_quality", "ocr_weak_words")


class TextFile(NamedTuple):
    pages: dict[int, str]
    source_path: str
    sha256: str
    poor_ocr_pages: frozenset[int]
    weak_words: dict[int, dict[str, float]]  # by page: each word OCR was unsure of, and its score


def read_text_file(path: Path) -> TextFile:
    match = re.match(r"---\n(.*?\n)---\n(.*)", path.read_text(encoding="utf-8"), re.DOTALL)
    header = yaml.safe_load(match[1]) if match else {}
    # Never assume a missing list is empty: older files have no ocr_weak_words.
    if missing := [key for key in KEYS if key not in header]:
        raise ValueError(
            f"{path.name} has no {', '.join(missing)}. Delete it and run the text step again"
        )
    parts = re.split(r"^## Page (\d+)$", match[2], flags=re.MULTILINE)
    pages = {int(n): text.strip() for n, text in zip(parts[1::2], parts[2::2], strict=True)}
    expected = list(range(1, header["page_count"] + 1))
    if list(pages) != expected or list(header["ocr_quality"]) != expected:
        raise ValueError(f"{path.name} does not have all of its {header['page_count']} pages")

    weak_words: dict[int, dict[str, float]] = {}
    for page, entries in header["ocr_weak_words"].items():
        words = weak_words.setdefault(page, {})
        for entry in entries:  # keep the lowest score if a word is listed twice
            words[entry["word"]] = min(entry["confidence"], words.get(entry["word"], 1))
    return TextFile(
        pages=pages,
        source_path=header["source_path"],
        sha256=header["sha256"],
        poor_ocr_pages=frozenset(
            page
            for page, quality in header["ocr_quality"].items()
            if quality is not None and quality < config.POOR_OCR_QUALITY  # None: no OCR needed
        ),
        weak_words=weak_words,
    )
