"""Expand a saved preset into the same signed request used by manual execution."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from screenshot_crawler.management.execution import JobExecutionRequest, build_execution_request
from screenshot_crawler.management.schedule_store import ScheduleConfig, ScheduleContext
from screenshot_crawler.watchlist.service import WatchlistService


def action_capabilities(action: str) -> dict[str, tuple[str, ...]]:
    from screenshot_crawler.cli import (
        _batch_adapter_registry,
        _batch_policy_registry,
        _discovery_registry,
    )

    if action.startswith("discover_"):
        registry = _discovery_registry()
        return {
            site: ()
            for site in registry.sites()
            if action == "discover_full"
            or getattr(registry.create(site), "supports_incremental_discovery", True) is True
        }
    policies = _batch_policy_registry()
    sites = sorted(set(policies.sites()) & set(_batch_adapter_registry({}).sites()))
    if action == "batch_run":
        return dict.fromkeys(sites, ())
    return {
        site: resources
        for site in sites
        if (resources := policies.create(site).grant_only_supported_access_resources())
    }


def validate_schedule_choices(config: ScheduleConfig) -> dict[str, tuple[str, ...]]:
    if config.action == "discover_full" and not config.allow_full_discovery:
        raise ValueError("Full Discovery requires approval including Incremental OFF keys; edit and save the preset")
    capabilities = action_capabilities(config.action)
    resources = dict(config.resources_by_site)
    for site in set(config.sites) | resources.keys():
        if site not in capabilities:
            raise ValueError(f"{site}: the saved action is no longer supported")
        resource = resources.get(site)
        if resource not in (None, "all") and resource not in capabilities[site]:
            raise ValueError(f"{site}: saved resource {resource!r} is no longer supported")
    return capabilities


@dataclass(frozen=True, slots=True)
class PreparedSchedule:
    request: JobExecutionRequest | None
    note: str | None


def prepare_schedule(config: ScheduleConfig, context: ScheduleContext) -> PreparedSchedule:
    capabilities = validate_schedule_choices(config)
    if not Path(context.catalog_path).is_file():
        raise ValueError("bound Catalog is unavailable")
    document = WatchlistService(context.watchlist_path).read_document(require_file=True)
    sites = set(capabilities if config.all_sites else config.sites)
    is_discovery = config.action.startswith("discover_")
    selection = tuple(
        (target.key, target) for target in document.targets
        if target.site in sites and not document.is_archived(target.work_key)
        and (config.action != "discover_incremental" or target.enabled)
    )
    excluded = sorted({target.site for target in document.targets} - sites) if config.all_sites else []
    note = ", ".join(f"{site}: unsupported action, excluded" for site in excluded)
    if not selection:
        return PreparedSchedule(None, "no_candidates" + (f" / {note}" if note else ""))
    resources = dict(config.resources_by_site)
    if config.action == "grant_only":
        resources = {target.site: resources.get(target.site, config.default_resource) for _, target in selection}
    request = build_execution_request(
        "discover" if is_discovery else "batch" if config.action == "batch_run" else "grant_only",
        selection, paths=asdict(context), mode=config.action.removeprefix("discover_") if is_discovery else None,
        limit=config.limit, resources_by_site=resources,
        approve_quota_access=config.allow_resource_consumption, watchlist_revision=document.revision,
    )
    return PreparedSchedule(request, note or None)
