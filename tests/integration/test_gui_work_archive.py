"""Work archive interactions with synthetic Catalog and Watchlist inputs only."""

import sqlite3
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.gui.main_window import MainWindow
from screenshot_crawler.gui.model import ArchiveFilter
from screenshot_crawler.maintenance.work_deletion import WorkDeletionPreviewService, _namespace
from screenshot_crawler.management.inventory import InventoryService
from screenshot_crawler.watchlist.service import WatchlistError, WatchlistService
from tools.gui_sample import create_sample


@pytest.fixture(scope="session")
def qt_app():
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


def wait_for(app, predicate, timeout=10):
    deadline = monotonic() + timeout
    while not predicate() and monotonic() < deadline:
        app.processEvents()
        QTest.qWait(10)
    assert predicate(), "Qt save/reload did not finish"


@pytest.fixture
def window(tmp_path, qt_app):
    db, watchlist = create_sample(tmp_path / "inputs", key_count=8, sources_per_key=8)
    runtime = tmp_path / "inputs" / "sample-runtime.yaml"
    management = tmp_path / "jobs.sqlite"
    with sqlite3.connect(management) as connection:
        connection.execute("CREATE TABLE jobs(job_id TEXT, state TEXT, selected_keys_json TEXT)")
    WorkDeletionPreviewService().bind_management_stores(db, [management])
    view = MainWindow(db, watchlist, runtime, auto_load=False, management_path=management)
    view.set_snapshot(InventoryService().load(db, watchlist, runtime_path=runtime))
    view.show()
    yield view
    view._job_controller = None
    wait_for(qt_app, lambda: not view._discovery_busy() and not view._loading)
    view.close()
    view.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def work_index(view, work_key="sample-work-0000"):
    node = next(node for node in view.model._nodes.values()
                if node.kind == "work" and node.work_key == work_key)
    return view.model.index_for_node(node.node_id)


def test_archive_menu_cross_site_restore_restart_and_no_confirmation(window, qt_app, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: pytest.fail("unexpected confirmation"))
    watch = WatchlistService(window.watchlist_path)
    targets = watch.list_targets()
    catalog_bytes = watch.path.with_name("sample.sqlite").read_bytes()
    window.model.set_checked_keys({"sample-0000", "sample-0001", "sample-0004"})
    menu = window._archive_context_menu(work_index(window))
    assert menu.actions()[0].objectName() == "archive_work_action"
    assert menu.actions()[1].objectName() == "delete_work_action"
    assert menu.actions()[1].isEnabled()
    menu.actions()[0].trigger()
    menu.deleteLater()
    wait_for(qt_app, lambda: not window._discovery_busy() and not window._loading)
    assert watch.read_document().archived_work_keys == ("sample-work-0000",)
    assert watch.list_targets() == targets
    assert watch.path.with_name("sample.sqlite").read_bytes() == catalog_bytes
    assert window.model.selected_keys == {"sample-0004"}
    assert not work_index(window).isValid()
    for number in range(4):
        node = window.model.node_by_key_identity(f"sample-{number:04d}")
        assert not window.model.index_for_node(node.node_id).isValid()
    assert "アーカイブしました" in window.statusBar().currentMessage()
    # A fresh window starts in Normal while retaining the saved archive state.
    restarted = MainWindow(window.catalog_path, window.watchlist_path, window.runtime_path, auto_load=False)
    restarted.set_snapshot(InventoryService().load(window.catalog_path, window.watchlist_path,
                                                  runtime_path=window.runtime_path))
    assert restarted.archive_combo.currentData() == ArchiveFilter.NORMAL
    assert not work_index(restarted).isValid()
    restarted.close()
    restarted.deleteLater()
    window.archive_combo.setCurrentIndex(window.archive_combo.findData(ArchiveFilter.ARCHIVED))
    index = work_index(window)
    assert index.isValid() and "アーカイブ済み" in index.data()
    window.model.set_checked_keys({"sample-0000"})
    assert not window.model.selected_keys
    menu = window._archive_context_menu(index)
    assert menu.actions()[0].objectName() == "restore_work_action"
    menu.actions()[0].trigger()
    menu.deleteLater()
    wait_for(qt_app, lambda: not window._discovery_busy() and not window._loading)
    assert not watch.read_document().archived_work_keys
    assert not window.model.selected_keys
    assert not work_index(window).isValid()
    window.archive_combo.setCurrentIndex(0)
    assert work_index(window).isValid()


