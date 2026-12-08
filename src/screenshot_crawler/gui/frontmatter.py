"""The optional frontmatter workspace inside Work finalization."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path
from threading import Event
from zipfile import BadZipFile

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer, Slot
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from screenshot_crawler.maintenance.volume_builder.frontmatter import (
    DEFAULT_MATERIAL_PAGES,
    MAX_MATERIAL_PAGES,
    confirm_local_mapping,
    decode_material_page,
    load_frontmatter_state,
    prepare_volume,
    update_mapping,
)
from screenshot_crawler.maintenance.volume_builder.frontmatter_bookwalker import (
    prepare_bookwalker_volume,
)
from screenshot_crawler.maintenance.volume_builder.frontmatter_reference import (
    read_series,
    select_product,
)
from screenshot_crawler.maintenance.volume_builder.frontmatter_review import (
    confirm_reviews,
    read_reviews,
)
from screenshot_crawler.maintenance.volume_builder.inventory import (
    FinalizationCancelled,
    FinalizationStale,
)


def _preview_png(image, size):
    with image:
        image.thumbnail(size)
        stream = io.BytesIO()
        image.convert("RGBA").save(stream, "PNG")
    return stream.getvalue()


def _pixmap(data):
    pixmap = QPixmap()
    if data:
        pixmap.loadFromData(data)
    return pixmap


class _ImagePreviewDialog(QDialog):
    """Keep original pixels and zoom the view without resizing the source."""

    def __init__(self, owner, number, images):
        super().__init__(owner)
        self.setWindowTitle(f"第{number}巻の画像拡大・比較")
        self.resize(1280, 850)
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        for text, action in (("拡大 ＋", lambda: self._zoom(1.25)),
                             ("縮小 −", lambda: self._zoom(0.8)),
                             ("原寸 100%", self._original), ("全体表示", self._fit)):
            button = QPushButton(text)
            button.clicked.connect(action)
            controls.addWidget(button)
        controls.addWidget(QLabel("画像をドラッグして移動できます"))
        controls.addStretch()
        panes = QHBoxLayout()
        layout.addLayout(panes, 1)
        self.views = []
        for title, data in zip(("選択した巻頭素材", "本編の照合ページ"), images):
            column = QVBoxLayout()
            column.addWidget(QLabel(title))
            scene = QGraphicsScene(self)
            scene.addPixmap(_pixmap(data))
            view = QGraphicsView(scene)
            view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            column.addWidget(view, 1)
            panes.addLayout(column, 1)
            self.views.append(view)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._fit)

    def _zoom(self, factor):
        if all(0.05 <= view.transform().m11() * factor <= 8 for view in self.views):
            for view in self.views:
                view.scale(factor, factor)

    def _original(self):
        for view in self.views:
            view.resetTransform()

    def _fit(self):
        for view in self.views:
            view.fitInView(view.scene().itemsBoundingRect(), Qt.AspectRatioMode.KeepAspectRatio)


class FrontmatterDialog(QDialog):
    def __init__(self, owner, worker_type, *, prepare_bookwalker=False):
        super().__init__(owner)
        self.owner, self.worker_type = owner, worker_type
        self.root, self.plan = owner.management_root, owner.plan
        self.worker = None
        self.thumbnail_worker = None
        self.thumbnail_cancel = Event()
        self.thumbnail_cache = {}
        self.closing = False
        self.rows = ()
        self.choices = {}
        self.anchor = {}
        self.visible = ()
        self.prepare_bookwalker = prepare_bookwalker
        self.setWindowTitle("BOOK☆WALKERの巻頭素材準備" if prepare_bookwalker else "巻頭ページ補完")
        self.resize(1120, 590)
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.series_url = QLineEdit()
        self.series_url.setPlaceholderText("BOOK☆WALKERのシリーズ一覧URL（登録済みなら省略可）")
        controls.addWidget(self.series_url, 1)
        self._button(controls, "公開巻を選択…", self._map_public)
        self._button(controls, "ローカル素材を紐付け…", self._map_local)
        self._button(controls, "紐付け解除", self._unmap)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.bookwalker_prepare_button = self._button(actions, "BOOK☆WALKERから準備…", self._prepare_bookwalker)
        self.bulk_prepare_button = self._button(actions, "全巻の対応・一括準備…", self._prepare_all_bookwalker)
        self._button(actions, "ローカル画像から準備…", self._prepare)
        review_actions = QHBoxLayout()
        layout.addLayout(review_actions)
        self._button(actions, "再読込", self.reload)
        actions.addStretch()
        self._button(review_actions, "全巻を照合", lambda: self.reload(evaluate=True))
        self._button(review_actions, "0 枚を指定", self._zero)
        self.compare_button = self._button(review_actions, "画像を拡大・比較…", self._compare)
        self._button(review_actions, "選択巻を確定…", self._confirm_selected)
        self.confirm_all_button = self._button(review_actions, "全巻を一括確定…", self._confirm_all)
        self.filter = QComboBox()
        self.filter.addItems(["全巻", "未準備", "要確認", "未確定"])
        self.filter.currentIndexChanged.connect(self._render)
        review_actions.addWidget(self.filter)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["実巻・紐付け", "状態・照合結果", "巻頭素材（挿入する最後の画像をクリック）"])
        self.table.setColumnWidth(0, 170)
        self.table.setColumnWidth(1, 300)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.itemSelectionChanged.connect(self._refresh_material_actions)
        self.table.verticalScrollBar().valueChanged.connect(self._schedule_thumbnails)
        layout.addWidget(self.table, 1)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        footer = QHBoxLayout()
        layout.addLayout(footer)
        footer.addStretch()
        self._button(footer, "処理を取り消す", self._cancel)
        self._button(footer, "閉じる", self.reject)
        self.reload(evaluate=True)

    def _button(self, layout, text, action):
        button = QPushButton(text)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    def _start(self, operation, callback, message):
        if self.worker is not None:
            return
        self.cancel = Event()
        self.completed = callback
        self.status.setText(message)
        self.worker = self.worker_type(lambda progress: operation(self._check, progress))
        self._refresh_material_actions()
        self.worker.signals.succeeded.connect(self._finished, Qt.ConnectionType.QueuedConnection)
        self.worker.signals.failed.connect(self._failed, Qt.ConnectionType.QueuedConnection)
        self.worker.signals.progress.connect(self.status.setText, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(self.worker)

    def _check(self):
        if self.cancel.is_set():
            raise FinalizationCancelled("巻頭処理を取り消しました")

    @Slot(object)
    def _finished(self, value):
        self.worker = None
        self.completed(value)
        self._refresh_material_actions()

    @Slot(object)
    def _failed(self, error):
        self.worker = None
        self.status.setText(str(error))
        self._refresh_material_actions()

    def _cancel(self):
        if self.worker is not None:
            self.cancel.set()
        self.thumbnail_cancel.set()

    def reject(self):
        if self.worker is None:
            self.closing = True
            self.thumbnail_cancel.set()
            if self.thumbnail_worker is None:
                super().reject()

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule_thumbnails()

    def _fresh_plan(self):
        from screenshot_crawler.maintenance.volume_builder.inventory import read_inventory
        from screenshot_crawler.maintenance.volume_builder.planner import build_plan
        from screenshot_crawler.maintenance.volume_builder.storage import load_draft

        owner = self.owner
        inventory = read_inventory(owner.catalog_path, owner.watchlist_path, owner.library_root,
                                   owner.work_key, check=self._check)
        draft, _, _ = load_draft(self.root, inventory)
        if draft != self.plan.draft:
            raise FinalizationStale("巻設定が変わりました。巻統合画面から入力を再読込してください")
        return build_plan(inventory, draft)

    def reload(self, _checked=False, *, evaluate=False):
        def read(check, progress):
            plan = self._fresh_plan()
            return plan, read_reviews(self.root, plan, evaluate=evaluate, check=check, progress=progress)

        self._start(read, self._loaded, "巻頭の入力を確認中…")

    def _loaded(self, value):
        self.plan, self.rows = value
        self.choices.clear()
        self.anchor.clear()
        self._render()
        self.status.setText(
            "巻を選び「BOOK☆WALKERから準備…」を押してください。未紐付けの場合は公開巻の選択から始めます。"
            f"試し読みの先頭から既定{DEFAULT_MATERIAL_PAGES}枚（最大20枚）準備します。"
            if self.prepare_bookwalker else
            "自動照合した追加候補を確認し、ずれた巻だけ画像または0枚で修正して「全巻を一括確定」を押してください。"
        )

    def _render(self):
        selected = self._selected()
        mode = self.filter.currentIndex()
        self.visible = tuple(row for row in self.rows if mode == 0 or not row.copy and (
            mode == 1 and not row.pages or mode == 2 and (row.stale or row.issue
                or row.suggestion and row.suggestion.status != "high") or mode == 3 and row.confirmed is None
        ))
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.visible))
        for index, row in enumerate(self.visible):
            self.table.setRowHeight(index, 120)
            label = row.mapping and (row.mapping.get("title") or row.mapping.get("source_label"))
            self.table.setItem(index, 0, QTableWidgetItem(f"第{row.number}巻\n{label or '—'}"))
            self.table.setItem(index, 1, QTableWidgetItem(self._description(row)))
            if selected is not None and selected.number == row.number:
                self.table.selectRow(index)
        if self.table.currentRow() < 0 and self.visible:
            self.table.selectRow(0)
        self._schedule_thumbnails()
        self._refresh_material_actions()

    def _refresh_material_actions(self):
        row = self._selected()
        self.bulk_prepare_button.setEnabled(self.worker is None)
        self.compare_button.setEnabled(bool(self.worker is None and row and row.pages))
        choices, unresolved = self._all_choices()
        self.confirm_all_button.setEnabled(bool(self.worker is None and choices and not unresolved))
        self.confirm_all_button.setToolTip(
            "全巻の自動候補・手動修正・保存済みの枚数をまとめて確認して保存します。"
            if not unresolved else "終端または0枚を指定してください：" + "、".join(unresolved)
        )
        self.bookwalker_prepare_button.setEnabled(bool(
            self.worker is None and row is not None and not row.copy
        ))
        if self.worker is not None:
            reason = "処理中です。完了するまでお待ちください。"
        elif row is None:
            reason = "巻設定を保存した話統合巻を選択してください。"
        elif row.copy:
            reason = "既存巻ZIPはそのままコピーするため、巻頭素材の準備は不要です。"
        elif not row.mapping or row.mapping.get("status") != "confirmed":
            reason = "公開巻を選んで商品を紐付けてから、素材準備に進みます。"
        else:
            reason = "紐付けた商品の試し読みから、指定枚数の素材を準備します。"
        self.bookwalker_prepare_button.setToolTip(reason)

    def _description(self, row):
        if row.copy:
            return "既存巻ZIPをコピー"
        parts = [f"素材 {len(row.pages)} 枚"]
        if row.material and row.material["status"] == "source_exhausted":
            parts.append(f"提供終了／指定 {row.material['requested_count']} 枚")
        elif row.material and row.material["status"] == "limit_reached":
            parts.append(f"指定上限 {row.material['requested_count']} 枚に到達")
        if row.issue:
            parts.append(row.issue)
        if row.stale:
            parts.append("入力変更により承認失効")
        if row.suggestion is not None:
            match = row.suggestion
            confidence = {"high": "高確信度", "review": "要確認", "unknown": "判定不能"}[match.status]
            parts.append(f"{confidence} {match.reason}")
            if match.material_page is not None:
                if match.count is not None:
                    parts.append(f"追加候補 {match.count} 枚")
                parts.append(f"素材 {match.material_page} ↔ 本編 {match.body_page} ／距離 {match.distance} ／連続 {match.sequence}")
                if match.body_page and match.body_page > 1:
                    parts.append(f"位置の差 {match.material_page - match.body_page} 枚")
                if match.runner_up is not None and match.runner_up < 256:
                    parts.append(f"次点距離 {match.runner_up}")
        if row.confirmed is not None:
            parts.append(f"確定 {row.confirmed} 枚")
        choice = self.choices.get(row.number)
        if choice is not None:
            parts.append(f"指定 {choice} 枚")
        return "\n".join(parts)

    def _schedule_thumbnails(self):
        QTimer.singleShot(0, self._thumbnails)

    def _thumbnails(self):
        if self.closing or not self.isVisible():
            return
        viewport = self.table.viewport()
        first = self.table.rowAt(0)
        last = self.table.rowAt(max(0, viewport.height() - 1))
        if first < 0:
            return
        indexes = range(first, (last if last >= 0 else len(self.visible) - 1) + 1)
        visible_keys = {(row.number, row.material["generation"], index)
                        for i in indexes if (row := self.visible[i]).pages
                        for index in range(len(row.pages))}
        self.thumbnail_cache = {key: data for key, data in self.thumbnail_cache.items()
                                if key in visible_keys}
        requests = {}
        for index, row in enumerate(self.visible):
            current = self.table.cellWidget(index, 2)
            if index not in indexes:
                if current is not None:
                    self.table.removeCellWidget(index, 2)
            elif row.pages and current is None:
                self.table.setCellWidget(index, 2, self._strip(row))
            if index in indexes and row.pages:
                for page, path in enumerate(row.pages):
                    key = (row.number, row.material["generation"], page)
                    if key not in self.thumbnail_cache:
                        requests[key] = path
        if requests and self.thumbnail_worker is None and self.worker is None:
            cancellation = self.thumbnail_cancel = Event()
            self.thumbnail_worker = self.worker_type(lambda _progress: _load_thumbnails(requests, cancellation))
            self.thumbnail_worker.signals.succeeded.connect(
                self._thumbnail_finished, Qt.ConnectionType.QueuedConnection,
            )
            self.thumbnail_worker.signals.failed.connect(
                self._thumbnail_failed, Qt.ConnectionType.QueuedConnection,
            )
            QThreadPool.globalInstance().start(self.thumbnail_worker)

    @Slot(object)
    def _thumbnail_finished(self, images):
        self.thumbnail_worker = None
        if self.closing:
            self.reject()
            return
        self.thumbnail_cache.update(images)
        for index, row in enumerate(self.visible):
            if row.pages and self.table.cellWidget(index, 2) is not None:
                self.table.setCellWidget(index, 2, self._strip(row))
        if not self.thumbnail_cancel.is_set():
            self._schedule_thumbnails()

    @Slot(object)
    def _thumbnail_failed(self, error):
        self.thumbnail_worker = None
        if self.closing:
            self.reject()
            return
        self.status.setText(str(error))

    def _strip(self, row):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        strip = QWidget()
        layout = QHBoxLayout(strip)
        layout.setContentsMargins(3, 1, 3, 1)
        chosen = self._count(row)
        chosen = chosen or 0
        for index in range(1, len(row.pages) + 1):
            button = QToolButton()
            button.setText(str(index))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setIconSize(QSize(48, 64))
            data = self.thumbnail_cache.get((row.number, row.material["generation"], index - 1))
            if data:
                button.setIcon(QIcon(_pixmap(data)))
            anchor = row.suggestion and row.suggestion.material_page == index
            if anchor:
                button.setStyleSheet("QToolButton { border: 2px solid #cc8f24; }")
                button.setToolTip("照合の一致アンカー")
            elif index <= chosen:
                button.setStyleSheet("QToolButton { border: 2px solid #3f9b7b; }")
            button.clicked.connect(lambda _, number=row.number, page=index: self._choose(number, page))
            layout.addWidget(button)
        layout.addStretch()
        scroll.setWidget(strip)
        return scroll

    def _selected(self):
        index = self.table.currentRow()
        return self.visible[index] if 0 <= index < len(self.visible) else None

    def _choose(self, number, page):
        if self.worker is not None:
            return
        self.choices[number] = page
        self.anchor[number] = page
        index = next(i for i, row in enumerate(self.visible) if row.number == number)
        self.table.selectRow(index)
        self.table.item(index, 1).setText(self._description(self.visible[index]))
        self.table.removeCellWidget(index, 2)
        self._schedule_thumbnails()
        self._refresh_material_actions()

    def _zero(self):
        row = self._selected()
        if row is not None and not row.copy:
            self._choose(row.number, 0)

    def _compare(self):
        row = self._selected()
        if row is None or not row.pages or self.worker is not None:
            return
        anchor = row.suggestion
        index = self.anchor.get(row.number) or (anchor.material_page if anchor else None) or 1
        def load(check, _progress):
            def full_preview(image):
                return _preview_png(image, image.size)

            images = [full_preview(decode_material_page(row.pages[index - 1]))]
            check()
            if row.body:
                body_index = (anchor.body_page if anchor else None) or 1
                images.append(full_preview(row.body[body_index - 1].preview()))
            check()
            return images

        def show(images):
            dialog = _ImagePreviewDialog(self, row.number, images)
            self.status.setText("巻頭素材と本編の比較画像を表示しています。")
            dialog.exec()

        self._start(load, show, "比較画像を読込中…")

    def _map_local(self):
        row = self._selected()
        if row is None or row.copy or self.worker is not None:
            return
        label, ok = QInputDialog.getText(self, "ローカル巻紐付け", "素材の出所")
        if not ok:
            return
        note, ok = QInputDialog.getText(self, "ローカル巻紐付け", f"第{row.number}巻と版を確認した根拠")
        if ok and label.strip() and note.strip():
            self._write_mapping(row.number, confirm_local_mapping(volume=row.number, source_label=label,
                                                                confirmation_note=note))

    def _unmap(self):
        row = self._selected()
        if row and not row.copy and self.worker is None and self._ask(f"第{row.number}巻の紐付けを解除します。"):
            self._write_mapping(row.number, None)

    def _write_mapping(self, number, entry):
        def write(check, _progress):
            plan = self._fresh_plan()
            _, token, _ = load_frontmatter_state(self.root, plan.inventory)
            check()
            update_mapping(self.root, plan, number, entry, token)
            return plan, read_reviews(self.root, plan, check=check)
        self._start(write, self._loaded, "巻の紐付けを保存中…")

    def _map_public(self, _checked=False, *, after_mapping=None):
        row = self._selected()
        if row is None or row.copy or self.worker is not None:
            return
        owner = self.owner
        url = self.series_url.text().strip()

        def listed(reference):
            products = reference.products
            if not products:
                self.status.setText("対応する実巻の商品を公開一覧で確認できません。")
                return
            labels = [f"{item.title}   ({item.external_id})" for item in products]
            candidates = reference.candidates(row.number)
            initial = products.index(candidates[0]) if len(candidates) == 1 else 0
            choice, ok = QInputDialog.getItem(
                self, f"実巻{row.number}の商品を手動指定",
                "上下巻・別巻番号も選べます。作品・版と実巻の対応を確認", labels, initial, False,
            )
            if not ok:
                return
            product = products[labels.index(choice)]
            note, ok = QInputDialog.getText(
                self, "巻紐付けの確認", f"実巻{row.number} → {product.title}\n作品・版と実巻の対応を確認した根拠",
            )
            if not ok or not note.strip():
                return

            def confirm(check, _progress):
                plan = self._fresh_plan()
                _, token, _ = load_frontmatter_state(self.root, plan.inventory)
                entry = asyncio.run(select_product(plan.inventory, reference, owner.runtime_path,
                                                   row.number, product.external_id, note,
                                                   allow_volume_override=True))
                current = self._fresh_plan()
                if plan.inventory.layout_revision != current.inventory.layout_revision:
                    raise FinalizationStale("商品確認中に巻設定が変わりました")
                check()
                update_mapping(self.root, current, row.number, entry, token)
                return current, read_reviews(self.root, current, check=check)

            def confirmed(value):
                self._loaded(value)
                if after_mapping is not None:
                    after_mapping()

            self._start(confirm, confirmed, "選択した商品の公開書誌を確認中…")

        self._start(lambda _check, _progress: asyncio.run(read_series(
            self.plan.inventory, owner.watchlist_path, owner.runtime_path, url,
        )), listed, "公開シリーズ一覧を読込中…")

    def _prepare_all_bookwalker(self):
        if self.worker is not None:
            return
        from .bookwalker_frontmatter import BookWalkerPreparationDialog

        dialog = BookWalkerPreparationDialog(self.owner, self.worker_type)
        dialog.series_url.setText(self.series_url.text())
        dialog.exec()
        self.reload(evaluate=True)

    def _prepare_bookwalker(self, _checked=False, *, number=None):
        row = self._selected() if number is None else next(
            (row for row in self.rows if row.number == number), None,
        )
        if self.worker is not None or row is None or row.copy:
            return
        if row not in self.visible:
            self.filter.setCurrentIndex(0)
        self.table.selectRow(next(index for index, item in enumerate(self.visible) if item.number == row.number))
        if not row.mapping or row.mapping.get("status") != "confirmed":
            self._map_public(after_mapping=lambda: self._prepare_bookwalker(number=row.number))
            return
        count, ok = QInputDialog.getInt(
            self, f"第{row.number}巻の巻頭素材", "試し読みの先頭から準備する最大枚数", DEFAULT_MATERIAL_PAGES, 1, MAX_MATERIAL_PAGES,
        )
        if not ok:
            return
        replace = bool(row.material) and self._ask(
            f"第{row.number}巻の素材を再取得しますか？\n"
            "はい: 先頭画像の変更も確認済みとして再準備します。\n"
            "いいえ: 同じ枚数の準備済み素材があれば再利用し、先頭画像が変わる場合は停止します。"
        )

        def prepare(check, progress):
            plan = self._fresh_plan()
            material = asyncio.run(prepare_bookwalker_volume(
                self.root, plan, row.number, runtime=self.owner.runtime_path,
                catalog=self.owner.catalog_path,
                authorization="利用者の明示実行指示に基づく巻頭素材準備",
                count=count, replace=replace, check=check, progress=progress, fresh_plan=self._fresh_plan,
            ))
            plan = self._fresh_plan()
            return (plan, read_reviews(self.root, plan, evaluate=True, check=check)), material

        def prepared(value):
            loaded, material = value
            self._loaded(loaded)
            reason = "準備済み素材を再利用" if material.get("skipped") else (
                "指定枚数に到達" if material["status"] == "limit_reached" else "試し読みの提供終了"
            )
            self.status.setText(f"第{row.number}巻: {material['available_count']} 枚を準備しました（{reason}）。全巻を照合して終端を確認してください。")

        self._start(prepare, prepared, f"第{row.number}巻の試し読みから素材を準備中…")

    def _prepare(self):
        row = self._selected()
        if row is None or row.copy or self.worker is not None:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "許諾済み巻頭画像を選択", "", "画像 (*.png *.jpg *.jpeg *.webp)")
        if not paths:
            return
        files = self._ordered_files(paths)
        if files is None:
            return
        authorization, ok = QInputDialog.getText(self, "素材の利用許諾", "保存と再利用の許諾根拠")
        if not ok or not authorization.strip():
            return
        requested, ok = QInputDialog.getInt(self, "準備する枚数", "最大ページ数", DEFAULT_MATERIAL_PAGES, 1, MAX_MATERIAL_PAGES)
        if not ok:
            return
        replace = bool(row.material) and self._ask("既存の先頭画像や巻開始が異なる場合も準備を続けますか？")

        def prepare(check, _progress):
            plan = self._fresh_plan()
            prepare_volume(self.root, plan, row.number, files[0].parent, authorization=authorization,
                           files=files, count=requested, replace=replace, check=check)
            return plan, read_reviews(self.root, plan, evaluate=True, check=check)

        self._start(prepare, self._loaded, f"第{row.number}巻の許諾済み素材を検証中…")

    def _ordered_files(self, paths):
        dialog = QDialog(self)
        dialog.setWindowTitle("素材のページ順を確認")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("先頭ページから並べてください。ドラッグで順序を変更できます。"))
        listing = QListWidget()
        listing.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        listing.addItems(paths)
        layout.addWidget(listing)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return tuple(Path(listing.item(index).text()) for index in range(listing.count()))
        return None

    def _ask(self, text):
        return QMessageBox.question(self, "巻頭補完の確認", text, QMessageBox.StandardButton.Yes |
                                    QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def _confirm_selected(self):
        row = self._selected()
        if row is None or row.copy:
            return
        count = self._count(row)
        if count is None:
            self.status.setText("終端の画像または 0 枚を指定してください。")
            return
        self._confirm({row.number: count})

    def _count(self, row):
        if row.number in self.choices:
            return self.choices[row.number]
        if row.confirmed is not None:
            return row.confirmed
        return row.suggestion.count if row.suggestion else None

    def _all_choices(self):
        choices, unresolved = {}, []
        for row in self.rows:
            if row.copy:
                continue
            count = self._count(row)
            if count is None or (count and row.issue):
                unresolved.append(f"第{row.number}巻")
            else:
                choices[row.number] = count
        return choices, unresolved

    def _confirm_all(self):
        choices, unresolved = self._all_choices()
        if unresolved:
            self.status.setText("終端または0枚の指定が必要です：" + "、".join(unresolved))
            return
        self._confirm(choices)

    def _confirm(self, choices):
        if not choices or self.worker is not None:
            return
        rows = {row.number: row for row in self.rows}
        def origin(number):
            row = rows[number]
            if number in self.choices:
                return "手動修正"
            if row.confirmed is not None:
                return "保存済み"
            return "自動候補・要確認" if row.suggestion.status != "high" else "自動候補"
        summary = "\n".join(f"第{number}巻　{count} 枚（{origin(number)}）" for number, count in choices.items())
        summary += "\n\n上記の追加枚数をまとめて確定しますか？"
        if not self._ask(summary):
            return
        preview = self.rows

        def save(check, _progress):
            plan = self._fresh_plan()
            return plan, confirm_reviews(self.root, plan, preview, choices, check=check)

        self._start(save, self._loaded, "選択内容を再検証して保存中…")


def _load_thumbnails(requests, canceled):
    result = {}
    for key, path in requests.items():
        if canceled.is_set():
            break
        try:
            result[key] = _preview_png(decode_material_page(path), (48, 64))
        except (BadZipFile, OSError, ValueError):
            result[key] = None
    return result
