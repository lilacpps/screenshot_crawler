"""Site-neutral, read-only Batch Planner."""

from __future__ import annotations

import os
import re
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from screenshot_crawler.archive_order import build_work_archive_position_plan
from screenshot_crawler.batch.archive_guard import (
    CandidateOutputPathError,
    validate_candidate_output_paths,
)
from screenshot_crawler.batch.exclusions import unproven_target_exclusions
from screenshot_crawler.batch.models import (
    BatchCandidate,
    BatchPlan,
    BatchPlanningError,
    BatchSkipped,
)
from screenshot_crawler.batch.naming import (
    archive_metadata_for_catalog,
    archive_position_prefix,
)
from screenshot_crawler.batch.naming import collision_source_ids as shared_collision_source_ids
from screenshot_crawler.catalog import (
    CatalogError,
    CatalogService,
    Item,
    Source,
    SourceTarget,
    Work,
)
from screenshot_crawler.catalog.service import JST, now_jst
from screenshot_crawler.core.packaging import archive_stem
from screenshot_crawler.core.resume import ResumeError
from screenshot_crawler.site_policies import SitePolicyError, SitePolicyRegistry
from screenshot_crawler.site_policies.base import PolicyDecision, SitePolicy
from screenshot_crawler.watchlist.models import WatchlistTarget
from screenshot_crawler.watchlist.service import WatchlistService


