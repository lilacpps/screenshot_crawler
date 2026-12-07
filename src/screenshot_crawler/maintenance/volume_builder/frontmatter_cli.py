"""Independent frontmatter maintenance operations exposed under ``work``."""

import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path

from playwright.async_api import Error as PlaywrightError

from screenshot_crawler.catalog.service import CatalogService
from screenshot_crawler.discovery.service import DiscoveryIncompleteError

from .frontmatter import (
    DEFAULT_MATERIAL_PAGES,
    cleanup_material,
    confirm_local_mapping,
    load_frontmatter_state,
    material_status,
    merge_volume_starts,
    prepare_volume,
    update_mapping,
)
from .frontmatter_reference import read_series, select_product
from .inventory import FinalizationError, InputInventory, read_inventory
from .planner import build_plan
from .storage import load_draft


def add_frontmatter_parser(work_subparsers):
    parser = work_subparsers.add_parser("frontmatter", help="Manage authorized volume frontmatter")
    parser.add_argument("--catalog", type=Path, default=Path("catalog.sqlite"))
    parser.add_argument("--watchlist", type=Path, default=Path("watchlist.yaml"))
    parser.add_argument("--library-root", type=Path, default=Path("output/Books"))
    parser.add_argument("--management", type=Path)
    parser.add_argument("--config", type=Path, default=Path("crawler.yaml"))
    actions = parser.add_subparsers(dest="frontmatter_action", required=True)
    mapping = actions.add_parser("map", help="Preview or explicitly bind a volume")
    mapping.add_argument("work_key")
    mapping.add_argument("volume", type=int)
    mapping.add_argument("--series-url", default="")
    choice = mapping.add_mutually_exclusive_group()
    choice.add_argument("--product")
    choice.add_argument("--local-source")
    choice.add_argument("--clear", action="store_true")
    mapping.add_argument("--confirm", help="Record the title, edition and volume confirmation basis")
    prepare = actions.add_parser("prepare", help="Import ordered local pages for one or more volumes")
    prepare.add_argument("--manifest", type=Path, required=True, help="JSON list of authorized inputs")
    prepare.add_argument("--unprepared-only", action="store_true")
    status = actions.add_parser("status")
    status.add_argument("work_key")
    detect = actions.add_parser("detect", help="Compare and save suggestions for explicit review")
    detect.add_argument("work_key")
    cleanup = actions.add_parser("cleanup")
    cleanup.add_argument("work_key")
    cleanup.add_argument("volume", type=int)
    cleanup.add_argument("generation")
    cleanup.add_argument("--apply", action="store_true", required=True)
    cleanup.add_argument("--invalidate-current", action="store_true")


def read_saved_plan(args, work_key: str):
    inventory = read_inventory(args.catalog, args.watchlist, args.library_root, work_key)
    draft, _, _ = load_draft(args.management, inventory)
    return build_plan(inventory, draft)


async def _map(args, plan, token):
    if args.clear or args.local_source:
        if not args.confirm:
            raise FinalizationError("--confirm で変更の根拠を明示してください")
        entry = (confirm_local_mapping(volume=args.volume, source_label=args.local_source,
                                       confirmation_note=args.confirm) if args.local_source else None)
    else:
        series = await read_series(plan.inventory, args.watchlist, args.config, args.series_url)
        if not args.product:
            return {"series": series.url, "title": series.title,
                    "candidates": [asdict(product) for product in series.candidates(args.volume)]}
        if not args.confirm:
            raise FinalizationError("--confirm で作品・版・実巻を明示確認してください")
        entry = await select_product(plan.inventory, series, args.config, args.volume,
                                     args.product, args.confirm)
    current = read_saved_plan(args, args.work_key)
    if plan.inventory.layout_revision != current.inventory.layout_revision or plan.draft != current.draft:
        raise FinalizationError("公開一覧の確認中に巻設定が変わりました。再確認してください")
    update_mapping(args.management, current, args.volume, entry, token)
    return entry


def _prepare(args):
    entries = json.loads(args.manifest.read_text(encoding="utf-8"))
    if not isinstance(entries, list) or not entries:
        raise FinalizationError("素材準備manifestに1件以上の巻を指定してください")
    seen = set()
    for entry in entries:
        if (not isinstance(entry, dict) or not isinstance(entry.get("authorization"), str)
                or not entry["authorization"].strip()):
            raise FinalizationError("各巻に保存・再利用許諾の根拠が必要です")
        key = (entry["work_key"], entry["volume"])
        if key in seen:
            raise FinalizationError("素材準備manifestに同じWorkの巻が重複しています")
        seen.add(key)
    results = []
    for entry in entries:
        work_key, number = entry["work_key"], entry["volume"]
        try:
            plan = read_saved_plan(args, work_key)
            if args.unprepared_only:
                status = material_status(args.management, work_key, number)
                if status["status"] != "not_prepared" and not status["stale"]:
                    results.append({"work_key": work_key, "volume": number, "skipped": True})
                    continue
            directory = args.manifest.parent / entry["directory"]
            files = [directory / name for name in entry["files"]]
            results.append(prepare_volume(
                args.management, plan, number, directory, authorization=entry["authorization"],
                files=files, count=entry.get("count", DEFAULT_MATERIAL_PAGES), replace=entry.get("replace", False) is True,
            ))
        except (FinalizationError, OSError) as exc:
            results.append({"work_key": work_key, "volume": number, "error": str(exc)})
    return results


def run_frontmatter(args):
    args.management = args.management or args.library_root.parent / "management"
    try:
        action = args.frontmatter_action
        if action == "prepare":
            result = _prepare(args)
        elif action == "cleanup":
            work = CatalogService(args.catalog).find_work(args.work_key)
            if work is None:
                raise FinalizationError("Catalogに指定作品がありません")
            inventory = InputInventory(work, (), (), "", "", ())
            _, token, _ = load_frontmatter_state(args.management, inventory)
            cleanup_material(args.management, inventory, args.volume, args.generation,
                             expected_token=token, invalidate_current=args.invalidate_current)
            result = {"removed": args.generation}
        else:
            plan = read_saved_plan(args, args.work_key)
            state, token, _ = load_frontmatter_state(args.management, plan.inventory)
            if action == "map":
                if args.volume not in merge_volume_starts(plan):
                    raise FinalizationError("保存済みの話統合巻を指定してください")
                result = asyncio.run(_map(args, plan, token))
            elif action == "status":
                result = [{**material_status(args.management, args.work_key, number),
                           "mapping": (state or {}).get("mappings", {}).get(str(number))}
                          for number in merge_volume_starts(plan)]
            elif action == "detect":
                from .frontmatter_review import read_reviews

                result = [{"volume": row.number, "confirmed": row.confirmed, "stale": row.stale,
                           "copy": row.copy, "issue": row.issue,
                           "suggestion": asdict(row.suggestion) if row.suggestion else None}
                          for row in read_reviews(args.management, plan, evaluate=True)]
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if isinstance(result, list) and any("error" in entry for entry in result):
            raise SystemExit(2)
    except (ValueError, KeyError, TypeError, OSError, DiscoveryIncompleteError, PlaywrightError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
