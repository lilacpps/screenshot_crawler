"""Nonmodal schedule management and reservation history."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict
from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from screenshot_crawler.management.job_dispatch import JobDispatcher
from screenshot_crawler.management.jobs import sanitize_text
from screenshot_crawler.management.schedule_requests import validate_schedule_choices
from screenshot_crawler.management.schedule_store import ScheduleConfig
from screenshot_crawler.management.scheduler import display_jst, next_due

from .schedule_dialog import ACTION_LABELS, RESOURCE_WARNING, WEEKDAY_LABELS, ScheduleDialog

if TYPE_CHECKING:
    from .main_window import MainWindow


def _result(row) -> str:
    if row is None:
        return "—"
    if row["state"] == "held":
        return "前回セッション / 要確認"
    return row["job_state"] or {
        "waiting": "待機",
        "cancelled": "取消",
        "skipped": "スキップ",
    }.get(row["state"], row["state"])


def _table(labels: tuple[str, ...]) -> QTableWidget:
    table = QTableWidget(0, len(labels))
    table.setHorizontalHeaderLabels(labels)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.verticalHeader().hide()
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _button(text, callback, layout) -> QPushButton:
    button = QPushButton(text)
    button.clicked.connect(callback)
    layout.addWidget(button)
    return button


class SchedulesPage(QWidget):
    runRequested = Signal(str)
    jobRequested = Signal(str)
    HISTORY_PAGE_SIZE = 100

    def __init__(self, dispatcher: JobDispatcher, parent: MainWindow) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("Screenshot Crawler — スケジュール")
        self.resize(1230, 670)
        self.dispatcher = dispatcher
        self.store = dispatcher.store
        self.window = parent
        self._rows = ()
        self._history_rows = ()
        self._row_signature = None
        self._history_signature = None
        self._history_filter = None
        self._history_offset = 0
        self._confirming_run = False
        root = QVBoxLayout(self)
        header = QHBoxLayout()
        self.enabled = QCheckBox("全体 ON")
        self.enabled.toggled.connect(self._set_enabled)
        header.addWidget(self.enabled)
        self.bind_button = _button("実行環境を紐付け", self._bind, header)
        self.resume_button = _button("自動実行を再開", self._resume, header)
        header.addStretch()
        root.addLayout(header)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.environment = QLabel()
        self.environment.setTextFormat(Qt.TextFormat.PlainText)
        self.environment.setWordWrap(True)
        self.environment.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(self.environment)
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setWordWrap(True)
        root.addWidget(self.notice)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        schedules = QWidget()
        schedule_layout = QVBoxLayout(schedules)
        self.tabs.addTab(schedules, "スケジュール")
        self.table = _table(("有効", "名前", "時刻 (JST)", "曜日", "処理", "対象サイト", "次回", "前回", "待機"))
        self.table.itemChanged.connect(self._individual_enabled)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self._edit())
        schedule_layout.addWidget(self.table, 1)
        commands = QHBoxLayout()
        self.new_button = _button("追加", self._new, commands)
        self.edit_button = _button("編集", self._edit, commands)
        self.duplicate_button = _button("複製", self._duplicate, commands)
        self.delete_button = _button("削除", self._delete, commands)
        self.up_button = _button("上へ", lambda: self._move(-1), commands)
        self.down_button = _button("下へ", lambda: self._move(1), commands)
        commands.addStretch()
        self.history_button = _button("履歴を表示", self._show_history, commands)
        self.now_button = _button("今すぐ実行", self._run_now, commands)
        schedule_layout.addLayout(commands)
        self.details = QLabel()
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        schedule_layout.addWidget(self.details)

        history = QWidget()
        history_layout = QVBoxLayout(history)
        self.tabs.addTab(history, "実行履歴")
        history_commands = QHBoxLayout()
        _button("全履歴", self._show_all_history, history_commands)
        self.history_title = QLabel("すべての予約（削除済み設定を含む）")
        self.history_title.setTextFormat(Qt.TextFormat.PlainText)
        history_commands.addWidget(self.history_title, 1)
        self.newer_history_button = _button("新しい履歴", lambda: self._page_history(-1), history_commands)
        self.older_history_button = _button("古い履歴", lambda: self._page_history(1), history_commands)
        self.cancel_button = _button("未開始予約を取消", self._cancel, history_commands)
        self.job_button = _button("関連 Job を開く", self._open_job, history_commands)
        history_layout.addLayout(history_commands)
        self.history_table = _table(("名前", "起動元", "受付", "予定", "状態", "開始", "終了"))
        self.history_table.itemSelectionChanged.connect(self._history_selection)
        self.history_table.cellDoubleClicked.connect(lambda *_: self._open_job())
        history_layout.addWidget(self.history_table, 2)
        self.history_details = QTextEdit()
        self.history_details.setReadOnly(True)
        history_layout.addWidget(self.history_details, 1)
        self.tabs.currentChanged.connect(lambda tab: self._refresh_history() if tab == 1 else None)
        self.refresh()

    def _selected(self):
        row = self.table.currentRow()
        return self._rows[row] if 0 <= row < len(self._rows) else None

    def _selected_run(self):
        row = self.history_table.currentRow()
        return self._history_rows[row] if 0 <= row < len(self._history_rows) else None

    @staticmethod
    def _put(table, row, values) -> None:
        for column, value in enumerate(values):
            table.setItem(row, column, QTableWidgetItem(value))

    def _same_context(self) -> bool:
        context = self.window._execution_context()
        return context is not None and context == self.store.context(self.store.settings())

    def refresh(self) -> None:
        settings = self.store.settings()
        context = self.window._execution_context()
        bound = self.store.context(settings)
        matches = context is not None and context == bound
        now = self.dispatcher.scheduler.clock()
        pending = self.store.pending()
        rows = self.store.schedules()
        latest = self.store.latest_runs()
        current = self.dispatcher.controller.active_job_id
        next_dates = [when for row in rows if (when := next_due(row.config, now))]
        next_text = display_jst(min(next_dates)) if matches and settings["enabled"] and next_dates else "—"
        with QSignalBlocker(self.enabled):
            self.enabled.setChecked(bool(settings["enabled"]))
        self.enabled.setEnabled(bound is not None and (matches or bool(settings["enabled"])))
        self.bind_button.setEnabled(context is not None and not matches and current is None)
        self.bind_button.setText("実行環境を変更" if bound else "実行環境を紐付け")
        pause = self.dispatcher.storage_error or settings["paused_reason"]
        self.resume_button.setEnabled(bool(pause) and current is None)
        health = ("自動実行保留 — " + pause if pause else "全体 OFF" if not settings["enabled"]
                  else "待機 — 実行環境を確認" if not matches else "稼働中")
        wait = self.dispatcher.wait_reason if pending else ""
        active_text = "—"
        if current:
            job = self.dispatcher.controller.store.get_job(current)
            active_text = f"{job['action']} / {job['state']} / {current[:8]}"
        self.status.setText(
            f"{health}　　次回 {next_text}　　未開始 {len(pending)} 件　　実行中 {active_text}"
            + (f"\n待機理由  {wait}" if wait else "")
        )
        self.environment.setText(
            f"Catalog  {bound.catalog_path}    Watchlist  {bound.watchlist_path}"
            if bound else "実行環境を紐付けると登録できます。GUI起動中にJSTで判定します。"
        )
        self.environment.setToolTip("\n".join(
            f"{name}: {value}" for name, value in asdict(bound).items()
        ) if bound else "")
        pending_counts = Counter(run["schedule_id"] for run in pending)
        previous = self._selected()
        row_values = []
        for row in rows:
            config = row.config
            last = latest.get(row.schedule_id)
            occurred = (last["started_at"] or last["scheduled_at"] or last["requested_at"]) if last else None
            row_values.append((
                "", config.name, config.time, "毎日" if len(config.weekdays) == 7 else " ".join(
                    WEEKDAY_LABELS[day] for day in config.weekdays
                ),
                ACTION_LABELS[config.action], "全サイト" if config.all_sites else ", ".join(config.sites),
                display_jst(next_due(config, now)) if settings["enabled"] and matches else "—",
                f"{display_jst(occurred)} / {_result(last)}" if last else "—",
                f"{pending_counts[row.schedule_id]} 件" if pending_counts[row.schedule_id] else "—",
            ))
        signature = (tuple(rows), tuple(row_values), matches)
        if signature != self._row_signature:
            self._row_signature = signature
            self._rows = rows
            with QSignalBlocker(self.table):
                self.table.setRowCount(len(rows))
                for index, (row, values) in enumerate(zip(rows, row_values, strict=True)):
                    self._put(self.table, index, values)
                    item = self.table.item(index, 0)
                    if matches:
                        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    else:
                        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked if row.config.enabled else Qt.CheckState.Unchecked)
                if rows:
                    index = next((i for i, row in enumerate(rows) if previous and row.schedule_id == previous.schedule_id), 0)
                    self.table.selectRow(index)
        self.new_button.setEnabled(matches)
        self._selection_changed()
        if self.tabs.currentIndex() == 1:
            self._refresh_history()

    def _selection_changed(self) -> None:
        choice = self._selected()
        editable = choice is not None and self.new_button.isEnabled()
        for button in (self.edit_button, self.duplicate_button, self.delete_button, self.now_button):
            button.setEnabled(editable)
        self.up_button.setEnabled(editable and self.table.currentRow() > 0)
        self.down_button.setEnabled(editable and self.table.currentRow() + 1 < len(self._rows))
        self.history_button.setEnabled(choice is not None)
        if choice is None:
            self.details.clear()
            return
        config = choice.config
        resources = ", ".join(f"{site}={resource}" for site, resource in config.resources_by_site)
        if config.default_resource:
            resources = f"既定 {config.default_resource}" + (f" / {resources}" if resources else "")
        self.details.setText(
            f"ID {choice.schedule_id}　版 {choice.revision}"
            + (f"　Resource {resources}" if resources else "")
            + (f"　最大 {config.limit} / サイト" if config.limit else "")
        )

    def _refresh_history(self) -> None:
        selected = self._selected_run()
        fetched = self.store.runs(
            schedule_id=self._history_filter, limit=self.HISTORY_PAGE_SIZE + 1, offset=self._history_offset,
        )
        rows = fetched[:self.HISTORY_PAGE_SIZE]
        self.newer_history_button.setEnabled(self._history_offset > 0)
        self.older_history_button.setEnabled(len(fetched) > self.HISTORY_PAGE_SIZE)
        signature = tuple(tuple(row) for row in rows)
        if signature != self._history_signature:
            self._history_signature = signature
            self._history_rows = rows
            with QSignalBlocker(self.history_table):
                self.history_table.setRowCount(len(rows))
                for index, row in enumerate(rows):
                    config = ScheduleConfig.from_json(row["config_json"])
                    self._put(self.history_table, index, (
                        config.name, "定期" if row["trigger_type"] == "scheduled" else "プリセット手動",
                        display_jst(row["requested_at"]), display_jst(row["scheduled_at"]), _result(row),
                        display_jst(row["started_at"]), display_jst(row["ended_at"]),
                    ))
                if rows:
                    index = next((i for i, row in enumerate(rows) if selected and row["run_id"] == selected["run_id"]), 0)
                    self.history_table.selectRow(index)
        self._history_selection()

    def _history_selection(self) -> None:
        row = self._selected_run()
        self.cancel_button.setEnabled(bool(row and (
            row["state"] in ("waiting", "held") and row["job_id"] is None
            or row["state"] in ("admitted", "held") and row["job_state"] == "queued"
        )))
        self.job_button.setEnabled(bool(row and row["job_id"]))
        if row is None:
            self.history_details.clear()
            return
        delay = ""
        if row["scheduled_at"] and row["started_at"]:
            elapsed = datetime.fromisoformat(row["started_at"]) - datetime.fromisoformat(row["scheduled_at"])
            delay = f" / 遅延 {max(0, int(elapsed.total_seconds()))} 秒"
        text = (
            f"予約 {row['run_id']} / 設定 {row['schedule_id']} / 版 {row['revision']}\n"
            f"{_result(row)}{delay} / {row['reason'] or '—'}\n"
            f"Job {row['job_id'] or '—'}\n"
            + json.dumps(json.loads(row["config_json"]), ensure_ascii=False, indent=2)
        )
        if text != self.history_details.toPlainText():
            self.history_details.setPlainText(text)

    def _change(self, callback, *, success: str = "") -> bool:
        try:
            callback()
        except Exception as exc:  # noqa: BLE001 - an unsuccessful transaction must be visible to the operator
            self.notice.setText(sanitize_text(f"操作を完了できませんでした。{exc}"))
            return False
        self.notice.setText(success)
        try:
            self.refresh()
        except Exception as exc:  # noqa: BLE001 - display failure after commit must not be reported as write failure
            self.notice.setText(sanitize_text(f"{success}　表示更新に失敗しました。{exc}"))
            self.enabled.setEnabled(False)
        return True

    def _confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(
            self, title, text, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def _bind(self) -> None:
        context = self.window._execution_context()
        if context is None or self.dispatcher.controller.active_job_id:
            return
        bound = self.store.context(self.store.settings())
        introduction = "この環境にスケジュールを紐付けます。"
        if bound is not None:
            introduction = "実行環境を変更し、未開始のプリセット予約を取り消して全体 OFF にします。"
        paths = "\n".join(f"{name}: {value}" for name, value in asdict(context).items())
        if not self._confirm("実行環境の紐付け", f"{introduction}\n\n{paths}"):
            return

        def bind():
            if context != self.window._execution_context() or self.dispatcher.controller.active_job_id:
                raise RuntimeError("確認後に実行環境が変わりました")
            self.store.bind(context, self.dispatcher.scheduler.clock(), replace_existing=bound is not None)
            self.dispatcher.scheduler.reset_cursor()

        self._change(bind, success="実行環境を保存しました")

    def _set_enabled(self, enabled: bool) -> None:
        with QSignalBlocker(self.enabled):
            self.enabled.setChecked(not enabled)

        def change():
            context = self.window._execution_context() if enabled else self.store.context(self.store.settings())
            if context is None:
                raise RuntimeError("実行環境を確認してください")
            if enabled and not self.dispatcher.controller.active_job_id:
                self.dispatcher.startup(self.dispatcher.controller.reconcile())
            self.store.set_enabled(enabled, context, self.dispatcher.scheduler.clock())
        self._change(change, success="全体 ON を保存しました" if enabled else "全体 OFF を保存しました")

    def _individual_enabled(self, item: QTableWidgetItem) -> None:
        if item.column() != 0:
            return
        schedule = self._rows[item.row()]
        enabled = item.checkState() == Qt.CheckState.Checked
        with QSignalBlocker(self.table):
            item.setCheckState(Qt.CheckState.Checked if schedule.config.enabled else Qt.CheckState.Unchecked)

        def change():
            if not self._same_context():
                raise RuntimeError("実行環境を確認してください")
            if enabled:
                validate_schedule_choices(schedule.config)
            self.store.set_schedule_enabled(schedule.schedule_id, enabled, schedule.revision,
                                            self.dispatcher.scheduler.clock())
        self._change(change)

    def _new(self) -> None:
        self._edit_dialog(None)

    def _edit(self) -> None:
        selected = self._selected()
        if selected is not None:
            self._edit_dialog(selected)

    def _edit_dialog(self, schedule) -> None:
        context = self.window._execution_context()
        if not self._same_context():
            return
        snapshot = self.window.model.snapshot
        counts = Counter(key.site for key in snapshot.keys
                         if key.target is not None and key.work_key not in snapshot.archived_work_keys)
        dialog = ScheduleDialog(counts, schedule.config if schedule else None, self)
        try:
            if not dialog.exec():
                return

            def save():
                if context != self.window._execution_context() or not self._same_context():
                    raise RuntimeError("編集中に実行環境が変わりました")
                self.store.save(
                    dialog.config, self.dispatcher.scheduler.clock(),
                    schedule_id=schedule.schedule_id if schedule else None,
                    expected_revision=schedule.revision if schedule else None,
                )
            self._change(save, success="設定を保存しました")
        finally:
            dialog.deleteLater()

    def _duplicate(self) -> None:
        selected = self._selected()
        if selected and self._same_context():
            self._change(lambda: self.store.duplicate(
                selected.schedule_id, f"{selected.config.name}（複製）", self.dispatcher.scheduler.clock(),
            ), success="個別 OFF で複製しました")

    def _delete(self) -> None:
        selected = self._selected()
        if selected and self._same_context() and self._confirm(
            "スケジュールを削除", f"{selected.config.name} を削除しますか？ 実行履歴は保持します。",
        ):
            self._change(lambda: self.store.delete(selected.schedule_id, self.dispatcher.scheduler.clock()))

    def _move(self, offset: int) -> None:
        selected = self._selected()
        if selected and self._same_context():
            self._change(lambda: self.store.move(selected.schedule_id, offset))

    def _run_now(self) -> None:
        selected = self._selected()
        context = self.window._execution_context()
        if selected is None or context is None or not self._same_context() or self._confirming_run:
            return
        self._confirming_run = True
        try:
            self._run_confirmed(selected, context)
        finally:
            self._confirming_run = False

    def _run_confirmed(self, selected, context) -> None:
        config = selected.config
        if not self._change(lambda: validate_schedule_choices(config)):
            return
        active = self.dispatcher.controller.active_job_id
        active_run = self.store.run_for_job(active) if active else None
        duplicate = any(r["schedule_id"] == selected.schedule_id for r in self.store.pending()) or (
            active_run is not None and active_run["schedule_id"] == selected.schedule_id
        )
        text = f"{config.name} の保存済み設定を実行しますか？\n{ACTION_LABELS[config.action]}"
        if config.action == "discover_full":
            scope = "対応する全サイト" if config.all_sites else ", ".join(config.sites)
            text += f"\n対象: {scope}\nIncremental対象OFF・今後追加する作品も含む全登録作品（アーカイブ除外）"
        if config.allow_resource_consumption:
            text += f"\n\n{RESOURCE_WARNING}"
        if duplicate:
            text += "\n\n同じ設定の予約または Job があります。別の手動予約を追加します。"
        if self.store.settings()["paused_reason"]:
            text += "\n\n自動実行を保留したまま、この予約だけの手動開始を要求します。"
        if not self._confirm("今すぐ実行", text):
            return
        run_id = None

        def reserve():
            nonlocal run_id
            if context != self.window._execution_context():
                raise RuntimeError("確認後に実行環境が変わりました")
            run_id = self.dispatcher.reserve_manual(selected.schedule_id, selected.revision, context)

        if self._change(reserve, success="手動予約を受け付けました") and run_id:
            self.runRequested.emit(run_id)

    def _show_history(self) -> None:
        schedule = self._selected()
        if schedule is not None:
            self._history_filter = schedule.schedule_id
            self._history_offset = 0
            self.history_title.setText(schedule.config.name)
            self.tabs.setCurrentIndex(1)
            self._refresh_history()

    def _show_all_history(self) -> None:
        self._history_filter = None
        self._history_offset = 0
        self.history_title.setText("すべての予約（削除済み設定を含む）")
        self._refresh_history()

    def _page_history(self, direction: int) -> None:
        self._history_offset = max(0, self._history_offset + direction * self.HISTORY_PAGE_SIZE)
        self._refresh_history()

    def _cancel(self) -> None:
        row = self._selected_run()
        if row and self._confirm("予約を取消", "選択した未開始予約を取り消しますか？"):
            def cancel():
                if not self.store.cancel(row["run_id"]):
                    raise RuntimeError("予約は既に開始または終了しています")
            self._change(cancel, success="予約を取り消しました")

    def _open_job(self) -> None:
        row = self._selected_run()
        if row and row["job_id"]:
            self.jobRequested.emit(row["job_id"])

    def _resume(self) -> None:
        reason = self.dispatcher.storage_error or self.store.settings()["paused_reason"]
        if not reason:
            return
        pending = self.store.pending()
        held = sum(row["state"] == "held" for row in pending)
        summary = "; ".join(
            f"{ScheduleConfig.from_json(row['config_json']).name} / {display_jst(row['requested_at'])}"
            for row in pending[:5]
        )
        dialog = QMessageBox(
            QMessageBox.Icon.Question, "自動実行を再開",
            f"停止理由  {reason}\n未開始のプリセット予約 {len(pending)} 件（前回セッションの保留 {held} 件）"
            + (f"\n{summary}" if summary else ""),
            parent=self,
        )
        keep = dialog.addButton("予約を保持して再開", QMessageBox.ButtonRole.AcceptRole)
        cancel = dialog.addButton("未開始プリセットを取消して再開", QMessageBox.ButtonRole.DestructiveRole)
        abort = dialog.addButton("戻る", QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(abort)
        dialog.exec()
        chosen = dialog.clickedButton()
        if chosen in (keep, cancel):
            self._change(lambda: self.dispatcher.resume(
                self.window._execution_context(), cancel_pending=chosen == cancel,
            ))