class BatchPlanner:
    """Select pending Catalog sources without executing or recording a crawl."""

    def __init__(
        self,
        catalog: CatalogService,
        policies: SitePolicyRegistry,
        *,
        watchlist: WatchlistService | None = None,
        library_dir: str | Path | None = None,
    ) -> None:
        self.catalog = catalog
        self.policies = policies
        self.watchlist = watchlist
        # Non-CLI callers commonly pair an isolated Catalog with a planner in
        # tests and maintenance services. Keep their filesystem checks beside
        # that Catalog unless the real runtime output root is explicitly passed.
        self.library_dir = (
            Path(library_dir) if library_dir is not None else catalog.path.parent / "Books"
        )

    def plan(
        self,
        *,
        site: str,
        selected_keys: Iterable[str] | None = None,
        now: datetime | None = None,
        quota_resource: str | None = None,
        output_mode: Literal["capture", "grant_only"] = "capture",
        allow_quota_access: bool = False,
        excluded_item_ids: Collection[int] = (),
    ) -> BatchPlan:
        if output_mode not in {"capture", "grant_only"}:
            raise BatchPlanningError(f"Unsupported output mode: {output_mode!r}")
        if type(allow_quota_access) is not bool:
            raise BatchPlanningError("allow_quota_access must be a boolean")
        current = _normalize_now(now_jst() if now is None else now)
        archive_positions_by_source: dict[int, int] = {}
        unmanaged_source_ids: set[int] = set()
        try:
            policy = self.policies.create(site)
            manager_factory = getattr(policy, "capture_session_manager", None)
            capture_manager = manager_factory(self.catalog) if callable(manager_factory) else None
            if quota_resource is not None:
                policy.validate_access_resource(quota_resource)
            works, items, all_sources, all_targets = (
                self.catalog.read_works_items_sources_and_targets()
            )
            # Keep the complete site snapshot for policy/quota accounting and
            # collision checks.  Selection is applied only to the candidate
            # pool below, before any source or quota allocation takes place.
            site_sources = [source for source in all_sources if source.site == site]
            sources = site_sources
            document = (
                self.watchlist.read_document(require_file=True)
                if self.watchlist is not None else None
            )
            watchlist_targets = document.targets if document is not None else ()
            excluded_source_ids: set[int] = set()
            selected_key_values = (
                None if selected_keys is None else tuple(selected_keys)
            )
            if selected_key_values is not None:
                if any(not isinstance(key, str) or not key for key in selected_key_values):
                    raise BatchPlanningError("selected_keys must contain non-empty strings")
                if len(set(selected_key_values)) != len(selected_key_values):
                    raise BatchPlanningError("selected_keys contains duplicate keys")
                watchlist_by_key = {
                    target.key: target for target in watchlist_targets
                }
                unknown_keys = [
                    key for key in selected_key_values if key not in watchlist_by_key
                ]
                if unknown_keys:
                    raise BatchPlanningError(
                        "Unknown Watchlist key(s): " + ", ".join(sorted(unknown_keys))
                    )
                wrong_site = [
                    key for key in selected_key_values
                    if watchlist_by_key[key].site != site
                ]
                if wrong_site:
                    raise BatchPlanningError(
                        f"Selected Watchlist key(s) do not belong to site {site!r}: "
                        + ", ".join(sorted(wrong_site))
                    )
                selected_set = set(selected_key_values)
                sources = [
                    source for source in site_sources
                    if source.discovery_key in selected_set
                ]
            else:
                selected_set = None
            site_source_ids = {source.id for source in sources}
            targets = [target for target in all_targets if target.source_id in site_source_ids]
            if sources and self.watchlist is None:
                raise BatchPlanningError(
                    "Batch requires an explicit Watchlist for managed Work selection"
                )
            works_by_id = {work.id: work for work in works}
            items_by_id = {item.id: item for item in items}
            archived_keys = set(document.archived_work_keys) if document is not None else set()
            archived_work_ids = {work.id for work in works if work.work_key in archived_keys}
            skipped_archived = {
                works_by_id[items_by_id[source.item_id].work_id].work_key
                for source in sources
                if source.item_id in items_by_id
                and items_by_id[source.item_id].work_id in archived_work_ids
            }
            skipped_archived.update(
                target.work_key for target in watchlist_targets
                if selected_set is not None and target.key in selected_set
                and target.work_key in archived_keys
            )
            sources = [
                source for source in sources
                if source.item_id not in items_by_id
                or items_by_id[source.item_id].work_id not in archived_work_ids
            ]
            blocked_quota_sources: frozenset[int] = frozenset()
            history_guard = getattr(policy, "guards_unresolved_quota_attempts", None)
            work_history_guard = getattr(
                policy, "guards_unresolved_quota_attempts_by_work", None
            )
            if (
                sources and (
                    (callable(history_guard) and history_guard())
                    or (callable(work_history_guard) and work_history_guard())
                )
            ):
                runs = self.catalog.list_crawl_runs()
                if callable(history_guard) and history_guard():
                    blocked_quota_sources = policy.unresolved_quota_attempt_source_ids(runs)
                if callable(work_history_guard) and work_history_guard():
                    item_work_ids = {item.id: item.work_id for item in items}
                    source_lookup = {source.id: source for source in all_sources}
                    blocked_work_ids = policy.unresolved_quota_attempt_work_ids(
                        runs,
                        item_work_ids=item_work_ids,
                        sources_by_id=source_lookup,
                        targets_by_id={target.id: target for target in all_targets},
                        now=current,
                    )
                    blocked_quota_sources = blocked_quota_sources | frozenset(
                        source.id
                        for source in sources
                        if item_work_ids.get(source.item_id) in blocked_work_ids
                    )
            assert self.watchlist is not None or not sources
            if self.watchlist is not None:
                targets_by_work: dict[str, list[WatchlistTarget]] = defaultdict(list)
                for target in watchlist_targets:
                    targets_by_work[target.work_key].append(target)
                target_by_key = {target.key: target for target in watchlist_targets}
                unproven_exclusion_keys = {
                    target.key
                    for target in watchlist_targets
                    if target.work_key not in archived_keys
                    if unproven_target_exclusions(self.catalog, target, site_sources)
                }
                excluded_source_ids = {
                    source.id
                    for source in site_sources
                    if (binding := target_by_key.get(source.discovery_key)) is not None
                    and binding.discovery_scope is not None
                    and source.external_id in binding.discovery_scope.excluded_external_ids
                }
                work_keys: set[str] = set()
                sources_by_work_key: dict[str, dict[int, Source]] = defaultdict(dict)
                for source in sources:
                    item = items_by_id.get(source.item_id)
                    work = works_by_id.get(item.work_id) if item is not None else None
                    if work is None:
                        raise BatchPlanningError(
                            f"Cannot resolve Work for source {source.id}; refusing Batch"
                        )
                    binding = target_by_key.get(source.discovery_key)
                    if binding is not None and (
                        binding.work_key != work.work_key or binding.site != source.site
                    ):
                        raise BatchPlanningError(
                            f"Source {source.id} Work/site identity does not match "
                            f"Watchlist key {binding.key!r}"
                        )
                    work_keys.add(work.work_key)
                    sources_by_work_key[work.work_key][source.id] = source
                for work_key in sorted(work_keys):
                    if not targets_by_work.get(work_key):
                        unmanaged_source_ids.update(sources_by_work_key[work_key])
                        continue
                    initial_work_sources = {
                        source.id: source
                        for source in all_sources
                        if works_by_id.get(items_by_id[source.item_id].work_id) is not None
                        and works_by_id[items_by_id[source.item_id].work_id].work_key
                        == work_key
                    }
                    work = next(
                        (value for value in works if value.work_key == work_key), None
                    )
                    if work is None:
                        raise BatchPlanningError(
                            f"Cannot resolve Work {work_key!r} for archive naming"
                        )
                    archive_plan = build_work_archive_position_plan(
                        work,
                        targets_by_work.get(work_key, []),
                        items,
                        initial_work_sources.values(),
                        provisional=True,
                    )
                    if archive_plan is not None:
                        archive_positions_by_source.update(
                            archive_plan.positions_by_source_id
                        )
        except (CatalogError, SitePolicyError, ValueError) as exc:
            raise BatchPlanningError(str(exc)) from exc

        sources_by_item: dict[int, list[Source]] = defaultdict(list)
        for source in sources:
            sources_by_item[source.item_id].append(source)
        targets_by_source: dict[int, list[SourceTarget]] = defaultdict(list)
        for target in targets:
            targets_by_source[target.source_id].append(target)
        # Collision identity is a property of the complete site/work, not of
        # the currently selected subset.  A selected source therefore keeps
        # the same disambiguated archive name as a whole-site plan.
        collision_source_ids = _collision_source_ids(items, site_sources, works_by_id)
        # A site-scoped plan only considers items with at least one source for that site.
        site_item_ids = set(sources_by_item)
        plan = BatchPlan()
        plan.warnings.extend(f"Archived Work skipped: {key}" for key in sorted(skipped_archived))
        if skipped_archived and not sources:
            return plan
        try:
            # Quota is site-wide state.  It must be calculated from every
            # source on the site even when the selected candidate pool is
            # narrowed to one or more Watchlist keys.
            quota_available = policy.available_quota(site_sources, current)
            plan.quota_available = quota_available
            selections: list[_Selection] = []
            for item in items:
                # Run-local exclusions leave site-wide quota accounting intact.
                if item.id not in site_item_ids or item.id in excluded_item_ids:
                    continue
                if item.status != "pending" and not (item.status == "completed" and capture_manager is not None):
                    plan.skipped.append(BatchSkipped(item.id, None, item.status))
                    continue
                item_sources = sources_by_item.get(item.id, [])
                if not item_sources:
                    plan.skipped.append(BatchSkipped(item.id, None, "no_source"))
                    continue

                enabled_sources = []
                for source in item_sources:
                    if source.discovery_key in unproven_exclusion_keys:
                        plan.skipped.append(
                            BatchSkipped(item.id, source.id, "acquisition_exclusion_unproven")
                        )
                        continue
                    if source.id in excluded_source_ids:
                        plan.skipped.append(
                            BatchSkipped(item.id, source.id, "acquisition_excluded")
                        )
                        continue
                    if source.id in unmanaged_source_ids:
                        plan.skipped.append(
                            BatchSkipped(item.id, source.id, "acquisition_unmanaged")
                        )
                        continue
                    if source.acquisition_enabled:
                        enabled_sources.append(source)
                    else:
                        plan.skipped.append(
                            BatchSkipped(
                                item.id,
                                source.id,
                                "acquisition_disabled",
                            )
                        )
                if not enabled_sources:
                    continue

                selected = self._select_source(
                    enabled_sources,
                    policy=policy,
                    now=current,
                    quota_remaining=quota_available,
                    skipped=plan.skipped,
                    targets_by_source=targets_by_source,
                    quota_resource=quota_resource,
                    capture_manager=capture_manager if output_mode == "capture" else None,
                    allow_quota_access=allow_quota_access,
                    blocked_quota_source_ids=blocked_quota_sources,
                )
                if selected is None:
                    continue
                source, target, decision, resume = selected
                if item.status != "pending" and not (resume is not None and resume.terminal):
                    plan.skipped.append(BatchSkipped(item.id, source.id, item.status))
                    continue
                if item.status == "completed":
                    capture_manager.completed_artifact(resume)
                if decision.access_strategy is None:
                    raise BatchPlanningError(
                        f"Eligible source {source.id} has no access strategy"
                    )
                selections.append(
                    _Selection(
                        work=works_by_id[item.work_id],
                        item=item,
                        source=source,
                        target=target,
                        decision=decision,
                        resume=resume,
                    )
                )

            defer_quota = getattr(policy, "defer_quota_access_to_grant_phase", None)
            deferred_quota = bool(defer_quota()) if callable(defer_quota) else False
            capture_selections = (
                [
                    selection
                    for selection in selections
                    if not (deferred_quota and selection.decision.consumes_quota)
                ]
                if output_mode == "capture"
                else []
            )
            plan.warnings.extend(
                _validate_candidate_archive_paths(
                    self.catalog,
                    capture_selections,
                    library_dir=self.library_dir,
                    archive_positions_by_source=archive_positions_by_source,
                    collision_source_ids=collision_source_ids,
                capture_manager=capture_manager,
                )
            )

            quota_selections = [
                selection for selection in selections if selection.decision.consumes_quota
            ]
            plan.warnings.extend(
                f"{'ローカル完了処理' if selection.resume.terminal else '再開予定'}: "
                f"item={selection.item.id} 保存済み={len(selection.resume.store.pages)}枚 "
                f"再開ファイル={capture_manager.marker(selection.source)}"
                for selection in capture_selections if selection.resume is not None
            )
            quota_selections = _enforce_work_quota_limits(quota_selections, plan.skipped)
            preserve_sequence = policy.preserve_candidate_sequence(
                allow_quota_access=allow_quota_access
            )
            if not preserve_sequence:
                group_ranks = _discovery_group_ranks(sources)
                quota_selections.sort(
                    key=lambda selection: (selection.resume is None, _quota_selection_order_key(selection, group_ranks))
                )
            if quota_available is None:
                accepted_quota = quota_selections
            else:
                accepted_quota = quota_selections[: max(0, quota_available)]
            accepted_quota_ids = {selection.item.id for selection in accepted_quota}
            for selection in quota_selections:
                if selection.item.id not in accepted_quota_ids:
                    plan.skipped.append(
                        BatchSkipped(selection.item.id, selection.source.id, "quota_exhausted")
                    )

            if preserve_sequence:
                ordered_selections = [
                    selection
                    for selection in selections
                    if (
                        not selection.decision.consumes_quota
                        or selection.item.id in accepted_quota_ids
                    )
                ]
            elif any(
                selection.decision.quota_scope == "work"
                for selection in selections
                if selection.decision.consumes_quota
            ):
                ordered_selections = [
                    selection for selection in selections
                    if not selection.decision.consumes_quota
                ] + accepted_quota
            else:
                accepted_ids = {selection.item.id for selection in accepted_quota}
                quota_iter = iter(accepted_quota)
                ordered_selections = []
                for selection in selections:
                    if not selection.decision.consumes_quota:
                        ordered_selections.append(selection)
                    elif selection.item.id in accepted_ids:
                        ordered_selections.append(next(quota_iter))
            ordering = policy.batch_ordering()
            if preserve_sequence:
                pass
            elif ordering == "published_at":
                direct_selections = [
                    selection
                    for selection in ordered_selections
                    if not selection.decision.consumes_quota
                ]
                quota_selections = [
                    selection
                    for selection in ordered_selections
                    if selection.decision.consumes_quota
                ]
                ordered_selections = (
                    _order_by_published_at_within_work(direct_selections)
                    + _order_by_published_at_within_work(quota_selections)
                )
            elif ordering == "display_position":
                direct_selections = iter(
                    _order_by_display_position_within_work_and_key(
                        [
                            selection
                            for selection in ordered_selections
                            if not selection.decision.consumes_quota
                        ]
                    )
                )
                quota_selections = iter(
                    _order_by_display_position_within_work_and_key(
                        [
                            selection
                            for selection in ordered_selections
                            if selection.decision.consumes_quota
                        ]
                    )
                )
                # Refill the existing direct/quota slots so ordering cannot
                # move a candidate across the planner's access-pool boundary.
                ordered_selections = [
                    next(quota_selections)
                    if selection.decision.consumes_quota
                    else next(direct_selections)
                    for selection in ordered_selections
                ]
            # Finish an already-captured acquisition before opening a new reader.
            # This does not allocate quota or reorder the remaining access pools.
            if capture_manager is not None:
                ordered_selections.sort(key=lambda selection: not bool(selection.resume and selection.resume.terminal))
            for selection in ordered_selections:
                plan.candidates.append(
                    _candidate_from_selection(
                        selection,
                        collision_source_ids=collision_source_ids,
                        archive_positions_by_source=archive_positions_by_source,
                    )
                )

            plan.quota_remaining = (
                None
                if quota_available is None
                else quota_available - len(accepted_quota)
            )
        except (SitePolicyError, ResumeError) as exc:
            raise BatchPlanningError(str(exc)) from exc
        return plan

    @staticmethod
    def _select_source(
        sources: Iterable[Source],
        *,
        policy: SitePolicy,
        now: datetime,
        quota_remaining: int | None,
        skipped: list[BatchSkipped],
        targets_by_source: dict[int, list[SourceTarget]],
        quota_resource: str | None,
        capture_manager=None,
        allow_quota_access: bool,
        blocked_quota_source_ids: frozenset[int],
    ) -> tuple | None:
        for source in sorted(sources, key=_source_priority_key):
            web_targets = [target for target in targets_by_source.get(source.id, [])
                           if target.backend == "web" and target.enabled]
            target = min(web_targets, key=lambda candidate: (candidate.priority, candidate.id)) if web_targets else None
            resume = (capture_manager.load(source, target)
                      if capture_manager is not None and source.available and target is not None else None)
            if quota_resource is None:
                decision = policy.evaluate_with_quota_access(
                    source,
                    now=now,
                    quota_available=quota_remaining,
                    allow_quota_access=allow_quota_access,
                )
            else:
                decision = policy.evaluate_for_quota_resource(
                    source,
                    now=now,
                    quota_available=quota_remaining,
                    quota_resource=quota_resource,
                )
            if resume is not None and resume.terminal and source.available:
                decision = PolicyDecision(True, "quota", "local_completion")
            if not decision.eligible:
                skipped.append(BatchSkipped(source.item_id, source.id, decision.reason))
                continue
            if decision.consumes_quota and source.id in blocked_quota_source_ids:
                skipped.append(
                    BatchSkipped(source.item_id, source.id, "prior_quota_attempt_unresolved")
                )
                continue
            if quota_resource is not None and not decision.consumes_quota:
                continue
            if decision.consumes_quota and quota_remaining is not None and quota_remaining <= 0:
                skipped.append(BatchSkipped(source.item_id, source.id, "quota_exhausted"))
                continue
            if not web_targets:
                skipped.append(BatchSkipped(source.item_id, source.id, "no enabled web target"))
                continue
            return source, target, decision, resume
        return None


