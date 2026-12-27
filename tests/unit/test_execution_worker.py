import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from screenshot_crawler.batch import BatchPlanner
from screenshot_crawler.batch.naming import archive_metadata_for_catalog
from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.core.packaging import archive_stem
from screenshot_crawler.discovery.models import DiscoveryResult
from screenshot_crawler.execution_worker import (
    _request_cdp_endpoint,
    _required_fingerprint,
    _run,
    _validated_resources,
    _validated_selection,
)
from screenshot_crawler.management.execution import (
    ExecutionPlanService,
    JobExecutionRequest,
    _effective_endpoint_hash,
    execution_request_payload,
)
from screenshot_crawler.management.inventory import default_policy_registry
from screenshot_crawler.watchlist.service import WatchlistService


def _fake_discovery_registry() -> SimpleNamespace:
    adapter = SimpleNamespace(
        supports_incremental_discovery=True,
        supports_bounded_discovery=True,
        supports_exclusion_only_scope=True,
        supports_exclusion_replay=True,
    )
    return SimpleNamespace(create=lambda _site: adapter)


def _piccoma_grant_request(
    tmp_path: Path,
    resource: str,
    *,
    consent: bool,
) -> dict[str, object]:
    catalog_path = tmp_path / "catalog.sqlite"
    CatalogService(catalog_path)
    watchlist_path = tmp_path / "watchlist.yaml"
    WatchlistService(watchlist_path).add(
        key="piccoma-key",
        work_key="piccoma-work",
        site="piccoma",
        url="https://piccoma.com/web/product/900/episodes",
        label="Piccoma fixture",
    )
    runtime_path = tmp_path / "runtime.yaml"
    runtime_path.write_text("sites: {}\n", encoding="utf-8")
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    request: dict[str, object] = {
        "action": "grant_only",
        "selected_keys": ["piccoma-key"],
        "sites": ["piccoma"],
        "keys_by_site": {"piccoma": ["piccoma-key"]},
        "resources_by_site": {"piccoma": resource},
        "catalog_path": str(catalog_path),
        "watchlist_path": str(watchlist_path),
        "runtime_path": str(runtime_path),
        "env_file": str(env_file),
        "output_root": str(tmp_path / "output"),
        "library_dir": str(tmp_path / "Books"),
        "metrics_root": str(tmp_path / "metrics"),
        "fingerprint_kind": "inputs-v2" if consent else "inputs-v1",
        "allow_quota_access": consent,
    }
    service = ExecutionPlanService()
    request["plan_fingerprint"] = (
        service.input_fingerprint_v2(request)
        if consent
        else service.input_fingerprint(request)
    )
    return request


@pytest.mark.parametrize(
    ("resource", "consent", "fingerprint_kind"),
    [
        ("all", True, "inputs-v2"),
        ("binge_ticket", True, "inputs-v2"),
        ("work_ticket", False, "inputs-v1"),
    ],
)
def test_worker_piccoma_grant_resources_require_only_their_queued_consent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    resource: str,
    consent: bool,
    fingerprint_kind: str,
) -> None:
    request = _piccoma_grant_request(tmp_path, resource, consent=consent)
    assert request["fingerprint_kind"] == fingerprint_kind
    calls: list[tuple[str, str | None, bool]] = []

    async def fake_batch(args, _catalog) -> None:
        calls.append((args.site, args.grant_only, args.allow_quota_access))
        args.event_sink("batch_finished", result="succeeded", payload={})

    monkeypatch.setattr("screenshot_crawler.cli._run_batch_run_locked", fake_batch)
    asyncio.run(_run(request))

    assert calls == [("piccoma", resource, False)]


@pytest.mark.parametrize(
    ("resource", "fingerprint_kind", "consent"),
    [
        ("all", "inputs-v1", False),
        ("piccoma_ticket_grant", "inputs-v1", False),
    ],
    ids=["old-all-queue-needs-reconfirmation", "obsolete-resource-alias"],
)
def test_worker_rejects_old_or_unsupported_piccoma_grant_queue_before_cli(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    resource: str,
    fingerprint_kind: str,
    consent: bool,
) -> None:
    request = _piccoma_grant_request(tmp_path, resource, consent=consent)
    request["fingerprint_kind"] = fingerprint_kind
    request["plan_fingerprint"] = ExecutionPlanService().input_fingerprint(request)
    entered: list[str] = []

    async def forbidden_batch(args, _catalog) -> None:
        entered.append(args.site)

    monkeypatch.setattr("screenshot_crawler.cli._run_batch_run_locked", forbidden_batch)
    with pytest.raises(RuntimeError):
        asyncio.run(_run(request))
    assert entered == []


