"""python -m clearance.sync REGISTRY OUTPUT [--as-of YYYY-MM-DD] [--dry-run]"""

import argparse
import sys
from datetime import date
from pathlib import Path

from .export import describe_changes, last_export, list_rows, write_files
from .index import ENGINE, TABLES, Evaluate, build_index, load_registry


def main(argv: list[str] | None = None, evaluate: Evaluate | None = ENGINE) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m clearance.sync",
        description="Build the index and write the files to import into SharePoint.",
    )
    parser.add_argument("registry", type=Path, help="holds counterparties.yaml, ndas/, events/")
    parser.add_argument("output", type=Path, help="where index.db and the CSV files go")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--dry-run", action="store_true", help="print changes, write nothing")
    args = parser.parse_args(argv)

    try:
        registry = load_registry(args.registry)
    except (OSError, ValueError) as error:
        raise SystemExit(f"Nothing written. Fix these first:\n{error}") from error
    db = build_index(registry, args.as_of, evaluate)

    for table in TABLES:
        changes = describe_changes(table, last_export(args.output, table), list_rows(db, table))
        print("\n".join(changes))
    if evaluate is None:
        print("\nWARNING: clearance.rules.evaluate does not exist yet, so status is blank.")
    if args.dry_run:
        print("\nDry run: nothing written.")
    elif evaluate is None:
        raise SystemExit("Nothing written: an export needs the rules engine.")
    else:
        write_files(db, args.output)
        print(f"\nWrote index.db and {len(TABLES)} CSV files to {args.output}")


if __name__ == "__main__":
    # Windows can't print every letter a file name may hold. Show a code for it, don't crash.
    sys.stdout.reconfigure(errors="backslashreplace")
    main()
