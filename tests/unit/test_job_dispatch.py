import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event

import pytest
import yaml

from screenshot_crawler.catalog.job_lock import CatalogJobLock
from screenshot_crawler.management.execution import ExecutionPlanService
from screenshot_crawler.management.job_controller import JobController
from screenshot_crawler.management.job_dispatch import JobDispatcher
from screenshot_crawler.management.jobs import JobEvent, JobStateError, JobStore
from screenshot_crawler.management.schedule_requests import prepare_schedule
from screenshot_crawler.management.schedule_store import (
    ScheduleConfig,
    ScheduleContext,
    ScheduleStore,
)
from screenshot_crawler.management.scheduler import JST, Scheduler


class SyntheticController(JobController):
    def start_job(self, job_id):
        self.store.set_state(job_id, "running")
        self.active_job_id = job_id
        return job_id


def _write_watchlist(context, *targets, archived=()):
    Path(context.watchlist_path).write_text(yaml.safe_dump({
        "targets": [
            {"key": name, "work_key": name, "url": f"https://example.invalid/{name}",
             "label": name, "site": site, "enabled": enabled}
            for name, site, enabled in targets
        ],
        "archived_work_keys": list(archived),
    }), encoding="utf-8")


@pytest.fixture
def env(tmp_path):
    context = ScheduleContext(*(str(tmp_path / name) for name in (
        "catalog.sqlite", "watchlist.yaml", "runtime.yaml", ".env", "output", "library", "metrics",
    )))
    Path(context.catalog_path).touch()
    _write_watchlist(context, ("one", "mangaone", True))
    clock = [datetime(2026, 12, 7, 8, 50, tzinfo=JST)]
    controller = SyntheticController(JobStore(tmp_path / "management.sqlite"))
    store = ScheduleStore(controller.store)
    scheduler = Scheduler(store, clock=lambda: clock[0])
    dispatcher = JobDispatcher(controller, scheduler)
    dispatcher.startup(controller.reconcile())
    store.bind(context, clock[0])
    store.set_enabled(True, context, clock[0])
    try:
        yield dispatcher, context, clock
    finally:
        controller.close()


def _config():
    return ScheduleConfig("Discovery", "09:00", (0,), "discover_full", enabled=True,
                          sites=("mangaone",), allow_full_discovery=True)


def _finish(dispatcher, state="succeeded"):
    job_id = dispatcher.controller.active_job_id
    dispatcher.controller.store.set_state(job_id, state)
    dispatcher.controller.active_job_id = None
    dispatcher.observe(job_id, state)


@pytest.mark.parametrize("mode", ["full", "incremental"])
def test_schedule_switch_scope_and_legacy_full_approval(env, mode):
    import json

    _, context, _ = env
    _write_watchlist(context, ("off", "mangaone", False), ("on", "mangaone", True))
    config = replace(_config(), action=f"discover_{mode}")
    prepared = prepare_schedule(config, context)
    assert prepared.request.selected_keys == ({"off", "on"} if mode == "full" else {"on"})
    old = json.loads(config.to_json())
    del old["allow_full_discovery"]
    legacy = ScheduleConfig.from_json(json.dumps(old))
    assert not legacy.allow_full_discovery
    if mode == "full":
        with pytest.raises(ValueError, match="edit and save"):
            prepare_schedule(legacy, context)
    else:
        assert prepare_schedule(legacy, context).request.selected_keys == {"on"}


def test_serial_fifo_and_latest_selection(env):
    dispatcher, context, clock = env
    store = dispatcher.store
    store.save(_config(), clock[0])
    request = prepare_schedule(_config(), context).request
    first = dispatcher.queue(request)
    assert dispatcher.launch(dispatcher.next_entry(context, [first]), context) == first
    clock[0] += timedelta(minutes=10)
    due, = dispatcher.scheduler.tick(context)
    assert not dispatcher.next_entry(context, [])
    clock[0] += timedelta(seconds=1)
    last = dispatcher.queue(request)
    _write_watchlist(context, ("added", "mangaone", True), ("other", "magapoke", True),
                     ("disabled", "mangaone", False), ("archived", "mangaone", True), archived=("archived",))
    _finish(dispatcher)
    entry = dispatcher.next_entry(context, [first, last])
    assert entry.run["run_id"] == due
    prepared = dispatcher.prepare(entry, context)
    assert prepared.request.selected_keys == {"added", "disabled"}
    job_id = dispatcher.launch(entry, context, prepared)
    assert store.run_for_job(job_id)["run_id"] == due
    assert dispatcher.next_entry(context, [first, last]) is None
    with pytest.raises(JobStateError, match="no longer pending"):
        dispatcher.controller.queue(prepared.request, reservation=(due, dispatcher.scheduler.session_id))
    _finish(dispatcher)
    assert dispatcher.next_entry(context, [first, last]).job_id == last