@pytest.mark.parametrize(
    ("piccoma_resource", "consent"),
    [("binge_ticket", True), ("work_ticket", False)],
    ids=["piccoma-binge-consent", "piccoma-work-no-new-consent"],
)
def test_worker_mixed_grant_consent_is_piccoma_only_and_not_cli_quota_opt_in(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    piccoma_resource: str,
    consent: bool,
) -> None:
    catalog_path = tmp_path / "catalog.sqlite"
    CatalogService(catalog_path)
    watchlist_path = tmp_path / "watchlist.yaml"
    watchlist = WatchlistService(watchlist_path)
    watchlist.add(
        key="piccoma-key", work_key="piccoma-work", site="piccoma",
        url="https://piccoma.com/web/product/900/episodes", label="Piccoma",
    )
    watchlist.add(
        key="other-key", work_key="other-work", site="magapoke",
        url="https://example.invalid/magapoke/work", label="Other grant site",
    )
    runtime_path = tmp_path / "runtime.yaml"
    runtime_path.write_text("sites: {}\n", encoding="utf-8")
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    request: dict[str, object] = {
        "action": "grant_only",
        "selected_keys": ["piccoma-key", "other-key"],
        "sites": ["magapoke", "piccoma"],
        "keys_by_site": {
            "magapoke": ["other-key"],
            "piccoma": ["piccoma-key"],
        },
        "resources_by_site": {"magapoke": "all", "piccoma": piccoma_resource},
        "catalog_path": str(catalog_path),
        "watchlist_path": str(watchlist_path),
        "runtime_path": str(runtime_path),
        "env_file": str(env_file),
        "fingerprint_kind": "inputs-v2" if consent else "inputs-v1",
        "allow_quota_access": consent,
    }
    service = ExecutionPlanService()
    request["plan_fingerprint"] = (
        service.input_fingerprint_v2(request)
        if consent
        else service.input_fingerprint(request)
    )
    calls: list[tuple[str, str | None, bool]] = []

    async def fake_batch(args, _catalog) -> None:
        calls.append((args.site, args.grant_only, args.allow_quota_access))
        args.event_sink("batch_finished", result="succeeded", payload={})

    monkeypatch.setattr("screenshot_crawler.cli._run_batch_run_locked", fake_batch)
    asyncio.run(_run(request))

    assert calls == [
        ("magapoke", "all", False),
        ("piccoma", piccoma_resource, False),
    ]


def test_worker_endpoint_resolution_uses_explicit_then_transient_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRAWLER_CDP_ENDPOINT_OVERRIDE", "http://inherited.invalid")
    assert _request_cdp_endpoint({"cdp_endpoint": "http://explicit.invalid"}) == "http://explicit.invalid"
    assert _request_cdp_endpoint({}) == "http://inherited.invalid"
    monkeypatch.delenv("CRAWLER_CDP_ENDPOINT_OVERRIDE")
    assert _request_cdp_endpoint({}) is None


def test_confirmed_request_payload_is_json_safe_and_preserves_selection() -> None:
    request = JobExecutionRequest(
        action="grant_only",
        selected_keys=frozenset({"key-b", "key-a"}),
        sites=("mangaone",),
        keys_by_site=(("mangaone", ("key-a", "key-b")),),
        resources_by_site=(("mangaone", "work_ticket"),),
        plan_fingerprint="fingerprint",
    )
    payload = execution_request_payload(request)
    assert json.loads(json.dumps(payload)) == {
        **payload,
        "selected_keys": ["key-a", "key-b"],
        "sites": ["mangaone"],
        "keys_by_site": {"mangaone": ["key-a", "key-b"]},
        "resources_by_site": {"mangaone": "work_ticket"},
    }
    assert _validated_selection(payload) == (
        ("key-a", "key-b"),
        {"mangaone": ("key-a", "key-b")},
    )
    assert _required_fingerprint(payload) == "fingerprint"
    assert _validated_resources(payload, {"mangaone": ("key-a", "key-b")}) == {
        "mangaone": "work_ticket"
    }


def test_worker_rejects_missing_confirmation_fingerprint() -> None:
    with pytest.raises(RuntimeError, match="confirmation fingerprint"):
        _required_fingerprint({})


def test_worker_rejects_site_selection_drift() -> None:
    with pytest.raises(RuntimeError, match="does not match selected_keys"):
        _validated_selection(
            {
                "selected_keys": ["key-a"],
                "sites": ["mangaone"],
                "keys_by_site": {"mangaone": ["key-b"]},
            }
        )


def test_worker_runs_multi_site_request_with_per_site_resources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from screenshot_crawler.catalog import CatalogService

    catalog_path = tmp_path / "catalog.sqlite"
    CatalogService(catalog_path)
    calls = []
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker._batch_policy_registry",
        lambda: object(),
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker._aggregate_fingerprint",
        lambda request, policies: "confirmed",
    )

    async def fake_run(args, catalog):
        calls.append((args.site, tuple(args.selected_keys), args.grant_only))

    monkeypatch.setattr("screenshot_crawler.cli._run_batch_run_locked", fake_run)
    request = {
        "action": "grant_only",
        "selected_keys": ["a", "b"],
        "sites": ["magapoke", "mangaone"],
        "keys_by_site": {"magapoke": ["a"], "mangaone": ["b"]},
        "resources_by_site": {
            "magapoke": "work_ticket",
            "mangaone": "all",
        },
        "catalog_path": str(catalog_path),
        "watchlist_path": str(tmp_path / "watchlist.yaml"),
        "plan_fingerprint": "confirmed",
    }
    asyncio.run(_run(request))
    assert calls == [("magapoke", ("a",), "work_ticket"), ("mangaone", ("b",), "all")]


