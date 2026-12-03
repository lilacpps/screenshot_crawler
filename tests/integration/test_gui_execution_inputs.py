"""GUI checks for lightweight execution requests and the post-save Full prompt."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QMessageBox

from screenshot_crawler.gui.main_window import MainWindow
from screenshot_crawler.management.execution import ExecutionPlanService, JobExecutionRequest
from screenshot_crawler.management.inventory import InventoryService
from screenshot_crawler.management.job_controller import JobController
from screenshot_crawler.management.job_dispatch import JobDispatcher
from screenshot_crawler.management.jobs import JobStore
from screenshot_crawler.management.schedule_store import ScheduleStore
from screenshot_crawler.management.scheduler import Scheduler
from screenshot_crawler.watchlist.service import WatchlistService

sys.path.insert(0, str(Path(__file__).parents[2]))
from tools.gui_sample import create_sample


@pytest.fixture(autouse=True)
def _isolate_default_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize("outcome", ["stopped", "failed", "orphaned", "broken_monitor"])
def test_emergency_stop_terminates_active_job_and_pauses_dispatch(
    tmp_path, qt_app, monkeypatch, outcome
):
    from types import SimpleNamespace

    window = _window(tmp_path, qt_app)
    store = JobStore(tmp_path / "management.sqlite")
    controller = JobController(store)
    request = JobExecutionRequest(
        action="batch", selected_keys=frozenset({"sample-0000"}),
        sites=("mangaone",), keys_by_site=(("mangaone", ("sample-0000",)),),
    )
    active = controller.queue(request)
    queued = controller.queue(request)
    store.set_state(active, "running")
    killed = []

    class Process:
        pid = 123456789
        returncode = None

        def poll(self):
            return self.returncode

        def kill(self):
            killed.append(active)
            if outcome == "failed":
                raise RuntimeError("synthetic stop failure")
            self.returncode = -9

        def wait(self, timeout=None):
            return self.returncode

    controller.process = Process()
    controller.active_job_id = active
    window._job_controller = controller
    window._job_store = store
    window._dispatcher = JobDispatcher(controller, Scheduler(ScheduleStore(store)))
    window._session_job_ids = [active, queued]
    window._pending_rerun = (queued, frozenset({"sample-0000"}), "batch")
    work_states, key_states = [], []
    window._work_editor = SimpleNamespace(set_active_job=work_states.append)
    window._watchlist_editor = SimpleNamespace(set_active_job=key_states.append)
    window.execution_monitor.set_store(store)
    if outcome == "broken_monitor":
        def fail_refresh():
            raise RuntimeError("synthetic monitor failure")

        monkeypatch.setattr(window.execution_monitor, "refresh_jobs", fail_refresh)
    monkeypatch.setattr(
        QMessageBox, "warning",
        lambda *a, **k: pytest.fail("emergency stop must not ask for confirmation"),
    )
    if outcome == "orphaned":
        monkeypatch.setattr(
            "screenshot_crawler.management.job_controller._verified_worker_pid",
            lambda *a, **k: 123456789,
        )
        monkeypatch.setattr(
            "screenshot_crawler.management.job_controller._terminate_pid",
            lambda *a, **k: False,
        )
    try:
        window._poll_jobs()
        assert window.emergency_stop_button.isEnabled()
        window.emergency_stop_button.click()
        assert killed == [active]
        assert window._session_job_ids == [active, queued]
        assert "emergency stop" in window._dispatcher.store.settings()["paused_reason"]
        assert window._pending_rerun is None
        assert store.get_job(queued)["state"] == "queued"
        assert "未確認" in window.error_label.text() or "確認できません" in window.error_label.text()
        if outcome == "failed":
            assert controller.active_job_id == active
            assert window.emergency_stop_button.isEnabled()
            assert work_states[-1] and key_states[-1]
            assert "失敗" in window.error_label.text()
        else:
            assert store.get_job(active)["state"] == "interrupted"
            assert json.loads(store.get_job(active)["summary_json"])["resource_consumed"] is None
            assert controller.active_job_id is None
            assert not window.emergency_stop_button.isEnabled()
            assert not work_states[-1] and not key_states[-1]
            if outcome == "orphaned":
                window._on_checked_changed(window.model.selected_keys)
                assert not window.batch_run_button.isEnabled()
                with pytest.raises(RuntimeError, match="unverified worker"):
                    controller.start_job(queued)
    finally:
        window._work_editor = None
        window._watchlist_editor = None
        window._job_controller = None
        controller.close()
        window.close()


def test_emergency_stop_is_disabled_without_an_active_worker(tmp_path, qt_app):
    window = _window(tmp_path, qt_app)
    try:
        assert not window.emergency_stop_button.isEnabled()
        window._emergency_stop()
        assert window._job_controller is None
        assert not window.emergency_stop_button.isEnabled()
    finally:
        window.close()


@pytest.fixture
def qt_app():
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    yield app
    app.processEvents()


def _window(tmp_path, qt_app):
    db, watchlist = create_sample(tmp_path / "inputs")
    runtime = tmp_path / "inputs" / "sample-runtime.yaml"
    snapshot = InventoryService().load(db, watchlist, runtime_path=runtime)
    window = MainWindow(db, watchlist, runtime, auto_load=False)
    window.set_snapshot(snapshot)
    window.model.set_checked_keys({"sample-0000", "sample-0001"})
    return window


@pytest.mark.parametrize("action", ["discover", "batch", "grant_only"])
def test_normal_actions_queue_without_preview_or_confirmation(
    tmp_path, qt_app, monkeypatch, action
):
    window = _window(tmp_path, qt_app)
    captured = []
    monkeypatch.setattr(window, "_start_execution", captured.append)
    monkeypatch.setattr(
        "screenshot_crawler.management.execution.ExecutionPlanService.preview",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("preview called")),
    )
    monkeypatch.setattr(
        "screenshot_crawler.management.execution.ExecutionPlanService.preview_batch",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("preview_batch called")),
    )
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("confirmation called")),
    )
    window._show_execution_preview(action)
    assert len(captured) == 1
    request = captured[0]
    assert request.action == action
    assert request.fingerprint_kind == "inputs-v1"
    assert request.plan_fingerprint.startswith("inputs-v1:")
    assert request.sites == ("magapoke", "mangaone")
    window.close()


def test_gui_piccoma_batch_uses_v2_consent_without_checkbox_or_extra_prompt(
    tmp_path, qt_app, monkeypatch
):
    window = _window(tmp_path, qt_app)
    original = window.model.snapshot
    assert original is not None
    WatchlistService(original.watchlist_path).add(
        key="piccoma-example",
        work_key="piccoma-example",
        site="piccoma",
        url="https://piccoma.com/web/product/23222/episodes",
        label="Piccoma example",
    )
    snapshot = InventoryService().load(
        original.catalog_path,
        original.watchlist_path,
        runtime_path=window.runtime_path,
    )
    window.set_snapshot(snapshot)
    window.model.set_checked_keys({"piccoma-example"})
    assert not hasattr(window, "piccoma_auto_tickets_checkbox")
    captured = []
    monkeypatch.setattr(window, "_start_execution", captured.append)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: pytest.fail("normal Batch has no extra ticket prompt"),
    )
    window._show_execution_preview("batch")

    assert len(captured) == 1
    assert captured[0].action == "batch"
    assert captured[0].sites == ("piccoma",)
    assert captured[0].allow_quota_access is True
    assert captured[0].fingerprint_kind == "inputs-v2"
    assert captured[0].plan_fingerprint.startswith("inputs-v2:")
    assert captured[0].plan_fingerprint == ExecutionPlanService().input_fingerprint_v2(
        captured[0]
    )
    window.close()


def test_gui_mixed_batch_signs_piccoma_consent_for_piccoma_only(
    tmp_path, qt_app, monkeypatch
):
    window = _window(tmp_path, qt_app)
    original = window.model.snapshot
    assert original is not None
    WatchlistService(original.watchlist_path).add(
        key="piccoma-example",
        work_key="piccoma-example",
        site="piccoma",
        url="https://piccoma.com/web/product/23222/episodes",
        label="Piccoma example",
    )
    snapshot = InventoryService().load(
        original.catalog_path,
        original.watchlist_path,
        runtime_path=window.runtime_path,
    )
    window.set_snapshot(snapshot)
    window.model.set_checked_keys({"piccoma-example", "sample-0000"})
    captured = []
    monkeypatch.setattr(window, "_start_execution", captured.append)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: pytest.fail("normal Batch has no extra ticket prompt"),
    )
    window._show_execution_preview("batch")
    assert len(captured) == 1
    assert captured[0].sites == ("mangaone", "piccoma")
    assert captured[0].allow_quota_access is True
    assert captured[0].fingerprint_kind == "inputs-v2"
    assert captured[0].plan_fingerprint == ExecutionPlanService().input_fingerprint_v2(
        captured[0]
    )
    window.close()


@pytest.mark.parametrize(
    ("resource", "consent_required"),
    [("all", True), ("work_ticket", False), ("binge_ticket", True)],
)
@pytest.mark.parametrize("setting", ["common", "site"])
def test_gui_piccoma_grant_resources_queue_matching_signed_consent(
    tmp_path, qt_app, monkeypatch, resource, consent_required, setting
):
    window = _window(tmp_path, qt_app)
    original = window.model.snapshot
    assert original is not None
    WatchlistService(original.watchlist_path).add(
        key="piccoma-example",
        work_key="piccoma-example",
        site="piccoma",
        url="https://piccoma.com/web/product/23222/episodes",
        label="Piccoma example",
    )
    snapshot = InventoryService().load(
        original.catalog_path,
        original.watchlist_path,
        runtime_path=window.runtime_path,
    )
    window.set_snapshot(snapshot)
    window.model.set_checked_keys({"piccoma-example"})
    assert window.site_resource_scroll.isHidden()
    assert not window.site_resource_toggle.isChecked()
    if setting == "site":
        window.site_resource_toggle.click()
        assert not window.site_resource_scroll.isHidden()
    combo = (
        window.grant_resource_combo if setting == "common"
        else window._site_grant_resource_combos["piccoma"]
    )
    index = combo.findData(resource)
    assert index >= 0
    combo.setCurrentIndex(index)
    if setting == "site":
        window.site_resource_toggle.click()
        assert window.site_resource_scroll.isHidden()
        assert "1件指定" in window.site_resource_toggle.text()
    window.set_snapshot(snapshot)
    assert window.site_resource_scroll.isHidden()
    refreshed = (
        window.grant_resource_combo if setting == "common"
        else window._site_grant_resource_combos["piccoma"]
    )
    assert refreshed.currentData() == resource

    captured = []
    monkeypatch.setattr(window, "_start_execution", captured.append)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: pytest.fail("grant-only does not add a Piccoma prompt"),
    )
    window._show_execution_preview("grant_only")

    assert len(captured) == 1
    request = captured[0]
    assert request.action == "grant_only"
    assert request.resources_by_site == (("piccoma", resource),)
    assert request.allow_quota_access is consent_required
    expected_kind = "inputs-v2" if consent_required else "inputs-v1"
    assert request.fingerprint_kind == expected_kind
    service = ExecutionPlanService()
    fingerprint = (
        service.input_fingerprint_v2(request)
        if consent_required
        else service.input_fingerprint(request)
    )
    assert request.plan_fingerprint == fingerprint
    window.close()


def test_common_grant_resource_inherits_with_site_overrides_and_rejects_unsupported(
    tmp_path, qt_app, monkeypatch
):
    from dataclasses import replace

    window = _window(tmp_path, qt_app)
    original = window.model.snapshot
    WatchlistService(original.watchlist_path).add(
        key="piccoma-example", work_key="piccoma-example", site="piccoma",
        url="https://piccoma.com/web/product/23222/episodes", label="Piccoma example",
    )
    snapshot = InventoryService().load(
        original.catalog_path, original.watchlist_path, runtime_path=window.runtime_path,
    )
    window.set_snapshot(snapshot)
    window.model.set_checked_keys({"sample-0001", "piccoma-example"})
    assert set(window._site_grant_resource_combos) == {"magapoke", "piccoma"}
    common = window.grant_resource_combo
    assert {common.itemData(i) for i in range(common.count())} == {"all", "work_ticket"}
    common.setCurrentIndex(common.findData("work_ticket"))
    captured = []
    monkeypatch.setattr(window, "_start_execution", captured.append)
    window.execution_limit_spin.setValue(3)
    window._show_execution_preview("grant_only")
    assert captured[-1].resources_by_site == (
        ("magapoke", "work_ticket"), ("piccoma", "work_ticket"),
    )
    assert captured[-1].limit == 3
    assert captured[-1].allow_quota_access is False

    window.site_resource_toggle.click()
    override = window._site_grant_resource_combos["magapoke"]
    override.setCurrentIndex(override.findData("premium_ticket"))
    window.site_resource_toggle.click()
    window.set_snapshot(snapshot)
    window._show_execution_preview("grant_only")
    assert captured[-1].resources_by_site == (
        ("magapoke", "premium_ticket"), ("piccoma", "work_ticket"),
    )
    assert "1件指定" in window.site_resource_toggle.text()
    common.setCurrentIndex(common.findData("all"))
    window._show_execution_preview("grant_only")
    assert captured[-1].resources_by_site == (
        ("magapoke", "premium_ticket"), ("piccoma", "all"),
    )
    assert captured[-1].allow_quota_access is True

    # Reload must preserve removed overrides as unsupported, even while collapsed.
    resources = dict(snapshot.resources)
    resources["magapoke"] = replace(resources["magapoke"], grant_resources=("work_ticket",))
    window.set_snapshot(replace(snapshot, resources=resources))
    assert window.site_resource_scroll.isHidden()
    assert window._site_grant_resource_combos["magapoke"].currentText() == (
        "premium_ticket (unsupported)"
    )
    count = len(captured)
    window._show_execution_preview("grant_only")
    assert len(captured) == count
    assert "no longer supported" in window.error_label.text()
    override = window._site_grant_resource_combos["magapoke"]
    override.setCurrentIndex(override.findData(None))
    window._show_execution_preview("grant_only")
    assert len(captured) == count + 1
    assert captured[-1].resources_by_site == (("magapoke", "all"), ("piccoma", "all"))

    # An unsupported inherited value also blocks; it cannot silently become all.
    common.setCurrentIndex(common.findData("work_ticket"))
    resources["piccoma"] = replace(resources["piccoma"], grant_resources=("binge_ticket",))
    window.set_snapshot(replace(snapshot, resources=resources))
    assert common.currentText() == "work_ticket (unsupported)"
    window._show_execution_preview("grant_only")
    assert len(captured) == count + 1
    assert "not supported" in window.error_label.text()
    window._show_execution_preview("batch")
    assert captured[-1].action == "batch"
    assert captured[-1].resources_by_site == ()
    assert captured[-1].limit == 3
    window.close()


def test_watchlist_full_asks_once_and_yes_queues_inputs_request(
    tmp_path, qt_app, monkeypatch
):
    window = _window(tmp_path, qt_app)
    captured = []
    questions = []
    monkeypatch.setattr(window, "_start_execution", captured.append)

    def ask(*args, **kwargs):
        questions.append((args, kwargs))
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", ask)
    window._show_execution_preview(
        "discover",
        force_full=True,
        after_watchlist_save=True,
    )
    assert len(questions) == 1
    assert len(captured) == 1
    assert captured[0].mode == "full"
    assert captured[0].fingerprint_kind == "inputs-v1"
    assert "Catalog" in questions[0][0][2]
    window.close()


def test_watchlist_full_no_does_not_queue(tmp_path, qt_app, monkeypatch):
    window = _window(tmp_path, qt_app)
    captured = []
    monkeypatch.setattr(window, "_start_execution", captured.append)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.No,
    )
    window._show_execution_preview("discover", force_full=True, after_watchlist_save=True)
    assert captured == []
    window.close()


def test_gui_rejects_mixed_incremental_before_queue_and_keeps_full_flow(
    tmp_path, qt_app, monkeypatch
):
    window = _window(tmp_path, qt_app)
    original = window.model.snapshot
    assert original is not None
    WatchlistService(original.watchlist_path).add(
        key="example_ebookjapan",
        work_key="example",
        site="ebookjapan",
        url="https://ebookjapan.yahoo.co.jp/books/all/134336/",
        label="Example series",
    )
    WatchlistService(original.watchlist_path).add(
        key="disabled_ebookjapan",
        work_key="disabled-example",
        site="ebookjapan",
        url="https://ebookjapan.yahoo.co.jp/books/all/115888/",
        label="Disabled example",
        enabled=False,
    )
    WatchlistService(original.watchlist_path).add(
        key="mangaone_example",
        work_key="mangaone-example",
        site="mangaone",
        url="https://manga-one.com/manga/1/chapter/2",
        label="Manga example",
    )
    snapshot = InventoryService().load(
        original.catalog_path,
        original.watchlist_path,
        runtime_path=window.runtime_path,
    )
    window.set_snapshot(snapshot)
    ebook_key = next(key for key in snapshot.keys if key.site == "ebookjapan")
    disabled_ebook_key = next(
        key for key in snapshot.keys
        if key.target is not None and key.target.key == "disabled_ebookjapan"
    )
    supported_key = next(
        key for key in snapshot.keys if key.site == "mangaone" and key.target is not None
    )
    window.model.set_checked_keys({ebook_key.identity, supported_key.identity})
    incremental = window.discover_mode_combo.findData("incremental")
    assert incremental >= 0
    window.discover_mode_combo.setCurrentIndex(incremental)
    queued = []
    monkeypatch.setattr(window, "_start_execution", queued.append)

    window._show_execution_preview("discover")

    assert queued == []
    assert "incremental discovery" in window.error_label.text()
    window.model.set_checked_keys({disabled_ebook_key.identity, supported_key.identity})
    window._show_execution_preview("discover")
    assert len(queued) == 1 and queued[0].mode == "incremental"
    assert set(queued[0].selected_keys) == {
        disabled_ebook_key.identity,
        supported_key.identity,
    }
    window.model.set_checked_keys({ebook_key.identity, supported_key.identity})
    window._show_execution_preview("discover", force_full=True)
    assert len(queued) == 2 and queued[1].mode == "full"
    assert set(queued[1].selected_keys) == {ebook_key.identity, supported_key.identity}
    window.close()


def test_legacy_editor_full_uses_the_same_single_confirmation_path(
    tmp_path, qt_app, monkeypatch
):
    window = _window(tmp_path, qt_app)
    calls = []
    monkeypatch.setattr(
        window,
        "_show_execution_preview",
        lambda action, **kwargs: calls.append((action, kwargs)),
    )
    window._pending_editor_full = "sample-0000"
    window._load_succeeded(window.model.snapshot)
    assert calls == [
        (
            "discover",
            {
                "selected_keys": {"sample-0000"},
                "force_full": True,
                "after_watchlist_save": True,
            },
        )
    ]
    window.close()
