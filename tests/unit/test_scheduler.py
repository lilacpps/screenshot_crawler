import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from screenshot_crawler.maintenance.work_deletion import WorkDeletionPreviewService
from screenshot_crawler.management import job_controller
from screenshot_crawler.management.execution import JobExecutionRequest
from screenshot_crawler.management.job_controller import JobController
from screenshot_crawler.management.jobs import JobEvent, JobStore, ManagementSchemaError
from screenshot_crawler.management.schedule_store import (
    ScheduleConfig,
    ScheduleContext,
    ScheduleStore,
)
from screenshot_crawler.management.scheduler import JST, Scheduler, next_due

MONDAY = datetime(2026, 12, 7, 8, 50, tzinfo=JST)


def _legacy_store(tmp_path):
    catalog = tmp_path / "catalog.sqlite"
    store = JobStore(tmp_path / "management.sqlite", catalog_path=catalog)
    store.initialize()
    job_id, _ = store.create_job(JobExecutionRequest(
        action="batch", selected_keys=frozenset({"one"}), sites=("mangaone",),
        keys_by_site=(("mangaone", ("one",)),), plan_fingerprint="legacy",
        catalog_path=str(catalog),
    ))
    store.append_event(JobEvent(job_id, "job_queued"))
    (store.job_dir(job_id) / "stdout.log").write_text("legacy synthetic log", encoding="utf-8")
    with closing(sqlite3.connect(store.path)) as connection, connection:
        for table in ("schedule_runs", "schedules", "scheduler_settings"):
            connection.execute(f"DROP TABLE {table}")
        connection.execute("UPDATE management_meta SET schema_version=1")
    return store, job_id


def _version(path):
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute("SELECT schema_version FROM management_meta").fetchone()[0]


def test_legacy_migration_preserves_job_records_backup_and_readers(tmp_path):
    store, job_id = _legacy_store(tmp_path)
    before = tuple(dict(row) for row in (
        store.get_job(job_id), *store.list_tasks(job_id), *store.list_events(job_id),
    ))
    deletion_before = WorkDeletionPreviewService._read_management(
        (str(store.path),), "synthetic", store.catalog_path,
    )
    with pytest.raises(ManagementSchemaError, match="GUI controller"):
        store.initialize()
    controller = JobController(store)
    try:
        assert _version(store.path) == 2
        assert not ScheduleStore(store).settings()["enabled"]
        backup, = tmp_path.glob("management.sqlite.v1-*.bak")
        assert _version(backup) == 1
        for candidate in (store, JobStore(backup)):
            assert tuple(dict(row) for row in (
                candidate.get_job(job_id), *candidate.list_tasks(job_id), *candidate.list_events(job_id),
            )) == before
        assert (store.job_dir(job_id) / "stdout.log").read_text() == "legacy synthetic log"
        assert WorkDeletionPreviewService._read_management(
            (str(store.path),), "synthetic", store.catalog_path,
        ) == deletion_before
        store.initialize()
        assert list(tmp_path.glob("*.bak")) == [backup]
    finally:
        controller.close()


def test_migration_checks_workers_and_rolls_back_all_ddl(tmp_path, monkeypatch):
    import os

    store, job_id = _legacy_store(tmp_path)
    store.set_worker_identity(job_id, pid=os.getpid(), token="synthetic")
    worker_identity = store.job_dir(job_id) / "worker.identity"
    worker_identity.write_text(json.dumps({"pid": os.getpid(), "token": "synthetic"}), encoding="utf-8")
    with pytest.raises(ManagementSchemaError, match="previous management worker"):
        JobController(store)
    assert _version(store.path) == 1
    assert not list(tmp_path.glob("*.bak"))
    worker_identity.unlink()
    with closing(sqlite3.connect(store.path)) as connection, connection:
        connection.execute("UPDATE jobs SET worker_pid=2000000000")
    with pytest.raises(ManagementSchemaError, match="exit is unverified"):
        JobController(store)
    with closing(sqlite3.connect(store.path)) as connection, connection:
        connection.execute("UPDATE jobs SET worker_pid=NULL, worker_start_token=NULL, state='queued'")
    install = JobStore._install_schedule_schema

    def fail_after_ddl(connection):
        install(connection)
        raise sqlite3.OperationalError("simulated DDL failure")

    with monkeypatch.context() as patch:
        patch.setattr(JobStore, "_install_schedule_schema", staticmethod(fail_after_ddl))
        with pytest.raises(ManagementSchemaError):
            JobController(store)
    assert _version(store.path) == 1
    with closing(sqlite3.connect(store.path)) as connection:
        assert connection.execute("SELECT name FROM sqlite_master WHERE name='schedules'").fetchone() is None
    controller = JobController(store)
    controller.close()
    assert _version(store.path) == 2


