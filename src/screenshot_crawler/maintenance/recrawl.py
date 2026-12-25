"""Inspect completed Catalog archives and optionally prepare safe re-crawls.

The scan is deliberately Catalog-driven: Discovery is never called, and the
selected current archive is the newest successful archive artifact for the
selected source.  Applying a result only moves an existing archive into the
backup tree, updates that artifact, and returns the Item to ``pending``.
"""

from __future__ import annotations

import re
import stat
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path, PurePosixPath

from screenshot_crawler.catalog import Artifact, CatalogService, CrawlRun, Item, Source, Work
from screenshot_crawler.maintenance.volume_builder.inventory import (
    FinalizationCancelled,
    checked_path,
    digest,
    file_state,
    path_key,
)
from screenshot_crawler.maintenance.volume_builder.packaging import archive_hash, page_members
from screenshot_crawler.watchlist.fingerprints import (
    target_scope_fingerprint,
    work_definition_fingerprint,
    work_scope_fingerprint,
)
from screenshot_crawler.watchlist.service import WatchlistService


class ArchiveClassification(StrEnum):
    """Site-neutral archive health classifications."""

    PREFERRED_ONLY = "PREFERRED_ONLY"
    FALLBACK_INCLUDED = "FALLBACK_INCLUDED"
    UNEXPECTED_FORMAT = "UNEXPECTED_FORMAT"
    BROKEN = "BROKEN"
    MISSING = "MISSING"
    AMBIGUOUS_ARTIFACT = "AMBIGUOUS_ARTIFACT"
    UNKNOWN = "UNKNOWN"


# Short aliases make the public constants convenient for callers and tests
# without introducing site-specific classification names.
PREFERRED_ONLY = ArchiveClassification.PREFERRED_ONLY
FALLBACK_INCLUDED = ArchiveClassification.FALLBACK_INCLUDED
UNEXPECTED_FORMAT = ArchiveClassification.UNEXPECTED_FORMAT
BROKEN = ArchiveClassification.BROKEN
MISSING = ArchiveClassification.MISSING
AMBIGUOUS_ARTIFACT = ArchiveClassification.AMBIGUOUS_ARTIFACT
CATALOG_FINGERPRINT_MISMATCH = "archive size or SHA-256 conflicts with Catalog"


def _normalize_extension(value: str) -> str:
    extension = value.lower().strip()
    return extension if extension.startswith(".") else f".{extension}"


@dataclass(frozen=True, slots=True)
class ArchivePolicy:
    """The preferred and known fallback page formats for one site."""

    preferred_extensions: frozenset[str]
    fallback_extensions: frozenset[str]
    # This is a classification exception, not a change to the capture policy.
    allowed_head_png_pages: int = 0
    allowed_tail_png_pages: int = 0

    def __post_init__(self) -> None:
        preferred = frozenset(_normalize_extension(value) for value in self.preferred_extensions)
        fallback = frozenset(_normalize_extension(value) for value in self.fallback_extensions)
        if preferred & fallback:
            raise ValueError("preferred and fallback extensions must be disjoint")
        object.__setattr__(self, "preferred_extensions", preferred)
        object.__setattr__(self, "fallback_extensions", fallback)


