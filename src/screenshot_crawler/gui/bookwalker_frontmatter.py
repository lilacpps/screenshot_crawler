"""Public-volume review and serial preparation for all finalization volumes."""

from __future__ import annotations

import asyncio
from collections import Counter
from threading import Event

from PySide6.QtCore import Qt, QThreadPool, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from screenshot_crawler.maintenance.volume_builder.frontmatter import (
    DEFAULT_MATERIAL_PAGES,
    MAX_MATERIAL_PAGES,
    load_frontmatter_state,
    load_material,
    merge_volume_starts,
)
from screenshot_crawler.maintenance.volume_builder.frontmatter_bookwalker import (
    SOURCE_NATIVE_CAPTURE_POLICY,
    VolumePreparation,
    prepare_bookwalker_volumes,
)
from screenshot_crawler.maintenance.volume_builder.frontmatter_mapping import (
    confirm_mappings,
    find_mapping_reference,
    propose_mappings,
    read_mapping_authors,
    read_mapping_reference,
)
from screenshot_crawler.maintenance.volume_builder.frontmatter_reference import metadata_warnings
from screenshot_crawler.maintenance.volume_builder.inventory import (
    FinalizationCancelled,
    FinalizationError,
    FinalizationStale,
    read_inventory,
)
from screenshot_crawler.maintenance.volume_builder.planner import build_plan
from screenshot_crawler.maintenance.volume_builder.storage import load_draft


def _legacy_capture(material):
    source = material.get("source", {}) if material else {}
    return source.get("kind") == "bookwalker_trial" and source.get("capture_policy") != SOURCE_NATIVE_CAPTURE_POLICY