@pytest.mark.parametrize("has_launcher_identity", [True, False])
@pytest.mark.parametrize("observed_start", ["300", "100", None])
def test_migration_and_reconcile_check_reused_launcher_pid(
    tmp_path, monkeypatch, has_launcher_identity, observed_start,
):
    store, job_id = _legacy_store(tmp_path)
    store.set_worker_identity(job_id, pid=101, token="synthetic")
    store.set_state(job_id, "interrupted")
    job_dir = store.job_dir(job_id)
    (job_dir / "worker.identity").write_text(json.dumps({
        "pid": 102, "token": "synthetic", "start_identity": "200",
    }), encoding="utf-8")
    if has_launcher_identity:
        (job_dir / "launcher.identity").write_text(json.dumps({
            "pid": 101, "token": "synthetic", "start_identity": "100",
        }), encoding="utf-8")
    monkeypatch.setattr(job_controller, "_pid_alive", lambda pid: pid == 101)
    monkeypatch.setattr(job_controller, "process_start_identity", lambda pid: observed_start if pid == 101 else None)
    if observed_start != "300":
        with pytest.raises(ManagementSchemaError, match="previous management worker"):
            JobController(store)
        assert _version(store.path) == 1
        assert not list(tmp_path.glob("*.bak"))
        return
    controller = JobController(store)
    try:
        assert _version(store.path) == 2
        assert controller.reconcile() == ()
        assert not controller.orphaned_live_worker
        assert store.get_job(job_id)["state"] == "interrupted"
        backup, = tmp_path.glob("management.sqlite.v1-*.bak")
        assert _version(backup) == 1
    finally:
        controller.close()


@pytest.fixture
def schedule_env(tmp_path):
    job_store = JobStore(tmp_path / "management.sqlite")
    job_store.initialize()
    context = ScheduleContext(*(str(tmp_path / name) for name in (
        "catalog.sqlite", "watchlist.yaml", "runtime.yaml", ".env", "output", "library", "metrics",
    )))
    store = ScheduleStore(job_store)
    store.bind(context, MONDAY)
    return store, context


def _config(name="Monday", *, at="09:00"):
    return ScheduleConfig(name, at, (0,), "discover_full", enabled=True, sites=("mangaone",))


@pytest.mark.parametrize("change", [
    {"name": " "}, {"time": "9:10"}, {"time": "24:00"}, {"weekdays": (True,)},
    {"weekdays": ()}, {"sites": ()}, {"all_sites": True}, {"limit": 1},
    {"action": "batch_run"}, {"action": "grant_only", "allow_resource_consumption": True},
    {"enabled": 1}, {"resources_by_site": (("mangaone", "all"),)},
])
def test_invalid_schedule_settings(change):
    with pytest.raises(ValueError):
        replace(_config(), **change)


def test_crud_revision_order_and_cancellation(schedule_env):
    store, context = schedule_env
    first = store.save(_config(), MONDAY)
    second = store.duplicate(first, "Copy", MONDAY)
    assert not store.schedules()[1].config.enabled
    store.move(second, -1)
    assert [row.schedule_id for row in store.schedules()] == [second, first]
    clock = [MONDAY]
    scheduler = Scheduler(store, clock=lambda: clock[0])
    store.set_enabled(True, context, clock[0])
    manual = store.reserve_manual(first, 1, scheduler.session_id, context, clock[0])
    clock[0] += timedelta(minutes=11)
    scheduled, = scheduler.tick(context)
    store.save(_config("Edited"), clock[0], schedule_id=first, expected_revision=1)
    with pytest.raises(ValueError, match="changed"):
        store.save(_config(), clock[0], schedule_id=first, expected_revision=1)
    store.set_enabled(False, context, clock[0])
    store.delete(first, clock[0])
    assert [item.schedule_id for item in store.schedules()] == [second]
    assert len(store.schedules(include_deleted=True)) == 2
    runs = {row["run_id"]: row for row in store.runs(schedule_id=first)}
    assert runs[scheduled]["state"] == "cancelled"
    assert runs[manual]["state"] == "waiting"
    assert ScheduleConfig.from_json(runs[manual]["config_json"]).name == "Monday"
    assert store.cancel(manual)
    assert not store.cancel(manual)