@pytest.mark.parametrize("target_key", [None, "sample-0000"])
def test_work_delete_context_preview_cancel_isolated_and_apply_reloads(
    window, qt_app, monkeypatch, tmp_path, target_key
):
    monkeypatch.chdir(tmp_path)
    catalog_path = Path(window.catalog_path)
    watchlist_path = Path(window.watchlist_path)
    # The GUI sample intentionally uses a non-existent illustrative ZIP.  Keep
    # this destructive smoke fixture physical-artifact-free so the deletion
    # planner can prove a complete graph without touching any real path.
    with sqlite3.connect(catalog_path) as connection:
        connection.execute("DELETE FROM artifacts")
        connection.execute("DELETE FROM crawl_runs")
    catalog_before = catalog_path.read_bytes()
    watchlist_before = watchlist_path.read_bytes()
    if target_key is None:
        index = work_index(window)
        action_name = "delete_work_action"
    else:
        node = window.model.node_by_key_identity(target_key)
        index = window.model.index_for_node(node.node_id)
        action_name = "delete_key_action"
    menu = window._archive_context_menu(index)
    delete_action = next(action for action in menu.actions() if action.objectName() == action_name)
    assert delete_action.isEnabled()
    delete_action.trigger()
    menu.deleteLater()
    dialog = window._work_deletion_dialog
    assert dialog is not None
    wait_for(qt_app, lambda: dialog.worker is None)
    assert dialog.plan is not None and dialog.plan.ready, dialog.plan.blockers
    assert dialog.plan.target_key == target_key
    if target_key:
        assert "削除するWatchlist key: sample-0000" in dialog.summary.toPlainText()
    assert not dialog.confirm.isChecked()
    assert not dialog.apply_button.isEnabled()
    dialog.close()
    assert catalog_path.read_bytes() == catalog_before
    assert watchlist_path.read_bytes() == watchlist_before
    assert not (tmp_path / "output" / "trash").exists()

    window._open_work_deletion("sample-work-0000", target_key=target_key)
    dialog = window._work_deletion_dialog
    assert dialog is not None
    wait_for(qt_app, lambda: dialog.worker is None)
    assert dialog.plan is not None and dialog.plan.ready, dialog.plan.blockers
    dialog.confirm.setChecked(True)
    assert dialog.apply_button.isEnabled()
    dialog.apply_button.click()
    try:
        wait_for(qt_app, lambda: dialog.worker is None and not window._loading, timeout=60)
    except AssertionError as exc:
        raise AssertionError(
            f"dialog worker={dialog.worker!r} status={dialog.status.text()!r} "
            f"window_loading={window._loading} error={window.error_label.text()!r}"
        ) from exc
    wait_for(qt_app, lambda: not window._discovery_busy() and not window._loading)
    assert window.model.node_by_key_identity("sample-0000") is None
    work = CatalogService(window.catalog_path).find_work("sample-work-0000")
    if target_key is None:
        assert work is None
        assert not any(node.kind == "work" and node.work_key == "sample-work-0000" for node in window.model._nodes.values())
    else:
        assert work is not None
        assert window.model.node_by_key_identity("sample-0001") is not None