@pytest.mark.parametrize(
    ("limit", "first_outcome", "expected_sites", "expected_limits", "fails"),
    [
        (1, "started", ["magapoke", "piccoma"], [1, 1], False),
        (2, "started", ["magapoke", "piccoma"], [2, 2], False),
        (1, "local_skip", ["magapoke", "piccoma"], [1, 1], False),
        (1, "empty", ["magapoke", "piccoma"], [1, 1], False),
        (2, "failure", ["magapoke"], [2], True),
        (2, "episode_failure", ["magapoke", "piccoma"], [2, 2], False),
        (1, "multiple_phases", ["magapoke", "piccoma"], [1, 1], False),
        (None, "started", ["magapoke", "piccoma"], [None, None], False),
    ],
    ids=[
        "first-site-at-limit", "same-limit-each-site", "local-skip",
        "empty-plan", "failure-stops-later-site", "episode-failure-continues",
        "multiple-phases", "unlimited",
    ],
)
@pytest.mark.parametrize("action", ["batch", "grant_only"])
def test_worker_mixed_batch_applies_limit_independently_per_site(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    limit: int | None,
    first_outcome: str,
    expected_sites: list[str],
    expected_limits: list[int | None],
    fails: bool,
) -> None:
    catalog_path = tmp_path / "catalog.sqlite"
    CatalogService(catalog_path)
    watchlist_path = tmp_path / "watchlist.yaml"
    watchlist = WatchlistService(watchlist_path)
    watchlist.add(
        key="manga-key", work_key="manga-work", site="magapoke",
        url="https://example.invalid/magapoke/work", label="Manga",
    )
    watchlist.add(
        key="piccoma-key", work_key="piccoma-work", site="piccoma",
        url="https://piccoma.com/web/product/23222", label="Piccoma",
    )
    calls: list[tuple[str, int | None, bool]] = []
    continued_failure = action == "batch" and first_outcome == "episode_failure"

    async def fake_batch(args, _catalog) -> None:
        calls.append((args.site, args.limit, args.allow_quota_access))
        if args.site == "magapoke":
            if first_outcome == "started":
                for item_id in range(args.limit or 2):
                    args.event_sink("candidate_started", item_id=item_id + 1)
            elif first_outcome == "multiple_phases":
                args.event_sink("candidate_started", item_id=1, phase="grant")
                args.event_sink("candidate_started", item_id=1, phase="capture")
            elif first_outcome == "local_skip":
                args.event_sink("candidate_finished", result="skipped", reason="local_skip")
            elif first_outcome == "failure":
                args.event_sink("candidate_started", item_id=1)
                raise RuntimeError("site attempt failed")
            elif continued_failure:
                args.failed_item_ids.add(1)
                args.event_sink("batch_finished", result="failed", reason="candidate_failed")
                return
        elif args.limit:
            assert args.failed_item_ids == ({1} if continued_failure else set())
            for item_id in range(args.limit):
                args.event_sink("candidate_started", item_id=item_id + 10)
        args.event_sink("batch_finished", result="succeeded", payload={})

    monkeypatch.setattr("screenshot_crawler.cli._run_batch_run_locked", fake_batch)
    request: dict[str, object] = {
        "action": action,
        "selected_keys": ["manga-key", "piccoma-key"],
        "sites": ["magapoke", "piccoma"],
        "keys_by_site": {"magapoke": ["manga-key"], "piccoma": ["piccoma-key"]},
        "resources_by_site": {"magapoke": "all", "piccoma": "all"}
        if action == "grant_only" else {},
        "catalog_path": str(catalog_path),
        "watchlist_path": str(watchlist_path),
        "runtime_path": str(tmp_path / "runtime.yaml"),
        "env_file": str(tmp_path / ".env"),
        "output_root": str(tmp_path / "output"),
        "library_dir": str(tmp_path / "Books"),
        "metrics_root": str(tmp_path / "metrics"),
        "cdp_endpoint": "http://127.0.0.1:9222",
        "limit": limit,
        "fingerprint_kind": "inputs-v2",
        "allow_quota_access": True,
    }
    (tmp_path / "runtime.yaml").write_text("sites: {}\n", encoding="utf-8")
    (tmp_path / ".env").write_text("", encoding="utf-8")
    request["plan_fingerprint"] = ExecutionPlanService().input_fingerprint_v2(request)
    events: list[tuple[str, dict[str, object]]] = []
    def run_worker() -> None:
        asyncio.run(
            _run(
                request,
                event_sink=lambda event_type, **fields: events.append((event_type, fields)),
            )
        )
    if fails:
        with pytest.raises(RuntimeError, match="site attempt failed"):
            run_worker()
    elif continued_failure:
        with pytest.raises(RuntimeError, match="1 failed candidate"):
            run_worker()
        assert [fields["result"] for name, fields in events if name == "task_finished"] == [
            "failed", "succeeded",
        ]
    else:
        run_worker()

    assert [site for site, _limit, _consent in calls] == expected_sites
    assert [site_limit for _site, site_limit, _consent in calls] == expected_limits
    assert calls[0][2] is False
    if len(calls) == 2:
        assert calls[1][0] == "piccoma" and calls[1][2] is (action == "batch")


