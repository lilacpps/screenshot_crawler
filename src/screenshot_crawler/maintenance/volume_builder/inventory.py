"""Bind the Work's acquisition order to successful, owned archive inputs."""

from __future__ import annotations

import hashlib
import json
import re
import stat
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from screenshot_crawler.archive_order import (
    ArchiveOrderPlanningError,
    build_work_archive_position_plan,
)
from screenshot_crawler.batch.naming import (
    archive_position_prefix,
    catalog_archive_stem,
    collision_source_ids,
)
from screenshot_crawler.catalog.models import Artifact, CrawlRun, Item, Source, Work
from screenshot_crawler.catalog.service import CatalogService
from screenshot_crawler.watchlist.fingerprints import (
    target_scope_fingerprint,
    work_definition_fingerprint,
    work_scope_fingerprint,
)
from screenshot_crawler.watchlist.service import WatchlistService

from .reference_sources import acquisition_listing

IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp"})


class FinalizationError(ValueError):
    """A Work or its proposed output cannot safely be finalized."""


class FinalizationCancelled(FinalizationError):
    """Cancellation before the publish transaction."""


class FinalizationStale(FinalizationError):
    """The approved preview must be rebuilt before use."""


@dataclass(frozen=True, slots=True)
class InputArchive:
    item: Item
    source: Source
    position: int | None
    kind: str
    volume: int | None
    status: str
    issue: str
    run: CrawlRun | None = None
    artifact: Artifact | None = None
    path: Path | None = None
    page_count: int | None = None
    file_state: tuple[int, int, int] | None = None

    @property
    def needs_classification(self) -> bool:
        return self.kind == "unknown" or (self.kind == "volume" and self.volume is None)


@dataclass(frozen=True, slots=True)
class InputInventory:
    work: Work
    rows: tuple[InputArchive, ...]
    blockers: tuple[str, ...]
    revision: str
    layout_revision: str
    piccoma_urls: tuple[str, ...]
    source_reference_urls: tuple[tuple[str, str], ...] = ()
    listing_checks: tuple[tuple[str, str | None, str | None], ...] = ()


