"""Command line entry point for crawl and probe."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from collections import Counter
from collections.abc import Awaitable
from dataclasses import replace
from pathlib import Path
from typing import Any

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from screenshot_crawler.auth.env import (
    env_value,
    read_env_file,
    require_site_env_value,
)
from screenshot_crawler.batch import (
    BatchCandidate,
    BatchExecutionError,
    BatchExecutor,
    BatchInterruptedError,
    BatchPlan,
    BatchPlanner,
    BatchPlanningError,
    CandidateExecutionError,
)
from screenshot_crawler.batch.executor import PreparedAccessResource
from screenshot_crawler.batch.grants import GrantOnlyReport, group_grant_candidates
from screenshot_crawler.batch.metrics import BatchMetricsWriter
from screenshot_crawler.batch.quota_refresh import (
    FULL_DISCOVERY_TIMEOUT_SECONDS,
    QuotaDiscoveryRefresh,
)
from screenshot_crawler.catalog import CatalogError, CatalogService
from screenshot_crawler.catalog.backup import backup_catalog, default_backup_path
from screenshot_crawler.catalog.export import export_catalog_csv
from screenshot_crawler.catalog.job_lock import CatalogJobLockError
from screenshot_crawler.catalog.migrations import migrate_catalog
from screenshot_crawler.core.access_guard import AccessGuard
from screenshot_crawler.core.browser import (
    DEFAULT_CDP_ENDPOINT,
    BrowserSession,
    close_browser,
    connect_browser,
    create_browser_context,
    default_browser_context,
    launch_browser,
    resolve_cdp_endpoint,
)
from screenshot_crawler.core.errors import AccessResourceUnavailableError, AccessStopError
from screenshot_crawler.core.models import RunConfig
from screenshot_crawler.core.packaging import package_crawl_output
from screenshot_crawler.core.progress import normalize_path
from screenshot_crawler.core.runner import CrawlerRunner
from screenshot_crawler.core.state import PageState
from screenshot_crawler.discovery import (
    DiscoveryAdapterRegistry,
    DiscoveryIncompleteError,
    DiscoveryService,
)
from screenshot_crawler.discovery.models import DiscoveredRecord, DiscoveryResult
from screenshot_crawler.discovery.pacing import DiscoveryPacer
from screenshot_crawler.discovery.validation import (
    blocked_discovery_result,
    discovery_capability_error,
)
from screenshot_crawler.maintenance.source_identity import SourceIdentityMaintenance
from screenshot_crawler.maintenance.work_deletion import (
    WorkDeletionApplyError,
    WorkDeletionPreviewService,
)
from screenshot_crawler.maintenance.work_deletion_gate import (
    WorkDeletionGateError,
    assert_work_deletion_gate_clear,
    catalog_work_lock,
    work_deletion_admission_lock,
)
from screenshot_crawler.probe.collector import ProbeCollector
from screenshot_crawler.runtime_settings import load_runtime_settings
from screenshot_crawler.site_adapters.hanayume.discovery import parse_hanayume_episode_url
from screenshot_crawler.site_adapters.registry import AdapterRegistry
from screenshot_crawler.site_policies import (
    BookWalkerSitePolicy,
    ComicFuzSitePolicy,
    EbookJapanSitePolicy,
    JumpPlusSitePolicy,
    KadocomiSitePolicy,
    MagapokeSitePolicy,
    MangaOneSitePolicy,
    PiccomaSitePolicy,
    SitePolicyRegistry,
    ZeblackSitePolicy,
)
from screenshot_crawler.site_policies.base import SitePolicyError
from screenshot_crawler.watchlist.models import WatchlistTarget
from screenshot_crawler.watchlist.reconcile import (
    ScopeReconciler,
    ScopeReconciliationError,
)
from screenshot_crawler.watchlist.service import WatchlistError, WatchlistService
from screenshot_crawler.watchlist.site_sync import ScopeSiteSyncService


class DiscoveryAllError(RuntimeError):
    """Raised after a multi-target Discovery run has one or more failures."""

    def __init__(self, failures: list[tuple[str, str]], total: int) -> None:
        self.failures = tuple(failures)
        self.total = total
        super().__init__(
            f"Discovery failed for {len(self.failures)} of {self.total} targets"
        )


class EpisodeListError(RuntimeError):
    """Raised when the read-only episode-list helper cannot complete safely."""


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be at least 1")
    return parsed


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="screenshot-crawler")
    subparsers = parser.add_subparsers(dest="command", required=True)

    probe = subparsers.add_parser("probe")
    probe.add_argument("--url", required=True)
    probe.add_argument("--output-dir", type=Path, default=Path("output/probe"))
    probe.add_argument("--site")
    probe.add_argument("--auth-state", type=Path)
    probe.add_argument("--auth-required", action="store_true")
    probe.add_argument("--headed", action="store_true")
    probe.add_argument(
        "--cdp-endpoint",
        help=(
            "Attach to an existing Chromium browser, "
            f"for example {DEFAULT_CDP_ENDPOINT}"
        ),
    )
    probe.add_argument(
        "--native-window",
        action="store_true",
        help="In headed mode, maximize Chromium and use its native viewport",
    )
    probe.add_argument(
        "--keep-open",
        action="store_true",
        help="Keep the headed browser open until Enter is pressed",
    )

    crawl = subparsers.add_parser("crawl")
    crawl.add_argument("--site", required=True)
    crawl.add_argument("--url", required=True)
    crawl.add_argument("--output-dir", type=Path, default=Path("output/crawl"))
    crawl.add_argument("--diagnostics-dir", type=Path)
    crawl.add_argument(
        "--library-dir",
        type=Path,
        default=Path("output/Books"),
        help="Root directory for completed ZIP archives (default: output/Books)",
    )
    crawl.add_argument("--max-pages", type=int, default=1000)
    crawl.add_argument("--max-same-content", type=int, default=3)
    crawl.add_argument(
        "--access-strategy",
        choices=("auto", "direct", "quota"),
        default="auto",
        help="Site access intent (direct/quota require adapter support)",
    )
    crawl.add_argument("--title")
    crawl.add_argument("--author")
    crawl.add_argument("--order")
    crawl.add_argument("--genre")
    crawl.add_argument("--env-file", type=Path, default=Path(".env"))
    crawl.add_argument(
        "--crawler-config",
        type=Path,
        default=Path("crawler.yaml"),
        help="Runtime settings YAML path (default: crawler.yaml)",
    )
    crawl.add_argument(
        "--cdp-endpoint",
        help=(
            "Attach to an existing Chromium browser "
            f"(default: site .env, CRAWLER_CDP_ENDPOINT, or {DEFAULT_CDP_ENDPOINT})"
        ),
    )
    crawl.add_argument(
        "--keep-open",
        action="store_true",
        help="Keep the connected browser open until Enter is pressed",
    )

    discover = subparsers.add_parser(
        "discover",
        help="Synchronize Watchlist targets into the Catalog",
    )
    target_group = discover.add_mutually_exclusive_group(required=True)
    target_group.add_argument("--key")
    target_group.add_argument(
        "--site",
        help="Synchronize registered targets for this site (Incremental uses enabled targets only)",
    )
    target_group.add_argument(
        "--all",
        action="store_true",
        help="Synchronize registered targets in file order (Incremental uses enabled targets only)",
    )
    discover.add_argument("--mode", choices=("full", "incremental"), required=True)
    discover.add_argument(
        "--yes", action="store_true",
        help="Confirm site/all Full Discovery, including Incremental OFF targets (for unattended use)",
    )
    discover.add_argument(
        "--watchlist",
        type=Path,
        default=Path("watchlist.yaml"),
        help="Watchlist YAML path (default: watchlist.yaml)",
    )
    discover.add_argument(
        "--catalog",
        type=Path,
        default=Path("catalog.sqlite"),
        help="Catalog SQLite path (default: catalog.sqlite)",
    )
    discover.add_argument("--env-file", type=Path, default=Path(".env"))
    discover.add_argument("--crawler-config", type=Path, default=Path("crawler.yaml"))
    discover.add_argument(
        "--cdp-endpoint",
        help=(
            "Attach to an existing Chromium browser "
            f"(default: site .env, CRAWLER_CDP_ENDPOINT, or {DEFAULT_CDP_ENDPOINT})"
        ),
    )
    discover.add_argument(
        "--keep-open",
        action="store_true",
        help="Keep the connected browser open until Enter is pressed",
    )

    episode_list = subparsers.add_parser(
        "episode-list",
        help="List episodes from a Zeblack or Jump+ page without Catalog writes",
    )
    episode_list.add_argument("--url", required=True)
    episode_list.add_argument(
        "--contains",
        action="append",
        default=[],
        metavar="TEXT",
        help="Show rows whose order key or visible title contains TEXT (repeatable, OR)",
    )
    episode_list.add_argument("--env-file", type=Path, default=Path(".env"))
    episode_list.add_argument(
        "--cdp-endpoint",
        help=(
            "Attach to an existing Chromium browser "
            f"(default: CRAWLER_CDP_ENDPOINT or {DEFAULT_CDP_ENDPOINT})"
        ),
    )
    episode_list.add_argument(
        "--keep-open",
        action="store_true",
        help="Keep the connected browser open until Enter is pressed",
    )

    login = subparsers.add_parser(
        "login",
        help="Log in to a site using credentials from a local .env file",
    )
    login.add_argument("--site", required=True)
    login.add_argument("--env-file", type=Path, default=Path(".env"))
    login.add_argument("--cdp-endpoint")
    login.add_argument(
        "--keep-open",
        action="store_true",
        help="Keep the connected browser open until Enter is pressed",
    )

    watch = subparsers.add_parser("watch", help="Manage Discovery watchlist targets")
    watch.add_argument(
        "--watchlist",
        type=Path,
        default=Path("watchlist.yaml"),
        help="Watchlist YAML path (default: watchlist.yaml)",
    )
    watch_subparsers = watch.add_subparsers(dest="watch_action", required=True)
    watch_list = watch_subparsers.add_parser("list", help="List watchlist targets")
    watch_list.add_argument("--watchlist", type=Path, default=argparse.SUPPRESS)

    watch_sync = watch_subparsers.add_parser(
        "scope-sync", help="Preview or apply Watchlist acquisition scope to Catalog"
    )
    watch_sync.add_argument("--watchlist", type=Path, default=argparse.SUPPRESS)
    watch_sync.add_argument(
        "--catalog", type=Path, default=Path("catalog.sqlite"),
        help="Catalog SQLite path (default: catalog.sqlite)",
    )
    sync_selector = watch_sync.add_mutually_exclusive_group(required=True)
    sync_selector.add_argument("--work-key")
    sync_selector.add_argument(
        "--site",
        help="Preview or apply every distinct Watchlist work that includes this site",
    )
    sync_mode = watch_sync.add_mutually_exclusive_group(required=True)
    sync_mode.add_argument("--dry-run", action="store_true", help="Preview only (read-only)")
    sync_mode.add_argument("--apply", action="store_true", help="Apply the reviewed scope flags")
    watch_sync.add_argument("--json", action="store_true", help="Print the preview as JSON")

    watch_add = watch_subparsers.add_parser("add", help="Add a watchlist target")
    watch_add.add_argument("--watchlist", type=Path, default=argparse.SUPPRESS)
    watch_add.add_argument("--key", required=True)
    watch_add.add_argument("--work-key", required=True)
    watch_add.add_argument("--site", required=True)
    watch_add.add_argument("--url", required=True)
    watch_add.add_argument("--label", required=True)
    watch_add.add_argument("--archive-order", type=int)
    watch_add.add_argument(
        "--catalog", type=Path, default=Path("catalog.sqlite"),
        help="Catalog used for the Work-deletion safety gate (default: catalog.sqlite)",
    )

    for action in ("remove", "enable", "disable"):
        action_parser = watch_subparsers.add_parser(action)
        action_parser.add_argument("--watchlist", type=Path, default=argparse.SUPPRESS)
        action_parser.add_argument("--key", required=True)
        action_parser.add_argument(
            "--catalog", type=Path, default=Path("catalog.sqlite"),
            help="Catalog used for the Work-deletion safety gate (default: catalog.sqlite)",
        )

    catalog = subparsers.add_parser("catalog", help="Manage and inspect Catalog data")
    catalog_subparsers = catalog.add_subparsers(dest="catalog_action", required=True)
    catalog_export = catalog_subparsers.add_parser(
        "export", help="Export Catalog items and sources as a CSV snapshot"
    )
    catalog_export.add_argument(
        "--catalog",
        type=Path,
        default=Path("catalog.sqlite"),
        help="Catalog SQLite path (default: catalog.sqlite)",
    )
    catalog_export.add_argument(
        "--output-dir",
        type=Path,
        default=Path("catalog-export"),
        help="Directory for six CSV snapshots (default: catalog-export)",
    )
    catalog_backup = catalog_subparsers.add_parser(
        "backup", help="Create a schema-neutral SQLite backup"
    )
    catalog_backup.add_argument(
        "--catalog",
        type=Path,
        default=Path("catalog.sqlite"),
        help="Catalog SQLite path (default: catalog.sqlite)",
    )
    catalog_backup.add_argument(
        "--output",
        type=Path,
        help="Backup SQLite path (default: backup/<catalog>-backup-<JST timestamp>.sqlite)",
    )
    catalog_migrate = catalog_subparsers.add_parser(
        "migrate", help="Explicitly migrate Catalog to the current schema"
    )
    catalog_migrate.add_argument(
        "--catalog",
        type=Path,
        default=Path("catalog.sqlite"),
        help="Catalog SQLite path (default: catalog.sqlite)",
    )
    catalog_migrate.add_argument(
        "--backup-dir",
        type=Path,
        default=Path("backup"),
        help="Directory for the automatic pre-migration backup (default: backup)",
    )
    catalog_item_status = catalog_subparsers.add_parser(
        "item-status", help="Show or change a Catalog item's Batch status"
    )
    catalog_item_status.add_argument("item_id", type=_positive_int)
    catalog_item_status.add_argument(
        "status", nargs="?", choices=("pending", "completed", "skipped", "external")
    )
    catalog_item_status.add_argument(
        "--catalog",
        type=Path,
        default=Path("catalog.sqlite"),
        help="Catalog SQLite path (default: catalog.sqlite)",
    )
    catalog_item_note = catalog_subparsers.add_parser(
        "item-note", help="Show or change a Catalog item's operator note"
    )
    catalog_item_note.add_argument("item_id", type=_positive_int)
    note_group = catalog_item_note.add_mutually_exclusive_group()
    note_group.add_argument("note", nargs="?", help="New note text")
    note_group.add_argument("--clear", action="store_true", help="Clear the note")
    catalog_item_note.add_argument(
        "--catalog",
        type=Path,
        default=Path("catalog.sqlite"),
        help="Catalog SQLite path (default: catalog.sqlite)",
    )
    catalog_identity = catalog_subparsers.add_parser(
        "source-identity",
        help="Plan or apply a manually confirmed Hanayume Source identity change",
    )
    catalog_identity.add_argument("--site", default="hanayume")
    catalog_identity.add_argument("--work-key", required=True)
    catalog_identity.add_argument("--old-external-id", required=True)
    catalog_identity.add_argument("--new-external-id", required=True)
    catalog_identity.add_argument("--new-url", required=True)
    catalog_identity.add_argument("--reason", required=True)
    catalog_identity.add_argument(
        "--body-revision-possible", action=argparse.BooleanOptionalAction, default=True,
        help="Record that the episode body may have changed (default: true)",
    )
    identity_mode = catalog_identity.add_mutually_exclusive_group(required=True)
    identity_mode.add_argument("--dry-run", action="store_true", help="Read-only plan")
    identity_mode.add_argument("--apply", action="store_true", help="Apply a reviewed plan")
    catalog_identity.add_argument(
        "--plan-token", help="Token printed by a prior dry-run; required for apply",
    )
    catalog_identity.add_argument(
        "--catalog", type=Path, default=Path("catalog.sqlite"),
        help="Catalog SQLite path (default: catalog.sqlite)",
    )
    catalog_identity.add_argument("--json", action="store_true", help="Print JSON")

    batch = subparsers.add_parser("batch", help="Plan or execute Catalog crawl candidates")
    batch_subparsers = batch.add_subparsers(dest="batch_action", required=True)
    batch_plan = batch_subparsers.add_parser(
        "plan", help="Create a read-only Batch Plan without crawling"
    )
    batch_plan.add_argument("--site", required=True)
    batch_plan.add_argument(
        "--key", dest="selected_keys", action="append", default=None,
        help="Restrict planning to Watchlist key(s); repeat for multiple keys",
    )
    batch_plan.add_argument(
        "--catalog",
        type=Path,
        default=Path("catalog.sqlite"),
        help="Catalog SQLite path (default: catalog.sqlite)",
    )
    batch_plan.add_argument(
        "--watchlist",
        type=Path,
        default=Path("watchlist.yaml"),
        help="Watchlist scope authority (default: watchlist.yaml)",
    )
    batch_plan.add_argument(
        "--library-dir",
        type=Path,
        default=Path("output/Books"),
        help="ZIP archive root used for collision preflight (default: output/Books)",
    )
    batch_run = batch_subparsers.add_parser(
        "run", help="Execute the planned candidates sequentially"
    )
    batch_run.add_argument("--site", required=True)
    batch_run.add_argument(
        "--key", dest="selected_keys", action="append", default=None,
        help="Restrict execution to Watchlist key(s); repeat for multiple keys",
    )
    batch_run.add_argument(
        "--watchlist", type=Path, default=Path("watchlist.yaml"),
        help="Watchlist labels for deferred grant-only results (default: watchlist.yaml)",
    )
    batch_run.add_argument(
        "--catalog",
        type=Path,
        default=Path("catalog.sqlite"),
        help="Catalog SQLite path (default: catalog.sqlite)",
    )
    batch_run.add_argument(
        "--output-root",
        type=Path,
        default=Path("output/batch"),
        help="Root for ordinary candidate runs (default: output/batch); managed capture sessions stay beside Catalog",
    )
    batch_run.add_argument(
        "--library-dir",
        type=Path,
        default=Path("output/Books"),
        help="Root directory for completed ZIP archives (default: output/Books)",
    )
    batch_run.add_argument("--env-file", type=Path, default=Path(".env"))
    batch_run.add_argument(
        "--crawler-config",
        type=Path,
        default=Path("crawler.yaml"),
        help="Runtime settings YAML path (default: crawler.yaml)",
    )
    batch_run.add_argument("--cdp-endpoint")
    batch_run.add_argument(
        "--limit",
        type=_positive_int,
        help="Maximum crawl slots, or selected grant attempts for --grant-only (N >= 1)",
    )
    batch_run.add_argument(
        "--grant-only",
        metavar="RESOURCE",
        help="Confirm an explicit access grant without capturing content",
    )
    batch_run.add_argument("--max-pages", type=int, default=1000)
    batch_run.add_argument("--max-same-content", type=int, default=3)
    batch_run.add_argument(
        "--keep-open",
        action="store_true",
        help="Keep the connected browser open until Enter is pressed",
    )
    work = subparsers.add_parser("work", help="Work maintenance operations")
    work_subparsers = work.add_subparsers(dest="work_action", required=True)
    from screenshot_crawler.maintenance.volume_builder.frontmatter_cli import add_frontmatter_parser

    add_frontmatter_parser(work_subparsers)
    work_delete = work_subparsers.add_parser("delete", help="Preview/apply Work deletion or manage recovery")
    delete_selector = work_delete.add_mutually_exclusive_group()
    delete_selector.add_argument("--work-key", help="Exact Work key to preview or delete")
    delete_selector.add_argument("--key", help="Exact Watchlist key to preview or delete")
    work_delete.add_argument("--catalog", type=Path, default=Path("catalog.sqlite"))
    work_delete.add_argument("--watchlist", type=Path, default=Path("watchlist.yaml"))
    work_delete.add_argument("--library-root", type=Path, default=Path("output/Books"))
    work_delete.add_argument("--reimport-backup-root", type=Path, help="Recrawl backup root (default: sibling reimport-backup)")
    work_delete.add_argument("--history-root", type=Path, help="History ZIP root (default: <library-root>-history)")
    work_delete.add_argument("--status-root", type=Path, default=Path("output/crawl-status"))
    work_delete.add_argument("--trash-root", type=Path, default=Path("output/trash/work-deletion"))
    work_delete.add_argument("--management", dest="management_paths", action="append", type=Path, default=[])
    work_delete_mode = work_delete.add_mutually_exclusive_group()
    work_delete_mode.add_argument("--dry-run", action="store_true", help="Preview without modifying files")
    work_delete_mode.add_argument("--apply", action="store_true", help="Apply the verified deletion plan")
    work_delete.add_argument("--json", action="store_true")
    delete_subparsers = work_delete.add_subparsers(dest="delete_action", required=False)
    recover = delete_subparsers.add_parser("recover", help="Inspect or recover a pending deletion")
    recover.add_argument("--catalog", type=Path, default=Path("catalog.sqlite"))
    recover.add_argument("--watchlist", type=Path, default=Path("watchlist.yaml"))
    recover.add_argument("--trash-root", type=Path, default=None)
    recover.add_argument("--management", dest="management_paths", action="append", type=Path, default=[])
    recover.add_argument("--operation-id")
    recover_mode = recover.add_mutually_exclusive_group()
    recover_mode.add_argument("--dry-run", action="store_true", help="Diagnose without changing recovery state")
    recover_mode.add_argument("--apply", action="store_true", help="Apply only a verified rollback/roll-forward")
    recover.add_argument("--json", action="store_true")
    bind = delete_subparsers.add_parser("bind", help="Explicitly seal management store bindings")
    bind.add_argument("--catalog", type=Path, default=Path("catalog.sqlite"))
    bind.add_argument("--management", dest="management_paths", action="append", type=Path, required=True)
    bind.add_argument("--expected-revision")
    bind.add_argument("--json", action="store_true")
    return parser


def _registry(values: dict[str, str] | None = None) -> AdapterRegistry:
    registry = AdapterRegistry()
    from screenshot_crawler.site_adapters.bookwalker import BookWalkerAdapter
    from screenshot_crawler.site_adapters.championcross import ChampioncrossAdapter
    from screenshot_crawler.site_adapters.comicdays import ComicDaysAdapter
    from screenshot_crawler.site_adapters.comicfuz import ComicFuzAdapter
    from screenshot_crawler.site_adapters.ebookjapan import EbookJapanAdapter
    from screenshot_crawler.site_adapters.hanayume import HanayumeAdapter
    from screenshot_crawler.site_adapters.herosweb import HeroswebAdapter
    from screenshot_crawler.site_adapters.jumpplus import JumpPlusAdapter
    from screenshot_crawler.site_adapters.kadocomi import KadocomiAdapter
    from screenshot_crawler.site_adapters.magapoke import MagapokeAdapter
    from screenshot_crawler.site_adapters.mangaone import MangaOneAdapter
    from screenshot_crawler.site_adapters.mangapark import MangaParkAdapter
    from screenshot_crawler.site_adapters.piccoma import PiccomaAdapter
    from screenshot_crawler.site_adapters.yanmaga import YanmagaAdapter
    from screenshot_crawler.site_adapters.younganimal.adapter import YounganimalAdapter
    from screenshot_crawler.site_adapters.zeblack import ZeblackAdapter

    registry.register("bookwalker", BookWalkerAdapter)
    registry.register("championcross", ChampioncrossAdapter)
    registry.register("jumpplus", JumpPlusAdapter)
    registry.register("magapoke", MagapokeAdapter)
    registry.register("mangapark", MangaParkAdapter)
    registry.register("mangaone", MangaOneAdapter)
    registry.register("zeblack", ZeblackAdapter)
    registry.register("comicdays", ComicDaysAdapter)
    registry.register("ebookjapan", EbookJapanAdapter)
    comicfuz_work_url = env_value("COMICFUZ_WORK_URL", values or {})
    registry.register(
        "comicfuz",
        lambda: ComicFuzAdapter(preflight_work_url=comicfuz_work_url),
    )
    registry.register("piccoma", PiccomaAdapter)
    registry.register("hanayume", HanayumeAdapter)
    registry.register("herosweb", HeroswebAdapter)
    registry.register("kadocomi", KadocomiAdapter)
    registry.register("yanmaga", YanmagaAdapter)
    younganimal_work_url = env_value("YOUNGANIMAL_WORK_URL", values or {})
    registry.register(
        "younganimal",
        lambda: YounganimalAdapter(preflight_work_url=younganimal_work_url),
    )
    return registry


def _batch_adapter_registry(values: dict[str, str]) -> AdapterRegistry:
    """Build the Batch registry with only supported site adapters."""

    registry = AdapterRegistry()
    from screenshot_crawler.site_adapters.bookwalker import BookWalkerAdapter
    from screenshot_crawler.site_adapters.championcross import ChampioncrossAdapter
    from screenshot_crawler.site_adapters.comicdays import ComicDaysAdapter
    from screenshot_crawler.site_adapters.comicfuz import ComicFuzAdapter
    from screenshot_crawler.site_adapters.ebookjapan import EbookJapanAdapter
    from screenshot_crawler.site_adapters.hanayume import HanayumeAdapter
    from screenshot_crawler.site_adapters.herosweb import HeroswebAdapter
    from screenshot_crawler.site_adapters.jumpplus import JumpPlusAdapter
    from screenshot_crawler.site_adapters.kadocomi import KadocomiAdapter
    from screenshot_crawler.site_adapters.magapoke import MagapokeAdapter
    from screenshot_crawler.site_adapters.mangaone import MangaOneAdapter
    from screenshot_crawler.site_adapters.mangapark import MangaParkAdapter
    from screenshot_crawler.site_adapters.piccoma import PiccomaAdapter
    from screenshot_crawler.site_adapters.yanmaga import YanmagaAdapter
    from screenshot_crawler.site_adapters.younganimal.adapter import YounganimalAdapter
    from screenshot_crawler.site_adapters.zeblack import ZeblackAdapter

    registry.register(
        "bookwalker",
        lambda: BookWalkerAdapter(
            auto_login_email=env_value("BOOKWALKER_EMAIL", values),
            auto_login_password=env_value("BOOKWALKER_PASSWORD", values),
        ),
    )
    registry.register("championcross", ChampioncrossAdapter)
    registry.register("jumpplus", JumpPlusAdapter)
    registry.register("magapoke", MagapokeAdapter)
    registry.register("mangapark", MangaParkAdapter)
    registry.register("mangaone", MangaOneAdapter)
    registry.register("zeblack", ZeblackAdapter)
    registry.register("comicdays", ComicDaysAdapter)
    registry.register("ebookjapan", EbookJapanAdapter)
    comicfuz_work_url = env_value("COMICFUZ_WORK_URL", values)
    registry.register(
        "comicfuz",
        lambda: ComicFuzAdapter(preflight_work_url=comicfuz_work_url),
    )
    registry.register("piccoma", PiccomaAdapter)
    registry.register("hanayume", HanayumeAdapter)
    registry.register("herosweb", HeroswebAdapter)
    registry.register("kadocomi", KadocomiAdapter)
    registry.register("yanmaga", YanmagaAdapter)
    registry.register("younganimal", YounganimalAdapter)
    return registry


def _discovery_registry() -> DiscoveryAdapterRegistry:
    """Build the Discovery registry separately from viewer adapters."""

    from screenshot_crawler.site_adapters.bookwalker import BookWalkerDiscoveryAdapter
    from screenshot_crawler.site_adapters.championcross import ChampioncrossDiscoveryAdapter
    from screenshot_crawler.site_adapters.comicdays import ComicDaysDiscoveryAdapter
    from screenshot_crawler.site_adapters.comicfuz import ComicFuzDiscoveryAdapter
    from screenshot_crawler.site_adapters.ebookjapan import EbookJapanDiscoveryAdapter
    from screenshot_crawler.site_adapters.hanayume import HanayumeDiscoveryAdapter
    from screenshot_crawler.site_adapters.herosweb import HeroswebDiscoveryAdapter
    from screenshot_crawler.site_adapters.jumpplus import JumpPlusDiscoveryAdapter
    from screenshot_crawler.site_adapters.kadocomi import KadocomiDiscoveryAdapter
    from screenshot_crawler.site_adapters.magapoke import MagapokeDiscoveryAdapter
    from screenshot_crawler.site_adapters.mangaone import MangaOneDiscoveryAdapter
    from screenshot_crawler.site_adapters.mangapark import MangaParkDiscoveryAdapter
    from screenshot_crawler.site_adapters.piccoma import PiccomaDiscoveryAdapter
    from screenshot_crawler.site_adapters.yanmaga import YanmagaDiscoveryAdapter
    from screenshot_crawler.site_adapters.younganimal import YounganimalDiscoveryAdapter
    from screenshot_crawler.site_adapters.zeblack import ZeblackDiscoveryAdapter

    registry = DiscoveryAdapterRegistry()
    registry.register("bookwalker", BookWalkerDiscoveryAdapter)
    registry.register("championcross", ChampioncrossDiscoveryAdapter)
    registry.register("jumpplus", JumpPlusDiscoveryAdapter)
    registry.register("magapoke", MagapokeDiscoveryAdapter)
    registry.register("mangapark", MangaParkDiscoveryAdapter)
    registry.register("mangaone", MangaOneDiscoveryAdapter)
    registry.register("piccoma", PiccomaDiscoveryAdapter)
    registry.register("zeblack", ZeblackDiscoveryAdapter)
    registry.register("kadocomi", KadocomiDiscoveryAdapter)
    registry.register("comicdays", ComicDaysDiscoveryAdapter)
    registry.register("hanayume", HanayumeDiscoveryAdapter)
    registry.register("younganimal", YounganimalDiscoveryAdapter)
    registry.register("herosweb", HeroswebDiscoveryAdapter)
    registry.register("comicfuz", ComicFuzDiscoveryAdapter)
    registry.register("yanmaga", YanmagaDiscoveryAdapter)
    registry.register("ebookjapan", EbookJapanDiscoveryAdapter)
    return registry


def _batch_policy_registry() -> SitePolicyRegistry:
    registry = SitePolicyRegistry()
    registry.register("bookwalker", BookWalkerSitePolicy)
    registry.register("jumpplus", JumpPlusSitePolicy)
    registry.register("magapoke", MagapokeSitePolicy)
    registry.register("mangaone", MangaOneSitePolicy)
    registry.register("zeblack", ZeblackSitePolicy)
    registry.register("comicfuz", ComicFuzSitePolicy)
    registry.register("ebookjapan", EbookJapanSitePolicy)
    from screenshot_crawler.site_policies.championcross import ChampioncrossSitePolicy
    from screenshot_crawler.site_policies.comicdays import ComicDaysSitePolicy
    from screenshot_crawler.site_policies.hanayume import HanayumeSitePolicy
    from screenshot_crawler.site_policies.herosweb import HeroswebSitePolicy
    from screenshot_crawler.site_policies.mangapark import MangaparkSitePolicy
    from screenshot_crawler.site_policies.yanmaga import YanmagaSitePolicy
    from screenshot_crawler.site_policies.younganimal import YounganimalSitePolicy
    registry.register("comicdays", ComicDaysSitePolicy)
    registry.register("championcross", ChampioncrossSitePolicy)
    registry.register("piccoma", PiccomaSitePolicy)
    registry.register("mangapark", MangaparkSitePolicy)
    registry.register("hanayume", HanayumeSitePolicy)
    registry.register("herosweb", HeroswebSitePolicy)
    registry.register("kadocomi", KadocomiSitePolicy)
    registry.register("yanmaga", YanmagaSitePolicy)
    registry.register("younganimal", YounganimalSitePolicy)
    return registry


def _episode_list_site(url: str) -> str:
    """Identify one of the two supported episode-list input URL shapes."""

    from screenshot_crawler.site_adapters.jumpplus import parse_jumpplus_episode_url
    from screenshot_crawler.site_adapters.zeblack import parse_zeblack_chapter_list_url

    if parse_zeblack_chapter_list_url(url) is not None:
        return "zeblack"
    if parse_jumpplus_episode_url(url) is not None:
        return "jumpplus"
    raise EpisodeListError(
        "Unsupported episode-list URL; expected a Zeblack chapter-list URL "
        "or a Jump+ episode URL"
    )


def _episode_list_adapter(site: str) -> Any:
    """Create only the site Discovery adapter supported by episode-list."""

    if site == "zeblack":
        from screenshot_crawler.site_adapters.zeblack import ZeblackDiscoveryAdapter

        return ZeblackDiscoveryAdapter()
    if site == "jumpplus":
        from screenshot_crawler.site_adapters.jumpplus import JumpPlusDiscoveryAdapter

        return JumpPlusDiscoveryAdapter()
    raise EpisodeListError(f"Unsupported episode-list site: {site}")


def _episode_list_target(site: str, url: str) -> WatchlistTarget:
    """Build the non-persistent target consumed by an existing adapter."""

    return WatchlistTarget(
        key="episode-list",
        work_key="episode-list",
        site=site,
        url=url,
        label="episode-list",
        enabled=True,
        discovery_scope=None,
    )


def _filter_episode_records(
    records: list[DiscoveredRecord], contains: list[str]
) -> list[DiscoveredRecord]:
    """Apply the display-only OR substring filter without changing record order."""

    if not contains:
        return records
    filtered: list[DiscoveredRecord] = []
    for record in records:
        searchable = " ".join(
            value
            for value in (record.item.order_key, record.item.order_label)
            if value is not None
        )
        if any(needle in searchable for needle in contains):
            filtered.append(record)
    return filtered


def _format_episode_record(record: DiscoveredRecord) -> str:
    """Format one record as order, visible title, and canonical URL."""

    order_key = record.item.order_key or "-"
    order_label = record.item.order_label or "-"
    return f"{order_key}\t{order_label}\t{record.source.url}"


async def _run_episode_list(args: argparse.Namespace) -> None:
    """List validated site-adapter records without invoking Catalog Discovery."""

    site = _episode_list_site(args.url)
    target = _episode_list_target(site, args.url)
    adapter = _episode_list_adapter(site)
    values = read_env_file(args.env_file) if args.env_file.is_file() else {}
    endpoint = resolve_cdp_endpoint(
        site=site,
        cli_endpoint=args.cdp_endpoint,
        values=values,
    )
    try:
        session = await BrowserSession.connect(endpoint)
    except Exception as exc:
        detail = str(exc).strip() or type(exc).__name__
        raise EpisodeListError(f"Episode listing browser connection failed: {detail}") from exc

    try:
        page = await session.new_page()
        try:
            try:
                records = [
                    record
                    async for record in adapter.iter_records(page, target, "full")
                ]
            except DiscoveryIncompleteError as exc:
                detail = str(exc).strip() or "adapter validation failed"
                raise EpisodeListError(f"Episode listing incomplete: {detail}") from exc
            except Exception as exc:
                detail = str(exc).strip() or type(exc).__name__
                raise EpisodeListError(f"Episode listing failed: {detail}") from exc

            filtered = _filter_episode_records(records, args.contains)
            if not filtered:
                print("No episodes matched the filters.")
            else:
                for record in filtered:
                    print(_format_episode_record(record))
            if args.keep_open:
                print("Browser is open. Press Enter here to disconnect.")
                await asyncio.to_thread(input)
        finally:
            await session.close_page(page)
    finally:
        await session.close()


async def _run_probe(args: argparse.Namespace) -> None:
    if args.cdp_endpoint and (args.auth_state or args.auth_required):
        raise ValueError("--cdp-endpoint cannot be combined with auth state options")

    remote_browser = bool(args.cdp_endpoint)
    if remote_browser:
        playwright, browser = await connect_browser(args.cdp_endpoint)
        try:
            context = default_browser_context(browser)
        except BaseException:
            await close_browser(playwright, browser, close_browser_instance=False)
            raise
    else:
        playwright, browser = await launch_browser(
            headless=not args.headed,
            start_maximized=args.native_window,
        )
        try:
            context = await create_browser_context(
                browser,
                site=args.site,
                auth_state=args.auth_state,
                auth_required=args.auth_required,
                no_viewport=args.native_window and args.headed,
            )
        except BaseException:
            await close_browser(playwright, browser)
            raise
    try:
        page = await context.new_page()
        try:
            await page.goto(args.url, wait_until="commit", timeout=10_000)
        except PlaywrightTimeoutError:
            # A viewer can keep navigation open while it establishes a long-lived
            # connection. Probe the partially loaded page instead of discarding
            # the observations already available in the DOM.
            print("Navigation timed out; collecting the partially loaded page.")
        output_dir = normalize_path(args.output_dir)
        result = await ProbeCollector().collect(page, output_dir)
        print(f"Probe saved to {output_dir}")
        print(f"URL: {result.url}")
        print(f"Title: {result.title}")
        if args.keep_open:
            print("Browser is open. Inspect it manually, then press Enter here to close it.")
            await asyncio.to_thread(input)
    finally:
        await close_browser(
            playwright,
            browser,
            close_browser_instance=not remote_browser,
        )


async def _run_crawl(args: argparse.Namespace) -> None:
    values = read_env_file(args.env_file) if args.env_file.is_file() else {}
    registry = _registry(values)
    adapter = registry.create(args.site)
    output_dir = normalize_path(args.output_dir)
    diagnostics_dir = (
        normalize_path(args.diagnostics_dir)
        if args.diagnostics_dir
        else output_dir / "diagnostics"
    )
    library_dir = normalize_path(args.library_dir)
    runtime_settings = load_runtime_settings(args.crawler_config).for_site(args.site)
    config = RunConfig(
        site=args.site,
        source_url=args.url,
        output_dir=output_dir,
        diagnostics_dir=diagnostics_dir,
        max_pages=args.max_pages,
        max_same_content=args.max_same_content,
        page_turn_delay_ms=runtime_settings.page_turn_delay_ms,
        stop_on_http_403=runtime_settings.stop_on_http_403,
        stop_on_http_429=runtime_settings.stop_on_http_429,
        stop_on_challenge=runtime_settings.stop_on_challenge,
        stop_on_captcha=runtime_settings.stop_on_captcha,
        access_strategy=args.access_strategy,
        output_metadata={
            field_name: value
            for field_name, value in (
                ("title", args.title),
                ("author", args.author),
                ("order", args.order),
                ("genre", args.genre),
            )
            if value is not None
        },
    )

    endpoint = resolve_cdp_endpoint(
        site=args.site,
        cli_endpoint=args.cdp_endpoint,
        values=values,
    )
    session = await BrowserSession.connect(endpoint)
    result = None
    try:
        page = await session.new_page()
        try:
            result = await CrawlerRunner(config).run(page, adapter)
            print(f"Saved {len(result.pages)} pages; stopped at {result.stop_reason}.")
        except BaseException:
            if args.keep_open:
                print("Browser is open. Inspect it manually, then press Enter here to close it.")
                await asyncio.to_thread(input)
            raise
        else:
            if args.keep_open:
                print("Browser is open. Inspect it manually, then press Enter here to close it.")
                await asyncio.to_thread(input)
        finally:
            await session.close_page(page)
    finally:
        await session.close()

    # Packaging is filesystem-only. Do it after the Page and Playwright/CDP
    # connection are closed so late browser events cannot race transport
    # teardown and emit asyncio "socket.send() raised exception" warnings.
    if result is not None and result.stop_state in {PageState.END, PageState.NEXT_CONTENT}:
        package = package_crawl_output(
            output_dir,
            adapter.get_output_metadata(),
            library_dir=library_dir,
            explicit_metadata=config.output_metadata,
        )
        print(f"Archive saved to {package.archive_path}")
        print(f"Completion status saved to {package.status_path}")


async def _discover_target(
    *,
    target: WatchlistTarget,
    mode: str,
    catalog: CatalogService,
    registry: DiscoveryAdapterRegistry,
    values: dict[str, str],
    cli_endpoint: str | None,
    keep_open: bool = False,
    pacer: DiscoveryPacer | None = None,
    watchlist: WatchlistService | None = None,
) -> DiscoveryResult:
    """Run one target with a caller-owned, target-scoped browser session."""

    watchlist = watchlist or WatchlistService(catalog.path.parent / "watchlist.yaml")
    with catalog_work_lock(catalog.path):
        document = watchlist.read_document(require_file=True)
        if document.is_archived(target.work_key):
            raise WatchlistError(f"Archived Work: {target.work_key}")
        if target not in document.targets:
            raise WatchlistError(f"Watchlist key changed before execution: {target.key}")
        return await _discover_target_locked(
            target=target, mode=mode, catalog=catalog, registry=registry,
            values=values, cli_endpoint=cli_endpoint, keep_open=keep_open,
            pacer=pacer, watchlist=watchlist,
        )


async def _discover_target_locked(
    *, target: WatchlistTarget, mode: str, catalog: CatalogService,
    registry: DiscoveryAdapterRegistry, values: dict[str, str], cli_endpoint: str | None,
    keep_open: bool, pacer: DiscoveryPacer | None, watchlist: WatchlistService,
) -> DiscoveryResult:
    if mode == "incremental" and not target.enabled:
        return DiscoveryResult(
            mode=mode,  # type: ignore[arg-type]
            target_key=target.key,
            observed_count=0,
            new_count=0,
            known_count=0,
            complete=None,
            stopped_reason="disabled",
            warnings=(),
        )
    adapter = registry.create(target.site)
    capability_error = discovery_capability_error(adapter, target, mode)
    if capability_error is not None:
        if (
            mode == "incremental"
            and getattr(adapter, "supports_incremental_discovery", True) is not True
        ):
            raise DiscoveryIncompleteError(capability_error)
        return blocked_discovery_result(target, mode, capability_error)

    endpoint = resolve_cdp_endpoint(
        site=target.site,
        cli_endpoint=cli_endpoint,
        values=values,
    )
    if pacer is not None:
        await pacer.before_target(target.site)
    session = await BrowserSession.connect(endpoint)
    try:
        page = await session.new_page()
        try:
            result = await DiscoveryService(catalog, registry, watchlist=watchlist).discover(
                page, target, mode,
            )
            if keep_open:
                print("Browser is open. Press Enter here to disconnect.")
                await asyncio.to_thread(input)
            return result
        finally:
            await session.close_page(page)
    finally:
        await session.close()


def _print_discovery_result(
    result: DiscoveryResult,
    *,
    all_targets: bool = False,
    status: str = "OK",
    error: str | None = None,
) -> None:
    error = error or result.error
    if all_targets:
        print(f"  observed: {result.observed_count}")
        print(f"  new: {result.new_count}")
        print(f"  known: {result.known_count}")
        print(f"  complete: {result.complete}")
        print(f"  stopped_reason: {result.stopped_reason}")
        for warning in result.warnings:
            print(f"  warning: {warning}")
        print(f"  status: {status}")
        if error is not None:
            print(f"  error: {error}")
        return

    print("Discovery incomplete:" if result.stopped_reason == "incomplete" else "Discovery completed:")
    print(f"  target: {result.target_key}")
    print(f"  mode: {result.mode}")
    print(f"  observed: {result.observed_count}")
    print(f"  new: {result.new_count}")
    print(f"  known: {result.known_count}")
    print(f"  complete: {result.complete}")
    print(f"  stopped_reason: {result.stopped_reason}")
    if error is not None:
        print(f"  error: {error}")
    for warning in result.warnings:
        print(f"Warning: {warning}")


async def _run_discover(args: argparse.Namespace) -> None:
    watchlist = WatchlistService(args.watchlist)
    document = watchlist.read_document(require_file=True)
    is_multi_target = args.all or args.site is not None
    if args.all:
        targets = [target for target in document.targets if args.mode == "full" or target.enabled is True]
        if not targets:
            print("No watchlist targets." if args.mode == "full" else "No enabled watchlist targets.")
            return
    elif args.site is not None:
        targets = [
            target
            for target in document.targets
            if (args.mode == "full" or target.enabled is True) and target.site == args.site
        ]
        if not targets:
            prefix = "No watchlist targets" if args.mode == "full" else "No enabled watchlist targets"
            print(f"{prefix} for site '{args.site}'.")
            return
    else:
        targets = [target for target in document.targets if target.key == args.key]
        if not targets:
            raise WatchlistError(f"Unknown Watchlist key: {args.key}")
    for target in tuple(targets):
        if document.is_archived(target.work_key):
            if not is_multi_target:
                raise WatchlistError(f"Archived Work: {target.work_key}")
            print(f"Archived Work skipped: {target.work_key} ({target.key})")
            targets.remove(target)
    if not targets:
        return

    if args.mode == "full" and is_multi_target:
        print("Full Discovery: " + ", ".join(sorted({target.site for target in targets})))
        print(f"  works: {len({target.work_key for target in targets})}; keys: {len(targets)}")
        print(f"  Includes Incremental OFF keys: {sum(not target.enabled for target in targets)}")
        if not getattr(args, "yes", False):
            if not sys.stdin.isatty():
                raise WatchlistError("Site/all Full Discovery requires confirmation; use --yes for unattended use")
            try:
                answer = await asyncio.to_thread(input, "Run Full Discovery? [y/N] ")
            except EOFError:
                answer = ""
            if answer.strip().lower() not in {"y", "yes"}:
                print("Full Discovery cancelled.")
                return

    values = read_env_file(args.env_file) if args.env_file.is_file() else {}
    pacer = DiscoveryPacer(load_runtime_settings(args.crawler_config))
    catalog = CatalogService(args.catalog)
    registry = _discovery_registry()

    if not is_multi_target:
        result = await _discover_target(
            target=targets[0],
            mode=args.mode,
            catalog=catalog,
            registry=registry,
            values=values,
            cli_endpoint=args.cdp_endpoint,
            keep_open=args.keep_open,
            pacer=pacer,
            watchlist=watchlist,
        )
        _print_discovery_result(result)
        return

    failures: list[tuple[str, str]] = []
    succeeded = 0
    total = len(targets)
    for index, target in enumerate(targets, start=1):
        print(f"[{index}/{total}] {target.key} ({target.site})")
        try:
            result = await _discover_target(
                target=target,
                mode=args.mode,
                catalog=catalog,
                registry=registry,
                values=values,
                cli_endpoint=args.cdp_endpoint,
                pacer=pacer,
                watchlist=watchlist,
            )
        except Exception as exc:  # noqa: BLE001 - one target must not stop the batch
            error = str(exc) or type(exc).__name__
            failures.append((target.key, error))
            print("  status: FAILED")
            print(f"  error: {error}")
            continue

        if result.stopped_reason == "incomplete":
            error = result.error or "Discovery incomplete"
            failures.append((target.key, error))
            _print_discovery_result(
                result,
                all_targets=True,
                status="FAILED",
                error=error,
            )
            continue

        succeeded += 1
        _print_discovery_result(result, all_targets=True)

    print("Discovery summary:")
    print(f"  mode: {args.mode}")
    if args.site is not None:
        print(f"  site: {args.site}")
    print(f"  targets: {total}")
    print(f"  succeeded: {succeeded}")
    print(f"  failed: {len(failures)}")
    if failures:
        print("Failed targets:")
        for target_key, error in failures:
            print(f"  {target_key}: {error}")
        raise DiscoveryAllError(failures, total)


async def _run_login(args: argparse.Namespace) -> None:
    """Connect to the existing CDP browser and perform site login."""

    values = read_env_file(args.env_file)
    endpoint = resolve_cdp_endpoint(
        site=args.site,
        cli_endpoint=args.cdp_endpoint,
        values=values,
    )
    email = require_site_env_value(args.site, "EMAIL", values)
    password = require_site_env_value(args.site, "PASSWORD", values)
    home_url = require_site_env_value(args.site, "URL", values)

    adapter = _registry().create(args.site)
    login = getattr(adapter, "login", None)
    if login is None:
        raise ValueError(f"Site adapter '{args.site}' does not provide a login flow")

    session = await BrowserSession.connect(endpoint)
    page = None
    try:
        page = await session.new_page()
        await login(page, email=email, password=password, home_url=home_url)
        print(f"Login submitted for site '{args.site}'. Credentials were not printed.")
        if args.keep_open:
            print("Browser is open. Press Enter here to disconnect.")
            await asyncio.to_thread(input)
    finally:
        if page is not None:
            await session.close_page(page)
        await session.close()


def _watchlist_gate_context(catalog: Path):
    # Always serialize Watchlist mutation with the Catalog identity lock,
    # including Catalog-less/watchlist-only work. The lock is an identity
    # reservation and does not create a Catalog database.
    return work_deletion_admission_lock(catalog)


def _run_watch(args: argparse.Namespace) -> None:
    if args.watch_action == "scope-sync":
        if args.site is not None:
            service = ScopeSiteSyncService(
                WatchlistService(args.watchlist), CatalogService(args.catalog)
            )
            preview = service.preview_site(args.site)
            if args.apply:
                result = service.apply_site(preview)
                if args.json:
                    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
                else:
                    print(f"Site: {result.site}")
                    print(f"Complete: {'yes' if result.complete else 'no'}")
                    print(f"Works selected: {len(result.selected_work_keys)}")
                    print(f"Works applied: {len(result.applied_work_keys)}")
                    if result.not_applied_work_keys:
                        print(
                            "Works not applied: "
                            + ", ".join(result.not_applied_work_keys)
                        )
                    if result.failed_work_key is not None:
                        print(f"Failed work: {result.failed_work_key}")
                    if result.error is not None:
                        print(f"ERROR: {result.error}", file=sys.stderr)
                if not result.complete:
                    raise ScopeReconciliationError(
                        result.error or "Site scope sync did not complete"
                    )
                return

            if args.json:
                print(json.dumps(preview.to_dict(), ensure_ascii=False, indent=2))
            else:
                print(f"Site: {preview.site}")
                print(f"Ready: {'yes' if preview.ready else 'no'}")
                print(f"Targets: {len(preview.target_keys)}")
                print(f"Works: {len(preview.work_keys)}")
                for work in preview.works:
                    print(
                        f"  Work {work.work_key}: "
                        f"{'ready' if work.ready else 'blocked'}, "
                        f"{len(work.changes)} source changes"
                    )
                    for blocker in work.blockers:
                        print(f"    BLOCKED: {blocker}", file=sys.stderr)
                for blocker in preview.blockers:
                    if not any(blocker.startswith(f"{work.work_key}:") for work in preview.works):
                        print(f"BLOCKED: {blocker}", file=sys.stderr)
            if not preview.ready:
                raise ScopeReconciliationError(
                    "; ".join(preview.blockers) or "Site scope preview is blocked"
                )
            return

        reconciler = ScopeReconciler(
            WatchlistService(args.watchlist), CatalogService(args.catalog)
        )
        preview = reconciler.preview(args.work_key)
        if args.json:
            if args.apply and preview.ready:
                reconciler.apply(preview)
                payload = preview.to_dict()
                payload["applied"] = True
                print(json.dumps(payload, ensure_ascii=False, indent=2))
                return
            print(json.dumps(preview.to_dict(), ensure_ascii=False, indent=2))
        else:
            print(f"Work: {preview.work_key}")
            print(f"Ready: {'yes' if preview.ready else 'no'}")
            print(f"Sources changing: {len(preview.changes)}")
            summary = preview.to_dict()
            print(
                "Sources: "
                f"selected={summary['selected_count']} "
                f"enabled={summary['enabled_count']} "
                f"excluded={summary['excluded_count']} "
                f"unresolved={summary['unresolved_count']}"
            )
            if preview.legacy_bootstrap:
                print("Mode: legacy unbounded bootstrap (all existing Sources assigned)")
            for change in preview.changes:
                state = "included" if change.after else "excluded"
                print(
                    f"  Source {change.source_id} {change.site}/{change.discovery_key}/"
                    f"{change.external_id}: {'included' if change.before else 'excluded'}"
                    f" -> {state} ({change.reason})"
                )
            for blocker in preview.blockers:
                print(f"BLOCKED: {blocker}", file=sys.stderr)
        if args.apply:
            reconciler.apply(preview)
            if not args.json:
                print(f"Applied acquisition scope for work '{args.work_key}'.")
        elif not preview.ready:
            raise ScopeReconciliationError("Scope preview is blocked")
        return
    service = WatchlistService(args.watchlist)
    if args.watch_action == "list":
        targets = service.list_targets()
        if not targets:
            print("No watchlist targets.")
            return
        for target in targets:
            enabled = "enabled" if target.enabled else "disabled"
            print(
                f"{target.key}\t{target.work_key}\t{target.site}\t{enabled}\t"
                f"{target.url}\t{target.label}\t"
                f"{'' if target.archive_order is None else target.archive_order}"
            )
    elif args.watch_action == "add":
        with _watchlist_gate_context(args.catalog):
            assert_work_deletion_gate_clear(args.catalog)
            target = service.add(
                key=args.key,
                work_key=args.work_key,
                site=args.site,
                url=args.url,
                label=args.label,
                archive_order=args.archive_order,
            )
        print(f"Added watchlist target '{target.key}'.")
    elif args.watch_action == "remove":
        with _watchlist_gate_context(args.catalog):
            assert_work_deletion_gate_clear(args.catalog)
            removed = service.remove(args.key)
        print(f"Removed watchlist target '{removed.key}'.")
    elif args.watch_action == "enable":
        with _watchlist_gate_context(args.catalog):
            assert_work_deletion_gate_clear(args.catalog)
            service.enable(args.key)
        print(f"Enabled watchlist target '{args.key}'.")
    elif args.watch_action == "disable":
        with _watchlist_gate_context(args.catalog):
            assert_work_deletion_gate_clear(args.catalog)
            service.disable(args.key)
        print(f"Disabled watchlist target '{args.key}'.")


def _run_catalog(args: argparse.Namespace) -> None:
    if args.catalog_action == "export":
        result = export_catalog_csv(args.catalog, args.output_dir)
        print("Catalog export completed:")
        for table in ("works", "items", "sources", "source_targets", "crawl_runs", "artifacts"):
            print(f"  {table}: {getattr(result, table)}")
        print(f"  output: {result.output_dir}")
    elif args.catalog_action == "backup":
        output = args.output or default_backup_path(args.catalog)
        result = backup_catalog(args.catalog, output)
        print("Catalog backup completed:")
        print(f"  source: {result.source_path}")
        print(f"  schema_version: {result.schema_version}")
        print(f"  backup: {result.backup_path}")
        print(f"  bytes: {result.byte_size}")
    elif args.catalog_action == "migrate":
        result = migrate_catalog(args.catalog, backup_dir=args.backup_dir)
        status = "migrated" if result.migrated else "already current"
        print("Catalog migration:")
        print(f"  current_version: {result.from_version}")
        print(f"  target_version: {result.to_version}")
        print(f"  status: {status}")
        if result.backup_path is not None:
            print(f"  backup: {result.backup_path}")
    elif args.catalog_action == "item-status":
        service = CatalogService(args.catalog)
        if args.status is not None:
            item = service.set_item_status(args.item_id, args.status)
        else:
            item = service.get_item(args.item_id)
        print(
            f"item={item.id} status={item.status} completed_at={item.completed_at}"
        )
    elif args.catalog_action == "item-note":
        service = CatalogService(args.catalog)
        if args.clear:
            item = service.clear_item_note(args.item_id)
        elif args.note is not None:
            item = service.set_item_note(args.item_id, args.note)
        else:
            item = service.get_item(args.item_id)
        print(f"item={item.id} note={item.note}")
    elif args.catalog_action == "source-identity":
        if args.site != "hanayume":
            raise CatalogError("catalog source-identity currently supports --site hanayume only")
        old_parts = args.old_external_id.split(":", 1)
        new_parts = args.new_external_id.split(":", 1)
        parsed_url = parse_hanayume_episode_url(args.new_url)
        if (
            len(old_parts) != 2 or len(new_parts) != 2
            or old_parts[0] != new_parts[0]
            or re.fullmatch(r"[0-9a-f]{13}", old_parts[0]) is None
            or re.fullmatch(r"[0-9a-f]{13}", old_parts[1]) is None
            or re.fullmatch(r"[0-9a-f]{13}", new_parts[1]) is None
            or parsed_url is None or parsed_url.episode_id != new_parts[1]
        ):
            raise CatalogError(
                "Hanayume identity changes require work-prefixed IDs and a matching canonical episode URL"
            )
        service = SourceIdentityMaintenance(args.catalog)
        plan = service.plan(
            site=args.site,
            work_key=args.work_key,
            old_external_id=args.old_external_id,
            new_external_id=args.new_external_id,
            new_locator=args.new_url,
            reason=args.reason,
            body_revision_possible=args.body_revision_possible,
        )
        if args.apply:
            if not args.plan_token:
                raise CatalogError("--plan-token from a prior --dry-run is required with --apply")
            service.apply(plan, expected_token=args.plan_token)
        payload = plan.to_dict()
        payload["applied"] = bool(args.apply)
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            action = "Applied" if args.apply else "Dry-run plan"
            print(f"{action}: {plan.site}/{plan.old_external_id} -> {plan.new_external_id}")
            print(f"  work: {plan.work_key}")
            print(f"  retained_source: {plan.old_source_id}")
            print(f"  donor_source: {plan.donor_source_id or '-'}")
            print(f"  donor_pristine: {'yes' if plan.donor_pristine else 'no'}")
            print(f"  body_revision_possible: {'yes' if plan.body_revision_possible else 'no'}")
            print(f"  plan_token: {plan.token}")


def _run_work(args: argparse.Namespace) -> None:
    if args.work_action == "frontmatter":
        from screenshot_crawler.maintenance.volume_builder.frontmatter_cli import run_frontmatter

        run_frontmatter(args)
        return
    service = WorkDeletionPreviewService()
    if args.work_action != "delete":
        raise WorkDeletionApplyError(f"unsupported work action: {args.work_action}")
    if args.delete_action is None:
        if not (args.work_key or args.key):
            raise WorkDeletionApplyError("work delete requires --work-key, --key or a recovery/bind action")
        catalog = Path(args.catalog).resolve(strict=False)
        watchlist = Path(args.watchlist).resolve(strict=False)
        library_root = Path(args.library_root).resolve(strict=False)
        status_root = Path(args.status_root).resolve(strict=False)
        trash_root = Path(args.trash_root).resolve(strict=False)
        management = tuple(Path(path).resolve(strict=False) for path in args.management_paths)
        plan = service.preview(
            args.work_key,
            target_key=args.key,
            reimport_backup_root=args.reimport_backup_root,
            catalog_path=catalog,
            watchlist_path=watchlist,
            management_paths=management,
            library_root=library_root,
            history_root=Path(args.history_root).resolve(strict=False) if args.history_root is not None else None,
            status_root=status_root,
            trash_root=trash_root,
        )
        counts = {
            "items": len(plan.item_ids),
            "sources": len(plan.source_ids),
            "source_targets": len(plan.source_target_ids),
            "crawl_runs": len(plan.crawl_run_ids),
            "artifacts": len(plan.artifact_ids),
            "zip_count": plan.zip_count,
            "byte_size": plan.byte_size,
        }
        payload = plan.as_dict()
        payload.update({
            "status": "DRY_RUN" if plan.ready else "BLOCKED",
            "counts": counts,
            "operation_id": None,
            "manifest_path": None,
            "applied": False,
        })
        if args.apply:
            if not plan.ready:
                payload["status"] = "BLOCKED"
                if args.json:
                    print(json.dumps(payload, ensure_ascii=False, indent=2))
                raise WorkDeletionApplyError(
                    f"work deletion is blocked: {', '.join(plan.blockers) or 'not found'}"
                )
            try:
                applied = service.apply(plan)
            except WorkDeletionApplyError as exc:
                payload.update({
                    "status": "RECOVERY_REQUIRED" if exc.recovery_required else "BLOCKED",
                    "details": [str(exc)],
                    "applied": False,
                })
                if exc.manifest_path is not None:
                    payload["operation_id"] = exc.manifest_path.parent.name
                    payload["manifest_path"] = str(exc.manifest_path)
                payload.update(exc.diagnostics)
                if args.json:
                    print(json.dumps(payload, ensure_ascii=False, indent=2))
                raise
            payload.update({
                "status": applied.status,
                "operation_id": applied.operation_id,
                "manifest_path": applied.manifest_path,
                "plan_token": applied.plan_token,
                "applied": True,
            })
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            key_field = f"key={plan.target_key} " if plan.target_key is not None else ""
            print(
                f"{payload['status']}: work={plan.work_key} work_id={plan.work_id} {key_field}"
                f"items={counts['items']} runs={counts['crawl_runs']} zips={counts['zip_count']} "
                f"bytes={counts['byte_size']}"
            )
            if plan.blockers:
                print("  blockers: " + "; ".join(plan.blockers))
            if plan.warnings:
                print("  warnings: " + "; ".join(plan.warnings))
        if not plan.ready:
            raise SystemExit(2)
        return
    if args.delete_action == "bind":
        result: object = service.bind_management_stores(
            args.catalog, args.management_paths, expected_revision=args.expected_revision,
        )
    elif args.delete_action == "recover":
        trash_root = args.trash_root or Path("output/trash/work-deletion")
        result = service.recover(
            args.catalog, args.watchlist, trash_root,
            management_paths=args.management_paths,
            operation_id=args.operation_id,
            dry_run=not args.apply,
        )
        if args.apply and result.status == "RECOVERY_REQUIRED":
            raise WorkDeletionApplyError(
                f"recovery is not safe: {', '.join(result.details) or 'manual inspection required'}"
            )
    else:
        raise WorkDeletionApplyError(f"unsupported deletion action: {args.delete_action}")
    if isinstance(result, dict):
        payload = result
    else:
        payload = {
            "operation_id": result.operation_id,
            "status": result.status,
            "manifest_path": result.manifest_path,
            "details": list(result.details),
        }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload)


def _print_batch_plan(
    plan: BatchPlan,
    *,
    site: str,
    defer_quota: bool = False,
    warning_seen: set[str] | None = None,
) -> None:
    """Print the stable, human-readable plan summary."""

    immediate_candidates, deferred_candidates, deferred_resource = (
        _partition_deferred_candidates(plan.candidates, defer_quota=defer_quota)
    )
    print("Batch plan:")
    print(f"  site: {site}")
    print(f"  eligible: {len(plan.candidates)}")
    direct_count = len(immediate_candidates) if defer_quota else plan.direct_count
    print(f"  direct: {direct_count}")
    if defer_quota:
        deferred_summary = f"  deferred: {len(deferred_candidates)}"
        if deferred_resource is not None:
            deferred_summary += f" resource={deferred_resource}"
        print(deferred_summary)
    else:
        print(f"  quota: {plan.quota_count}")
    if plan.quota_remaining is not None:
        print(f"  quota_available: {plan.quota_available}")
        print(f"  quota_remaining: {plan.quota_remaining} (after in-memory reservations)")
    print(f"  skipped: {len(plan.skipped)}")
    visible_candidates = immediate_candidates if defer_quota else plan.candidates
    if visible_candidates:
        print("Candidates:")
        for candidate in visible_candidates:
            _print_batch_candidate(candidate)
    if defer_quota and deferred_candidates:
        print("Deferred access-resource pool:")
        print(f"  resource: {deferred_resource}")
        print(f"  candidates: {len(deferred_candidates)}")
        print("  availability: checked during batch run")
    if plan.skipped:
        print("Skipped:")
        for reason, count in sorted(Counter(item.reason for item in plan.skipped).items()):
            print(f"  {reason}: {count}")
    _print_batch_warnings(plan, warning_seen=warning_seen)


def _print_batch_warnings(
    plan: object, *, warning_seen: set[str] | None = None
) -> None:
    """Show historical archive diagnostics without turning them into blockers."""

    seen = warning_seen if warning_seen is not None else set()
    messages = [
        message
        for message in getattr(plan, "warnings", ())
        if isinstance(message, str) and message not in seen
    ]
    if not messages:
        return
    seen.update(messages)
    print("Archive maintenance warnings:")
    for message in messages:
        print(f"  - {message}")


def _print_batch_candidate(candidate: BatchCandidate) -> None:
    order = candidate.metadata.get("order", "-")
    print(
        f"  item={candidate.item_id} source={candidate.source_id} "
        f"{order} {candidate.access_mode} -> "
        f"{candidate.access_strategy} {candidate.locator}"
    )


def _selected_keys(args: argparse.Namespace) -> tuple[str, ...] | None:
    """Return the explicit selector while preserving legacy ``None`` semantics."""

    values = getattr(args, "selected_keys", None)
    return None if values is None else tuple(values)


def _require_selected_scope_sync(
    catalog: CatalogService,
    watchlist: WatchlistService,
    *,
    site: str,
    selected_keys: tuple[str, ...] | None,
) -> None:
    """Validate selected key/site identities before opening a browser session."""

    if selected_keys is None:
        return
    targets = {target.key: target for target in watchlist.list_targets()}
    missing = [key for key in selected_keys if key not in targets]
    if missing:
        raise BatchPlanningError(
            "Unknown Watchlist key(s): " + ", ".join(sorted(missing))
        )
    wrong_site = [key for key in selected_keys if targets[key].site != site]
    if wrong_site:
        raise BatchPlanningError(
            f"Selected Watchlist key(s) do not belong to site {site!r}: "
            + ", ".join(sorted(wrong_site))
        )
    works, items, sources, _ = catalog.read_works_items_sources_and_targets()
    work_keys = {work.id: work.work_key for work in works}
    item_works = {item.id: work_keys.get(item.work_id) for item in items}
    selected = set(selected_keys)
    for source in sources:
        if source.discovery_key in selected:
            target = targets[source.discovery_key]
            if source.site != target.site or item_works.get(source.item_id) != target.work_key:
                raise BatchPlanningError(
                    f"Source {source.id} Work/site identity does not match Watchlist key {target.key!r}"
                )
    # Scope-sync is optional maintenance, not a selected-execution gate.
    # Planner/Executor validate actual identity and use saved acquisition flags.


def _planner_plan(
    planner: BatchPlanner,
    args: argparse.Namespace,
    **kwargs: object,
) -> BatchPlan:
    """Call the planner while keeping legacy test/integration doubles valid."""

    selected_keys = _selected_keys(args)
    if selected_keys is not None:
        kwargs["selected_keys"] = selected_keys
    failed_item_ids = getattr(args, "failed_item_ids", None)
    if failed_item_ids and kwargs.get("output_mode") != "grant_only":
        kwargs["excluded_item_ids"] = failed_item_ids
    return planner.plan(site=args.site, **kwargs)


def _run_batch_plan(args: argparse.Namespace) -> None:
    policies = _batch_policy_registry()
    planner = BatchPlanner(
        CatalogService(args.catalog),
        policies,
        watchlist=WatchlistService(args.watchlist),
        library_dir=args.library_dir,
    )
    plan = _planner_plan(planner, args)
    policy = policies.create(args.site)
    warning_seen: set[str] = set()
    _print_batch_plan(
        plan,
        site=args.site,
        defer_quota=_policy_defers_quota_access(policy),
        warning_seen=warning_seen,
    )
    for resource in _additional_access_resource_passes(policy):
        resource_plan = _planner_plan(planner, args, quota_resource=resource)
        print(f"Potential resource pass ({resource}):")
        print(f"  candidates: {len(resource_plan.candidates)}")
        print("  availability: checked during batch run")
        _print_batch_warnings(resource_plan, warning_seen=warning_seen)


def _additional_access_resource_passes(policy: object) -> tuple[str, ...]:
    """Resolve policy-ordered passes without interpreting resource names."""

    additional = getattr(policy, "additional_access_resource_passes", None)
    if callable(additional):
        return tuple(additional())
    ordered = getattr(policy, "ordered_access_resource_passes", None)
    if callable(ordered):
        values = tuple(ordered())
        return values[1:]
    legacy = getattr(policy, "additional_quota_resources", None)
    if callable(legacy):
        return tuple(legacy())
    return ()


def _policy_defers_quota_access(policy: object) -> bool:
    """Read the optional site-owned direct -> grant -> replan contract."""

    method = getattr(policy, "defer_quota_access_to_grant_phase", None)
    return bool(method()) if callable(method) else False


def _single_deferred_quota_resource(
    candidates: list[BatchCandidate],
) -> str | None:
    """Return the one resource owned by a deferred quota phase.

    Deferred candidates are already policy-selected.  The generic CLI may carry
    their resource through the resolver contract, but it must not infer a site
    resource name or silently discard an incomplete/mixed plan.
    """

    if not candidates:
        return None
    resources = {candidate.quota_resource for candidate in candidates}
    if None in resources or len(resources) != 1:
        raise BatchPlanningError(
            "Deferred quota candidates must share exactly one access resource"
        )
    resource = next(iter(resources))
    if not isinstance(resource, str) or not resource:
        raise BatchPlanningError(
            "Deferred quota candidates must provide a non-empty access resource"
        )
    return resource


def _partition_deferred_candidates(
    candidates: list[BatchCandidate],
    *,
    defer_quota: bool,
) -> tuple[list[BatchCandidate], list[BatchCandidate], str | None]:
    """Partition a plan without changing the planner-owned candidate pool."""

    if not defer_quota:
        return list(candidates), [], None
    immediate = [candidate for candidate in candidates if not candidate.consumes_quota]
    deferred = [candidate for candidate in candidates if candidate.consumes_quota]
    return immediate, deferred, _single_deferred_quota_resource(deferred)


async def _resolve_access_resource_candidates(
    session: BrowserSession,
    executor: BatchExecutor,
    candidates: list[BatchCandidate],
    *,
    resource: str,
    delay_before_first_ms: int | None = None,
    metrics: BatchMetricsWriter | None = None,
    grant_report: GrantOnlyReport | None = None,
    selected_keys: frozenset[str] | None = None,
    grant_only: bool = True,
    execution_args: argparse.Namespace | None = None,
) -> list[BatchCandidate]:
    """Resolve site-native candidates without counting the snapshot as an attempt."""

    candidates = _filter_local_grant_candidates(
        executor, candidates, metrics=metrics, grant_only=grant_only
    )
    if not candidates:
        return []
    if delay_before_first_ms is not None:
        await asyncio.sleep(delay_before_first_ms / 1000)
    page = await session.new_page()
    site = str(getattr(candidates[0], "site", "unknown"))
    print(
        f"Batch access-resource resolver: site={site} resource={resource} "
        f"snapshot start candidates={len(candidates)}"
    )
    try:
        resolver = getattr(executor, "resolve_access_resource_candidates", None)
        if not callable(resolver):
            raise BatchPlanningError(
                "Selected site does not provide the access-resource resolver contract"
            )
        resolution = await resolver(page, candidates, resource)
        print(
            f"Batch access-resource resolver: site={site} resource={resource} "
            f"snapshot complete selected={len(resolution.selected_source_ids)}"
        )
    except BaseException as exc:
        print(
            f"Batch access-resource resolver: site={site} resource={resource} "
            f"failed: {exc}",
            file=sys.stderr,
        )
        raise
    finally:
        await _best_effort_cleanup(session.close_page(page))

    selected = _apply_access_resolution(
        candidates,
        resolution,
        metrics=metrics,
        grant_report=grant_report,
        selected_keys=selected_keys,
        execution_args=execution_args,
    )
    if getattr(resolution, "stop_resource_pass", False):
        if selected:
            raise BatchPlanningError("Exhausted resource resolution selected candidates")
        reasons = [reason for _source_id, reason in resolution.skipped_source_reasons]
        refresh = getattr(executor, "quota_discovery_refresh", None)
        if refresh is not None:
            refresh.stop_resource(site, resource)
        raise AccessResourceUnavailableError(
            reasons[0] if reasons else "access_resource_exhausted", stop_resource_pass=True,
        )
    return selected


def _apply_access_resolution(
    candidates: list[BatchCandidate], resolution: object, *,
    metrics: BatchMetricsWriter | None,
    grant_report: GrantOnlyReport | None = None,
    selected_keys: frozenset[str] | None = None,
    execution_args: argparse.Namespace | None = None,
) -> list[BatchCandidate]:
    if metrics is not None or execution_args is not None:
        by_source = {candidate.source_id: candidate for candidate in candidates}
        for source_id, reason in resolution.skipped_source_reasons:
            candidate = by_source.get(source_id)
            if candidate is not None:
                if metrics is not None:
                    metrics.record_local_skip(candidate, reason=reason)
                if execution_args is not None:
                    _execution_event(
                        execution_args, "candidate_finished", key=candidate.discovery_key,
                        item_id=candidate.item_id, source_id=candidate.source_id,
                        resource=candidate.quota_resource, result="skipped",
                        reason=reason, resource_consumed=False,
                    )
    selected_ids = set(resolution.selected_source_ids)
    if not selected_ids.issubset(
        {candidate.source_id for candidate in candidates}
    ):
        raise BatchPlanningError("Deferred grant-only resolver selected a source outside its work")
    if selected_keys is not None:
        allowed_ids = {
            candidate.source_id
            for candidate in candidates
            if candidate.discovery_key in selected_keys
        }
        if not selected_ids.issubset(allowed_ids):
            raise BatchPlanningError(
                "Deferred grant-only resolver selected a source outside the selected keys"
            )
    if grant_report is not None and not selected_ids:
        reasons = dict.fromkeys(reason for _source_id, reason in resolution.skipped_source_reasons)
        grant_report.record(
            candidates[0], status="NG",
            reason=" / ".join(reasons) or "no_live_target",
            resource_consumed=False,
            selected=False,
        )
    return [candidate for candidate in candidates if candidate.source_id in selected_ids]


def _local_resource_skip_detail(
    executor: BatchExecutor, candidate: BatchCandidate, reason: str,
) -> str:
    retry = getattr(executor, "grant_only_retry_at", None)
    retry_at = retry(candidate) if callable(retry) else None
    if retry_at is None:
        return reason
    return f"{reason}／次回確認可能: {retry_at:%Y-%m-%d %H:%M %Z}"


def _record_local_grant_skip(
    executor: BatchExecutor, candidate: BatchCandidate, reason: str,
    report: GrantOnlyReport | None = None,
) -> str:
    detail = _local_resource_skip_detail(executor, candidate, reason)
    if report is not None:
        report.record(
            candidate, status="SKIP", reason=detail, resource_consumed=False, selected=False
        )
    else:
        print(f"  SKIP  {candidate.metadata.get('title', candidate.item_id)}  {detail}")
    return detail


def _filter_local_grant_candidates(
    executor: BatchExecutor, candidates: list[BatchCandidate], *,
    metrics: BatchMetricsWriter | None,
    grant_only: bool = True,
) -> list[BatchCandidate]:
    check = getattr(
        executor, "grant_only_skip_reason" if grant_only else "resource_state_skip_reason", None
    )
    if not callable(check):
        return candidates
    eligible = []
    displayed = set()
    for candidate in candidates:
        reason = check(candidate)
        if reason is None:
            eligible.append(candidate)
        else:
            if metrics is not None:
                metrics.record_local_skip(candidate, reason=reason)
            work = getattr(candidate, "work_id", candidate.item_id)
            if work not in displayed:
                _record_local_grant_skip(executor, candidate, reason)
                displayed.add(work)
    return eligible


def _resource_consumption_failure_note(candidate: BatchCandidate, error: BaseException) -> str | None:
    """Describe observed resource consumption after a consuming candidate fails."""

    if getattr(candidate, "quota_commit_mode", None) != "after_observed_consumption":
        return None
    if getattr(error, "resource_consumed", None) is True:
        return "  リソース消費確認済み（後続処理に失敗）"
    return "  リソース消費未確認（自動再試行なし）"


async def _execute_deferred_grants(
    args: argparse.Namespace,
    session: BrowserSession,
    executor: BatchExecutor,
    candidates: list[BatchCandidate],
    *,
    resource: str,
    inter_candidate_delay_ms: int,
    metrics: BatchMetricsWriter,
    report: GrantOnlyReport | None,
    attempt_limit: int | None,
    previous_site_access: bool = False,
    confirmed_grants: list[BatchCandidate] | None = None,
    phase: str | None = None,
    selected_keys: frozenset[str] | None = None,
) -> tuple[int, bool]:
    """Resolve and grant one work before contacting the next work."""

    if report is not None:
        report.prepare(candidates, resource)
    attempts = 0
    for group in group_grant_candidates(candidates):
        _execution_checkpoint(args)
        if attempt_limit is not None and attempts >= attempt_limit:
            break
        selected: list[BatchCandidate] = []
        site_operation_started = False
        page = None
        try:
            # Catalog-only gates never introduce site access or a delay.
            eligible: list[BatchCandidate] = []
            for candidate in group:
                reason = executor.grant_only_skip_reason(candidate)
                if reason is None:
                    eligible.append(candidate)
                else:
                    metrics.record_local_skip(candidate, reason=reason)
            if not eligible:
                _record_local_grant_skip(executor, group[0], reason, report)
                continue
            _execution_checkpoint(args)
            if previous_site_access:
                await asyncio.sleep(inter_candidate_delay_ms / 1000)
                _execution_checkpoint(args)
            site_operation_started = True
            page = await session.new_page()
            previous_site_access = True
            print(
                f"Batch access-resource resolver: resource={resource} "
                f"snapshot start candidates={len(eligible)}"
            )
            async with executor.prepare_access_resource_candidates(page, eligible, resource) as prepared:
                selected = _apply_access_resolution(
                    eligible,
                    prepared.resolution,
                    metrics=metrics,
                    grant_report=report,
                    selected_keys=selected_keys,
                )
                _execution_checkpoint(args)
                print(f"Batch access-resource resolver: snapshot complete selected={len(selected)}")
                if len(selected) > 1:
                    raise BatchPlanningError("Deferred grant-only resolver selected multiple targets for a work")
                if not selected:
                    continue
                processed, _continue = await _execute_batch_candidates(
                    args, session, executor, selected, phase=phase or f"grant-only:{resource}",
                    inter_candidate_delay_ms=inter_candidate_delay_ms,
                    metrics=metrics, grant_only=True, attempt_limit=1, grant_report=report,
                    prepared_access=prepared,
                    confirmed_grants=confirmed_grants,
                )
            attempts += processed
            # Expected resource unavailability ends only this work. Fatal access
            # errors and ambiguous entry still propagate and stop the whole run.
        except BaseException as exc:
            interrupted = isinstance(exc, (KeyboardInterrupt, asyncio.CancelledError))
            if (
                report is not None
                and not report.has_result(group[0])
                and (site_operation_started or not interrupted)
            ):
                report.failure(
                    selected[0] if len(selected) == 1 else group[0], exc,
                    selected=len(selected) == 1,
                )
            if interrupted:
                raise BatchInterruptedError("Batch interrupted during deferred grant-only work") from exc
            raise
        finally:
            if page is not None:
                await _best_effort_cleanup(session.close_page(page))
    return attempts, previous_site_access


async def _execute_work_grants(
    args: argparse.Namespace,
    session: BrowserSession,
    executor: BatchExecutor,
    candidates: list[BatchCandidate],
    *,
    phase: str,
    inter_candidate_delay_ms: int = 3000,
    delay_before_first_ms: int | None = None,
    metrics: BatchMetricsWriter | None = None,
    grant_only: bool = True,
    attempt_limit: int | None = None,
) -> tuple[int, bool]:
    """Resolve each Work once, then execute only its live, bounded grant pool."""

    attempts = 0
    for group in group_grant_candidates(candidates):
        _execution_checkpoint(args)
        if attempt_limit is not None and attempts >= attempt_limit:
            break
        eligible = _filter_local_grant_candidates(executor, group, metrics=metrics)
        if not eligible:
            continue
        try:
            selected = await _resolve_access_resource_candidates(
                session, executor, eligible, resource=eligible[0].quota_resource,
                delay_before_first_ms=delay_before_first_ms, metrics=metrics,
            )
        except AccessResourceUnavailableError as exc:
            if not exc.stop_resource_pass:
                raise
            print(f"  Stopping this resource pass: {exc.reason}")
            return attempts, False
        # Even an empty snapshot contacted the site. Pace the next Work.
        delay_before_first_ms = inter_candidate_delay_ms
        print(f"Batch grant-only work={group[0].work_id}: selected={len(selected)}")
        if not selected:
            continue
        processed, keep_going = await _execute_batch_candidates(
            args, session, executor, selected, phase=phase,
            inter_candidate_delay_ms=inter_candidate_delay_ms,
            delay_before_first_ms=inter_candidate_delay_ms,
            metrics=metrics, grant_only=grant_only,
            attempt_limit=None if attempt_limit is None else attempt_limit - attempts,
            stop_work_on_unavailable=True,
        )
        attempts += processed
        if not keep_going:
            return attempts, False
    return attempts, True


async def _execute_work_resource_grants(
    args: argparse.Namespace, session: BrowserSession, executor: BatchExecutor,
    planner: BatchPlanner, plans: dict[str, BatchPlan], *,
    inter_candidate_delay_ms: int, metrics: BatchMetricsWriter,
    warning_seen: set[str], attempt_limit: int | None = None,
) -> int:
    """Visit each Work once, with explicit ordered resource passes inside it."""

    works: dict[int, dict[str, list[BatchCandidate]]] = {}
    for resource, plan in plans.items():
        metrics.record_planned_skips(plan.skipped)
        for group in group_grant_candidates(plan.candidates):
            works.setdefault(group[0].work_id, {})[resource] = group
    attempts = 0
    exhausted: set[str] = set()
    previous_site_access = False
    for work_id, work_pools in works.items():
        _execution_checkpoint(args)
        if attempt_limit is not None and attempts >= attempt_limit:
            break
        pools = {
            resource: eligible
            for resource, pool in work_pools.items()
            if resource not in exhausted
            and (eligible := _filter_local_grant_candidates(executor, pool, metrics=metrics))
        }
        if not pools:
            continue
        if previous_site_access:
            await asyncio.sleep(inter_candidate_delay_ms / 1000)
        page = await session.new_page()
        print(f"Batch grant-only work={work_id}: checking resources={','.join(pools)}")
        try:
            resolutions = await executor.resolve_access_resource_pools(page, pools)
        finally:
            await _best_effort_cleanup(session.close_page(page))
        previous_site_access = True
        work_attempts = 0
        for resource, original_pool in pools.items():
            _execution_checkpoint(args)
            if attempt_limit is not None and attempts >= attempt_limit:
                break
            if getattr(resolutions[resource], "stop_resource_pass", False):
                exhausted.add(resource)
                refresh = getattr(executor, "quota_discovery_refresh", None)
                if refresh is not None:
                    refresh.stop_resource(getattr(original_pool[0], "site", args.site), resource)
                _apply_access_resolution(
                    original_pool, resolutions[resource], metrics=metrics, execution_args=args,
                )
                continue
            if work_attempts:
                # Earlier entry can change charge, shared stock and grants.
                # Replan locally and refresh only this Work, never rescan all
                # Works on the site or reuse its pre-consumption selection.
                fresh_plan = _planner_plan(
                    planner, args, quota_resource=resource, output_mode="grant_only",
                )
                _print_batch_warnings(fresh_plan, warning_seen=warning_seen)
                allowed_ids = {candidate.source_id for candidate in original_pool}
                pool = [candidate for candidate in fresh_plan.candidates
                        if candidate.work_id == work_id and candidate.source_id in allowed_ids]
                try:
                    selected = await _resolve_access_resource_candidates(
                        session, executor, pool, resource=resource,
                        delay_before_first_ms=inter_candidate_delay_ms, metrics=metrics,
                        execution_args=args,
                    ) if pool else []
                except AccessResourceUnavailableError as exc:
                    if not exc.stop_resource_pass:
                        raise
                    exhausted.add(resource)
                    print(f"  Stopping this resource pass: {exc.reason}")
                    continue
            else:
                selected = _apply_access_resolution(
                    original_pool, resolutions[resource], metrics=metrics,
                    execution_args=args,
                )
            print(f"Batch grant-only work={work_id} resource={resource}: selected={len(selected)}")
            if not selected:
                continue
            processed, keep_going = await _execute_batch_candidates(
                args, session, executor, selected, phase=f"grant-only:{resource}",
                inter_candidate_delay_ms=inter_candidate_delay_ms,
                delay_before_first_ms=inter_candidate_delay_ms, metrics=metrics,
                grant_only=True, stop_work_on_unavailable=True,
                attempt_limit=None if attempt_limit is None else attempt_limit - attempts,
            )
            attempts += processed
            work_attempts += processed
            if not keep_going:
                exhausted.add(resource)
    return attempts


def _completed_candidate_count(
    catalog: CatalogService, candidates: list[BatchCandidate]
) -> int:
    return sum(catalog.get_item(candidate.item_id).status == "completed" for candidate in candidates)


def _candidate_failure_reason(error: BaseException) -> str:
    """Keep the original site/crawler error visible in Batch metrics."""

    root = _candidate_failure_root(error)
    return (
        getattr(root, "reason", None)
        or type(root).__name__
    )


def _candidate_failure_root(error: BaseException) -> BaseException:
    """Return the underlying candidate error when Batch wrapped it."""

    return error.__cause__ if error.__cause__ is not None else error


async def _best_effort_cleanup(awaitable: Awaitable[Any]) -> bool:
    """Bound cleanup and keep it from replacing the active Batch error."""

    task = asyncio.ensure_future(awaitable)
    try:
        await asyncio.wait_for(asyncio.shield(task), timeout=5)
        return True
    except TimeoutError:
        if not task.done():
            task.cancel()
    except (KeyboardInterrupt, asyncio.CancelledError):
        if not task.done():
            task.cancel()
        raise
    except BaseException:  # noqa: BLE001 - cleanup is best effort
        if not task.done():
            task.cancel()
    return False


async def _run_batch_run(args: argparse.Namespace) -> None:
    _validate_piccoma_auto_ticket_request(args)
    catalog = CatalogService(args.catalog)
    with catalog_work_lock(args.catalog):
        failed = await _run_batch_run_locked(args, catalog)
    if failed:
        raise BatchExecutionError(f"Batch finished with {failed} failed candidate(s)")


def _validate_piccoma_auto_ticket_request(args: argparse.Namespace) -> bool:
    """Validate the retained signed worker consent bit; no CLI switch exists."""

    value = getattr(args, "allow_quota_access", False)
    if type(value) is not bool:
        raise BatchPlanningError("legacy Piccoma ticket consent must be a boolean")
    if value and getattr(args, "site", None) != "piccoma":
        raise BatchPlanningError("Piccoma ticket consent is valid only for Piccoma")
    if value and getattr(args, "grant_only", None) is not None:
        raise BatchPlanningError("Piccoma Batch consent cannot authorize grant-only")
    return value


async def _run_batch_run_locked(args: argparse.Namespace, catalog: CatalogService) -> int:
    """Run the site's phases and return the number of failures that allowed continuation."""

    failed_item_ids = getattr(args, "failed_item_ids", None)
    if failed_item_ids is None:
        failed_item_ids = args.failed_item_ids = set()
    previous_failures = len(failed_item_ids)
    allow_quota_access = _validate_piccoma_auto_ticket_request(args)
    grant_only = getattr(args, "grant_only", None)
    watchlist = WatchlistService(args.watchlist)
    policies = _batch_policy_registry()
    policy = policies.create(args.site)
    begin_timed_capture = getattr(policy, "begin_timed_capture_batch", None)
    timed_capture = None
    if grant_only is None and callable(begin_timed_capture):
        timed_capture = begin_timed_capture(catalog)
        # Planning and execution must share this invocation's timed policy.
        policies = SitePolicyRegistry()
        policies.register(args.site, lambda: policy)
    planner = BatchPlanner(
        catalog, policies, watchlist=watchlist, library_dir=args.library_dir
    )
    runtime_settings = load_runtime_settings(args.crawler_config).for_site(args.site)
    grant_only_all = grant_only == "all"
    limit = getattr(args, "limit", None)
    defer_quota = _policy_defers_quota_access(policy)
    resolve_grant_work = getattr(policy, "resolve_grant_only_per_work", lambda resource=None: False)
    resolve_batch_work = getattr(policy, "resolve_batch_quota_per_work", lambda resource=None: False)
    resolve_per_work = resolve_grant_work()
    resolve_batch_quota = resolve_batch_work()
    work_first_all = grant_only_all and getattr(policy, "grant_only_all_per_work", lambda: False)()
    if work_first_all and (not resolve_per_work or defer_quota):
        raise BatchPlanningError("Work-first resource passes require non-deferred Work resolution")
    deferred_candidates: list[BatchCandidate] = []
    deferred_resource: str | None = None
    grant_only_all_preflight: dict[str, BatchPlan] = {}
    warning_seen: set[str] = set()
    selected_keys = _selected_keys(args)
    # An explicit key selection is a managed execution boundary. Validate key/site
    # membership while the Catalog job lock is held, before planning,
    # metrics, endpoint resolution, or any early no-candidate return.
    _require_selected_scope_sync(
        catalog,
        watchlist,
        site=args.site,
        selected_keys=selected_keys,
    )
    if grant_only_all:
        grant_only_resources = _grant_only_resource_passes(policy)
        # Establish that at least one currently eligible source exists before
        # connecting the browser. Each pass still replans after prior grants.
        grant_only_all_preflight = {
            resource: _planner_plan(
                planner, args, quota_resource=resource, output_mode="grant_only"
            )
            for resource in grant_only_resources
        }
        for resource_plan in grant_only_all_preflight.values():
            _print_batch_warnings(resource_plan, warning_seen=warning_seen)
        plan = None
        candidates: list[BatchCandidate] = []
        metrics_mode = "grant-only:all"
    elif grant_only is not None:
        try:
            policy.validate_grant_only_resource(grant_only)
        except SitePolicyError as exc:
            raise BatchPlanningError(str(exc)) from exc
        plan = _planner_plan(
            planner, args, quota_resource=grant_only, output_mode="grant_only"
        )
        candidates = plan.candidates
        if defer_quota:
            _immediate_candidates, candidates, _deferred_resource = (
                _partition_deferred_candidates(candidates, defer_quota=True)
            )
        metrics_mode = "grant-only"
    else:
        plan = _planner_plan(
            planner,
            args,
            **({"allow_quota_access": True} if allow_quota_access else {}),
        )
        if defer_quota:
            direct_candidates, deferred_candidates, deferred_resource = (
                _partition_deferred_candidates(plan.candidates, defer_quota=True)
            )
            candidates = direct_candidates[:limit] if limit is not None else direct_candidates
        else:
            candidates = plan.candidates[:limit] if limit is not None else plan.candidates
        metrics_mode = "normal"
    if plan is not None:
        _print_batch_warnings(plan, warning_seen=warning_seen)
    metrics = BatchMetricsWriter(
        getattr(args, "metrics_root", Path("output/metrics")),
        site=args.site,
        mode=metrics_mode,
    )
    _execution_event(
        args,
        "metrics_started",
        phase="metrics",
        payload={"metrics_path": str(metrics.path)},
    )
    timed_quota_skips = {}
    if plan is not None:
        if timed_capture is not None and any(c.consumes_quota for c in candidates):
            timed_quota_skips = {
                skip.item_id: skip for skip in plan.skipped if skip.reason == "quota_exhausted"
            }
        metrics.record_planned_skips(
            [skip for skip in plan.skipped if skip.reason != "quota_exhausted"]
            if timed_quota_skips else plan.skipped
        )
    print("Batch run:")
    print(f"  site: {args.site}")
    print(
        f"  planned: {len(plan.candidates) if plan is not None else 'policy resource passes'}"
    )
    if work_first_all:
        print("  executing: resource=all, one work at a time, checking resources together")
    elif grant_only_all and defer_quota:
        print("  executing: policy resource passes")
    elif defer_quota and grant_only is not None:
        print("  deferred candidate pool:")
        print(f"    resource: {grant_only}")
        print(f"    candidates: {len(candidates)}")
        print("    selection: live resolver")
        print("  executing: resolver-selected candidates")
    elif defer_quota:
        print(f"  direct: {len(direct_candidates)}")
        deferred_summary = f"  deferred: {len(deferred_candidates)}"
        if deferred_resource is not None:
            deferred_summary += f" resource={deferred_resource}"
        print(deferred_summary)
        print(f"  executing direct: {len(candidates)}")
    else:
        if resolve_batch_quota and grant_only is None and any(c.consumes_quota for c in candidates):
            print("  executing: direct + work-stock-selected quota")
        else:
            print(
                f"  executing: {len(candidates)}"
                + (f" resource={grant_only}" if grant_only is not None else "")
            )
        if plan is not None:
            print(f"  direct: {sum(item.access_strategy == 'direct' for item in candidates)}")
            print(f"  quota: {sum(item.access_strategy == 'quota' for item in candidates)}")
    if plan is not None and plan.skipped:
        print(f"  skipped: {len(plan.skipped) - len(timed_quota_skips)}")
    if timed_quota_skips:
        print(f"  quota candidates waiting for remaining time: {len(timed_quota_skips)}")
    has_deferred_normal_work = (
        grant_only is None and not grant_only_all and bool(deferred_candidates)
    )
    if not grant_only_all and not candidates and not has_deferred_normal_work:
        metrics.finish(stop_reason="no_candidates")
        metrics.close()
        _execution_event(
            args,
            "batch_finished",
            phase="batch",
            result="succeeded",
            reason="no_candidates",
            payload={"metrics_path": str(metrics.path), "candidate_count": 0},
        )
        print(f"  metrics: {metrics.path}")
        return 0
    if grant_only_all and not any(
        resource_plan.candidates
        for resource_plan in grant_only_all_preflight.values()
    ):
        for resource_plan in grant_only_all_preflight.values():
            metrics.record_planned_skips(resource_plan.skipped)
        metrics.finish(stop_reason="no_candidates")
        metrics.close()
        _execution_event(
            args,
            "batch_finished",
            phase="batch",
            result="succeeded",
            reason="no_candidates",
            payload={"metrics_path": str(metrics.path), "candidate_count": 0},
        )
        print(f"  metrics: {metrics.path}")
        return 0

    session = None
    primary_error: BaseException | None = None
    grant_report: GrantOnlyReport | None = None
    grant_attempts = 0
    grant_attempt_limit = limit
    try:
        if defer_quota and grant_only is not None:
            grant_report = GrantOnlyReport(catalog, args.watchlist, metrics)
            if not grant_only_all:
                grant_report.prepare(candidates, grant_only)
        elif has_deferred_normal_work:
            if deferred_resource is None:
                raise BatchPlanningError("Deferred quota candidates have no access resource")
            grant_report = GrantOnlyReport(
                catalog, args.watchlist, metrics, heading="Grant results:"
            )
            grant_report.prepare(deferred_candidates, deferred_resource)
        values = read_env_file(args.env_file) if args.env_file.is_file() else {}
        endpoint = resolve_cdp_endpoint(
            site=args.site,
            cli_endpoint=args.cdp_endpoint,
            values=values,
        )
        local_completion_only = (
            bool(candidates) and all(getattr(candidate, "local_completion", False) for candidate in candidates)
            and grant_only is None and not defer_quota and not has_deferred_normal_work
        )
        if not local_completion_only:
            session = await BrowserSession.connect(endpoint)
        executor_options = {"access_attempt_sink": metrics.record_access_attempt}
        executor = BatchExecutor(
            catalog,
            policies,
            _batch_adapter_registry(values),
            watchlist=watchlist,
            library_dir=args.library_dir,
            **executor_options,
        )
        # Keep the orchestration input site-neutral and preserve compatibility with
        # lightweight test doubles that implement the pre-Phase-1 constructor.
        if hasattr(executor, "runtime_settings"):
            executor.runtime_settings = runtime_settings
        if hasattr(executor, "access_event_sink"):
            executor.access_event_sink = metrics.record_access_event
        quota_refresh = QuotaDiscoveryRefresh(catalog, watchlist, selected_keys=selected_keys)
        executor.quota_discovery_refresh = quota_refresh
        if work_first_all:
            attempts = await _execute_work_resource_grants(
                args, session, executor, planner, grant_only_all_preflight,
                inter_candidate_delay_ms=runtime_settings.inter_candidate_delay_ms,
                metrics=metrics, warning_seen=warning_seen, attempt_limit=limit,
            )
            grant_attempts = attempts
            if attempts == 0:
                metrics.finish(stop_reason="no_candidates")
            if args.keep_open:
                print("Browser is open. Press Enter here to disconnect.")
                await asyncio.to_thread(input)
        elif grant_only_all:
            attempts = 0
            previous_phase_had_site_access = False
            for resource in grant_only_resources:
                remaining_limit = None if limit is None else max(0, limit - attempts)
                if remaining_limit == 0:
                    break
                resource_plan = _planner_plan(
                    planner, args, quota_resource=resource, output_mode="grant_only"
                )
                _print_batch_warnings(resource_plan, warning_seen=warning_seen)
                metrics.record_planned_skips(resource_plan.skipped)
                resource_candidates = resource_plan.candidates
                deferred_pool_count = len(resource_candidates)
                if defer_quota:
                    _immediate_candidates, resource_candidates, _resource = (
                        _partition_deferred_candidates(
                            resource_candidates,
                            defer_quota=True,
                        )
                    )
                if defer_quota:
                    print("Deferred access-resource pool:")
                    print(f"  resource: {resource}")
                    print(f"  candidates: {deferred_pool_count}")
                    print("  selection: live resolver")
                    print(
                        f"Batch grant-only resource pass ({resource}); "
                        "selection=one work at a time"
                    )
                    assert grant_report is not None
                    pass_attempts, previous_phase_had_site_access = await _execute_deferred_grants(
                        args, session, executor, resource_candidates, resource=resource,
                        inter_candidate_delay_ms=runtime_settings.inter_candidate_delay_ms,
                        metrics=metrics, report=grant_report, attempt_limit=remaining_limit,
                        previous_site_access=previous_phase_had_site_access,
                        selected_keys=(
                            None if selected_keys is None else frozenset(selected_keys)
                        ),
                    )
                    attempts += pass_attempts
                    grant_attempts = attempts
                    continue
                else:
                    print(
                        f"Batch grant-only resource pass ({resource}); "
                        f"planned={len(resource_candidates)}"
                    )
                resolve_resource_per_work = resolve_grant_work(resource)
                execute_grants = (
                    _execute_work_grants if resolve_resource_per_work else _execute_batch_candidates
                )
                pass_attempts, _pass_continue = await execute_grants(
                    args,
                    session,
                    executor,
                    resource_candidates,
                    phase=f"grant-only:{resource}",
                    inter_candidate_delay_ms=runtime_settings.inter_candidate_delay_ms,
                    delay_before_first_ms=(
                        runtime_settings.inter_candidate_delay_ms
                        if resource_candidates
                        and (defer_quota or previous_phase_had_site_access)
                        else None
                    ),
                    metrics=metrics,
                    grant_only=True,
                    attempt_limit=remaining_limit,
                )
                attempts += pass_attempts
                previous_phase_had_site_access = (
                    previous_phase_had_site_access or pass_attempts > 0
                    or (resolve_resource_per_work and bool(resource_candidates))
                )
            if attempts == 0:
                metrics.finish(stop_reason="no_candidates")
            if args.keep_open:
                print("Browser is open. Press Enter here to disconnect.")
                await asyncio.to_thread(input)
        elif grant_only is not None:
            if defer_quota:
                assert grant_report is not None
                processed, _had_access = await _execute_deferred_grants(
                    args, session, executor, candidates, resource=grant_only,
                    inter_candidate_delay_ms=runtime_settings.inter_candidate_delay_ms,
                    metrics=metrics, report=grant_report, attempt_limit=limit,
                    selected_keys=(
                        None if selected_keys is None else frozenset(selected_keys)
                    ),
                )
                grant_attempts = processed
            else:
                execute_grants = (
                    _execute_work_grants
                    if resolve_grant_work(grant_only) else _execute_batch_candidates
                )
                processed, should_continue = await execute_grants(
                    args, session, executor, candidates, phase=f"grant-only:{grant_only}",
                    inter_candidate_delay_ms=runtime_settings.inter_candidate_delay_ms,
                    metrics=metrics, grant_only=True, attempt_limit=limit,
                )
            if processed == 0 and not candidates:
                metrics.finish(stop_reason="no_candidates")
        elif defer_quota:
            print(f"Batch phase: {args.site} direct")
            _phase_a_processed, should_continue = await _execute_batch_candidates(
                args,
                session,
                executor,
                candidates,
                phase=f"{args.site} direct",
                inter_candidate_delay_ms=runtime_settings.inter_candidate_delay_ms,
                metrics=metrics,
            )
            phase_a_completed = _completed_candidate_count(catalog, candidates)
            phase_a_failed = len(failed_item_ids) - previous_failures
            remaining_limit = (
                None if limit is None else max(0, limit - phase_a_completed - phase_a_failed)
            )
            grant_attempt_limit = remaining_limit
            if should_continue and remaining_limit != 0 and deferred_candidates:
                if deferred_resource is None:
                    raise BatchPlanningError(
                        "Deferred quota candidates have no access resource"
                    )
                print(f"Batch phase: {args.site} grant-access; selection=one work at a time")
                confirmed_grants: list[BatchCandidate] = []
                _grant_processed, grant_had_site_access = await _execute_deferred_grants(
                    args, session, executor, deferred_candidates, resource=deferred_resource,
                    inter_candidate_delay_ms=runtime_settings.inter_candidate_delay_ms,
                    metrics=metrics, report=grant_report, attempt_limit=remaining_limit,
                    previous_site_access=_phase_a_processed > 0,
                    confirmed_grants=confirmed_grants, phase=f"{args.site} grant-access",
                    selected_keys=(
                        None if selected_keys is None else frozenset(selected_keys)
                    ),
                )
                grant_attempts = _grant_processed
                if confirmed_grants:
                    granted_source_ids = {candidate.source_id for candidate in confirmed_grants}
                    post_plan = _planner_plan(planner, args)
                    _print_batch_warnings(post_plan, warning_seen=warning_seen)
                    post_candidates = [
                        candidate
                        for candidate in post_plan.candidates
                        if candidate.access_strategy == "direct"
                        and candidate.source_id in granted_source_ids
                    ]
                    post_completed = _completed_candidate_count(catalog, candidates)
                    post_remaining_limit = (
                        None
                        if limit is None
                        else max(0, limit - post_completed - phase_a_failed)
                    )
                    if post_remaining_limit != 0 and post_candidates:
                        if post_remaining_limit is not None:
                            post_candidates = post_candidates[:post_remaining_limit]
                        print(f"Batch phase: {args.site} post-grant direct")
                        await _execute_batch_candidates(
                            args,
                            session,
                            executor,
                            post_candidates,
                            phase=f"{args.site} post-grant direct",
                            inter_candidate_delay_ms=runtime_settings.inter_candidate_delay_ms,
                            delay_before_first_ms=(
                                runtime_settings.inter_candidate_delay_ms
                                if grant_had_site_access
                                else None
                            ),
                            metrics=metrics,
                        )
        else:
            initial_complete = len(candidates) == len(plan.candidates)
            processed, should_continue = await _execute_batch_candidates(
                args,
                session,
                executor,
                candidates,
                phase=(f"grant-only:{grant_only}" if grant_only is not None else "default"),
                inter_candidate_delay_ms=runtime_settings.inter_candidate_delay_ms,
                metrics=metrics,
                grant_only=False,
                attempt_limit=None,
                allow_quota_access=allow_quota_access,
                resolve_quota_per_work=resolve_batch_quota,
            )
        if (
            not grant_only_all
            and grant_only is None
            and not defer_quota
            and should_continue
            and initial_complete
        ):
            previous_phase_had_site_access = processed > 0
            remaining_limit = (
                None if limit is None else max(0, limit - processed)
            )
            while timed_capture is not None and remaining_limit != 0:
                seconds = timed_capture.continuation_seconds
                if seconds <= 0:
                    break
                _execution_checkpoint(args)
                continuation_plan = _planner_plan(planner, args)
                next_quota = next((c for c in continuation_plan.candidates if c.consumes_quota), None)
                if next_quota is None:
                    break
                _print_batch_warnings(continuation_plan, warning_seen=warning_seen)
                print(f"  quota reader time remaining in batch: {seconds:.1f}s")
                timed_quota_skips.pop(next_quota.item_id, None)
                pass_processed, should_continue = await _execute_batch_candidates(
                    args, session, executor, [next_quota], phase="remaining quota time",
                    inter_candidate_delay_ms=runtime_settings.inter_candidate_delay_ms,
                    delay_before_first_ms=runtime_settings.inter_candidate_delay_ms,
                    metrics=metrics,
                )
                if remaining_limit is not None:
                    remaining_limit -= pass_processed
                if not should_continue or timed_capture.continuation_seconds >= seconds:
                    break
            for quota_resource in _additional_access_resource_passes(policy):
                if not should_continue or remaining_limit == 0:
                    break
                # Re-plan from Catalog after direct and Work Ticket execution.
                resource_plan = _planner_plan(
                    planner, args, quota_resource=quota_resource
                )
                _print_batch_warnings(resource_plan, warning_seen=warning_seen)
                resource_candidates = resource_plan.candidates
                if remaining_limit is not None:
                    resource_candidates = resource_candidates[:remaining_limit]
                print(
                    f"Batch resource pass ({quota_resource}); "
                    f"planned={len(resource_plan.candidates)} "
                    f"executing={len(resource_candidates)}"
                )
                pass_processed, should_continue = await _execute_batch_candidates(
                    args,
                    session,
                    executor,
                    resource_candidates,
                    phase=quota_resource,
                    resolve_quota_per_work=resolve_batch_work(quota_resource),
                    inter_candidate_delay_ms=runtime_settings.inter_candidate_delay_ms,
                    metrics=metrics,
                    delay_before_first_ms=(
                        runtime_settings.inter_candidate_delay_ms
                        if previous_phase_had_site_access
                        else None
                    ),
                )
                previous_phase_had_site_access = (
                    previous_phase_had_site_access or pass_processed > 0
                )
                if remaining_limit is not None:
                    remaining_limit -= pass_processed
                if not should_continue or len(resource_candidates) < len(resource_plan.candidates):
                    break
        await _execute_quota_discovery_refreshes(
            args, session, executor, planner, quota_refresh, policy=policy,
            metrics=metrics, grant_report=grant_report,
        )
        if not grant_only_all and args.keep_open:
            print("Browser is open. Press Enter here to disconnect.")
            await asyncio.to_thread(input)
    except BaseException as exc:
        primary_error = exc
        if grant_report is not None:
            grant_report.finish(reason="stopped")
        access_stop = getattr(exc, "access_stop", None)
        if timed_quota_skips:
            metrics.record_planned_skips(timed_quota_skips.values())
            timed_quota_skips.clear()
        metrics.finish(
            stop_reason=(
                getattr(access_stop, "reason", None)
                or getattr(exc, "stop_reason", None)
                or getattr(exc, "reason", None)
                or (
                    _candidate_failure_reason(exc)
                    if isinstance(exc, CandidateExecutionError)
                    else None
                )
                or type(exc).__name__
            )
        )
        raise
    finally:
        if timed_quota_skips:
            metrics.record_planned_skips(timed_quota_skips.values())
        if grant_report is not None:
            grant_report.finish(reason=(
                "stopped" if primary_error is not None
                else "limit_reached" if (
                    grant_attempt_limit is not None and grant_attempts >= grant_attempt_limit
                )
                else "not_started"
            ))
        cleanup_interruption: BatchInterruptedError | None = None
        if session is not None:
            try:
                await _best_effort_cleanup(session.close())
            except (KeyboardInterrupt, asyncio.CancelledError):
                if primary_error is None:
                    cleanup_interruption = BatchInterruptedError(
                        "Batch interrupted while closing the browser session"
                    )
        if cleanup_interruption is not None:
            metrics.finish(stop_reason="interrupted")
            primary_error = cleanup_interruption
        metrics.finish()
        failed = len(failed_item_ids) - previous_failures
        if isinstance(primary_error, BatchInterruptedError):
            result = "cancelled"
        else:
            result = "failed" if primary_error is not None or failed else "succeeded"
        _execution_event(
            args,
            "batch_finished",
            phase="batch",
            result=result,
            reason=(
                type(primary_error).__name__ if primary_error is not None
                else "candidate_failed" if failed else None
            ),
            payload={"metrics_path": str(metrics.path)},
        )
        print(f"  metrics: {metrics.path}")
        metrics.close()
        if cleanup_interruption is not None:
            raise cleanup_interruption
    return failed


