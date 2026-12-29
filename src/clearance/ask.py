"""Answer for one company: is there a valid NDA, what does it cover, what is still protected?

uv run python -m clearance.ask REGISTRY "Company name" [--as-of YYYY-MM-DD]
"""

import argparse
import sys
from datetime import date
from pathlib import Path

from clearance.models import NDA, AgreementEvent, SharingStatus, StatusResult
from clearance.rules import lookup
from clearance.rules.status import apply_amendments
from clearance.sync.index import load_registry


def describe(result: StatusResult, ndas: list[NDA], events: list[AgreementEvent]) -> str:
    """One result as text. The status, reason and dates are the rules engine's own."""
    nda = next((n for n in ndas if n.nda_id == result.nda_id), None)
    title = f"{nda.nda_id}, {nda.counterparty}" if nda else "Answer"
    lines = [
        f"{title} (on {result.as_of}, rule {result.rule_fired})",
        f"  Sharing:    {result.sharing_status}. {result.status_reason}",
        f"  Protection: {result.protection_status}. {result.protection_reason}",
    ]
    if result.warning:
        lines.append(f"  WARNING:    {result.warning}")
    if result.dates_used:
        dates = ", ".join(f"{name} {day}" for name, day in result.dates_used.items())
        lines.append(f"  Dates used: {dates}")
    if nda:
        # The terms of a Needs Review record can't be relied on, so they are not shown.
        if result.sharing_status is not SharingStatus.NEEDS_REVIEW:
            its_events = [e for e in events if e.nda_id == nda.nda_id]
            terms, _ = apply_amendments(nda, its_events, result.as_of)
            lines.append(f"  Purpose:    {terms.purpose_scope or 'not recorded'}")
            lines.append(f"  Direction:  {terms.direction or 'not recorded'}")
        lines.append(f"  Record:     {nda.review_status}")
        lines.append(f"  PDF:        {nda.source_url}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m clearance.ask", description="Answer for one company name."
    )
    parser.add_argument("registry", type=Path, help="holds counterparties.yaml, ndas/, events/")
    parser.add_argument("name", help="the company's legal name or a known alias")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    args = parser.parse_args(argv)

    try:
        registry = load_registry(args.registry)
    except (OSError, ValueError) as error:
        raise SystemExit(f"No answer. Fix these first:\n{error}") from error
    answer = lookup(
        args.name,
        args.as_of,
        registry.counterparties,
        registry.aliases,
        registry.ndas,
        registry.events,
    )
    print(describe(answer.lead, registry.ndas, registry.events))
    if answer.note:
        print(f"\n{answer.note}")
    if answer.others:
        print("\nOther NDAs found:")
    for result in answer.others:
        print(f"\n{describe(result, registry.ndas, registry.events)}")


if __name__ == "__main__":
    # Windows can't print every letter a name may hold. Show a code for it, don't crash.
    sys.stdout.reconfigure(errors="backslashreplace")
    main()
