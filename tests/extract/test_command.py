"""The command: a folder of text files in, NDA records and review tasks out."""

import csv
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from clearance.extract import __main__ as command
from clearance.ingest import inventory
from clearance.ingest import text as ingest
from clearance.models import SharingStatus, load_nda
from clearance.rules.status import evaluate
from clearance.sync.index import load_registry

PDFS = Path(__file__).parents[1] / "fixtures" / "pdfs"
COMPANIES = """counterparties:
  - {id: C1, legal_name: Globex Inc.}
  - {id: C2, legal_name: Initech LLC}
  - {id: C3, legal_name: Hooli Inc.}
aliases: []
"""
NDA_TEXT = """NONDISCLOSURE AGREEMENT

This Agreement is effective as of March 7, 2016 between Example Corp and Globex Inc.

Term. This Agreement remains in effect for a period of twenty-four (24) months.

Example Corp
By: /s/ Jordan Sample

Globex Inc.
By: /s/ Robin Specimen"""
NOTICE = "NOTICE OF TERMINATION\n\nGlobex Inc. is ending its Nondisclosure Agreement."


@pytest.fixture
def folders(tmp_path):
    for name in ("text", "registry", "pdfs"):
        (tmp_path / name).mkdir()
    (tmp_path / "registry" / "counterparties.yaml").write_text(COMPANIES, encoding="utf-8")
    return tmp_path


def add_text(folders, name, pages, ocr_pages=None, sha=None):
    sha = (sha or name[0]) * 64
    source = str((folders / "pdfs").resolve() / name)
    markdown = ingest.to_markdown(source, sha, pages, ocr_pages or {})
    (folders / "text" / f"{sha}.md").write_text(markdown, encoding="utf-8")


def run(folders, *extra, pdfs=None):
    return command.main(
        [str(folders / "text"), str(folders / "registry")]
        + ["--pdf-folder", str(pdfs or folders / "pdfs")]
        + ["--base-url", "https://sharepoint.example.com/NDAs/", "--our-name", "Example Corp"]
        + (list(extra) or ["--no-model"])
    )


def rows(folders, name):
    with (folders / "registry" / name).open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def records(folders):
    return {p.name: load_nda(p)[0] for p in sorted((folders / "registry" / "ndas").glob("*.md"))}


def test_ids_follow_the_pdf_paths_and_links_use_the_base_address(folders):
    add_text(folders, "b/Globex & Co #2.pdf", {1: NDA_TEXT}, sha="1")
    add_text(folders, "a/first.pdf", {1: NDA_TEXT}, sha="2")
    assert run(folders) == 0
    found = records(folders)
    assert list(found) == ["N0001-globex.md", "N0002-globex.md"]
    base = "https://sharepoint.example.com/NDAs"
    assert [n.source_url for n in found.values()] == [
        f"{base}/a/first.pdf",
        f"{base}/b/Globex%20%26%20Co%20%232.pdf",
    ]


def test_a_second_run_keeps_ids_and_an_attorneys_fixes(folders):
    add_text(folders, "b.pdf", {1: NDA_TEXT})
    run(folders)
    path = folders / "registry" / "ndas" / "N0001-globex.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("review_status: Needs Review", "owner: Attorney"),
        encoding="utf-8",
    )
    before, tasks = path.read_text(encoding="utf-8"), rows(folders, "review_tasks.csv")

    add_text(folders, "a.pdf", {1: NDA_TEXT})  # sorts first, but must not take N0001
    assert run(folders) == 0
    assert path.read_text(encoding="utf-8") == before
    assert [(n.nda_id, n.sha256[0]) for n in records(folders).values()] == [
        ("N0001", "b"),
        ("N0002", "a"),
    ]
    after = rows(folders, "review_tasks.csv")
    assert after[: len(tasks)] == tasks
    assert len({task["id"] for task in after}) == len(after) > len(tasks)


def test_a_termination_notice_is_never_skipped_quietly(folders, capsys):
    add_text(folders, "a.pdf", {1: NOTICE})
    add_text(folders, "b.pdf", {1: NDA_TEXT})
    assert run(folders) == 1
    [row] = rows(folders, "not_loaded.csv")
    assert (row["doc_type"], Path(row["source_path"]).name) == ("Termination", "a.pdf")
    assert "WARNING: 1 amendments, renewals or notices" in capsys.readouterr().err
    assert list(records(folders)) == ["N0001-globex.md"]  # a refused file uses no number


def test_files_that_fail_are_listed_and_the_rest_carry_on(folders):
    add_text(folders, "a.pdf", {1: NDA_TEXT.replace("Globex Inc.", "Unheard Of Ltd")})
    add_text(folders, "b.pdf", {1: NDA_TEXT})
    (folders / "text" / "old.md").write_text("no front matter", encoding="utf-8")
    assert run(folders) == 1
    reasons = {Path(r["source_path"]).name: r["reason"] for r in rows(folders, "not_loaded.csv")}
    assert "can't tell which company" in reasons["a.pdf"]
    assert "run the text step again" in reasons["old.md"]
    assert len(records(folders)) == 1