def _grant_only_resource_passes(policy: object) -> tuple[str, ...]:
    """Resolve and validate the policy-owned resource order for ``all``."""

    supported_method = getattr(policy, "grant_only_supported_access_resources", None)
    validate_method = getattr(policy, "validate_grant_only_resource", None)
    if not callable(supported_method) or not callable(validate_method):
        raise BatchPlanningError(
            "Selected site policy does not expose the grant-only resource contract"
        )
    resources = tuple(supported_method())
    if not resources:
        raise BatchPlanningError(
            "Selected site policy does not support any grant-only resource"
        )
    if len(set(resources)) != len(resources):
        raise BatchPlanningError("Selected site policy returned duplicate grant-only resources")
    try:
        for resource in resources:
            validate_method(resource)
    except SitePolicyError as exc:
        raise BatchPlanningError(str(exc)) from exc
    return resources


def _execution_event(args: argparse.Namespace, event_type: str, **fields: object) -> None:
    sink = getattr(args, "event_sink", None)
    if callable(sink):
        fields.setdefault("site", getattr(args, "site", None))
        if event_type == "candidate_finished" and fields.get("result") == "unknown":
            sink("grant_unknown", **fields)
        sink(event_type, **fields)


def _execution_checkpoint(args: argparse.Namespace) -> None:
    checker = getattr(args, "cancel_check", None)
    if callable(checker) and checker():
        raise BatchInterruptedError("cooperative stop requested")


