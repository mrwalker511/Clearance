"""Made-up documents and a fake model, so the tests never need llama-server."""

from pathlib import Path

import pytest

from clearance.extract import extract_nda
from clearance.models import load_counterparties, load_nda

FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.fixture
def sample():
    """Load a sample NDA: sample("N2-globex") gives the correct record and its pages."""
    return lambda name: load_nda(FIXTURES / "ndas" / f"{name}.md")


@pytest.fixture
def extract():
    """Run the pipeline. `answers` is what the fake model says: {field: (value, page, quote)}."""
    counterparties, aliases = load_counterparties(FIXTURES / "counterparties.yaml")

    def run(pages, answers=None, nda_id="N9", **options):
        reply = {
            name: {"value": value, "page": page, "quote": quote}
            for name, (value, page, quote) in (answers or {}).items()
        }
        return extract_nda(
            pages,
            nda_id=nda_id,
            source_url="https://sharepoint.example.com/made-up.pdf",
            sha256="0" * 64,
            our_names=["Example Corp"],
            counterparties=counterparties,
            aliases=aliases,
            ask=None if answers is None else lambda pages, our_names: reply,
            **options,
        )

    return run
