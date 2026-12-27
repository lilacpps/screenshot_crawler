"""Qt-independent planning DTOs for the Windows execution controls.

The inventory GUI uses this module for the confirmation boundary.  It only
reads the immutable P1 snapshot; browser sessions and Catalog mutations stay
outside the preview path.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Literal

from screenshot_crawler.auth.env import read_env_file
from screenshot_crawler.batch import BatchPlanner
from screenshot_crawler.catalog import CatalogError, CatalogService
from screenshot_crawler.catalog.schema import validate_existing_schema
from screenshot_crawler.core.browser import resolve_cdp_endpoint
from screenshot_crawler.discovery.validation import discovery_capability_error
from screenshot_crawler.management.inventory import InventoryService
from screenshot_crawler.management.models import InventorySnapshot, KeyInventory
from screenshot_crawler.site_policies import SitePolicyRegistry
from screenshot_crawler.watchlist.models import WatchlistTarget
from screenshot_crawler.watchlist.service import WatchlistService

ExecutionAction = Literal["discover", "batch", "grant_only"]


def _piccoma_ticket_consent_required(
    action: object,
    sites: Iterable[object],
    *,
    resource: object = None,
    resources_by_site: Mapping[object, object] | Iterable[tuple[object, object]] | None = None,
) -> bool:
    """Whether a queued Piccoma action can newly use binge-free tickets.

    Normal Piccoma Batch retains its existing consent bit. In grant-only,
    work_ticket is an explicit waitfree/¥0+ selection; `all` and binge_ticket
    can select binge-free and therefore require the same signed v2 marker.
    """

    try:
        site_names = {site for site in sites if isinstance(site, str)}
    except TypeError:
        return False
    if "piccoma" not in site_names:
        return False
    if action == "batch":
        return True
    if action != "grant_only":
        return False
    if isinstance(resources_by_site, Mapping):
        piccoma_resource = resources_by_site.get("piccoma", resource)
    elif resources_by_site is not None:
        try:
            piccoma_resource = dict(resources_by_site).get("piccoma", resource)
        except (TypeError, ValueError):
            return False
    else:
        piccoma_resource = resource
    return piccoma_resource in {"all", "binge_ticket"}


def _file_fingerprint(path: str | Path | None) -> tuple[str, str]:
    if path is None:
        return "", "missing"
    resolved = str(Path(path).resolve())
    try:
        digest = hashlib.sha256(Path(resolved).read_bytes()).hexdigest()
    except OSError:
        digest = "missing"
    return resolved, digest


def _path_identity(path: str | Path | None) -> str:
    """Return a stable path identity without reading the file contents."""

    if path is None:
        return ""
    return str(Path(path).resolve())


def _effective_request_paths(values: Mapping[str, object]) -> dict[str, str]:
    """Apply the same path defaults used by the worker's CLI namespace."""

    catalog = Path(str(values.get("catalog_path") or "catalog.sqlite"))
    root = catalog.parent
    return {
        "catalog": str(catalog),
        "watchlist": str(values.get("watchlist_path") or "watchlist.yaml"),
        "runtime": str(values.get("runtime_path") or "crawler.yaml"),
        "env": str(values.get("env_file") or ".env"),
        "output_root": str(values.get("output_root") or root / "output" / "batch"),
        "library_dir": str(values.get("library_dir") or root / "output" / "Books"),
        "metrics_root": str(values.get("metrics_root") or root / "output" / "metrics"),
    }


def _effective_endpoint_hash(
    site: str, *, env_file: str | None, cdp_endpoint: str | None
) -> str:
    values = {}
    if env_file is not None and Path(env_file).is_file():
        values = read_env_file(env_file)
    endpoint = resolve_cdp_endpoint(site=site, cli_endpoint=cdp_endpoint, values=values)
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()


class ReadOnlyCatalogService(CatalogService):
    """CatalogService facade that cannot initialize or mutate a database."""

    @contextmanager
    def _connection(self, *, initialize_schema: bool = True):
        if not self.path.is_file():
            raise CatalogError(f"Catalog database not found: {self.path}")
        try:
            with self.path.open("rb") as stream:
                header = stream.read(20)
            if header.startswith(b"SQLite format 3\x00") and 2 in header[18:20]:
                raise CatalogError("WAL Catalog cannot be used for a read-only preview")
            connection = sqlite3.connect(
                f"{self.path.resolve().as_uri()}?mode=ro", uri=True, timeout=2
            )
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA query_only = ON")
            validate_existing_schema(connection)
        except (sqlite3.Error, ValueError) as exc:
            raise CatalogError(f"Could not read Catalog database '{self.path}': {exc}") from exc
        try:
            yield connection
        finally:
            connection.close()

    _read_only_connection = _connection


