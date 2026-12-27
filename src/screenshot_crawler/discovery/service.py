"""Catalog orchestration for site-neutral Discovery results."""

from __future__ import annotations

import re
from itertools import pairwise
from typing import TYPE_CHECKING

from playwright.async_api import Error as PlaywrightError

from screenshot_crawler.catalog import (
    CatalogService,
    CatalogValidationError,
    ItemInput,
    SourceInput,
    SourceTargetInput,
    WorkInput,
)
from screenshot_crawler.catalog.models import CatalogRecord, Item
from screenshot_crawler.discovery.listing import ListingPreview, ListingRow, listing_digest
from screenshot_crawler.discovery.listing_service import ListingPreviewService
from screenshot_crawler.discovery.models import (
    INCREMENTAL_KNOWN_STREAK_LIMIT,
    DiscoveredRecord,
    DiscoveryMode,
    DiscoveryResult,
    DiscoverySourceSnapshot,
    IncrementalStopDecision,
)
from screenshot_crawler.discovery.registry import DiscoveryAdapterRegistry
from screenshot_crawler.discovery.validation import (
    blocked_discovery_result,
    discovery_capability_error,
)
from screenshot_crawler.maintenance.source_identity import (
    SourceIdentityError,
    SourceIdentityMaintenance,
)
from screenshot_crawler.maintenance.work_deletion_gate import catalog_work_lock
from screenshot_crawler.watchlist.fingerprints import target_scope_fingerprint
from screenshot_crawler.watchlist.service import WatchlistError, WatchlistService

if TYPE_CHECKING:
    from playwright.async_api import Page

    from screenshot_crawler.watchlist.models import WatchlistTarget

_VALID_MODES = frozenset({"full", "incremental"})
_WHITESPACE = re.compile(r"\s+")


class DiscoveryIncompleteError(RuntimeError):
    """Raised by an adapter or Catalog safety boundary when a run is incomplete."""


