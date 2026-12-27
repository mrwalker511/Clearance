"""Exports are plain local files. A dry run prints the changes and writes nothing."""

import csv

import pytest

from clearance.sync.__main__ import main


@pytest.fixture
def run(registry_dir, tmp_path, evaluate, capsys):
    """Run the command and return what it printed."""

    def _run(*options, evaluate=evaluate, as_of="2026-12-27"):
        main([str(registry_dir), str(tmp_path / "out"), "--as-of", as_of, *options], evaluate)
        return capsys.readouterr().out

    return _run


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def test_dry_run_writes_nothing(run, tmp_path):
    printed = run("--dry-run")
    assert "ndas: 5 rows" in printed
    assert "+ N2: nda_id=N2" in printed
    assert "nothing written" in printed
    assert not (tmp_path / "out").exists()


def test_export_writes_one_file_per_list(run, tmp_path):
    run()
    assert {p.name for p in (tmp_path / "out").iterdir()} == {
        "ndas.csv", "counterparties.csv", "aliases.csv", "events.csv", "review_queue.csv",
        "index.db",
    }  # fmt: skip
    ndas = read(tmp_path / "out/ndas.csv")
    assert [row["nda_id"] for row in ndas] == ["N1", "N2", "N3", "N4", "N5"]
    assert {row["status_as_of"] for row in ndas} == {"2026-12-27"}


def test_second_run_has_no_changes(run):
    run()
    printed = run("--dry-run")
    assert printed.count("no changes") == 5


def test_changes_are_listed_against_the_last_export(run, edit, registry_dir):
    run()
    edit("ndas/N1-acme.md", "review_status: Verified", "review_status: Unreviewed")
    (registry_dir / "ndas/N4-hooli.md").unlink()
    printed = run("--dry-run")
    assert "~ N1: review_status: 'Verified' -> 'Unreviewed'" in printed
    assert "- N4: no longer in the index" in printed


def test_a_new_day_is_summed_up_in_one_line(run):
    run()
    printed = run("--dry-run", as_of="2026-12-28")
    assert "~ 5 more with only a new status_as_of date" in printed


def test_no_export_without_the_rules_engine(run, tmp_path):
    assert "status is blank" in run("--dry-run", evaluate=None)
    with pytest.raises(SystemExit, match="needs the rules engine"):
        run(evaluate=None)
    assert not (tmp_path / "out").exists()


def test_a_bad_file_keeps_the_last_export(run, edit, tmp_path):
    run()
    before = (tmp_path / "out/ndas.csv").read_bytes()
    edit("ndas/N1-acme.md", "nda_type: Evergreen", "nda_type: Forever")
    with pytest.raises(SystemExit, match="N1-acme.md"):
        run()
    assert (tmp_path / "out/ndas.csv").read_bytes() == before


def test_text_that_looks_like_a_formula_is_made_safe(run, edit, tmp_path):
    edit("counterparties.yaml", "Soylent Robotics", '"=1+1 Café"')
    run()
    assert read(tmp_path / "out/counterparties.csv")[-1]["legal_name"] == "'=1+1 Café"