def test_grant_consent_dynamic_sites_and_empty_explicit_selection(env):
    _, context, _ = env
    _write_watchlist(context, ("pc", "piccoma", False), ("other", "example_unknown", True))
    config = ScheduleConfig(
        "Grant", "09:00", (0,), "grant_only", all_sites=True, default_resource="all",
        limit=2, allow_resource_consumption=True,
    )
    prepared = prepare_schedule(config, context)
    request = prepared.request
    assert request.selected_keys == {"pc"}
    assert request.resources_by_site == (("piccoma", "all"),)
    assert request.allow_quota_access and request.limit == 2
    assert request.plan_fingerprint == ExecutionPlanService().input_fingerprint_v2(request)
    assert prepared.note == "example_unknown: unsupported action, excluded"
    assert prepare_schedule(_config(), context).request is None
    unsupported = replace(config, all_sites=False, sites=("piccoma",), default_resource=None,
                          resources_by_site=(("piccoma", "retired_resource"),))
    with pytest.raises(ValueError, match="no longer supported"):
        prepare_schedule(unsupported, context)


@pytest.mark.parametrize(("state", "unknown"), [
    ("failed", False), ("partial", False), ("cancelled", False),
    ("failed", True), ("succeeded", True),
])
def test_terminal_job_outcomes_allow_next_scheduled_job(env, state, unknown):
    dispatcher, context, clock = env
    store = dispatcher.store
    store.save(_config(), clock[0])
    batch = replace(_config(), action="batch_run", allow_resource_consumption=True)
    request = prepare_schedule(batch, context).request
    first = dispatcher.queue(request)
    assert dispatcher.launch(dispatcher.next_entry(context, [first]), context) == first
    if unknown:
        dispatcher.controller.store.append_event(JobEvent(first, "grant_unknown", result="unknown"))
    _finish(dispatcher, state)
    assert dispatcher.controller.store.get_job(first)["state"] == state
    if unknown:
        assert any(event["event_type"] == "grant_unknown" for event in store.jobs.list_events(first))
    assert store.settings()["paused_reason"] is None
    assert store.settings()["dispatch_job_id"] is None
    assert dispatcher.next_entry(context, [first]) is None

    clock[0] += timedelta(minutes=10)
    due, = dispatcher.scheduler.tick(context)
    entry = dispatcher.next_entry(context, [first])
    assert entry.run["run_id"] == due
    second = dispatcher.launch(entry, context, dispatcher.prepare(entry, context))
    assert second != first
    assert store.run_for_job(second)["state"] == "admitted"
    _finish(dispatcher)


def test_interruption_latch_holds_reservations_and_explicit_success_does_not_resume(env):
    dispatcher, context, clock = env
    store = dispatcher.store
    preset = store.save(_config(), clock[0])
    request = prepare_schedule(_config(), context).request
    first = dispatcher.queue(request)
    dispatcher.launch(dispatcher.next_entry(context, [first]), context)
    _finish(dispatcher, "interrupted")
    assert store.settings()["paused_reason"]
    clock[0] += timedelta(minutes=10)
    dispatcher.scheduler.tick(context)
    assert store.runs()[0]["state"] == "skipped"
    explicit = dispatcher.reserve_manual(preset, 1, context)
    assert dispatcher.next_entry(context, []) is None
    entry = dispatcher.next_entry(context, [], explicit_run=explicit)
    dispatcher.launch(entry, context, dispatcher.prepare(entry, context))
    _finish(dispatcher)
    assert store.settings()["paused_reason"]
    dispatcher.resume(context)
    assert not store.settings()["paused_reason"]
    assert len(store.runs()) == 2


