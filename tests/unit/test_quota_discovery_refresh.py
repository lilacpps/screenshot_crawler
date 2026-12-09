import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import yaml

from screenshot_crawler import cli
from screenshot_crawler.batch import BatchCandidate, BatchExecutionError, BatchPlan
from screenshot_crawler.batch.metrics import BatchMetricsWriter
from screenshot_crawler.batch.quota_refresh import QuotaDiscoveryRefresh
from screenshot_crawler.catalog import (
    CatalogService,
    ItemInput,
    SourceInput,
    SourceTargetInput,
    WorkInput,
)
from screenshot_crawler.core.errors import AccessResourceUnavailableError, AccessStopError
from screenshot_crawler.discovery.models import DiscoveryResult
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.maintenance.work_deletion_gate import catalog_work_lock
from screenshot_crawler.runtime_settings import SiteRuntimeSettings
from screenshot_crawler.watchlist.service import WatchlistService


def _fixture(tmp_path, *, count=1, site="synthetic"):
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    candidates, targets = [], []
    for index in range(count):
        key = f"work-{index}"
        work = catalog.create_work(WorkInput(work_key=key, title=key))
        targets.append({"key": key, "work_key": key, "site": site,
                        "url": f"https://example.invalid/{key}", "label": key})
        for number in (1, 2):
            item = catalog.create_item(ItemInput(order_label=str(number)), work_id=work.id)
            source = catalog.create_source(
                SourceInput(site=site, external_id=f"{key}:{number}", discovery_key=key,
                            access_mode="quota", available=True), item_id=item.id,
            )
            source_target = catalog.create_source_target(
                SourceTargetInput(backend="web", locator=f"https://example.invalid/{source.id}"),
                source_id=source.id,
            )
            candidates.append(BatchCandidate(
                item_id=item.id, source_id=source.id, target_id=source_target.id, site=site,
                backend="web", target_key=source_target.target_key, locator=source_target.locator,
                access_strategy="quota", access_mode="quota", consumes_quota=True,
                quota_resource="resource-a", quota_scope="work", quota_limit=1,
                quota_commit_mode="after_observed_consumption", external_id=source.external_id,
                work_id=work.id, discovery_key=key,
            ))
    path = tmp_path / "watchlist.yaml"
    path.write_text(yaml.safe_dump({"targets": targets}), encoding="utf-8")
    watchlist = WatchlistService(path)
    return catalog, watchlist, candidates, QuotaDiscoveryRefresh(catalog, watchlist)


def _result(target, *, complete=True):
    return DiscoveryResult("full", target.key, 2, 0, 2, complete,
                           "exhausted" if complete else "incomplete", ())


async def test_full_budget_three_per_site_and_once_per_work_across_resource_passes(tmp_path):
    catalog, _watchlist, candidates, refresh = _fixture(tmp_path, count=5)
    calls = []

    async def discover(target):
        calls.append(target.key)
        for candidate in candidates:
            if candidate.discovery_key == target.key:
                catalog.update_source_external_state(
                    candidate.site, candidate.external_id, access_mode="free"
                )
        return _result(target)

    for candidate in candidates[::2]:
        refresh.request(candidate, AccessResourceUnavailableError("readable", refresh_discovery=True))
        other_resource = replace(candidate, quota_resource="resource-b")
        refresh.request(other_resource, AccessResourceUnavailableError("readable", refresh_discovery=True))
    assert len(refresh.pending) == 10
    for candidate in tuple(refresh.pending.values()):
        await refresh.refresh(candidate, discover)
        refresh.request(candidate, AccessResourceUnavailableError("readable", refresh_discovery=True))
    assert calls == ["work-0", "work-1", "work-2"]
    assert refresh.full_discovery_counts == {"synthetic": 3}
    assert len(refresh.processed) == 3