@dataclass(frozen=True, slots=True)
class ExecutionSelection:
    """An explicit, immutable Watchlist-key selection.

    ``None`` is intentionally never used here: an empty ``frozenset`` means
    no work and cannot be interpreted as a whole-site request.
    """

    selected_keys: frozenset[str]

    @classmethod
    def from_keys(cls, keys: Iterable[str]) -> ExecutionSelection:
        values = tuple(keys)
        if any(not isinstance(value, str) or not value for value in values):
            raise ValueError("selected keys must be non-empty strings")
        if len(values) != len(set(values)):
            raise ValueError("selected keys must be unique")
        return cls(frozenset(values))


@dataclass(frozen=True, slots=True)
class JobExecutionRequest:
    """Stable request passed from GUI to a future worker/job queue."""

    action: ExecutionAction
    selected_keys: frozenset[str]
    sites: tuple[str, ...]
    keys_by_site: tuple[tuple[str, tuple[str, ...]], ...] = ()
    mode: str | None = None
    resource: str | None = None
    resources_by_site: tuple[tuple[str, str], ...] = ()
    limit: int | None = None
    catalog_path: str | None = None
    watchlist_path: str | None = None
    runtime_path: str | None = None
    env_file: str | None = None
    cdp_endpoint: str | None = None
    output_root: str | None = None
    library_dir: str | None = None
    metrics_root: str | None = None
    plan_fingerprint: str = ""
    # ``None`` identifies requests persisted before the lightweight input
    # fingerprint contract.  It is intentionally optional for legacy jobs.
    fingerprint_kind: str | None = None
    allow_quota_access: bool = False


def build_execution_request(
    action: ExecutionAction,
    selection: Iterable[tuple[str, WatchlistTarget]],
    *,
    paths: Mapping[str, str],
    mode: str | None = None,
    resources_by_site: Mapping[str, str] | None = None,
    limit: int | None = None,
    approve_quota_access: bool,
    discovery_registry=None,
    watchlist_revision: str | None = None,
) -> JobExecutionRequest:
    """Sign a concrete, nonempty set of selected keys for the existing worker."""
    by_site: dict[str, list[str]] = {}
    selected: set[str] = set()
    if action not in {"discover", "batch", "grant_only"}:
        raise ValueError("unknown execution action")
    for identity, target in sorted(selection, key=lambda pair: pair[0]):
        if identity != target.key or identity in selected:
            raise ValueError(f"invalid Watchlist key selection: {identity}")
        selected.add(identity)
        by_site.setdefault(target.site, []).append(identity)
        if action == "discover" and (mode == "full" or target.enabled):
            if discovery_registry is None:
                from screenshot_crawler.cli import _discovery_registry

                discovery_registry = _discovery_registry()
            try:
                problem = discovery_capability_error(discovery_registry.create(target.site), target, str(mode))
            except (KeyError, ValueError) as exc:
                raise ValueError(f"{identity}: Discovery capability is unavailable: {exc}") from exc
            if problem:
                raise ValueError(f"{identity}: {problem}")
    if not selected:
        raise ValueError("no managed Watchlist keys selected")
    resources = dict(resources_by_site or {})
    if action == "grant_only" and set(by_site) != resources.keys():
        raise ValueError("Grant-only requires a resource for every selected site")
    if action == "discover" and mode not in {"incremental", "full"}:
        raise ValueError("invalid Discovery mode")
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError("limit must be at least 1")
    consent_required = _piccoma_ticket_consent_required(action, by_site, resources_by_site=resources)
    if consent_required and not approve_quota_access:
        raise ValueError("explicit approval of free ticket consumption is required")
    request = JobExecutionRequest(
        action=action,
        selected_keys=frozenset(selected),
        sites=tuple(sorted(by_site)),
        keys_by_site=tuple((site, tuple(by_site[site])) for site in sorted(by_site)),
        mode=mode,
        resources_by_site=tuple(sorted(resources.items())),
        limit=limit,
        fingerprint_kind="inputs-v2" if consent_required else "inputs-v1",
        allow_quota_access=consent_required,
        **paths,
    )
    service = ExecutionPlanService()
    fingerprint = service.input_fingerprint_v2 if consent_required else service.input_fingerprint
    return replace(request, plan_fingerprint=fingerprint(request, watchlist_revision=watchlist_revision))


