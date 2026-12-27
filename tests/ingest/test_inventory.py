"""Inventory: the made-up PDFs in tests/fixtures/pdfs, plus a few built on the spot."""

import csv
import hashlib
import io
import shutil
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from clearance.ingest import inventory
from clearance.ingest.pdf import read_pages

PDFS = Path(__file__).parents[1] / "fixtures" / "pdfs"


@pytest.fixture(scope="module")
def rows(tmp_path_factory) -> dict[str, dict]:
    output = tmp_path_factory.mktemp("inventory") / "inventory.csv"
    inventory.main([str(PDFS), str(output)])
    with output.open(newline="", encoding="utf-8") as file:
        return {Path(row["path"]).name: row for row in csv.DictReader(file)}


def test_every_pdf_is_listed_once(rows):
    assert set(rows) == {path.name for path in PDFS.glob("*.pdf")}


@pytest.mark.parametrize(
    ("name", "page_count", "has_text_layer", "scanned_pages"),
    [
        ("native-globex.pdf", "2", "True", "0"),
        ("scan-initech.pdf", "2", "False", "2"),
        ("poor-scan-initech.pdf", "1", "False", "1"),
        ("mixed-signed-hooli.pdf", "2", "True", "1"),
        ("form-vandelay.pdf", "1", "True", "0"),
    ],
)
def test_pages_and_text_layer(rows, name, page_count, has_text_layer, scanned_pages):
    row = rows[name]
    assert row["page_count"] == page_count
    assert row["has_text_layer"] == has_text_layer
    assert row["scanned_pages"] == scanned_pages
    assert row["error"] == ""


def test_size_and_hash(rows):
    data = (PDFS / "scan-initech.pdf").read_bytes()
    assert rows["scan-initech.pdf"]["size_bytes"] == str(len(data))
    assert rows["scan-initech.pdf"]["sha256"] == hashlib.sha256(data).hexdigest()


def test_only_the_second_copy_is_a_duplicate(rows):
    first = rows["native-globex-copy.pdf"]
    assert rows["native-globex.pdf"]["duplicate_of"] == first["path"]
    assert [name for name, row in rows.items() if row["duplicate_of"]] == ["native-globex.pdf"]


def test_broken_pdf_gets_an_error_and_no_guesses(rows):
    row = rows["broken.pdf"]
    assert row["error"]
    assert row["page_count"] == row["has_text_layer"] == row["scanned_pages"] == ""


def test_finds_pdfs_in_subfolders_and_skips_macos_leftovers(tmp_path, capsys):
    folder = tmp_path / "2019" / "signed"
    folder.mkdir(parents=True)
    shutil.copy(PDFS / "native-globex.pdf", folder / "UPPER.PDF")
    (folder / "._UPPER.PDF").write_bytes(b"macOS leftovers")
    (folder / "draft.docx").write_bytes(b"not a PDF")
    output = tmp_path / "inventory.csv"
    inventory.main([str(tmp_path), str(output)])
    with output.open(newline="", encoding="utf-8") as file:
        assert [Path(row["path"]).name for row in csv.DictReader(file)] == ["UPPER.PDF"]
    assert "{'.docx': 1}" in capsys.readouterr().out


def test_missing_folder_is_an_error(tmp_path):
    with pytest.raises(SystemExit):
        inventory.main([str(tmp_path / "nowhere"), str(tmp_path / "inventory.csv")])


def test_blank_page_is_not_a_scan():
    pdf = pdfium.PdfDocument.new()
    pdf.new_page(612, 792)
    buffer = io.BytesIO()
    pdf.save(buffer)
    [page] = read_pages(buffer.getvalue())
    assert page.text == ""
    assert not page.is_scan