def test_a_pdf_outside_the_pdf_folder_gets_no_made_up_link(folders):
    add_text(folders, "a.pdf", {1: NDA_TEXT})
    assert run(folders, pdfs=folders / "elsewhere") == 1
    assert records(folders) == {}


def test_any_file_name_can_be_printed(folders):
    """Windows writes to a pipe or file in cp1252, which has no Japanese letters."""
    add_text(folders, "契約.pdf", {1: NDA_TEXT}, sha="1")
    command_line = [sys.executable, "-m", "clearance.extract", folders / "text"]
    command_line += [folders / "registry", "--pdf-folder", folders / "pdfs", "--no-model"]
    command_line += ["--base-url", "https://sharepoint.example.com", "--our-name", "Example Corp"]
    env = os.environ | {"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    result = subprocess.run(command_line, env=env, capture_output=True, encoding="cp1252")
    assert result.returncode == 0, result.stderr
    assert "1 written" in result.stdout


def test_a_broken_record_stops_the_run(folders, capsys):
    """Its hash and number can't be read, so carrying on could create a second record."""
    (folders / "registry" / "ndas").mkdir()
    (folders / "registry" / "ndas" / "N0001-globex.md").write_text("broken", encoding="utf-8")
    add_text(folders, "a.pdf", {1: NDA_TEXT})
    with pytest.raises(SystemExit):
        run(folders)
    assert "N0001-globex.md first" in capsys.readouterr().err


def test_no_model_server_stops_the_run(folders, monkeypatch, capsys):
    monkeypatch.setattr("clearance.extract.config.LLM_URL", "http://127.0.0.1:9")
    add_text(folders, "a.pdf", {1: NDA_TEXT})
    assert run(folders, "--our-name", "Example Corporation") == 1
    assert "STOPPED: llama-server is not running" in capsys.readouterr().err
    assert not (folders / "registry" / "not_loaded.csv").exists()


def test_ocr_doubts_reach_the_record_and_the_rules_engine(folders, monkeypatch):
    term = "for a period of twenty-four (24) months"
    answers = {
        "effective_date": ("2016-03-07", "effective as of March 7, 2016"),
        "nda_type": ("Fixed", term),
        "term_months": (24, term),
        "signed_status": ("Fully", "/s/ Robin Specimen"),
    }
    reply = {f: {"value": v, "page": 1, "quote": q} for f, (v, q) in answers.items()}
    monkeypatch.setattr(command, "ask_model", lambda pages, our_names: reply)
    weak = [{"word": "7,", "confidence": 0.4}]
    add_text(folders, "a.pdf", {1: NDA_TEXT})
    add_text(folders, "b.pdf", {1: NDA_TEXT}, {1: ingest.OcrPage(NDA_TEXT, 0.95, weak)})
    add_text(folders, "c.pdf", {1: NDA_TEXT, 2: ""}, {2: ingest.OcrPage("", 0.0, [])})
    assert run(folders, "--our-name", "Example Corporation") == 0

    statuses = [
        evaluate(nda, [], date(2017, 1, 1)).sharing_status for nda in records(folders).values()
    ]
    review = SharingStatus.NEEDS_REVIEW
    assert statuses == [SharingStatus.ACTIVE, review, review]
    reasons = {
        (t["nda_id"], t["field_name"]): t["reason"] for t in rows(folders, "review_tasks.csv")
    }
    assert 'unsure of "7,"' in reasons["N0002", "effective_date"]
    assert "any words on page 2" in reasons["N0003", ""]


@pytest.mark.skipif(
    not (shutil.which("ocrmypdf") and shutil.which("tesseract")),
    reason="OCR tools missing. See docs/setup.md",
)
def test_from_pdfs_to_a_registry_that_sync_can_load(folders):
    inventory.main([str(PDFS), str(folders / "inventory.csv")])
    ingest.main([str(folders / "inventory.csv"), str(folders / "text")])
    assert run(folders, pdfs=PDFS) == 1  # Vandelay is not in this counterparties.yaml
    [row] = rows(folders, "not_loaded.csv")
    assert Path(row["source_path"]).name == "form-vandelay.pdf"
    registry = load_registry(folders / "registry")
    assert [(n.nda_id, n.counterparty_id, n.effective_date) for n in registry.ndas] == [
        ("N0001", "C3", date(2019, 6, 10)),
        ("N0002", "C1", date(2022, 1, 15)),
        ("N0003", "C2", None),  # the poor scan: its date was misread
        ("N0004", "C2", date(2016, 3, 1)),
    ]