def _metadata(work: Work, item: Item, source: Source) -> dict[str, str]:
    return archive_metadata_for_catalog(work, item, source)


@dataclass(frozen=True, slots=True)
class _Selection:
    work: Work
    item: Item
    source: Source
    target: SourceTarget
    decision: PolicyDecision
    resume: object = None


def _candidate_from_selection(
    selection: _Selection,
    *,
    collision_source_ids: set[int],
    archive_positions_by_source: dict[int, int],
) -> BatchCandidate:
    item = selection.item
    source = selection.source
    decision = selection.decision
    if decision.access_strategy is None:
        raise BatchPlanningError(f"Eligible source {source.id} has no access strategy")
    return BatchCandidate(
        item_id=item.id,
        source_id=source.id,
        target_id=selection.target.id,
        site=source.site,
        backend=selection.target.backend,
        target_key=selection.target.target_key,
        locator=selection.target.locator,
        access_strategy=decision.access_strategy,
        capture_session_id=selection.resume.id if selection.resume else None,
        capture_revision=selection.resume.revision if selection.resume else None,
        resume_page_count=len(selection.resume.store.pages) if selection.resume else 0,
        resume_path=str(selection.resume.directory.parent.parent / (source.external_id + ".json")) if selection.resume else None,
        local_completion=bool(selection.resume and selection.resume.terminal),
        metadata=_metadata(selection.work, item, source),
        artifact_prefix=archive_position_prefix(
            archive_positions_by_source.get(source.id, source.display_position)
        ),
        artifact_disambiguator=(
            f"{source.site}-{source.external_id}"
            if source.id in collision_source_ids
            else None
        ),
        access_mode=source.access_mode,
        reason=decision.reason,
        consumes_quota=decision.consumes_quota,
        quota_resource=decision.quota_resource,
        quota_scope=decision.quota_scope,
        quota_limit=decision.quota_limit,
        quota_commit_mode=decision.quota_commit_mode,
        external_id=source.external_id,
        work_id=item.work_id,
        discovery_key=source.discovery_key,
    )


