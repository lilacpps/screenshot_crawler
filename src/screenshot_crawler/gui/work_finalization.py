"""Work-scoped editing and preview for the volume builder."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path
from threading import Event

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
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

from screenshot_crawler.maintenance.volume_builder.export import (
    apply_export,
    export_pending,
    output_names,
    recover_export,
)
from screenshot_crawler.maintenance.volume_builder.inventory import (
    FinalizationError,
    FinalizationStale,
    read_inventory,
)
from screenshot_crawler.maintenance.volume_builder.matching import (
    clear_automatic,
    match_reference,
    reference_from_data,
    registered_reference,
)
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
    save_draft,
    save_reference,
)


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
        output_root: Path = Path("output/Books-finalized"), parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.work_key = work_key
        self.catalog_path = catalog_path
        self.watchlist_path = watchlist_path
        self.library_root = library_root
        self.management_root = management_root
        self.runtime_path = runtime_path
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

        tabs = QTabWidget()
        layout.addWidget(tabs, 1)
        page = QWidget()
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

        destination = QHBoxLayout()
        layout.addLayout(destination)
        destination.addWidget(QLabel("完成品の出力ルート"))
        self.output_root = QLineEdit(str(output_root.absolute()))
        destination.addWidget(self.output_root, 1)
        self.browse_button = self._button(destination, "参照…", self._choose_output)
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
        layout.addLayout(controls)
        self.reload_button = self._button(controls, "入力を再読込", self._reload)
        self.save_button = self._button(controls, "巻設定を保存", self._save)
        controls.addStretch()
        self.generate_button = self._button(controls, "完成品を生成", self._generate)
        self.recover_button = self._button(controls, "公開を復旧", self._recover)
        self.cancel_button = self._button(controls, "処理を取り消す", self._cancel)
        self._button(controls, "閉じる", self.reject)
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
        self.status.setText(str(error))
        self._refresh_actions()

    def _reload(self):
        if not self._allow_discard():
            return
        self.inventory = None
        self.plan = None
        self.table.setRowCount(0)
        self.preview.clear()

        def read(_progress):
            inventory = read_inventory(
                self.catalog_path, self.watchlist_path, self.library_root, self.work_key,
            )
            return (
                inventory, load_draft(self.management_root, inventory),
                load_reference(self.management_root, inventory),
            )

        self._start(read, self._loaded, "入力ZIPを確認中…")

    def _loaded(self, value):
        self.inventory, (self.draft, warning, self.token), reference = value
        self.requires_review = bool(warning)
        self.requires_reload = False
        self.saved_draft = self.draft
        self._update_reference(reference)
        self.title.setText(f"{self.inventory.work.title}  ({self.work_key})")
        self._render_plan()
        self._render_reference()
        self.status.setText(warning or "開始話と最終収録話を選択できます。")

    def _selected_rows(self):
        if self.inventory is None:
            return []
        return [self.inventory.rows[index.row()] for index in self.table.selectionModel().selectedRows()]

    def _refresh_actions(self):
        selected = self._selected_rows()
        one = len(selected) == 1 and not self.busy
        row = selected[0] if one else None
        source_id = row.source.id if row else None
        kind = next((entry.kind for entry in self.draft.classifications
                     if entry.source_id == source_id), row.kind if row else None)
        episode = row is not None and row.status == "ready" and kind == "episode"
        self.start_button.setEnabled(episode)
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
            not self.busy and not self.requires_reload and self.inventory is not None,
        )
        self.reload_button.setEnabled(not self.busy)
        self.output_root.setEnabled(not self.busy)
        self.browse_button.setEnabled(not self.busy)
        try:
            pending = export_pending(self.management_root, self.work_key)
        except (ValueError, OSError):
            pending = True
        self.recover_button.setEnabled(not self.busy and pending)
        self.generate_button.setEnabled(
            not self.busy and not self.requires_review and not self.requires_reload and not pending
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
            f"第{volume.number}巻　{'コピー' if volume.mode == 'copy' else '統合'}　"
            f"{row_label(volume.rows[0])} ～ {row_label(volume.rows[-1])}　"
            f"{len(volume.rows)} ZIP / {volume.page_count} ページ"
            for volume in self.plan.volumes
        ]
        preview.extend(f"除外　{row_label(row)} ({row.issue or '手動指定'})" for row in self.plan.omissions)
        preview.extend(self.plan.blockers)
        self.preview.setPlainText("\n".join(preview))
        self._refresh_actions()

    def _save(self):
        inventory, draft, token = self.inventory, self.draft, self.token
        if inventory is None:
            return
        self._start(
            lambda _progress: save_draft(self.management_root, inventory, draft, token),
            self._saved, "巻設定を保存中…",
        )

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
        self.reference_summary.setPlainText("\n".join(lines))
        self.reference_summary.show()

    def _choose_output(self):
        value = QFileDialog.getExistingDirectory(
            self, "完成品の出力ルート", self.output_root.text(),
        )
        if value:
            self.output_root.setText(value)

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
        try:
            args = self._export_args()
            destination, _ = output_names(plan, args["root"])
            exists = destination.exists()
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return
        text = f"{destination}\n\n{len(plan.volumes)}巻を検証して公開します。"
        if plan.omissions:
            text += f"\nプレビューで確認した {len(plan.omissions)} 件を除外します。"
        if exists:
            text += "\n同一の完成品は再利用し、変更がある場合は現在の完成品を退避します。"
        if QMessageBox.question(
            self, "完成品生成の確認", text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        cancellation = self.cancel_event = Event()
        self._start(
            lambda progress: apply_export(
                plan, **args, replace_existing=exists, cancelled=cancellation.is_set,
                progress=progress,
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