def test_worker_does_not_treat_incomplete_discovery_as_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from screenshot_crawler.catalog import CatalogService
    from screenshot_crawler.management.models import InventorySnapshot
    from screenshot_crawler.watchlist.service import WatchlistService

    catalog_path = tmp_path / "catalog.sqlite"
    CatalogService(catalog_path)
    watchlist_path = tmp_path / "watchlist.yaml"
    WatchlistService(watchlist_path).add(
        key="key-a",
        work_key="work-a",
        site="mangaone",
        url="https://example.invalid/a",
        label="A",
    )
    preview = SimpleNamespace(blockers=(), fingerprint="confirmed")
    monkeypatch.setattr("screenshot_crawler.execution_worker.InventoryService.load", lambda *args, **kwargs: InventorySnapshot.__new__(InventorySnapshot))
    monkeypatch.setattr("screenshot_crawler.execution_worker.ExecutionPlanService.preview", lambda *args, **kwargs: preview)
    monkeypatch.setattr("screenshot_crawler.execution_worker._discovery_registry", _fake_discovery_registry)
    monkeypatch.setattr("screenshot_crawler.execution_worker.read_env_file", lambda path: {})
    async def incomplete(*args, **kwargs):
        return DiscoveryResult(
            mode="full", target_key="key-a", observed_count=3, new_count=2,
            known_count=1, complete=False, stopped_reason="incomplete",
            warnings=("listing warning",), error="listing incomplete",
        )
    monkeypatch.setattr("screenshot_crawler.execution_worker._discover_target", incomplete)
    request = {
        "action": "discover",
        "selected_keys": ["key-a"],
        "sites": ["mangaone"],
        "keys_by_site": {"mangaone": ["key-a"]},
        "catalog_path": str(catalog_path),
        "watchlist_path": str(watchlist_path),
        "plan_fingerprint": "confirmed",
    }
    events: list[tuple[str, dict[str, object]]] = []
    with pytest.raises(RuntimeError, match="Discovery incomplete"):
        asyncio.run(
            _run(
                request,
                event_sink=lambda event_type, **fields: events.append((event_type, fields)),
            )
        )
    assert any(
        event_type == "discovery_result"
        and fields["key"] == "key-a"
        and fields["payload"]["observed"] == 3  # type: ignore[index]
        and fields["payload"]["warnings"] == ["listing warning"]  # type: ignore[index]
        for event_type, fields in events
    )
    assert any(
        event_type == "candidate_finished"
        and fields["key"] == "key-a"
        and fields["result"] == "failed"
        for event_type, fields in events
    )


def test_worker_rejects_mixed_incremental_before_any_target_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from screenshot_crawler.catalog import CatalogService
    from screenshot_crawler.management.models import InventorySnapshot

    catalog_path = tmp_path / "catalog.sqlite"
    catalog = CatalogService(catalog_path)
    watchlist_path = tmp_path / "watchlist.yaml"
    watchlist = WatchlistService(watchlist_path)
    watchlist.add(
        key="ebook", work_key="example", site="ebookjapan",
        url="https://ebookjapan.yahoo.co.jp/books/all/134336/", label="Example",
    )
    watchlist.add(
        key="manga", work_key="manga", site="mangaone",
        url="https://manga-one.com/manga/1/chapter/2", label="Manga",
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker.InventoryService.load",
        lambda *args, **kwargs: InventorySnapshot.__new__(InventorySnapshot),
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker.ExecutionPlanService.preview",
        lambda *args, **kwargs: SimpleNamespace(blockers=(), fingerprint="confirmed"),
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker._discover_target",
        lambda **_kwargs: pytest.fail("worker started a target before whole-selection preflight"),
    )
    request = {
        "action": "discover",
        "selected_keys": ["ebook", "manga"],
        "sites": ["ebookjapan", "mangaone"],
        "keys_by_site": {"ebookjapan": ["ebook"], "mangaone": ["manga"]},
        "mode": "incremental",
        "catalog_path": str(catalog_path),
        "watchlist_path": str(watchlist_path),
        "plan_fingerprint": "confirmed",
        "fingerprint_kind": "legacy",
    }

    with pytest.raises(RuntimeError, match="Discovery preflight failed.*incremental discovery"):
        asyncio.run(_run(request))
    assert catalog.list_works() == []