def execution_request_payload(request: JobExecutionRequest) -> dict[str, object]:
    """Return the JSON-safe worker payload for one confirmed request."""

    payload = asdict(request)
    payload["selected_keys"] = sorted(request.selected_keys)
    payload["sites"] = list(request.sites)
    payload["keys_by_site"] = {
        site: list(keys) for site, keys in request.keys_by_site
    }
    payload["resources_by_site"] = {
        site: resource for site, resource in request.resources_by_site
    }
    return payload


@dataclass(frozen=True, slots=True)
class ExecutionPlanPreview:
    action: ExecutionAction
    selection: ExecutionSelection
    sites: tuple[str, ...]
    mode: str | None
    resource: str | None
    limit: int | None
    candidate_count: int
    skipped_count: int
    skipped: tuple[tuple[str, str], ...]
    blockers: tuple[str, ...]
    warnings: tuple[str, ...]
    fingerprint: str
    resources_by_site: tuple[tuple[str, str], ...] = ()
    work_names: tuple[str, ...] = ()
    allow_quota_access: bool = False

    @property
    def can_confirm(self) -> bool:
        return bool(self.selection.selected_keys) and not self.blockers

    def request(self, snapshot: InventorySnapshot) -> JobExecutionRequest:
        if not self.can_confirm:
            raise ValueError("execution preview is blocked")
        request = JobExecutionRequest(
            action=self.action,
            selected_keys=self.selection.selected_keys,
            sites=self.sites,
            keys_by_site=tuple(
                (site, tuple(sorted(identity for identity in self.selection.selected_keys
                                   if next((key.site for key in snapshot.keys if key.identity == identity), None) == site)))
                for site in self.sites
            ),
            mode=self.mode,
            resource=self.resource,
            resources_by_site=self.resources_by_site,
            limit=self.limit,
            catalog_path=snapshot.catalog_path,
            watchlist_path=snapshot.watchlist_path,
            plan_fingerprint=self.fingerprint,
            allow_quota_access=self.allow_quota_access,
        )
        if not self.allow_quota_access:
            return request
        if not _piccoma_ticket_consent_required(
            self.action,
            self.sites,
            resource=self.resource,
            resources_by_site=self.resources_by_site,
        ):
            raise ValueError("Piccoma ticket consent does not match a supported request")
        service = ExecutionPlanService()
        return replace(
            request,
            fingerprint_kind="inputs-v2",
            plan_fingerprint=service.input_fingerprint_v2(request),
        )