def _collision_source_ids(
    items: Iterable[Item],
    sources: Iterable[Source],
    works_by_id: dict[int, Work],
) -> set[int]:
    return shared_collision_source_ids(works_by_id.values(), items, sources)


def _validate_candidate_archive_paths(
    catalog: CatalogService,
    selections: list[_Selection],
    *,
    library_dir: Path,
    archive_positions_by_source: dict[int, int],
    collision_source_ids: set[int],
    capture_manager=None,
) -> list[str]:
    planned: dict[str, int] = {}
    warnings: list[str] = []
    for selection in selections:
        source = selection.source
        position = archive_positions_by_source.get(source.id, source.display_position)
        disambiguator = (
            f"{source.site}-{source.external_id}"
            if source.id in collision_source_ids
            else None
        )
        stem, title, genre, _order, _author = archive_stem(
            archive_metadata_for_catalog(selection.work, selection.item, source),
            artifact_prefix=archive_position_prefix(position),
            artifact_disambiguator=disambiguator,
        )
        target = library_dir / genre / title / f"{stem}.zip"
        key = _archive_path_key(target)
        prior = planned.get(key)
        if prior is not None and prior != source.id:
            raise BatchPlanningError(
                f"Selected Sources {prior} and {source.id} map to the same archive path "
                f"{target}; resolve the naming collision before Batch"
            )
        planned[key] = source.id
        status_path = (
            library_dir.parent
            / "crawl-status"
            / genre
            / title
            / f"{stem}.json"
        )
        if selection.resume is not None and selection.resume.terminal:
            candidate = _candidate_from_selection(
                selection, collision_source_ids=collision_source_ids,
                archive_positions_by_source=archive_positions_by_source,
            )
            capture_manager.owned_package(selection.resume, candidate, library_dir)
            continue
        try:
            output_preflight = validate_candidate_output_paths(
                catalog,
                work=selection.work,
                item=selection.item,
                source=source,
                target=selection.target,
                archive_path=target,
                status_path=status_path,
            )
        except CandidateOutputPathError as exc:
            raise BatchPlanningError(str(exc)) from exc
        if output_preflight.stale_status is not None:
            warnings.append(
                f"work={selection.work.work_key!r} source={source.id}: existing completed "
                f"status {status_path} is proven to belong to this Source and has no current "
                "ZIP; Batch may refresh the status after a successful capture"
            )
    return warnings


