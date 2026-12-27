"""Write one Markdown file per NDA or letter, and prove it loads before it counts."""

import re
from collections.abc import Callable
from pathlib import Path

import yaml

from clearance.models import NDA, AgreementEvent, load_event, load_nda, normalize_name

from .quotes import squash


def write_nda(nda: NDA, pages: dict[int, str], folder: Path) -> Path:
    """Write ndas/<nda_id>-<name>.md. Never overwrites: the file may hold an attorney's fixes."""
    return _write(nda, nda.nda_id, nda.counterparty, pages, folder, load_nda)


def write_event(event: AgreementEvent, nda_path: Path, pages: dict[int, str], folder: Path) -> Path:
    """Write events/<event_id>-<name>.md and list the event in its NDA. Both happen or neither."""
    nda = load_nda(nda_path)[0]
    name = f"{nda.counterparty} {event.event_type}"
    path = _write(event, event.event_id, name, pages, folder, load_event)
    try:
        _list_event(nda_path, nda, event.event_id)
    except BaseException:
        path.unlink()
        raise
    return path


def _list_event(path: Path, nda: NDA, event_id: str) -> None:
    """Change only the events line. The rest of the file may hold an attorney's fixes and notes."""
    with path.open(encoding="utf-8", newline="") as file:  # newline="" keeps the line endings
        text = file.read()
    events = (*nda.events, event_id)
    line = f"events: [{', '.join(events)}]"
    end = "\r\n" if "\r\n" in text else "\n"
    _, header, body = re.split(r"^---\r?\n", text, maxsplit=2, flags=re.MULTILINE)
    header = re.sub(r"^events:.*\n(?:[ ]*- .*\n)*", "", header, flags=re.MULTILINE)
    draft = path.with_suffix(".tmp")
    try:
        with draft.open("w", encoding="utf-8", newline="") as file:
            file.write(f"---{end}{header}{line}{end}---{end}{body}")
        if load_nda(draft)[0] != nda.model_copy(update={"events": events}):
            raise ValueError(f"can't add {event_id} to {path.name}. Add it to events by hand")
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)


def _write(
    record: NDA | AgreementEvent,
    record_id: str,
    name: str,
    pages: dict[int, str],
    folder: Path,
    load: Callable,
) -> Path:
    if existing := [p for p in folder.glob("*.md") if p.name.startswith(f"{record_id}-")]:
        raise FileExistsError(f"{existing[0]} already exists")
    front_matter = yaml.safe_dump(
        record.model_dump(mode="json", exclude_none=True),
        sort_keys=False,
        allow_unicode=True,
        width=100,
    )
    body = "\n\n".join(f"## Page {page}\n\n{text.strip()}" for page, text in pages.items())
    path = folder / f"{record_id}-{normalize_name(name).replace(' ', '-')}.md"
    draft = path.with_suffix(".tmp")
    folder.mkdir(parents=True, exist_ok=True)
    try:
        draft.write_text(f"---\n{front_matter}---\n{body}\n", encoding="utf-8")
        loaded, loaded_pages = load(draft)
        if loaded != record or [(n, squash(t)) for n, t in loaded_pages.items()] != [
            (n, squash(t)) for n, t in pages.items()
        ]:
            raise ValueError(f"{path.name} does not read back the same as it was written")
        draft.rename(path)
    finally:
        draft.unlink(missing_ok=True)
    return path
