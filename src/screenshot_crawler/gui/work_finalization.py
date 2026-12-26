"""Work-scoped editing and preview for the volume builder."""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import replace
from pathlib import Path
from threading import Event

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.maintenance.finalization_cleanup import (
    apply_cleanup,
    cleanup_history,
    cleanup_recovery_needed,
    preview_cleanup,
    recover_cleanup,
)
from screenshot_crawler.maintenance.png_webp import (
    apply_webp,
    can_convert,
    converted_items,
    preview_webp,
)
from screenshot_crawler.maintenance.recrawl import (
    AMBIGUOUS_ARTIFACT,
    CATALOG_FINGERPRINT_MISMATCH,
    ArchiveClassification,
    scan_catalog,
)
from screenshot_crawler.maintenance.recrawl_apply import (
    RecrawlPaths,
    apply_archive_adoption,
    apply_selected,
    can_accept,
    decisions,
    preview_archive_adoption,
    preview_recrawl,
    quality_approved,
    recover_recrawl,
    recovery_needed,
    recrawl_history,
    save_decisions,
    undo_recrawl,
)
from screenshot_crawler.maintenance.volume_builder.export import (
    apply_export,
    export_pending,
    output_names,
    recover_export,
)
from screenshot_crawler.maintenance.volume_builder.inventory import (
    FinalizationCancelled,
    FinalizationError,
    FinalizationStale,
)
from screenshot_crawler.maintenance.volume_builder.matching import (
    clear_automatic,
    match_reference,
    reference_from_data,
    registered_reference,
)
from screenshot_crawler.maintenance.volume_builder.output_naming import read_output_naming
from screenshot_crawler.maintenance.volume_builder.planner import (
    MAX_VOLUME,
    Boundary,
    Classification,
    MappingDraft,
    build_plan,
    row_label,
)
from screenshot_crawler.maintenance.volume_builder.reference_service import (
    discover_reference,
    fetch_reference,
)
from screenshot_crawler.maintenance.volume_builder.reference_sources import SITE_LABELS
from screenshot_crawler.maintenance.volume_builder.storage import (
    load_draft,
    load_reference,
    read_json,
    save_draft,
    save_reference,
    work_file,
)
from screenshot_crawler.maintenance.work_completion import WorkCompletion
from screenshot_crawler.maintenance.work_finalize import (
    active_receipt,
    apply_finalization,
    finalization_recovery_needed,
    preview_finalization,
    recover_finalization,
)
from screenshot_crawler.watchlist.service import WatchlistService

_NON_PREFERRED = "non_preferred"

_RENUMBER_STATES = {
    "RENAME": "改名予定",
    "UNCHANGED": "変更なし",
    "EXCLUDED": "取得担当外",
    "NO_ARTIFACT": "現役ZIPなし",
    "NO_POSITION": "通し順未確定",
    "MISSING": "ZIP欠損",
    "AMBIGUOUS": "ZIPを特定できない",
    "UNSUPPORTED": "ローカルZIPなし",
    "COLLISION": "名前の衝突",
    "ERROR": "要確認",
}
_RENUMBER_STATUS_WARNINGS = {
    "STATUS_MISSING": "取得記録JSONがありません",
    "STATUS_MISMATCH": "取得記録JSONとZIPの参照が一致しません",
    "STATUS_AMBIGUOUS": "取得記録JSONが複数あります",
}


class _Signals(QObject):
    succeeded = Signal(object)
    failed = Signal(object)
    progress = Signal(str)


class _Worker(QRunnable):
    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.signals = _Signals()

    def run(self):
        try:
            result = self.operation(self.signals.progress.emit)
        except Exception as exc:  # noqa: BLE001 - worker boundary must restore the dialog
            self.signals.failed.emit(exc)
        else:
            self.signals.succeeded.emit(result)