def digest(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def path_key(path: Path) -> str:
    return str(path.resolve()).casefold()


def checked_path(path: Path) -> Path:
    """Reject existing symlinks/junctions before canonicalizing a path."""
    path = path.absolute()
    for part in (*reversed(path.parents), path):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise FinalizationError(f"リンクまたは再解析ポイント: {part}")
    return path.resolve()


def file_state(path: Path) -> tuple[int, int, int]:
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise FinalizationError(f"通常の単独ファイルではありません: {path}")
    return info.st_size, info.st_mtime_ns, info.st_ino


def _physical_volume(item: Item) -> int | None:
    numbers: set[int] = set()
    for value in (item.order_key, item.order_label):
        match = re.fullmatch(
            r"(?:第\s*)?([0-9]{1,5})(?:\s*巻)?",
            unicodedata.normalize("NFKC", value or "").strip(),
        )
        if match:
            numbers.add(int(match[1]))
    if len(numbers) == 1 and min(numbers) > 0:
        return numbers.pop()
    return None


def _read_archive(
    row: InputArchive,
    matches: list[tuple[CrawlRun, Artifact]],
    aliases: dict[str, list[int]],
    library_root: Path,
    expected_stem: str | None,
    check: Callable[[], None] | None,
) -> InputArchive:
    if row.status == "excluded":
        return row
    if not matches:
        if row.item.status == "external":
            return replace(row, status="unavailable", issue="外部所蔵のZIPを確認できません")
        if row.item.status == "completed":
            return replace(row, status="invalid", issue="取得済みItemの成功ZIPが見つかりません")
        return replace(row, status="unavailable", issue="未取得")
    latest_id = max(run.id for run, _ in matches)
    current = [(run, artifact) for run, artifact in matches if run.id == latest_id]
    if len(current) != 1:
        return replace(row, status="invalid", issue="最新成功RunのZIPが複数あります")
    run, artifact = current[0]
    row = replace(row, run=run, artifact=artifact)
    if (
        run.item_id != row.item.id or artifact.item_id != row.item.id
        or run.site_snapshot != row.source.site
        or run.external_id_snapshot != row.source.external_id
        or row.item.status not in {"completed", "external"}
    ):
        return replace(row, status="invalid", issue="Item・Source・Run・Artifactの所有証明が一致しません")
    if artifact.storage_backend != "filesystem" or not artifact.locator:
        return replace(row, status="invalid", issue="ローカルZIPを確認できません")
    locator = Path(artifact.locator)
    row = replace(row, path=locator)
    if artifact.state != "present":
        return replace(row, status="invalid", issue=f"現役ZIPの状態を確認してください ({artifact.state})")
    try:
        path = checked_path(locator)
        if not path.is_relative_to(library_root):
            raise FinalizationError("ZIPが入力ライブラリの外にあります")
        if aliases.get(path_key(path)) != [artifact.id]:
            raise FinalizationError("ZIPのパスを別のArtifactも参照しています")
        if expected_stem is None or path.name.casefold() != (expected_stem + ".zip").casefold():
            raise FinalizationError("採番が現在の計画と一致しません。renumberのプレビューを確認してください")
        state = file_state(path)
        with path.open("rb") as stream:
            if check is None:
                sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
            else:
                value = hashlib.sha256()
                while chunk := stream.read(1024 * 1024):
                    check()
                    value.update(chunk)
                sha256 = value.hexdigest()
        if state[0] != artifact.byte_size or sha256 != artifact.sha256.lower():
            raise FinalizationError("ZIPのサイズまたはSHA-256がCatalogと一致しません")
        with ZipFile(path) as archive:
            count = sum(Path(member.filename).suffix.lower() in IMAGE_SUFFIXES
                        for member in archive.infolist())
        if not count or (run.page_count is not None and count != run.page_count):
            raise FinalizationError("成功RunとZIPのページ数が一致しません")
        if file_state(path) != state:
            raise FinalizationError("確認中にZIPが変わりました")
    except FinalizationCancelled:
        raise
    except (BadZipFile, OSError, RuntimeError, ValueError) as exc:
        return replace(row, status="invalid", issue=str(exc))
    return replace(row, status="ready", path=path, page_count=count, file_state=state)


def read_inventory(
    catalog_path: Path,
    watchlist_path: Path,
    library_root: Path,
    work_key: str,
    *,
    check: Callable[[], None] | None = None,
) -> InputInventory:
    catalog = CatalogService(catalog_path)
    library_root = checked_path(library_root)
    document = WatchlistService(watchlist_path).read_document(require_file=True)
    if document.is_archived(work_key):
        raise FinalizationError(f"Archived Work: {work_key}")
    work_targets = tuple(target for target in document.targets if target.work_key == work_key)
    works, items, sources, _ = catalog.read_works_items_sources_and_targets()
    work = next((value for value in works if value.work_key == work_key), None)
    if work is None or not work_targets:
        raise FinalizationError("CatalogとWatchlistに同じwork_keyが必要です")
    item_by_id = {item.id: item for item in items if item.work_id == work.id}
    owned = tuple(source for source in sources if source.item_id in item_by_id)
    by_key = {target.key: target for target in work_targets}
    scope = catalog.read_acquisition_scope_snapshot(work_key, discovery_keys=tuple(by_key))
    if scope is None or scope.work_id != work.id or scope.sources != owned:
        raise FinalizationError("確認中にCatalogが変わりました")

    blockers: list[str] = []
    if any(
        value.work_key != work_key
        or value.source.discovery_key not in by_key
        or value.source.site != by_key[value.source.discovery_key].site
        for value in scope.key_sources
    ):
        blockers.append("Watchlist keyが別のWorkまたはサイトのSourceを参照しています")
    if scope.sync is not None and (
        scope.sync.definition_fingerprint != work_definition_fingerprint(work_targets)
        or scope.sync.status != "synced"
    ):
        blockers.append("現在の取得範囲をscope-syncで確認してください")
    proofs = {evidence.discovery_key: evidence for evidence in scope.inventory_evidence}
    for target in work_targets:
        if target.discovery_scope is None:
            continue
        proof = proofs.get(target.key)
        if proof is None or proof.scope_fingerprint != target_scope_fingerprint(target):
            blockers.append(f"{target.key}: 取得範囲の一覧証拠を更新してください")
            continue
        expected = {row.external_id for row in proof.positions if row.in_scope}
        actual = {source.external_id for source in owned
                  if source.discovery_key == target.key and source.acquisition_enabled}
        if expected != actual:
            blockers.append(f"{target.key}: 一覧証拠と取得担当が一致しません")
    active = [source for source in owned if source.acquisition_enabled]
    if any(source.discovery_key not in by_key for source in active):
        blockers.append("Watchlistの担当keyを確認できないSourceがあります")
    if len({source.item_id for source in active}) != len(active):
        blockers.append("同一Itemの取得担当Sourceが複数あります")
    if item_by_id.keys() - {source.item_id for source in owned}:
        blockers.append("Sourceを確認できないItemがあります")

    positions: dict[int, int | None] = {source.id: source.display_position for source in active}
    try:
        order = build_work_archive_position_plan(
            work, work_targets, item_by_id.values(), owned, provisional=False,
        )
        if order is not None:
            positions = dict(order.positions_by_source_id)
        elif len({source.discovery_key for source in active}) > 1:
            blockers.append("複数keyの通し順をarchive_orderまたはarchive_segmentsで指定してください")
    except ArchiveOrderPlanningError as exc:
        blockers.append(str(exc))
    if (set(positions) != {source.id for source in active}
            or any(value is None or value < 1 for value in positions.values())
            or len(set(positions.values())) != len(positions)):
        blockers.append("一意の取得順を確認できません。Catalogの位置とrenumberを確認してください")

    archives: dict[int, list[tuple[CrawlRun, Artifact]]] = defaultdict(list)
    for run, artifact in catalog.read_work_archive_artifacts(work_key):
        archives[run.source_id].append((run, artifact))
    aliases: dict[str, list[int]] = defaultdict(list)
    for artifact in catalog.read_all_archive_references():
        if artifact.storage_backend == "filesystem" and artifact.locator:
            aliases[path_key(Path(artifact.locator))].append(artifact.id)
    collisions = set()
    for site in {source.site for source in active}:
        collisions.update(collision_source_ids(
            works, items, (source for source in sources if source.site == site),
        ))

    rows: list[InputArchive] = []
    for source in owned:
        if check is not None:
            check()
        item = item_by_id[source.item_id]
        kind = {"book": "volume", "volume": "volume", "episode": "episode"}.get(
            item.kind, "unknown",
        )
        row = InputArchive(
            item, source, positions.get(source.id), kind,
            _physical_volume(item) if kind == "volume" else None,
            "unavailable" if source.acquisition_enabled else "excluded",
            "" if source.acquisition_enabled else "取得担当外",
        )
        expected_stem = None
        if row.position is not None and archive_position_prefix(row.position):
            expected_stem = catalog_archive_stem(
                work, item, source, archive_position=row.position,
                artifact_disambiguator=(
                    f"{source.site}-{source.external_id}" if source.id in collisions else None
                ),
            )
        rows.append(_read_archive(row, archives[source.id], aliases, library_root, expected_stem, check))
    rows.sort(key=lambda row: (row.position is None, row.position or 0, row.source.id))
    if not active:
        blockers.append("取得担当の入力がありません")
    identity = {
        "catalog": str(catalog_path.resolve()),
        "watchlist": str(watchlist_path.resolve()),
        "work": (work.id, work.work_key, work.created_at, work.title, work.author, work.genre),
        "scope": work_scope_fingerprint(work_targets),
    }
    layout_revision = digest({
        **identity,
        "rows": [
            (
                row.item.id, row.item.created_at, row.item.order_label, row.item.item_title,
                row.source.id, row.source.created_at, row.source.site, row.source.external_id,
                row.source.discovery_key, row.position, row.source.acquisition_enabled,
                row.kind, row.volume,
            )
            for row in rows
        ],
    })
    revision = digest({
        **identity,
        "rows": [
            (
                asdict(row.item), row.source.id, row.source.created_at, row.source.site,
                row.source.external_id, row.source.discovery_key, row.source.display_position,
                row.position, row.status, row.source.acquisition_enabled,
                asdict(row.run) if row.run else None, asdict(row.artifact) if row.artifact else None,
                row.path, row.file_state, row.page_count,
            )
            for row in rows
        ],
        "blockers": blockers,
    })
    # Successful episode ZIPs define the acquisition references in input order.
    source_reference_urls = tuple(dict.fromkeys(
        listing
        for row in rows
        if row.status == "ready" and row.kind == "episode"
        and (target := by_key.get(row.source.discovery_key)) is not None
        and row.source.site == target.site
        and (listing := acquisition_listing(target.site, target.url, row.source.external_id)) is not None
    ))
    listing_checks = tuple(
        (target.key,
         max((source.last_seen_at for source in owned
              if source.discovery_key == target.key and source.last_seen_at), default=None),
         proofs[target.key].completed_at
         if target.key in proofs and proofs[target.key].scope_fingerprint == target_scope_fingerprint(target)
         else None)
        for target in work_targets
    )
    return InputInventory(
        work, tuple(rows), tuple(blockers), revision, layout_revision,
        tuple(target.url for target in work_targets if target.site == "piccoma"),
        source_reference_urls,
        listing_checks,
    )