def test_atomic_admission_and_cancel_created_job(env):
    dispatcher, context, clock = env
    store = dispatcher.store
    preset = store.save(_config(), clock[0])
    clock[0] += timedelta(minutes=10)
    due, = dispatcher.scheduler.tick(context)
    run_ref = due, dispatcher.scheduler.session_id
    request = prepare_schedule(_config(), context).request
    with store.transaction() as connection:
        connection.execute(
            """CREATE TRIGGER error_at_link BEFORE UPDATE OF job_id ON schedule_runs
            BEGIN SELECT RAISE(ABORT, 'synthetic association failure'); END"""
        )
    with pytest.raises(sqlite3.IntegrityError, match="association failure"):
        dispatcher.launch(dispatcher.next_entry(context, []), context, prepare_schedule(_config(), context))
    assert dispatcher.storage_error
    assert not dispatcher.controller.store.list_jobs()
    assert store.runs()[0]["job_id"] is None
    assert not dispatcher.controller.active_job_id
    with store.transaction() as connection:
        connection.execute("DROP TRIGGER error_at_link")
    job_id = dispatcher.controller.queue(request, reservation=run_ref)
    manual_run = dispatcher.reserve_manual(preset, 1, context)
    store.set_enabled(False, context, clock[0])
    assert store.runs()[0]["run_id"] == manual_run
    assert store.runs()[0]["state"] == "waiting"
    assert dispatcher.controller.store.get_job(job_id)["state"] == "cancelled"
    assert dispatcher.controller.store.list_tasks(job_id)[0]["state"] == "cancelled"


@pytest.mark.parametrize("state", ["failed", "interrupted"])
def test_restart_holds_old_running_intent_and_bound_context(env, state):
    dispatcher, context, clock = env
    preset = dispatcher.store.save(_config(), clock[0])
    held = dispatcher.reserve_manual(preset, 1, context)
    old_job = dispatcher.queue(prepare_schedule(_config(), context).request)
    dispatcher.store.set_dispatch_job(old_job)
    dispatcher.controller.store.set_state(old_job, state)
    restarted = JobDispatcher(dispatcher.controller, Scheduler(dispatcher.store, clock=lambda: clock[0]))
    restarted.startup(())
    assert restarted.store.runs()[0]["run_id"] == held
    assert restarted.store.runs()[0]["state"] == "held"
    settings = restarted.store.settings()
    assert settings["dispatch_job_id"] is None
    assert settings["paused_reason"] == (f"interrupted — {old_job}" if state == "interrupted" else None)
    other = replace(context, library_dir=context.library_dir + "-other")
    assert restarted.next_entry(other, []) is None
    with pytest.raises(RuntimeError, match="bound execution environment"):
        restarted.resume(other)


def test_catalog_lock_waits_without_creating_job_or_latching_failure(env):
    dispatcher, context, clock = env
    preset = dispatcher.store.save(_config(), clock[0])
    dispatcher.reserve_manual(preset, 1, context)
    entry = dispatcher.next_entry(context, [])
    prepared = dispatcher.prepare(entry, context)
    locked, release = Event(), Event()

    def hold_catalog():
        with CatalogJobLock(context.catalog_path):
            locked.set()
            assert release.wait(10)

    with ThreadPoolExecutor(1) as executor:
        future = executor.submit(hold_catalog)
        try:
            assert locked.wait(5)
            assert dispatcher.launch(entry, context, prepared) is None
            assert dispatcher.wait_reason
            assert not dispatcher.controller.store.list_jobs()
            assert not dispatcher.store.settings()["paused_reason"]
        finally:
            release.set()
        future.result()
    assert dispatcher.launch(entry, context, prepared)


def test_reconcile_keeps_unverified_previous_worker_blocked(env):
    dispatcher, context, _ = env
    request = prepare_schedule(_config(), context).request
    job = dispatcher.queue(request)
    dispatcher.store.set_dispatch_job(job)
    dispatcher.controller.store.set_worker_identity(job, pid=2_000_000_000, token="synthetic-unverified")
    restarted = JobDispatcher(dispatcher.controller, Scheduler(dispatcher.store))
    restarted.startup(dispatcher.controller.reconcile())
    assert dispatcher.controller.orphaned_live_worker
    assert restarted.store.settings()["dispatch_job_id"] == job
    assert restarted.next_entry(context, [], explicit_job=job) is None
    with pytest.raises(RuntimeError, match="remains unverified"):
        restarted.resume(context)
