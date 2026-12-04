"""Make one BookWalker local quota attempt available again.

Both a failed entry and an additional book use this same manual operation.
This does not change BookWalker's server-side remaining reading time.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from screenshot_crawler.catalog import CatalogError, CatalogJobLockError
from screenshot_crawler.maintenance.bookwalker_quota import restore_bookwalker_quota


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Make one BookWalker local quota attempt available again in the current "
            "05:00 JST window. Does not add server-side reading time or accumulate slots."
        )
    )
    parser.add_argument(
        "--catalog", type=Path, default=Path("catalog.sqlite"),
        help="Catalog SQLite path (default: catalog.sqlite)",
    )
    parser.add_argument(
        "--apply", action="store_true",
        help="Clear the current local reservation without creating a backup",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    source = restore_bookwalker_quota(args.catalog, apply=args.apply)
    if source is None:
        print("BookWalker local quota is already available (1 slot); no changes.")
        return 0
    print(f"Catalog: {args.catalog}")
    print(f"Source: {source.id} ({source.external_id})")
    print(f"Local reservation: {source.quota_started_at}")
    print("Action: restore one local slot (0 -> 1); no server-side time is added.")
    if args.apply:
        print("Applied. One local slot is available. No backup created.")
    else:
        print("Dry run only. Re-run with --apply to restore the slot.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (CatalogError, CatalogJobLockError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