def _candidate_event_result(
    candidate: BatchCandidate,
    result: str,
    resource_consumed: bool | None,
) -> str:
    """Preserve an unknown quota debit as an explicit event outcome."""

    if (
        result == "failed"
        and resource_consumed is None
        and (getattr(candidate, "consumes_quota", False) or getattr(candidate, "access_strategy", "") == "quota")
    ):
        return "unknown"
    return result


async def _execute_normal_candidate_with_retry(
    args: argparse.Namespace, session: BrowserSession, executor: BatchExecutor,
    candidate: BatchCandidate, *, delay_ms: int,
    metrics: BatchMetricsWriter | None, allow_quota_access: bool,
):
    """Own fresh Pages for at most two attempts at this single logical candidate."""

    active = candidate
    confirmed_consumption = False
    stop_resource_pass = False
    first_attempt_closed_and_recorded = False
    try:
        for attempt in (1, 2):
            _execution_checkpoint(args)
            page = None
            failure: BaseException | None = None
            cleanup_ok = True
            page_closed = False
            try:
                if not getattr(active, "local_completion", False):
                    page = await session.new_page()
                result = await executor.execute_candidate(
                    page, active, output_root=args.output_root, library_dir=args.library_dir,
                    max_pages=args.max_pages, max_same_content=args.max_same_content,
                    **({"allow_quota_access": True} if allow_quota_access and attempt == 1 else {}),
                )
                if stop_resource_pass:
                    result = replace(result, stop_resource_pass=True)
                if attempt == 2:
                    print("  Retry succeeded.")
                return result
            except CandidateExecutionError as exc:
                failure = exc
                confirmed_consumption |= exc.resource_consumed is True
                stop_resource_pass |= exc.stop_resource_pass
            except AccessResourceUnavailableError as exc:
                failure = exc
                if attempt == 2:
                    failure = CandidateExecutionError(
                        f"Retry could not acquire the same episode: {exc}",
                    )
                    raise failure from exc
                raise
            except BaseException as exc:
                failure = exc
                raise
            finally:
                if page is not None:
                    try:
                        cleanup_ok = await _best_effort_cleanup(session.close_page(page))
                        is_closed = getattr(page, "is_closed", None)
                        if cleanup_ok and callable(is_closed):
                            page_closed = cleanup_ok = is_closed()
                    except (KeyboardInterrupt, asyncio.CancelledError):
                        if failure is None:
                            raise
                        cleanup_ok = False
            if attempt == 2 or failure.unknown_page_state:
                _execution_checkpoint(args)
                # Diagnostics can preserve the original error after task cancellation.
                task = asyncio.current_task()
                if task is not None and task.cancelling():
                    raise asyncio.CancelledError
                failure.stop_resource_pass = stop_resource_pass
                failure.can_continue_batch = (
                    (failure.unknown_page_state or failure.retryable)
                    and (attempt == 1 or first_attempt_closed_and_recorded)
                    and failure.crawl_run_id is not None and page_closed
                    and failure.access_stop is None
                    and active.access_strategy == "direct"
                    and not getattr(active, "consumes_quota", False)
                )
                raise failure
            if not cleanup_ok:
                raise failure
            prepare_retry = getattr(executor, "prepare_retry_candidate", None)
            try:
                retry = prepare_retry(candidate, failure, library_dir=args.library_dir) if callable(prepare_retry) else None
            except (BatchExecutionError, CatalogError, SitePolicyError) as validation_error:
                print(f"  Retry blocked by revalidation: {validation_error}", file=sys.stderr)
                failure.add_note(f"Retry revalidation failed: {validation_error}")
                raise failure
            if retry is None:
                raise failure
            first_attempt_closed_and_recorded = page_closed and failure.crawl_run_id is not None
            root = _candidate_failure_root(failure)
            print(
                f"  Attempt 1/2 failed: {root}. Retrying this episode once "
                f"after {delay_ms / 1000:g}s (final attempt)."
            )
            diagnostics = getattr(failure, "diagnostics_dir", None)
            if diagnostics is not None:
                print(f"  First attempt diagnostics: {diagnostics}")
            if metrics is not None:
                metrics.schedule_retry(failure)
            _execution_event(
                args, "candidate_retry", key=getattr(candidate, "discovery_key", None),
                item_id=candidate.item_id, source_id=candidate.source_id,
                resource=candidate.quota_resource, reason="retry_scheduled",
                payload={
                    "attempt": 1, "max_attempts": 2,
                    "error_type": type(root).__name__, "error_message": str(root)[:4000],
                    "crawl_run_id": failure.crawl_run_id,
                    "diagnostics_dir": str(diagnostics) if diagnostics is not None else None,
                },
            )
            remaining = delay_ms
            while remaining > 0:
                _execution_checkpoint(args)
                step = min(200, remaining)
                await asyncio.sleep(step / 1000)
                remaining -= step
            _execution_checkpoint(args)
            if metrics is not None:
                metrics.start_retry()
            active = retry
    except (KeyboardInterrupt, asyncio.CancelledError) as exc:
        raise BatchInterruptedError(
            "Batch interrupted during candidate attempt or retry cleanup",
            resource_consumed=True if confirmed_consumption else None,
        ) from exc
    except BaseException as exc:
        if confirmed_consumption:
            exc.resource_consumed = True
        raise