def test_worker_discovery_result_event_and_stdout_match_cui_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from screenshot_crawler.catalog import CatalogService
    from screenshot_crawler.management.models import InventorySnapshot
    from screenshot_crawler.watchlist.service import WatchlistService

    catalog_path = tmp_path / "catalog.sqlite"
    CatalogService(catalog_path)
    watchlist_path = tmp_path / "watchlist.yaml"
    WatchlistService(watchlist_path).add(
        key="key-a", work_key="work-a", site="mangaone",
        url="https://example.invalid/a", label="A",
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker.InventoryService.load",
        lambda *args, **kwargs: InventorySnapshot.__new__(InventorySnapshot),
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker.ExecutionPlanService.preview",
        lambda *args, **kwargs: SimpleNamespace(blockers=(), fingerprint="confirmed"),
    )
    monkeypatch.setattr("screenshot_crawler.execution_worker._discovery_registry", _fake_discovery_registry)
    monkeypatch.setattr("screenshot_crawler.execution_worker.read_env_file", lambda path: {})

    async def complete(*args, **kwargs):
        return DiscoveryResult(
            mode="full", target_key="key-a", observed_count=4, new_count=3,
            known_count=1, complete=True, stopped_reason="exhausted",
            warnings=("one warning",),
        )

    monkeypatch.setattr("screenshot_crawler.execution_worker._discover_target", complete)
    request = {
        "action": "discover", "selected_keys": ["key-a"], "sites": ["mangaone"],
        "keys_by_site": {"mangaone": ["key-a"]}, "catalog_path": str(catalog_path),
        "watchlist_path": str(watchlist_path), "plan_fingerprint": "confirmed",
    }
    events: list[tuple[str, dict[str, object]]] = []
    asyncio.run(
        _run(request, event_sink=lambda event_type, **fields: events.append((event_type, fields)))
    )
    result_event = next(fields for event_type, fields in events if event_type == "discovery_result")
    assert result_event["key"] == "key-a"
    assert result_event["result"] == "succeeded"
    assert result_event["payload"] == {
        "target": "key-a", "mode": "full", "observed": 4, "new": 3,
        "known": 1, "complete": True, "stopped_reason": "exhausted",
        "warnings": ["one warning"],
    }
    output = capsys.readouterr().out
    assert "Discovery completed:" in output
    assert "  target: key-a" in output
    assert "  observed: 4" in output
    assert "  new: 3" in output
    assert "  known: 1" in output
    assert "  complete: True" in output
    assert "  stopped_reason: exhausted" in output
    assert "Warning: one warning" in output


def test_worker_discovery_exception_is_redacted_keyed_and_fail_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from screenshot_crawler.catalog import CatalogService
    from screenshot_crawler.management.models import InventorySnapshot
    from screenshot_crawler.watchlist.service import WatchlistService

    catalog_path = tmp_path / "catalog.sqlite"
    CatalogService(catalog_path)
    watchlist_path = tmp_path / "watchlist.yaml"
    service = WatchlistService(watchlist_path)
    for key in ("key-a", "key-b"):
        service.add(
            key=key, work_key="work-a", site="mangaone",
            url=f"https://example.invalid/{key}", label=key,
        )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker.InventoryService.load",
        lambda *args, **kwargs: InventorySnapshot.__new__(InventorySnapshot),
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker.ExecutionPlanService.preview",
        lambda *args, **kwargs: SimpleNamespace(blockers=(), fingerprint="confirmed"),
    )
    monkeypatch.setattr("screenshot_crawler.execution_worker._discovery_registry", _fake_discovery_registry)
    monkeypatch.setattr("screenshot_crawler.execution_worker.read_env_file", lambda path: {})
    called: list[str] = []

    async def fail(*args, **kwargs):
        called.append(kwargs["target"].key)
        raise RuntimeError(
            "Authorization: Bearer secret https://user:pass@example.test/?token=abc"
        )

    monkeypatch.setattr("screenshot_crawler.execution_worker._discover_target", fail)
    request = {
        "action": "discover", "selected_keys": ["key-a", "key-b"],
        "sites": ["mangaone"], "keys_by_site": {"mangaone": ["key-a", "key-b"]},
        "catalog_path": str(catalog_path), "watchlist_path": str(watchlist_path),
        "plan_fingerprint": "confirmed",
    }
    events: list[tuple[str, dict[str, object]]] = []
    with pytest.raises(RuntimeError, match="Authorization"):
        asyncio.run(
            _run(request, event_sink=lambda event_type, **fields: events.append((event_type, fields)))
        )
    assert called == ["key-a"]
    failure = next(
        fields for event_type, fields in events
        if event_type == "candidate_finished" and fields.get("result") == "failed"
    )
    assert failure["key"] == "key-a"
    assert "secret" not in str(failure["reason"])
    assert "pass" not in str(failure["reason"])
    assert "abc" not in str(failure["reason"])
    output = capsys.readouterr().out
    assert "Discovery failed for key key-a" in output
    assert "secret" not in output and "pass" not in output and "abc" not in output


