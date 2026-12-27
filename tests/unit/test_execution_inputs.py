"""Focused tests for the lightweight GUI-to-worker execution contract."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.execution_worker import _run
from screenshot_crawler.management.execution import ExecutionPlanService
from screenshot_crawler.management.inventory import InventoryService
from screenshot_crawler.watchlist.models import WatchlistTarget
from screenshot_crawler.watchlist.service import WatchlistService


@pytest.fixture(autouse=True)
def _isolate_default_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def _watchlist(path: Path, *, key: str = "key-a", site: str = "mangaone") -> None:
    WatchlistService(path).apply_edit([
        WatchlistTarget(
            key=key,
            work_key="work-a",
            site=site,
            url="https://example.invalid/work-a",
            label="Work A",
        )
    ])


def _request(
    tmp_path: Path, *, action: str = "batch", site: str = "mangaone"
) -> dict[str, object]:
    watchlist = tmp_path / "watchlist.yaml"
    _watchlist(watchlist, site=site)
    runtime = tmp_path / "runtime.yaml"
    runtime.write_text("sites: {}\n", encoding="utf-8")
    env = tmp_path / ".env"
    env.write_text("CRAWLER_CDP_ENDPOINT=http://127.0.0.1:9222\n", encoding="utf-8")
    request: dict[str, object] = {
        "action": action,
        "mode": "full" if action == "discover" else None,
        "selected_keys": ["key-a"],
        "sites": [site],
        "keys_by_site": {site: ["key-a"]},
        "resources_by_site": {site: "all"} if action == "grant_only" else {},
        "catalog_path": str(tmp_path / "catalog.sqlite"),
        "watchlist_path": str(watchlist),
        "runtime_path": str(runtime),
        "env_file": str(env),
        "output_root": str(tmp_path / "output"),
        "library_dir": str(tmp_path / "Books"),
        "metrics_root": str(tmp_path / "metrics"),
        "fingerprint_kind": "inputs-v1",
    }
    request["plan_fingerprint"] = ExecutionPlanService().input_fingerprint(request)
    return request


def test_inputs_fingerprint_ignores_catalog_bytes_but_signs_runtime_and_watchlist(
    tmp_path: Path,
) -> None:
    request = _request(tmp_path)
    catalog = Path(str(request["catalog_path"]))
    catalog.write_bytes(b"catalog-version-one")
    first = ExecutionPlanService().input_fingerprint(request)
    catalog.write_bytes(b"catalog-version-two")
    assert ExecutionPlanService().input_fingerprint(request) == first

    WatchlistService(request["watchlist_path"]).set_work_archived("work-a", True)
    archived_watchlist = ExecutionPlanService().input_fingerprint(request)
    assert archived_watchlist != first
    WatchlistService(request["watchlist_path"]).update_target("key-a", enabled=False)
    changed_watchlist = ExecutionPlanService().input_fingerprint(request)
    assert changed_watchlist != archived_watchlist

    Path(str(request["runtime_path"])).write_text("sites: {mangaone: {}}\n", encoding="utf-8")
    assert ExecutionPlanService().input_fingerprint(request) != changed_watchlist


def test_pre_change_full_request_requires_recreation_before_browser(tmp_path, monkeypatch):
    import json

    from screenshot_crawler.management import execution

    request = _request(tmp_path, action="discover")
    CatalogService(request["catalog_path"]).initialize()
    service = ExecutionPlanService()
    current = service.input_fingerprint(request)
    original_dumps = json.dumps

    def old_payload(value, **kwargs):
        if isinstance(value, dict) and "discovery_switch_scope" in value:
            value = {key: item for key, item in value.items() if key != "discovery_switch_scope"}
        return original_dumps(value, **kwargs)

    with monkeypatch.context() as old:
        old.setattr(execution.json, "dumps", old_payload)
        request["plan_fingerprint"] = service.input_fingerprint(request)
    assert request["plan_fingerprint"] != current
    monkeypatch.setattr("screenshot_crawler.execution_worker._discover_target",
                        lambda **kwargs: pytest.fail("old Full request entered browser"))
    with pytest.raises(RuntimeError, match="changed after confirmation"):
        asyncio.run(_run(request))


@pytest.mark.parametrize("mode", ["full", "incremental"])
def test_inputs_worker_runs_full_with_only_incremental_off_keys(tmp_path, monkeypatch, mode):
    from screenshot_crawler.discovery.models import DiscoveryResult

    request = _request(tmp_path, action="discover")
    WatchlistService(request["watchlist_path"]).set_enabled("key-a", False)
    request["mode"] = mode
    request["plan_fingerprint"] = ExecutionPlanService().input_fingerprint(request)
    calls = []

    async def discover(**kwargs):
        calls.append(kwargs["target"])
        return DiscoveryResult(mode, "key-a", 0, 0, 0, True, "exhausted", ())

    monkeypatch.setattr("screenshot_crawler.execution_worker._discover_target", discover)
    if mode == "incremental":
        with pytest.raises(RuntimeError, match="at least one enabled"):
            asyncio.run(_run(request))
        assert not calls
    else:
        asyncio.run(_run(request))
        assert len(calls) == 1 and not calls[0].enabled
    assert not WatchlistService(request["watchlist_path"]).get("key-a").enabled


def test_inputs_fingerprint_uses_worker_defaults_when_paths_are_omitted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    request = _request(tmp_path)
    explicit = dict(request)
    explicit["catalog_path"] = "catalog.sqlite"
    explicit["watchlist_path"] = "watchlist.yaml"
    explicit["runtime_path"] = "crawler.yaml"
    explicit["env_file"] = ".env"
    explicit["output_root"] = "output/batch"
    explicit["library_dir"] = "output/Books"
    explicit["metrics_root"] = "output/metrics"
    omitted = {
        key: value for key, value in explicit.items()
        if key not in {
            "catalog_path", "watchlist_path", "runtime_path", "env_file",
            "output_root", "library_dir", "metrics_root",
        }
    }
    assert ExecutionPlanService().input_fingerprint(omitted) == (
        ExecutionPlanService().input_fingerprint(explicit)
    )


def test_inputs_v2_fingerprint_signs_strict_ticket_boolean(tmp_path: Path) -> None:
    request = _request(tmp_path, site="piccoma")
    request["fingerprint_kind"] = "inputs-v2"
    request["allow_quota_access"] = False
    service = ExecutionPlanService()
    disabled = service.input_fingerprint_v2(request)
    request["allow_quota_access"] = True
    enabled = service.input_fingerprint_v2(request)
    assert disabled.startswith("inputs-v2:")
    assert enabled.startswith("inputs-v2:")
    assert enabled != disabled
    request["allow_quota_access"] = 1
    with pytest.raises(TypeError, match="boolean"):
        service.input_fingerprint_v2(request)


def test_execution_preview_request_transports_piccoma_ticket_consent_by_default(
    tmp_path: Path,
) -> None:
    request = _request(tmp_path, site="piccoma")
    CatalogService(str(request["catalog_path"])).initialize()
    snapshot = InventoryService().load(
        str(request["catalog_path"]),
        str(request["watchlist_path"]),
        runtime_path=str(request["runtime_path"]),
    )
    service = ExecutionPlanService()
    default_preview = service.preview(snapshot, {"key-a"}, action="batch")
    default_request = default_preview.request(snapshot)
    assert default_request.allow_quota_access is True
    assert default_request.fingerprint_kind == "inputs-v2"
    assert default_request.plan_fingerprint == service.input_fingerprint_v2(default_request)

    opted_preview = service.preview(
        snapshot, {"key-a"}, action="batch", allow_quota_access=True
    )
    opted_request = opted_preview.request(snapshot)
    assert opted_request.allow_quota_access is True
    assert opted_request.fingerprint_kind == "inputs-v2"
    assert opted_request.plan_fingerprint == service.input_fingerprint_v2(opted_request)


@pytest.mark.parametrize(
    ("resource", "consent_required"),
    [("all", True), ("work_ticket", False), ("binge_ticket", True)],
)
def test_execution_preview_applies_piccoma_grant_consent_by_resource(
    tmp_path: Path, resource: str, consent_required: bool
) -> None:
    values = _request(tmp_path, site="piccoma")
    CatalogService(str(values["catalog_path"])).initialize()
    snapshot = InventoryService().load(
        str(values["catalog_path"]),
        str(values["watchlist_path"]),
        runtime_path=str(values["runtime_path"]),
    )
    service = ExecutionPlanService()
    preview = service.preview(
        snapshot,
        {"key-a"},
        action="grant_only",
        resource=resource,
    )
    assert preview.allow_quota_access is consent_required
    queued = preview.request(snapshot)
    assert queued.allow_quota_access is consent_required
    if consent_required:
        assert queued.fingerprint_kind == "inputs-v2"
        assert queued.plan_fingerprint == service.input_fingerprint_v2(queued)


@pytest.mark.parametrize("action,enabled,archived", [
    ("batch", True, False), ("batch", False, False), ("discover", True, False),
    ("batch", True, True), ("discover", True, True),
])
def test_inputs_worker_skips_inventory_and_legacy_plan_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str, enabled: bool, archived: bool
) -> None:
    request = _request(tmp_path, action=action)
    if not enabled:
        WatchlistService(request["watchlist_path"]).update_target("key-a", enabled=False)
    if archived:
        WatchlistService(request["watchlist_path"]).set_work_archived("work-a", True)
    if not enabled or archived:
        request["plan_fingerprint"] = ExecutionPlanService().input_fingerprint(request)
    calls: list[tuple[str, str]] = []

    monkeypatch.setattr(
        "screenshot_crawler.execution_worker.InventoryService.load",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Inventory reload")),
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker.ExecutionPlanService.preview",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy preview")),
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker._aggregate_fingerprint",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("batch preview")),
    )
    async def fake_batch(args, catalog):
        calls.append(("batch", args.site))

    async def fake_discover(**kwargs):
        calls.append(("discover", kwargs["target"].key))
        return type("Result", (), {
            "target_key": "key-a", "mode": "full", "observed_count": 1,
            "new_count": 1, "known_count": 0, "complete": True,
            "stopped_reason": "exhausted", "warnings": (), "error": None,
        })()

    monkeypatch.setattr("screenshot_crawler.cli._run_batch_run_locked", fake_batch)
    monkeypatch.setattr("screenshot_crawler.execution_worker._discover_target", fake_discover)
    if action == "discover":
        monkeypatch.setattr("screenshot_crawler.cli._discovery_registry", lambda: object())
    if archived:
        with pytest.raises(RuntimeError, match="Archived Work"):
            asyncio.run(_run(request))
        assert not calls
    else:
        asyncio.run(_run(request))
        assert calls == [(action, "mangaone" if action == "batch" else "key-a")]


def test_inputs_v2_worker_transports_piccoma_opt_in_as_signed_boolean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = _request(tmp_path, site="piccoma")
    request["fingerprint_kind"] = "inputs-v2"
    request["allow_quota_access"] = True
    request["plan_fingerprint"] = ExecutionPlanService().input_fingerprint_v2(request)
    captured = []

    async def fake_batch(args, _catalog):
        captured.append(args)

    monkeypatch.setattr("screenshot_crawler.cli._run_batch_run_locked", fake_batch)
    asyncio.run(_run(request))
    assert len(captured) == 1
    assert captured[0].site == "piccoma"
    assert captured[0].allow_quota_access is True


@pytest.mark.parametrize("mutation", [
    "inputs-v1-true", "inputs-v1-false", "inputs-v2-false", "integer",
    "missing-v2-field", "wrong-site", "grant-only"
])
def test_inputs_worker_rejects_unsigned_or_misused_piccoma_opt_in(
    tmp_path: Path, mutation: str
) -> None:
    action = "grant_only" if mutation == "grant-only" else "batch"
    site = "mangaone" if mutation == "wrong-site" else "piccoma"
    request = _request(tmp_path, action=action, site=site)
    if mutation == "inputs-v1-true":
        request["allow_quota_access"] = True
        request["plan_fingerprint"] = ExecutionPlanService().input_fingerprint(request)
    elif mutation == "inputs-v1-false":
        request["allow_quota_access"] = False
    elif mutation == "inputs-v2-false":
        request["fingerprint_kind"] = "inputs-v2"
        request["allow_quota_access"] = False
        request["plan_fingerprint"] = ExecutionPlanService().input_fingerprint_v2(request)
    else:
        request["fingerprint_kind"] = "inputs-v2"
        request["allow_quota_access"] = True
        request["plan_fingerprint"] = ExecutionPlanService().input_fingerprint_v2(request)
        if mutation == "integer":
            request["allow_quota_access"] = 1
        elif mutation == "missing-v2-field":
            del request["allow_quota_access"]
    with pytest.raises(RuntimeError):
        asyncio.run(_run(request))


def test_inputs_worker_rejects_config_drift_and_key_site_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = _request(tmp_path)
    Path(str(request["runtime_path"])).write_text("changed: true\n", encoding="utf-8")
    monkeypatch.setattr(
        "screenshot_crawler.cli._run_batch_run_locked",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("site entered")),
    )
    with pytest.raises(RuntimeError, match="changed after confirmation"):
        asyncio.run(_run(request))

    request = _request(tmp_path)
    request["keys_by_site"] = {"magapoke": ["key-a"]}
    request["sites"] = ["magapoke"]
    request["plan_fingerprint"] = ExecutionPlanService().input_fingerprint(request)
    with pytest.raises(RuntimeError, match="changed site"):
        asyncio.run(_run(request))


def test_inputs_worker_rejects_unsupported_grant_resource(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = _request(tmp_path, action="grant_only")
    request["resources_by_site"] = {"mangaone": "unsupported"}
    request["plan_fingerprint"] = ExecutionPlanService().input_fingerprint(request)

    class Policy:
        def grant_only_supported_access_resources(self):
            return ("all",)

        def validate_grant_only_resource(self, resource):
            raise RuntimeError(f"unsupported: {resource}")

    class Policies:
        def create(self, site):
            return Policy()

    monkeypatch.setattr("screenshot_crawler.execution_worker._batch_policy_registry", lambda: Policies())
    with pytest.raises(RuntimeError, match="unsupported"):
        asyncio.run(_run(request))


def test_persisted_request_keeps_fingerprint_kind(tmp_path: Path) -> None:
    from screenshot_crawler.management.execution import JobExecutionRequest
    from screenshot_crawler.management.jobs import JobStore

    store = JobStore(tmp_path / "management.sqlite")
    request = JobExecutionRequest(
        action="batch",
        selected_keys=frozenset({"key-a"}),
        sites=("mangaone",),
        keys_by_site=(("mangaone", ("key-a",)),),
        fingerprint_kind="inputs-v1",
        plan_fingerprint="inputs-v1:abc",
    )
    job_id, _ = store.create_job(request)
    assert store.request_for(job_id)["fingerprint_kind"] == "inputs-v1"


def test_legacy_worker_keeps_omitted_optional_paths_for_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = {
        "action": "batch",
        "selected_keys": ["key-a"],
        "sites": ["mangaone"],
        "keys_by_site": {"mangaone": ["key-a"]},
        "catalog_path": str(tmp_path / "catalog.sqlite"),
        "watchlist_path": str(tmp_path / "watchlist.yaml"),
        "plan_fingerprint": "legacy-confirmed",
    }
    seen: list[dict[str, object]] = []
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker._aggregate_fingerprint",
        lambda current, policies: (seen.append(current) or "legacy-confirmed"),
    )
    async def fake_batch(args, catalog):
        return None

    monkeypatch.setattr("screenshot_crawler.cli._run_batch_run_locked", fake_batch)
    asyncio.run(_run(request))
    assert seen == [request]