def _archive_path_key(path: Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def _normalize_now(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise BatchPlanningError("now must be a timezone-aware datetime")
    return value.astimezone(JST)


def _source_priority_key(source: Source) -> tuple[int, int, datetime, int]:
    if source.access_mode == "free":
        free_until = _parse_aware(source.free_until, "free_until")
        return (0, 0 if free_until is not None else 1, free_until or _MAX_DATETIME, source.id)
    mode_rank = {
        "owned": 1,
        "quota": 2,
        "paid": 3,
        "unknown": 4,
    }.get(source.access_mode, 5)
    return (mode_rank, 0, _MIN_DATETIME, source.id)


_ORDER_KEY_PATTERN = re.compile(r"(?P<episode>\d+)(?:-(?P<part>前編|後編))?")


def _item_order_key(item: Item) -> tuple[int, int, int, str, int]:
    """Return a stable ascending key without relying on Catalog insertion order."""

    parsed = _parse_episode_order_key(item.order_key)
    if parsed is not None:
        episode, part = parsed
        return (0, episode, part, "", item.id)

    fallback = " ".join(
        (item.order_label or item.item_title or "").split()
    ).casefold()
    return (1, 0, 0, fallback, item.id)


def _discovery_group_ranks(sources: Iterable[Source]) -> dict[str, int]:
    """Return the first Catalog source id for each explicit discovery group."""

    ranks: dict[str, int] = {}
    for source in sources:
        if source.discovery_key is None:
            continue
        previous = ranks.get(source.discovery_key)
        if previous is None or source.id < previous:
            ranks[source.discovery_key] = source.id
    return ranks


def _quota_selection_order_key(
    selection: _Selection,
    group_ranks: dict[str, int],
) -> tuple[object, ...]:
    """Order new quota consumption by Discovery group, then item order.

    Sources without a discovery key are deliberately placed after all explicit
    groups and retain the same stable item-order fallback as other candidates.
    """

    if selection.decision.quota_scope == "work":
        return (
            0,
            selection.work.created_at,
            selection.work.id,
            _published_date_key(selection.source),
            _item_order_key(selection.item),
            -selection.source.id,
        )
    group_rank = group_ranks.get(selection.source.discovery_key)
    if group_rank is None:
        return (1, 0, _item_order_key(selection.item))
    return (0, group_rank, _item_order_key(selection.item))


def _enforce_work_quota_limits(
    selections: list[_Selection], skipped: list[BatchSkipped]
) -> list[_Selection]:
    # Work-scoped limits are independent; site-scoped candidates keep the old allocator.
    by_work: dict[int, list[_Selection]] = defaultdict(list)
    unrestricted: list[_Selection] = []
    for selection in selections:
        decision = selection.decision
        if decision.quota_scope != "work" or decision.quota_limit is None:
            unrestricted.append(selection)
        else:
            by_work[selection.work.id].append(selection)
    accepted = list(unrestricted)
    for work_selections in by_work.values():
        limit = work_selections[0].decision.quota_limit or 0
        ranked = sorted(
            work_selections,
            key=lambda selection: (
                _published_date_key(selection.source),
                _item_order_key(selection.item),
                -selection.source.id,
            ),
        )
        accepted.extend(ranked[:limit])
        skipped.extend(
            BatchSkipped(selection.item.id, selection.source.id, "quota_work_limit")
            for selection in ranked[limit:]
        )
    return accepted


def _published_date_key(source: Source) -> tuple[int, datetime]:
    published = _parse_aware(source.published_at, "published_at")
    return (1, _MAX_DATETIME) if published is None else (0, published)


def _order_by_published_at_within_work(selections: list[_Selection]) -> list[_Selection]:
    """Keep Work order while processing each Work from old to new."""

    by_work: dict[int, list[_Selection]] = defaultdict(list)
    work_order: list[int] = []
    for selection in selections:
        work_id = selection.work.id
        if work_id not in by_work:
            work_order.append(work_id)
        by_work[work_id].append(selection)

    ordered: list[_Selection] = []
    for work_id in work_order:
        ordered.extend(
            sorted(
                by_work[work_id],
                key=lambda selection: (
                    _published_date_key(selection.source),
                    -selection.source.id,
                ),
            )
        )
    return ordered


def _order_by_display_position_within_work_and_key(
    selections: list[_Selection],
) -> list[_Selection]:
    """Keep Work and Discovery-key blocks, then stably sort each by position.

    Work and key order come from first appearance in the current candidate
    pool. A NULL discovery key is one group and keeps its first-appearance
    position. Missing or invalid positions stay stable at the group end.
    """

    by_work: dict[int, list[_Selection]] = defaultdict(list)
    work_order: list[int] = []
    for selection in selections:
        work_id = selection.work.id
        if work_id not in by_work:
            work_order.append(work_id)
        by_work[work_id].append(selection)

    ordered: list[_Selection] = []
    for work_id in work_order:
        by_key: dict[str | None, list[_Selection]] = defaultdict(list)
        key_order: list[str | None] = []
        for selection in by_work[work_id]:
            key = selection.source.discovery_key
            if key not in by_key:
                key_order.append(key)
            by_key[key].append(selection)

        for key in key_order:
            ordered.extend(sorted(by_key[key], key=_display_position_order_key))
    return ordered


def _display_position_order_key(selection: _Selection) -> tuple[int, int]:
    position = selection.source.display_position
    if type(position) is int and position >= 1:
        return (0, position)
    return (1, 0)


def _parse_episode_order_key(value: str | None) -> tuple[int, int] | None:
    if not isinstance(value, str):
        return None
    match = _ORDER_KEY_PATTERN.fullmatch(value.strip())
    if match is None:
        return None
    part = {None: 0, "前編": 0, "後編": 1}[match.group("part")]
    return int(match.group("episode")), part


_MIN_DATETIME = datetime.min.replace(tzinfo=JST)
_MAX_DATETIME = datetime.max.replace(tzinfo=JST)


def _parse_aware(value: str | datetime | None, field: str) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise BatchPlanningError(f"Invalid {field} timestamp: {value!r}") from exc
    else:
        raise BatchPlanningError(f"{field} must be an aware datetime, ISO string, or null")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise BatchPlanningError(f"{field} must be timezone-aware")
    return parsed.astimezone(JST)