# These are the only policies backed by the current production capture
# implementations and their site notes.  New sites must be added explicitly;
# an unknown site is never treated as JPEG or any other guessed default.
SITE_ARCHIVE_POLICIES: dict[str, ArchivePolicy] = {
    "bookwalker": ArchivePolicy(
        preferred_extensions=frozenset({".jpg", ".jpeg"}),
        fallback_extensions=frozenset({".png", ".webp"}),
        # Accepted PNG positions are an archive recrawl policy, independent
        # of whether capture can identify a terminal notice/logo.
        allowed_head_png_pages=0,
        allowed_tail_png_pages=5,
    ),
    "comicdays": ArchivePolicy(
        preferred_extensions=frozenset({".jpg", ".jpeg"}),
        fallback_extensions=frozenset({".png"}),
    ),
    "jumpplus": ArchivePolicy(
        preferred_extensions=frozenset({".jpg", ".jpeg"}),
        fallback_extensions=frozenset({".png"}),
    ),
    "ebookjapan": ArchivePolicy(
        # A PNG at any position, including the cover or ending, needs recrawl.
        preferred_extensions=frozenset({".webp"}),
        fallback_extensions=frozenset({".png"}),
    ),
    "mangaone": ArchivePolicy(
        preferred_extensions=frozenset({".webp"}),
        fallback_extensions=frozenset({".png"}),
    ),
    "piccoma": ArchivePolicy(
        # Native replay prefers lossless WebP; codec/rendered fallbacks remain PNG.
        preferred_extensions=frozenset({".webp"}),
        fallback_extensions=frozenset({".png"}),
    ),
    "championcross": ArchivePolicy(
        preferred_extensions=frozenset({".webp"}),
        fallback_extensions=frozenset({".png"}),
    ),
    "mangapark": ArchivePolicy(
        preferred_extensions=frozenset({".webp"}),
        fallback_extensions=frozenset({".png"}),
    ),
    "hanayume": ArchivePolicy(
        # PNG can also be a native-size codec fallback; this classifies format, not fidelity.
        preferred_extensions=frozenset({".webp"}),
        fallback_extensions=frozenset({".png"}),
    ),
    "younganimal": ArchivePolicy(
        # Rendered and native codec-fallback PNGs both match this format policy.
        preferred_extensions=frozenset({".webp"}),
        fallback_extensions=frozenset({".png"}),
    ),
    "yanmaga": ArchivePolicy(
        preferred_extensions=frozenset({".webp"}),
        fallback_extensions=frozenset({".png"}),
    ),
    "magapoke": ArchivePolicy(
        preferred_extensions=frozenset({".jpg", ".jpeg"}),
        fallback_extensions=frozenset({".png"}),
    ),
    "comicfuz": ArchivePolicy(frozenset({".jpg", ".jpeg"}), frozenset({".png"})),
    "kadocomi": ArchivePolicy(frozenset({".webp"}), frozenset()),
    "herosweb": ArchivePolicy(frozenset({".webp"}), frozenset({".png"})),
    "zeblack": ArchivePolicy(frozenset({".jpg", ".jpeg", ".webp"}), frozenset({".png"})),
}

# Files with these extensions are treated as page candidates, even though
# they are not accepted by any current policy.  This lets a GIF/BMP/etc. be
# reported as UNEXPECTED_FORMAT instead of silently ignored.  Unknown root
# files are also conservative unexpected entries below.
_COMMON_IMAGE_EXTENSIONS = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".avif", ".jxl", ".heic", ".heif"}
)
_IGNORED_METADATA_NAMES = frozenset({"__macosx", "thumbs.db", ".ds_store"})
_MAX_MEMBERS = 25_000
_MAX_MEMBER_BYTES = 128 * 1024**2
_MAX_ZIP_BYTES = 32 * 1024**3


class PrepareRecrawlError(RuntimeError):
    """Base error for scan/apply configuration and Catalog failures."""


class UnsupportedArchivePolicyError(PrepareRecrawlError):
    """Raised when an explicitly requested site has no capture policy."""


@dataclass(frozen=True, slots=True)
class ArchiveInspection:
    classification: ArchiveClassification
    preferred_count: int = 0
    fallback_count: int = 0
    unexpected_count: int = 0
    reason: str | None = None
    allowed_fallback_count: int = 0
    page_count: int = 0
    extension_counts: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class ScanResult:
    work: Work
    item: Item
    site: str | None
    classification: ArchiveClassification
    artifact: Artifact | None = None
    run: CrawlRun | None = None
    inspection: ArchiveInspection | None = None
    candidate_artifacts: tuple[Artifact, ...] = ()
    reason: str | None = None
    source: Source | None = None
    sha256: str | None = None
    scope_revision: str = ""
    policy_revision: str = ""
    mismatched_file_state: tuple[int, int, int] | None = None

    @property
    def archive_locator(self) -> str | None:
        if self.artifact is not None:
            return self.artifact.locator
        locators = [artifact.locator for artifact in self.candidate_artifacts if artifact.locator]
        return ", ".join(locators) if locators else None