@pytest.mark.parametrize("mode", ("quota", "paid", "unknown"))
async def test_unchanged_or_nonfree_result_disables_more_full_scans_for_site(tmp_path, mode):
    catalog, _watchlist, candidates, refresh = _fixture(tmp_path, count=2)
    calls = []

    async def discover(target):
        calls.append(target.key)
        catalog.update_source_external_state("synthetic", candidates[0].external_id, access_mode=mode)
        return _result(target)

    assert await refresh.refresh(candidates[0], discover) is None
    assert await refresh.refresh(candidates[2], discover) is None
    assert calls == ["work-0"]
    assert refresh.full_discovery_counts == {"synthetic": 1}


@pytest.mark.parametrize("failure", ("incomplete", "timeout", "cancelled"))
async def test_failed_or_cancelled_discovery_never_refunds_budget_or_retries_work(tmp_path, failure):
    _catalog, _watchlist, candidates, refresh = _fixture(tmp_path)

    async def discover(target):
        if failure == "timeout":
            raise TimeoutError("bounded discovery")
        if failure == "cancelled":
            raise asyncio.CancelledError
        return _result(target, complete=False)

    error = {"incomplete": DiscoveryIncompleteError, "timeout": TimeoutError,
             "cancelled": asyncio.CancelledError}[failure]
    with pytest.raises(error):
        await refresh.refresh(candidates[0], discover)
    assert refresh.full_discovery_counts == {"synthetic": 1}
    assert await refresh.refresh(candidates[0], discover) is None


def test_only_explicit_positive_preaction_signal_requests_discovery(tmp_path):
    _catalog, _watchlist, candidates, refresh = _fixture(tmp_path)
    refresh.request(candidates[0], AccessResourceUnavailableError("ordinary unavailable"))
    assert refresh.pending == {}
    with pytest.raises(BatchExecutionError, match="Unsafe"):
        refresh.request(replace(candidates[0], quota_commit_mode="before_run"),
                        AccessResourceUnavailableError("readable", refresh_discovery=True))
    error = AccessResourceUnavailableError("readable", refresh_discovery=True)
    error.resource_consumed = True
    with pytest.raises(BatchExecutionError, match="Unsafe"):
        refresh.request(candidates[0], error)


@pytest.mark.parametrize("stop", ("resource-exhausted", "item-completed"))
async def test_completed_slot_or_stopped_resource_never_starts_discovery(tmp_path, stop):
    catalog, _watchlist, candidates, refresh = _fixture(tmp_path)
    candidate = candidates[0]
    refresh.request(candidate, AccessResourceUnavailableError("readable", refresh_discovery=True))
    if stop == "resource-exhausted":
        refresh.stop_resource(candidate.site, candidate.quota_resource)
    else:
        catalog.mark_item_completed(candidate.item_id)

    async def never_discover(_target):
        pytest.fail("A spent slot or stopped resource must not contact the site")

    assert await refresh.refresh(candidate, never_discover) is None
    assert refresh.full_discovery_counts == {}


@pytest.mark.parametrize("outcome", ("consumed-last", "empty"))
async def test_cli_pass_stop_disables_pending_quota_refresh(tmp_path, outcome):
    _catalog, _watchlist, candidates, refresh = _fixture(tmp_path)
    first, second = candidates
    refresh.request(first, AccessResourceUnavailableError("readable", refresh_discovery=True))
    session = SimpleNamespace(new_page=AsyncMock(return_value=object()), close_page=AsyncMock())
    execute = AsyncMock(return_value=SimpleNamespace(
        resource="resource-a", resource_consumed=True, stop_resource_pass=True
    ))
    if outcome == "empty":
        execute.side_effect = AccessResourceUnavailableError("empty", stop_resource_pass=True)
    executor = SimpleNamespace(
        quota_discovery_refresh=refresh, grant_only_skip_reason=lambda _candidate: None,
        execute_grant_only_candidate=execute,
    )
    args = SimpleNamespace(site="synthetic", output_root=tmp_path, max_pages=2, max_same_content=2)
    assert await cli._execute_batch_candidates(
        args, session, executor, [second], phase="original", grant_only=True,
        inter_candidate_delay_ms=0,
    ) == (1, False)

    async def never_discover(_target):
        pytest.fail("A stopped resource must not restart through Discovery recovery")

    assert await refresh.refresh(first, never_discover) is None
    assert refresh.last_skip_reason == "resource_pass_stopped"
    session.close_page.assert_awaited_once()