class ExecutionPlanService:
    """Build a read-only preview from a loaded InventorySnapshot."""

    INPUT_FINGERPRINT_PREFIX = "inputs-v1:"
    INPUT_FINGERPRINT_V2_PREFIX = "inputs-v2:"

    def input_fingerprint(
        self, request: JobExecutionRequest | Mapping[str, object], *, watchlist_revision: str | None = None,
    ) -> str:
        """Fingerprint execution inputs without reading Catalog contents.

        This is the lightweight confirmation contract used by the GUI queue.
        Watchlist, runtime, and env contents are signed because they define
        the request boundary; Catalog rows remain deliberately outside the
        fingerprint so the worker can plan against the latest Catalog while
        holding its job lock.
        """

        if isinstance(request, JobExecutionRequest):
            values: Mapping[str, object] = asdict(request)
        elif isinstance(request, Mapping):
            values = request
        else:
            raise TypeError("request must be JobExecutionRequest or a mapping")

        raw_selected = values.get("selected_keys")
        if isinstance(raw_selected, (set, frozenset, tuple, list)):
            selected = sorted(str(value) for value in raw_selected)
        else:
            raise TypeError("request selected_keys must be a sequence")
        raw_sites = values.get("sites")
        if not isinstance(raw_sites, (tuple, list, set, frozenset)):
            raise TypeError("request sites must be a sequence")
        sites = sorted(str(value) for value in raw_sites)

        raw_by_site = values.get("keys_by_site")
        if isinstance(raw_by_site, Mapping):
            by_site_pairs = raw_by_site.items()
        elif isinstance(raw_by_site, (tuple, list)):
            by_site_pairs = raw_by_site
        else:
            raise TypeError("request keys_by_site must be a mapping or pairs")
        keys_by_site: dict[str, list[str]] = {}
        for pair in by_site_pairs:
            if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                raise ValueError("request keys_by_site contains an invalid entry")
            site, raw_keys = pair
            if not isinstance(site, str) or not isinstance(raw_keys, (tuple, list, set, frozenset)):
                raise TypeError("request keys_by_site contains invalid values")
            keys_by_site[site] = sorted(str(value) for value in raw_keys)

        raw_resources = values.get("resources_by_site")
        if isinstance(raw_resources, Mapping):
            resources_by_site = {str(site): str(resource) for site, resource in raw_resources.items()}
        elif isinstance(raw_resources, (tuple, list)):
            resources_by_site = {
                str(pair[0]): str(pair[1])
                for pair in raw_resources
                if isinstance(pair, (tuple, list)) and len(pair) == 2
            }
            if len(resources_by_site) != len(raw_resources):
                raise TypeError("request resources_by_site contains an invalid entry")
        else:
            raise TypeError("request resources_by_site must be a mapping or pairs")

        paths = _effective_request_paths(values)
        env_file = paths["env"]
        watchlist_input = _file_fingerprint(paths["watchlist"])
        if watchlist_revision is not None and watchlist_input[1] != watchlist_revision:
            raise ValueError("Watchlist changed while preparing the execution request")
        payload = {
            "version": self.INPUT_FINGERPRINT_PREFIX.removesuffix(":"),
            "action": values.get("action"),
            "selected_keys": selected,
            "sites": sites,
            "keys_by_site": {
                site: keys_by_site[site] for site in sorted(keys_by_site)
            },
            "mode": values.get("mode"),
            "resource": values.get("resource"),
            "resources_by_site": {
                site: resources_by_site[site] for site in sorted(resources_by_site)
            },
            "limit": values.get("limit"),
            "paths": {
                # Catalog identity is signed, but its contents are intentionally
                # excluded so current Catalog planning remains authoritative.
                "catalog": _path_identity(paths["catalog"]),
                "watchlist": watchlist_input,
                "runtime": _file_fingerprint(paths["runtime"]),
                "env": _file_fingerprint(env_file),
                "output_root": _path_identity(paths["output_root"]),
                "library_dir": _path_identity(paths["library_dir"]),
                "metrics_root": _path_identity(paths["metrics_root"]),
            },
            "endpoint_identities": {
                site: _effective_endpoint_hash(
                    site,
                    env_file=str(env_file) if env_file is not None else None,
                    cdp_endpoint=(
                        str(values["cdp_endpoint"])
                        if values.get("cdp_endpoint") is not None else None
                    ),
                )
                for site in sites
            },
        }
        # Previously confirmed Full jobs skipped OFF keys. Require a fresh
        # request when upgrading to the incremental-only switch contract.
        if values.get("action") == "discover" and values.get("mode") == "full":
            payload["discovery_switch_scope"] = "incremental"
        digest = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return f"{self.INPUT_FINGERPRINT_PREFIX}{digest}"

    def input_fingerprint_v2(
        self, request: JobExecutionRequest | Mapping[str, object], *, watchlist_revision: str | None = None,
    ) -> str:
        """Fingerprint the v1 contract plus the signed Piccoma queue-consent bit."""

        if isinstance(request, JobExecutionRequest):
            values: Mapping[str, object] = asdict(request)
        elif isinstance(request, Mapping):
            values = request
        else:
            raise TypeError("request must be JobExecutionRequest or a mapping")
        allow_quota_access = values.get("allow_quota_access", False)
        if type(allow_quota_access) is not bool:
            raise TypeError("request allow_quota_access must be a boolean")
        v1 = self.input_fingerprint(request, watchlist_revision=watchlist_revision)
        payload = {
            "version": self.INPUT_FINGERPRINT_V2_PREFIX.removesuffix(":"),
            "inputs_v1": v1.removeprefix(self.INPUT_FINGERPRINT_PREFIX),
            "allow_quota_access": allow_quota_access,
        }
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return f"{self.INPUT_FINGERPRINT_V2_PREFIX}{digest}"

    def preview(
        self,
        snapshot: InventorySnapshot,
        selection: ExecutionSelection | Iterable[str],
        *,
        action: ExecutionAction,
        mode: str | None = None,
        resource: str | None = None,
        limit: int | None = None,
        runtime_path: str | None = None,
        env_file: str | None = None,
        cdp_endpoint: str | None = None,
        output_root: str | None = None,
        library_dir: str | None = None,
        metrics_root: str | None = None,
        allow_quota_access: bool = False,
    ) -> ExecutionPlanPreview:
        if type(allow_quota_access) is not bool:
            raise TypeError("allow_quota_access must be a boolean")
        selected = (
            selection
            if isinstance(selection, ExecutionSelection)
            else ExecutionSelection.from_keys(selection)
        )
        input_paths_before = {
            "catalog": _file_fingerprint(snapshot.catalog_path),
            "watchlist": _file_fingerprint(snapshot.watchlist_path),
            "runtime": _file_fingerprint(runtime_path or "crawler.yaml"),
            "env": _file_fingerprint(env_file),
        }
        key_by_identity = {key.identity: key for key in snapshot.keys}
        blockers: list[str] = []
        warnings: list[str] = []
        skipped: list[tuple[str, str]] = []
        selected_records: list[KeyInventory] = []
        for identity in sorted(selected.selected_keys):
            key = key_by_identity.get(identity)
            if key is None:
                blockers.append(f"unknown Watchlist key: {identity}")
                continue
            if key.work_key in snapshot.archived_work_keys:
                skipped.append((identity, f"Archived Work: {key.work_key}"))
                continue
            selected_records.append(key)
            if key.target is None:
                skipped.append((identity, "unmanaged"))
                continue
            if not key.target.enabled and not (action == "discover" and mode == "full"):
                skipped.append((identity, "disabled"))
            if action != "discover" and key.summary.sync_status in {"binding_mismatch", "error"}:
                blockers.append(
                    f"{identity}: Scope/Watchlist state is {key.summary.sync_status}"
                )
            if key.summary.diagnostics:
                warnings.extend(f"{identity}: {value}" for value in key.summary.diagnostics)

        sites = tuple(sorted({key.site for key in selected_records if key.target is not None}))
        consent_required = _piccoma_ticket_consent_required(
            action, sites, resource=resource
        )
        if allow_quota_access and not consent_required:
            blockers.append("Piccoma ticket consent does not match a supported request")
        allow_quota_access = consent_required
        candidate_count = 0
        for key in selected_records:
            counts = key.summary.counts
            if counts is None:
                continue
            if action == "discover":
                candidate_count += 1 if key.target is not None and (mode == "full" or key.target.enabled) else 0
            else:
                candidate_count += counts.direct + counts.quota
        eligible_keys = {key.identity for key in selected_records}
        if not eligible_keys:
            blockers.append("no Watchlist keys selected")
        if any(reason.startswith("Archived Work:") for _, reason in skipped):
            selected = ExecutionSelection.from_keys(
                identity for identity in selected.selected_keys if identity in eligible_keys
            )
        if action == "discover" and not any(
            key.target is not None and (mode == "full" or key.target.enabled) for key in selected_records
        ):
            blockers.append("Discover requires at least one enabled Watchlist key")
        if limit is not None and limit < 1:
            blockers.append("limit must be at least 1")
        if action == "grant_only" and resource is None:
            blockers.append("Grant-only requires an explicit resource or all")
        if action == "grant_only":
            warnings.append("Grant-only may consume a site entitlement or quota")
        input_paths_after = {
            "catalog": _file_fingerprint(snapshot.catalog_path),
            "watchlist": _file_fingerprint(snapshot.watchlist_path),
            "runtime": _file_fingerprint(runtime_path or "crawler.yaml"),
            "env": _file_fingerprint(env_file),
        }
        if input_paths_before != input_paths_after:
            blockers.append("Catalog/Watchlist/runtime changed while building preview")

        payload = {
            "action": action,
            "keys": sorted(selected.selected_keys),
            "catalog_path": snapshot.catalog_path,
            "watchlist_path": snapshot.watchlist_path,
            "runtime_path": str(runtime_path or "crawler.yaml"),
            "output_root": str(output_root or "output/batch"),
            "library_dir": str(library_dir or "output/Books"),
            "metrics_root": str(metrics_root or "output/metrics"),
            "endpoint_identities": {
                site: _effective_endpoint_hash(
                    site, env_file=env_file, cdp_endpoint=cdp_endpoint
                )
                for site in sites
            },
            "input_paths": {
                **input_paths_before,
            },
            "input_paths_after": input_paths_after,
            "targets": [
                {
                    "identity": key.identity,
                    "site": key.site,
                    "work_key": key.work_key,
                    "url": key.target.url if key.target is not None else None,
                    "enabled": key.target.enabled if key.target is not None else None,
                    "sync_status": key.summary.sync_status,
                }
                for key in selected_records
            ],
            "sites": sites,
            "mode": mode,
            "resource": resource,
            "limit": limit,
            "candidates": candidate_count,
            "skipped": skipped,
            "blockers": blockers,
        }
        if allow_quota_access:
            payload["allow_quota_access"] = True
        if action == "discover" and mode == "full":
            payload["discovery_switch_scope"] = "incremental"
        fingerprint = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return ExecutionPlanPreview(
            action=action,
            selection=selected,
            sites=sites,
            mode=mode,
            resource=resource,
            limit=limit,
            candidate_count=candidate_count,
            skipped_count=len(skipped),
            skipped=tuple(skipped),
            blockers=tuple(dict.fromkeys(blockers)),
            warnings=tuple(dict.fromkeys(warnings)),
            fingerprint=fingerprint,
            work_names=tuple(sorted({key.title or key.work_key for key in selected_records})),
            allow_quota_access=allow_quota_access,
        )

    def preview_batch(
        self,
        catalog_path: str,
        watchlist_path: str,
        policies: SitePolicyRegistry,
        *,
        site: str,
        selected_keys: Iterable[str],
        resource: str | None = None,
        limit: int | None = None,
        runtime_path: str | None = None,
        library_dir: str | None = None,
        output_root: str | None = None,
        metrics_root: str | None = None,
        env_file: str | None = None,
        cdp_endpoint: str | None = None,
        allow_quota_access: bool = False,
    ) -> ExecutionPlanPreview:
        """Build an actual BatchPlanner plan through a read-only Catalog facade."""

        if type(allow_quota_access) is not bool:
            raise TypeError("allow_quota_access must be a boolean")
        action = "grant_only" if resource is not None else "batch"
        consent_required = _piccoma_ticket_consent_required(
            action, (site,), resource=resource
        )
        if allow_quota_access and not consent_required:
            raise ValueError("Piccoma ticket consent does not match a supported request")
        allow_quota_access = consent_required

        selection = ExecutionSelection.from_keys(selected_keys)
        input_paths = {
            "catalog": _file_fingerprint(catalog_path),
            "watchlist": _file_fingerprint(watchlist_path),
            "runtime": _file_fingerprint(runtime_path or "crawler.yaml"),
            "env": _file_fingerprint(env_file),
        }
        catalog = ReadOnlyCatalogService(catalog_path)
        inventory = InventoryService().load(
            catalog_path,
            watchlist_path,
            runtime_path=runtime_path or "crawler.yaml",
        )
        sync_blockers = []
        key_map = {key.identity: key for key in inventory.keys}
        archived_keys = {
            identity for identity in selection.selected_keys
            if identity in key_map and key_map[identity].work_key in inventory.archived_work_keys
        }
        selection = ExecutionSelection.from_keys(
            identity for identity in selection.selected_keys if identity not in archived_keys
        )
        for identity in selection.selected_keys:
            key = key_map.get(identity)
            if key is None:
                sync_blockers.append(f"unknown Watchlist key: {identity}")
            elif key.summary.sync_status in {"binding_mismatch", "error"}:
                sync_blockers.append(
                    f"{identity}: Scope/Watchlist state is {key.summary.sync_status}"
                )
        planner = BatchPlanner(
            catalog,
            policies,
            watchlist=WatchlistService(watchlist_path),
            library_dir=library_dir or catalog.path.parent / "Books",
        )
        resources = (
            tuple(policies.create(site).grant_only_supported_access_resources())
            if resource == "all"
            else (resource,)
        )
        if resource == "all" and not resources:
            raise ValueError(f"Site {site!r} does not support Grant-only")
        plans = [
            planner.plan(**{
                "site": site,
                "selected_keys": selection.selected_keys,
                "quota_resource": current_resource,
                "output_mode": "grant_only" if current_resource is not None else "capture",
                **({"allow_quota_access": True} if allow_quota_access else {}),
            })
            for current_resource in resources or (None,)
        ]
        blockers = list(sync_blockers)
        if not selection.selected_keys:
            blockers.append("no Watchlist keys selected")
        warnings = [warning for item in plans for warning in item.warnings]
        warnings.extend(f"Archived Work skipped: {identity}" for identity in sorted(archived_keys))
        warnings.extend(
            f"{identity}: {note}; using saved acquisition flags"
            for identity in selection.selected_keys if identity in key_map
            for note in key_map[identity].summary.diagnostics
        )
        for current_resource, plan in zip(resources or (None,), plans):
            if plan.quota_available is not None:
                resource_label = current_resource or "default"
                warnings.append(
                    f"site={site} resource={resource_label} "
                    f"quota available={plan.quota_available}"
                )
        if resource is not None:
            warnings.append("Grant-only may consume a site entitlement or quota")
        if limit is not None and limit < 1:
            blockers.append("limit must be at least 1")
        after_paths = {
            "catalog": _file_fingerprint(catalog_path),
            "watchlist": _file_fingerprint(watchlist_path),
            "runtime": _file_fingerprint(runtime_path or "crawler.yaml"),
            "env": _file_fingerprint(env_file),
        }
        if input_paths != after_paths:
            blockers.append("Catalog/Watchlist/runtime changed while building preview")
        all_candidates = [candidate for item in plans for candidate in item.candidates]
        candidates = all_candidates if limit is None else all_candidates[:limit]
        payload = {
            "action": "grant_only" if resource is not None else "batch",
            "keys": sorted(selection.selected_keys),
            "site": site,
            "resource": resource,
            "limit": limit,
            "catalog_path": str(catalog_path),
            "watchlist_path": str(watchlist_path),
            "runtime_path": str(runtime_path or "crawler.yaml"),
            "library_dir": str(library_dir or catalog.path.parent / "Books"),
            "output_root": str(output_root or catalog.path.parent / "output" / "batch"),
            "metrics_root": str(metrics_root or catalog.path.parent / "output" / "metrics"),
            "cdp_endpoint": cdp_endpoint,
            "endpoint_identity": _effective_endpoint_hash(
                site, env_file=env_file, cdp_endpoint=cdp_endpoint
            ),
            "input_paths": input_paths,
            "input_paths_after": after_paths,
            "candidates": [
                {
                    "item_id": candidate.item_id,
                    "source_id": candidate.source_id,
                    "target_id": candidate.target_id,
                    "discovery_key": candidate.discovery_key,
                    "locator": candidate.locator,
                    "artifact_prefix": candidate.artifact_prefix,
                    "artifact_disambiguator": candidate.artifact_disambiguator,
                    "access_strategy": candidate.access_strategy,
                    "access_mode": candidate.access_mode,
                    "capture_session_id": candidate.capture_session_id,
                    "capture_revision": candidate.capture_revision,
                    "resume_page_count": candidate.resume_page_count,
                    "local_completion": candidate.local_completion,
                    "consumes_quota": candidate.consumes_quota,
                    "quota_resource": candidate.quota_resource,
                    "quota_scope": candidate.quota_scope,
                    "quota_limit": candidate.quota_limit,
                    "quota_commit_mode": candidate.quota_commit_mode,
                    "external_id": candidate.external_id,
                    "work_id": candidate.work_id,
                    "metadata": candidate.metadata,
                }
                for candidate in candidates
            ],
            "skips": [
                (skip.item_id, skip.source_id, skip.reason)
                for item in plans
                for skip in item.skipped
            ],
            "warnings": warnings,
        }
        if allow_quota_access:
            payload["allow_quota_access"] = True
        fingerprint = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return ExecutionPlanPreview(
            action="grant_only" if resource is not None else "batch",
            selection=selection,
            sites=(site,),
            mode=None,
            resource=resource,
            limit=limit,
            candidate_count=len(candidates),
            skipped_count=sum(len(item.skipped) for item in plans),
            skipped=tuple(
                (str(skip.source_id or skip.item_id), skip.reason)
                for item in plans
                for skip in item.skipped
            ),
            blockers=tuple(blockers),
            warnings=tuple(dict.fromkeys(warnings)),
            fingerprint=fingerprint,
            resources_by_site=((site, resource),) if resource is not None else (),
            work_names=tuple(
                sorted({key.title or key.work_key for key in key_map.values()
                        if key.identity in selection.selected_keys})
            ),
            allow_quota_access=allow_quota_access,
        )


__all__ = [
    "ExecutionAction",
    "ExecutionPlanPreview",
    "ExecutionPlanService",
    "ExecutionSelection",
    "JobExecutionRequest",
    "execution_request_payload",
]
