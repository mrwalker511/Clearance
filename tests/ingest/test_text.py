"""Text extraction: native text, form fields, OCR, and the page-marked files."""

import re
import shutil
from pathlib import Path

import pytest
import yaml

from clearance.ingest import inventory, text

PDFS = Path(__file__).parents[1] / "fixtures" / "pdfs"

needs_ocr = pytest.mark.skipif(
    not (shutil.which("ocrmypdf") and shutil.which("tesseract")),
    reason="OCR tools missing. Run: brew install tesseract ocrmypdf",
)


def read_output(path: Path) -> tuple[dict, dict[int, str]]:
    """Split the file the same way clearance.models.files does."""
    _, header, body = re.split(r"^---\n", path.read_text(encoding="utf-8"), maxsplit=2, flags=re.M)
    parts = re.split(r"^## Page (\d+)$", body, flags=re.M)
    assert parts[0] == ""
    pages = {int(n): page.strip() for n, page in zip(parts[1::2], parts[2::2], strict=True)}
    return yaml.safe_load(header), pages


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """Run both commands on the fixtures once."""
    folder = tmp_path_factory.mktemp("text")
    inventory.main([str(PDFS), str(folder / "inventory.csv")])
    exit_code = text.main([str(folder / "inventory.csv"), str(folder / "out")])
    files = [read_output(path) for path in (folder / "out").iterdir()]
    return exit_code, {Path(header["source_path"]).name: (header, pages) for header, pages in files}


@needs_ocr
def test_one_file_per_unique_readable_pdf(run):
    exit_code, files = run
    assert set(files) == {
        "form-vandelay.pdf",
        "mixed-signed-hooli.pdf",
        "native-globex-copy.pdf",
        "poor-scan-initech.pdf",
        "scan-initech.pdf",
    }
    assert exit_code == 1  # broken.pdf is reported as a failure


@needs_ocr
def test_native_pdf_keeps_its_text_and_has_no_ocr_score(run):
    header, pages = run[1]["native-globex-copy.pdf"]
    assert header["page_count"] == 2
    assert header["ocr_used"] is False
    assert header["ocr_quality"] == {1: None, 2: None}
    assert "effective as of January 15, 2022" in pages[1]
    assert "twenty-four (24) months" in pages[2]


@needs_ocr
def test_scan_is_read_on_the_right_pages(run):
    header, pages = run[1]["scan-initech.pdf"]
    assert header["ocr_used"] is True
    assert "effective as of March 1, 2016" in pages[1]
    assert "thirty-six (36) months" in pages[2]
    assert all(score > 0.9 for score in header["ocr_quality"].values())


@needs_ocr
def test_only_the_scanned_page_of_a_signed_pdf_goes_through_ocr(run):
    """Page 2 has a typed stamp over a scan. The stamp must not hide the scan."""
    header, pages = run[1]["mixed-signed-hooli.pdf"]
    assert header["ocr_quality"][1] is None
    assert header["ocr_quality"][2] > 0.9
    assert "June 10, 2019 between Example Corp" in pages[1]
    assert "This Agreement ends when the engagement ends" in pages[2]


@needs_ocr
def test_poor_scan_scores_lower_than_a_good_one(run):
    poor = run[1]["poor-scan-initech.pdf"][0]["ocr_quality"][1]
    good = run[1]["scan-initech.pdf"][0]["ocr_quality"][1]
    assert 0 < poor < good


@needs_ocr
def test_misread_date_is_listed_even_though_the_page_scores_well(run):
    """The scan says "March 1, 2016". OCR loses the 1."""
    header, pages = run[1]["poor-scan-initech.pdf"]
    weak = {entry["word"]: entry["confidence"] for entry in header["ocr_weak_words"][1]}
    assert header["ocr_quality"][1] > 0.8
    assert "March 1, 2016" not in pages[1]
    assert any(word.startswith("March") and score < 0.5 for word, score in weak.items())
    assert all(word in pages[1] for word in weak)


def test_typed_form_fields_are_included():
    pages, _ = text.extract((PDFS / "form-vandelay.pdf").read_bytes())
    assert "April 2, 2018" in pages[1]


def test_words_are_read_with_their_confidence():
    hocr = (
        "<span class='ocrx_word' title='bbox 0 0 1 1; x_wconf 90'>Term</span>"
        "<span class='ocrx_word' title='bbox 0 0 1 1; x_wconf 50'><strong>R&amp;D</strong></span>"
        "<span class='ocrx_word' title='bbox 0 0 1 1; x_wconf 95'> </span>"
    )
    assert text.read_words(hocr) == [("Term", 0.9), ("R&D", 0.5)]
    assert text.read_words("<html></html>") == []


def test_a_line_in_the_pdf_cannot_start_a_new_page(tmp_path):
    path = tmp_path / "a.md"
    markdown = text.to_markdown("a.pdf", "0" * 64, {1: "before\n## Page 2\nafter"}, {})
    path.write_text(markdown, encoding="utf-8")
    assert list(read_output(path)[1]) == [1]


@pytest.fixture
def one_pdf(tmp_path, monkeypatch) -> Path:
    """A folder with one native PDF and its inventory. OCR tools aren't needed for it."""
    monkeypatch.setattr(text.shutil, "which", lambda tool: tool)
    shutil.copy(PDFS / "native-globex.pdf", tmp_path / "a.pdf")
    inventory.main([str(tmp_path), str(tmp_path / "inventory.csv")])
    return tmp_path


def test_second_run_keeps_finished_files(one_pdf, capsys):
    args = [str(one_pdf / "inventory.csv"), str(one_pdf / "out")]
    assert text.main(args) == 0
    assert text.main(args) == 0
    assert "0 written, 1 already done, 0 failed" in capsys.readouterr().out


def test_file_changed_since_the_inventory_is_refused(one_pdf, capsys):
    shutil.copy(PDFS / "form-vandelay.pdf", one_pdf / "a.pdf")
    assert text.main([str(one_pdf / "inventory.csv"), str(one_pdf / "out")]) == 1
    assert "file changed since the inventory" in capsys.readouterr().err
    assert list((one_pdf / "out").iterdir()) == []


def test_failed_ocr_is_reported_and_writes_nothing(one_pdf, monkeypatch, capsys):
    shutil.copy(PDFS / "scan-initech.pdf", one_pdf / "a.pdf")
    inventory.main([str(one_pdf), str(one_pdf / "inventory.csv")])

    def fail(command, **_):
        return text.subprocess.CompletedProcess(command, 15, stdout="", stderr="made-up failure")

    monkeypatch.setattr(text.subprocess, "run", fail)
    assert text.main([str(one_pdf / "inventory.csv"), str(one_pdf / "out")]) == 1
    assert "made-up failure" in capsys.readouterr().err
    assert list((one_pdf / "out").iterdir()) == []


def test_missing_ocr_tools_stop_the_run(one_pdf, monkeypatch, capsys):
    monkeypatch.setattr(text.shutil, "which", lambda tool: None)
    with pytest.raises(SystemExit):
        text.main([str(one_pdf / "inventory.csv"), str(one_pdf / "out")])
    assert "brew install tesseract ocrmypdf" in capsys.readouterr().err
