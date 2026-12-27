"""P2 subprocess entry point with one Catalog lock and preflight boundary.

P3 will add durable events around this entry point.  Keeping the lock and the
revalidation in the worker process closes the GUI-to-browser drift window.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
from argparse import Namespace
from collections.abc import Mapping
from pathlib import Path

from screenshot_crawler.auth.env import read_env_file
from screenshot_crawler.batch import BatchExecutionError
from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.cli import (
    BatchInterruptedError,
    _batch_policy_registry,
    _discover_target,
    _discovery_registry,
)
from screenshot_crawler.discovery.pacing import DiscoveryPacer
from screenshot_crawler.discovery.validation import discovery_capability_error
from screenshot_crawler.maintenance.work_deletion_gate import catalog_work_lock
from screenshot_crawler.management.execution import (
    ExecutionPlanService,
    _effective_request_paths,
    _piccoma_ticket_consent_required,
)
from screenshot_crawler.management.inventory import InventoryService
from screenshot_crawler.management.jobs import sanitize_text
from screenshot_crawler.runtime_settings import load_runtime_settings
from screenshot_crawler.site_policies.base import SitePolicyError
from screenshot_crawler.watchlist.service import WatchlistService


class WorkerCancelled(RuntimeError):
    """Cooperative cancellation reached a safe boundary."""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="screenshot-crawler-execution-worker")
    parser.add_argument("--request-json", required=True)
    return parser


def _request_namespace(request: dict[str, object], *, site: str, keys: tuple[str, ...]) -> Namespace:
    root = Path(request.get("catalog_path") or "catalog.sqlite").parent
    return Namespace(
        site=site,
        selected_keys=list(keys),
        catalog=Path(request.get("catalog_path") or "catalog.sqlite"),
        watchlist=Path(request.get("watchlist_path") or "watchlist.yaml"),
        crawler_config=Path(request.get("runtime_path") or "crawler.yaml"),
        env_file=Path(request.get("env_file") or ".env"),
        cdp_endpoint=_request_cdp_endpoint(request),
        output_root=Path(request.get("output_root") or root / "output" / "batch"),
        library_dir=Path(request.get("library_dir") or root / "output" / "Books"),
        metrics_root=Path(request.get("metrics_root") or root / "output" / "metrics"),
        allow_quota_access=_namespace_quota_opt_in(request, site=site),
        grant_only=request.get("resource") if request.get("action") == "grant_only" else None,
        limit=request.get("limit"),
        max_pages=1000,
        max_same_content=3,
        keep_open=False,
    )


def _namespace_quota_opt_in(
    request: Mapping[str, object], *, site: str
) -> bool:
    value = request.get("allow_quota_access", False)
    if type(value) is not bool:
        raise RuntimeError("allow_quota_access must be a boolean")
    sites = request.get("sites")
    consent_required = _piccoma_ticket_consent_required(
        request.get("action"),
        sites if isinstance(sites, (list, tuple)) else (),
        resource=request.get("resource"),
        resources_by_site=request.get("resources_by_site")
        if isinstance(request.get("resources_by_site"), Mapping)
        else None,
    )
    if value and not consent_required:
        raise RuntimeError("Piccoma ticket consent does not match a supported request")
    # This field only authorizes the normal Batch path in the CLI namespace.
    # Grant-only's v2 bit is checked here at the queue boundary and is not a
    # switch that changes the explicitly selected grant resource.
    return (
        value
        and request.get("action") == "batch"
        and site == "piccoma"
    )


def _request_cdp_endpoint(request: dict[str, object]) -> str | None:
    """Resolve an explicit endpoint override transported only in child env."""

    value = request.get("cdp_endpoint")
    if isinstance(value, str) and value:
        return value
    override = os.environ.get("CRAWLER_CDP_ENDPOINT_OVERRIDE")
    return override or None


def _validated_selection(request: dict[str, object]) -> tuple[tuple[str, ...], dict[str, tuple[str, ...]]]:
    raw_selected = request.get("selected_keys")
    if not isinstance(raw_selected, (list, tuple)):
        raise TypeError("invalid selected_keys in execution request")
    selected = tuple(raw_selected)
    if not selected or any(not isinstance(key, str) or not key for key in selected):
        raise RuntimeError("execution request has no valid selected keys")
    if len(set(selected)) != len(selected):
        raise RuntimeError("execution request contains duplicate selected keys")

    raw_by_site = request.get("keys_by_site")
    if isinstance(raw_by_site, Mapping):
        pairs = raw_by_site.items()
    elif isinstance(raw_by_site, (list, tuple)):
        pairs = raw_by_site
    else:
        raise TypeError("invalid keys_by_site in execution request")
    by_site: dict[str, tuple[str, ...]] = {}
    for pair in pairs:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise RuntimeError("invalid site selection in execution request")
        site, raw_keys = pair
        if not isinstance(site, str) or not site or not isinstance(raw_keys, (list, tuple)):
            raise RuntimeError("invalid site selection in execution request")
        if site in by_site:
            raise RuntimeError("duplicate site selection in execution request")
        keys = tuple(raw_keys)
        if not keys or any(not isinstance(key, str) or not key for key in keys):
            raise RuntimeError("invalid site selection keys in execution request")
        if len(set(keys)) != len(keys):
            raise RuntimeError("duplicate site selection keys in execution request")
        by_site[site] = keys
    flattened = tuple(key for keys in by_site.values() for key in keys)
    if set(flattened) != set(selected) or len(flattened) != len(selected):
        raise RuntimeError("site selection does not match selected_keys")
    raw_sites = request.get("sites")
    if not isinstance(raw_sites, (list, tuple)) or tuple(sorted(by_site)) != tuple(sorted(raw_sites)):
        raise RuntimeError("site selection does not match sites")
    return selected, by_site


def _required_fingerprint(request: dict[str, object]) -> str:
    expected = request.get("plan_fingerprint")
    if not isinstance(expected, str) or not expected:
        raise RuntimeError("execution request is missing its confirmation fingerprint")
    return expected


def _fingerprint_kind(request: Mapping[str, object], expected: str) -> str:
    """Return the explicit fingerprint version, preserving old jobs.

    Requests written before ``fingerprint_kind`` have neither the field nor an
    ``inputs-v1:`` prefix.  Those jobs must retain the old Catalog-plan
    revalidation path.  A present but unknown version is unsafe to interpret.
    """

    kind = request.get("fingerprint_kind")
    if kind is None:
        if expected.startswith(ExecutionPlanService.INPUT_FINGERPRINT_V2_PREFIX):
            return "inputs-v2"
        return "inputs-v1" if expected.startswith(ExecutionPlanService.INPUT_FINGERPRINT_PREFIX) else "legacy"
    if not isinstance(kind, str) or kind not in {"inputs-v1", "inputs-v2", "legacy"}:
        raise RuntimeError(f"unsupported execution fingerprint kind: {kind!r}")
    if kind == "inputs-v1" and not expected.startswith(ExecutionPlanService.INPUT_FINGERPRINT_PREFIX):
        raise RuntimeError("inputs-v1 request has an invalid fingerprint")
    if kind == "inputs-v2" and not expected.startswith(ExecutionPlanService.INPUT_FINGERPRINT_V2_PREFIX):
        raise RuntimeError("inputs-v2 request has an invalid fingerprint")
    if kind == "legacy" and expected.startswith((
        ExecutionPlanService.INPUT_FINGERPRINT_PREFIX,
        ExecutionPlanService.INPUT_FINGERPRINT_V2_PREFIX,
    )):
        raise RuntimeError("legacy request has an inputs fingerprint")
    return kind


def _input_fingerprint(request: dict[str, object], *, kind: str = "inputs-v1") -> str:
    """Recompute the lightweight request fingerprint in the worker process."""

    values = dict(request)
    # JobController keeps the transient explicit endpoint out of request.json
    # and transports it through the child environment.
    values["cdp_endpoint"] = _request_cdp_endpoint(request)
    service = ExecutionPlanService()
    if kind == "inputs-v2":
        return service.input_fingerprint_v2(values)
    if kind != "inputs-v1":
        raise RuntimeError(f"unsupported inputs fingerprint kind: {kind}")
    return service.input_fingerprint(values)


def _validate_watchlist_targets(
    request: Mapping[str, object], keys_by_site: Mapping[str, tuple[str, ...]]
) -> dict[str, object]:
    """Validate every selected key still belongs to its queued site."""

    document = WatchlistService(
        str(request["watchlist_path"])
    ).read_document(require_file=True)
    targets = {target.key: target for target in document.targets}
    for site, keys in keys_by_site.items():
        for key in keys:
            target = targets.get(key)
            if target is None:
                raise RuntimeError(f"Watchlist key disappeared before execution: {key}")
            if document.is_archived(target.work_key):
                raise RuntimeError(f"Archived Work: {target.work_key} ({key})")
            if target.site != site:
                raise RuntimeError(
                    f"Watchlist key {key} changed site from {site} to {target.site}"
                )
    return targets


def _validate_grant_resources(
    resources: Mapping[str, str], policies
) -> None:
    """Check resource capability before entering any site operation."""

    for site, resource in sorted(resources.items()):
        try:
            policy = policies.create(site)
            if resource == "all":
                if not policy.grant_only_supported_access_resources():
                    raise SitePolicyError(
                        f"Grant-only access resource is not implemented for site {site}"
                    )
            else:
                policy.validate_grant_only_resource(resource)
        except SitePolicyError as exc:
            raise RuntimeError(str(exc)) from exc


def _validated_resources(
    request: dict[str, object], sites: Mapping[str, tuple[str, ...]]
) -> dict[str, str]:
    if str(request.get("action")) != "grant_only":
        return {}
    raw = request.get("resources_by_site")
    if isinstance(raw, Mapping):
        resources = dict(raw)
    elif request.get("resource") is not None:
        resources = {site: request["resource"] for site in sites}
    else:
        raise RuntimeError("Grant-only request is missing per-site resources")
    if set(resources) != set(sites) or any(
        not isinstance(site, str)
        or not isinstance(resource, str)
        or not resource
        for site, resource in resources.items()
    ):
        raise RuntimeError("Grant-only resources do not match selected sites")
    return resources


def _aggregate_fingerprint(request: dict[str, object], policies) -> str:
    service = ExecutionPlanService()
    _selected, keys_by_site = _validated_selection(request)
    resources = _validated_resources(request, keys_by_site)
    fingerprints = []
    for site, keys in sorted(keys_by_site.items()):
        preview = service.preview_batch(
            str(request["catalog_path"]),
            str(request["watchlist_path"]),
            policies,
            site=site,
            selected_keys=tuple(keys),
            resource=resources.get(site),
            limit=request.get("limit"),
            runtime_path=str(request.get("runtime_path") or "crawler.yaml"),
            library_dir=str(request.get("library_dir") or ""),
            output_root=str(request.get("output_root") or ""),
            metrics_root=str(request.get("metrics_root") or ""),
            env_file=str(request.get("env_file") or ".env"),
            cdp_endpoint=_request_cdp_endpoint(request),
        )
        if preview.blockers:
            raise RuntimeError("preflight blocked: " + "; ".join(preview.blockers))
        fingerprints.append(preview.fingerprint)
    if len(fingerprints) == 1:
        return fingerprints[0]
    return hashlib.sha256(json.dumps(fingerprints, separators=(",", ":")).encode()).hexdigest()


async def _run(
    request: dict[str, object],
    *,
    event_sink=None,
    cancel_check=None,
) -> None:
    action = str(request["action"])
    if action not in {"discover", "batch", "grant_only"}:
        raise RuntimeError(f"unsupported execution action: {action}")
    original_request = request
    expected = _required_fingerprint(original_request)
    fingerprint_kind = _fingerprint_kind(original_request, expected)
    allow_quota_access = original_request.get("allow_quota_access", False)
    if type(allow_quota_access) is not bool:
        raise RuntimeError("allow_quota_access must be a boolean")
    if fingerprint_kind == "inputs-v2" and "allow_quota_access" not in original_request:
        raise RuntimeError("inputs-v2 request is missing allow_quota_access")
    request_sites = original_request.get("sites")
    request_resources = original_request.get("resources_by_site")
    consent_required = _piccoma_ticket_consent_required(
        action,
        request_sites if isinstance(request_sites, (list, tuple)) else (),
        resource=original_request.get("resource"),
        resources_by_site=request_resources
        if isinstance(request_resources, Mapping)
        else None,
    )
    if allow_quota_access and (
        fingerprint_kind != "inputs-v2" or not consent_required
    ):
        raise RuntimeError("Piccoma ticket consent does not match a signed supported request")
    if fingerprint_kind in {"inputs-v1", "inputs-v2"}:
        # Normalize optional paths before signing and before constructing the
        # CLI namespace, keeping defaults identical on both sides.
        paths = _effective_request_paths(original_request)
        request = {
            **original_request,
            "catalog_path": paths["catalog"],
            "watchlist_path": paths["watchlist"],
            "runtime_path": paths["runtime"],
            "env_file": paths["env"],
            "output_root": paths["output_root"],
            "library_dir": paths["library_dir"],
            "metrics_root": paths["metrics_root"],
        }
    catalog_path = Path(str(request["catalog_path"]))
    policies = _batch_policy_registry()
    _selected, keys_by_site = _validated_selection(request)
    resources = _validated_resources(request, keys_by_site)
    piccoma_request_needs_consent = _piccoma_ticket_consent_required(
        action,
        keys_by_site,
        resource=original_request.get("resource"),
        resources_by_site=resources,
    )
    if piccoma_request_needs_consent and (
        fingerprint_kind != "inputs-v2" or allow_quota_access is not True
    ):
        raise RuntimeError(
            "Piccoma request needs fresh confirmation before ticket use"
        )
    if allow_quota_access and not piccoma_request_needs_consent:
        raise RuntimeError("Piccoma ticket consent does not match selected grant resources")
    limit = original_request.get("limit")
    if action in {"batch", "grant_only"} and limit is not None and (
        type(limit) is not int or limit < 1
    ):
        raise RuntimeError("Batch limit must be a positive integer")

    def emit(event_type: str, **fields: object) -> None:
        if event_sink is not None:
            event_sink(event_type, **fields)

    def checkpoint() -> None:
        if cancel_check is not None and cancel_check():
            emit("cancellation_checkpoint", reason="cooperative stop requested")
            raise WorkerCancelled("cooperative stop requested")

    # The same lock remains held while inputs are revalidated and the actual
    # site operation runs.  New requests defer Catalog planning to the CLI
    # path; legacy requests retain their historical preflight below.
    with catalog_work_lock(catalog_path):
        if fingerprint_kind in {"inputs-v1", "inputs-v2"}:
            if _input_fingerprint(request, kind=fingerprint_kind) != expected:
                raise RuntimeError("Watchlist/runtime/environment changed after confirmation")
            targets = _validate_watchlist_targets(request, keys_by_site)
            if _input_fingerprint(request, kind=fingerprint_kind) != expected:
                raise RuntimeError("Watchlist/runtime/environment changed after confirmation")
            if action == "discover" and request.get("mode") == "incremental" and not any(
                targets[key].enabled for key in _selected
            ):
                raise RuntimeError("Discover requires at least one enabled Watchlist key")
            if action == "grant_only":
                _validate_grant_resources(resources, policies)
        else:
            targets = None
        if action == "discover":
            keys = _selected
            mode = str(request.get("mode") or "full")
            if mode not in {"full", "incremental"}:
                raise RuntimeError(f"unsupported Discover mode: {mode}")
            if fingerprint_kind == "legacy":
                snapshot = InventoryService().load(
                    str(request["catalog_path"]),
                    str(request["watchlist_path"]),
                    runtime_path=str(request.get("runtime_path") or "crawler.yaml"),
                )
                preview = ExecutionPlanService().preview(
                    snapshot,
                    keys,
                    action="discover",
                    mode=mode,
                    runtime_path=str(request.get("runtime_path") or "crawler.yaml"),
                    env_file=str(request.get("env_file") or ".env"),
                    cdp_endpoint=_request_cdp_endpoint(request),
                    output_root=str(request.get("output_root") or ""),
                    library_dir=str(request.get("library_dir") or ""),
                    metrics_root=str(request.get("metrics_root") or ""),
                )
                if preview.blockers or preview.fingerprint != expected:
                    raise RuntimeError("Catalog/Watchlist changed after confirmation")
                targets = _validate_watchlist_targets(request, keys_by_site)
            assert targets is not None
            selected = [targets.get(key) for key in keys]
            if any(target is None for target in selected):
                raise RuntimeError("Catalog/Watchlist changed after confirmation")
            # Discovery has no Batch plan; verify identity and key ownership
            # for every target before the first CDP connection.
            if len({target.site for target in selected if target is not None}) == 0:
                raise RuntimeError("no Watchlist keys selected")
            env_path = Path(str(request.get("env_file") or ".env"))
            values = read_env_file(env_path) if env_path.is_file() else {}
            registry = _discovery_registry()
            capability_blockers: list[str] = []
            for target in selected:
                assert target is not None
                if mode == "incremental" and not target.enabled:
                    continue
                error = discovery_capability_error(registry.create(target.site), target, mode)
                if error is not None:
                    capability_blockers.append(f"{target.key}: {error}")
            if capability_blockers:
                raise RuntimeError("Discovery preflight failed: " + "; ".join(capability_blockers))
            pacer = DiscoveryPacer(
                load_runtime_settings(str(request.get("runtime_path") or "crawler.yaml")),
                checkpoint=checkpoint,
            )
            for site, site_keys in sorted(keys_by_site.items()):
                checkpoint()
                emit("task_started", phase=f"discover:{mode}", payload={"site": site})
                for key in site_keys:
                    checkpoint()
                    target = targets.get(key)
                    assert target is not None
                    if mode == "incremental" and not target.enabled:
                        emit("candidate_finished", key=target.key, result="skipped", reason="disabled")
                        print(f"Discovery skipped disabled key: {target.key}", flush=True)
                        continue
                    emit("candidate_started", key=target.key, phase=f"discover:{mode}")
                    try:
                        result = await _discover_target(
                            target=target,
                            mode=mode,
                            catalog=CatalogService(catalog_path),
                            registry=registry,
                            values=values,
                            cli_endpoint=_request_cdp_endpoint(request),
                            pacer=pacer,
                            watchlist=WatchlistService(str(request["watchlist_path"])),
                        )
                    except BaseException as exc:
                        reason = sanitize_text(str(exc)[:1000])
                        emit("candidate_finished", key=target.key, result="failed", reason=reason)
                        print(f"Discovery failed for key {target.key}: {reason}", flush=True)
                        raise
                    observed = getattr(result, "observed_count", None)
                    new = getattr(result, "new_count", None)
                    known = getattr(result, "known_count", None)
                    complete = getattr(result, "complete", None)
                    stopped_reason = getattr(result, "stopped_reason", None)
                    warnings = tuple(getattr(result, "warnings", ()) or ())
                    discovery_payload = {
                        "target": getattr(result, "target_key", target.key),
                        "mode": getattr(result, "mode", mode),
                        "observed": observed,
                        "new": new,
                        "known": known,
                        "complete": complete,
                        "stopped_reason": stopped_reason,
                        "warnings": list(warnings),
                    }
                    error = getattr(result, "error", None)
                    if error is not None:
                        discovery_payload["error"] = error
                    emit(
                        "discovery_result",
                        key=target.key,
                        result="succeeded" if complete is not False else "failed",
                        payload=discovery_payload,
                    )
                    from screenshot_crawler.cli import _print_discovery_result

                    if all(hasattr(result, name) for name in (
                        "target_key", "mode", "observed_count", "new_count", "known_count",
                        "complete", "stopped_reason", "warnings", "error",
                    )):
                        _print_discovery_result(result)
                    else:
                        print(
                            "Discovery incomplete:" if stopped_reason == "incomplete"
                            else "Discovery completed:"
                        )
                        print(f"  target: {discovery_payload['target']}")
                        print(f"  mode: {discovery_payload['mode']}")
                        print(f"  observed: {observed}")
                        print(f"  new: {new}")
                        print(f"  known: {known}")
                        print(f"  complete: {complete}")
                        print(f"  stopped_reason: {stopped_reason}")
                        if error is not None:
                            print(f"  error: {error}")
                        for warning in warnings:
                            print(f"Warning: {warning}")
                    sys.stdout.flush()
                    if complete is False or stopped_reason == "incomplete":
                        emit("candidate_finished", key=target.key, result="failed", reason="incomplete")
                        raise RuntimeError(
                            f"Discovery incomplete for key {target.key}: "
                            f"{result.stopped_reason}"
                        )
                    emit("candidate_finished", key=target.key, result="succeeded")
                emit("task_finished", phase=f"discover:{mode}", result="succeeded", payload={"site": site})
            return

        if fingerprint_kind == "legacy":
            current = _aggregate_fingerprint(request, policies)
            if current != expected:
                raise RuntimeError("Catalog/Watchlist changed after confirmation")
        catalog = CatalogService(catalog_path)
        failed_item_ids: set[int] = set()
        for site, keys in sorted(keys_by_site.items()):
            checkpoint()
            emit("task_started", phase="site", payload={"site": site, "keys": list(keys)})
            site_request = {
                **request,
                "resource": resources.get(site),
                "limit": limit,
            }
            args = _request_namespace(
                site_request,
                site=site,
                keys=tuple(keys),
            )
            batch_summary: dict[str, object] = {}

            def batch_event(
                event_type: str,
                _summary: dict[str, object] = batch_summary,
                **fields: object,
            ) -> None:
                if event_type == "batch_finished":
                    _summary.update(fields)
                emit(event_type, **fields)

            args.event_sink = batch_event
            args.cancel_check = cancel_check
            args.failed_item_ids = failed_item_ids
            from screenshot_crawler.cli import _run_batch_run_locked

            try:
                await _run_batch_run_locked(args, catalog)
            except WorkerCancelled:
                raise
            except BatchInterruptedError as exc:
                emit(
                    "task_failed",
                    phase="site",
                    result="cancelled",
                    reason=str(exc),
                    resource_consumed=None,
                    payload={"site": site},
                )
                raise WorkerCancelled(str(exc)) from exc
            except BaseException as exc:
                emit("task_failed", phase="site", result="failed", error_type=type(exc).__name__,
                     reason=str(exc)[:1000], payload={"site": site})
                raise
            summary_payload = {"site": site}
            if isinstance(batch_summary.get("payload"), dict):
                summary_payload.update(batch_summary["payload"])
            emit(
                "task_finished",
                phase="site",
                result=str(batch_summary.get("result") or "succeeded"),
                reason=batch_summary.get("reason"),
                payload=summary_payload,
            )
        if failed_item_ids:
            raise BatchExecutionError(
                f"Batch finished with {len(failed_item_ids)} failed candidate(s)"
            )


def main() -> None:
    args = _parser().parse_args()
    request = json.loads(args.request_json)
    asyncio.run(_run(request))


if __name__ == "__main__":
    main()
