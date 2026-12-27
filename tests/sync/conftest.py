"""A made-up registry on disk, and a stand-in for the rules engine."""

import shutil
from pathlib import Path

import pytest

from clearance.models import ProtectionStatus, SharingStatus, StatusResult
from clearance.sync.index import build_index, load_registry

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def registry_dir(tmp_path):
    """A copy of the fixtures that a test can change."""
    return Path(shutil.copytree(FIXTURES, tmp_path / "registry"))


@pytest.fixture
def evaluate():
    """Canned answers, not rules: N3 needs review, everything else is Active."""

    def fake(nda, events, as_of):
        review = nda.nda_id == "N3"
        return StatusResult(
            nda_id=nda.nda_id,
            as_of=as_of,
            sharing_status=SharingStatus.NEEDS_REVIEW if review else SharingStatus.ACTIVE,
            protection_status=(
                ProtectionStatus.NEEDS_REVIEW if review else ProtectionStatus.PROTECTED
            ),
            rule_fired="FAKE",
            status_reason=f"canned answer, {len(events)} events",
            protection_reason="canned answer",
            dates_used={"effective_date": nda.effective_date},
        )

    return fake


@pytest.fixture
def build(registry_dir, evaluate):
    """Build the index from the registry as it is on disk now."""

    def _build(as_of, evaluate=evaluate):
        return build_index(load_registry(registry_dir), as_of, evaluate)

    return _build


@pytest.fixture
def edit(registry_dir):
    """Replace text in one registry file."""

    def _edit(name, old, new):
        path = registry_dir / name
        text = path.read_text(encoding="utf-8")
        assert old in text
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    return _edit
