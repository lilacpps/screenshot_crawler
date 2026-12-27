"""Main window and optional GUI command for the local inventory viewer."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import subprocess
import sys
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStyle,
    QStyleOptionViewItem,
    QToolBar,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from screenshot_crawler.catalog import CatalogError, CatalogJobLockError
from screenshot_crawler.maintenance.bookwalker_quota import restore_bookwalker_quota
from screenshot_crawler.management.execution import (
    JobExecutionRequest,
    build_execution_request,
    execution_request_payload,
)
from screenshot_crawler.management.inventory import InventoryService
from screenshot_crawler.management.job_dispatch import DispatchEntry, JobDispatcher
from screenshot_crawler.management.schedule_requests import PreparedSchedule
from screenshot_crawler.management.schedule_store import ScheduleContext, ScheduleStore
from screenshot_crawler.management.scheduler import Scheduler

from .details import DetailPane
from .discovery_toggle import DiscoverySaveWorker, DiscoverySwitchDelegate, ToggleResult

# Kept as a module export for integrations that construct the legacy dialog;
# ordinary execution uses the compact QMessageBox confirmation below.
from .execution_dialog import ExecutionPreviewDialog  # noqa: F401
from .execution_monitor import ExecutionMonitor
from .jobs_page import JobsPage
from .model import (
    DISCOVERY_COLUMN,
    DISCOVERY_HELP,
    DISCOVERY_ROLE,
    ArchiveFilter,
    InventoryTreeModel,
    StatusFilter,
    ViewMode,
)
from .schedules_page import SchedulesPage
from .watchlist_editor import WatchlistEditorPage
from .work_archive import WorkArchiveSaveWorker
from .work_deletion import WorkDeletionDialog
from .work_finalization import WorkFinalizationDialog

LOGGER = logging.getLogger(__name__)


class _LoadSignals(QObject):
    succeeded = Signal(object)
    failed = Signal(str)


class _LoadWorker(QRunnable):
    def __init__(self, catalog_path: str, watchlist_path: str, runtime_path: str) -> None:
        super().__init__()
        self.catalog_path = catalog_path
        self.watchlist_path = watchlist_path
        self.runtime_path = runtime_path
        self.signals = _LoadSignals()

    @Slot()
    def run(self) -> None:
        try:
            snapshot = InventoryService().load(
                self.catalog_path,
                self.watchlist_path,
                runtime_path=self.runtime_path,
            )
        except Exception as exc:  # noqa: BLE001 - user-facing load diagnostic
            self.signals.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.signals.succeeded.emit(snapshot)


class _ExecutionSignals(QObject):
    succeeded = Signal(str)
    failed = Signal(str)


class _SchedulePrepareSignals(QObject):
    finished = Signal(object, object, object)


class _SchedulePrepareWorker(QRunnable):
    def __init__(self, entry: DispatchEntry, context: ScheduleContext) -> None:
        super().__init__()
        self.entry = entry
        self.context = context
        self.signals = _SchedulePrepareSignals()

    @Slot()
    def run(self) -> None:
        try:
            result = JobDispatcher.prepare(self.entry, self.context)
        except Exception as exc:  # noqa: BLE001 - relay failures to the supervision boundary
            result = exc
        self.signals.finished.emit(self.entry, self.context, result)


class _ExecutionWorker(QRunnable):
    """Run the existing CLI in a worker thread after GUI confirmation."""

    def __init__(self, request: JobExecutionRequest) -> None:
        super().__init__()
        self.request = request
        self.signals = _ExecutionSignals()

    @Slot()
    def run(self) -> None:
        try:
            if not self.request.selected_keys:
                raise ValueError("no Watchlist keys selected")
            command = [
                sys.executable,
                "-m",
                "screenshot_crawler.execution_worker",
                "--request-json",
                json.dumps(execution_request_payload(self.request), ensure_ascii=False),
            ]
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            output = completed.stdout + completed.stderr
            if completed.returncode != 0:
                raise RuntimeError(
                    f"execution failed (exit={completed.returncode}): {output.strip()}"
                )
            self.signals.succeeded.emit(output)
        except Exception as exc:  # noqa: BLE001 - user-facing worker boundary
            self.signals.failed.emit(str(exc) or type(exc).__name__)



class InventoryTreeView(QTreeView):
    """Emit node activation separately from checkbox toggling."""

    nodeClicked = Signal(object)
    sortRequested = Signal(int, object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checkbox_press = False

    def mousePressEvent(self, event: Any) -> None:
        index = self.indexAt(event.position().toPoint())
        self._checkbox_press = self._in_checkbox(index, event.position().toPoint())
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:
        index = self.indexAt(event.position().toPoint())
        super().mouseReleaseEvent(event)
        if not self._checkbox_press and index.isValid():
            self.nodeClicked.emit(index)
        self._checkbox_press = False

    def _in_checkbox(self, index: Any, point: Any) -> bool:
        if not index.isValid():
            return False
        if index.column() == DISCOVERY_COLUMN:
            return (index.data(DISCOVERY_ROLE) is not None
                    and DiscoverySwitchDelegate.switch_rect(self.visualRect(index)).contains(point))
        if index.column() != 0:
            return False
        option = QStyleOptionViewItem()
        # ``initStyleOption`` belongs to QStyledItemDelegate.  QTreeView has
        # no compatible two-argument overload on supported Qt versions, so
        # obtain the actual delegate option before asking the style for the
        # check-indicator hit rectangle.
        delegate = self.itemDelegateForIndex(index)
        delegate.initStyleOption(option, index)
        option.rect = self.visualRect(index)
        rect = self.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, self)
        return rect.contains(point)

    def sortByColumn(self, column: int, order: Qt.SortOrder) -> None:
        self.sortRequested.emit(column, order)


class MainWindow(QMainWindow):
    """Inventory browser with explicit Watchlist editing and selected execution.

    ``auto_load=False`` is useful for tests and for callers that already have
    a snapshot.  ``set_snapshot`` never writes any of the input files.
    """

    def __init__(
        self,
        catalog_path: str | Path,
        watchlist_path: str | Path,
        runtime_path: str | Path = "crawler.yaml",
        *,
        auto_load: bool = True,
        management_path: str | Path = "output/management/management.sqlite",
        finalized_output: str | Path = "output/Books-finalized",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.catalog_path = str(catalog_path)
        self.watchlist_path = str(watchlist_path)
        self.runtime_path = str(runtime_path)
        self.management_path = str(management_path)
        self.finalized_output = Path(finalized_output)
        self._closed = False
        self._closing = False
        self._loading = False
        self._inventory_stale = False
        self._discovery_save_worker = None
        self._archive_save_worker = None
        self._discovery_refresh = False
        self._discovery_notice = ""
        self._discovery_controls_state = None
        self._reload_again = False
        self._worker: _LoadWorker | None = None
        self._job_store = None
        self._job_controller = None
        self._dispatcher: JobDispatcher | None = None
        self._preparing_schedule = False
        self._jobs_page: JobsPage | None = None
        self._schedules_page: SchedulesPage | None = None
        self._rerun_original_id: str | None = None
        self._pending_rerun: tuple[str, frozenset[str], str] | None = None
        self._pending_editor_full: str | None = None
        self._pending_work_full: tuple | None = None
        self._work_editor = None
        self._work_deletion_dialog: WorkDeletionDialog | None = None
        self._work_finalization_dialog: WorkFinalizationDialog | None = None
        self._registration_editor = None
        self._session_job_ids: list[str] = []
        self._monitor_followed_active_id: str | None = None
        self._initial_expand_done = False
        self.thread_pool = QThreadPool.globalInstance()
        self._job_poll_timer = QTimer(self)
        self._job_poll_timer.setInterval(500)
        self._job_poll_timer.timeout.connect(self._poll_jobs)
        self._schedule_timer = QTimer(self)
        self._schedule_timer.setInterval(5_000)
        self._schedule_timer.timeout.connect(self._schedule_tick)
        # Keep the model owned by the window.  This gives Qt a GUI-thread
        # lifetime for all model resets while a worker may still be delivering
        # its queued load result.
        self.model = InventoryTreeModel(parent=self)
        self.model.discovery_guard = self._discovery_block_reason
        self.model.discoveryToggleRequested.connect(self._toggle_discovery)
        self.tree = InventoryTreeView()
        self.tree.setModel(self.model)
        self.tree.setAlternatingRowColors(True)
        # Route header sorting through MainWindow so reset notifications can
        # restore expansion and the stable focused node.  QTreeView's native
        # sorting path can call QAbstractItemModel.sort() directly, bypassing
        # that restoration logic.
        self.tree.setSortingEnabled(False)
        self.tree.header().setSectionsClickable(True)
        self.tree.header().setSortIndicatorShown(True)
        self.tree.header().sortIndicatorChanged.connect(self._on_sort_requested)
        self.tree.setUniformRowHeights(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_archive_context_menu)
        self.tree.setColumnWidth(0, 300)
        self.tree.setItemDelegateForColumn(DISCOVERY_COLUMN, DiscoverySwitchDelegate(self.tree))
        self.tree.setColumnWidth(DISCOVERY_COLUMN, 132)
        # Keep existing logical column identities for sort/count integrations.
        self.tree.header().moveSection(DISCOVERY_COLUMN, 1)
        for column, width in ((1, 120), (2, 90), (3, 100), (4, 100), (5, 120), (6, 145), (7, 90), (8, 80), (9, 100)):
            self.tree.setColumnWidth(column, width)
        self.tree.nodeClicked.connect(self._on_tree_clicked)
        self.tree.sortRequested.connect(self._on_sort_requested)
        self.detail = DetailPane(self)
        self.detail_pane = self.detail
        self.model.focusNodeChanged.connect(self._on_focus_changed)
        self.model.checkedKeysChanged.connect(self._on_checked_changed)
        self.model.selectionRemoved.connect(self._on_selection_removed)
        self.detail.set_snapshot(None)
        self.detail.keySelected.connect(self._focus_key_from_detail)
        self._build_ui()
        self._discovery_controls_timer = QTimer(self)
        self._discovery_controls_timer.setInterval(250)
        self._discovery_controls_timer.timeout.connect(self._refresh_discovery_controls)
        self._discovery_controls_timer.start()
        self.resize(1400, 850)
        self.setMinimumSize(980, max(600, self.minimumHeight()))
        if auto_load:
            QTimer.singleShot(0, self._start_scheduler_session)
            self.reload()

    def _build_ui(self) -> None:
        self.setWindowTitle("Screenshot Crawler — 作品管理")
        root = QWidget(self)
        root_layout = QVBoxLayout(root)
        stop_controls = QHBoxLayout()
        stop_controls.addStretch()
        self.safe_stop_button = QPushButton("安全停止")
        self.safe_stop_button.setObjectName("safe_stop_button")
        self.safe_stop_button.setStyleSheet(
            "QPushButton { background:#b42318; color:white; font-weight:bold; padding:6px 18px; }"
            "QPushButton:disabled { background:#ddd; color:#777; }"
        )
        self.safe_stop_button.setToolTip("実行中のジョブを次の安全な区切りで停止します。後続の予約は継続します。")
        self.safe_stop_button.setEnabled(False)
        self.safe_stop_button.clicked.connect(self._request_job_stop)
        stop_controls.addWidget(self.safe_stop_button)
        root_layout.addLayout(stop_controls)
        upper = QWidget(root)
        outer = QVBoxLayout(upper)
        outer.setContentsMargins(0, 0, 0, 0)

        paths = QHBoxLayout()
        paths.addWidget(QLabel("Catalog"))
        self.catalog_edit = QLineEdit(self.catalog_path)
        self.catalog_edit.setReadOnly(True)
        paths.addWidget(self.catalog_edit, 2)
        self.catalog_browse = QPushButton("参照")
        self.catalog_browse.clicked.connect(self._choose_catalog)
        paths.addWidget(self.catalog_browse)
        self.bookwalker_quota_button = QPushButton("BookWalker quota回復")
        self.bookwalker_quota_button.setObjectName("bookwalker_quota_button")
        self.bookwalker_quota_button.setToolTip("選択中のCatalogでBookWalkerのローカル枠を1枠回復")
        self.bookwalker_quota_button.clicked.connect(self._restore_bookwalker_quota)
        paths.addWidget(self.bookwalker_quota_button)
        paths.addWidget(QLabel("Watchlist"))
        self.watchlist_edit = QLineEdit(self.watchlist_path)
        self.watchlist_edit.setReadOnly(True)
        paths.addWidget(self.watchlist_edit, 2)
        self.watchlist_browse = QPushButton("参照")
        self.watchlist_browse.clicked.connect(self._choose_watchlist)
        paths.addWidget(self.watchlist_browse)
        paths.addWidget(QLabel("Runtime"))
        self.runtime_edit = QLineEdit(self.runtime_path)
        self.runtime_edit.setReadOnly(True)
        paths.addWidget(self.runtime_edit, 1)
        self.runtime_browse = QPushButton("参照")
        self.runtime_browse.clicked.connect(self._choose_runtime)
        paths.addWidget(self.runtime_browse)
        self._path_controls = (self.catalog_browse, self.watchlist_browse, self.runtime_browse)
        outer.addLayout(paths)

        toolbar = QToolBar()
        toolbar.setMovable(False)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("サイト別", ViewMode.SITE)
        self.mode_combo.addItem("作品別", ViewMode.WORK)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        toolbar.addWidget(QLabel("並び: "))
        toolbar.addWidget(self.mode_combo)
        toolbar.addSeparator()
        toolbar.addWidget(QLabel("表示: "))
        self.archive_combo = QComboBox()
        self.archive_combo.setObjectName("archive_filter")
        for label, value in (("通常", ArchiveFilter.NORMAL), ("アーカイブ済み", ArchiveFilter.ARCHIVED),
                             ("すべて", ArchiveFilter.ALL)):
            self.archive_combo.addItem(label, value)
        self.archive_combo.currentIndexChanged.connect(self._on_archive_filter_changed)
        toolbar.addWidget(self.archive_combo)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("作品名 / label / key / site を検索")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._on_search_changed)
        toolbar.addWidget(self.search_edit)
        self.filter_combo = QComboBox()
        filters = (
            ("すべて", StatusFilter.ALL),
            ("直取候補あり", StatusFilter.DIRECT),
            ("Quota候補あり", StatusFilter.QUOTA),
            ("未取得あり", StatusFilter.UNFINISHED),
            ("要確認", StatusFilter.REVIEW),
            ("担当外あり", StatusFilter.OUT_OF_SCOPE),
        )
        for label, value in filters:
            self.filter_combo.addItem(label, value)
        self.filter_combo.currentIndexChanged.connect(self._on_filter_changed)
        toolbar.addWidget(QLabel("取得状態: "))
        toolbar.addWidget(self.filter_combo)
        self.reload_button = QPushButton("再読込")
        self.reload_button.clicked.connect(self.reload)
        toolbar.addWidget(self.reload_button)
        self.jobs_button = QPushButton("ジョブ")
        self.jobs_button.setObjectName("jobs_button")
        self.jobs_button.clicked.connect(self._open_jobs)
        toolbar.addWidget(self.jobs_button)
        self.schedules_button = QPushButton("スケジュール")
        self.schedules_button.setObjectName("schedules_button")
        self.schedules_button.clicked.connect(self._open_schedules)
        toolbar.addWidget(self.schedules_button)
        self.watchlist_button = QPushButton("Watchlist管理")
        self.watchlist_button.setObjectName("watchlist_button")
        self.watchlist_button.setToolTip("Watchlistの基本項目・scope・archive_orderを編集")
        self.watchlist_button.clicked.connect(self._open_watchlist_editor)
        toolbar.addWidget(self.watchlist_button)
        self.work_editor_button = QPushButton("新規登録・範囲・置換")
        self.work_editor_button.clicked.connect(self._open_work_editor)
        toolbar.addWidget(self.work_editor_button)
        self.url_registration_button = QPushButton("URLから登録")
        self.url_registration_button.clicked.connect(self._open_url_registration)
        toolbar.addWidget(self.url_registration_button)
        self.catalog_repair_button = QPushButton("Catalog修復")
        self.catalog_repair_button.clicked.connect(self._open_catalog_repair)
        toolbar.addWidget(self.catalog_repair_button)
        self.expand_button = QPushButton("全展開")
        self.expand_button.clicked.connect(self.tree.expandAll)
        toolbar.addWidget(self.expand_button)
        self.collapse_button = QPushButton("全折畳")
        self.collapse_button.clicked.connect(self.tree.collapseAll)
        toolbar.addWidget(self.collapse_button)
        toolbar.addWidget(QLabel("  Catalog 閲覧 / Watchlist 編集"))
        outer.addWidget(toolbar)
        self.discovery_help = QLabel(
            DISCOVERY_HELP + " 切り替えると即保存します。待機中ジョブは設定変更で停止する場合があります。"
        )
        self.discovery_help.setWordWrap(True)
        outer.addWidget(self.discovery_help)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.tree)
        splitter.addWidget(self.detail)
        splitter.setStretchFactor(0, 7)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([960, 420])
        outer.addWidget(splitter, 1)

        bottom = QHBoxLayout()
        self.selection_label = QLabel("0 key選択中")
        bottom.addWidget(self.selection_label)
        self.clear_selection_button = QPushButton("選択解除")
        self.clear_selection_button.clicked.connect(self._clear_selection)
        bottom.addWidget(self.clear_selection_button)
        self.discover_mode_combo = QComboBox()
        self.discover_mode_combo.setObjectName("discover_mode_combo")
        self.discover_mode_combo.addItem("Discover Full", "full")
        self.discover_mode_combo.addItem("Discover Incremental", "incremental")
        self.discover_mode_combo.setToolTip("Discoverのモード")
        bottom.addWidget(self.discover_mode_combo)
        bottom.addWidget(QLabel("最大件数/サイト:"))
        self.execution_limit_spin = QSpinBox()
        self.execution_limit_spin.setObjectName("execution_limit_spin")
        self.execution_limit_spin.setRange(0, 1_000_000)
        self.execution_limit_spin.setSpecialValueText("無制限")
        self.execution_limit_spin.setToolTip(
            "サイトごとの上限。Batchは取得スロット、Grant-onlyは試行数。0は無制限"
        )
        bottom.addWidget(self.execution_limit_spin)
        grant_settings = QHBoxLayout()
        grant_settings.addWidget(QLabel("Grant-only共通:"))
        self.grant_resource_combo = QComboBox()
        self.grant_resource_combo.setObjectName("grant_resource_combo")
        self.grant_resource_combo.addItem("all", "all")
        self.grant_resource_combo.setToolTip(
            "Grant-onlyの全サイト共通Resource。Batch Runには適用しません"
        )
        self.grant_resource_combo.currentIndexChanged.connect(self._on_common_resource_changed)
        grant_settings.addWidget(self.grant_resource_combo)
        self.site_resource_toggle = QToolButton()
        self.site_resource_toggle.setObjectName("site_resource_toggle")
        self.site_resource_toggle.setCheckable(True)
        self.site_resource_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.site_resource_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.site_resource_toggle.setText("サイト別")
        self.site_resource_toggle.setToolTip(
            "展開してGrant-only Resourceをサイト別に上書き。折りたたんでも指定は保持します"
        )
        self.site_resource_toggle.setEnabled(False)
        self.site_resource_toggle.toggled.connect(self._toggle_site_resources)
        grant_settings.addWidget(self.site_resource_toggle)
        grant_settings.addStretch(1)
        self.site_resource_controls = QWidget()
        self.site_resource_layout = QHBoxLayout(self.site_resource_controls)
        self.site_resource_layout.setContentsMargins(0, 0, 0, 0)
        self.site_resource_scroll = QScrollArea()
        self.site_resource_scroll.setWidgetResizable(True)
        self.site_resource_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.site_resource_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.site_resource_scroll.setWidget(self.site_resource_controls)
        self.site_resource_scroll.setMinimumWidth(180)
        self.site_resource_scroll.setFixedHeight(42)
        self.site_resource_scroll.setToolTip("選択中サイトごとのGrant-only Resource（横スクロール可）")
        self.site_resource_scroll.hide()
        bottom.addStretch(1)
        self.discover_button = QPushButton("Discover")
        self.discover_button.setObjectName("discover_button")
        self.discover_button.setToolTip("選択keyをDiscover")
        self.discover_button.clicked.connect(lambda: self._show_execution_preview("discover"))
        bottom.addWidget(self.discover_button)
        self.batch_run_button = QPushButton("Batch Run")
        self.batch_run_button.setObjectName("batch_run_button")
        self.batch_run_button.setToolTip(
            "選択keyをBatch実行。ピッコマでは利用可能な無料チケットを使うことがあります。"
        )
        self.batch_run_button.clicked.connect(lambda: self._show_execution_preview("batch"))
        bottom.addWidget(self.batch_run_button)
        self.grant_only_button = QPushButton("Grant-only")
        self.grant_only_button.setObjectName("grant-only_button")
        self.grant_only_button.setToolTip("選択keyのGrant-only（権利消費の可能性あり）")
        self.grant_only_button.clicked.connect(lambda: self._show_execution_preview("grant_only"))
        bottom.addWidget(self.grant_only_button)
        for button in (self.discover_button, self.batch_run_button, self.grant_only_button):
            button.setEnabled(False)
        outer.addLayout(bottom)
        outer.addLayout(grant_settings)
        outer.addWidget(self.site_resource_scroll)
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color:#a33; padding:3px;")
        outer.addWidget(self.error_label)
        vertical = QSplitter(Qt.Orientation.Vertical)
        vertical.setObjectName("execution_vertical_splitter")
        # Keep the existing inventory/detail content intact while allowing its
        # viewport to shrink when the user gives the lower monitor more room.
        upper_scroll = QScrollArea()
        upper_scroll.setObjectName("execution_upper_scroll")
        upper_scroll.setFrameShape(QFrame.Shape.NoFrame)
        upper_scroll.setWidgetResizable(True)
        upper_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        upper_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        upper_scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        upper_scroll.setMinimumSize(0, 0)
        upper.setMinimumHeight(upper.minimumSizeHint().height())
        upper_scroll.setWidget(upper)
        vertical.addWidget(upper_scroll)
        vertical.setCollapsible(0, False)
        # Keep the monitor heading reachable when the user drags the handle;
        # its own toggle hides the body while retaining the lower-pane header.
        self.execution_monitor = ExecutionMonitor(parent=self)
        self.execution_monitor.setMinimumHeight(26)
        vertical.addWidget(self.execution_monitor)
        vertical.setCollapsible(1, False)
        vertical.setStretchFactor(0, 1)
        vertical.setStretchFactor(1, 0)
        vertical.setSizes([620, 230])
        root_layout.addWidget(vertical)
        self.setCentralWidget(root)
        # The upper content keeps its existing minimum inside the scroll area;
        # only the viewport participates in the window minimum.
        self.setMinimumHeight(600)
        self.statusBar().showMessage("読み込み待ち")

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        splitter = self.findChild(QSplitter, "execution_vertical_splitter")
        if splitter is None:
            return
        upper_scroll = splitter.widget(0)
        monitor = splitter.widget(1)
        if upper_scroll is None or monitor is None:
            return
        # Do not reset a user's splitter ratio during ordinary resize/poll.
        # The content widget keeps its original minimum and QScrollArea makes
        # the upper controls reachable when its viewport is shorter.
        upper = upper_scroll.widget() if isinstance(upper_scroll, QScrollArea) else upper_scroll
        if upper is not None:
            hint = upper.minimumSizeHint().height()
            if upper.minimumHeight() < hint:
                upper.setMinimumHeight(hint)

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        # QScrollArea may recalculate the child geometry after the first
        # polish pass; apply the populated content minimum once that pass is
        # complete so the viewport scrolls instead of squeezing the content.
        QTimer.singleShot(0, self._sync_upper_geometry_minimum)

    # --- loading ---------------------------------------------------------------

    def _discovery_busy(self) -> bool:
        return (self._discovery_save_worker is not None or self._archive_save_worker is not None
                or (self._work_deletion_dialog is not None and self._work_deletion_dialog.busy)
                or self._discovery_refresh)

    def _archive_context_menu(self, index):
        node = self.model.node_for_index(index)
        if node is None or self.model.snapshot is None:
            return None
        if node.kind == "key" and node.key_identity:
            entry = self.model.key_inventory(node.key_identity)
            if entry is None or entry.target is None:
                return None
            target = entry.target
            menu = QMenu(self)
            action = menu.addAction("このkeyを削除…")
            action.setObjectName("delete_key_action")
            reason = self._discovery_block_reason()
            action.setEnabled(not reason and not self._discovery_busy())
            action.setToolTip(reason or "このkeyのZIPを退避し、登録と取得履歴を削除します")
            action.triggered.connect(lambda: self._open_work_deletion(target.work_key, target_key=target.key))
            return menu
        if node.kind != "work":
            return None
        archived = node.work_key in self.model.snapshot.archived_work_keys
        menu = QMenu(self)
        action = menu.addAction("通常に戻す（全サイト共通）" if archived
                                else "作品をアーカイブする（全サイト共通）")
        action.setObjectName("restore_work_action" if archived else "archive_work_action")
        reason = self._discovery_block_reason()
        action.setEnabled(not reason)
        action.setToolTip(reason or "同じwork_keyの全登録に適用します。Discovery設定は変わりません。")
        action.triggered.connect(lambda: self._set_work_archived(node.work_key, not archived))
        delete_action = menu.addAction("作品を削除…")
        delete_action.setObjectName("delete_work_action")
        delete_action.setEnabled(not reason and not self._discovery_busy())
        delete_action.setToolTip(reason or "ZIP/statusを退避して、このWorkの登録を完全削除します")
        delete_action.triggered.connect(lambda: self._open_work_deletion(node.work_key))
        finalization = menu.addAction("作品の終了処理")
        finalization.setObjectName("finalize_work_action")
        finalization.setEnabled(not reason)
        finalization.setToolTip(reason or "巻の範囲を確認して完成品を生成します。")
        finalization.triggered.connect(lambda: self._open_work_finalization(node.work_key))
        return menu

    def _open_work_finalization(self, work_key: str) -> None:
        if self._work_finalization_dialog is not None:
            self._work_finalization_dialog.raise_()
            return
        reason = self._discovery_block_reason()
        if reason:
            self.error_label.setText(reason)
            return
        dialog = WorkFinalizationDialog(
            work_key, catalog_path=Path(self.catalog_path), watchlist_path=Path(self.watchlist_path),
            library_root=Path("output/Books"), management_root=Path(self.management_path).parent,
            runtime_path=Path(self.runtime_path), output_root=self.finalized_output, parent=self,
        )
        self._work_finalization_dialog = dialog
        dialog.finished.connect(lambda _: self._close_work_finalization(dialog))
        dialog.open()

    def _close_work_finalization(self, dialog: WorkFinalizationDialog) -> None:
        self._work_finalization_dialog = None
        if dialog.archive_committed:
            self.reload()
        dialog.deleteLater()

    def _show_archive_context_menu(self, position) -> None:
        menu = self._archive_context_menu(self.tree.indexAt(position))
        if menu is not None:
            menu.exec(self.tree.viewport().mapToGlobal(position))
            menu.deleteLater()

    def _set_work_archived(self, work_key: str, archived: bool) -> None:
        reason = self._discovery_block_reason()
        snapshot = self.model.snapshot
        if reason or snapshot is None or not any(key.work_key == work_key for key in snapshot.keys):
            self.error_label.setText(reason or "作品が見つかりません。再読込してください")
            return
        if (work_key in snapshot.archived_work_keys) == archived:
            return
        worker = WorkArchiveSaveWorker(
            self.watchlist_path, work_key, archived, snapshot.watchlist_revision,
            self.catalog_path,
        )
        self._archive_save_worker = worker
        self._discovery_notice = ""
        self.error_label.clear()
        worker.signals.succeeded.connect(self._archive_saved, Qt.ConnectionType.QueuedConnection)
        worker.signals.failed.connect(self._archive_save_failed, Qt.ConnectionType.QueuedConnection)
        self._refresh_discovery_controls()
        title = next(key.title or key.label for key in snapshot.keys if key.work_key == work_key)
        self.statusBar().showMessage(f"{title}: アーカイブ設定を保存中…")
        self.thread_pool.start(worker)

    def _open_work_deletion(self, work_key: str, *, target_key: str | None = None) -> None:
        reason = self._discovery_block_reason()
        if reason:
            self.error_label.setText(reason)
            return
        if self._work_deletion_dialog is not None and self._work_deletion_dialog.isVisible():
            self._work_deletion_dialog.raise_()
            self._work_deletion_dialog.activateWindow()
            return
        dialog = WorkDeletionDialog(
            work_key,
            target_key=target_key,
            catalog_path=Path(self.catalog_path),
            watchlist_path=Path(self.watchlist_path),
            management_paths=(Path(self.management_path),),
            library_root=Path("output/Books"),
            status_root=Path("output/crawl-status"),
            trash_root=Path("output/trash/work-deletion"),
            parent=self,
        )
        self._work_deletion_dialog = dialog
        dialog.completed.connect(self._work_deletion_completed, Qt.ConnectionType.QueuedConnection)
        dialog.finished.connect(
            lambda _result, current=dialog: self._work_deletion_dialog_finished(current),
            Qt.ConnectionType.QueuedConnection,
        )
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    @Slot(object)
    def _work_deletion_completed(self, result: object) -> None:
        status = getattr(result, "status", "UNKNOWN")
        if status == "DONE":
            self.statusBar().showMessage("削除が完了しました。再読込しています…")
            self.reload()
        else:
            self.error_label.setText(f"作品削除結果: {status}")

    def _work_deletion_dialog_finished(self, dialog: WorkDeletionDialog) -> None:
        if not dialog.thread_pool.waitForDone(0):
            QTimer.singleShot(10, dialog, lambda: self._work_deletion_dialog_finished(dialog))
            return
        if self._work_deletion_dialog is dialog:
            self._work_deletion_dialog = None
            self._refresh_discovery_controls()
        dialog.deleteLater()

    @Slot(object)
    def _archive_saved(self, document) -> None:
        worker = self._archive_save_worker
        self._archive_save_worker = None
        self._discovery_refresh = True
        snapshot = replace(self.model.snapshot, archived_work_keys=frozenset(document.archived_work_keys),
                           watchlist_revision=document.revision)
        self.set_snapshot(snapshot)
        title = next(key.title or key.label for key in snapshot.keys if key.work_key == worker.work_key)
        self._discovery_notice = (f"{title}をアーカイブしました" if worker.archived
                                  else f"{title}を通常に戻しました。元ZIPの保管場所を確認してください。")
        try:
            self._sync_discovery_editors(snapshot)
        except Exception as exc:  # noqa: BLE001 - the save already committed
            self.error_label.setText(f"保存済み・編集画面の更新失敗: {exc}")
        self._reload_again = False
        self.reload()

    @Slot(str)
    def _archive_save_failed(self, message: str) -> None:
        self._archive_save_worker = None
        self._inventory_stale = True
        self._reload_again = False
        self.error_label.setText("保存できませんでした。再読込して確認してください: " + message)
        self.statusBar().showMessage("アーカイブ設定の保存失敗（自動再試行なし）")
        self._refresh_discovery_controls()

    def _registration_open(self) -> bool:
        editor = getattr(self, "_registration_editor", None)
        return editor is not None and editor.isVisible()

    def _active_job_block_reason(self, *, allow_active: bool = False) -> str:
        controller = self._job_controller
        if controller is not None and (
            (controller.active_job_id is not None and not allow_active)
            or getattr(controller, "orphaned_live_worker", False)
            or getattr(controller, "supervision_error", False)
        ):
            return "実行中、または終了未確認のJobがあります"
        return ""

    def _discovery_block_reason(self, *, allow_active: bool = False) -> str:
        if self._registration_open():
            return "URL登録の編集を完了または閉じてください"
        if self._closed or self._discovery_busy():
            return "Watchlistを保存・再読込中です"
        if self._loading or self._inventory_stale:
            return "最新の一覧を再読込してから変更してください"
        snapshot = self.model.snapshot
        if (snapshot is None or not snapshot.watchlist_revision
                or Path(snapshot.watchlist_path).resolve() != Path(self.watchlist_path).resolve()
                or Path(snapshot.catalog_path).resolve() != Path(self.catalog_path).resolve()):
            return "現在の入力ファイルを再読込してから変更してください"
        job_reason = self._active_job_block_reason(allow_active=allow_active)
        if job_reason:
            return job_reason
        editor = getattr(self, "_watchlist_editor", None)
        if editor is not None and not getattr(editor, "_closed", False):
            if getattr(editor, "_dirty", False):
                return "Watchlist管理の未保存変更を保存または破棄してください"
            if getattr(editor, "_busy", lambda: False)():
                return "Watchlist管理の処理完了を待ってください"
        editor = self._work_editor
        if editor is not None:
            if getattr(editor, "dirty", False):
                return "作品編集の未保存変更を保存または破棄してください"
            if getattr(editor, "task", None) is not None:
                return "作品編集の処理完了を待ってください"
        return ""

    def _execution_context(self) -> ScheduleContext | None:
        snapshot = self.model.snapshot
        if (self._loading or self._inventory_stale or snapshot is None
                or Path(snapshot.catalog_path).resolve() != Path(self.catalog_path).resolve()
                or Path(snapshot.watchlist_path).resolve() != Path(self.watchlist_path).resolve()):
            return None
        return ScheduleContext(
            snapshot.catalog_path, snapshot.watchlist_path, self.runtime_path,
            ".env", "output/batch", "output/Books", "output/metrics",
        )

    def _job_block_reason(self, *, allow_active: bool = False) -> str:
        if self._closing or self._closed:
            return "GUI is closing"
        if (QApplication.activeModalWidget() is not None
                or self._work_deletion_dialog is not None or self._work_finalization_dialog is not None):
            return "Waiting for the open dialog"
        return self._discovery_block_reason(allow_active=allow_active)

    def _refresh_discovery_controls(self) -> None:
        if self._closed:
            return
        busy = self._discovery_busy()
        controller = self._job_controller
        active = controller is not None and controller.active_job_id is not None
        state = (busy, self._loading, active, self._discovery_block_reason(), self.model.discovery_pending_key)
        if state == self._discovery_controls_state:
            return
        self._discovery_controls_state = state
        for control in (*self._path_controls, self.reload_button):
            control.setEnabled(not busy and not self._loading)
        self.watchlist_button.setEnabled(not busy)
        self.work_editor_button.setEnabled(not busy)
        self.url_registration_button.setEnabled(not busy)
        registration = getattr(self, "_registration_editor", None)
        if registration is not None:
            registration.set_active_job(active or busy or bool(controller and (
                getattr(controller, "orphaned_live_worker", False) or getattr(controller, "supervision_error", False))))
        for editor in (getattr(self, "_watchlist_editor", None), self._work_editor):
            if editor is not None and not getattr(editor, "_closed", False):
                editor.set_active_job(active or busy)
        if self._jobs_page is not None:
            self._jobs_page.set_start_blocked(busy or self._registration_open())
        self._on_checked_changed(self.model.selected_keys)
        self.tree.viewport().update()

    @Slot(str, bool)
    def _toggle_discovery(self, key: str, enabled: bool) -> None:
        reason = self._discovery_block_reason()
        target = self.model.key_inventory(key)
        if reason or target is None or target.target is None:
            self.error_label.setText(reason or "Watchlist項目が見つかりません。再読込してください")
            return
        if target.work_key in self.model.snapshot.archived_work_keys:
            self.error_label.setText("アーカイブを解除してからDiscovery設定を変更してください。")
            return
        if target.target.enabled == enabled:
            return
        snapshot = self.model.snapshot
        worker = DiscoverySaveWorker(snapshot.watchlist_path, key, enabled, snapshot.watchlist_revision)
        self._discovery_save_worker = worker
        self.model.discovery_pending_key = key
        self._discovery_notice = ""
        self.error_label.clear()
        worker.signals.succeeded.connect(self._discovery_saved, Qt.ConnectionType.QueuedConnection)
        worker.signals.failed.connect(self._discovery_save_failed, Qt.ConnectionType.QueuedConnection)
        worker.signals.savedButUnverified.connect(self._discovery_saved_unverified, Qt.ConnectionType.QueuedConnection)
        self._refresh_discovery_controls()
        self.statusBar().showMessage(f"{key}: Discovery設定を保存中…")
        self.thread_pool.start(worker)

    def _sync_discovery_editors(self, snapshot) -> None:
        targets = tuple(key.target for key in snapshot.keys if key.target is not None)
        for editor in (getattr(self, "_watchlist_editor", None), self._work_editor):
            if editor is not None and not getattr(editor, "_closed", False):
                editor.accept_watchlist_update(targets, snapshot.watchlist_revision, snapshot)

    @Slot(object)
    def _discovery_saved(self, result: ToggleResult) -> None:
        self._discovery_save_worker = None
        self._discovery_refresh = True
        self.model.discovery_pending_key = None
        saved = {target.key: target for target in result.targets}
        snapshot = replace(
            self.model.snapshot,
            keys=tuple(replace(key, target=saved[key.identity]) if key.identity in saved else key
                       for key in self.model.snapshot.keys),
            watchlist_revision=result.revision,
        )
        self.set_snapshot(snapshot)
        self._discovery_notice = f"{result.key}: Discovery設定を保存しました"
        try:
            self._sync_discovery_editors(snapshot)
        except Exception as exc:  # noqa: BLE001 - saving already committed
            self.error_label.setText(f"保存済み・編集画面の更新失敗: {exc}")
        self._reload_again = False
        self.reload()

    @Slot(str)
    def _discovery_saved_unverified(self, message: str) -> None:
        """The mutation committed but its subsequent read failed."""
        worker = self._discovery_save_worker
        key, enabled = worker.key, worker.enabled
        self._discovery_save_worker = None
        self._discovery_refresh = True
        self.model.discovery_pending_key = None
        snapshot = self.model.snapshot
        self.set_snapshot(replace(
            snapshot,
            keys=tuple(replace(row, target=replace(row.target, enabled=enabled))
                       if row.identity == key else row for row in snapshot.keys),
            watchlist_revision=None,
        ))
        self._discovery_notice = f"{key}: 保存済み。保存後の確認失敗から再読込しました"
        self.error_label.setText("Discovery設定は保存済み・保存後の確認失敗: " + message)
        self._reload_again = False
        self.reload()

    @Slot(str)
    def _discovery_save_failed(self, message: str) -> None:
        self._discovery_save_worker = None
        self.model.discovery_pending_key = None
        self._inventory_stale = True
        self._reload_again = False
        self.error_label.setText("保存できませんでした。再読込して確認してください: " + message)
        self.statusBar().showMessage("Discovery設定の保存失敗（自動再試行なし）")
        self._refresh_discovery_controls()

    def _invalidate_watchlist_editor_for_path_change(self) -> bool:
        registration = getattr(self, "_registration_editor", None)
        if registration is not None:
            if registration.task is not None or not registration._discard():
                return False
            registration.dirty = False
            registration.close()
            self._registration_editor = None
        if self._discovery_busy():
            self.statusBar().showMessage("Watchlistの保存・再読込完了を待ってください")
            return False
        work_editor = self._work_editor
        if work_editor is not None:
            if work_editor.task is not None or not work_editor._discard():
                return False
            work_editor.dirty = False
            work_editor.close()
            self._work_editor = None
        self._pending_work_full = None
        editor = getattr(self, "_watchlist_editor", None)
        if editor is None:
            return True
        if editor._busy():
            self.statusBar().showMessage("Watchlist editor operation is running; finish it before changing paths")
            return False
        if editor._dirty:
            answer = QMessageBox.question(
                self,
                "Close Watchlist editor",
                "Discard unsaved Watchlist edits before changing the active path pair?",
                QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Discard:
                return False
            editor._dirty = False
        editor.close()
        self._watchlist_editor = None
        return True

    def _choose_catalog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Catalog v7を選択", self.catalog_path, "SQLite (*.sqlite *.db);;All files (*)")
        if path:
            if not self._invalidate_watchlist_editor_for_path_change():
                return
            self.catalog_path = path
            self.catalog_edit.setText(path)

    def _choose_watchlist(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Watchlistを選択", self.watchlist_path, "YAML (*.yaml *.yml);;All files (*)")
        if path:
            if not self._invalidate_watchlist_editor_for_path_change():
                return
            self.watchlist_path = path
            self.watchlist_edit.setText(path)

    def _restore_bookwalker_quota(self) -> None:
        title = self.bookwalker_quota_button.text()
        reason = self._active_job_block_reason()
        if reason:
            QMessageBox.warning(self, title, reason)
            return
        path = Path(self.catalog_path).absolute()
        answer = QMessageBox.question(
            self,
            title,
            f"Catalog\n{path}\n\n"
            "現在の05:00 JST区切りの予約を解除し、ローカル枠を1枠回復しますか？\n"
            "BookWalkerでの閲覧にはサイト側の残り時間が必要です。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            reservation = restore_bookwalker_quota(path, apply=True)
        except CatalogJobLockError:
            QMessageBox.warning(self, title, "Catalogを使用中の処理が終了してから再実行してください。")
            return
        except (CatalogError, OSError, sqlite3.Error) as exc:
            QMessageBox.warning(self, title, f"ローカル枠を回復できませんでした。\n{exc}")
            return
        self.reload()
        if reservation is None:
            message = "ローカル枠はすでに1枠空いています。"
        else:
            message = "ローカル枠を1枠回復しました。"
        QMessageBox.information(self, title, message)

    def _choose_runtime(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Runtime設定を選択", self.runtime_path, "YAML (*.yaml *.yml);;All files (*)")
        if path:
            if not self._invalidate_watchlist_editor_for_path_change():
                return
            self.runtime_path = path
            self.runtime_edit.setText(path)

    def reload(self) -> None:
        if self._closed:
            return
        if self._discovery_save_worker is not None or self._archive_save_worker is not None:
            self._reload_again = True
            return
        if self._loading:
            self._reload_again = True
            return
        self._loading = True
        self.reload_button.setEnabled(False)
        for control in self._path_controls:
            control.setEnabled(False)
        self.statusBar().showMessage("読み込み中…")
        worker = _LoadWorker(self.catalog_path, self.watchlist_path, self.runtime_path)
        self._worker = worker
        worker.signals.succeeded.connect(self._load_succeeded, Qt.ConnectionType.QueuedConnection)
        worker.signals.failed.connect(self._load_failed, Qt.ConnectionType.QueuedConnection)
        self.thread_pool.start(worker)

    @Slot(object)
    def _load_succeeded(self, snapshot: object) -> None:
        if self._closed:
            return
        self._loading = False
        if self._reload_again:
            self._reload_again = False
            self.reload()
            return  # Never consume pending Full against a pre-save snapshot.
        self.reload_button.setEnabled(True)
        for control in self._path_controls:
            control.setEnabled(True)
        self.set_snapshot(snapshot)
        if getattr(self, "_watchlist_editor", None) is not None:
            self._watchlist_editor.receive_snapshot(snapshot)
        if self._work_editor is not None:
            self._work_editor.snapshot = snapshot
            self._work_editor.preview = None
            self._work_editor._enabled()
        self.error_label.clear()
        self.statusBar().showMessage(f"読み込み完了: {snapshot.loaded_at.astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}")
        if self._discovery_refresh:
            try:
                self._sync_discovery_editors(snapshot)
            except Exception as exc:  # noqa: BLE001 - keep the committed state visible
                self.error_label.setText(f"保存済み・編集画面の更新失敗: {exc}")
            self._discovery_refresh = False
            self.statusBar().showMessage(self._discovery_notice)
        self._refresh_discovery_controls()
        pending = self._pending_rerun
        self._pending_rerun = None
        if pending is not None:
            job_id, selected, action = pending
            available = {key.identity for key in snapshot.keys}
            if not selected.issubset(available):
                missing = ", ".join(sorted(selected - available))
                self.error_label.setText(f"再計画停止: keyが最新Watchlistにありません: {missing}")
                self.statusBar().showMessage("再計画を停止しました")
                return
            self.model.set_checked_keys(set(selected))
            self._rerun_original_id = job_id
            self._show_execution_preview(action)
        editor_key = self._pending_editor_full
        self._pending_editor_full = None
        if editor_key is not None:
            self._show_execution_preview(
                "discover",
                selected_keys={editor_key},
                force_full=True,
                after_watchlist_save=True,
            )
        work_full, self._pending_work_full = self._pending_work_full, None
        if work_full is not None:
            from screenshot_crawler.watchlist.service import WatchlistService

            keys, revision = work_full
            if WatchlistService(self.watchlist_path).revision() != revision:
                self.error_label.setText("保存後にWatchlistが変わったためFull実行確認を停止しました")
            else:
                self._show_execution_preview("discover", selected_keys=set(keys), force_full=True,
                                             after_watchlist_save=True)

    @Slot(str)
    def _load_failed(self, message: str) -> None:
        if self._closed:
            return
        self._loading = False
        self._inventory_stale = True
        if self._reload_again:
            self._reload_again = False
            self.reload()
            return
        self.reload_button.setEnabled(True)
        for control in self._path_controls:
            control.setEnabled(True)
        prefix = "読み込み失敗（前回の表示は古い可能性があります）: " if self.model.snapshot else "読み込み失敗: "
        self.error_label.setText(prefix + message)
        self.statusBar().showMessage("読み込みに失敗しました")
        if self._discovery_refresh:
            self._discovery_refresh = False
            self.error_label.setText("Watchlist設定は保存済み・表示更新失敗: " + message)
            self.statusBar().showMessage("保存済みです。一覧を再読込してください")
        self._refresh_discovery_controls()
        if self._pending_rerun is not None:
            self._pending_rerun = None
            self._rerun_original_id = None
            self.error_label.setText(self.error_label.text() + " / 再計画は停止しました")
        self._pending_editor_full = None
        self._pending_work_full = None

    def set_snapshot(self, snapshot: object) -> None:
        scroll = (self.tree.horizontalScrollBar().value(), self.tree.verticalScrollBar().value())
        self._inventory_stale = False
        old_focus = self.model._nodes.get(self.model.focused_node_id or "")
        old_focus_key = old_focus.key_identity if old_focus and old_focus.kind == "key" else None
        old_focus_work = old_focus.work_key if old_focus and old_focus.kind == "work" else None
        expanded_ids = self._expanded_node_ids()
        self.model.set_snapshot(snapshot)
        self.detail.set_snapshot(snapshot)
        if not self._initial_expand_done:
            self.tree.collapseAll()
            self._initial_expand_done = True
        else:
            self._restore_expanded(expanded_ids)
        focus = self.model.node_by_key_identity(old_focus_key) if old_focus_key else None
        if focus is None and old_focus_work:
            focus = next((node for node in self.model._nodes.values() if node.kind == "work" and node.work_key == old_focus_work), None)
        if focus is not None and self.model.index_for_node(focus.node_id).isValid():
            self.model.focus_node(focus)
        self._sync_upper_geometry_minimum()
        QTimer.singleShot(0, self._sync_upper_geometry_minimum)
        self._on_checked_changed(self.model.checked_keys)
        self._refresh_site_resource_controls()
        self.tree.horizontalScrollBar().setValue(scroll[0])
        self.tree.verticalScrollBar().setValue(scroll[1])

    def _sync_upper_geometry_minimum(self) -> None:
        """Refresh the upper-pane clamp after detail content changes."""

        splitter = self.findChild(QSplitter, "execution_vertical_splitter")
        if splitter is None:
            return
        upper_scroll = splitter.widget(0)
        upper = upper_scroll.widget() if isinstance(upper_scroll, QScrollArea) else upper_scroll
        if upper is None:
            return
        hint = upper.minimumSizeHint().height()
        if upper.minimumHeight() < hint:
            upper.setMinimumHeight(hint)

    def _refresh_site_resource_controls(self) -> None:
        """Refresh common choices and optional per-site overrides without fallback."""

        previous = {
            site: combo.currentData()
            for site, combo in getattr(self, "_site_grant_resource_combos", {}).items()
        }
        for site, resource in getattr(self, "_site_resource_invalid", {}).items():
            previous.setdefault(site, resource)
        while self.site_resource_layout.count():
            child = self.site_resource_layout.takeAt(0)
            if child.widget() is not None:
                child.widget().deleteLater()
        self._site_grant_resource_combos: dict[str, QComboBox] = {}
        self._site_resource_invalid: dict[str, str] = {}
        snapshot = self.model.snapshot
        if snapshot is None:
            self.grant_resource_combo.setEnabled(False)
            self.site_resource_toggle.setEnabled(False)
            return
        selected_sites = sorted(
            {
                key.site
                for key in snapshot.keys
                if key.identity in self.model.selected_keys
            }
        )
        for site in selected_sites:
            overview = snapshot.resources.get(site)
            if not self._has_grant_resources(overview):
                prior = previous.get(site)
                if prior is not None:
                    self._site_resource_invalid[site] = str(prior)
                continue
            label = QLabel(f"{site}:")
            combo = QComboBox()
            combo.setObjectName(f"grant_resource_{site}")
            combo.addItem(f"共通設定 ({self.grant_resource_combo.currentData()})", None)
            combo.addItem("all", "all")
            for resource in overview.grant_resources:
                combo.addItem(resource, resource)
            if site in previous:
                prior = previous[site]
                if combo.findData(prior) >= 0:
                    combo.setCurrentIndex(combo.findData(prior))
                elif prior:
                    combo.addItem(f"{prior} (unsupported)", prior)
                    combo.setCurrentIndex(combo.findData(prior))
                    self._site_resource_invalid[site] = str(prior)
            combo.currentIndexChanged.connect(
                lambda _index, selected_site=site: self._on_site_resource_changed(selected_site)
            )
            combo.setEnabled(self._selected_sites_support_grant_resources(snapshot))
            self.site_resource_layout.addWidget(label)
            self.site_resource_layout.addWidget(combo)
            self._site_grant_resource_combos[site] = combo

        common_resources: set[str] = set()
        for index, site in enumerate(selected_sites):
            overview = snapshot.resources.get(site)
            supported = (
                {resource for resource in overview.grant_resources if isinstance(resource, str) and resource}
                if overview is not None else set()
            )
            common_resources = supported if index == 0 else common_resources & supported
        prior_common = self.grant_resource_combo.currentData()
        self.grant_resource_combo.blockSignals(True)
        self.grant_resource_combo.clear()
        self.grant_resource_combo.addItem("all", "all")
        for resource in sorted(common_resources):
            self.grant_resource_combo.addItem(resource, resource)
        if self.grant_resource_combo.findData(prior_common) < 0:
            self.grant_resource_combo.addItem(f"{prior_common} (unsupported)", prior_common)
        self.grant_resource_combo.setCurrentIndex(self.grant_resource_combo.findData(prior_common))
        self.grant_resource_combo.blockSignals(False)
        self.grant_resource_combo.setEnabled(
            self._selected_sites_support_grant_resources(snapshot)
        )
        self._on_common_resource_changed()

    @staticmethod
    def _has_grant_resources(overview: object | None) -> bool:
        resources = getattr(overview, "grant_resources", ())
        return any(isinstance(resource, str) and bool(resource.strip()) for resource in resources)

    def _selected_sites_support_grant_resources(self, snapshot=None) -> bool:
        snapshot = snapshot or self.model.snapshot
        selected = self.model.selected_keys
        if snapshot is None or not selected:
            return False
        selected_keys = [key for key in snapshot.keys if key.identity in selected]
        if len(selected_keys) != len(selected) or any(key.target is None for key in selected_keys):
            return False
        sites = {key.site for key in selected_keys}
        return bool(sites) and all(
            self._has_grant_resources(snapshot.resources.get(site)) for site in sites
        )

    def _on_common_resource_changed(self) -> None:
        for combo in getattr(self, "_site_grant_resource_combos", {}).values():
            combo.setItemText(0, f"共通設定 ({self.grant_resource_combo.currentData()})")
        self._update_site_resource_toggle()

    def _update_site_resource_toggle(self) -> None:
        combos = getattr(self, "_site_grant_resource_combos", {})
        count = sum(combo.currentData() is not None for combo in combos.values())
        self.site_resource_toggle.setText(f"サイト別 ({count}件指定)" if count else "サイト別")
        self.site_resource_toggle.setEnabled(
            bool(combos) and self._selected_sites_support_grant_resources()
        )
        self.site_resource_scroll.setVisible(self.site_resource_toggle.isChecked() and bool(combos))

    def _toggle_site_resources(self, expanded: bool) -> None:
        self.site_resource_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )
        self._update_site_resource_toggle()

    def _on_site_resource_changed(self, site: str) -> None:
        """Clear a stale-resource blocker only after an explicit new choice."""

        combo = self._site_grant_resource_combos.get(site)
        if combo is None:
            return
        invalid = self._site_resource_invalid.get(site)
        if invalid is not None and combo.currentData() != invalid:
            self._site_resource_invalid.pop(site, None)
        self._update_site_resource_toggle()

    def _expanded_node_ids(self) -> set[str]:
        expanded: set[str] = set()
        def walk(parent_index: Any) -> None:
            for row in range(self.model.rowCount(parent_index)):
                index = self.model.index(row, 0, parent_index)
                node = self.model.node_for_index(index)
                if node is not None and self.tree.isExpanded(index):
                    expanded.add(node.node_id)
                walk(index)
        walk(self.model.index(-1, -1))
        return expanded

    def _restore_expanded(self, node_ids: set[str]) -> None:
        for node_id in node_ids:
            index = self.model.index_for_node(node_id)
            if index.isValid():
                self.tree.expand(index)

    # --- interaction -----------------------------------------------------------

    def _on_mode_changed(self, index: int) -> None:
        self.model.set_view_mode(self.mode_combo.itemData(index))
        focused = self.model.focused_node_id
        if focused:
            current = self.model.index_for_node(focused)
            if current.isValid():
                parent = current.parent()
                while parent.isValid():
                    self.tree.expand(parent)
                    parent = parent.parent()
                self.tree.setCurrentIndex(current)

    def _on_filter_changed(self, index: int) -> None:
        focused = self.model.focused_node_id
        expanded = self._expanded_node_ids()
        self.model.set_status_filter(self.filter_combo.itemData(index))
        self._restore_expanded(expanded)
        if focused:
            current = self.model.index_for_node(focused)
            if current.isValid():
                self.tree.setCurrentIndex(current)

    def _on_archive_filter_changed(self, index: int) -> None:
        expanded = self._expanded_node_ids()
        self.model.set_archive_filter(self.archive_combo.itemData(index))
        self._restore_expanded(expanded)
        focused = self.model.focused_node_id
        if focused:
            current = self.model.index_for_node(focused)
            if current.isValid():
                self.tree.setCurrentIndex(current)
            else:
                self.model.focus_node(None)

    def _on_search_changed(self, text: str) -> None:
        focused = self.model.focused_node_id
        expanded = self._expanded_node_ids()
        self.model.set_search(text)
        self._restore_expanded(expanded)
        if focused:
            current = self.model.index_for_node(focused)
            if current.isValid():
                self.tree.setCurrentIndex(current)

    def _on_sort_requested(self, column: int, order: Qt.SortOrder) -> None:
        focused = self.model.focused_node_id
        expanded = self._expanded_node_ids()
        self.model.sort(column, order)
        self._restore_expanded(expanded)
        if focused:
            current = self.model.index_for_node(focused)
            if current.isValid():
                self.tree.setCurrentIndex(current)

    def _on_tree_clicked(self, index: Any) -> None:
        node = self.model.node_for_index(index)
        if node is None:
            return
        self.model.focus_node(node)

    def _on_focus_changed(self, node: object) -> None:
        if node is None:
            return
        key = self.model.key_inventory(node.key_identity) if node.kind == "key" and node.key_identity else None
        self.detail.set_node(node, key, self.model.summary_for(node))
        self._sync_upper_geometry_minimum()

    def _focus_key_from_detail(self, identity: str) -> None:
        node = self.model.node_by_key_identity(identity)
        if node is not None:
            self.model.focus_node(node)
            index = self.model.index_for_node(node.node_id)
            if index.isValid():
                self.tree.setCurrentIndex(index)
                self.tree.scrollTo(index)

    def _on_checked_changed(self, checked: object) -> None:
        self.selection_label.setText(f"{len(checked)} key選択中")
        if self.model.snapshot is not None:
            self._refresh_site_resource_controls()
        enabled = bool(checked) and self.model.snapshot is not None and not self._loading
        if self._discovery_busy() or self._registration_open():
            enabled = False
        if self._job_controller is not None and getattr(self._job_controller, "orphaned_live_worker", False):
            enabled = False
        for button in (self.discover_button, self.batch_run_button):
            button.setEnabled(enabled)
        self.grant_only_button.setEnabled(
            enabled and self._selected_sites_support_grant_resources()
        )

    def _show_execution_preview(
        self,
        action: str,
        *,
        selected_keys: set[str] | frozenset[str] | None = None,
        force_full: bool = False,
        after_watchlist_save: bool = False,
    ) -> None:
        """Build a lightweight request and hand it to the durable job queue.

        The GUI signs only the already loaded selection and execution inputs;
        the worker performs the latest Catalog planning under its job lock.
        """
        if self._discovery_busy() or self._registration_open():
            self.error_label.setText("Watchlistの保存・再読込完了を待ってから実行してください")
            return
        snapshot = self.model.snapshot
        selected_identities = frozenset(
            self.model.selected_keys if selected_keys is None else selected_keys
        )
        if snapshot is None or not selected_identities:
            return
        limit = self.execution_limit_spin.value() or None
        key_map = {key.identity: key for key in snapshot.keys}
        by_site: dict[str, list[str]] = {}
        blockers: list[str] = []
        for identity in sorted(selected_identities):
            key = key_map.get(identity)
            if key is None or key.target is None:
                blockers.append(f"unknown Watchlist key: {identity}")
                continue
            by_site.setdefault(key.site, []).append(identity)
        if not by_site:
            blockers.append("no managed Watchlist keys selected")

        resources_by_site: tuple[tuple[str, str], ...] = ()
        if action == "grant_only":
            resources: list[tuple[str, str]] = []
            for site in sorted(by_site):
                overview = snapshot.resources.get(site)
                if not self._has_grant_resources(overview):
                    blockers.append(f"{site}: Grant-only is not supported by this site")
                    continue
                combo = self._site_grant_resource_combos.get(site)
                if combo is None:
                    blockers.append(f"{site}: no supported Grant-only Resource selector")
                    continue
                if site in self._site_resource_invalid:
                    blockers.append(
                        f"{site}: selected Resource {self._site_resource_invalid[site]!r} is no longer supported"
                    )
                    continue
                value = combo.currentData()
                if value is None:
                    value = self.grant_resource_combo.currentData()
                if not isinstance(value, str) or not value:
                    blockers.append(f"{site}: Grant-only Resource is not selected")
                    continue
                if value != "all" and value not in overview.grant_resources:
                    blockers.append(f"{site}: selected Resource {value!r} is not supported")
                    continue
                resources.append((site, value))
            resources_by_site = tuple(resources)
        if limit is not None and limit < 1:
            blockers.append("limit must be at least 1")
        if blockers:
            self.error_label.setText("; ".join(blockers))
            return

        mode = ("full" if force_full else self.discover_mode_combo.currentData()) if action == "discover" else None
        context = self._execution_context()
        if context is None:
            self.error_label.setText("Load the current Catalog and Watchlist before execution")
            return
        try:
            request = build_execution_request(
                action, ((identity, key_map[identity].target) for identity in selected_identities),
                paths=asdict(context), mode=mode, resources_by_site=dict(resources_by_site),
                limit=limit, approve_quota_access=True,
            )
        except (KeyError, ValueError) as exc:
            self.error_label.setText(str(exc))
            return
        works = {key_map[identity].work_key for identity in request.selected_keys}
        site_selection = selected_keys is None and bool(request.selected_keys & self.model.site_selected_keys)
        broad_full = action == "discover" and mode == "full" and (len(works) > 1 or site_selection)
        if not after_watchlist_save and not broad_full:
            if self._submit_execution(request):
                self.statusBar().showMessage('実行ジョブをキューに登録しました')
            return
        title = 'Full Discovery'
        shown_keys = sorted(request.selected_keys)[:12]
        selected = ', '.join(
            f"{key_map[identity].label or key_map[identity].title or identity} ({identity})"
            for identity in shown_keys
        )
        if len(request.selected_keys) > len(shown_keys):
            selected += f" ほか{len(request.selected_keys) - len(shown_keys)} key"
        disabled = [
            identity for identity in sorted(request.selected_keys)
            if not key_map[identity].target.enabled
        ]
        warning = (
            f"\nIncremental対象OFFのkeyも実行します: {len(disabled)} key"
            if disabled else "\nIncremental対象のON/OFFにかかわらず選択keyを実行します。"
        )
        introduction = (
            'Watchlistを保存しました。対象keyのFull Discoveryを実行しますか？'
            if after_watchlist_save else 'サイト単位・複数作品のFull Discoveryを実行しますか？'
        )
        message = (
            f"{introduction}\n"
            f"サイト: {', '.join(request.sites)} / {len(works)}作品 / {len(request.selected_keys)} key\n"
            f"対象: {selected}{warning}\n\n"
            '実行時に最新Catalogから計画を作成します。'
        )
        answer = QMessageBox.question(
            self,
            title,
            message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            if self._submit_execution(request):
                self.statusBar().showMessage('Full Discoveryジョブをキューに登録しました')
        else:
            self.statusBar().showMessage(
                'Watchlist保存済み。Full Discovery未実行・Catalog未同期です'
                if after_watchlist_save else 'Full Discoveryをキャンセルしました'
            )
    def _report_job_error(self, exc: Exception, *, queued_job_id: str | None = None) -> None:
        from screenshot_crawler.management.job_controller import ControllerOwnershipError

        LOGGER.exception("GUI job submission or controller initialization failed")
        if isinstance(exc, ControllerOwnershipError):
            message = ("別の作品管理GUIが同じ実行管理DBを使用しています。"
                       "もう一方のGUIで実行中ジョブの終了を確認し、そのGUIを閉じて再度操作してください。"
                       f" 管理DB: {self.management_path}")
        else:
            message = f"実行管理の処理に失敗しました: {type(exc).__name__}: {exc}"
        if queued_job_id:
            message += f" ジョブ {queued_job_id} は登録済みです。再実行せず、ジョブ一覧で状態を確認してください。"
        self.error_label.setText(message)
        self.statusBar().showMessage(message)

    def _submit_execution(self, request: JobExecutionRequest) -> bool:
        before = len(self._session_job_ids)
        try:
            self._start_execution(request)
        except Exception as exc:  # noqa: BLE001 - Qt signal boundary must show startup failures
            queued = self._session_job_ids[-1] if len(self._session_job_ids) > before else None
            self._report_job_error(exc, queued_job_id=queued)
            return False
        self.error_label.clear()
        return True

    @Slot(object)
    def _start_execution(self, request: object) -> None:
        if self._discovery_busy() or self._registration_open():
            self.error_label.setText("Watchlistの保存・再読込完了を待ってから実行してください")
            return
        if not isinstance(request, JobExecutionRequest):
            return
        reason = self._job_block_reason(allow_active=True)
        if reason:
            raise RuntimeError(reason)
        self._ensure_jobs()
        dispatcher = self._dispatcher
        assert dispatcher is not None
        job_id = dispatcher.queue(request, original_job_id=self._rerun_original_id)
        self._session_job_ids.append(job_id)
        self._rerun_original_id = None
        # Queueing and worker start are the safety boundary.  A passive view
        # may be unavailable while the controller is still healthy; it must
        # never prevent the confirmed job from starting.
        try:
            self.execution_monitor.clear_manual_selection()
            self.execution_monitor.follow_job(job_id)
        except Exception:
            LOGGER.debug("execution monitor follow failed", exc_info=True)
        self._dispatch_jobs(explicit_job=job_id)
        self._monitor_followed_active_id = dispatcher.controller.active_job_id
        self._refresh_stop_controls()
        self.statusBar().showMessage(f"ジョブをキューしました: {job_id}")

    def _refresh_stop_controls(self) -> None:
        controller = self._job_controller
        self.safe_stop_button.setEnabled(
            controller is not None and controller.active_job_id is not None
        )
        if controller is not None and getattr(controller, "orphaned_live_worker", False):
            for button in (self.discover_button, self.batch_run_button, self.grant_only_button):
                button.setEnabled(False)

    @Slot()
    def _request_job_stop(self) -> None:
        controller = self._job_controller
        if controller is None or controller.active_job_id is None:
            self._refresh_stop_controls()
            return
        # The dispatcher will release the next reservation after the worker exits.
        try:
            controller.request_stop()
        except Exception as exc:
            LOGGER.exception("could not request cooperative job stop")
            self.error_label.setText(f"安全停止の要求に失敗しました: {exc}")
            self.statusBar().showMessage("安全停止の要求に失敗しました")
            return
        if controller.supervision_error:
            self.error_label.setText(controller.supervision_error)
            self.statusBar().showMessage("安全停止の要求を確認できません")
        else:
            self.statusBar().showMessage("安全停止を要求しました。処理の区切りで終了します")

    @Slot(str)
    def _execution_succeeded(self, output: str) -> None:
        self._on_checked_changed(self.model.selected_keys)
        self.statusBar().showMessage("実行完了")
        self.error_label.setText(output[-4000:] if output else "")

    @Slot(str)
    def _execution_failed(self, message: str) -> None:
        self._on_checked_changed(self.model.selected_keys)
        self.statusBar().showMessage("実行失敗")
        self.error_label.setText("実行失敗: " + message)

    def _ensure_jobs(self):
        if self._job_controller is None:
            from screenshot_crawler.management.job_controller import JobController
            from screenshot_crawler.management.jobs import JobStore

            store = JobStore(self.management_path)
            controller = JobController(store)
            try:
                dispatcher = JobDispatcher(controller, Scheduler(ScheduleStore(store)))
                dispatcher.startup(controller.reconcile())
            except Exception:
                controller.close()
                raise
            self._job_store, self._job_controller = store, controller
            self._dispatcher = dispatcher
            try:
                self.execution_monitor.set_store(self._job_store)
            except Exception:
                LOGGER.debug("execution monitor initialization failed", exc_info=True)
            try:
                self._jobs_page = JobsPage(self._job_store, self._job_controller, self)
                self._jobs_page.set_start_blocked(self._discovery_busy())
                self._jobs_page.rerunRequested.connect(self._rerun_job)
                self._jobs_page.startRequested.connect(self._resume_history_job)
                self._jobs_page.stopRequested.connect(self._request_job_stop)
                self._jobs_page.cancelRequested.connect(self._cancel_queued_job)
            except Exception:
                self._jobs_page = None
                LOGGER.debug("jobs page initialization failed", exc_info=True)
            self._job_poll_timer.start()
            self._schedule_timer.start()
        return self._job_controller

    @Slot()
    def _start_scheduler_session(self) -> None:
        if self._closed or self._closing or not Path(self.management_path).is_file():
            return
        try:
            self._ensure_jobs()
        except Exception as exc:  # noqa: BLE001 - show initialization/migration failure
            self._report_job_error(exc)

    @Slot()
    def _schedule_tick(self) -> None:
        dispatcher = self._dispatcher
        if dispatcher is None or self._closed or self._closing or dispatcher.storage_error:
            return
        try:
            dispatcher.scheduler.tick(self._execution_context())
            self._dispatch_jobs()
        except Exception as exc:  # noqa: BLE001 - no automatic retry after storage failure
            if not dispatcher.storage_error:
                dispatcher.fail_closed(exc)
            self._report_job_error(exc)

    @Slot()
    def _open_schedules(self) -> None:
        try:
            self._ensure_jobs()
            if self._schedules_page is None:
                self._schedules_page = SchedulesPage(self._dispatcher, self)
                self._schedules_page.runRequested.connect(self._dispatch_preset_now)
                self._schedules_page.jobRequested.connect(self._open_jobs)
            self._schedules_page.refresh()
            self._schedules_page.show()
            self._schedules_page.raise_()
            self._schedules_page.activateWindow()
        except Exception as exc:  # noqa: BLE001 - show ownership/storage errors
            self._report_job_error(exc)

    @Slot(str)
    def _dispatch_preset_now(self, run_id: str) -> None:
        try:
            self._dispatch_jobs(explicit_run=run_id)
        except Exception as exc:  # noqa: BLE001 - manual reservation is already saved
            self._report_job_error(exc)

    def _dispatch_jobs(self, *, explicit_job: str | None = None, explicit_run: str | None = None) -> None:
        dispatcher = self._dispatcher
        if dispatcher is None or dispatcher.storage_error or self._preparing_schedule:
            return
        reason = self._job_block_reason()
        dispatcher.wait_reason = reason
        context = self._execution_context()
        if reason or context is None:
            return
        try:
            entry = dispatcher.next_entry(
                context, self._session_job_ids, explicit_job=explicit_job, explicit_run=explicit_run,
            )
            if entry is None:
                return
            if entry.job_id is not None:
                dispatcher.launch(entry, context)
                self._refresh_stop_controls()
                return
            if not dispatcher.catalog_available(context.catalog_path):
                return
            self._preparing_schedule = True
            worker = _SchedulePrepareWorker(entry, context)
            worker.signals.finished.connect(self._schedule_prepared, Qt.ConnectionType.QueuedConnection)
            self.thread_pool.start(worker)
        except Exception as exc:
            dispatcher.fail_closed(exc)
            raise

    @Slot(object, object, object)
    def _schedule_prepared(self, previous: DispatchEntry, context: ScheduleContext, result: object) -> None:
        self._preparing_schedule = False
        dispatcher = self._dispatcher
        if dispatcher is None or self._job_block_reason() or context != self._execution_context():
            return
        run_id = previous.run["run_id"]
        try:
            entry = dispatcher.next_entry(
                context, self._session_job_ids, explicit_run=run_id if previous.explicit else None,
            )
            if entry is None or entry.run is None or entry.run["run_id"] != run_id:
                return
            if isinstance(result, Exception):
                dispatcher.store.skip(run_id, f"configuration error: {type(result).__name__}")
                dispatcher.pause(f"schedule preparation failed — {run_id}: {result}")
                self._report_job_error(result)
                return
            assert isinstance(result, PreparedSchedule)
            dispatcher.launch(entry, context, result)
            self._refresh_stop_controls()
        except Exception as exc:  # noqa: BLE001 - Qt callback must latch ambiguous admission
            dispatcher.fail_closed(exc)
            self._report_job_error(exc)

    @Slot(str)
    def _resume_history_job(self, job_id: str) -> None:
        if self._job_block_reason():
            return
        answer = QMessageBox.question(
            self, "選択ジョブを開始",
            "保存された対象と設定で選択ジョブを開始しますか？先に受け付けた実行可能な予約を優先します。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            try:
                self._dispatch_jobs(explicit_job=job_id)
            except Exception as exc:  # noqa: BLE001 - operator start error
                self._report_job_error(exc, queued_job_id=job_id)

    @Slot(str)
    def _cancel_queued_job(self, job_id: str) -> None:
        if self._dispatcher is None:
            return
        try:
            run = self._dispatcher.store.run_for_job(job_id)
            if run is None:
                self._dispatcher.controller.store.request_cancel(job_id)
            else:
                self._dispatcher.store.cancel(run["run_id"])
        except Exception as exc:  # noqa: BLE001 - operator cancellation error
            self._report_job_error(exc)

    def _open_jobs(self, job_id: str | None = None) -> None:
        try:
            self._ensure_jobs()
        except Exception as exc:  # noqa: BLE001 - keep ownership errors visible in GUI
            self._report_job_error(exc)
            return
        if self._jobs_page is None:
            self.error_label.setText("Job history view unavailable; supervisor remains active")
            return
        if isinstance(job_id, str):
            self._jobs_page.show_job(job_id)
        else:
            self._jobs_page.refresh()
        self._jobs_page.resize(900, 650)
        self._jobs_page.show()
        self._jobs_page.raise_()
        self._jobs_page.activateWindow()

    def _open_watchlist_editor(self) -> None:
        """Open an independent editor page without changing Inventory checks."""

        if self._discovery_busy() or self._registration_open():
            return

        if getattr(self, "_watchlist_editor", None) is None or self._watchlist_editor._closed:
            self._watchlist_editor = WatchlistEditorPage(
                self.watchlist_path,
                catalog_path=self.catalog_path,
                runtime_path=self.runtime_path,
                snapshot=self.model.snapshot,
                parent=self,
            )
            self._watchlist_editor.fullRequested.connect(self._run_editor_full)
            self._watchlist_editor.scopeApplied.connect(lambda _work: self.reload())
            self._watchlist_editor.watchlistSaved.connect(self.reload)
            self._watchlist_editor.catalogReloadRequested.connect(self.reload)
        else:
            self._watchlist_editor.snapshot = self.model.snapshot
            self._watchlist_editor.inventory_model.set_snapshot(self.model.snapshot)
            self._watchlist_editor.reload()
        self._watchlist_editor.set_active_job(
            self._job_controller is not None and self._job_controller.active_job_id is not None
        )
        self._watchlist_editor.resize(1100, 720)
        self._watchlist_editor.show()
        self._watchlist_editor.raise_()
        self._watchlist_editor.activateWindow()

    def _open_catalog_repair(self) -> None:
        reason = self._discovery_block_reason()
        if reason:
            self.error_label.setText(reason)
            return
        from .catalog_repair import CatalogRepairDialog

        # Modal ownership excludes other GUI browser operators and job starts.
        dialog = CatalogRepairDialog(self.catalog_path, self.watchlist_path, parent=self)
        dialog.catalogChanged.connect(self.reload)
        dialog.exec()
        dialog.deleteLater()

    def _open_work_editor(self) -> None:
        if self._discovery_busy() or self._registration_open():
            return
        from .work_editor import WorkEditorDialog

        if self._work_editor is None:
            self._work_editor = WorkEditorDialog(self.watchlist_path, self.catalog_path, self.runtime_path,
                                                  snapshot=self.model.snapshot, parent=self)
            self._work_editor.fullRequested.connect(self._run_work_full)
            self._work_editor.watchlistSaved.connect(self.reload)
        self._work_editor.set_active_job(self._job_controller is not None and self._job_controller.active_job_id is not None)
        self._work_editor.show()
        self._work_editor.raise_()
        self._work_editor.activateWindow()

    def _open_url_registration(self) -> None:
        editor = self._registration_editor
        if editor is not None and editor.isVisible():
            editor.raise_()
            editor.activateWindow()
            return
        reason = self._discovery_block_reason()
        if reason:
            self.error_label.setText(reason)
            return
        if editor is not None and (editor.dirty or editor.task is not None):
            editor.show()
            editor.raise_()
            editor.activateWindow()
            self._refresh_discovery_controls()
            return
        from .url_registration import UrlRegistrationDialog
        if editor is not None:
            editor.deleteLater()
        self._registration_editor = UrlRegistrationDialog(
            self.watchlist_path, self.catalog_path, self.runtime_path,
            snapshot=self.model.snapshot, parent=self)
        self._registration_editor.watchlistSaved.connect(self.reload)
        self._registration_editor.fullRequested.connect(self._run_work_full)
        self._registration_editor.show()
        self._refresh_discovery_controls()

    def _run_work_full(self, payload) -> None:
        if self._job_controller is not None and (self._job_controller.active_job_id is not None
                or getattr(self._job_controller, "orphaned_live_worker", False)
                or getattr(self._job_controller, "supervision_error", False)):
            self.error_label.setText("保存済みですが実行中JobがあるためFullを開始できません")
            return
        self._pending_work_full = payload
        self.reload()

    def _run_editor_full(self, key: str) -> None:
        """Run Full for the editor's explicit key, independent of Inventory checks."""

        if self._job_controller is not None and self._job_controller.active_job_id is not None:
            self.error_label.setText("実行中JobがあるためFull Discoveryを開始できません")
            return
        self._pending_editor_full = key
        self.reload()

    def _poll_jobs(self) -> None:
        self._refresh_stop_controls()
        if self._job_controller is None or self._closed:
            return
        active = self._job_controller.active_job_id
        try:
            state = self._job_controller.poll()
            if self._dispatcher is not None and not self._dispatcher.storage_error:
                self._dispatcher.observe(active, state)
        except Exception as exc:  # noqa: BLE001 - fail closed on supervision failure
            if self._dispatcher is not None:
                self._dispatcher.fail_closed(exc)
            self._report_job_error(exc)
            return
        if self._registration_editor is not None:
            self._registration_editor.set_active_job(self._job_controller.active_job_id is not None
                or self._discovery_busy() or getattr(self._job_controller, "orphaned_live_worker", False)
                or getattr(self._job_controller, "supervision_error", False))
        self._refresh_stop_controls()
        if self._work_editor is not None:
            self._work_editor.set_active_job(self._job_controller.active_job_id is not None or self._discovery_busy())
        editor = getattr(self, "_watchlist_editor", None)
        if editor is not None:
            editor.set_active_job(self._job_controller.active_job_id is not None or self._discovery_busy())
        # Views are observers only.  A malformed event, missing log, or widget
        # failure must never prevent controller state handling or queue advance.
        try:
            self.execution_monitor.refresh_jobs()
            active_job_id = self._job_controller.active_job_id
            if active_job_id != self._monitor_followed_active_id:
                self._monitor_followed_active_id = active_job_id
                if active_job_id is not None:
                    self.execution_monitor.follow_job(active_job_id)
            self.execution_monitor.refresh()
        except Exception:
            LOGGER.debug("execution monitor refresh failed", exc_info=True)
        try:
            if self._jobs_page is not None:
                self._jobs_page.set_start_blocked(bool(self._job_block_reason()))
                self._jobs_page.refresh()
        except Exception:
            LOGGER.debug("jobs page refresh failed", exc_info=True)
        if state is not None:
            self._on_checked_changed(self.model.selected_keys)
            self.statusBar().showMessage(f"ジョブ終了: {state}")
            self.reload()
        try:
            self._dispatch_jobs()
        except Exception as exc:  # noqa: BLE001 - QTimer cannot retry unknown admission
            self._report_job_error(exc)
        if self._schedules_page is not None and self._schedules_page.isVisible():
            try:
                self._schedules_page.refresh()
            except Exception:
                LOGGER.debug("schedule history refresh failed", exc_info=True)

    def _rerun_job(self, job_id: str) -> None:
        if self._discovery_busy():
            return
        if self._job_store is None:
            return
        payload = self._job_store.request_for(job_id)
        selected = payload.get("selected_keys")
        action = payload.get("action")
        if not isinstance(selected, list) or not isinstance(action, str):
            self.error_label.setText("再実行できないジョブ要求です")
            return
        self._pending_rerun = (job_id, frozenset(selected), action)
        self.reload()

    def _on_selection_removed(self, removed: object) -> None:
        self.statusBar().showMessage(f"再読込で {len(removed)} key の選択を解除しました")

    def _clear_selection(self) -> None:
        self.model.checked_keys.clear()
        self.model._emit_check_updates()

    def closeEvent(self, event: Any) -> None:
        self._closing = True
        try:
            self._close_window(event)
        finally:
            self._closing = False
            if self._closed:
                self._job_poll_timer.stop()
                self._schedule_timer.stop()
                if self._schedules_page is not None:
                    self._schedules_page.close()

    def _close_window(self, event: Any) -> None:
        if self._work_finalization_dialog is not None:
            self._work_finalization_dialog.reject()
            if self._work_finalization_dialog is not None:
                event.ignore()
                return
        registration = getattr(self, "_registration_editor", None)
        if registration is not None:
            if registration.task is not None or not registration._discard():
                event.ignore()
                return
            registration.dirty = False
        if self._discovery_busy():
            self.statusBar().showMessage("Watchlistの保存・再読込完了を待ってから閉じてください")
            event.ignore()
            return
        if self._work_editor is not None:
            if self._work_editor.task is not None or not self._work_editor._discard():
                event.ignore()
                return
            self._work_editor.dirty = False
        editor = getattr(self, "_watchlist_editor", None)
        if editor is not None and editor._busy():
            self.statusBar().showMessage("Watchlist operation is running; wait before closing")
            event.ignore()
            return
        if editor is not None and editor._dirty:
            answer = QMessageBox.question(
                self,
                "Close Watchlist editor",
                "Discard unsaved Watchlist edits before closing the GUI?",
                QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Discard:
                event.ignore()
                return
            editor._dirty = False
        if self._job_controller is not None and self._job_controller.active_job_id is not None:
            answer = QMessageBox.warning(
                self,
                "実行中ジョブ",
                "実行中のworkerがあります。協調停止を要求してGUIを閉じますか？",
                QMessageBox.StandardButton.Close | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Close:
                event.ignore()
                return
            self._job_controller.request_stop()
            if self._dispatcher is not None:
                try:
                    self._dispatcher.pause(f"GUI closed while a worker was running — {self._job_controller.active_job_id}")
                except Exception:
                    LOGGER.exception("could not persist the automatic dispatch stop on close")
            self._closed = True
            # Keep the OS lease while the child is draining.  A newly opened
            # GUI will inspect the persisted identity and refuse a second
            # worker, even if this window is already gone.
        elif self._job_controller is not None:
            self._closed = True
        else:
            self._closed = True
        if self._dispatcher is not None:
            try:
                scheduler = self._dispatcher.scheduler
                scheduler.store.cancel_session_scheduled(scheduler.session_id)
            except Exception:
                LOGGER.exception("could not expire pending scheduled reservations")
        if self._job_controller is not None and self._job_controller.active_job_id is None:
            self._job_controller.close()
        # QThreadPool owns the runnable; waiting here would make closing a
        # large catalog block the GUI.  Its queued signals are ignored above.
        event.accept()


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Open the Screenshot Crawler inventory, execution, and job-management GUI"
    )
    parser.add_argument("--catalog", default="catalog.sqlite", help="Catalog v7 SQLite path")
    parser.add_argument("--watchlist", default="watchlist.yaml", help="Watchlist YAML path")
    parser.add_argument("--runtime", default="crawler.yaml", help="Runtime policy configuration path")
    parser.add_argument("--catalog-repair", action="store_true",
                        help="Open only the read-only Hanayume Catalog repair window")
    parser.add_argument("--repair-work", help="Initial work_key for Catalog repair")
    parser.add_argument("--repair-migration", help="Open the Stage 02 preview for a saved repair JSON")
    parser.add_argument(
        "--finalized-output", default="output/Books-finalized",
        help="Default output directory for Work finalization",
    )
    parser.add_argument(
        "--management",
        default="output/management/management.sqlite",
        help="Separate persistent GUI job database path",
    )
    args = parser.parse_args(argv)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if args.repair_migration:
        from .repair_migration import RepairMigrationDialog
        window = RepairMigrationDialog(args.catalog, args.watchlist, report=args.repair_migration)
    elif args.catalog_repair:
        from .catalog_repair import CatalogRepairDialog
        window = CatalogRepairDialog(args.catalog, args.watchlist, work_key=args.repair_work)
    else:
        window = MainWindow(
            args.catalog, args.watchlist, args.runtime,
            management_path=args.management, finalized_output=args.finalized_output,
        )
    window.show()
    return app.exec()

