"""Bounded Discovery recovery for quota targets that became accessible."""

from collections.abc import Awaitable, Callable, Collection

from screenshot_crawler.batch.models import BatchCandidate, BatchExecutionError
from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.core.errors import AccessResourceUnavailableError
from screenshot_crawler.discovery.models import DiscoveryResult
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.watchlist.models import WatchlistTarget
from screenshot_crawler.watchlist.service import WatchlistService

MAX_FULL_DISCOVERIES_PER_SITE = 3
FULL_DISCOVERY_TIMEOUT_SECONDS = 180


class QuotaDiscoveryRefresh:
    """One refresh per Work per invocation; no-change disables further site refreshes."""

    def __init__(
        self, catalog: CatalogService, watchlist: WatchlistService,
        *, selected_keys: Collection[str] | None = None,
    ) -> None:
        self.catalog = catalog
        self.watchlist = watchlist
        self.selected_keys = None if selected_keys is None else frozenset(selected_keys)
        self.pending: dict[tuple[str, int, str], BatchCandidate] = {}
        self.processed: set[tuple[str, int]] = set()
        self.refreshed: dict[tuple[str, int], WatchlistTarget] = {}
        self.disabled_sites: set[str] = set()
        self.full_discovery_counts: dict[str, int] = {}
        self.last_skip_reason: str | None = None
        self.stopped_resources: set[tuple[str, str]] = set()

    def stop_resource(self, site: str, resource: str | None) -> None:
        if resource is not None:
            self.stopped_resources.add((site, resource))

    def request(self, candidate: BatchCandidate, error: AccessResourceUnavailableError) -> None:
        if error.refresh_discovery is not True:
            return
        if (
            candidate.access_strategy != "quota" or not candidate.consumes_quota
            or candidate.quota_commit_mode != "after_observed_consumption"
            or candidate.work_id is None or not candidate.quota_resource
            or getattr(error, "resource_consumed", None) is True
            or getattr(error, "__notes__", ()) or error.stop_resource_pass
        ):
            raise BatchExecutionError("Unsafe quota Discovery refresh request") from error
        key = candidate.site, candidate.work_id
        if key not in self.processed and candidate.site not in self.disabled_sites:
            self.pending.setdefault((*key, candidate.quota_resource), candidate)

    async def refresh(
        self, candidate: BatchCandidate,
        discover: Callable[[WatchlistTarget], Awaitable[DiscoveryResult]],
    ) -> WatchlistTarget | None:
        """Refresh only the original key; require exact source identity and public free."""

        self.last_skip_reason = None
        if (candidate.site, candidate.quota_resource) in self.stopped_resources:
            self.last_skip_reason = "resource_pass_stopped"
            return None
        if candidate.site in self.disabled_sites:
            self.last_skip_reason = "site_disabled_after_no_free_change"
            return None
        document = self.watchlist.read_document(require_file=True)
        source = self.catalog.get_source(candidate.source_id)
        item = self.catalog.get_item(candidate.item_id)
        work = self.catalog.get_work(item.work_id)
        if item.status != "pending":
            self.last_skip_reason = "original_item_no_longer_pending"
            return None
        source_target = self.catalog.get_source_target(candidate.target_id)
        targets = [target for target in document.targets if target.key == candidate.discovery_key]
        if (
            len(targets) != 1 or source.discovery_key != candidate.discovery_key
            or source.item_id != candidate.item_id or item.work_id != candidate.work_id
            or source.site != candidate.site or source.external_id != candidate.external_id
            or source_target.source_id != source.id or not source_target.enabled
            or source_target.locator != candidate.locator or source_target.backend != candidate.backend
            or source_target.target_key != candidate.target_key
            or targets[0].site != candidate.site or targets[0].work_key != work.work_key
            or (self.selected_keys is not None and targets[0].key not in self.selected_keys)
            or document.is_archived(work.work_key)
        ):
            raise BatchExecutionError("Quota Discovery refresh ownership changed")
        target = targets[0]
        if not target.enabled:
            self.last_skip_reason = "discovery_disabled"
            return None
        key = candidate.site, candidate.work_id
        if key not in self.processed:
            if self.full_discovery_counts.get(candidate.site, 0) >= MAX_FULL_DISCOVERIES_PER_SITE:
                self.last_skip_reason = "site_full_discovery_limit_3"
                return None
            self.processed.add(key)
            # Charge before awaiting: failure/cancellation cannot refund a run.
            self.full_discovery_counts[candidate.site] = (
                self.full_discovery_counts.get(candidate.site, 0) + 1
            )
            result = await discover(target)
            if (
                result.mode != "full" or result.target_key != target.key
                or result.complete is not True or result.error or result.stopped_reason == "incomplete"
            ):
                raise DiscoveryIncompleteError("Quota recovery requires complete scoped Full Discovery")
            self.refreshed[key] = target
        elif self.refreshed.get(key) != target:
            return None
        refreshed = self.catalog.get_source(candidate.source_id)
        refreshed_target = self.catalog.get_source_target(candidate.target_id)
        if (
            refreshed.external_id != source.external_id or refreshed.item_id != source.item_id
            or refreshed.site != source.site or refreshed.discovery_key != source.discovery_key
            or (refreshed_target.source_id, refreshed_target.backend, refreshed_target.locator,
                refreshed_target.target_key, refreshed_target.enabled)
            != (source_target.source_id, source_target.backend, source_target.locator,
                source_target.target_key, source_target.enabled)
            or self.watchlist.read_document(require_file=True) != document
        ):
            raise BatchExecutionError("Quota Discovery refresh changed ownership")
        if refreshed.access_mode != "free" or not refreshed.available:
            self.disabled_sites.add(candidate.site)
            self.last_skip_reason = "target_not_public_free_after_discovery"
            return None
        return target