async def test_profile_failure_closes_discovery_page_without_returning_budget(tmp_path):
    catalog, watchlist, candidates, refresh = _fixture(tmp_path)
    refresh.request(candidates[0], AccessResourceUnavailableError("readable", refresh_discovery=True))
    page = object()
    session = SimpleNamespace(new_page=AsyncMock(return_value=page), close_page=AsyncMock())

    def fail_profile(_site):
        raise ValueError("profile")

    executor = SimpleNamespace(
        catalog=catalog, watchlist=watchlist,
        runtime_settings=SiteRuntimeSettings(discovery_inter_target_delay_ms=0),
        adapters=SimpleNamespace(create=fail_profile),
    )
    with pytest.raises(ValueError, match="profile"):
        await cli._execute_quota_discovery_refreshes(
            SimpleNamespace(), session, executor, None, refresh, policy=None, metrics=None,
        )
    session.close_page.assert_awaited_once_with(page)
    assert refresh.full_discovery_counts == {"synthetic": 1}


async def test_discovery_keeps_the_callers_catalog_lock_owner(tmp_path, monkeypatch):
    catalog, watchlist, candidates, refresh = _fixture(tmp_path)
    original = candidates[0]
    refresh.request(original, AccessResourceUnavailableError("readable", refresh_discovery=True))
    session = SimpleNamespace(new_page=AsyncMock(return_value=object()), close_page=AsyncMock())

    async def wait_for_stop():
        await asyncio.Event().wait()

    guard = SimpleNamespace(start=Mock(), wait_for_stop=wait_for_stop,
                            raise_if_stopped=Mock(), check_page=AsyncMock(), close=AsyncMock())

    class Discovery:
        def __init__(self, *_args, **_kwargs):
            pass

        async def discover(self, _page, target, mode):
            assert mode == "full"
            # The real DiscoveryService takes this same reentrant, task-owned
            # lock. A background Discovery Task must not impersonate its owner.
            with catalog_work_lock(catalog.path):
                catalog.update_source_external_state(original.site, original.external_id,
                                                     access_mode="free")
                await asyncio.sleep(0)
                return _result(target)

    monkeypatch.setattr(cli, "AccessGuard", SimpleNamespace(from_profile=lambda **_kwargs: guard))
    monkeypatch.setattr(cli, "DiscoveryService", Discovery)
    monkeypatch.setattr(cli, "_discovery_registry", lambda: None)
    executor = SimpleNamespace(
        catalog=catalog, watchlist=watchlist,
        runtime_settings=SiteRuntimeSettings(discovery_inter_target_delay_ms=0),
        adapters=SimpleNamespace(create=lambda _site: SimpleNamespace(get_access_profile=lambda: None)),
    )
    with catalog_work_lock(catalog.path):
        await cli._execute_quota_discovery_refreshes(
            SimpleNamespace(), session, executor, SimpleNamespace(plan=lambda **_kwargs: BatchPlan()),
            refresh, policy=None, metrics=SimpleNamespace(record_access_event=lambda _event: None),
        )
    assert catalog.get_source(original.source_id).access_mode == "free"
    session.close_page.assert_awaited_once()