async def _execute_batch_candidates(
    args: argparse.Namespace,
    session: BrowserSession,
    executor: BatchExecutor,
    candidates: list[BatchCandidate],
    *,
    phase: str,
    inter_candidate_delay_ms: int = 3000,
    delay_before_first_ms: int | None = None,
    metrics: BatchMetricsWriter | None = None,
    grant_only: bool = False,
    attempt_limit: int | None = None,
    grant_report: GrantOnlyReport | None = None,
    prepared_access: PreparedAccessResource | None = None,
    confirmed_grants: list[BatchCandidate] | None = None,
    allow_quota_access: bool = False,
    stop_work_on_unavailable: bool = False,
    resolve_quota_per_work: bool = False,
) -> tuple[int, bool]:
    """Execute a sequential resource phase; return attempts and continue flag."""

    attempts = 0
    failed_item_ids = getattr(args, "failed_item_ids", set())
    resolved_pools: dict[tuple[str, int, str], set[int]] = {}

    def pool_key(candidate: BatchCandidate) -> tuple[str, int, str] | None:
        if not resolve_quota_per_work or not candidate.consumes_quota:
            return None
        if candidate.work_id is None or not candidate.quota_resource:
            raise BatchPlanningError("Work stock resolution requires a Work and resource")
        return candidate.site, candidate.work_id, candidate.quota_resource

    def still_selected(candidate: BatchCandidate) -> bool:
        if not grant_only and candidate.item_id in failed_item_ids:
            return False
        key = pool_key(candidate)
        return key not in resolved_pools or candidate.source_id in resolved_pools[key]

    for index, candidate in enumerate(candidates, start=1):
        _execution_checkpoint(args)
        if attempt_limit is not None and attempts >= attempt_limit:
            break
        if not grant_only and candidate.item_id in failed_item_ids:
            continue
        key = pool_key(candidate)
        if key is not None:
            if key not in resolved_pools:
                pool = [
                    future for future in candidates[index - 1:]
                    if pool_key(future) == key and still_selected(future)
                ]
                try:
                    selected = await _resolve_access_resource_candidates(
                        session, executor, pool, resource=candidate.quota_resource,
                        delay_before_first_ms=delay_before_first_ms if attempts == 0 else None,
                        metrics=metrics, grant_only=False, execution_args=args,
                    )
                except AccessResourceUnavailableError as exc:
                    if not exc.stop_resource_pass:
                        raise
                    print(f"  Stopping this resource pass: {exc.reason}")
                    return attempts, False
                delay_before_first_ms = None
                resolved_pools[key] = {item.source_id for item in selected}
                print(
                    f"Batch work={candidate.work_id}: quota selected={len(selected)} "
                    f"skipped={len(pool) - len(selected)}"
                )
                if any(still_selected(future) for future in candidates[index - 1:]):
                    await asyncio.sleep(inter_candidate_delay_ms / 1000)
                _execution_checkpoint(args)
            if not still_selected(candidate):
                continue
        if grant_only:
            local_skip_reason = executor.grant_only_skip_reason(candidate)
            if local_skip_reason is not None:
                if grant_report is not None:
                    skip_detail = _record_local_grant_skip(
                        executor, candidate, local_skip_reason, grant_report
                    )
                else:
                    skip_detail = _local_resource_skip_detail(
                        executor, candidate, local_skip_reason
                    )
                print(
                    f"[{phase} {index}/{len(candidates)}] item={candidate.item_id} "
                    f"SKIPPED {skip_detail}"
                )
                if metrics is not None:
                    metrics.record_local_skip(candidate, reason=local_skip_reason)
                _execution_event(
                    args, "candidate_finished", key=getattr(candidate, "discovery_key", None),
                    item_id=candidate.item_id, source_id=candidate.source_id,
                    resource=candidate.quota_resource, result="skipped",
                    reason=local_skip_reason,
                )
                continue
        elif getattr(candidate, "consumes_quota", False):
            resource_state_check = getattr(executor, "resource_state_skip_reason", None)
            if callable(resource_state_check):
                local_skip_reason = resource_state_check(candidate)
                if local_skip_reason is not None:
                    skip_detail = _local_resource_skip_detail(
                        executor, candidate, local_skip_reason
                    )
                    print(
                        f"[{phase} {index}/{len(candidates)}] item={candidate.item_id} "
                        f"SKIPPED {skip_detail}"
                    )
                    if metrics is not None:
                        metrics.record_local_skip(candidate, reason=local_skip_reason)
                    _execution_event(
                        args, "candidate_finished", key=getattr(candidate, "discovery_key", None),
                        item_id=candidate.item_id, source_id=candidate.source_id,
                        resource=candidate.quota_resource, result="skipped",
                        reason=local_skip_reason,
                    )
                    continue
        if attempts == 0 and delay_before_first_ms is not None:
            await asyncio.sleep(delay_before_first_ms / 1000)
        _execution_checkpoint(args)
        attempts += 1
        order = candidate.metadata.get("order", "-")
        resource = f" resource={candidate.quota_resource}" if candidate.quota_resource else ""
        capture_mode = (
            f" local-completion saved={candidate.resume_page_count}"
            if getattr(candidate, "local_completion", False)
            else f" resume saved={candidate.resume_page_count} file={candidate.resume_path}"
            if getattr(candidate, "capture_session_id", None) else ""
        )
        print(
            f"[{phase} {index}/{len(candidates)}] item={candidate.item_id} "
            f"source={candidate.source_id} {order} {candidate.access_strategy}{resource}{capture_mode}"
        )
        page = None
        contacted_site = False
        continue_after_candidate = False
        primary_error: BaseException | None = None
        _execution_event(
            args, "candidate_started", key=getattr(candidate, "discovery_key", None),
            item_id=candidate.item_id, source_id=candidate.source_id,
            resource=candidate.quota_resource, phase=phase,
            payload={
                "consumes_quota": bool(getattr(candidate, "consumes_quota", False)),
                "access_strategy": getattr(candidate, "access_strategy", None),
            },
        )
        if metrics is not None:
            metrics.start_candidate(candidate)
        try:
            if not getattr(candidate, "local_completion", False):
                contacted_site = True
            if grant_only and not getattr(candidate, "local_completion", False):
                page = prepared_access.page if prepared_access is not None else await session.new_page()
            if grant_only:
                _execution_event(
                    args, "grant_attempted", key=getattr(candidate, "discovery_key", None),
                    item_id=candidate.item_id, source_id=candidate.source_id,
                    resource=candidate.quota_resource, phase=phase,
                )
                result = await executor.execute_grant_only_candidate(
                    page,
                    candidate,
                    output_root=args.output_root,
                    max_pages=args.max_pages,
                    max_same_content=args.max_same_content,
                    **({"prepared_access": prepared_access} if prepared_access is not None else {}),
                )
                consumed = getattr(result, "resource_consumed", None)
                if consumed is not True:
                    reason = "grant result did not confirm resource consumption"
                    if grant_report is not None:
                        grant_report.record(
                            candidate,
                            status="NG",
                            reason=reason,
                            resource_consumed=consumed,
                        )
                    error = BatchPlanningError(reason)
                    error.resource_consumed = consumed
                    _execution_event(
                        args,
                        "grant_unknown",
                        key=getattr(candidate, "discovery_key", None),
                        item_id=candidate.item_id,
                        source_id=candidate.source_id,
                        resource=result.resource,
                        result="unknown",
                        reason=reason,
                        resource_consumed=consumed,
                    )
                    raise error
                if confirmed_grants is not None:
                    confirmed_grants.append(candidate)
                if grant_report is not None:
                    grant_report.record(
                        candidate, status="OK", reason="チケット使用確認済み", resource_consumed=consumed
                    )
                print(f"  grant confirmed: {result.resource}")
                _execution_event(
                    args, "grant_confirmed", key=getattr(candidate, "discovery_key", None),
                    item_id=candidate.item_id, source_id=candidate.source_id,
                    resource=result.resource, resource_consumed=consumed, phase=phase,
                )
            else:
                result = await _execute_normal_candidate_with_retry(
                    args, session, executor, candidate,
                    delay_ms=inter_candidate_delay_ms, metrics=metrics,
                    allow_quota_access=allow_quota_access,
                )
                print(f"  completed: {result.archive_path}")
            continue_after_candidate = True
            if metrics is not None:
                metrics.finish_candidate(
                    result="completed",
                    stop_reason=getattr(result, "stop_reason", None),
                    resource_consumed=(
                        getattr(result, "resource_consumed", None)
                        if grant_only else None
                    ),
                )
            if getattr(result, "stop_resource_pass", False):
                refresh = getattr(executor, "quota_discovery_refresh", None)
                if refresh is not None:
                    refresh.stop_resource(getattr(candidate, "site", args.site), candidate.quota_resource)
                # Keep this candidate successful; exhaustion only prevents the next attempt.
                continue_after_candidate = False
                print("  Stopping this resource pass after successful completion.")
                _execution_event(
                    args, "candidate_finished", key=getattr(candidate, "discovery_key", None),
                    item_id=candidate.item_id, source_id=candidate.source_id,
                    resource=candidate.quota_resource, result="succeeded",
                    resource_consumed=getattr(result, "resource_consumed", None),
                )
                return attempts, False
            _execution_event(
                args, "candidate_finished", key=getattr(candidate, "discovery_key", None),
                item_id=candidate.item_id, source_id=candidate.source_id,
                resource=candidate.quota_resource, result="succeeded",
                resource_consumed=getattr(result, "resource_consumed", None),
            )
        except BatchInterruptedError as exc:
            primary_error = exc
            if grant_report is not None:
                grant_report.failure(candidate, exc)
            if metrics is not None:
                metrics.finish_candidate(
                    result="failed",
                    stop_reason="interrupted",
                    resource_consumed=getattr(exc, "resource_consumed", None),
                    error_type="BatchInterruptedError",
                    error_message="Batch interrupted by user",
                )
            print("  Batch interrupted by user.", file=sys.stderr)
            _execution_event(
                args, "candidate_finished", key=getattr(candidate, "discovery_key", None),
                item_id=candidate.item_id, source_id=candidate.source_id,
                resource=candidate.quota_resource, result=_candidate_event_result(
                    candidate, "failed", getattr(exc, "resource_consumed", None)
                ),
                reason="interrupted", resource_consumed=getattr(exc, "resource_consumed", None),
            )
            consumption_note = _resource_consumption_failure_note(candidate, exc)
            if consumption_note is not None:
                print(consumption_note, file=sys.stderr)
            raise
        except (KeyboardInterrupt, asyncio.CancelledError) as exc:
            interruption = BatchInterruptedError(
                f"Batch interrupted while executing item={candidate.item_id}, "
                f"source={candidate.source_id}"
            )
            primary_error = interruption
            if grant_report is not None:
                grant_report.failure(candidate, interruption)
            if metrics is not None:
                metrics.finish_candidate(
                    result="failed",
                    stop_reason="interrupted",
                    error_type="BatchInterruptedError",
                    error_message=str(interruption),
                )
            print("  Batch interrupted by user.", file=sys.stderr)
            _execution_event(
                args, "candidate_finished", key=getattr(candidate, "discovery_key", None),
                item_id=candidate.item_id, source_id=candidate.source_id,
                resource=candidate.quota_resource, result=_candidate_event_result(
                    candidate, "failed", getattr(exc, "resource_consumed", None)
                ),
                reason="interrupted", resource_consumed=getattr(exc, "resource_consumed", None),
            )
            consumption_note = _resource_consumption_failure_note(candidate, interruption)
            if consumption_note is not None:
                print(consumption_note, file=sys.stderr)
            raise interruption from exc
        except AccessResourceUnavailableError as exc:
            reason = exc.reason
            refresh = getattr(executor, "quota_discovery_refresh", None)
            if refresh is not None:
                refresh.request(candidate, exc)
            if grant_report is not None:
                grant_report.record(
                    candidate, status="NG", reason=reason, resource_consumed=False
                )
            print(f"  SKIPPED item={candidate.item_id} reason={reason} ({exc})")
            _execution_event(
                args, "candidate_finished", key=getattr(candidate, "discovery_key", None),
                item_id=candidate.item_id, source_id=candidate.source_id,
                resource=candidate.quota_resource, result="skipped",
                reason=reason, resource_consumed=False,
            )
            if metrics is not None:
                metrics.finish_candidate(result="skipped", stop_reason=reason)
            if exc.stop_resource_pass:
                if refresh is not None:
                    refresh.stop_resource(getattr(candidate, "site", args.site), candidate.quota_resource)
                print("  Stopping this resource pass.")
                return attempts, False
            if stop_work_on_unavailable and getattr(exc, "stop_work", True):
                print("  Skipping remaining candidates in this work.")
                return attempts, True
            if key is not None and getattr(exc, "stop_work", True):
                remaining = [
                    future for future in candidates[index:]
                    if pool_key(future) == key and still_selected(future)
                ]
                resolved_pools[key].clear()
                print(
                    f"  Skipping remaining quota candidates in work={candidate.work_id}: "
                    f"{len(remaining)}"
                )
                for future in remaining:
                    if metrics is not None:
                        metrics.record_local_skip(future, reason=reason)
                    _execution_event(
                        args, "candidate_finished", key=getattr(future, "discovery_key", None),
                        item_id=future.item_id, source_id=future.source_id,
                        resource=future.quota_resource, result="skipped",
                        reason=reason, resource_consumed=False,
                    )
            continue_after_candidate = True
        except CandidateExecutionError as exc:
            continue_after_candidate = not grant_only and exc.can_continue_batch
            if not continue_after_candidate:
                primary_error = exc
            if grant_report is not None:
                grant_report.failure(candidate, exc)
            root = _candidate_failure_root(exc)
            if metrics is not None:
                metrics.finish_candidate(
                    result="failed",
                    stop_reason=_candidate_failure_reason(exc),
                    resource_consumed=getattr(exc, "resource_consumed", None),
                    error_type=type(root).__name__,
                    error_message=str(root)[:4000] or None,
                    crawl_run_id=exc.crawl_run_id,
                    diagnostics_dir=exc.diagnostics_dir,
                )
            print(
                "FAILED (continuing batch):" if continue_after_candidate
                else "FAILED (stopping batch):",
                file=sys.stderr,
            )
            print(f"  item={candidate.item_id}", file=sys.stderr)
            print(f"  source={candidate.source_id}", file=sys.stderr)
            print(f"  error={exc}", file=sys.stderr)
            _execution_event(
                args, "candidate_finished", key=getattr(candidate, "discovery_key", None),
                item_id=candidate.item_id, source_id=candidate.source_id,
                resource=candidate.quota_resource, result=_candidate_event_result(
                    candidate, "failed", getattr(exc, "resource_consumed", None)
                ),
                reason=_candidate_failure_reason(exc), error_type=type(root).__name__,
                resource_consumed=getattr(exc, "resource_consumed", None),
            )
            consumption_note = _resource_consumption_failure_note(candidate, exc)
            if consumption_note is not None:
                print(consumption_note, file=sys.stderr)
            if not continue_after_candidate:
                raise
            failed_item_ids.add(candidate.item_id)
            if exc.stop_resource_pass:
                continue_after_candidate = False
                print("  Stopping this resource pass after confirmed consumption.")
                return attempts, False
        except BaseException as exc:
            primary_error = exc
            if grant_report is not None:
                grant_report.failure(candidate, exc)
            if metrics is not None:
                access_stop = getattr(exc, "access_stop", None)
                metrics.finish_candidate(
                    result="failed",
                    resource_consumed=getattr(exc, "resource_consumed", None),
                    stop_reason=(
                        getattr(access_stop, "reason", None)
                        or getattr(exc, "reason", None)
                        or type(exc).__name__
                    ),
                    error_type=type(exc).__name__,
                    error_message=str(exc)[:4000] or None,
                )
            print("FAILED:", file=sys.stderr)
            print(f"  item={candidate.item_id}", file=sys.stderr)
            print(f"  source={candidate.source_id}", file=sys.stderr)
            print(f"  strategy={candidate.access_strategy}", file=sys.stderr)
            print(f"  error={exc}", file=sys.stderr)
            _execution_event(
                args, "candidate_finished", key=getattr(candidate, "discovery_key", None),
                item_id=candidate.item_id, source_id=candidate.source_id,
                resource=candidate.quota_resource, result=_candidate_event_result(
                    candidate, "failed", getattr(exc, "resource_consumed", None)
                ),
                reason=getattr(exc, "reason", None) or type(exc).__name__,
                error_type=type(exc).__name__,
                resource_consumed=getattr(exc, "resource_consumed", None),
            )
            consumption_note = _resource_consumption_failure_note(candidate, exc)
            if consumption_note is not None:
                print(consumption_note, file=sys.stderr)
            if args.keep_open:
                print("Browser is open. Press Enter here to disconnect.")
                await asyncio.to_thread(input)
            if isinstance(exc, BatchExecutionError):
                raise
            raise BatchExecutionError(str(exc)) from exc
        finally:
            try:
                if page is not None and prepared_access is None:
                    await _best_effort_cleanup(session.close_page(page))
                if contacted_site and continue_after_candidate:
                    if grant_only:
                        has_future_access = any(
                            executor.grant_only_skip_reason(future)
                            is None
                            for future in candidates[index:]
                        )
                        if attempt_limit is not None and attempts >= attempt_limit:
                            has_future_access = False
                    else:
                        has_future_access = any(
                            not getattr(future, "local_completion", False) and still_selected(future)
                            for future in candidates[index:]
                        )
                    if has_future_access:
                        await asyncio.sleep(inter_candidate_delay_ms / 1000)
            except (KeyboardInterrupt, asyncio.CancelledError) as exc:
                if primary_error is not None:
                    pass
                else:
                    interruption = BatchInterruptedError(
                        f"Batch interrupted while finishing item={candidate.item_id}, "
                        f"source={candidate.source_id}"
                    )
                    if metrics is not None:
                        metrics.finish_candidate(
                            result="failed",
                            stop_reason="interrupted",
                            error_type="BatchInterruptedError",
                            error_message=str(interruption),
                        )
                    print("  Batch interrupted by user.", file=sys.stderr)
                    raise interruption from exc
    return attempts, True