class DiscoveryService:
    """Run a Discovery adapter and synchronize its results into Catalog v4."""

    def __init__(
        self, catalog: CatalogService, registry: DiscoveryAdapterRegistry, *,
        watchlist: WatchlistService | None = None,
    ) -> None:
        self.catalog = catalog
        self.registry = registry
        self.watchlist = watchlist or WatchlistService(catalog.path.parent / "watchlist.yaml")
        self.listing_previews = ListingPreviewService(registry)

    async def preview_complete_listing(
        self, page: Page, target: WatchlistTarget
    ) -> ListingPreview:
        """Read a site's complete listing without Catalog or Watchlist writes."""

        return await self.listing_previews.preview_complete_listing(page, target)

    async def discover(
        self,
        page: Page,
        target: WatchlistTarget,
        mode: DiscoveryMode | str,
    ) -> DiscoveryResult:
        mode = self._validate_mode(mode)
        if mode == "incremental" and not target.enabled:
            return DiscoveryResult(
                mode=mode,
                target_key=target.key,
                observed_count=0,
                new_count=0,
                known_count=0,
                complete=None,
                stopped_reason="disabled",
                warnings=(),
            )
        with catalog_work_lock(self.catalog.path):
            if self.watchlist.read_document(require_file=True).is_archived(
                target.work_key
            ):
                raise WatchlistError(f"Archived Work: {target.work_key}")
            adapter = self.registry.create(target.site)
            capability_error = discovery_capability_error(adapter, target, mode)
            if capability_error is not None:
                if (
                    mode == "incremental"
                    and getattr(adapter, "supports_incremental_discovery", True) is not True
                ):
                    raise DiscoveryIncompleteError(capability_error)
                return blocked_discovery_result(target, mode, capability_error)
            return await self._discover_locked(page, target, mode, adapter=adapter)

    async def _discover_locked(
        self,
        page: Page,
        target: WatchlistTarget,
        mode: DiscoveryMode | str,
        *,
        adapter=None,
    ) -> DiscoveryResult:
        mode = self._validate_mode(mode)
        if mode == "incremental" and not target.enabled:
            return DiscoveryResult(
                mode=mode,
                target_key=target.key,
                observed_count=0,
                new_count=0,
                known_count=0,
                complete=None,
                stopped_reason="disabled",
                warnings=(),
            )

        if adapter is None:
            adapter = self.registry.create(target.site)
        if target.discovery_scope is not None and target.discovery_scope.excluded_external_ids:
            preflight_error = await self._preflight_exclusion_scope(page, target, adapter)
            if preflight_error is not None:
                return DiscoveryResult(
                    mode=mode,
                    target_key=target.key,
                    observed_count=0,
                    new_count=0,
                    known_count=0,
                    complete=False if mode == "full" else None,
                    stopped_reason="incomplete",
                    warnings=(),
                    error=preflight_error,
                )

        # The Watchlist label is only the initial title for a new Work.
        work = self.catalog.find_work(target.work_key)
        if work is None:
            work = self.catalog.create_work(
                WorkInput(work_key=target.work_key, title=target.label)
            )

        adapter.reset_complete_listing_inventory()
        if mode == "full":
            # A failed or partial Full run must never leave an older listing proof
            # available to approve a changed scope.
            self.catalog.invalidate_discovery_inventory_evidence(target.key)
        initial_sources = {
            source.external_id: DiscoverySourceSnapshot(
                external_id=source.external_id,
                discovery_key=source.discovery_key,
                access_mode=source.access_mode,
                available=source.available,
                access_granted_until=source.access_granted_until,
            )
            for source in self.catalog.list_sources(site=target.site)
        }
        observed_external_ids: set[str] = set()
        warnings: list[str] = []
        warning_keys: set[tuple[int, str]] = set()
        observed_count = 0
        new_count = 0
        known_count = 0
        known_streak = 0
        previous_known_identity: tuple[str, str] | None = None
        observed_source_ids: list[int] = []
        processed_records: list[DiscoveredRecord] = []
        global_position_hints: dict[int, int] = {}
        source_ids_by_global_position: dict[int, int] = {}
        stopped_reason: str | None = None
        bounded = target.discovery_scope is not None

        try:
            configure_snapshots = getattr(adapter, "configure_source_snapshots", None)
            if callable(configure_snapshots):
                try:
                    configure_snapshots(
                        target,
                        tuple(
                            snapshot
                            for snapshot in initial_sources.values()
                            if snapshot.discovery_key == target.key
                        ),
                    )
                except DiscoveryIncompleteError:
                    raise
                except (PlaywrightError, TimeoutError, ValueError, TypeError) as exc:
                    raise DiscoveryIncompleteError(
                        "Discovery run-start source context is invalid"
                    ) from exc
            async for record in adapter.iter_records(page, target, mode):
                if self._is_excluded_from_acquisition(record, target):
                    continue
                processed_records.append(record)
                existing = self.catalog.find_source(target.site, record.source.external_id)
                previous = initial_sources.get(record.source.external_id)
                if existing is None:
                    new_count += 1
                    known_streak = 0
                    previous_known_identity = None
                else:
                    self._ensure_existing_source_is_safe(existing, target)
                    existing_item = self.catalog.get_item(existing.item_id)
                    existing_work = self.catalog.get_work(existing_item.work_id)
                    if existing_work.work_key != target.work_key:
                        raise DiscoveryIncompleteError(
                            "Existing source belongs to a different Work"
                        )
                    known_count += 1
                    known_identity = (target.site, record.source.external_id)
                    if known_identity != previous_known_identity:
                        known_streak += 1
                    previous_known_identity = known_identity

                access_mode = adapter.reconcile_access_mode(
                    record.source.access_mode,
                    previous,
                    target,
                )
                self._validate_observed_work_metadata(record.item.author, record.item.genre)
                item_input = ItemInput(
                    kind=record.item.kind,
                    order_key=record.item.order_key,
                    order_label=record.item.order_label,
                )
                source_input = SourceInput(
                    site=target.site,
                    external_id=record.source.external_id,
                    discovery_key=target.key,
                    access_mode=access_mode,
                    free_until=record.source.free_until,
                    published_at=record.source.published_at,
                    access_granted_until=record.source.access_granted_until,
                    available=record.source.available,
                    access_checked_at=record.source.access_checked_at,
                    last_seen_at=record.source.last_seen_at,
                )
                web_target_input = SourceTargetInput(
                    backend="web",
                    target_key="default",
                    locator=record.source.url,
                    priority=100,
                    enabled=True,
                )
                if existing is None:
                    catalog_record = self.catalog.create_discovered_item_source_target(
                        work_id=work.id,
                        item_input=item_input,
                        source_input=source_input,
                        web_target_input=web_target_input,
                    )
                else:
                    catalog_record = self.catalog.refresh_discovered_source(
                        work_id=work.id,
                        source_id=existing.id,
                        item_input=item_input,
                        source_input=source_input,
                        web_target_input=web_target_input,
                        access_granted_until_observed=record.source.access_granted_until_observed,
                    )
                self.catalog.fill_work_metadata(
                    work.id,
                    author=record.item.author,
                    genre=record.item.genre,
                )
                if record.source.external_id not in observed_external_ids:
                    observed_external_ids.add(record.source.external_id)
                    observed_source_ids.append(catalog_record.source.id)
                self._record_global_position_hint(
                    record.source.global_display_position,
                    source_id=catalog_record.source.id,
                    global_position_hints=global_position_hints,
                    source_ids_by_global_position=source_ids_by_global_position,
                )
                observed_count += 1
                self._append_duplicate_warnings(target, catalog_record, warnings, warning_keys)

                if mode == "incremental":
                    stop_decision = adapter.incremental_stop_decision(record, previous, target)
                    if stop_decision is IncrementalStopDecision.STOP:
                        stopped_reason = "stable_boundary"
                        break
                    if stop_decision is IncrementalStopDecision.CONTINUE:
                        continue
                if mode == "incremental" and known_streak >= INCREMENTAL_KNOWN_STREAK_LIMIT:
                    stopped_reason = "known_streak"
                    break
            if bounded and any(
                source_id not in global_position_hints for source_id in observed_source_ids
            ):
                raise DiscoveryIncompleteError(
                    "Bounded Discovery did not provide global display positions"
                )
        except DiscoveryIncompleteError as exc:
            return DiscoveryResult(
                mode=mode,
                target_key=target.key,
                observed_count=observed_count,
                new_count=new_count,
                known_count=known_count,
                complete=False if mode == "full" else None,
                stopped_reason="incomplete",
                warnings=tuple(warnings),
                error=str(exc) or "Discovery incomplete",
            )

        if mode == "full":
            resolver = getattr(adapter, "resolve_identity_changes", None)
            if callable(resolver) and target.discovery_scope is None:
                missing_external_ids = tuple(
                    external_id
                    for external_id, snapshot in initial_sources.items()
                    if snapshot.discovery_key == target.key
                    and external_id not in observed_external_ids
                )
                try:
                    resolution = await resolver(
                        page,
                        target,
                        missing_external_ids,
                        tuple(processed_records),
                    )
                except (PlaywrightError, TimeoutError, ValueError) as exc:
                    resolution = None
                    warnings.append(f"Site identity probe failed closed: {exc}")
                if resolution is not None:
                    warnings.extend(
                        str(message)
                        for message in getattr(resolution, "diagnostics", ())
                        if isinstance(message, str) and message
                    )
                    maintenance = SourceIdentityMaintenance(self.catalog)
                    for change in getattr(resolution, "changes", ()):
                        try:
                            plan = maintenance.plan(
                                site=target.site,
                                work_key=target.work_key,
                                old_external_id=change.old_external_id,
                                new_external_id=change.new_external_id,
                                new_locator=change.new_url,
                                reason=change.reason,
                                body_revision_possible=change.body_revision_possible,
                            )
                            maintenance.apply(plan, expected_token=plan.token)
                        except SourceIdentityError as exc:
                            warnings.append(
                                f"Identity change {change.old_external_id} -> "
                                f"{change.new_external_id} was not applied: {exc}"
                            )
                            continue
                        new_source = self.catalog.find_source(
                            target.site, change.new_external_id
                        )
                        if new_source is None:
                            raise DiscoveryIncompleteError(
                                "Identity change removed its retained Source"
                            )
                        record = next(
                            (
                                candidate
                                for candidate in processed_records
                                if candidate.source.external_id == change.new_external_id
                            ),
                            None,
                        )
                        if record is None:
                            raise DiscoveryIncompleteError(
                                "Identity change has no Full-list record"
                            )
                        self._refresh_identity_record(
                            work_id=work.id,
                            source_id=new_source.id,
                            site=target.site,
                            discovery_key=target.key,
                            record=record,
                        )
                        retained_item = self.catalog.get_item(new_source.item_id)
                        warnings.append(
                            f"Identity change applied: {change.old_external_id} -> "
                            f"{change.new_external_id}; retained Source {new_source.id}, "
                            f"Item status {retained_item.status} preserved; body revision remains possible"
                        )
                        donor_ids = {
                            source_id
                            for source_id in observed_source_ids
                            if source_id != new_source.id
                            and source_id == plan.donor_source_id
                        }
                        observed_source_ids[:] = [
                            new_source.id if source_id in donor_ids else source_id
                            for source_id in observed_source_ids
                        ]
                        if plan.donor_source_id is not None:
                            if plan.donor_source_id in global_position_hints:
                                global_position_hints[new_source.id] = global_position_hints.pop(
                                    plan.donor_source_id
                                )
                            for position, source_id in list(source_ids_by_global_position.items()):
                                if source_id == plan.donor_source_id:
                                    source_ids_by_global_position[position] = new_source.id
            if target.discovery_scope is None:
                self.catalog.mark_sources_unavailable_except(
                    site=target.site,
                    discovery_key=target.key,
                    observed_external_ids=observed_external_ids,
                )
            self._assign_full_display_positions(
                site=target.site,
                discovery_key=target.key,
                observed_source_ids=observed_source_ids,
                global_position_hints=global_position_hints,
                allow_inferred_positions=getattr(
                    adapter, "allow_inferred_display_positions", True
                ) is True,
            )
            complete: bool | None = True
        else:
            complete = None
            stopped_reason = stopped_reason or "exhausted"
            self._assign_incremental_display_positions(
                site=target.site,
                discovery_key=target.key,
                observed_source_ids=observed_source_ids,
                stopped_reason=stopped_reason,
                global_position_hints=global_position_hints,
                allow_inferred_positions=getattr(
                    adapter, "allow_inferred_display_positions", True
                ) is True,
            )
        inventory = adapter.complete_listing_inventory
        if mode == "full" and inventory is not None:
            # Persist proof only after every Catalog finalization step succeeds.
            # A later failure must not leave a complete marker for a failed run.
            self.catalog.record_discovery_inventory_evidence(
                work_key=target.work_key,
                discovery_key=target.key,
                site=target.site,
                target_url=target.url,
                scope_fingerprint=target_scope_fingerprint(target),
                listing_identity=inventory.listing_identity,
                positions=[
                    {
                        "external_id": item.external_id,
                        "display_position": item.display_position,
                        "in_scope": item.in_scope,
                    }
                    for item in inventory.positions
                ],
            )
        # Apply only after successful finalization. Other keys, and rows not
        # classified by this run, retain their last acquisition flags.
        flags = {external_id: True for external_id in observed_external_ids}
        if mode == "full" and inventory is not None:
            flags.update({row.external_id: row.in_scope for row in inventory.positions})
        if target.discovery_scope is not None:
            flags.update(
                {external_id: False for external_id in target.discovery_scope.excluded_external_ids}
            )
        try:
            self.catalog.apply_discovery_acquisition_flags(
                work_id=work.id,
                site=target.site,
                discovery_key=target.key,
                flags_by_external_id=None if mode == "full" and not bounded else flags,
            )
        except BaseException:
            # A failed flag transaction must not leave Full proof usable by
            # strict maintenance as if the whole Discovery had succeeded.
            if mode == "full" and inventory is not None:
                self.catalog.invalidate_discovery_inventory_evidence(target.key)
            raise
        return DiscoveryResult(
            mode=mode,
            target_key=target.key,
            observed_count=observed_count,
            new_count=new_count,
            known_count=known_count,
            complete=complete,
            stopped_reason=stopped_reason or "exhausted",
            warnings=tuple(warnings),
        )

    def _refresh_identity_record(
        self,
        *,
        work_id: int,
        source_id: int,
        site: str,
        discovery_key: str,
        record: DiscoveredRecord,
    ) -> None:
        """Refresh the retained Source with the current Full-list observation."""

        source = record.source
        self.catalog.refresh_discovered_source(
            work_id=work_id,
            source_id=source_id,
            item_input=ItemInput(
                kind=record.item.kind,
                order_key=record.item.order_key,
                order_label=record.item.order_label,
            ),
            source_input=SourceInput(
                site=site,
                external_id=source.external_id,
                discovery_key=discovery_key,
                access_mode=source.access_mode,
                free_until=source.free_until,
                published_at=source.published_at,
                access_granted_until=source.access_granted_until,
                available=source.available,
                access_checked_at=source.access_checked_at,
                last_seen_at=source.last_seen_at,
            ),
            web_target_input=SourceTargetInput(
                backend="web", target_key="default", locator=source.url,
                priority=100, enabled=True,
            ),
            access_granted_until_observed=source.access_granted_until_observed,
        )

    def _assign_full_display_positions(
        self,
        *,
        site: str,
        discovery_key: str,
        observed_source_ids: list[int],
        global_position_hints: dict[int, int] | None = None,
        allow_inferred_positions: bool = True,
    ) -> None:
        if global_position_hints and all(
            source_id in global_position_hints for source_id in observed_source_ids
        ):
            assignments = {
                source_id: global_position_hints[source_id] for source_id in observed_source_ids
            }
        elif not allow_inferred_positions:
            return
        else:
            assignments = {
                source_id: position
                for position, source_id in enumerate(reversed(observed_source_ids), start=1)
            }
        self.catalog.set_source_display_positions(
            site=site,
            discovery_key=discovery_key,
            assignments=assignments,
        )

    def _assign_incremental_display_positions(
        self,
        *,
        site: str,
        discovery_key: str,
        observed_source_ids: list[int],
        stopped_reason: str,
        global_position_hints: dict[int, int] | None = None,
        allow_inferred_positions: bool = True,
    ) -> None:
        if stopped_reason == "exhausted":
            self._assign_full_display_positions(
                site=site,
                discovery_key=discovery_key,
                observed_source_ids=observed_source_ids,
                global_position_hints=global_position_hints,
                allow_inferred_positions=allow_inferred_positions,
            )
            return

        if global_position_hints and all(
            source_id in global_position_hints for source_id in observed_source_ids
        ):
            self.catalog.set_source_display_positions(
                site=site,
                discovery_key=discovery_key,
                assignments={
                    source_id: global_position_hints[source_id]
                    for source_id in observed_source_ids
                },
            )
            return

        if not allow_inferred_positions:
            return

        scope_sources = self.catalog.list_sources(site=site, discovery_key=discovery_key)
        sources_by_id = {source.id: source for source in scope_sources}
        baseline_positions = [
            source.display_position
            for source_id in observed_source_ids
            if (source := sources_by_id.get(source_id)) is not None
            and source.display_position is not None
        ]
        if not baseline_positions:
            return

        unpositioned_observed_ids = [
            source_id
            for source_id in observed_source_ids
            if (source := sources_by_id.get(source_id)) is not None
            and source.display_position is None
        ]
        baseline = max(baseline_positions)
        assignments = {
            source_id: position
            for position, source_id in enumerate(
                reversed(unpositioned_observed_ids), start=baseline + 1
            )
        }
        self.catalog.set_source_display_positions(
            site=site,
            discovery_key=discovery_key,
            assignments=assignments,
        )

    @staticmethod
    def _record_global_position_hint(
        hint: int | None,
        *,
        source_id: int,
        global_position_hints: dict[int, int],
        source_ids_by_global_position: dict[int, int],
    ) -> None:
        if hint is None:
            return
        if isinstance(hint, bool) or not isinstance(hint, int) or hint < 1:
            raise DiscoveryIncompleteError(
                "Discovery global display position must be an integer >= 1"
            )
        previous_hint = global_position_hints.get(source_id)
        if previous_hint is not None and previous_hint != hint:
            raise DiscoveryIncompleteError("Discovery source has conflicting global positions")
        previous_source_id = source_ids_by_global_position.get(hint)
        if previous_source_id is not None and previous_source_id != source_id:
            raise DiscoveryIncompleteError(
                "Discovery sources have conflicting global display positions"
            )
        global_position_hints[source_id] = hint
        source_ids_by_global_position[hint] = source_id

    @staticmethod
    def _is_excluded_from_acquisition(record: DiscoveredRecord, target: WatchlistTarget) -> bool:
        scope = target.discovery_scope
        return scope is not None and record.source.external_id in scope.excluded_external_ids

    async def _preflight_exclusion_scope(self, page, target, adapter) -> str | None:
        """Prove exclusion IDs exist in a complete listing before any upsert."""

        previewer = getattr(adapter, "prepare_exclusion_preview", None)
        if not callable(previewer):
            return "Exclusion scope requires a complete read-only listing capability"
        try:
            preview = await previewer(page, target)
        except (DiscoveryIncompleteError, PlaywrightError, TimeoutError) as exc:
            return f"Exclusion scope preflight failed closed: {exc}"
        if not preview.ready:
            return "Exclusion scope requires a complete listing before Catalog upsert"
        if (
            preview.site != target.site
            or preview.target_key != target.key
            or preview.target_url != target.url
            or not preview.listing_identity
            or not all(isinstance(row, ListingRow) for row in preview.rows)
        ):
            return "Exclusion scope listing identity is not tied to the Watchlist target"
        rows = tuple(preview.rows)
        if (
            len({row.external_id for row in rows}) != len(rows)
            or len({row.site_position for row in rows}) != len(rows)
            or len({row.url for row in rows}) != len(rows)
            or any(row.site_position < 1 for row in rows)
            or any(row.listing_identity != preview.listing_identity for row in rows)
            or preview.digest != listing_digest(preview.listing_identity, rows)
            or [row.site_position for row in rows]
            != sorted((row.site_position for row in rows), reverse=True)
            or any(
                left - right != 1
                for left, right in pairwise(row.site_position for row in rows)
            )
        ):
            return "Exclusion scope complete listing proof is invalid"
        ids = {row.external_id for row in rows}
        missing = sorted(set(target.discovery_scope.excluded_external_ids) - ids)
        if missing:
            return "Excluded IDs are absent from the complete listing: " + ", ".join(missing[:5])
        row_index = {row.url: index for index, row in enumerate(rows)}
        from_index = row_index.get(target.discovery_scope.from_url, 0)
        through_index = row_index.get(
            target.discovery_scope.through_url, len(rows) - 1
        )
        if target.discovery_scope.from_url is not None and target.discovery_scope.from_url not in row_index:
            return "Discovery scope boundary is absent from the complete listing"
        if target.discovery_scope.through_url is not None and target.discovery_scope.through_url not in row_index:
            return "Discovery scope boundary is absent from the complete listing"
        if from_index > through_index:
            return "Discovery scope boundaries are reversed"
        excluded_indices = {
            row.external_id: index for index, row in enumerate(rows)
        }
        if any(
            not (from_index <= excluded_indices[external_id] <= through_index)
            for external_id in target.discovery_scope.excluded_external_ids
        ):
            return "Excluded IDs must fall inside the inclusive discovery range"
        return None

    @staticmethod
    def _ensure_existing_source_is_safe(source, target: WatchlistTarget) -> None:
        if source.discovery_key is not None and source.discovery_key != target.key:
            raise DiscoveryIncompleteError(
                "Existing source belongs to a different Discovery scope"
            )

    @staticmethod
    def _validate_observed_work_metadata(author: str | None, genre: str | None) -> None:
        for field, value in (("author", author), ("genre", genre)):
            if value is not None and not isinstance(value, str):
                raise CatalogValidationError(f"{field} must be a string or null")

    @staticmethod
    def _validate_mode(mode: DiscoveryMode | str) -> DiscoveryMode:
        if mode not in _VALID_MODES:
            raise ValueError("Discovery mode must be one of: full, incremental")
        return mode  # type: ignore[return-value]

    def _append_duplicate_warnings(
        self,
        target: WatchlistTarget,
        current: CatalogRecord,
        warnings: list[str],
        warning_keys: set[tuple[int, str]],
    ) -> None:
        current_item = current.item
        current_order = self._item_order(current_item)
        work = self.catalog.get_work(current_item.work_id)
        for candidate in self.catalog.list_items(work_id=current_item.work_id):
            if candidate.id == current_item.id:
                continue
            if not self._optional_equal(current_item.kind, candidate.kind):
                continue
            if not self._optional_equal(current_order, self._item_order(candidate)):
                continue
            for candidate_source in self.catalog.list_sources(item_id=candidate.id):
                if candidate_source.site == target.site:
                    continue
                warning_key = (candidate.id, candidate_source.site)
                if warning_key in warning_keys:
                    continue
                warning_keys.add(warning_key)
                current_label = current_item.order_label or current_order or ""
                candidate_label = candidate.order_label or self._item_order(candidate) or ""
                warnings.append(
                    "Possible duplicate on another site:\n"
                    f"  current:  {target.site} / {work.title} / {current_label}\n"
                    f"  existing: {candidate_source.site} / {work.title} / {candidate_label}"
                )

    @staticmethod
    def _normalize(value: str | None) -> str | None:
        if value is None:
            return None
        normalized = _WHITESPACE.sub(" ", value.strip()).casefold()
        return normalized or None

    @classmethod
    def _optional_equal(cls, left: str | None, right: str | None) -> bool:
        left_normalized = cls._normalize(left)
        right_normalized = cls._normalize(right)
        return (
            left_normalized is None
            or right_normalized is None
            or left_normalized == right_normalized
        )

    @staticmethod
    def _item_order(item: Item) -> str | None:
        return item.order_key or item.order_label