@dataclass(frozen=True, slots=True)
class ScanReport:
    results: tuple[ScanResult, ...]
    scanned_completed_items: int
    unsupported_sources: int = 0
    selected_item_ids: tuple[int, ...] = ()
    forced_item_ids: frozenset[int] = frozenset()
    skipped_archived: tuple[str, ...] = ()

    def counts(self) -> Counter[str]:
        counts: Counter[str] = Counter(result.classification.value for result in self.results)
        for classification in ArchiveClassification:
            counts.setdefault(classification.value, 0)
        return counts

    def ignored_missing_count(self, *, ignore_missing: bool) -> int:
        return sum(
            result.classification is ArchiveClassification.MISSING for result in self.results
        ) if ignore_missing else 0

    def problem_results(self, *, ignore_missing: bool) -> tuple[ScanResult, ...]:
        return tuple(
            result
            for result in self.results
            if result.classification is not ArchiveClassification.PREFERRED_ONLY
            and not (
                ignore_missing
                and result.classification is ArchiveClassification.MISSING
            )
        )

    def recrawl_results(self, *, ignore_missing: bool) -> tuple[ScanResult, ...]:
        recrawl = {
            ArchiveClassification.FALLBACK_INCLUDED,
            ArchiveClassification.UNEXPECTED_FORMAT,
            ArchiveClassification.BROKEN,
            ArchiveClassification.MISSING,
        }
        return tuple(
            result
            for result in self.results
            if (result.classification in recrawl or (
                result.classification is ArchiveClassification.PREFERRED_ONLY
                and result.item.id in self.forced_item_ids
            ))
            and not (
                ignore_missing
                and result.classification is ArchiveClassification.MISSING
            )
        )

    def manual_review_results(self) -> tuple[ScanResult, ...]:
        return tuple(
            result
            for result in self.results
            if result.classification in {
                ArchiveClassification.AMBIGUOUS_ARTIFACT, ArchiveClassification.UNKNOWN,
            }
        )


@dataclass(slots=True)
class ApplyReport:
    archives_moved: int = 0
    artifacts_marked_missing: int = 0
    items_returned_pending: int = 0
    skipped_ambiguous: int = 0
    failed: int = 0
    details: list[str] | None = None

    def __post_init__(self) -> None:
        if self.details is None:
            self.details = []


def archive_policy_for_site(site: str) -> ArchivePolicy:
    try:
        return SITE_ARCHIVE_POLICIES[site]
    except KeyError as exc:
        raise UnsupportedArchivePolicyError(f"unsupported archive policy for site={site}") from exc


def _ignored_archive_member(name: str) -> bool:
    parts = [part for part in PurePosixPath(name).parts if part not in {"", "."}]
    if not parts:
        return True
    lowered = [part.lower() for part in parts]
    return "__macosx" in lowered or lowered[-1] in _IGNORED_METADATA_NAMES


def _unexpected_member(name: str) -> bool:
    """Return whether a non-metadata ZIP member violates the image-only root."""

    path = PurePosixPath(name)
    if len(path.parts) != 1:
        return True
    # A regular root file with an unknown suffix is conservatively treated as
    # an unexpected page artifact.  This keeps extra content fail-closed.
    return path.suffix.lower() not in _COMMON_IMAGE_EXTENSIONS


