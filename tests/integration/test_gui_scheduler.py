"""Scheduler GUI/dispatcher flow with an injected clock and synthetic worker."""

from __future__ import annotations

import time
from collections import Counter
from datetime import datetime, timedelta

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from screenshot_crawler.gui.main_window import MainWindow
from screenshot_crawler.gui.schedule_dialog import ScheduleDialog
from screenshot_crawler.management.inventory import InventoryService
from screenshot_crawler.management.job_controller import JobController
from screenshot_crawler.management.schedule_store import ScheduleConfig
from screenshot_crawler.management.scheduler import JST, Scheduler
from tools.gui_sample import create_sample


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication([])


def _until(application, predicate, window=None):
    end = time.monotonic() + 5
    while time.monotonic() < end:
        application.processEvents()
        if predicate():
            return
        if window is not None:
            window._poll_jobs()
        time.sleep(0.01)
    assert predicate()


@pytest.fixture
def gui(tmp_path, application, monkeypatch):
    monkeypatch.chdir(tmp_path)
    catalog, watchlist = create_sample(tmp_path / "inputs")
    runtime = catalog.parent / "sample-runtime.yaml"
    management = tmp_path / "management.sqlite"
    clock = [datetime(2026, 12, 7, 8, 55, tzinfo=JST)]
    monkeypatch.setattr("screenshot_crawler.gui.main_window.Scheduler", lambda store: Scheduler(
        store, clock=lambda: clock[0],
    ))
    started = []
    results = []

    def start(controller, job_id):
        assert controller.active_job_id is None
        controller.store.set_state(job_id, "running")
        controller.active_job_id = job_id
        started.append(job_id)
        return job_id

    def poll(controller):
        if results and controller.active_job_id:
            state = results.pop(0)
            controller.store.set_state(controller.active_job_id, state)
            controller.active_job_id = None
            return state
        return None

    monkeypatch.setattr(JobController, "start_job", start)
    monkeypatch.setattr(JobController, "poll", poll)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    window = MainWindow(catalog, watchlist, runtime, management_path=management, auto_load=False)
    window.set_snapshot(InventoryService().load(catalog, watchlist, runtime_path=runtime))
    window.show()
    window.schedules_button.click()
    page = window._schedules_page
    assert page.isVisible()
    page.bind_button.click()
    try:
        yield window, page, clock, started, results
    finally:
        if not window._closed:
            if window._job_controller.active_job_id:
                results.append("succeeded")
                window._poll_jobs()
            window.close()


def _preset(name, *, enabled=True, at="09:00"):
    return ScheduleConfig(name, at, (0,), "discover_full", sites=("mangaone",), enabled=enabled,
                          allow_full_discovery=True)


def test_editor_validation_and_daily_shortcut(application):
    dialog = ScheduleDialog(Counter({"mangaone": 2}))
    dialog.name_edit.setText("Synthetic")
    dialog.time_edit.setText("24:00")
    dialog._site_controls["mangaone"][0].setChecked(True)
    dialog._save()
    assert dialog.config is None
    assert "HH:mm" in dialog.error.text()
    dialog.time_edit.setText("06:30")
    dialog.action.setCurrentIndex(dialog.action.findData("grant_only"))
    dialog.all_sites.setChecked(True)
    dialog.default_resource.setCurrentIndex(dialog.default_resource.findData("all"))
    for day in dialog.weekdays:
        day.setChecked(False)
    dialog._save()
    assert dialog.config is None and "weekday" in dialog.error.text()
    dialog._select_daily()
    dialog._save()
    assert dialog.config is None and "approval" in dialog.error.text()
    dialog.approval.setChecked(True)
    dialog.limit.setText("3")
    dialog._save()
    assert dialog.config.weekdays == tuple(range(7))
    assert dialog.config.all_sites and dialog.config.limit == 3
    dialog.close()


def test_full_schedule_requires_approval_and_scope_change_clears_it(application):
    dialog = ScheduleDialog(Counter({"mangaone": 2, "bookwalker": 1}))
    dialog.name_edit.setText("Full")
    dialog.action.setCurrentIndex(dialog.action.findData("discover_full"))
    dialog._site_controls["mangaone"][0].setChecked(True)
    dialog._save()
    assert dialog.config is None and "approval" in dialog.error.text()
    dialog.full_approval.setChecked(True)
    dialog._site_controls["bookwalker"][0].setChecked(True)
    assert not dialog.full_approval.isChecked()
    dialog.full_approval.setChecked(True)
    dialog._save()
    assert dialog.config.allow_full_discovery
    assert dialog.config.sites == ("bookwalker", "mangaone")
    dialog.close()