@pytest.mark.parametrize("failure", ("timeout", "cancel"))
async def test_discovery_deadline_and_gui_cancel_stop_operation_before_reselection(
    tmp_path, monkeypatch, failure,
):
    catalog, watchlist, candidates, refresh = _fixture(tmp_path)
    refresh.request(candidates[0], AccessResourceUnavailableError("readable", refresh_discovery=True))
    page = object()
    session = SimpleNamespace(new_page=AsyncMock(return_value=page), close_page=AsyncMock())
    started = asyncio.Event()
    cancelled = []

    async def discover(_page, _target, _mode):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append("discovery")

    async def wait_for_stop():
        await asyncio.Event().wait()

    def checkpoint():
        if failure == "cancel" and started.is_set():
            raise asyncio.CancelledError

    guard = SimpleNamespace(start=Mock(), wait_for_stop=wait_for_stop,
                            raise_if_stopped=Mock(), check_page=AsyncMock(), close=AsyncMock())
    monkeypatch.setattr(cli, "AccessGuard", SimpleNamespace(from_profile=lambda **_kwargs: guard))
    monkeypatch.setattr(cli, "DiscoveryService", lambda *_args, **_kwargs: SimpleNamespace(discover=discover))
    monkeypatch.setattr(cli, "_discovery_registry", lambda: None)
    monkeypatch.setattr(cli, "FULL_DISCOVERY_TIMEOUT_SECONDS", 0.05)
    executor = SimpleNamespace(
        catalog=catalog, watchlist=watchlist,
        runtime_settings=SiteRuntimeSettings(discovery_inter_target_delay_ms=0),
        adapters=SimpleNamespace(create=lambda _site: SimpleNamespace(get_access_profile=lambda: None)),
    )
    with pytest.raises(DiscoveryIncompleteError if failure == "timeout" else asyncio.CancelledError):
        await cli._execute_quota_discovery_refreshes(
            SimpleNamespace(cancel_check=checkpoint), session, executor, None, refresh,
            policy=None, metrics=SimpleNamespace(record_access_event=lambda _event: None),
        )
    assert cancelled == ["discovery"]
    guard.close.assert_awaited_once()
    session.close_page.assert_awaited_once_with(page)
    assert refresh.full_discovery_counts == {"synthetic": 1}


@pytest.mark.parametrize("mutation", ("selected-key", "external-id", "disabled", "archived"))
async def test_refresh_honors_watchlist_scope_and_catalog_identity(tmp_path, mutation):
    _catalog, watchlist, candidates, refresh = _fixture(tmp_path)
    candidate = candidates[0]
    if mutation == "selected-key":
        refresh.selected_keys = frozenset(("another-key",))
    elif mutation == "external-id":
        candidate = replace(candidate, external_id="wrong")
    elif mutation == "disabled":
        watchlist.update_target("work-0", enabled=False)
    else:
        watchlist.set_work_archived("work-0", True)

    async def never_discover(_target):
        pytest.fail("Scope rejection must precede Discovery")

    if mutation == "disabled":
        assert await refresh.refresh(candidate, never_discover) is None
    else:
        with pytest.raises(BatchExecutionError, match="ownership"):
            await refresh.refresh(candidate, never_discover)
    assert refresh.full_discovery_counts == {}


