"""Inspect existing Catalog ZIPs and prepare selected Items for re-crawl."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable
from pathlib import Path

from screenshot_crawler.catalog import CatalogError, CatalogService
from screenshot_crawler.catalog.job_lock import CatalogJobLockError
from screenshot_crawler.maintenance.recrawl import (
    ArchiveClassification,
    PrepareRecrawlError,
    ScanReport,
    ScanResult,
    apply_scan_results,
    scan_catalog,
)
from screenshot_crawler.maintenance.recrawl_apply import RecrawlPaths, recover_recrawl, undo_recrawl
from screenshot_crawler.maintenance.work_deletion_gate import WorkDeletionGateError
from screenshot_crawler.watchlist.service import WatchlistService


def _quoted(value: str | None) -> str:
    return '""' if value is None else repr(value)


def _print_result(entry: ScanResult, *, ignored_missing: bool = False, forced: bool = False) -> None:
    label = entry.classification.value
    if ignored_missing:
        label += " (ignored)"
    if forced:
        label += " (explicit recrawl)"
    print(label)
    title = entry.item.item_title or entry.item.order_label or entry.item.order_key
    print(f"  item={entry.item.id} order={entry.item.order_label or entry.item.order_key or '-'} title={_quoted(title)}")
    print(f"  archive={entry.archive_locator or '<none>'}")
    if entry.inspection is not None:
        print(
            f"  preferred={entry.inspection.preferred_count} "
            f"fallback={entry.inspection.fallback_count} "
            f"allowed_fallback={entry.inspection.allowed_fallback_count} "
            f"unexpected={entry.inspection.unexpected_count} pages={entry.inspection.page_count}"
        )
        if entry.inspection.extension_counts:
            print("  formats=" + ", ".join(
                f"{extension}:{count}" for extension, count in entry.inspection.extension_counts
            ))
    if entry.sha256 is not None:
        print(f"  sha256={entry.sha256} policy={entry.policy_revision}")
    if entry.reason:
        print(f"  reason={entry.reason}")


def _print_scan(report: ScanReport, *, site: str | None, work: str | None, show_all: bool, ignore_missing: bool) -> None:
    print("Scope:")
    print(f"  site: {site or '<all sites>'}")
    print(f"  work: {work or '<all works>'}")
    if report.selected_item_ids:
        print("  item IDs: " + ", ".join(str(value) for value in report.selected_item_ids))
        print(f"  force selected items: {bool(report.forced_item_ids)}")
    print()
    visible = (
        tuple(entry for entry in report.results if (
            show_all or not ignore_missing or entry.classification is not ArchiveClassification.MISSING
        ))
        if show_all or report.forced_item_ids
        else report.problem_results(ignore_missing=ignore_missing)
    )
    if visible:
        print("Items:" if show_all or report.forced_item_ids else "Problems:")
        for entry in visible:
            _print_result(
                entry,
                ignored_missing=(
                    show_all
                    and ignore_missing
                    and entry.classification is ArchiveClassification.MISSING
                ),
                forced=(
                    entry.item.id in report.forced_item_ids
                    and entry.classification is ArchiveClassification.PREFERRED_ONLY
                ),
            )
            print()
    else:
        print("Problems:")
        print("  none")
        print()

    counts = report.counts()
    ignored = report.ignored_missing_count(ignore_missing=ignore_missing)
    problems = len(report.problem_results(ignore_missing=ignore_missing))
    candidates = len(report.recrawl_results(ignore_missing=ignore_missing))
    manual = len(report.manual_review_results())
    print("Summary:")
    print(f"  scanned completed items: {report.scanned_completed_items}")
    for classification in ArchiveClassification:
        print(f"  {classification.value}: {counts[classification.value]}")
    print(f"  ignored missing: {ignored}")
    print(f"  problems: {problems}")
    print(f"  recrawl candidates: {candidates}")
    print(f"  manual review required: {manual}")
    if report.unsupported_sources:
        print(f"  sources without a format policy: {report.unsupported_sources}")


def _positive_item_id(value: str) -> int:
    try:
        result = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("item ID must be a positive integer") from exc
    if result <= 0:
        raise argparse.ArgumentTypeError("item ID must be a positive integer")
    return result


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prepare_recrawl.py",
        description="Inspect completed archive artifacts and prepare safe re-crawls.",
    )
    parser.add_argument("--site", help="Exact site scope")
    parser.add_argument("--work", help="Exact Work.title scope")
    parser.add_argument("--work-key", help="Exact Catalog work_key scope")
    parser.add_argument("--item-id", type=_positive_item_id, action="append", help="Exact Catalog Item ID; repeat for multiple items")
    parser.add_argument("--force", action="store_true", help="Include PREFERRED_ONLY items; requires explicit --item-id")
    parser.add_argument("--catalog", type=Path, default=Path("catalog.sqlite"))
    parser.add_argument("--watchlist", type=Path, help="Watchlist paired with --catalog")
    parser.add_argument("--library-dir", type=Path, default=Path("output/Books"))
    parser.add_argument("--status-dir", type=Path, help="Completion JSON root")
    parser.add_argument("--management-root", type=Path, help="Management records root")
    parser.add_argument(
        "--backup-root",
        type=Path,
        default=Path("output/reimport-backup"),
        help="Backup root (default: output/reimport-backup)",
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--apply", action="store_true", help="Move/update recrawl candidates")
    action.add_argument("--recover", action="store_true", help="Recover interrupted preparation")
    action.add_argument("--undo", metavar="OPERATION", help="Restore a prepared archive")
    parser.add_argument("--show-all", action="store_true", help="Show PREFERRED_ONLY items too")
    parser.add_argument(
        "--ignore-missing",
        action="store_true",
        help="Report MISSING only in --show-all; never recrawl or mutate it",
    )
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.site is None and args.work is None and args.work_key is None and not args.item_id:
        print("ERROR one of --site, --work, --work-key or --item-id is required", file=sys.stderr)
        return 1
    if args.force and not args.item_id:
        print("ERROR --force requires explicit --item-id selection", file=sys.stderr)
        return 1
    try:
        catalog = CatalogService(args.catalog)
        watchlist = WatchlistService(args.watchlist or catalog.path.parent / "watchlist.yaml")
        if args.recover or args.undo:
            if not args.work_key or args.site or args.work or args.item_id:
                raise PrepareRecrawlError("Recovery and undo require only an exact --work-key")
            paths = RecrawlPaths(
                catalog.path, watchlist.path, args.library_dir, args.backup_root,
                args.status_dir or args.library_dir.parent / "crawl-status",
                args.management_root or args.library_dir.parent / "management",
            )
            print(recover_recrawl(paths, args.work_key) if args.recover else undo_recrawl(
                paths, args.work_key, args.undo,
            ))
            return 0
        if args.apply and args.work is not None and args.work_key is None:
            works, _, _, _ = catalog.read_works_items_sources_and_targets(site=args.site)
            if sum(work.title == args.work.strip() for work in works) > 1:
                raise PrepareRecrawlError("Ambiguous Work title; specify --work-key")
        report = scan_catalog(
            catalog, site=args.site, work=args.work, work_key=args.work_key, item_ids=args.item_id,
            force=args.force, watchlist=watchlist,
        )
        for key in report.skipped_archived:
            print(f"SKIP Archived Work: {key}")
        _print_scan(
            report,
            site=args.site,
            work=args.work,
            show_all=args.show_all,
            ignore_missing=args.ignore_missing,
        )
        if args.apply:
            applied = apply_scan_results(
                catalog,
                report,
                library_dir=args.library_dir,
                backup_root=args.backup_root,
                ignore_missing=args.ignore_missing,
                watchlist=watchlist,
                management_root=args.management_root, status_dir=args.status_dir,
            )
            print("Apply:")
            print(f"  archives moved: {applied.archives_moved}")
            print(f"  artifacts marked missing: {applied.artifacts_marked_missing}")
            print(f"  items returned to pending: {applied.items_returned_pending}")
            print(f"  skipped ambiguous: {applied.skipped_ambiguous}")
            print(f"  failed: {applied.failed}")
            for detail in applied.details:
                print(f"  {detail}")
            return int(applied.failed > 0)
        else:
            print("Dry-run only.")
        return 0
    except (PrepareRecrawlError, CatalogError, CatalogJobLockError, WorkDeletionGateError, OSError, ValueError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover - exercised through the CLI
    raise SystemExit(main())