def test_schedule_toolbar_crud_reorder_enable_and_restart(gui, application):
    window, page, clock, started, results = gui

    def fill():
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, ScheduleDialog):
            dialog.name_edit.setText("Morning")
            dialog._site_controls["mangaone"][0].setChecked(True)
            dialog.enabled.setChecked(True)
            dialog._save()

    QTimer.singleShot(0, fill)
    page.new_button.click()
    first, = page.store.schedules()
    page.duplicate_button.click()
    copied = page.store.schedules()[-1]
    assert copied.schedule_id != first.schedule_id and not copied.config.enabled
    page.table.selectRow(1)
    page.up_button.click()
    assert page.store.schedules()[0].schedule_id == copied.schedule_id
    page.table.selectRow(1)

    def edit():
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, ScheduleDialog):
            dialog.name_edit.setText("Morning revised")
            dialog.time_edit.setText("10:00")
            dialog._save()

    QTimer.singleShot(0, edit)
    page.table.cellDoubleClicked.emit(1, 1)
    assert page.store.schedules()[1].schedule_id == first.schedule_id
    assert page.store.schedules()[1].config.time == "10:00"
    page.table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
    assert not page.store.schedules()[1].config.enabled
    page.table.item(1, 0).setCheckState(Qt.CheckState.Checked)
    page.enabled.click()
    assert "10:00 JST" in page.status.text()
    page.table.selectRow(0)
    page.delete_button.click()
    assert len(page.store.schedules()) == 1
    assert len(page.store.schedules(include_deleted=True)) == 2
    page.close()
    assert window._schedule_timer.isActive()
    window.close()
    assert not window._schedule_timer.isActive()
    clock[0] += timedelta(hours=2)
    reopened = MainWindow(
        window.catalog_path, window.watchlist_path, window.runtime_path,
        management_path=window.management_path,
    )
    reopened.show()
    try:
        _until(application, lambda: reopened._dispatcher is not None and reopened.model.snapshot is not None)
        reopened._schedule_tick()
        assert reopened._dispatcher.store.settings()["enabled"]
        assert reopened._dispatcher.store.runs() == ()
        assert not started and not results
    finally:
        reopened.close()


def test_manual_off_duplicate_confirm_cancel_and_open_history(gui, application, monkeypatch):
    window, page, clock, started, results = gui
    preset_id = page.store.save(_preset("Run on demand", enabled=False), clock[0])
    page.refresh()
    selection = window.model.selected_keys
    questions = []

    def question(parent, title, message, *args):
        questions.append(message)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", question)
    page.now_button.click()
    _until(application, lambda: len(started) == 1, window)
    page.now_button.click()
    assert "別の手動予約" in questions[-1]
    assert window.model.selected_keys == selection
    assert not page.store.settings()["enabled"]
    assert len(page.store.pending()) == 1
    page.history_button.click()
    page.history_table.selectRow(0)
    page.cancel_button.click()
    assert page.store.runs()[0]["state"] == "cancelled"
    page.history_table.selectRow(1)
    assert preset_id in page.history_details.toPlainText()
    page.job_button.click()
    assert "プリセット手動" in window._jobs_page.details.toPlainText()
    window._jobs_page.close()
    results.append("failed")
    window._poll_jobs()
    assert window._job_store.get_job(started[0])["state"] == "failed"
    assert not page.resume_button.isEnabled()

    _until(application, lambda: window._execution_context() is not None)
    next_preset = page.store.save(_preset("Next scheduled run"), clock[0])
    page.refresh()
    page.enabled.click()
    assert page.store.settings()["enabled"]
    clock[0] += timedelta(minutes=5)
    window._schedule_tick()
    _until(application, lambda: len(started) == 2, window)
    next_run = page.store.run_for_job(started[1])
    assert next_run["schedule_id"] == next_preset
    assert next_run["trigger_type"] == "scheduled"