@pytest.mark.parametrize("deferred", (False, True))
@pytest.mark.parametrize("replacement_also_free", (False, True))
@pytest.mark.parametrize("grant_only", (False, True))
@pytest.mark.parametrize("fatal_guard", (False, True))
async def test_cli_refreshes_after_entry_cleanup_and_reselects_one_quota_slot(
    tmp_path, monkeypatch, deferred, replacement_also_free, grant_only, fatal_guard,
):
    catalog, watchlist, candidates, refresh = _fixture(tmp_path)
    first, second = candidates
    events, executed = [], []

    class Session:
        async def new_page(self):
            events.append("page-open")
            return object()

        async def close_page(self, _page):
            events.append("page-close")

    class Guard:
        @classmethod
        def from_profile(cls, **_kwargs):
            return cls()

        def start(self, _page):
            events.append("guard-open")

        async def wait_for_stop(self):
            await asyncio.Event().wait()

        def raise_if_stopped(self):
            if fatal_guard:
                raise AccessStopError(reason="http_429", site="synthetic", url="https://example.invalid/")

        async def check_page(self, _page):
            pass

        async def close(self):
            events.append("guard-close")

    class Discovery:
        def __init__(self, *_args, **_kwargs):
            pass

        async def discover(self, _page, target, mode):
            assert mode == "full"
            assert events.index("page-close") < events.index("guard-open")
            events.append("discovery")
            catalog.update_source_external_state(first.site, first.external_id, access_mode="free")
            return _result(target)

    class Planner:
        def plan(self, **kwargs):
            if kwargs.get("quota_resource") is None:
                return BatchPlan([replace(second, access_strategy="direct", consumes_quota=False)])
            assert kwargs["selected_keys"] == ("work-0",)
            assert kwargs["quota_resource"] == "resource-a"
            assert kwargs.get("output_mode", "capture") == ("grant_only" if grant_only else "capture")
            # Include off-resource/Work/direct entries to verify boundary filtering.
            return BatchPlan([first, second, replace(second, quota_resource="resource-b"),
                              replace(second, work_id=999), replace(second, access_strategy="direct")])

    class Executor:
        runtime_settings = SiteRuntimeSettings(
            inter_candidate_delay_ms=0, discovery_inter_target_delay_ms=0
        )
        adapters = SimpleNamespace(create=lambda _site: SimpleNamespace(get_access_profile=lambda: None))

        def grant_only_skip_reason(self, _candidate):
            return None

        async def execute_grant_only_candidate(self, _page, candidate, **_kwargs):
            executed.append(candidate.source_id)
            if candidate == first or replacement_also_free:
                raise AccessResourceUnavailableError("positive readable", refresh_discovery=True)
            assert events.index("guard-close") < len(events)
            return SimpleNamespace(resource="resource-a", resource_consumed=True,
                                   archive_path=tmp_path / "replacement.zip")

        @asynccontextmanager
        async def prepare_access_resource_candidates(self, page, pool, resource):
            assert resource == "resource-a"
            events.append("prepared-open")
            yield SimpleNamespace(
                page=page, resolution=SimpleNamespace(selected_source_ids=(pool[0].source_id,),
                                                     skipped_source_reasons=()),
            )
            events.append("prepared-close")

    executor = Executor()
    executor.catalog, executor.watchlist, executor.quota_discovery_refresh = catalog, watchlist, refresh
    args = SimpleNamespace(site="synthetic", grant_only="resource-a" if grant_only else None,
                           output_root=tmp_path / "output",
                           max_pages=10, max_same_content=3, keep_open=False)
    monkeypatch.setattr(cli, "DiscoveryService", Discovery)
    monkeypatch.setattr(cli, "AccessGuard", Guard)
    monkeypatch.setattr(cli, "_discovery_registry", lambda: object())

    async def normal_execute(_args, session, executor, candidate, **_kwargs):
        page = await session.new_page()
        try:
            if candidate.access_strategy == "direct":
                events.append("replacement-capture")
                return SimpleNamespace(archive_path=tmp_path / "replacement.zip")
            return await executor.execute_grant_only_candidate(page, candidate)
        finally:
            await session.close_page(page)

    monkeypatch.setattr(cli, "_execute_normal_candidate_with_retry", normal_execute)
    metrics = BatchMetricsWriter(tmp_path / "metrics", site="synthetic")
    try:
        processed, _ = await cli._execute_batch_candidates(
            args, Session(), executor, [first], phase="original", grant_only=grant_only,
            attempt_limit=1, inter_candidate_delay_ms=0, metrics=metrics,
        )
        assert processed == 1  # The replacement consumes this slot, not a new --limit slot.
        async def recover():
            await cli._execute_quota_discovery_refreshes(
                args, Session(), executor, Planner(), refresh,
                policy=SimpleNamespace(defer_quota_access_to_grant_phase=lambda: deferred), metrics=metrics,
            )

        if fatal_guard:
            with pytest.raises(AccessStopError, match="http_429"):
                await recover()
        else:
            await recover()
    finally:
        metrics.close()
    assert executed == ([first.source_id] if fatal_guard else [first.source_id, second.source_id])
    assert events.count("discovery") == 1
    assert refresh.pending == {}
    assert events.count("page-open") == events.count("page-close")
    assert events.count("replacement-capture") == int(
        deferred and not grant_only and not replacement_also_free and not fatal_guard
    )