def inspect_archive(
    path: str | Path, policy: ArchivePolicy | None, *, check: Callable[[], None] | None = None,
) -> ArchiveInspection:
    """Inspect a ZIP without extracting or modifying it."""

    archive_path = Path(path)
    if not archive_path.is_file():
        return ArchiveInspection(
            ArchiveClassification.MISSING,
            reason="archive file does not exist",
        )

    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            members = archive.infolist()
            if len(members) > _MAX_MEMBERS or sum(info.file_size for info in members) > _MAX_ZIP_BYTES:
                raise zipfile.BadZipFile("archive exceeds inspection limits")
            seen: set[str] = set()
            for info in members:
                name = info.orig_filename
                normalized = name.rstrip("/").casefold()
                mode = (info.external_attr >> 16) & 0o170000
                if (
                    not normalized or "\\" in name or ":" in name or "\x00" in name
                    or any(part in {"", ".", ".."} for part in normalized.split("/"))
                    or normalized in seen or info.flag_bits & 1
                    or mode not in {0, stat.S_IFREG, stat.S_IFDIR}
                    or info.file_size > _MAX_MEMBER_BYTES
                ):
                    raise zipfile.BadZipFile(f"unsafe or duplicate archive member: {name!r}")
                seen.add(normalized)
                with archive.open(info) as stream:
                    while stream.read(1024**2):
                        if check is not None:
                            check()

            preferred = 0
            fallback = 0
            unexpected = 0
            preferred_names: list[str] = []
            fallback_names: list[str] = []
            extensions: Counter[str] = Counter()
            for info in members:
                if info.is_dir() or info.filename.endswith("/"):
                    continue
                if _ignored_archive_member(info.filename):
                    continue
                extension = PurePosixPath(info.filename).suffix.lower()
                if _unexpected_member(info.filename):
                    unexpected += 1
                    continue
                extensions[extension] += 1
                if policy is None:
                    continue
                if extension in policy.preferred_extensions:
                    preferred += 1
                    preferred_names.append(info.filename)
                elif extension in policy.fallback_extensions:
                    fallback += 1
                    fallback_names.append(info.filename)
                else:
                    unexpected += 1

            total = extensions.total()
            counts = tuple(sorted(extensions.items()))
            if policy is None and total > 0:
                return ArchiveInspection(
                    ArchiveClassification.UNKNOWN, unexpected_count=unexpected,
                    page_count=total, extension_counts=counts, reason="no archive policy for this site",
                )
            if preferred + fallback == 0:
                return ArchiveInspection(
                    ArchiveClassification.UNEXPECTED_FORMAT,
                    preferred_count=preferred,
                    fallback_count=fallback,
                    unexpected_count=unexpected,
                    reason="archive contains no page images",
                    page_count=total,
                    extension_counts=counts,
                )
            # BookWalker accepts only tail PNGs when a JPEG companion exists.
            # Saved page numbers, not ZIP order or terminal-image recognition,
            # define accepted positions. Ambiguous/nonstandard numbering does
            # not receive an exception; PNG-only archives remain fallback.
            allowed_names: set[str] = set()
            if preferred > 0 and (policy.allowed_head_png_pages > 0 or policy.allowed_tail_png_pages > 0):
                page_names = preferred_names + fallback_names
                # Keep the existing unique-cover exception independent of
                # other members' numbering; wider head/tail ranges need the
                # complete canonical numbering proof below.
                stems = Counter(PurePosixPath(name).stem.lower() for name in page_names)
                if policy.allowed_head_png_pages > 0 and stems["page-0001"] == 1:
                    allowed_names.update(name for name in fallback_names if name.lower() == "page-0001.png")
                numbered: dict[int, str] = {}
                for name in page_names:
                    match = re.fullmatch(r"page-([0-9]{4,})", PurePosixPath(name).stem.lower())
                    if match is None:
                        break
                    number = int(match[1])
                    if number < 1 or number in numbered or match[0] != f"page-{number:04d}":
                        break
                    numbered[number] = name
                else:
                    tail = set(sorted(numbered)[-policy.allowed_tail_png_pages:]) if policy.allowed_tail_png_pages > 0 else set()
                    allowed_names.update(
                        name for number, name in numbered.items()
                        if (number <= policy.allowed_head_png_pages or number in tail)
                        and name in fallback_names and PurePosixPath(name).suffix.lower() == ".png"
                    )
            allowed_fallback = len(allowed_names)
            fallback -= allowed_fallback
            if unexpected:
                classification = ArchiveClassification.UNEXPECTED_FORMAT
            elif fallback:
                classification = ArchiveClassification.FALLBACK_INCLUDED
            else:
                classification = ArchiveClassification.PREFERRED_ONLY
            return ArchiveInspection(
                classification,
                preferred_count=preferred,
                fallback_count=fallback,
                allowed_fallback_count=allowed_fallback,
                unexpected_count=unexpected,
                page_count=total,
                extension_counts=counts,
            )
    except FinalizationCancelled:
        raise
    except (zipfile.BadZipFile, OSError, RuntimeError, EOFError, ValueError) as exc:
        return ArchiveInspection(
            ArchiveClassification.BROKEN,
            reason=f"{exc.__class__.__name__}: {exc}",
        )


