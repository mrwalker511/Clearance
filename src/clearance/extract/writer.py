"""Write one Markdown file per NDA, and prove it loads before it counts."""

from pathlib import Path

import yaml

from clearance.models import NDA, load_nda, normalize_name

from .quotes import squash


def write_nda(nda: NDA, pages: dict[int, str], folder: Path) -> Path:
    """Write ndas/<nda_id>-<name>.md. Never overwrites: the file may hold an attorney's fixes."""
    if existing := [p for p in folder.glob("*.md") if p.name.startswith(f"{nda.nda_id}-")]:
        raise FileExistsError(f"{existing[0]} already exists")
    front_matter = yaml.safe_dump(
        nda.model_dump(mode="json", exclude_none=True),
        sort_keys=False,
        allow_unicode=True,
        width=100,
    )
    body = "\n\n".join(f"## Page {page}\n\n{text.strip()}" for page, text in pages.items())
    path = folder / f"{nda.nda_id}-{normalize_name(nda.counterparty).replace(' ', '-')}.md"
    draft = path.with_suffix(".tmp")
    folder.mkdir(parents=True, exist_ok=True)
    try:
        draft.write_text(f"---\n{front_matter}---\n{body}\n", encoding="utf-8")
        loaded, loaded_pages = load_nda(draft)
        if loaded != nda or [(n, squash(t)) for n, t in loaded_pages.items()] != [
            (n, squash(t)) for n, t in pages.items()
        ]:
            raise ValueError(f"{path.name} does not read back the same as it was written")
        draft.rename(path)
    finally:
        draft.unlink(missing_ok=True)
    return path
