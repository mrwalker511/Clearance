import shutil
from pathlib import Path

import pytest

from clearance.ask import main

FIXTURES = Path(__file__).parent / "fixtures"


def ask(capsys, name: str, day: str, registry: Path = FIXTURES) -> str:
    main([str(registry), name, "--as-of", day])
    return capsys.readouterr().out


@pytest.fixture
def registry(tmp_path):
    """A copy of the fixtures that a test can change."""
    for name in ("ndas", "events"):
        shutil.copytree(FIXTURES / name, tmp_path / name)
    shutil.copy(FIXTURES / "counterparties.yaml", tmp_path)
    return tmp_path


def replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_shows_status_rule_reason_dates_and_coverage(capsys):
    out = ask(capsys, "ACME Corp.", "2024-06-30")
    assert out.startswith("N1, Acme Corporation (on 2024-06-30, rule A5 / B1)")
    assert "Active. Evergreen since 2014-05-01, no termination on file" in out
    assert "Protected. NDA in force" in out
    assert "effective_date 2014-05-01" in out
    assert "Purpose:    evaluating a supply relationship" in out
    assert "Direction:  Mutual" in out
    assert "Record:     Verified" in out
    assert "N1-acme.pdf" in out


def test_subsidiary_is_covered_via_parent(capsys):
    out = ask(capsys, "Acme Robotics", "2024-06-30")
    assert "rule A15" in out
    assert "Covered via parent Acme Corporation" in out


def test_needs_review_hides_the_terms(capsys):
    out = ask(capsys, "Hooli Labs", "2024-06-30")
    assert "Needs Review" in out and "rule A16" in out
    assert "Purpose:" not in out and "Direction:" not in out


def test_one_way_warning_is_shown(capsys):
    assert "WARNING:    One-way NDA" in ask(capsys, "Globex", "2024-06-30")


def test_unconfirmed_parent_is_named_but_not_used(capsys):
    out = ask(capsys, "Vandelay Export Co", "2024-06-30")
    assert "Unknown. No NDA on file" in out
    assert "Unknown relationship: Vandelay Imports" in out
    assert "N5" not in out


def test_unknown_name(capsys):
    out = ask(capsys, "Nobody", "2024-06-30")
    assert out.startswith("Answer (on 2024-06-30, rule A0 / B6)")
    assert "No NDA on file for Nobody" in out


def test_lists_other_ndas_under_the_answer(capsys, registry):
    # Give Acme's company a second NDA by moving Globex's to it.
    replace(registry / "ndas/N2-globex.md", "counterparty_id: C3", "counterparty_id: C1")
    out = ask(capsys, "Acme", "2026-01-01", registry)
    lead, others = out.split("Other NDAs found:")
    assert "N1," in lead and "Active" in lead
    assert "N2," in others and "Expired" in others


def test_shows_amended_purpose_only_from_its_effective_date(capsys, registry):
    event = registry / "events/E1-globex-amendment.md"
    text = event.read_text(encoding="utf-8")
    quote = text.split("new_value: {page: 1, quote: ")[1].split("}")[0].strip('"')
    replace(event, "changed_field: term_months", "changed_field: purpose_scope")
    replace(event, "new_value: 36", f'new_value: "{quote}"')
    assert f"Purpose:    {quote}" not in ask(capsys, "Globex", "2023-10-31", registry)
    assert f"Purpose:    {quote}" in ask(capsys, "Globex", "2023-11-01", registry)


def test_a_bad_file_stops_the_answer(registry):
    replace(registry / "events/E2-vandelay-termination.md", "event_id: E2", "event_id: E9")
    with pytest.raises(SystemExit, match="No answer. Fix these first"):
        main([str(registry), "Vandelay Imports"])