def _policy_revision(policy: ArchivePolicy | None) -> str:
    return digest((
        2,
        sorted(policy.preferred_extensions) if policy else None,
        sorted(policy.fallback_extensions) if policy else None,
        policy.allowed_head_png_pages if policy else None,
        policy.allowed_tail_png_pages if policy else None,
    ))


def _inspect_candidate(
    result: ScanResult, aliases: dict[str, list[int]], library: Path | None,
    *, check: Callable[[], None] | None, inspect_mismatches: bool,
) -> ScanResult:
    artifact, run, source = result.artifact, result.run, result.source
    assert artifact is not None and run is not None and source is not None
    if (
        run.item_id != result.item.id or artifact.item_id != result.item.id
        or run.site_snapshot != source.site or run.external_id_snapshot != source.external_id
        or artifact.storage_backend != "filesystem" or not artifact.locator
        or artifact.state not in {"present", "missing"}
    ):
        return replace(result, reason="archive ownership or storage is unproven")
    try:
        raw = Path(artifact.locator)
        if ".." in raw.parts:
            raise ValueError("parent traversal in archive locator")
        archive = checked_path(raw)
        if library is not None and not archive.is_relative_to(library):
            raise ValueError("archive is outside the input library")
        if aliases.get(path_key(archive)) != [artifact.id]:
            raise ValueError("archive path is referenced by multiple Artifacts")
        fact = file_state(archive)
        if artifact.state != "present":
            raise ValueError("a missing Artifact unexpectedly has a file")
        sha = archive_hash(archive, check or (lambda: None))
        mismatch = fact[0] != artifact.byte_size or sha != artifact.sha256.lower()
        if mismatch and not inspect_mismatches:
            return replace(result, sha256=sha, reason=CATALOG_FINGERPRINT_MISMATCH)
        policy = SITE_ARCHIVE_POLICIES.get(source.site)
        inspection = (
            inspect_archive(archive, policy) if check is None
            else inspect_archive(archive, policy, check=check)
        )
        if mismatch and inspection.classification not in {BROKEN, MISSING}:
            try:
                with zipfile.ZipFile(archive) as zipped:
                    page_members(zipped, archive, inspection.page_count)
            except (zipfile.BadZipFile, OSError, ValueError) as exc:
                inspection = replace(inspection, classification=BROKEN, reason=str(exc))
        if file_state(archive) != fact:
            raise ValueError("archive changed during inspection")
    except FileNotFoundError:
        return replace(result, classification=MISSING, reason="archive file does not exist")
    except FinalizationCancelled:
        raise
    except (OSError, ValueError) as exc:
        return replace(result, reason=str(exc))
    if inspection.classification not in {BROKEN, MISSING} and (
        not inspection.page_count or run.page_count != inspection.page_count
    ):
        inspection = replace(inspection, classification=BROKEN, reason="ZIP page count conflicts with run")
    if mismatch:
        return replace(
            result, sha256=sha, reason=CATALOG_FINGERPRINT_MISMATCH,
            inspection=inspection, mismatched_file_state=fact,
        )
    return replace(
        result, classification=inspection.classification, reason=inspection.reason,
        sha256=sha, inspection=inspection,
    )