class BookWalkerPreparationDialog(QDialog):
    def __init__(self, owner, worker_type):
        super().__init__(owner)
        self.owner, self.worker_type = owner, worker_type
        self.root, self.plan = owner.management_root, owner.plan
        self.worker = None
        self.reference = None
        self.reviewed_authors = None
        self.records = ()
        self.results = {}
        self.search_candidates = ()
        self.cancel = Event()
        self.rendering = False
        self.setWindowTitle("BOOK☆WALKER 全巻の対応・巻頭素材準備")
        self.resize(1280, 660)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "公開巻を取得 → 各実巻の商品を選んで確定 → 選択巻を一括準備\n"
            "上下巻など番号を推定できない商品も手動で選べます（例：実巻1に上巻、実巻2に下巻）。"
        ))
        source = QHBoxLayout()
        layout.addLayout(source)
        self.series_url = QLineEdit()
        self.series_url.setPlaceholderText("シリーズ一覧URL（空欄なら保存済み・登録済みURLを確認し、なければ作品名で検索）")
        source.addWidget(self.series_url, 1)
        self.fetch_button = self._button(source, "1. 公開巻を取得・対応推定", self._fetch)
        self.search_button = self._button(source, "作品名から探す", lambda: self._discover(search_only=True))
        search = QHBoxLayout()
        layout.addLayout(search)
        self.candidate_combo = QComboBox()
        self.candidate_combo.setMinimumContentsLength(35)
        search.addWidget(self.candidate_combo, 1)
        self.candidate_button = self._button(search, "この候補の公開巻を取得", self._choose_candidate)
        self.candidate_combo.currentIndexChanged.connect(self._refresh)
        self.candidate_combo.hide()
        self.candidate_button.hide()
        choices = QHBoxLayout()
        layout.addLayout(choices)
        self._button(choices, "全巻を選択", lambda: self._select("all"))
        self._button(choices, "未準備巻を選択", lambda: self._select("missing"))
        self._button(choices, "選択解除", lambda: self._select("none"))
        choices.addStretch()
        self.replace = QCheckBox("準備済みも再取得（先頭画像の変更を承認）")
        choices.addWidget(self.replace)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["対象", "実巻", "開始話", "BOOK☆WALKERの商品（別巻番号も選択可）",
                                              "対応の状態", "最大枚数", "素材・今回の結果"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for column, width in enumerate((45, 60, 145, 430, 155, 75, 235)):
            self.table.setColumnWidth(column, width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemChanged.connect(self._changed)
        layout.addWidget(self.table, 1)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.save_button = self._button(actions, "2. 選択巻の対応を確定・保存…", self._save)
        self.prepare_button = self._button(actions, "3. 選択巻を一括準備…", self._prepare)
        actions.addStretch()
        self.cancel_button = self._button(actions, "処理を取り消す", self._cancel)
        self._button(actions, "閉じる", self.reject)
        self.series_url.textChanged.connect(self._refresh)
        self._start(lambda _progress: (self._fresh_plan(), None), self._initial_loaded, "巻設定を確認中…")

    def _button(self, layout, text, callback):
        button = QPushButton(text)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def _check(self):
        if self.cancel.is_set():
            raise FinalizationCancelled("巻頭素材の一括処理を取り消しました")

    def _fresh_plan(self):
        owner = self.owner
        inventory = read_inventory(owner.catalog_path, owner.watchlist_path, owner.library_root,
                                   owner.work_key, check=self._check)
        draft, _, _ = load_draft(self.root, inventory)
        if draft != self.plan.draft:
            raise FinalizationStale("巻設定が変わりました。終了処理から入力を再読込してください")
        return build_plan(inventory, draft)

    def _snapshot(self, plan, reference):
        state, token, _ = load_frontmatter_state(self.root, plan.inventory)
        starts = merge_volume_starts(plan)
        return (plan, reference, token, tuple(
            (proposal, load_material(self.root, plan.inventory.work.work_key, proposal.number,
                                     allow_stale=True, expected_volume_start_source_id=starts[proposal.number]))
            for proposal in propose_mappings(plan, state, reference)
        ))

    def _initial_loaded(self, value):
        plan, reference = value
        self._start(lambda _progress: self._snapshot(plan, reference), self._loaded, "保存済みの巻対応を確認中…")

    def _start(self, operation, callback, message):
        if self.worker is not None:
            return
        self.cancel = Event()
        self.completed = callback
        self.status.setText(message)
        self.worker = self.worker_type(operation)
        self.worker.signals.succeeded.connect(self._finished, Qt.ConnectionType.QueuedConnection)
        self.worker.signals.failed.connect(self._failed, Qt.ConnectionType.QueuedConnection)
        self.worker.signals.progress.connect(self.status.setText, Qt.ConnectionType.QueuedConnection)
        self._refresh()
        QThreadPool.globalInstance().start(self.worker)

    @Slot(object)
    def _finished(self, value):
        self.worker = None
        self.completed(value)
        self._refresh()

    @Slot(object)
    def _failed(self, error):
        self.worker = None
        self.status.setText(str(error))
        self._refresh()

    def _cancel(self):
        if self.worker is not None:
            self.cancel.set()

    def reject(self):
        if self.worker is not None:
            return
        edited = hasattr(self, "combos") and any(self.combos[number].currentData() != initial
                                                for number, initial in self.initial.items())
        if edited and not self._ask("保存していない商品対応の変更を破棄して閉じますか？"):
            return
        super().reject()

    def _loaded(self, value, *, edits=None):
        self.plan, self.reference, self.token, self.records = value
        if self.reference:
            self.series_url.setText(self.reference.url)
        self._render(edits or {})
        self.status.setText(
            f"公開商品 {len(self.reference.products)} 件、話統合巻 {len(self.records)} 巻。"
            "推定は未確定です。商品・版と巻対応を確認して保存してください。"
            if self.reference else "URL空欄で「1. 公開巻を取得・対応推定」を押すと作品名から探せます。URLの手動入力もできます。"
        )

    def _render(self, edits):
        self.rendering = True
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.records))
        self.combos, self.counts, self.initial, self.indexes = {}, {}, {}, {}
        starts = merge_volume_starts(self.plan)
        rows = {row.source.id: row for row in self.plan.inventory.rows}
        products = self.reference.products if self.reference else ()
        for index, (proposal, material) in enumerate(self.records):
            number = proposal.number
            self.indexes[number] = index
            selected, count, checked = edits.get(number, (
                proposal.product_id, max(DEFAULT_MATERIAL_PAGES, material["requested_count"])
                if material else DEFAULT_MATERIAL_PAGES,
                proposal.product_id is not None,
            ))
            target = QTableWidgetItem()
            target.setFlags(target.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            target.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self.table.setItem(index, 0, target)
            self.table.setItem(index, 1, QTableWidgetItem(str(number)))
            item = rows[starts[number]].item
            self.table.setItem(index, 2, QTableWidgetItem(item.item_title or item.order_label or f"Item {item.id}"))
            combo = QComboBox()
            combo.addItem("未指定（この対応を解除）", None)
            for product in products:
                combo.addItem(f"{product.title or '巻番号不明'}{'［特装版等］' if product.special else ''} [{product.external_id}]",
                              product.external_id)
                combo.setItemData(combo.count() - 1, product.url, Qt.ItemDataRole.ToolTipRole)
            if not self.reference and proposal.saved and proposal.saved.get("status") == "confirmed":
                combo.addItem(proposal.saved["title"], proposal.saved["product_id"])
            combo.setCurrentIndex(max(0, combo.findData(selected)))
            combo.currentIndexChanged.connect(lambda _index, number=number: self._product_changed(number))
            self.table.setCellWidget(index, 3, combo)
            self.combos[number] = combo
            self.initial[number] = proposal.product_id
            count_input = QSpinBox()
            count_input.setRange(1, MAX_MATERIAL_PAGES)
            count_input.setValue(count)
            self.table.setCellWidget(index, 5, count_input)
            self.counts[number] = count_input
            self.table.setItem(index, 4, QTableWidgetItem())
            text = f"準備済み {material['available_count']} 枚" if material else "未準備"
            if _legacy_capture(material):
                text += "（旧取得方式：再取得推奨）"
            if material and material.get("stale"):
                text += "（対応変更で失効）"
            self.table.setItem(index, 6, QTableWidgetItem(text))
        self.rendering = False
        self._changed()

    def _selections(self):
        return {number: self.combos[number].currentData() for number, index in self.indexes.items()
                if self.table.item(index, 0).checkState() == Qt.CheckState.Checked}

    def _edits(self):
        selections = self._selections()
        return {number: (combo.currentData(), self.counts[number].value(), number in selections)
                for number, combo in self.combos.items()}

    def _product_changed(self, number):
        if self.rendering:
            return
        self.table.item(self.indexes[number], 0).setCheckState(Qt.CheckState.Checked)
        self._changed()

    def _changed(self, *_args):
        if self.rendering:
            return
        ids = Counter(combo.currentData() for combo in self.combos.values() if combo.currentData())
        for proposal, _material in self.records:
            product_id = self.combos[proposal.number].currentData()
            if product_id and ids[product_id] > 1:
                text = "重複：商品を選び直してください"
            elif proposal.saved and proposal.saved.get("status") == "confirmed" and product_id == proposal.saved["product_id"]:
                text = "確定済み（別巻番号／版）" if proposal.saved.get("volume_override") else "確定済み"
                if proposal.saved.get("metadata_warnings"):
                    text += "（書誌差分あり）"
            elif product_id:
                same_number = self.reference and any(product.external_id == product_id for product in self.reference.candidates(proposal.number))
                text = "推定・変更（未確定）" if same_number else "別巻番号／版（未確定）"
            else:
                text = {"ambiguous": "複数候補：手動選択", "missing": "保存商品が一覧にない"}.get(
                    proposal.status, "商品を手動選択" if self.reference else "未指定",
                )
            self.table.item(self.indexes[proposal.number], 4).setText(text)
            self.table.item(self.indexes[proposal.number], 4).setToolTip(
                "\n".join(proposal.saved.get("metadata_warnings", [])) if proposal.saved else "",
            )
        self._refresh()

    def _refresh(self):
        busy = self.worker is not None
        self.table.setEnabled(not busy)
        self.series_url.setEnabled(not busy)
        self.replace.setEnabled(not busy)
        self.fetch_button.setEnabled(not busy)
        self.search_button.setEnabled(not busy)
        self.candidate_combo.setEnabled(not busy)
        self.candidate_button.setEnabled(not busy and self.candidate_combo.currentData() is not None)
        self.cancel_button.setEnabled(busy)
        selected = self._selections() if hasattr(self, "combos") else {}
        ownership = {proposal.number: proposal.saved["product_id"] for proposal, _material in self.records
                     if proposal.saved and proposal.saved.get("status") == "confirmed"}
        ownership.update(selected)
        assigned = [value for value in ownership.values() if value]
        duplicate = len(assigned) != len(set(assigned))
        ready = bool(not busy and self.reference and self.series_url.text().strip() == self.reference.url
                     and selected and not duplicate)
        self.save_button.setEnabled(ready)
        saved = {proposal.number: proposal.saved for proposal, _material in self.records}
        self.prepare_button.setEnabled(bool(ready and all(
            product_id and saved[number] and saved[number].get("status") == "confirmed"
            and saved[number].get("product_id") == product_id for number, product_id in selected.items()
        )))
        self.prepare_button.setToolTip("選択した全巻の商品対応を確定・保存してから準備できます。")

    def _select(self, mode):
        if self.worker is not None:
            return
        self.rendering = True
        for proposal, material in self.records:
            checked = mode == "all" or mode == "missing" and (
                not material or material.get("stale")
                or _legacy_capture(material)
                or material.get("requested_count") != self.counts[proposal.number].value()
            )
            self.table.item(self.indexes[proposal.number], 0).setCheckState(
                Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked,
            )
        self.rendering = False
        self._changed()

    def _fetch(self):
        if self.worker is not None:
            return
        url = self.series_url.text().strip()
        if not url:
            self._discover()
            return
        if self.reference and not self._ask("公開巻を再取得して対応候補を推定し直します。未保存の編集は破棄しますか？"):
            return

        def fetch(_progress):
            plan = self._fresh_plan()
            reference = asyncio.run(read_mapping_reference(
                self.root, plan, catalog=self.owner.catalog_path, watchlist=self.owner.watchlist_path,
                runtime=self.owner.runtime_path, url=url, check=self._check,
            ))
            current = self._fresh_plan()
            if current.inventory.layout_revision != plan.inventory.layout_revision:
                raise FinalizationStale("公開巻の取得中に入力が変わりました")
            return self._snapshot(current, reference)

        self._start(fetch, self._loaded, "公開巻を取得して対応候補を推定中…")

    def _choose_candidate(self):
        candidate = self.candidate_combo.currentData()
        if candidate is not None:
            self._discover(candidate=candidate)

    def _discover(self, *, search_only=False, candidate=None):
        if self.worker is not None:
            return
        if self.reference and not self._ask("シリーズの検索・選択をやり直します。未保存の編集は破棄しますか？"):
            return

        def discover(progress):
            plan = self._fresh_plan()
            result = asyncio.run(find_mapping_reference(
                self.root, plan, catalog=self.owner.catalog_path, watchlist=self.owner.watchlist_path,
                runtime=self.owner.runtime_path, check=self._check, progress=progress,
                search_only=search_only, candidate=candidate,
            ))
            current = self._fresh_plan()
            if (current.inventory.layout_revision != plan.inventory.layout_revision
                    or current.inventory.work != plan.inventory.work):
                raise FinalizationStale("検索中に作品情報または入力が変わりました。再読込してください")
            return self._snapshot(current, result.reference), result

        self._start(discover, self._discovered, "BOOK☆WALKERのシリーズを確認中…")

    def _discovered(self, value):
        snapshot, result = value
        # A failed/ambiguous lookup keeps the current URL, reference and edits.
        if result.reference is not None:
            self._loaded(snapshot)
        self.search_candidates = result.candidates
        self.candidate_combo.clear()
        self.candidate_combo.addItem("候補を選択してください（作品名／著者／種類・版を確認）", None)
        for candidate in result.candidates:
            self.candidate_combo.addItem(
                f"{candidate.title} ／ {candidate.author or '著者不明'} ／ {candidate.genre or '種類不明'}", candidate,
            )
            self.candidate_combo.setItemData(self.candidate_combo.count() - 1, candidate.url, Qt.ItemDataRole.ToolTipRole)
        self.candidate_combo.setVisible(bool(result.candidates))
        self.candidate_button.setVisible(bool(result.candidates))
        self.status.setText(result.message + (
            f" 公開商品 {len(result.reference.products)} 件。巻対応を確認して保存してください。"
            if result.reference else ''
        ))

    def _summary(self, selections):
        products = {product.external_id: product.title for product in self.reference.products}
        return "\n".join(f"実巻 {number} → {products[product_id] if product_id else '対応を解除'}"
                         for number, product_id in selections.items())

    def _ask(self, text):
        return QMessageBox.question(self, "巻対応・素材準備の確認", text,
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def _save(self):
        if not self.save_button.isEnabled():
            return
        selections, edits = self._selections(), self._edits()

        def read(progress):
            self._fresh_plan()
            return asyncio.run(read_mapping_authors(
                self.root, self.reference, selections, catalog=self.owner.catalog_path,
                runtime=self.owner.runtime_path, check=self._check, progress=progress, plan=self.plan,
            ))

        self._start(read, lambda authors: self._save_reviewed(selections, edits, authors),
                    "先頭巻の作品名・著者を確認中…")

    def _save_reviewed(self, selections, edits, authors):
        work = self.plan.inventory.work
        summary = f"Work：{work.title}／著者：{work.author or '未登録'}\n"
        summary += f"BOOK☆WALKERの公開シリーズ：{self.reference.title}\n" + self._summary(selections)
        warnings = []
        if authors:
            representative = next(product for product in self.reference.products if product.external_id in authors)
            author = authors[representative.external_id]
            summary += f"\n先頭巻で確認した作品の公開著者：{author or '未取得'}\n確認元：{representative.title}"
            warnings.extend(metadata_warnings(work, self.reference, author))
        if warnings:
            summary += "\n\n注意：\n" + "\n".join(dict.fromkeys(warnings))
        summary += "\n\nBOOK☆WALKERの公開書誌を優先します。商品・版と実巻の対応を確認して保存しますか？"
        if not self._ask(summary):
            self.status.setText("対応の保存を取り消しました。")
            return

        def save(progress):
            plan = self._fresh_plan()
            current = asyncio.run(confirm_mappings(
                self.root, plan, self.reference, selections, expected_token=self.token,
                catalog=self.owner.catalog_path, runtime=self.owner.runtime_path,
                note="対応表の商品・版と実巻の対応を確認して確定",
                check=self._check, progress=progress, fresh_plan=self._fresh_plan,
                expected_authors=authors,
            ))
            return self._snapshot(current, self.reference)

        def saved(value):
            self.reviewed_authors = authors
            self._loaded(value, edits=edits)
        self._start(save, saved, "確認した書誌と巻対応を保存中…")

    def _prepare(self):
        if not self.prepare_button.isEnabled():
            return
        selections = self._selections()
        requests = tuple(VolumePreparation(number, self.counts[number].value(), self.replace.isChecked())
                         for number in selections)
        summary = self._summary(selections) + "\n" + "、".join(f"実巻 {row.number}: 最大{row.count}枚" for row in requests)
        summary += "\n準備済み素材も再取得します。先頭画像の変更も承認します。" if self.replace.isChecked() else "\n同じ枚数の準備済み素材は再利用します。"
        if not self._ask(summary + "\n選択した巻の素材を順番に準備しますか？"):
            return

        def prepare(progress):
            plan = self._fresh_plan()
            results = asyncio.run(prepare_bookwalker_volumes(
                self.root, plan, requests, runtime=self.owner.runtime_path,
                catalog=self.owner.catalog_path, authorization="利用者が巻対応表を確認して一括準備を指示",
                check=self._check, progress=progress, fresh_plan=self._fresh_plan,
            ))
            try:
                snapshot = self._snapshot(plan, self.reference)
            except FinalizationError as exc:
                return results, None, str(exc)
            return results, snapshot, ""

        self._start(prepare, self._prepared, "選択巻の素材を順番に準備中…")

    def _prepared(self, value):
        results, snapshot, warning = value
        if snapshot is not None:
            self._loaded(snapshot, edits=self._edits())
        else:
            self.reference = None
        labels = {"prepared": "準備完了", "skipped": "準備済みを再利用", "failed": "失敗",
                  "stopped": "停止", "cancelled": "取り消し", "not_attempted": "未実行"}
        counts = Counter(result.status for result in results)
        for result in results:
            self.results[result.number] = result
            detail = {"limit_reached": "指定枚数に到達", "source_exhausted": "試し読みの提供終了"}.get(result.detail, result.detail)
            text = f"{labels[result.status]} {result.pages}枚\n{detail}"
            item = self.table.item(self.indexes[result.number], 6)
            item.setText(text)
            item.setToolTip(text)
        self.status.setText(" / ".join(f"{labels[status]} {count}巻" for status, count in counts.items()))
        if warning:
            self.status.setText(self.status.text() + f"\n再読込が必要です: {warning}")