def test_work_delete_busy_disables_other_work_actions_and_close_waits(
    window, qt_app, monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    original_preview = WorkDeletionPreviewService.preview

    def delayed_preview(*args, **kwargs):
        sleep(0.25)
        return original_preview(*args, **kwargs)

    monkeypatch.setattr(WorkDeletionPreviewService, "preview", delayed_preview)
    window._open_work_deletion("sample-work-0000")
    dialog = window._work_deletion_dialog
    assert dialog is not None
    assert window._discovery_busy()
    blocked_menu = window._archive_context_menu(work_index(window))
    assert not blocked_menu.actions()[1].isEnabled()
    blocked_menu.deleteLater()
    dialog.close()
    wait_for(qt_app, lambda: dialog.worker is None)
    assert not window._discovery_busy()


def test_archive_restore_is_blocked_by_pending_work_deletion(window, qt_app):
    catalog_path = Path(window.catalog_path)
    watchlist_path = Path(window.watchlist_path)
    namespace_dir = catalog_path.parent / ".work-deletion" / _namespace(catalog_path)
    namespace_dir.mkdir(parents=True, exist_ok=True)
    (namespace_dir / "active.json").write_text('{"phase":"APPLYING"}', encoding="utf-8")
    before = watchlist_path.read_bytes()
    window._set_work_archived("sample-work-0000", True)
    wait_for(qt_app, lambda: window._archive_save_worker is None)
    assert watchlist_path.read_bytes() == before
    (namespace_dir / "active.json").unlink()


@pytest.mark.parametrize("failure", ["cas", "write"])
def test_archive_failure_keeps_visible_rows_and_selection(window, qt_app, monkeypatch, failure):
    watch = WatchlistService(window.watchlist_path)
    if failure == "cas":
        watch.update_target("sample-0000", label="External edit")
    else:
        def reject(*args, **kwargs):
            raise WatchlistError("disk failure")
        monkeypatch.setattr(WatchlistService, "_atomic_write", reject)
    before = watch.path.read_bytes()
    window.model.set_checked_keys({"sample-0000"})
    window._set_work_archived("sample-work-0000", True)
    wait_for(qt_app, lambda: not window._discovery_busy())
    assert watch.path.read_bytes() == before
    assert work_index(window).isValid()
    assert window.model.selected_keys == {"sample-0000"}
    assert "保存できませんでした" in window.error_label.text()


def test_archive_blocks_other_saves_jobs_paths_close_and_active_worker(window, qt_app, monkeypatch):
    controller = SimpleNamespace(active_job_id="active")
    window._job_controller = controller
    menu = window._archive_context_menu(work_index(window))
    assert not menu.actions()[0].isEnabled()
    menu.deleteLater()
    window._set_work_archived("sample-work-0000", True)
    assert window._archive_save_worker is None
    window._job_controller = None
    workers = []
    monkeypatch.setattr(QThreadPool, "start", lambda self, worker: workers.append(worker))
    window._set_work_archived("sample-work-0000", True)
    assert len(workers) == 1
    window._toggle_discovery("sample-0001", False)
    window._set_work_archived("sample-work-0001", True)
    assert len(workers) == 1
    assert not window._invalidate_watchlist_editor_for_path_change()
    assert not window.close()
    window.model.set_checked_keys({"sample-0001"})
    window._show_execution_preview("batch")
    assert not window.batch_run_button.isEnabled()
    assert "保存・再読込" in window.error_label.text()
    # Release the paused worker through the ordinary failure path for fixture cleanup.
    window._archive_save_failed("test cancellation")


def test_saved_archive_survives_inventory_refresh_failure(window, qt_app, monkeypatch):
    def fail_load(*args, **kwargs):
        raise ValueError("reload failed")
    monkeypatch.setattr(InventoryService, "load", fail_load)
    window._set_work_archived("sample-work-0000", True)
    wait_for(qt_app, lambda: not window._discovery_busy() and not window._loading)
    assert "sample-work-0000" in WatchlistService(window.watchlist_path).read_document().archived_work_keys
    assert not work_index(window).isValid()
    assert "保存済み・表示更新失敗" in window.error_label.text()
    assert window._inventory_stale


def test_archive_view_keeps_archived_work_out_of_execution_selection(window, qt_app):
    window.archive_combo.setCurrentIndex(window.archive_combo.findData(ArchiveFilter.ALL))
    window.model.set_checked_keys({"sample-0000", "sample-0001"})
    window._set_work_archived("sample-work-0000", True)
    wait_for(qt_app, lambda: not window._discovery_busy() and not window._loading)
    assert not window.model.selected_keys
    assert "アーカイブ済み" in work_index(window).data()
    window.model.set_checked_keys({"sample-0000"})
    assert not window.model.selected_keys


def test_archive_cannot_commit_while_another_thread_owns_catalog(window, qt_app):
    watchlist = WatchlistService(window.watchlist_path)
    with CatalogService(window.catalog_path).job_lock():
        window._set_work_archived("sample-work-0000", True)
        wait_for(qt_app, lambda: window._archive_save_worker is None)
    assert not watchlist.read_document().archived_work_keys
    assert "Another job" in window.error_label.text()