@pytest.mark.parametrize(
    "blocker",
    [
        "Scope/Watchlist state is stale",
        "Unsupported access resource",
        "重大なZIP衝突",
    ],
)
def test_worker_batch_preflight_blocks_before_site_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, blocker: str
) -> None:
    from screenshot_crawler.catalog import CatalogService

    catalog_path = tmp_path / "catalog.sqlite"
    CatalogService(catalog_path)
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker._batch_policy_registry",
        lambda: object(),
    )
    monkeypatch.setattr(
        "screenshot_crawler.management.execution.ExecutionPlanService.preview_batch",
        lambda *args, **kwargs: SimpleNamespace(
            blockers=(blocker,), fingerprint="ignored"
        ),
    )
    entered = []

    async def forbidden_run(args, catalog):
        entered.append(args.site)

    monkeypatch.setattr("screenshot_crawler.cli._run_batch_run_locked", forbidden_run)
    request = {
        "action": "grant_only",
        "selected_keys": ["key-a"],
        "sites": ["mangaone"],
        "keys_by_site": {"mangaone": ["key-a"]},
        "resources_by_site": {"mangaone": "unsupported"},
        "catalog_path": str(catalog_path),
        "watchlist_path": str(tmp_path / "watchlist.yaml"),
        "plan_fingerprint": "ignored",
    }
    with pytest.raises(RuntimeError, match="preflight blocked"):
        asyncio.run(_run(request))
    assert entered == []


@pytest.mark.parametrize("mode", ["incremental", "full"])
def test_worker_disabled_discover_only_skips_incremental(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    from screenshot_crawler.catalog import CatalogService
    from screenshot_crawler.watchlist.service import WatchlistService

    catalog_path = tmp_path / "catalog.sqlite"
    CatalogService(catalog_path)
    watchlist_path = tmp_path / "watchlist.yaml"
    WatchlistService(watchlist_path).add(
        key="disabled-key",
        work_key="work-a",
        site="mangaone",
        url="https://example.invalid/a",
        label="A",
        enabled=False,
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker.InventoryService.load",
        lambda *args, **kwargs: object(),
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker.ExecutionPlanService.preview",
        lambda *args, **kwargs: SimpleNamespace(blockers=(), fingerprint="confirmed"),
    )
    entered = []

    async def discover(**kwargs):
        entered.append(kwargs["target"].key)
        return DiscoveryResult(mode=mode, target_key="disabled-key", observed_count=0,
                               new_count=0, known_count=0, complete=True,
                               stopped_reason="exhausted", warnings=())

    monkeypatch.setattr("screenshot_crawler.execution_worker._discover_target", discover)
    request = {
        "action": "discover",
        "selected_keys": ["disabled-key"],
        "mode": mode,
        "sites": ["mangaone"],
        "keys_by_site": {"mangaone": ["disabled-key"]},
        "catalog_path": str(catalog_path),
        "watchlist_path": str(watchlist_path),
        "plan_fingerprint": "confirmed",
    }
    asyncio.run(_run(request))
    assert entered == (["disabled-key"] if mode == "full" else [])


@pytest.mark.parametrize("outcome", ["complete", "cancel", "invalid"])
@pytest.mark.parametrize("mode", ["full", "incremental"])
def test_worker_discovery_paces_across_sites_after_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str, mode: str,
) -> None:
    from screenshot_crawler import cli
    from screenshot_crawler.execution_worker import WorkerCancelled
    from screenshot_crawler.runtime_settings import RuntimeSettingsError

    catalog_path = tmp_path / "catalog.sqlite"
    CatalogService(catalog_path)
    watchlist_path = tmp_path / "watchlist.yaml"
    watchlist = WatchlistService(watchlist_path)
    for key, site, enabled in [("a", "bookwalker", True), ("b", "bookwalker", False),
                               ("c", "mangaone", True)]:
        watchlist.add(key=key, work_key=key, label=key, site=site,
                      url=f"https://example.invalid/{key}", enabled=enabled)
    runtime = tmp_path / "runtime.yaml"
    runtime.write_text(
        "sites:\n  bookwalker:\n    discovery_inter_target_delay_ms: "
        + ("-1" if outcome == "invalid" else "450")
        + "\n  mangaone:\n    discovery_inter_target_delay_ms: 990\n", encoding="utf-8",
    )
    monkeypatch.setattr("screenshot_crawler.execution_worker.InventoryService.load",
                        lambda *args, **kwargs: object())
    monkeypatch.setattr("screenshot_crawler.execution_worker.ExecutionPlanService.preview",
                        lambda *args, **kwargs: SimpleNamespace(blockers=(), fingerprint="confirmed"))
    monkeypatch.setattr("screenshot_crawler.execution_worker._discovery_registry",
                        _fake_discovery_registry)
    events = []
    cancelled = False

    class Session:
        @classmethod
        async def connect(cls, endpoint):
            events.append("connect")
            return cls()

        async def new_page(self):
            return object()

        async def close_page(self, page):
            events.append("close_page")

        async def close(self):
            events.append("close")

    async def discover(self, page, target, mode):
        events.append(target.key)
        return DiscoveryResult(mode=mode, target_key=target.key, observed_count=0,
                               new_count=0, known_count=0, complete=True,
                               stopped_reason="exhausted", warnings=())

    async def sleep(seconds):
        nonlocal cancelled
        events.append(seconds)
        cancelled = outcome == "cancel"

    monkeypatch.setattr(cli, "BrowserSession", Session)
    monkeypatch.setattr(cli.DiscoveryService, "discover", discover)
    monkeypatch.setattr("screenshot_crawler.discovery.pacing.asyncio.sleep", sleep)
    request = {
        "action": "discover", "mode": mode, "selected_keys": ["a", "b", "c"],
        "sites": ["bookwalker", "mangaone"],
        "keys_by_site": {"bookwalker": ["a", "b"], "mangaone": ["c"]},
        "catalog_path": str(catalog_path), "watchlist_path": str(watchlist_path),
        "runtime_path": str(runtime), "env_file": str(tmp_path / "missing.env"),
        "plan_fingerprint": "confirmed",
    }
    if outcome == "invalid":
        with pytest.raises(RuntimeSettingsError):
            asyncio.run(_run(request))
        assert events == []
    elif outcome == "cancel":
        with pytest.raises(WorkerCancelled):
            asyncio.run(_run(request, cancel_check=lambda: cancelled))
        assert events == ["connect", "a", "close_page", "close", 0.2]
    else:
        asyncio.run(_run(request))
        expected = ["connect", "a", "close_page", "close", 0.2, 0.2, 0.05]
        if mode == "full":
            expected += ["connect", "b", "close_page", "close", 0.2, 0.2, 0.05]
        assert events == expected + ["connect", "c", "close_page", "close"]