async def _execute_quota_discovery_refreshes(
    args, session, executor, planner, refresh, *, policy, metrics, grant_report=None,
) -> None:
    """Recover skipped quota slots after all original Pages/borrowed guards close."""

    pending = tuple(refresh.pending.values())
    refresh.pending.clear()
    if not pending:
        return
    settings = executor.runtime_settings

    async def discover(target):
        _execution_checkpoint(args)
        await asyncio.sleep(settings.discovery_inter_target_delay_ms / 1000)
        _execution_checkpoint(args)
        print(f"Quota access changed: Full Discovery key={target.key} (once per Work)")
        _execution_event(args, "quota_discovery_refresh_started", key=target.key, phase="discovery")
        page = await session.new_page()
        guard = None
        stop = monitor = None
        owner = asyncio.current_task()
        assert owner is not None
        monitor_errors: list[BaseException] = []
        monitor_cancelled_owner = False

        async def watch_access_and_cancel():
            nonlocal monitor_cancelled_owner
            while True:
                try:
                    _execution_checkpoint(args)
                    guard.raise_if_stopped()
                except BaseException as exc:  # noqa: BLE001 - forward to the Catalog-owning Task
                    monitor_errors.append(exc)
                    monitor_cancelled_owner = True
                    owner.cancel()
                    return
                await asyncio.wait({stop}, timeout=0.25)

        try:
            adapter = executor.adapters.create(target.site)
            guard = AccessGuard.from_profile(
                site=target.site, profile=adapter.get_access_profile(),
                stop_on_http_403=settings.stop_on_http_403,
                stop_on_http_429=settings.stop_on_http_429,
                stop_on_challenge=settings.stop_on_challenge,
                stop_on_captcha=settings.stop_on_captcha,
                event_sink=metrics.record_access_event,
            )
            guard.start(page)
            stop = asyncio.create_task(guard.wait_for_stop())
            monitor = asyncio.create_task(watch_access_and_cancel())
            try:
                # DiscoveryService re-enters the caller's task-owned Catalog
                # lock. Keep its Catalog writes in this Task, and monitor only
                # access/cancellation in background Tasks.
                async with asyncio.timeout(FULL_DISCOVERY_TIMEOUT_SECONDS) as deadline:
                    result = await DiscoveryService(
                        executor.catalog, _discovery_registry(), watchlist=executor.watchlist
                    ).discover(page, target, "full")
                    guard.raise_if_stopped()
                    if monitor_errors:
                        raise monitor_errors[0]
                    await guard.check_page(page)
                    _execution_checkpoint(args)
                if deadline.expired():
                    raise DiscoveryIncompleteError("Quota recovery Full Discovery timed out")
            except TimeoutError as exc:
                guard.raise_if_stopped()
                raise DiscoveryIncompleteError("Quota recovery Full Discovery timed out") from exc
            except asyncio.CancelledError:
                guard.raise_if_stopped()
                if monitor_errors:
                    raise monitor_errors[0]
                raise
            _execution_event(
                args, "quota_discovery_refresh_finished", key=target.key, phase="discovery",
                payload={"complete": result.complete, "observed": result.observed_count},
            )
            return result
        finally:
            if monitor_cancelled_owner:
                owner.uncancel()
            for task in (monitor, stop):
                if task is not None and not task.done():
                    task.cancel()
            try:
                tasks = [task for task in (monitor, stop) if task is not None]
                if tasks:
                    _done, unfinished = await asyncio.wait(tasks, timeout=5)
                    if unfinished:
                        raise BatchExecutionError("Quota Discovery operation did not stop during cleanup")
                    await asyncio.gather(*tasks, return_exceptions=True)
            finally:
                try:
                    if guard is not None and not await _best_effort_cleanup(guard.close()):
                        raise BatchExecutionError("Quota Discovery guard cleanup failed")
                finally:
                    if not await _best_effort_cleanup(session.close_page(page)):
                        raise BatchExecutionError("Quota Discovery Page cleanup failed")

    for original in pending:
        _execution_checkpoint(args)
        target = await refresh.refresh(original, discover)
        if target is None:
            print(f"  Quota recovery skipped work={original.work_id}: {refresh.last_skip_reason}")
            _execution_event(
                args, "quota_discovery_refresh_skipped", key=original.discovery_key,
                reason=refresh.last_skip_reason, phase="discovery",
            )
            continue
        grant_only = getattr(args, "grant_only", None) is not None
        options = {"quota_resource": original.quota_resource}
        if grant_only:
            options["output_mode"] = "grant_only"
        plan = planner.plan(
            site=original.site, selected_keys=(target.key,),
            excluded_item_ids=getattr(args, "failed_item_ids", ()) if not grant_only else (),
            allow_quota_access=getattr(args, "allow_quota_access", False),
            **options,
        )
        candidates = [
            candidate for candidate in plan.candidates
            if candidate.work_id == original.work_id and candidate.discovery_key == target.key
            and candidate.source_id != original.source_id and candidate.item_id != original.item_id
            and candidate.access_strategy == "quota" and candidate.consumes_quota
            and candidate.quota_resource == original.quota_resource
        ]
        if not candidates:
            print(f"  No remaining quota candidate for key={target.key}")
            continue
        phase = f"quota-refresh:{original.quota_resource}"
        confirmed = []
        if _policy_defers_quota_access(policy):
            await _execute_deferred_grants(
                args, session, executor, candidates, resource=original.quota_resource,
                inter_candidate_delay_ms=settings.inter_candidate_delay_ms,
                metrics=metrics, report=grant_report, attempt_limit=1,
                confirmed_grants=confirmed, phase=phase,
                selected_keys=frozenset((target.key,)),
            )
            if not grant_only and confirmed:
                ids = {candidate.source_id for candidate in confirmed}
                direct = [candidate for candidate in _planner_plan(planner, args).candidates
                          if candidate.source_id in ids and candidate.access_strategy == "direct"]
                await _execute_batch_candidates(
                    args, session, executor, direct, phase=phase + ":capture", metrics=metrics,
                    inter_candidate_delay_ms=settings.inter_candidate_delay_ms,
                )
        else:
            resolve = getattr(
                policy, "resolve_grant_only_per_work" if grant_only else "resolve_batch_quota_per_work",
                lambda resource=None: False,
            )(original.quota_resource)
            execute = _execute_work_grants if grant_only and resolve else _execute_batch_candidates
            options = {} if execute is _execute_work_grants else {"resolve_quota_per_work": resolve}
            await execute(
                args, session, executor, candidates, phase=phase, metrics=metrics,
                grant_only=grant_only, attempt_limit=1,
                inter_candidate_delay_ms=settings.inter_candidate_delay_ms,
                delay_before_first_ms=settings.inter_candidate_delay_ms, **options,
            )