def test_clock_same_day_sleep_order_restart_and_rollback(schedule_env):
    store, context = schedule_env
    first = store.save(_config(at="09:05"), MONDAY)
    second = store.save(_config(at="09:00"), MONDAY)
    third = store.save(_config(at="09:05"), MONDAY)
    store.move(third, -1)
    store.move(third, -1)
    clock = [MONDAY]
    store.set_enabled(True, context, clock[0])
    scheduler = Scheduler(store, clock=lambda: clock[0])
    clock[0] += timedelta(minutes=30)
    scheduler.tick(context)
    assert [row["schedule_id"] for row in reversed(store.runs())] == [second, third, first]
    assert store.runs()[-1]["scheduled_at"] == "2026-12-07T00:00:00.000000+00:00"
    assert scheduler.tick(context) == ()
    clock[0] = MONDAY
    assert scheduler.tick(context) == ()
    clock[0] += timedelta(minutes=30)
    assert scheduler.tick(context) == ()
    restarted = Scheduler(store, clock=lambda: clock[0])
    assert restarted.tick(context) == ()
    clock[0] += timedelta(days=7)
    assert len(scheduler.tick(context)) == 3
    assert {row["state"] for row in store.runs(limit=3)} == {"skipped"}


def test_off_enable_edit_boundaries_and_jst_midnight(schedule_env):
    store, context = schedule_env
    clock = [MONDAY]
    scheduler = Scheduler(store, clock=lambda: clock[0])
    schedule_id = store.save(_config(), clock[0])
    clock[0] += timedelta(minutes=12)
    store.set_enabled(True, context, clock[0])
    assert scheduler.tick(context) == ()
    edited = replace(_config(at="09:30"), weekdays=(0, 1))
    store.save(edited, clock[0], schedule_id=schedule_id, expected_revision=1)
    assert next_due(edited, clock[0]) == datetime(2026, 12, 7, 0, 30, tzinfo=UTC)
    clock[0] = datetime(2026, 12, 8, 9, 1, tzinfo=JST)
    assert scheduler.tick(context) == ()  # Monday missed; Tuesday is in the future.
    clock[0] += timedelta(hours=1)
    assert len(scheduler.tick(context)) == 1
    store.set_enabled(False, context, clock[0])
    assert store.runs()[0]["state"] == "cancelled"


def test_concurrent_occurrence_claim_and_transaction_rollback(schedule_env, monkeypatch):
    store, context = schedule_env
    schedule_id = store.save(_config(), MONDAY)
    store.set_enabled(True, context, MONDAY)
    now = [MONDAY]
    schedulers = [Scheduler(store, clock=lambda: now[0]) for _ in range(2)]
    now[0] += timedelta(minutes=10)
    with ThreadPoolExecutor(2) as executor:
        results = list(executor.map(lambda scheduler: scheduler.tick(context), schedulers))
    assert sorted(map(len, results)) == [0, 1]
    cancel = store._cancel_pending

    def fail(*args, **kwargs):
        cancel(*args, **kwargs)
        raise sqlite3.OperationalError("injected write failure")

    monkeypatch.setattr(store, "_cancel_pending", fail)
    with pytest.raises(sqlite3.OperationalError):
        store.save(_config("Unsaved"), now[0], schedule_id=schedule_id, expected_revision=1)
    assert store.schedules()[0].config.name == "Monday"
    assert store.runs()[0]["state"] == "waiting"


def test_only_previous_session_is_held_and_individual_off_cancels_due(schedule_env):
    store, context = schedule_env
    schedule_id = store.save(_config(), MONDAY)
    old = store.reserve_manual(schedule_id, 1, "old-session", context, MONDAY)
    clock = [MONDAY]
    scheduler = Scheduler(store, clock=lambda: clock[0])
    store.set_enabled(True, context, MONDAY)
    clock[0] += timedelta(minutes=10)
    due, = scheduler.tick(context)
    store.hold_previous_sessions(scheduler.session_id)
    state = {row["run_id"]: row["state"] for row in store.runs()}
    assert state == {old: "held", due: "waiting"}
    store.set_schedule_enabled(schedule_id, False, 1, clock[0])
    state = {row["run_id"]: row["state"] for row in store.runs()}
    assert state == {old: "held", due: "cancelled"}