@pytest.mark.parametrize("mode", ["incremental", "full"])
def test_execution_preview_disabled_keys_only_block_incremental(
    tmp_path: Path, mode: str,
) -> None:
    """OFF keys remain valid Full targets; an all-OFF Incremental preview blocks."""

    from screenshot_crawler.management.inventory import InventoryService
    from tools.gui_sample import create_sample

    db, watchlist = create_sample(tmp_path / "inputs")
    runtime = tmp_path / "inputs" / "sample-runtime.yaml"
    snapshot = InventoryService().load(db, watchlist, runtime_path=runtime)
    preview = ExecutionPlanService().preview(
        snapshot,
        ["sample-0003"],
        action="discover",
        mode=mode,
        runtime_path=str(runtime),
    )

    assert preview.can_confirm == (mode == "full")
    assert any("at least one enabled" in blocker for blocker in preview.blockers) == (mode == "incremental")


def test_worker_rejects_all_disabled_discover_before_browser_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The subprocess boundary enforces the same disabled-only safety gate."""

    from screenshot_crawler.catalog import CatalogService
    from screenshot_crawler.management.inventory import InventoryService
    from screenshot_crawler.watchlist.service import WatchlistService

    catalog_path = tmp_path / "catalog.sqlite"
    CatalogService(catalog_path).initialize()
    watchlist_path = tmp_path / "watchlist.yaml"
    WatchlistService(watchlist_path).add(
        key="disabled-key",
        work_key="work-a",
        site="mangaone",
        url="https://example.invalid/a",
        label="A",
        enabled=False,
    )
    runtime_path = tmp_path / "runtime.yaml"
    runtime_path.write_text("sites: {}\n", encoding="utf-8")
    snapshot = InventoryService().load(
        catalog_path, watchlist_path, runtime_path=runtime_path
    )
    preview = ExecutionPlanService().preview(
        snapshot,
        ["disabled-key"],
        action="discover",
        mode="incremental",
        runtime_path=str(runtime_path),
    )
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker._discover_target",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("browser entered")
        ),
    )
    request = {
        "action": "discover",
        "mode": "incremental",
        "selected_keys": ["disabled-key"],
        "sites": ["mangaone"],
        "keys_by_site": {"mangaone": ["disabled-key"]},
        "catalog_path": str(catalog_path),
        "watchlist_path": str(watchlist_path),
        "runtime_path": str(runtime_path),
        "plan_fingerprint": preview.fingerprint,
    }
    with pytest.raises(RuntimeError, match="changed after confirmation"):
        asyncio.run(_run(request))


def _isolated_sample_request(tmp_path: Path) -> tuple[dict[str, object], Path, Path, Path, Path]:
    from tools.gui_sample import create_sample

    db, watchlist = create_sample(tmp_path / "inputs")
    runtime = tmp_path / "inputs" / "sample-runtime.yaml"
    env_file = tmp_path / "inputs" / "sample.env"
    env_file.write_text("CRAWLER_CDP_ENDPOINT=http://127.0.0.1:9222\n", encoding="utf-8")
    output_root = tmp_path / "batch"
    library_dir = tmp_path / "Books"
    metrics_root = tmp_path / "metrics"
    preview = ExecutionPlanService().preview_batch(
        str(db),
        str(watchlist),
        default_policy_registry(),
        site="mangaone",
        selected_keys=["sample-0004"],
        runtime_path=str(runtime),
        env_file=str(env_file),
        output_root=str(output_root),
        library_dir=str(library_dir),
        metrics_root=str(metrics_root),
    )
    assert not preview.blockers
    request = {
        "action": "batch",
        "selected_keys": ["sample-0004"],
        "sites": ["mangaone"],
        "keys_by_site": {"mangaone": ["sample-0004"]},
        "catalog_path": str(db),
        "watchlist_path": str(watchlist),
        "runtime_path": str(runtime),
        "env_file": str(env_file),
        "output_root": str(output_root),
        "library_dir": str(library_dir),
        "metrics_root": str(metrics_root),
        "plan_fingerprint": preview.fingerprint,
    }
    return request, db, watchlist, runtime, env_file


@pytest.mark.parametrize("mutation", ["watchlist", "runtime", "env", "catalog"])
def test_worker_rejects_real_input_drift_before_site_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    request, db, watchlist, runtime, env_file = _isolated_sample_request(tmp_path)
    if mutation == "watchlist":
        WatchlistService(watchlist).set_enabled("sample-0004", False)
    elif mutation == "runtime":
        runtime.write_text("sites:\n  mangaone: {}\n", encoding="utf-8")
    elif mutation == "env":
        env_file.write_text("CRAWLER_CDP_ENDPOINT=http://127.0.0.1:9333\n", encoding="utf-8")
    else:
        CatalogService(db).update_source_external_state(
            "mangaone", "53", access_mode="unknown"
        )

    monkeypatch.setattr(
        "screenshot_crawler.cli._run_batch_run_locked",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("site entered")),
    )
    with pytest.raises(RuntimeError, match="Catalog/Watchlist changed after confirmation"):
        asyncio.run(_run(request))


def test_worker_rejects_real_zip_collision_before_site_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request, db, watchlist, _runtime, _env_file = _isolated_sample_request(tmp_path)
    catalog = CatalogService(db)
    planner = BatchPlanner(
        catalog,
        default_policy_registry(),
        watchlist=WatchlistService(watchlist),
        library_dir=tmp_path / "Books",
    )
    candidate = planner.plan(
        site="mangaone", selected_keys=["sample-0004"]
    ).candidates[0]
    item = catalog.get_item(candidate.item_id)
    work = catalog.get_work(item.work_id)
    source = catalog.get_source(candidate.source_id)
    metadata = archive_metadata_for_catalog(work, item, source)
    stem, title, genre, _order, _author = archive_stem(
        metadata,
        artifact_prefix=candidate.artifact_prefix,
        artifact_disambiguator=candidate.artifact_disambiguator,
    )
    archive_path = tmp_path / "Books" / genre / title / f"{stem}.zip"
    archive_path.parent.mkdir(parents=True)
    archive_path.write_bytes(b"synthetic collision")
    monkeypatch.setattr(
        "screenshot_crawler.cli._run_batch_run_locked",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("site entered")),
    )
    from screenshot_crawler.batch import BatchPlanningError

    with pytest.raises(BatchPlanningError, match="Candidate output already exists"):
        asyncio.run(_run(request))


def test_missing_env_file_is_treated_as_empty_for_worker_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request, _db, _watchlist, _runtime, env_file = _isolated_sample_request(tmp_path)
    env_file.unlink()
    monkeypatch.setattr(
        "screenshot_crawler.execution_worker._aggregate_fingerprint",
        lambda request, policies: request["plan_fingerprint"],
    )
    monkeypatch.setattr(
        "screenshot_crawler.cli._run_batch_run_locked",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("site entered")),
    )
    with pytest.raises(AssertionError, match="site entered"):
        asyncio.run(_run(request))


def test_endpoint_identity_hash_tracks_effective_process_endpoint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    missing_env = tmp_path / "missing.env"
    monkeypatch.setenv("CRAWLER_CDP_ENDPOINT", "http://127.0.0.1:9222")
    first = _effective_endpoint_hash(
        "mangaone", env_file=str(missing_env), cdp_endpoint=None
    )
    monkeypatch.setenv("CRAWLER_CDP_ENDPOINT", "http://127.0.0.1:9333")
    second = _effective_endpoint_hash(
        "mangaone", env_file=str(missing_env), cdp_endpoint=None
    )
    assert first != second