def main() -> None:
    parser = _parser()
    args = parser.parse_args()
    if args.command == "discover" and (args.all or args.site is not None) and args.keep_open:
        parser.error("discover --all/--site cannot be combined with --keep-open")
    try:
        if args.command == "probe":
            asyncio.run(_run_probe(args))
        elif args.command == "crawl":
            asyncio.run(_run_crawl(args))
        elif args.command == "discover":
            asyncio.run(_run_discover(args))
        elif args.command == "episode-list":
            asyncio.run(_run_episode_list(args))
        elif args.command == "login":
            asyncio.run(_run_login(args))
        elif args.command == "watch":
            _run_watch(args)
        elif args.command == "catalog":
            _run_catalog(args)
        elif args.command == "work":
            _run_work(args)
        elif args.command == "batch":
            if args.batch_action == "plan":
                _run_batch_plan(args)
            elif args.batch_action == "run":
                asyncio.run(_run_batch_run(args))
    except WatchlistError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    except ScopeReconciliationError as exc:
        print(f"Scope sync error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    except (CatalogError, CatalogJobLockError, WorkDeletionGateError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    except WorkDeletionApplyError as exc:
        print(f"Error: {exc.diagnostic_message()}", file=sys.stderr)
        raise SystemExit(2) from exc
    except BatchPlanningError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    except BatchInterruptedError as exc:
        print(f"Interrupted: {exc}", file=sys.stderr)
        raise SystemExit(130) from exc
    except BatchExecutionError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    except AccessStopError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    except DiscoveryAllError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    except EpisodeListError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