class WorkFinalizationDialog(QDialog):
    def __init__(
        self, work_key: str, *, catalog_path: Path, watchlist_path: Path, library_root: Path,
        management_root: Path, runtime_path: Path = Path("crawler.yaml"),
        output_root: Path = Path("output/Books-finalized"), status_root: Path | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.work_key = work_key
        self.catalog_path = catalog_path
        self.watchlist_path = watchlist_path
        self.library_root = library_root
        self.management_root = management_root
        self.runtime_path = runtime_path
        self.completion = WorkCompletion(
            work_key, catalog_path, watchlist_path, library_root, management_root,
            status_root if status_root is not None else library_root.parent / "crawl-status",
        )
        self.acquisition_inventory = None
        self.acquisition_rows = ()
        self.acquisition_reasons = {}
        self.renumber_plan = None
        self.quality_report = None
        self.quality_rows = ()
        self.archived_work = False
        self.archive_committed = False
        self.finalization_plan = None
        self.finalization_needs_recovery = False
        self.cleanup_plan = None
        self.cleanup_needs_recovery = False
        self.recrawl_paths = RecrawlPaths(
            catalog_path, watchlist_path, library_root, library_root.parent / "reimport-backup",
            self.completion.status, management_root,
        )
        self.inventory = None
        self.plan = None
        self.reference = None
        self.draft = MappingDraft()
        self.saved_draft = self.draft
        self.token = None
        self.requires_review = False
        self.requires_reload = False
        self.cancel_event = None
        self.worker = None
        self.setWindowTitle("作品の終了処理")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.resize(1100, 690)
        layout = QVBoxLayout(self)
        self.title = QLabel(work_key)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.title)

        tabs = self.tabs = QTabWidget()
        layout.addWidget(tabs, 1)
        self._acquisition_tab(tabs)
        self._quality_tab(tabs)
        self._renumber_tab(tabs)
        page = self.volume_page = QWidget()
        tabs.addTab(page, "巻統合・完成品生成")
        body = QVBoxLayout(page)
        splitter = QSplitter(Qt.Orientation.Vertical)
        body.addWidget(splitter, 1)
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            ["順", "話・巻", "サイト", "Item / Source", "種別", "ページ", "入力ZIP", "状態", "巻設定"],
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate((50, 195, 84, 110, 85, 65, 155, 145, 130)):
            self.table.setColumnWidth(column, width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._refresh_actions)
        splitter.addWidget(self.table)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        splitter.addWidget(self.preview)
        splitter.setSizes([380, 180])

        edits = QHBoxLayout()
        body.addLayout(edits)
        edits.addWidget(QLabel("実巻番号"))
        self.number = QSpinBox()
        self.number.setRange(1, MAX_VOLUME)
        edits.addWidget(self.number)
        self.start_button = self._button(edits, "開始話に指定", lambda: self._edit("start"))
        self.remove_button = self._button(edits, "開始指定を解除", lambda: self._edit("remove"))
        self.end_button = self._button(edits, "最終収録話に指定", lambda: self._edit("end"))
        self.exclude_button = self._button(edits, "除外／解除", lambda: self._edit("exclude"))
        self.episode_button = self._button(edits, "話ZIPとして確定", lambda: self._edit("episode"))
        self.volume_button = self._button(edits, "既存巻として確定", lambda: self._edit("volume"))
        edits.addStretch()
        self._end_tab(tabs)
        self._cleanup_tab(tabs)

        destination = QHBoxLayout()
        body.addLayout(destination)
        destination.addWidget(QLabel("完成品の出力ルート"))
        self.output_root = QLineEdit(str(output_root.absolute()))
        destination.addWidget(self.output_root, 1)
        self.browse_button = self._button(destination, "参照…", self._choose_output)
        naming = QHBoxLayout()
        body.addLayout(naming)
        self.naming_button = self._button(naming, "BOOK☆WALKERからフォルダー名を取得…", self._fetch_output_name)
        self.naming_completed = QCheckBox("フォルダー名に「完結」を付ける")
        self.naming_completed.setChecked(True)
        self.naming_completed.toggled.connect(self._toggle_output_completed)
        naming.addWidget(self.naming_completed)
        self.naming_preview = QLabel()
        self.naming_preview.setTextFormat(Qt.TextFormat.PlainText)
        self.naming_preview.setWordWrap(True)
        naming.addWidget(self.naming_preview, 1)
        reference_controls = QHBoxLayout()
        body.insertLayout(0, reference_controls)
        self.reference_url = QLineEdit()
        self.reference_url.setPlaceholderText("対応サイトの作品URL")
        reference_controls.addWidget(self.reference_url, 1)
        self.reference_button = self._button(reference_controls, "巻情報を取得", self._fetch_reference)
        self.search_button = self._button(reference_controls, "作品を自動探索", self._search)
        self.match_button = self._button(reference_controls, "開始話を照合", self._match)
        self.manual_button = self._button(reference_controls, "手動計画として確定", self._confirm_manual)
        self.candidates = QComboBox()
        self.candidates.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.candidates.currentIndexChanged.connect(self._select_candidate)
        self.candidates.hide()
        body.insertWidget(1, self.candidates)
        self.reference_summary = QPlainTextEdit()
        self.reference_summary.setReadOnly(True)
        self.reference_summary.setMaximumHeight(120)
        self.reference_summary.hide()
        body.insertWidget(2, self.reference_summary)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        controls = QHBoxLayout()
        body.addLayout(controls)
        self.reload_button = self._button(controls, "入力を再読込", self._reload)
        self.save_button = self._button(controls, "巻設定を保存", self._save)
        self.use_frontmatter = QCheckBox("確定した巻頭ページを追加")
        controls.addWidget(self.use_frontmatter)
        controls.addStretch()
        self.generate_button = self._button(controls, "完成品を生成", self._generate)
        self.recover_button = self._button(controls, "公開を復旧", self._recover)
        materials = QHBoxLayout()
        body.addLayout(materials)
        self.bookwalker_frontmatter_button = self._button(
            materials, "BOOK☆WALKERから巻頭素材を準備…", self._prepare_bookwalker_frontmatter,
        )
        self.frontmatter_button = self._button(materials, "巻頭ページ補完…", self._frontmatter)
        materials.addStretch()
        footer = QHBoxLayout()
        layout.addLayout(footer)
        footer.addStretch()
        self.cancel_button = self._button(footer, "処理を取り消す", self._cancel)
        self._button(footer, "閉じる", self.reject)
        self._reload()

    @property
    def busy(self):
        return self.worker is not None

    @property
    def dirty(self):
        return self.draft != self.saved_draft

    @staticmethod
    def _button(layout, text, callback):
        button = QPushButton(text)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def _start(self, operation, completed, message):
        if self.busy:
            return
        worker = _Worker(operation)
        self.worker = worker
        self._refresh_actions()
        self.status.setText(message)
        self._completed = completed
        worker.signals.succeeded.connect(self._operation_finished, Qt.ConnectionType.QueuedConnection)
        worker.signals.failed.connect(self._failed, Qt.ConnectionType.QueuedConnection)
        worker.signals.progress.connect(self.status.setText, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(worker)

    def _acquisition_tab(self, tabs):
        self.acquisition_page = QWidget()
        tabs.addTab(self.acquisition_page, "取得状況")
        body = QVBoxLayout(self.acquisition_page)
        options = QHBoxLayout()
        body.addLayout(options)
        self.acquisition_filter = QComboBox()
        self.acquisition_filter.addItem("すべて")
        self.acquisition_filter.addItem("要確認のみ", "review")
        self.acquisition_filter.currentIndexChanged.connect(self._render_acquisition_table)
        options.addWidget(self.acquisition_filter)
        self.acquisition_counts = QLabel()
        options.addWidget(self.acquisition_counts)
        options.addStretch()
        self.acquisition_table = QTableWidget(0, 8)
        self.acquisition_table.setHorizontalHeaderLabels(
            ["順", "話・巻", "サイト / key", "Item / Source", "取得", "閲覧条件", "ZIP", "未収録了承"],
        )
        self.acquisition_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.acquisition_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.acquisition_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.acquisition_table.horizontalHeader().setStretchLastSection(True)
        body.addWidget(self.acquisition_table, 3)
        self.acquisition_summary = QPlainTextEdit()
        self.acquisition_summary.setReadOnly(True)
        body.addWidget(self.acquisition_summary, 1)
        buttons = QHBoxLayout()
        body.addLayout(buttons)
        self._button(buttons, "取得状況を確認", self._refresh_acquisition)
        self.omit_button = self._button(buttons, "選択を未収録として了承…", self._approve_omissions)
        self.revoke_omission_button = self._button(
            buttons, "選択の了承を解除", lambda: self._save_omissions(None),
        )
        self.acquisition_table.itemSelectionChanged.connect(self._refresh_actions)
        buttons.addStretch()

    def _renumber_tab(self, tabs):
        self.renumber_page = QWidget()
        tabs.addTab(self.renumber_page, "採番整理")
        body = QVBoxLayout(self.renumber_page)
        buttons = QHBoxLayout()
        body.addLayout(buttons)
        self._button(buttons, "採番プレビュー", self._preview_renumber)
        self.renumber_filter = QComboBox()
        for label, value in (("すべて", None), ("改名予定", "RENAME"), ("要確認", "review")):
            self.renumber_filter.addItem(label, value)
        self.renumber_filter.currentIndexChanged.connect(self._render_renumber_table)
        buttons.addWidget(self.renumber_filter)
        buttons.addStretch()
        self.apply_renumber_button = self._button(buttons, "採番を適用…", self._apply_renumber)

        self.renumber_overview = QLabel("「採番プレビュー」で話・巻ごとのZIP名を確認できます。")
        self.renumber_overview.setWordWrap(True)
        self.renumber_overview.setTextFormat(Qt.TextFormat.PlainText)
        self.renumber_overview.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.renumber_overview.setMinimumHeight(self.renumber_overview.fontMetrics().lineSpacing() * 2)
        body.addWidget(self.renumber_overview)
        self.renumber_table = QTableWidget(0, 6)
        self.renumber_table.setHorizontalHeaderLabels(
            ["通し順", "話・巻", "現在のZIP名", "予定のZIP名", "判定", "理由"],
        )
        self.renumber_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.renumber_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.renumber_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.renumber_table.setWordWrap(False)
        self.renumber_table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.renumber_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.renumber_table.horizontalHeader().setStretchLastSection(True)
        for column, width in enumerate((65, 175, 225, 225, 110)):
            self.renumber_table.setColumnWidth(column, width)
        self.renumber_table.verticalHeader().hide()
        self.renumber_table.currentCellChanged.connect(self._show_renumber_row)
        body.addWidget(self.renumber_table, 3)

        self.renumber_summary = QPlainTextEdit()
        self.renumber_summary.setReadOnly(True)
        self.renumber_summary.setPlaceholderText("行を選択すると、ZIPのフルパスと判定理由を確認できます。")
        self.renumber_summary.setMaximumHeight(142)
        body.addWidget(self.renumber_summary, 1)

    def _quality_tab(self, tabs):
        self.quality_page = QWidget()
        tabs.addTab(self.quality_page, "品質確認・再取得準備")
        body = QVBoxLayout(self.quality_page)
        options = QHBoxLayout()
        body.addLayout(options)
        self._button(options, "ZIPを検査", self._scan_quality)
        self.quality_filter = QComboBox()
        self.quality_filter.addItem("すべて")
        for classification in ArchiveClassification:
            self.quality_filter.addItem(classification.value, classification)
            if classification is ArchiveClassification.PREFERRED_ONLY:
                self.quality_filter.addItem("PREFERRED_ONLY 以外", _NON_PREFERRED)
        self.quality_filter.setCurrentIndex(self.quality_filter.findData(_NON_PREFERRED))
        self.quality_filter.currentIndexChanged.connect(self._render_quality)
        options.addWidget(self.quality_filter)
        self.quality_counts = QLabel()
        options.addWidget(self.quality_counts)
        options.addStretch()
        self.quality_table = QTableWidget(0, 7)
        self.quality_table.setHorizontalHeaderLabels(
            ["Item / Source", "話・巻", "サイト・閲覧条件", "判定", "形式・枚数", "理由", "判断"],
        )
        self.quality_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.quality_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.quality_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.quality_table.horizontalHeader().setStretchLastSection(True)
        self.quality_table.itemSelectionChanged.connect(self._refresh_actions)
        body.addWidget(self.quality_table)
        choices = QHBoxLayout()
        body.addLayout(choices)
        self.accept_quality_button = self._button(choices, "選択を現状採用", lambda: self._save_quality("accept"))
        self.adopt_zip_button = self._button(choices, "不一致のZIPを確認して採用…", self._preview_adoption)
        self.hold_quality_button = self._button(choices, "選択を保留", lambda: self._save_quality("hold"))
        self.prepare_recrawl_button = self._button(choices, "選択を再取得準備…", self._preview_recrawl)
        choices.addStretch()
        conversion = QHBoxLayout()
        body.addLayout(conversion)
        self.convert_webp_button = self._button(
            conversion, "選択をロスレスWebP化して採用…", self._preview_webp,
        )
        conversion.addWidget(QLabel("小さくなるPNGだけ変換し、元ZIPは退避します。"))
        conversion.addStretch()
        recovery = QHBoxLayout()
        body.addLayout(recovery)
        self.recrawl_operations = QComboBox()
        self.recrawl_operations.currentIndexChanged.connect(self._refresh_actions)
        recovery.addWidget(self.recrawl_operations, 1)
        self.undo_recrawl_button = self._button(recovery, "選択した退避を元に戻す…", self._undo_recrawl)
        self.recover_recrawl_button = self._button(recovery, "中断した処理を復旧…", self._recover_recrawl)
        self.quality_summary = QPlainTextEdit()
        self.quality_summary.setReadOnly(True)
        self.quality_summary.setMaximumHeight(92)
        body.addWidget(self.quality_summary)
        self.quality_decisions = {}
        self.webp_converted_items = set()
        self.recrawl_needs_recovery = False

    def _end_tab(self, tabs):
        self.end_page = QWidget()
        tabs.addTab(self.end_page, "終了確定")
        body = QVBoxLayout(self.end_page)
        self.end_summary = QPlainTextEdit()
        self.end_summary.setReadOnly(True)
        body.addWidget(self.end_summary)
        buttons = QHBoxLayout()
        body.addLayout(buttons)
        self._button(buttons, "現在の終了条件を確認", self._preview_end)
        self.apply_end_button = self._button(buttons, "終了確定・アーカイブ…", self._apply_end)
        self.recover_end_button = self._button(buttons, "中断した終了確定を復旧…", self._recover_end)
        buttons.addStretch()

    def _cleanup_tab(self, tabs):
        self.cleanup_page = QWidget()
        tabs.addTab(self.cleanup_page, "元ZIP整理")
        body = QVBoxLayout(self.cleanup_page)
        location = QHBoxLayout()
        body.addLayout(location)
        location.addWidget(QLabel("完成品の場所（移動した場合のみ指定）"))
        self.cleanup_output = QLineEdit()
        self.cleanup_output.setPlaceholderText("完成品を移動している場合は現在の作品フォルダ")
        self.cleanup_output.textChanged.connect(self._clear_cleanup_plan)
        location.addWidget(self.cleanup_output, 1)
        self._button(location, "参照…", self._choose_cleanup_output)
        self.cleanup_summary = QPlainTextEdit()
        self.cleanup_summary.setReadOnly(True)
        self.cleanup_summary.setPlainText("「元ZIPを退避…」で、終了確定済みの元ZIPを既定の履歴フォルダへ退避できます。\n"
                                         "上の指定欄は完成品を別の場所へ移動した場合だけ使用します。")
        body.addWidget(self.cleanup_summary)

        existing = QHBoxLayout()
        body.addLayout(existing)
        self.cleanup_records = QComboBox()
        self.cleanup_records.currentIndexChanged.connect(self._clear_cleanup_plan)
        existing.addWidget(self.cleanup_records, 1)
        self._button(existing, "退避履歴を確認", self._load_cleanup_history)
        actions = QHBoxLayout()
        body.addLayout(actions)
        self.retire_button = self._button(actions, "元ZIPを退避…", self._retire_originals)
        self.preview_retire_button = self._button(actions, "元ZIPの退避を確認", lambda: self._preview_cleanup("retire"))
        self.preview_restore_button = self._button(actions, "復元を確認", lambda: self._preview_cleanup("restore"))
        self.preview_delete_button = self._button(actions, "永久削除を確認", lambda: self._preview_cleanup("delete"))
        self.apply_cleanup_button = self._button(actions, "表示した整理を適用…", self._apply_cleanup)
        self.recover_cleanup_button = self._button(actions, "中断した整理を復旧…", self._recover_cleanup)

    def _choose_cleanup_output(self):
        chosen = QFileDialog.getExistingDirectory(self, "完成品の作品フォルダ", self.cleanup_output.text())
        if chosen:
            self.cleanup_output.setText(chosen)

    def _clear_cleanup_plan(self, _value=None):
        self.cleanup_plan = None
        self._refresh_actions()

    def _load_cleanup_history(self):
        if self.busy:
            return
        self.cleanup_plan = None

        def inspect(_progress):
            return cleanup_history(self.completion), cleanup_recovery_needed(self.completion)

        self._start(inspect, self._cleanup_history_loaded, "元ZIP整理の履歴を確認中…")

    def _cleanup_history_loaded(self, value):
        history, self.cleanup_needs_recovery = value
        self.cleanup_records.clear()
        self.cleanup_records.addItem("退避した元ZIPを選択")
        for record in reversed(history):
            if record["phase"] == "retired":
                self.cleanup_records.addItem(
                    f"Item {record['item_before']['id']} · {Path(record['archive_before']['locator']).name}",
                    record["id"],
                )
        if self.cleanup_needs_recovery:
            self.cleanup_summary.setPlainText("元ZIP整理が中断しています。復旧を実行してください。")
        self.status.setText(f"元ZIP整理の履歴 {len(history)} 件")

    def _retire_originals(self):
        self._preview_cleanup("retire", apply_after_preview=True)

    def _preview_cleanup(self, action, *, apply_after_preview=False):
        if self.busy:
            return
        self.cleanup_plan = None
        self.cleanup_summary.clear()
        selected = self.cleanup_records.currentData()
        value = self.cleanup_output.text().strip()
        directory = Path(value) if value else None
        check = self._cancellable_check()
        def ready(preview):
            self._cleanup_previewed(preview)
            if apply_after_preview:
                if preview.records:
                    self._apply_cleanup()
                else:
                    self.status.setText("退避対象の元ZIPはありません。")
        self._start(
            lambda _progress: preview_cleanup(
                self.completion, action=action, directory=directory, selected=selected, check=check,
            ),
            ready, "完成品と元ZIP・statusを確認中…",
        )

    def _cleanup_previewed(self, preview):
        self.cleanup_plan = preview
        labels = {"retire": "退避", "restore": "復元", "delete": "永久削除"}
        details = []
        for record in preview.records:
            for move in record["moves"]:
                if preview.action == "delete":
                    details.append(move["new"])
                elif preview.action == "restore":
                    details.append(f"{move['new']} → {move['old']}")
                else:
                    details.append(f"{move['old']} → {move['new']}")
        self.cleanup_summary.setPlainText("\n".join([
            f"{labels[preview.action]}  {len(preview.records)} 件・{preview.bytes:,} bytes",
            *details, *preview.exclusions,
        ]))
        self.status.setText("整理するファイルと除外理由を確認してください。")

    def _apply_cleanup(self):
        preview = self.cleanup_plan
        if self.busy or preview is None or not preview.records:
            return
        lines = self.cleanup_summary.toPlainText().splitlines()
        summary = "\n".join(lines[:8])
        if len(lines) > 8:
            summary += f"\nほか {len(lines) - 8} 行（全件は整理プレビューに表示）"
        if preview.action == "delete":
            entered, accepted = QInputDialog.getText(
                self, "元ZIPの永久削除", "表示した退避ファイルを永久削除します。続けるには「削除」と入力してください。",
            )
            if not accepted or entered.strip() != "削除":
                return
        elif QMessageBox.question(
            self, "元ZIP整理", summary + "\n\nプレビューの全対象ファイルを移動しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        self.cleanup_plan = None
        self._start(
            lambda _progress: apply_cleanup(self.completion, preview),
            self._cleanup_applied, "元ZIPを整理中…",
        )

    def _cleanup_applied(self, result):
        self._invalidate_after_recrawl()
        self.cleanup_summary.setPlainText("\n".join([f"整理完了 {result.completed} 件", *result.errors]))
        self._load_cleanup_history()

    def _recover_cleanup(self):
        if self.busy or not self.cleanup_needs_recovery:
            return
        if QMessageBox.question(self, "元ZIP整理の復旧", "記録とファイルを照合して復旧しますか？",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self._start(
            lambda _progress: recover_cleanup(self.completion),
            lambda _: self._load_cleanup_history(), "中断した元ZIP整理を復旧中…",
        )

    def _preview_end(self):
        if self.busy:
            return
        self.finalization_plan = None
        self.end_summary.clear()
        mapping = self.draft if self.dirty else None
        check = self._cancellable_check()

        def inspect(_progress):
            pending = finalization_recovery_needed(self.completion)
            archived = WatchlistService(self.watchlist_path).read_document(require_file=True).is_archived(
                self.work_key
            )
            if pending or archived:
                return pending, archived, None, None if pending else active_receipt(self.completion)
            plan = preview_finalization(self.completion, self.recrawl_paths, mapping=mapping, check=check)
            return False, False, plan, None

        self._start(inspect, self._end_previewed, "取得・品質・収録・完成品を確認中…")

    def _end_previewed(self, value):
        pending, self.archived_work, self.finalization_plan, receipt = value
        self.finalization_needs_recovery = pending
        if pending:
            text = "中断した終了確定の復旧が必要です。"
        elif receipt:
            text = f"終了確定済み\n{receipt['verified_at']}\n{receipt['directory']}"
        elif self.archived_work:
            text = "手動アーカイブ済み。終了確定の記録はありません。"
        elif self.finalization_plan.ready:
            text = "取得範囲・品質・巻の収録・全完成品ZIPを確認しました。\n"
            text += self.finalization_plan.evidence["directory"]
        else:
            text = "\n".join(self.finalization_plan.blockers)
        self.end_summary.setPlainText(text)
        self.status.setText("終了確定の条件を確認しました。")

    def _apply_end(self):
        plan = self.finalization_plan
        if self.busy or plan is None or not plan.ready:
            return
        if QMessageBox.question(
            self, "終了確定・アーカイブ",
            "検証した完成品で終了を確定し、このWorkを通常の取得・検査から外しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        self.finalization_plan = None
        self._start(
            lambda _progress: apply_finalization(self.completion, self.recrawl_paths, plan),
            self._ended, "終了確定とアーカイブを保存中…",
        )

    def _ended(self, receipt):
        self.archived_work = True
        self.archive_committed = True
        self.finalization_needs_recovery = False
        self.saved_draft = self.draft
        self.end_summary.setPlainText(f"終了確定済み\n{receipt['verified_at']}\n{receipt['directory']}")
        self.status.setText("終了を確定してアーカイブしました。")

    def _recover_end(self):
        if self.busy or not self.finalization_needs_recovery:
            return
        if QMessageBox.question(self, "終了確定の復旧", "記録とアーカイブ状態を照合して復旧しますか？",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return

        def recovered(result):
            self.archive_committed = result == "committed"
            self._preview_end()

        self._start(
            lambda _progress: recover_finalization(self.completion, self.recrawl_paths),
            recovered, "中断した終了確定を復旧中…",
        )

    def _scan_quality(self, *, adopted_count=0):
        if self.busy:
            return
        self.quality_report = None
        self.quality_rows = ()
        self.quality_table.setRowCount(0)
        self.quality_counts.clear()
        self.quality_summary.clear()
        check = self._cancellable_check()

        def scan(_progress):
            pending = recovery_needed(self.recrawl_paths, self.work_key)
            history = recrawl_history(self.recrawl_paths, self.work_key)
            report = scan_catalog(
                CatalogService(self.catalog_path), work_key=self.work_key,
                watchlist=WatchlistService(self.watchlist_path), library_dir=self.library_root,
                check=check,
            )
            return (report, decisions(self.recrawl_paths, self.work_key, report), history, pending,
                    converted_items(self.recrawl_paths, self.work_key, report.results))

        def scanned(value):
            self._quality_scanned(value)
            if adopted_count:
                self.status.setText(f"{adopted_count} 件を採用しました。巻統合の前に入力を再読込してください。")

        self._start(scan, scanned, "ZIPの形式、CRC、保存状態を検査中…")

    def _quality_scanned(self, value):
        (self.quality_report, self.quality_decisions, history, self.recrawl_needs_recovery,
         self.webp_converted_items) = value
        self.recrawl_operations.clear()
        self.recrawl_operations.addItem("復元する退避を選択")
        for operation in reversed(history):
            if operation["phase"] == "prepared" and operation["moves"]:
                self.recrawl_operations.addItem(
                    f"Item {operation['item_before']['id']} · {operation['operation'][:8]}",
                    operation["operation"],
                )
        self._render_quality()
        self.status.setText(f"完了済み {len(self.quality_report.results)} 件を検査しました。")

    def _render_quality(self):
        if self.quality_report is None:
            return
        results = self.quality_report.results
        preferred = self.quality_report.counts()[ArchiveClassification.PREFERRED_ONLY]
        needs_review = sum(
            not quality_approved(row, self.quality_decisions.get(row.item.id)) for row in results
        )
        self.quality_counts.setText(
            f"PREFERRED_ONLY {preferred}件 ／ それ以外 {len(results) - preferred}件 ／ 要確認 {needs_review}件"
        )
        classification = self.quality_filter.currentData()
        if classification == _NON_PREFERRED:
            rows = tuple(row for row in results if row.classification is not ArchiveClassification.PREFERRED_ONLY)
        elif classification is not None:
            rows = tuple(row for row in results if row.classification == classification)
        else:
            rows = results
        self.quality_rows = rows
        self.quality_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            source = row.source
            access = (source.access_mode if source.available else "unavailable") if source else "unknown"
            saved = self.quality_decisions.get(row.item.id)
            judgement = {"accept": "現状採用", "hold": "保留"}.get(saved)
            if saved == "accept" and row.item.id in self.webp_converted_items:
                judgement = "WebP化して採用（取得時PNG）"
            if judgement is None and row.classification is ArchiveClassification.PREFERRED_ONLY:
                judgement = "正常"
            formats = ", ".join(
                f"{extension} {count}" for extension, count in row.inspection.extension_counts
            ) if row.inspection else ""
            reason = (
                "ZIPのサイズまたはSHA-256がCatalogと不一致"
                if row.reason == CATALOG_FINGERPRINT_MISMATCH else row.reason or ""
            )
            values = (
                f"{row.item.id} / {source.id if source else '—'}",
                row.item.item_title or row.item.order_label or "",
                f"{row.site} / {access}", row.classification.value, formats,
                reason, judgement or "未判断",
            )
            for column, value in enumerate(values):
                self.quality_table.setItem(index, column, QTableWidgetItem(str(value)))
        self.quality_summary.setPlainText(
            "検査対象は取得済みの現役ZIPです。再取得準備後は通常のBatchを別途実行してください。"
            + ("\n復旧待ちの再取得準備／WebP変換があります。" if self.recrawl_needs_recovery else "")
        )

    def _selected_quality(self):
        return tuple(
            self.quality_rows[index.row()]
            for index in self.quality_table.selectionModel().selectedRows()
            if index.row() < len(self.quality_rows)
        )

    def _save_quality(self, decision):
        rows = self._selected_quality()
        if self.busy or not rows:
            return
        self._start(
            lambda _progress: save_decisions(self.recrawl_paths, self.work_key, rows, decision),
            lambda _: self._scan_quality(), "品質判断を保存中…",
        )

    def _preview_recrawl(self):
        rows = self._selected_quality()
        if self.busy or not rows:
            return
        self._start(
            lambda _progress: preview_recrawl(self.recrawl_paths, rows),
            self._confirm_recrawl, "選択したZIPの退避先を確認中…",
        )

    def _preview_webp(self):
        rows = self._selected_quality()
        if self.busy or not rows:
            return
        check = self._cancellable_check()
        self._start(
            lambda _progress: preview_webp(self.recrawl_paths, self.work_key, rows, check=check),
            self._confirm_webp, "PNGのロスレス変換と画素一致・削減量を検証中…",
        )

    def _confirm_webp(self, preview):
        converted = sum(result["converted"] for result in preview.results)
        old_size = sum(row.artifact.byte_size for row in preview.entries)
        new_size = sum(result["byte_size"] for result in preview.results)
        dialog = QDialog(self)
        dialog.setWindowTitle("ロスレスWebP化して採用")
        dialog.resize(800, 500)
        layout = QVBoxLayout(dialog)
        summary = QLabel(
            f"{len(preview.entries)}件を採用 ／ PNG→WebP {converted}枚\n"
            f"ZIP合計 {old_size:,} → {new_size:,} bytes（{old_size - new_size:,} bytes削減）\n"
            "変換する画像は寸法と全画素のRGBA一致を検証済みです。取得時の画質・解像度は変わりません。\n"
            "変換できないPNGは保持して採用します。変更する元ZIPは退避します。",
        )
        summary.setWordWrap(True)
        layout.addWidget(summary)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        lines = []
        for row, plan, result in zip(preview.entries, preview.plans, preview.results, strict=True):
            lines.extend((
                f"Item {row.item.id} · {row.item.item_title or row.item.order_label}",
                (f"{row.archive_locator}\n{row.artifact.byte_size:,} → {result['byte_size']:,} bytes"
                 f" ／ 変換 {result['converted']}枚"),
            ))
            if result["converted"]:
                lines.append(f"元ZIPの退避先: {plan['backup_locator']}")
            kept = Counter(page["reason"] for page in result["pages"]
                           if Path(page["input_member"]).suffix.lower() == ".png" and not page["converted"])
            lines.extend(f"PNG保持 {count}枚: {reason}" for reason, count in kept.items())
            lines.append("")
        details.setPlainText("\n".join(lines))
        layout.addWidget(details)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self._button(buttons, "変換結果を採用する", dialog.accept).setAutoDefault(False)
        self._button(buttons, "キャンセル", dialog.reject).setAutoDefault(False)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self.status.setText("WebP変換をキャンセルしました。")
            return
        self._start(
            lambda _progress: apply_webp(self.recrawl_paths, preview),
            self._adoption_applied, "PNGを変換し、元ZIPを退避して採用記録を更新中…",
        )

    def _preview_adoption(self):
        rows = self._selected_quality()
        if self.busy or not rows:
            return
        check = self._cancellable_check()
        self._start(
            lambda _progress: preview_archive_adoption(self.recrawl_paths, self.work_key, rows, check=check),
            self._confirm_adoption, "選択したZIPのCRCとページ数を確認中…",
        )

    def _confirm_adoption(self, preview):
        dialog = QDialog(self)
        dialog.setWindowTitle("Catalogと不一致のZIPを採用")
        dialog.resize(760, 380)
        body = QVBoxLayout(dialog)
        instructions = QLabel(
            f"選択した {len(preview.entries)} 件を採用します。各ZIPの中身が表示された話・巻と"
            "一致することを確認してください。承認するとCatalogのSHA-256とサイズを更新します。"
        )
        instructions.setWordWrap(True)
        body.addWidget(instructions)
        files = QComboBox()
        body.addWidget(files)
        for row in preview.entries:
            files.addItem(row.item.item_title or row.item.order_label or f"Item {row.item.id}")
        details = QPlainTextEdit()
        details.setReadOnly(True)
        body.addWidget(details, 1)

        def show_file(index):
            row = preview.entries[index]
            archive, inspection = row.artifact, row.inspection
            formats = ", ".join(f"{ext} {count}枚" for ext, count in inspection.extension_counts)
            details.setPlainText(
                f"{archive.locator}\n\n"
                f"Item {row.item.id} / Source {row.source.id} / Run {row.run.id}\n"
                f"CRC確認済み・取得記録と一致する {inspection.page_count} ページ（{formats}）\n\n"
                f"Catalog   {archive.byte_size:,} bytes\n{archive.sha256}\n\n"
                f"現物       {row.mismatched_file_state[0]:,} bytes\n{row.sha256}"
            )

        files.currentIndexChanged.connect(show_file)
        show_file(0)
        choices = QHBoxLayout()
        body.addLayout(choices)
        self._button(choices, "ZIPのフォルダを開く", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(Path(preview.entries[files.currentIndex()].artifact.locator).absolute().parent)),
        ))
        choices.addStretch()
        label = "このZIPを使う" if len(preview.entries) == 1 else "選択したZIPをすべて使う"
        self._button(choices, label, dialog.accept).setAutoDefault(False)
        self._button(choices, "キャンセル", dialog.reject).setDefault(True)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self.status.setText("ZIPの採用をキャンセルしました。")
            return
        self._start(
            lambda _progress: apply_archive_adoption(self.recrawl_paths, preview),
            self._adoption_applied, "承認したZIPを再検証してCatalogを更新中…",
        )

    def _adoption_applied(self, count):
        self._invalidate_after_recrawl()
        self.finalization_plan = None
        self.end_summary.clear()
        self._scan_quality(adopted_count=count)

    def _confirm_recrawl(self, preview):
        details = "\n".join(
            f"Item {row.item.id}  {row.archive_locator or '—'}\n→ {plan['backup_locator'] or '—'}"
            for row, plan in zip(preview.entries, preview.plans, strict=True)
        )
        if QMessageBox.question(
            self, "再取得準備", f"{details}\n\n選択したItemを pending に戻しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        self._start(
            lambda _progress: apply_selected(self.recrawl_paths, preview),
            self._prepared_recrawl, "選択したZIPを退避中…",
        )

    def _prepared_recrawl(self, result):
        self.quality_report = None
        self.quality_rows = ()
        self.quality_table.setRowCount(0)
        self.quality_counts.clear()
        self._invalidate_after_recrawl()
        self.recrawl_needs_recovery = recovery_needed(self.recrawl_paths, self.work_key)
        self.quality_summary.setPlainText("\n".join(result.details))
        self.status.setText(f"再取得準備 {result.items_returned_pending} 件 / 失敗 {result.failed} 件")

    def _undo_recrawl(self):
        operation = self.recrawl_operations.currentData()
        if not operation or self.busy:
            return
        if QMessageBox.question(self, "退避の復元", "選択したZIPと取得状態を復元しますか？",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self._start(
            lambda _progress: undo_recrawl(self.recrawl_paths, self.work_key, operation),
            self._recrawl_recovered, "退避ZIPを復元中…",
        )

    def _recover_recrawl(self):
        if not self.recrawl_needs_recovery or self.busy:
            return
        if QMessageBox.question(self, "再取得準備／WebP変換の復旧", "記録とファイルを照合して復旧しますか？",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self._start(
            lambda _progress: recover_recrawl(self.recrawl_paths, self.work_key),
            self._recrawl_recovered, "中断した処理を復旧中…",
        )

    def _invalidate_after_recrawl(self):
        self.requires_reload = True
        self.acquisition_inventory = None
        self._render_acquisition_table()
        self._clear_renumber_preview()

    def _recrawl_recovered(self, _result):
        self._invalidate_after_recrawl()
        self._scan_quality()

    def _cancellable_check(self):
        event = Event()
        self.cancel_event = event

        def check():
            if event.is_set():
                raise FinalizationCancelled("確認を取り消しました")

        return check

    def _refresh_acquisition(self):
        if self.busy:
            return
        self.acquisition_inventory = None
        self._render_acquisition_table()
        self.acquisition_summary.clear()
        check = self._cancellable_check()
        self._start(
            lambda _progress: self._read_acquisition(check),
            self._render_acquisition, "取得状況を確認中…",
        )

    def _read_acquisition(self, check=None):
        inventory = self.completion.inventory(check=check)
        try:
            return inventory, self.completion.omissions(inventory), ""
        except FinalizationError as exc:
            return inventory, {}, str(exc)

    def _render_acquisition(self, result):
        inventory, reasons, warning = result
        self.acquisition_inventory = inventory
        self.acquisition_reasons = reasons
        self._render_acquisition_table()
        checks = [
            f"{key}  最新観測 {latest or '未確認'}  完了一覧の証拠 {complete or '未確認'}"
            for key, latest, complete in inventory.listing_checks
        ]
        self.acquisition_summary.setPlainText("\n".join([
            "Catalogに記録された範囲を表示しています。未発見の話がないことは保証できません。",
            *checks, *inventory.blockers, *([warning] if warning else []),
        ]))
        self.status.setText("取得状況を確認しました。")

    def _render_acquisition_table(self):
        inventory = self.acquisition_inventory
        self.acquisition_table.clearSelection()
        if inventory is None:
            self.acquisition_rows = ()
            self.acquisition_table.setRowCount(0)
            self.acquisition_counts.clear()
            return
        reasons = self.acquisition_reasons
        review = tuple(
            row for row in inventory.rows
            if row.status != "excluded" and row.source.id not in reasons
            and (row.status != "ready" or row.needs_classification)
        )
        rows = review if self.acquisition_filter.currentData() == "review" else inventory.rows
        self.acquisition_rows = rows
        self.acquisition_counts.setText(f"表示 {len(rows)}件 ／ 全 {len(inventory.rows)}件 ／ 要確認 {len(review)}件")
        self.acquisition_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            source = row.source
            access = source.access_mode if source.available else "unavailable"
            archive_label = str(row.path.name) if row.status == "ready" and row.path else row.issue
            if row.status == "ready" and row.needs_classification:
                archive_label += " / 入力種別・巻番号未確定"
            values = (
                row.position or "", row_label(row), f"{source.site} / {source.discovery_key or '—'}",
                f"{row.item.id} / {source.id}", row.item.status, access,
                archive_label,
                reasons.get(source.id, ""),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 6 and row.path:
                    item.setToolTip(str(row.path))
                self.acquisition_table.setItem(index, column, item)
        self._refresh_actions()

    def _selected_acquisition(self):
        inventory = self.acquisition_inventory
        if inventory is None:
            return []
        return [
            self.acquisition_rows[index.row()]
            for index in self.acquisition_table.selectionModel().selectedRows()
            if index.row() < len(self.acquisition_rows)
        ]

    def _approve_omissions(self):
        reason, confirmed = QInputDialog.getText(self, "未収録の了承", "選択した入力を収録しない理由")
        if confirmed and reason.strip():
            self._save_omissions(reason)

    def _save_omissions(self, reason):
        inventory = self.acquisition_inventory
        rows = self._selected_acquisition()
        if self.busy or inventory is None or not rows:
            return
        selected = {row.source.id for row in rows}

        def save(_progress):
            return inventory, self.completion.save_omissions(inventory, selected, reason), ""

        self._start(save, self._render_acquisition, "未収録の了承を保存中…")

    def _preview_renumber(self):
        if self.busy:
            return
        self._clear_renumber_preview()
        check = self._cancellable_check()
        self._start(
            lambda _progress: self.completion.renumber_preview(check=check),
            self._render_renumber, "採番を確認中…",
        )

    def _render_renumber(self, plan):
        self.renumber_plan = plan
        self._render_renumber_table()
        self.status.setText("採番プレビューが完了しました。")

    def _clear_renumber_preview(self):
        self.renumber_plan = None
        self.renumber_table.setRowCount(0)
        self.renumber_summary.clear()
        self.renumber_overview.setText("「採番プレビュー」で話・巻ごとのZIP名を確認できます。")

    def _render_renumber_table(self):
        plan = self.renumber_plan
        if plan is None:
            return
        source_ids = {f"Source {row.source.id}": row.source.id for row in plan.entries}
        blockers_by_source = {}
        work_blockers = []
        for blocker in plan.strict_blockers:
            source, _, reason = blocker.partition(": ")
            if source in source_ids:
                blockers_by_source.setdefault(source_ids[source], []).append(reason)
            else:
                work_blockers.append(blocker)

        table = self.renumber_table
        table.setRowCount(0)
        selection = self.renumber_filter.currentData()
        counts = plan.summary()
        needs_review = 0
        unresolved = bool(work_blockers)
        entries = sorted(plan.entries, key=lambda row: (
            row.archive_position is None, row.archive_position or 0, row.source.id,
        ))
        for row in entries:
            row_blockers = blockers_by_source.get(row.source.id, [])
            state = _RENUMBER_STATES.get(row.status, row.status)
            no_rename = row.status in {"UNCHANGED", "EXCLUDED"} or (
                row.status == "NO_ARTIFACT" and row.item.status != "completed"
            )
            status_issue = row.status_warning not in {None, "STATUS_MISSING"}
            review = bool(
                (row.status != "RENAME" and not no_rename)
                or ((row.status != "UNCHANGED" or counts["rename"]) and (row_blockers or status_issue))
            )
            needs_review += review
            unresolved |= review and not no_rename
            if (selection == "RENAME" and row.status != "RENAME") or (selection == "review" and not review):
                continue
            label = row.item.order_label or row.item.item_title or f"Item {row.item.id}"
            warning = _RENUMBER_STATUS_WARNINGS.get(row.status_warning, row.status_warning)
            if row.status == "RENAME" and row.status_warning == "STATUS_MISSING":
                warning = "取得記録JSONなし（ZIPのみ改名）"
            if row.detail and row.detail.startswith("Catalog Artifact SHA-256/byte_size"):
                reason = "ZIPがCatalogと不一致。「品質確認・再取得準備」で確認してください。"
            else:
                reason = row.detail or warning or (row_blockers[0] if row_blockers else "")
            values = (
                f"{row.archive_position:03d}" if row.archive_position is not None else "—",
                label,
                row.old_path.name if row.old_path else "—",
                row.new_path.name if row.new_path else "—",
                state,
                "" if row.status == "UNCHANGED" and not counts["rename"] else reason,
            )
            index = table.rowCount()
            table.insertRow(index)
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setToolTip(value)
                table.setItem(index, column, cell)
            details = [
                f"{label} · {row.source.site} / Source {row.source.id}",
                f"現在のZIP  {row.old_path or '—'}",
                f"予定のZIP  {row.new_path or '—'}",
                *dict.fromkeys(value for value in (reason, row.detail, warning, *row_blockers) if value),
            ]
            table.item(index, 0).setData(Qt.ItemDataRole.UserRole, "\n".join(details))

        if counts["rename"]:
            guidance = (
                "適用する前に要確認の行と作品全体の理由を確認してください。"
                if plan.strict_blockers else "予定名を確認して「採番を適用…」を押してください。"
            )
        elif unresolved:
            guidance = "適用できる改名はありません。要確認の行の理由を確認してください。"
        else:
            guidance = "改名対象はありません。採番の適用は不要です。"
        self.renumber_overview.setText("\n".join([
            guidance,
            f"改名予定 {counts['rename']}件 ／ 変更なし {counts['unchanged']}件 ／ 要確認 {needs_review}件",
            *work_blockers,
        ]))
        if table.rowCount():
            table.setCurrentCell(0, 0)
        else:
            self.renumber_summary.setPlainText("現在の絞り込みに該当する行はありません。")

    def _show_renumber_row(self, row):
        cell = self.renumber_table.item(row, 0) if row >= 0 else None
        detail = cell.data(Qt.ItemDataRole.UserRole) if cell is not None else None
        self.renumber_summary.setPlainText(detail or "")

    def _apply_renumber(self):
        plan = self.renumber_plan
        if self.busy or plan is None or not plan.executable_entries or plan.strict_blockers:
            return
        missing = sum(row.status_warning == "STATUS_MISSING" for row in plan.executable_entries)
        message = f"この作品の改名予定 {len(plan.executable_entries)} 件を適用しますか？"
        if missing:
            message += f"\n取得記録JSONのない {missing} 件はZIP名とCatalogの保存先を更新します。"
        confirmed = QMessageBox.question(
            self, "採番整理", message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirmed != QMessageBox.StandardButton.Yes:
            return
        self._clear_renumber_preview()
        self._start(
            lambda _progress: self.completion.renumber(plan),
            self._renumber_finished, "採番を適用中…",
        )

    def _renumber_finished(self, result):
        self.acquisition_inventory = None
        self._render_acquisition_table()
        self.requires_reload = True
        self.renumber_summary.setPlainText("\n".join([
            result.error or f"ZIP {result.renamed} 件 / status {result.status_updated} 件を更新しました。",
            *result.recovery_details,
        ]))
        if result.error:
            self.renumber_overview.setText("採番を適用できませんでした。詳細を確認してください。")
            self.status.setText(result.error)
            return
        self.renumber_overview.setText(
            f"ZIP {result.renamed} 件の採番を適用しました。再確認するには「採番プレビュー」を押してください。"
        )

        def reloaded(value):
            previous = self.inventory
            self.inventory = value[0]
            self.requires_reload = False
            if previous is None or previous.layout_revision != self.inventory.layout_revision:
                self.requires_review = True
            self._render_plan()
            self._render_acquisition(value)
            self.status.setText(f"採番を適用しました。ZIP {result.renamed} 件")

        self._start(lambda _progress: self._read_acquisition(), reloaded, "採番後のZIPを再確認中…")

    @Slot(object)
    def _operation_finished(self, value):
        self.worker = None
        self.cancel_event = None
        self._completed(value)
        self._refresh_actions()

    @Slot(object)
    def _failed(self, error):
        self.worker = None
        self.cancel_event = None
        if isinstance(error, FinalizationStale):
            self.requires_reload = True
        self.recrawl_needs_recovery = recovery_needed(self.recrawl_paths, self.work_key)
        if self.recrawl_needs_recovery:
            self._invalidate_after_recrawl()
        self.status.setText(str(error))
        self._refresh_actions()

    def _reload(self):
        if self.busy or not self._allow_discard():
            return
        self.inventory = None
        self.plan = None
        self.table.setRowCount(0)
        self.preview.clear()
        check = self._cancellable_check()

        def read(_progress):
            if WatchlistService(self.watchlist_path).read_document(require_file=True).is_archived(self.work_key):
                return None
            acquisition = self._read_acquisition(check)
            inventory = acquisition[0]
            return (
                acquisition, load_draft(self.management_root, inventory),
                load_reference(self.management_root, inventory),
            )

        self._start(read, self._loaded, "入力ZIPを確認中…")

    def _loaded(self, value):
        if value is None:
            self.archived_work = True
            self.tabs.setCurrentWidget(self.end_page)
            self._preview_end()
            return
        self.archived_work = False
        acquisition, (self.draft, warning, self.token), reference = value
        self.inventory = acquisition[0]
        self.requires_review = bool(warning)
        self.requires_reload = False
        self.saved_draft = self.draft
        self._update_reference(reference)
        self.title.setText(f"{self.inventory.work.title}  ({self.work_key})")
        self._render_acquisition(acquisition)
        self._render_plan()
        self._render_reference()
        self.status.setText(warning or "開始話と最終収録話を選択できます。")
        if not warning:
            self._ensure_output_name()

    def _selected_rows(self):
        if self.inventory is None:
            return []
        return [self.inventory.rows[index.row()] for index in self.table.selectionModel().selectedRows()]

    def _refresh_actions(self):
        active = not self.busy and not self.archived_work
        self.frontmatter_button.setEnabled(bool(active and self.plan and not self.dirty
                                               and not self.requires_review and not self.requires_reload))
        self.bookwalker_frontmatter_button.setEnabled(self.frontmatter_button.isEnabled())
        if self.busy:
            reason = "処理中です。完了するまでお待ちください。"
        elif self.archived_work:
            reason = "アーカイブ済みの作品です。通常に戻してから準備してください。"
        elif self.dirty:
            reason = "先に「巻設定を保存」を押してください。"
        elif self.requires_review or self.requires_reload:
            reason = "入力を再読込し、巻設定を確認して保存してください。"
        elif self.plan is None:
            reason = "入力を読み込み、巻設定を保存してください。"
        else:
            reason = "巻を選び、公開商品の紐付けと巻頭素材の準備を行います。"
        self.bookwalker_frontmatter_button.setToolTip(reason)
        self.volume_page.setEnabled(not self.archived_work)
        self.acquisition_page.setEnabled(active)
        self.renumber_page.setEnabled(active)
        self.quality_page.setEnabled(active)
        self.end_page.setEnabled(not self.busy)
        self.cleanup_page.setEnabled(not self.busy)
        cleanup_selected = bool(self.cleanup_records.currentData())
        self.preview_retire_button.setEnabled(self.archived_work and not self.cleanup_needs_recovery)
        self.retire_button.setEnabled(self.archived_work and not self.cleanup_needs_recovery)
        self.preview_restore_button.setEnabled(
            self.archived_work and cleanup_selected and not self.cleanup_needs_recovery,
        )
        self.preview_delete_button.setEnabled(
            self.archived_work and cleanup_selected and not self.cleanup_needs_recovery,
        )
        self.apply_cleanup_button.setEnabled(bool(self.cleanup_plan and self.cleanup_plan.records))
        self.recover_cleanup_button.setEnabled(self.cleanup_needs_recovery)
        self.apply_end_button.setEnabled(bool(self.finalization_plan and self.finalization_plan.ready))
        self.recover_end_button.setEnabled(self.finalization_needs_recovery)
        quality_rows = self._selected_quality()
        can_review = bool(quality_rows and not self.recrawl_needs_recovery)
        self.accept_quality_button.setEnabled(can_review and all(can_accept(row) for row in quality_rows))
        self.convert_webp_button.setEnabled(can_review and all(can_convert(row) for row in quality_rows))
        self.adopt_zip_button.setEnabled(can_review and all(
            row.reason == CATALOG_FINGERPRINT_MISMATCH for row in quality_rows
        ))
        self.hold_quality_button.setEnabled(can_review)
        self.prepare_recrawl_button.setEnabled(can_review and all(
            row.classification is not AMBIGUOUS_ARTIFACT and row.artifact and row.run
            for row in quality_rows
        ))
        self.undo_recrawl_button.setEnabled(bool(self.recrawl_operations.currentData())
                                            and not self.recrawl_needs_recovery)
        self.recover_recrawl_button.setEnabled(self.recrawl_needs_recovery)
        selected_acquisition = self._selected_acquisition()
        can_omit = bool(
            self.acquisition_inventory and not self.acquisition_inventory.blockers
            and selected_acquisition
            and all(row.status in {"ready", "unavailable"} for row in selected_acquisition)
        )
        self.omit_button.setEnabled(can_omit)
        self.revoke_omission_button.setEnabled(can_omit)
        self.apply_renumber_button.setEnabled(bool(
            self.renumber_plan and not self.renumber_plan.strict_blockers
            and self.renumber_plan.executable_entries
        ))
        selected = self._selected_rows()
        one = len(selected) == 1 and not self.busy
        row = selected[0] if one else None
        source_id = row.source.id if row else None
        kind = next((entry.kind for entry in self.draft.classifications
                     if entry.source_id == source_id), row.kind if row else None)
        episode = row is not None and row.status == "ready" and kind == "episode"
        self.start_button.setEnabled(episode)
        if row and any(source_id in entry.source_ids for entry in self.draft.supplements):
            self.start_button.setEnabled(False)
        self.end_button.setEnabled(episode)
        self.remove_button.setEnabled(row is not None and any(
            entry.source_id == source_id for entry in self.draft.boundaries
        ))
        self.exclude_button.setEnabled(not self.busy and bool(selected) and all(
            item.status in {"ready", "unavailable"} for item in selected
        ))
        classify = row is not None and row.status == "ready" and row.needs_classification
        self.volume_button.setEnabled(classify)
        self.episode_button.setEnabled(classify and row.kind == "unknown")
        self.save_button.setText("巻設定を保存 *" if self.dirty else "巻設定を保存")
        self.save_button.setEnabled(
            active and not self.requires_reload and self.inventory is not None,
        )
        self.reload_button.setEnabled(active)
        self.output_root.setEnabled(active)
        self.browse_button.setEnabled(active)
        self.naming_button.setEnabled(active and self.inventory is not None)
        self.naming_completed.setEnabled(active and self.draft.output_naming is not None)
        try:
            pending = export_pending(self.management_root, self.work_key)
        except (ValueError, OSError):
            pending = True
        self.recover_button.setEnabled(not self.busy and pending)
        self.generate_button.setEnabled(
            active and not self.requires_review and not self.requires_reload and not pending
            and self.plan is not None and self.plan.ready
        )
        self.cancel_button.setEnabled(self.busy and self.cancel_event is not None)
        can_reference = self.inventory is not None and any(
            item.kind != "volume" and item.status != "excluded" for item in self.inventory.rows
        )
        self.reference_button.setEnabled(not self.busy and can_reference)
        self.reference_url.setEnabled(not self.busy and can_reference)
        self.search_button.setEnabled(not self.busy and can_reference)
        self.candidates.setEnabled(not self.busy and can_reference)
        self.match_button.setEnabled(not self.busy and can_reference and self.reference is not None)
        self.manual_button.setEnabled(
            not self.busy and self.inventory is not None and self.draft.reference_evidence is not None,
        )

    def _edit(self, operation):
        if self.busy or not (rows := self._selected_rows()):
            return
        source_id = rows[0].source.id
        boundary = tuple(entry for entry in self.draft.boundaries if entry.source_id != source_id)
        if operation == "start":
            self.draft = replace(self.draft, boundaries=(*boundary, Boundary(source_id, self.number.value())))
        elif operation == "remove":
            self.draft = replace(self.draft, boundaries=boundary)
        elif operation == "end":
            end = (
                None if self.draft.last_episode == source_id and not self.draft.last_episode_is_auto
                else source_id
            )
            self.draft = replace(self.draft, last_episode=end, last_episode_is_auto=False)
        elif operation == "exclude":
            selected = {row.source.id for row in rows}
            excluded = set(self.draft.excluded)
            if selected <= excluded:
                excluded -= selected
            elif QMessageBox.question(
                self, "範囲の除外", f"選択した {len(selected)} 件を完成品の範囲から除外しますか？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) == QMessageBox.StandardButton.Yes:
                excluded |= selected
            self.draft = replace(self.draft, excluded=tuple(sorted(excluded)))
        elif operation in {"episode", "volume"}:
            entries = tuple(entry for entry in self.draft.classifications if entry.source_id != source_id)
            number = self.number.value() if operation == "volume" else None
            self.draft = replace(
                self.draft, classifications=(*entries, Classification(source_id, operation, number)),
            )
        self._render_plan()
        self.status.setText("巻設定に未保存の変更があります。" if self.dirty else "巻設定を確認しました。")

    def _render_plan(self):
        if self.inventory is None:
            return
        self.plan = build_plan(self.inventory, self.draft)
        starts = {entry.source_id: entry for entry in self.draft.boundaries}
        supplements = {entry.source_ids[0]: entry for entry in self.draft.supplements}
        self.table.setRowCount(len(self.inventory.rows))
        for index, row in enumerate(self.inventory.rows):
            identifier = row.source.id
            marks = []
            if identifier in starts:
                boundary = starts[identifier]
                basis = SITE_LABELS.get(boundary.basis, "手動")
                marks.append(f"第{boundary.volume}巻 開始 ({basis})")
            if identifier == self.draft.last_episode:
                marks.append("最終収録話")
            if identifier in self.draft.separate_sources:
                marks.append("別冊")
            if identifier in supplements:
                marks.append(f"{supplements[identifier].label} 開始")
            if identifier in self.draft.excluded:
                marks.append("除外")
            override = next((item for item in self.draft.classifications
                             if item.source_id == identifier), None)
            kind = override.kind if override else row.kind
            volume = override.volume if override else row.volume
            kind_label = {"episode": "話", "volume": f"巻 {volume or '未確認'}", "unknown": "要確認"}[kind]
            values = (
                row.position or "", row_label(row), row.source.site, f"{row.item.id} / {identifier}",
                kind_label, row.page_count or "", row.path or "",
                row.issue or "ページ数確認済み", "・".join(marks),
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if column in (1, 6, 7):
                    cell.setToolTip(str(value))
                self.table.setItem(index, column, cell)
        preview = [
            f"{volume.display_label}　{'コピー' if volume.mode == 'copy' else '統合'}　"
            f"{row_label(volume.rows[0])} ～ {row_label(volume.rows[-1])}　"
            f"{len(volume.rows)} ZIP / {volume.page_count} ページ"
            for volume in self.plan.volumes
        ]
        preview.extend(f"除外　{row_label(row)} ({row.issue or '手動指定'})" for row in self.plan.omissions)
        preview.extend(self.plan.blockers)
        self.preview.setPlainText("\n".join(preview))
        self.naming_completed.blockSignals(True)
        self.naming_completed.setChecked(self.draft.output_naming.completed if self.draft.output_naming else True)
        self.naming_completed.blockSignals(False)
        try:
            named, _ = output_names(self.plan, Path("output/Books-finalized"))
            self.naming_preview.setText(f"作品フォルダー名：{named.name}")
        except ValueError as exc:
            self.naming_preview.setText(str(exc))
        self._refresh_actions()

    def _toggle_output_completed(self, checked):
        if self.draft.output_naming is not None:
            self.draft = replace(self.draft, output_naming=replace(self.draft.output_naming, completed=checked))
            self._render_plan()

    def _fetch_output_name(self):
        if self.busy or self.plan is None:
            return
        default = self._output_name_url()
        url, ok = QInputDialog.getText(self, "作品フォルダーの公開書誌", "BOOK☆WALKERのシリーズ一覧URL", text=default)
        if ok:
            self._read_output_name(url.strip())

    def _output_name_url(self):
        from screenshot_crawler.maintenance.volume_builder.frontmatter import (
            current_mapping,
            load_frontmatter_state,
            merge_volume_starts,
        )
        from screenshot_crawler.maintenance.volume_builder.frontmatter_reference import (
            registered_series,
        )

        if self.draft.output_naming:
            return self.draft.output_naming.source_url
        state, _, _ = load_frontmatter_state(self.management_root, self.inventory)
        urls = {entry["series_url"] for number, source_id in merge_volume_starts(self.plan).items()
                if (entry := current_mapping(self.plan, state, number, source_id))
                and entry.get("status") == "confirmed" and entry.get("series_url")}
        if urls:
            return next(iter(urls)) if len(urls) == 1 else ""
        registered = registered_series(self.watchlist_path, self.work_key)
        return registered[0] if len(registered) == 1 else ""

    def _ensure_output_name(self, *, reference=None, authors=None):
        if (self.busy or self.plan is None or self.draft.output_naming is not None
                or self.dirty or self.requires_reload or self.requires_review):
            return
        try:
            url = reference.url if reference else self._output_name_url()
        except (ValueError, OSError) as exc:
            self.status.setText(f"フォルダー名を自動設定できませんでした：{exc}")
            return
        if url:
            self._read_output_name(url, automatic=True, reference=reference, authors=authors)

    def _read_output_name(self, url, *, automatic=False, reference=None, authors=None):
        plan, token = self.plan, self.token
        completed = self.naming_completed.isChecked()
        check = self._cancellable_check()
        def read(progress):
            naming = asyncio.run(read_output_naming(
                self.management_root, plan, catalog=self.catalog_path, watchlist=self.watchlist_path,
                runtime=self.runtime_path, url=url, check=check, progress=progress,
                reference=reference, authors=authors,
            ))
            draft = replace(plan.draft, output_naming=replace(naming, completed=completed))
            new_token = token
            if automatic:
                check()
                with self.completion.active_operation():
                    new_token = save_draft(self.management_root, plan.inventory, draft, token)
            return draft, new_token
        def loaded(value):
            self.draft, new_token = value
            if automatic:
                self.token, self.saved_draft = new_token, self.draft
            self._render_plan()
            self.status.setText("BOOK☆WALKERの作品名・著者・巻数からフォルダー名を自動設定・保存しました。"
                                if automatic else "BOOK☆WALKERのフォルダー名を反映しました。生成時に巻設定も保存します。")
        self._start(read, loaded, "BOOK☆WALKERの公開書誌を取得中…")

    def _save(self):
        inventory, draft, token = self.inventory, self.draft, self.token
        if inventory is None:
            return
        def save(_progress):
            with self.completion.active_operation():
                return save_draft(self.management_root, inventory, draft, token)

        def saved(token):
            self._saved(token)
            self._ensure_output_name()
        self._start(save, saved, "巻設定を保存中…")

    def _saved(self, token):
        self.token = token
        self.saved_draft = self.draft
        self.requires_review = False
        self.status.setText("巻設定を保存しました。")

    def _fetch_reference(self):
        inventory, token = self.inventory, self.token
        query = self.reference_url.text().strip()
        if inventory is None or not query:
            self.status.setText("対応サイトの作品URLを指定してください。")
            return

        def get(_progress):
            with self.completion.active_operation():
                reference = asyncio.run(fetch_reference(query, self.runtime_path)).to_dict()
                new_token = save_reference(self.management_root, inventory, reference, token)
                return reference, new_token

        self._start(get, self._reference_loaded, "公開巻情報を取得中…")

    def _reference_loaded(self, value):
        reference, self.token = value
        self._update_reference(reference)
        self.status.setText("公開巻情報を保存しました。作品・版と巻区間を確認してください。")

    def _search(self):
        inventory, token, cached = self.inventory, self.token, self.reference
        if inventory is None:
            return

        def search(_progress):
            with self.completion.active_operation():
                result = asyncio.run(discover_reference(
                    inventory, cached, self.runtime_path,
                ))
                if result.reference is None:
                    return result, token
                new_token = save_reference(
                    self.management_root, inventory, result.reference.to_dict(), token,
                )
                return result, new_token

        self._start(search, self._searched, "取得元、ピッコマ、ゼブラックの順で公開巻情報を探索中…")

    def _searched(self, value):
        result, self.token = value
        self.candidates.clear()
        if result.reference is not None:
            self._update_reference(result.reference.to_dict())
        if result.candidates:
            self.candidates.addItem("作品候補を選ぶ")
            for candidate in result.candidates:
                text = (
                    f"{candidate.title} | {candidate.author or '著者未確認'} | {candidate.edition} | "
                    f"{candidate.evidence} | {candidate.url}"
                )
                self.candidates.addItem(text, candidate.url)
        self.candidates.setVisible(bool(result.candidates))
        self.status.setText(result.message)

    def _select_candidate(self, _index):
        if self.candidates.currentData():
            self.reference_url.setText(self.candidates.currentData())

    def _update_reference(self, reference):
        self.reference = reference
        if (self.draft.reference_evidence is not None
                and self.draft.reference_evidence != (reference or {}).get("evidence_digest")):
            self.draft = clear_automatic(self.draft)
        self._render_reference()
        self._render_plan()

    def _match(self):
        if self.reference is None or self.inventory is None:
            return
        try:
            reference = reference_from_data(self.reference)
        except FinalizationError as exc:
            self.status.setText(str(exc))
            return
        edition_confirmed = False
        if (not registered_reference(self.inventory, reference)
                and not (self.inventory.work.author and reference.author)):
            edition_confirmed = QMessageBox.question(
                self, "作品と版の確認",
                f"{reference.title} / {reference.author or '著者未確認'}\n\n"
                "取得済みの作品と同じ作品・同じ版であることを確認しましたか？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) == QMessageBox.StandardButton.Yes
            if not edition_confirmed:
                return
        self.draft, issues = match_reference(
            self.inventory, self.draft, reference, edition_confirmed=edition_confirmed,
        )
        self._render_plan()
        self.status.setText(
            f"{sum(item.basis != 'manual' for item in self.draft.boundaries)} 件の開始話を照合しました。"
            + ("未解決箇所を確認してください。" if issues else "巻のプレビューを確認してください。")
        )
        self.preview.appendPlainText("\n".join(issues))

    def _confirm_manual(self):
        draft = replace(
            self.draft,
            boundaries=tuple(replace(item, basis="manual") for item in self.draft.boundaries),
            last_episode_is_auto=False, unresolved_volumes=(), reference_evidence=None,
        )
        if not build_plan(self.inventory, draft).ready:
            self.status.setText("入力一覧で手動計画の開始話・最終収録話・除外を先に確定してください。")
            return
        unanswered = "、".join(f"第{value}巻" for value in self.draft.unresolved_volumes) or "なし"
        if QMessageBox.question(
            self, "手動計画の確認",
            f"照合できなかった巻: {unanswered}\n\n"
            "プレビューに表示された各巻の開始・終了と除外範囲を手動設定として確定しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            self.draft = draft
            self._render_plan()
            self.status.setText("プレビューの境界を手動計画として確定しました。")

    def _render_reference(self):
        if self.reference is None:
            self.reference_summary.hide()
            return
        data = self.reference
        is_piccoma = data.get("site", "piccoma") == "piccoma"
        self.reference_url.setText(str(data.get("url", "")))
        site = SITE_LABELS.get(data.get("site", "piccoma"), "")
        lines = [f"{site}｜{data.get('title', '')}　{data.get('author') or '著者未確認'}"]
        for item in data.get("ranges", []):
            number = item["volume"]
            label = f"第{number}巻" if number is not None else item["label"]
            if number is None and is_piccoma:
                label = f"別冊 {label}"
            lines.append(f"{label}　{item['start']['title']} ～ {item['end']['title']}")
        if not data.get("ranges"):
            lines.extend(f"{item['label']}" for item in data.get("books", []))
        lines.extend(data.get("issues", []))
        lines.extend(data.get("notices", []))
        self.reference_summary.setPlainText("\n".join(lines))
        self.reference_summary.show()

    def _choose_output(self):
        value = QFileDialog.getExistingDirectory(
            self, "完成品の出力ルート", self.output_root.text(),
        )
        if value:
            self.output_root.setText(value)

    def _frontmatter(self):
        from .frontmatter import FrontmatterDialog

        if self.frontmatter_button.isEnabled():
            FrontmatterDialog(self, _Worker).exec()
            self._ensure_output_name()

    def _prepare_bookwalker_frontmatter(self):
        from .bookwalker_frontmatter import BookWalkerPreparationDialog

        if self.bookwalker_frontmatter_button.isEnabled():
            dialog = BookWalkerPreparationDialog(self, _Worker)
            dialog.exec()
            self._ensure_output_name(reference=dialog.reference, authors=dialog.reviewed_authors)

    def _export_args(self):
        text = self.output_root.text().strip()
        if not text:
            raise FinalizationError("完成品の出力ルートを指定してください")
        return {
            "catalog": self.catalog_path, "watchlist": self.watchlist_path,
            "library": self.library_root, "management": self.management_root,
            "root": Path(text).absolute(),
        }

    def _generate(self):
        plan = self.plan
        if self.busy or self.requires_review or self.requires_reload or plan is None or not plan.ready:
            return
        if self.dirty:
            # Frontmatter export compares against the saved draft, including folder naming.
            # Persist this screen's edits with CAS before rebuilding the approved plan.
            def save(_progress):
                with self.completion.active_operation():
                    return save_draft(self.management_root, plan.inventory, plan.draft, self.token)
            def saved(token):
                self._saved(token)
                self._generate()
            self._start(save, saved, "生成前に巻設定を保存中…")
            return
        if self.use_frontmatter.isChecked():
            from screenshot_crawler.maintenance.volume_builder.frontmatter_review import (
                plan_frontmatter,
            )

            check = self._cancellable_check()
            self._start(lambda _progress: plan_frontmatter(self.management_root, plan, check=check),
                        self._confirm_generation, "確定した巻頭ページを確認中…")
        else:
            self._confirm_generation(plan)

    def _confirm_generation(self, plan):
        try:
            args = self._export_args()
            destination, _ = output_names(plan, args["root"])
            exists = destination.exists()
            previous = read_json(work_file(self.management_root, "finalization", self.work_key))
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return
        supplements = sum(volume.number is None for volume in plan.volumes)
        text = f"{destination}\n\n{len(plan.volumes)}冊を検証して公開します。"
        if supplements:
            text += f"（本編{len(plan.volumes) - supplements}巻・別冊{supplements}冊）"
        if plan.frontmatter is not None:
            for row in plan.frontmatter:
                text += f"\n第{row.number}巻　巻頭追加 {row.confirmed} 枚"
        if plan.omissions:
            text += f"\nプレビューで確認した {len(plan.omissions)} 件を除外します。"
        if exists:
            text += "\n同一の完成品は再利用し、変更がある場合は現在の完成品を退避します。"
        elif previous:
            old = Path(previous["output"])
            text += (f"\n前回の出力先：{old}\n"
                     + ("前回の完成品は退避し、新しい名前で生成します。" if old.exists() else
                        "前回の完成品は移動済みまたは不在です。バックアップ先には触れず、新たに生成します。"))
        if previous:
            text += "\n前回の生成記録は履歴として保持します。"
        if QMessageBox.question(
            self, "完成品生成の確認", text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        cancellation = self.cancel_event = Event()
        self._start(
            lambda progress: apply_export(
                plan, **args, replace_existing=bool(exists or previous), cancelled=cancellation.is_set,
                progress=progress,
                expected_generation=previous["operation"] if previous else None,
            ),
            self._exported, "完成品生成を開始中…",
        )

    def _recover(self):
        try:
            args = self._export_args()
        except FinalizationError as exc:
            self.status.setText(str(exc))
            return
        self._start(
            lambda _progress: recover_export(self.work_key, **args),
            self._exported, "公開状態を確認・復旧中…",
        )

    def _exported(self, result):
        status = {
            "generated": "生成・検証が完了しました。",
            "already_generated": "検証済みの完成品が既にあります。",
            "recovered": "公開状態を復旧しました。",
        }[result.status]
        self.status.setText(f"{status}\n{result.directory}\n{result.manifest}")

    def _cancel(self):
        if self.cancel_event is not None:
            self.cancel_event.set()
            self.status.setText("取り消しを要求しました。公開中の場合は確認まで待機します。")

    def _allow_discard(self):
        return not self.dirty or QMessageBox.question(
            self, "巻設定の変更", "未保存の巻設定を破棄しますか？",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) == QMessageBox.StandardButton.Discard

    def reject(self):
        if not self.busy and self._allow_discard():
            super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
        else:
            super().closeEvent(event)
