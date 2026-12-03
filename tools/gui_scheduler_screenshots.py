"""Capture the scheduler GUI with an isolated Catalog and entirely synthetic jobs."""

from __future__ import annotations

import argparse
import os
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from gui_sample import create_sample
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from screenshot_crawler.gui.main_window import MainWindow
from screenshot_crawler.gui.schedule_dialog import ScheduleDialog
from screenshot_crawler.management.inventory import InventoryService
from screenshot_crawler.management.jobs import JobEvent
from screenshot_crawler.management.schedule_store import ScheduleConfig, utc_stamp
from screenshot_crawler.management.scheduler import JST


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample-output", required=True, type=Path)
    parser.add_argument("--screenshots", type=Path, default=Path("docs/gui-screenshots"))
    parser.add_argument("--font", type=Path)
    args = parser.parse_args()
    root = args.sample_output.resolve()
    screenshots = args.screenshots.resolve()
    screenshots.mkdir(parents=True, exist_ok=True)
    catalog, watchlist = create_sample(root)
    runtime = root / "sample-runtime.yaml"
    os.chdir(root)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    font_path = args.font or Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "meiryo.ttc"
    if font_path.is_file():
        families = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(font_path)))
        if families:
            app.setFont(QFont(families[0], 10))
    app.setQuitOnLastWindowClosed(False)
    window = MainWindow(catalog, watchlist, runtime, auto_load=False,
                        management_path=root / "management.sqlite")
    window.set_snapshot(InventoryService().load(catalog, watchlist, runtime_path=runtime))
    window._open_schedules()
    window._job_poll_timer.stop()
    window._schedule_timer.stop()
    page = window._schedules_page
    dispatcher = window._dispatcher
    store = dispatcher.store
    scheduler = dispatcher.scheduler
    context = window._execution_context()
    clock = [datetime(2026, 12, 7, 6, 50, tzinfo=JST)]
    scheduler.clock = lambda: clock[0]
    scheduler.reset_cursor()
    store.bind(context, clock[0])
    store.set_enabled(True, context, clock[0])
    nightly = ScheduleConfig(
        "平日の新着を確認", "07:00", (0, 1, 2, 3, 4), "discover_incremental",
        enabled=True, sites=("mangaone", "magapoke"),
    )
    batch = ScheduleConfig(
        "朝の取得", "07:20", tuple(range(7)), "batch_run", enabled=True,
        sites=("mangaone", "magapoke"), limit=3, allow_resource_consumption=True,
    )
    manual = ScheduleConfig("週末の全件確認", "09:30", (5, 6), "discover_full", all_sites=True)
    for config in nightly, batch, manual:
        store.save(config, clock[0])

    def save(widget, name: str) -> None:
        app.processEvents()
        filename = screenshots / f"gui-scheduler-{name}.png"
        if not widget.grab().save(str(filename)):
            raise RuntimeError(f"could not save {filename}")
        print(filename)

    page.refresh()
    save(page, "list")
    editor = ScheduleDialog(Counter(key.site for key in window.model.snapshot.keys if key.target), batch, page)
    editor.show()
    save(editor, "editor")
    editor.close()

    clock[0] += timedelta(minutes=35)
    scheduler.tick(context)
    first = dispatcher.next_entry(context, [])
    prepared = dispatcher.prepare(first, context)
    controller = dispatcher.controller
    job_id = controller.queue(prepared.request, reservation=(first.run["run_id"], scheduler.session_id))
    controller.store.set_state(job_id, "running")
    controller.active_job_id = job_id
    controller.store.append_event(JobEvent(job_id, "job_started", phase="planning").as_dict(
        sequence=1, observed_at=utc_stamp(clock[0]),
    ))
    dispatcher.wait_reason = "先行 Job が実行中"
    page.refresh()
    save(page, "waiting")

    controller.store.mark_interrupted(job_id, reason="合成例: Worker が途中で終了")
    with store.transaction() as connection:
        connection.execute("UPDATE jobs SET ended_at=? WHERE job_id=?",
                           (utc_stamp(clock[0] + timedelta(minutes=2)), job_id))
    controller.active_job_id = None
    dispatcher.observe(job_id, "interrupted")
    dispatcher.wait_reason = "明示的な再開を待機"
    page.refresh()
    save(page, "paused")

    page.tabs.setCurrentIndex(1)
    page.history_table.selectRow(1)
    save(page, "history")
    window.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