def scan_catalog(
    catalog: CatalogService,
    *,
    site: str | None = None,
    work: str | None = None,
    work_key: str | None = None,
    item_ids: Iterable[int] | None = None,
    force: bool = False,
    watchlist: WatchlistService | None = None,
    library_dir: str | Path | None = None,
    check: Callable[[], None] | None = None,
    inspect_mismatches: bool = False,
) -> ScanReport:
    """Inspect current acquisition ZIPs using read-only Catalog snapshots."""
    for label, selector in (("site", site), ("work", work), ("work-key", work_key)):
        if selector is not None and not selector.strip():
            raise PrepareRecrawlError(f"{label} must be non-empty")
    site = site.strip() if site else None
    work = work.strip() if work else None
    if site and not catalog.path.is_file():
        archive_policy_for_site(site)
    selected_ids = None if item_ids is None else set(item_ids)
    if selected_ids is not None and (not selected_ids or any(
        not isinstance(value, int) or isinstance(value, bool) or value <= 0 for value in selected_ids
    )):
        raise PrepareRecrawlError("item IDs must be non-empty positive integers")
    if force and not selected_ids:
        raise PrepareRecrawlError("--force requires explicit --item-id selection")

    watchlist = watchlist or WatchlistService(catalog.path.parent / "watchlist.yaml")
    document = watchlist.read_document(require_file=True)
    library = checked_path(Path(library_dir)) if library_dir is not None else None
    works, items, sources, _ = catalog.read_works_items_sources_and_targets()
    works_by_id = {row.id: row for row in works}
    items_by_id = {row.id: row for row in items}
    by_item: dict[int, list[Source]] = {}
    sources_by_work: dict[int, list[Source]] = {}
    for source in sources:
        item = items_by_id.get(source.item_id)
        if item is not None:
            by_item.setdefault(item.id, []).append(source)
            sources_by_work.setdefault(item.work_id, []).append(source)

    skipped_archived: set[str] = set()
    selected = []
    for item in items:
        if selected_ids is not None and item.id not in selected_ids:
            continue
        owner = works_by_id[item.work_id]
        if (work is not None and owner.title != work) or (work_key is not None and owner.work_key != work_key):
            continue
        assigned = [source for source in by_item.get(item.id, []) if source.acquisition_enabled]
        relevant = [source for source in assigned if site is None or source.site == site]
        if document.is_archived(owner.work_key):
            if relevant or work_key == owner.work_key:
                skipped_archived.add(owner.work_key)
            continue
        if item.status == "completed" and relevant:
            selected.append((owner, item, assigned, relevant))

    if selected_ids is not None and (missing := selected_ids - {item.id for _, item, _, _ in selected}):
        if skipped_archived:
            raise PrepareRecrawlError("Archived Work: " + ", ".join(sorted(skipped_archived)))
        raise PrepareRecrawlError(
            "item IDs are not completed items in the selected acquisition scope: "
            + ", ".join(str(value) for value in sorted(missing))
        )

    aliases: dict[str, list[int]] = {}
    external_items: set[int] = set()
    references = catalog.read_all_archive_references(include_other_formats=inspect_mismatches) if selected else ()
    for artifact in references:
        if artifact.storage_backend == "filesystem" and artifact.locator:
            aliases.setdefault(path_key(Path(artifact.locator)), []).append(artifact.id)
        if artifact.kind == "archive" and artifact.format == "zip" and artifact.state == "present" and (
            artifact.crawl_run_id is None or artifact.storage_backend != "filesystem"
        ):
            external_items.add(artifact.item_id)
    archives: dict[int, list[tuple[CrawlRun, Artifact]]] = {}
    scope_revisions: dict[int, str] = {}
    scope_failures: set[int] = set()
    target_by_key = {target.key: target for target in document.targets}
    for owner in {record[0] for record in selected}:
        if check is not None:
            check()
        work_targets = tuple(target for target in document.targets if target.work_key == owner.work_key)
        work_sources = sources_by_work[owner.id]
        scope_revisions[owner.id] = digest((
            work_scope_fingerprint(work_targets),
            [(source.id, source.site, source.discovery_key, source.acquisition_enabled) for source in work_sources],
        ))
        for source in work_sources:
            if not source.acquisition_enabled:
                continue
            binding = target_by_key.get(source.discovery_key)
            if (binding is None and work_targets) or (
                binding is not None and (binding.work_key != owner.work_key or binding.site != source.site)
            ):
                scope_failures.add(owner.id)
        if work_targets:
            scope = catalog.read_acquisition_scope_snapshot(
                owner.work_key, discovery_keys=[target.key for target in work_targets],
            )
            if scope is None or tuple(work_sources) != scope.sources:
                scope_failures.add(owner.id)
            else:
                if scope.sync is not None and (
                    scope.sync.status != "synced"
                    or scope.sync.definition_fingerprint != work_definition_fingerprint(work_targets)
                ):
                    scope_failures.add(owner.id)
                for target in work_targets:
                    if target.discovery_scope is None:
                        continue
                    evidence = next((row for row in scope.inventory_evidence if row.discovery_key == target.key), None)
                    current_ids = {
                        source.external_id for source in work_sources
                        if source.discovery_key == target.key and source.acquisition_enabled
                    }
                    if (evidence is None or evidence.scope_fingerprint != target_scope_fingerprint(target)
                            or {row.external_id for row in evidence.positions if row.in_scope} != current_ids):
                        scope_failures.add(owner.id)
        for run, artifact in catalog.read_work_archive_artifacts(owner.work_key):
            archives.setdefault(run.source_id, []).append((run, artifact))

    results: list[ScanResult] = []
    for owner, item, assigned, relevant in selected:
        if check is not None:
            check()
        source = relevant[0]
        base = ScanResult(
            work=owner, item=item, site=source.site, classification=AMBIGUOUS_ARTIFACT,
            source=source, scope_revision=scope_revisions[owner.id],
            policy_revision=_policy_revision(SITE_ARCHIVE_POLICIES.get(source.site)),
        )
        if owner.id in scope_failures:
            results.append(replace(base, reason="current acquisition scope could not be proven"))
            continue
        if item.id in external_items:
            results.append(replace(base, reason="external or unbound archive coverage requires review"))
            continue
        if len(assigned) > 1 or any(
            archives.get(other.id) for other in by_item[item.id] if other.id != source.id
        ):
            results.append(replace(base, reason="multiple current archive candidates or sibling Source history"))
            continue
        current = archives.get(source.id, ())
        if not current:
            results.append(replace(base, classification=MISSING, reason="no successful archive artifact"))
            continue
        latest = max(run.id for run, _ in current)
        latest_rows = [(run, artifact) for run, artifact in current if run.id == latest]
        if len(latest_rows) != 1:
            results.append(replace(base, candidate_artifacts=tuple(row[1] for row in latest_rows),
                                   reason="multiple current archive artifacts"))
            continue
        run, artifact = latest_rows[0]
        results.append(_inspect_candidate(
            replace(base, run=run, artifact=artifact), aliases, library,
            check=check, inspect_mismatches=inspect_mismatches,
        ))

    return ScanReport(
        results=tuple(results),
        scanned_completed_items=len(results),
        unsupported_sources=sum(row.classification is ArchiveClassification.UNKNOWN for row in results),
        selected_item_ids=tuple(sorted(selected_ids)) if selected_ids else (),
        forced_item_ids=frozenset(selected_ids) if force else frozenset(),
        skipped_archived=tuple(sorted(skipped_archived)),
    )


def apply_scan_results(
    catalog: CatalogService, report: ScanReport, *,
    library_dir: str | Path = "output/Books", backup_root: str | Path = "output/reimport-backup",
    timestamp: str | None = None, ignore_missing: bool = False,
    watchlist: WatchlistService | None = None, management_root: str | Path | None = None,
    status_dir: str | Path | None = None,
) -> ApplyReport:
    """Use the same journaled preparation as the interactive review."""

    from screenshot_crawler.maintenance.recrawl_apply import RecrawlPaths, apply_compat

    library = Path(library_dir)
    paths = RecrawlPaths(
        catalog.path,
        watchlist.path if watchlist is not None else catalog.path.parent / "watchlist.yaml",
        library, Path(backup_root),
        Path(status_dir) if status_dir is not None else library.parent / "crawl-status",
        Path(management_root) if management_root is not None else library.parent / "management",
    )
    return apply_compat(paths, report, timestamp=timestamp, ignore_missing=ignore_missing)