def test_maintenance_blocks_due_jobs_then_fifo_and_off_cancels_waiting(gui, application):
    window, page, clock, started, results = gui
    first = page.store.save(_preset("First"), clock[0])
    second = page.store.save(_preset("Second"), clock[0])
    page.refresh()
    page.enabled.click()
    maintenance = QDialog(window)
    captured = []

    def tick_during_modal():
        clock[0] += timedelta(minutes=5)
        window._schedule_tick()
        window._poll_jobs()
        captured.extend(row["schedule_id"] for row in page.store.pending())
        maintenance.accept()

    QTimer.singleShot(0, tick_during_modal)
    maintenance.exec()
    assert captured == [first, second]
    assert not started
    _until(application, lambda: len(started) == 1, window)
    assert page.store.run_for_job(started[0])["schedule_id"] == first
    page.enabled.click()
    assert not page.store.settings()["enabled"]
    assert window._job_controller.active_job_id == started[0]
    assert any(row["state"] == "cancelled" and row["schedule_id"] == second for row in page.store.runs())
    results.append("succeeded")
    window._poll_jobs()
    assert len(started) == 1


@pytest.mark.parametrize("from_history", [False, True])
def test_safe_stop_requests_only_active_job_and_keeps_due_schedule(gui, application, monkeypatch, from_history):
    window, page, clock, started, results = gui
    manual = page.store.save(_preset("Manual", enabled=False), clock[0])
    scheduled = page.store.save(_preset("Scheduled"), clock[0])
    page.refresh()
    page.enabled.click()
    window._dispatch_preset_now(page.dispatcher.reserve_manual(manual, 1, window._execution_context()))
    _until(application, lambda: len(started) == 1, window)
    active = started[0]
    controller = window._job_controller
    monkeypatch.setattr(controller, "force_stop", lambda: pytest.fail("safe stop killed the worker"))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: pytest.fail("unexpected confirmation"))

    if from_history:
        window._jobs_page.show_job(active)
        button = window._jobs_page.stop_button
    else:
        button = window.safe_stop_button
    assert button.text() == "安全停止"
    assert button.isEnabled()
    button.click()
    assert (controller.store.job_dir(active) / "cancel.request").is_file()
    assert controller.active_job_id == active
    assert page.store.settings()["paused_reason"] is None

    clock[0] += timedelta(minutes=5)
    window._schedule_tick()
    waiting, = page.store.pending()
    assert waiting["schedule_id"] == scheduled and waiting["state"] == "waiting"
    assert started == [active]

    results.append("cancelled")
    window._poll_jobs()
    _until(application, lambda: window._execution_context() is not None)
    window._schedule_tick()
    _until(application, lambda: len(started) == 2, window)
    assert controller.store.get_job(active)["state"] == "cancelled"
    assert page.store.run_for_job(started[1])["run_id"] == waiting["run_id"]
    assert not controller.store.cancel_requested(started[1])
    assert page.store.settings()["paused_reason"] is None


def test_stale_inventory_does_not_drop_todays_due_slot(gui, application):
    window, page, clock, started, _ = gui
    page.store.save(_preset("Catch today's slot"), clock[0])
    page.refresh()
    page.enabled.click()
    window._inventory_stale = True
    clock[0] += timedelta(minutes=5)
    window._schedule_tick()
    assert not page.store.runs()
    assert not started
    window._inventory_stale = False
    window._schedule_tick()
    _until(application, lambda: len(started) == 1, window)
    assert page.store.runs()[0]["scheduled_at"].startswith("2026-12-07T00:00")


def test_failed_toggle_restores_view_and_cancelled_close_keeps_polling(gui, application, monkeypatch):
    window, page, clock, started, _ = gui
    page.store.save(_preset("Manual"), clock[0])
    page.refresh()

    def fail(*args, **kwargs):
        raise OSError("synthetic disk write failure")

    monkeypatch.setattr(page.store, "set_enabled", fail)
    page.enabled.click()
    assert not page.enabled.isChecked()
    assert not page.store.settings()["enabled"]
    assert "synthetic disk write failure" in page.notice.text()
    page.now_button.click()
    _until(application, lambda: len(started) == 1, window)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.StandardButton.Cancel)
    assert not window.close()
    assert window._schedule_timer.isActive()
    assert window._job_poll_timer.isActive()
