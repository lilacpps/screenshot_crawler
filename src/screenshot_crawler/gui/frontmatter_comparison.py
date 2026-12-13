"""Ordered frontmatter/body comparison and an explicit insertion boundary."""

from __future__ import annotations

import io
from threading import Event

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from screenshot_crawler.maintenance.volume_builder.frontmatter import decode_material_page
from screenshot_crawler.maintenance.volume_builder.inventory import FinalizationCancelled


def _png(image, size=None):
    with image:
        if size is not None:
            image.thumbnail(size)
        stream = io.BytesIO()
        image.convert('RGBA').save(stream, 'PNG')
    return stream.getvalue()


def _pixmap(data):
    pixmap = QPixmap()
    pixmap.loadFromData(data)
    return pixmap


def load_pair(row, material_page, body_page, check):
    check()
    left = _png(decode_material_page(row.pages[material_page - 1]))
    check()
    right = _png(row.body[body_page - 1].preview()) if row.body else b''
    check()
    return left, right


def comparison_input(row, count, check):
    anchor = row.suggestion
    material_page = (min(count + 1, len(row.pages)) if count is not None
                     else (anchor.material_page if anchor else None) or 1)
    body_page = 1 if count is not None else (anchor.body_page if anchor else None) or 1
    thumbnails = []
    for path in row.pages:
        check()
        thumbnails.append(_png(decode_material_page(path), (72, 92)))
    bodies = []
    for body in row.body:
        check()
        bodies.append(_png(body.preview(), (72, 92)))
    return {'material_page': material_page, 'body_page': body_page,
            'thumbnails': thumbnails, 'bodies': bodies,
            'images': load_pair(row, material_page, body_page, check)}


class _ImagePreviewDialog(QDialog):
    """Inspect images independently of choosing what is inserted."""

    def __init__(self, owner, row, count, prepared):
        super().__init__(owner)
        self.row = row
        self.worker_type = owner.worker_type
        self.boundary = count
        self.accepted_count = None
        self.material_page = prepared['material_page']
        self.body_page = prepared['body_page']
        self.worker = None
        self.cancel = Event()
        self.closing = False
        self.loaded_pair = (self.material_page, self.body_page)
        self._syncing = False
        self.setWindowTitle(f'第{row.number}巻：巻頭素材と保存ZIPの比較・追加範囲')
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1440, 980)
        layout = QVBoxLayout(self)
        guide = QLabel('画像順は左 → 右、「枚目」は画像ファイルの並び順です。画像クリックは比較対象の切替です。'
                       '保存ZIPの1枚目と同じ素材を表示し、下の「この素材を保存ZIPの1枚目として指定」を押すと、その直前までを追加します。')
        guide.setWordWrap(True)
        layout.addWidget(guide)
        self.evidence = QLabel(row.suggestion.reason if row.suggestion else '自動照合の結果はありません。画像で確認してください。')
        self.evidence.setWordWrap(True)
        self.evidence.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.evidence)
        self.material_buttons = []
        self.body_buttons = []
        self.strips = []
        self.material_layout = self._strip(layout, '巻頭素材：取得した順序', prepared['thumbnails'], True)
        self.boundary_marker = QLabel('│\n保存ZIPへ')
        self.boundary_marker.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.boundary_marker.setStyleSheet('color: #205b42; font-weight: bold;')
        self._strip(layout, '保存ZIP：先頭からの順序（最大3枚）', prepared['bodies'], False)
        legend = QLabel('緑：追加する範囲　青：先頭3枚の連続一致　橙の点線：最良候補の参考位置（照合NG）　▶：表示中')
        legend.setWordWrap(True)
        layout.addWidget(legend)
        tools = QHBoxLayout()
        layout.addLayout(tools)
        for text, action in (('素材 前へ', lambda: self._select_material(self.material_page - 1)),
                             ('素材 次へ', lambda: self._select_material(self.material_page + 1)),
                             ('拡大 ＋', lambda: self._zoom(1.25)),
                             ('縮小 −', lambda: self._zoom(0.8)),
                             ('原寸 100%', self._original), ('全体表示', self._fit)):
            self._button(tools, text, action)
        self.synchronize = QCheckBox('拡大・移動を同期')
        self.synchronize.setChecked(True)
        tools.addWidget(self.synchronize)
        self.show_order = QCheckBox('順序一覧')
        self.show_order.setChecked(True)
        self.show_order.toggled.connect(self._toggle_order)
        self.show_order.setToolTip('一覧を隠すと比較画像を広く表示できます。取り込み境界は下に表示したままです。')
        tools.addWidget(self.show_order)
        self.overlay = QCheckBox('重ね合わせ')
        self.overlay.setToolTip('画像全体を同じ枠に合わせる簡易表示です。本文位置の自動補正は行いません。')
        self.overlay.toggled.connect(self._draw_overlay)
        tools.addWidget(self.overlay)
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.setValue(50)
        self.opacity.setMaximumWidth(100)
        self.opacity.setToolTip('重ねる保存画像の濃さ')
        self.opacity.valueChanged.connect(self._draw_overlay)
        tools.addWidget(self.opacity)
        panes = QHBoxLayout()
        layout.addLayout(panes, 1)
        self.views, self.pane_labels = [], []
        self.overlay_item = None
        for index in range(2):
            column = QVBoxLayout()
            label = QLabel()
            self.pane_labels.append(label)
            heading = QHBoxLayout()
            heading.addWidget(label, 1)
            if index == 1:
                self._button(heading, '保存 前へ', lambda: self._select_body(self.body_page - 1))
                self._button(heading, '保存 次へ', lambda: self._select_body(self.body_page + 1))
            column.addLayout(heading)
            view = QGraphicsView(QGraphicsScene(self))
            view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            column.addWidget(view, 1)
            panes.addLayout(column, 1)
            self.views.append(view)
            for axis in ('horizontal', 'vertical'):
                bar = getattr(view, axis + 'ScrollBar')()
                bar.valueChanged.connect(lambda value, side=index, direction=axis: self._sync_scroll(side, direction, value))
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        choices = QHBoxLayout()
        layout.addLayout(choices)
        self.start_button = self._button(choices, 'この素材を保存ZIPの1枚目として指定',
                                         lambda: self._set_boundary(self.material_page - 1))
        self.end_button = self._button(choices, '手動：この素材まで追加',
                                       lambda: self._set_boundary(self.material_page))
        self._button(choices, '追加なし（0枚）', lambda: self._set_boundary(0))
        choices.addStretch()
        self.apply_button = self._button(choices, 'この追加範囲を使う', self._apply)
        self._button(choices, '閉じる', self.reject)
        self._show_pair(prepared['images'])
        self._update_labels()

    def _button(self, layout, text, action):
        button = QPushButton(text)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    def _strip(self, parent_layout, title, images, material):
        row_widget = QWidget()
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel(title))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(140 if material else 120)
        strip = QWidget()
        cards = QHBoxLayout(strip)
        cards.setContentsMargins(3, 1, 3, 1)
        buttons = self.material_buttons if material else self.body_buttons
        for index, data in enumerate(images, 1):
            button = QToolButton()
            button.setIcon(QIcon(_pixmap(data)))
            button.setIconSize(QSize(56, 64))
            button.setMinimumWidth(94)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.clicked.connect(lambda _, page=index: self._select_material(page) if material else self._select_body(page))
            buttons.append(button)
            cards.addWidget(button)
        cards.addStretch()
        scroll.setWidget(strip)
        row.addWidget(scroll, 1)
        parent_layout.addWidget(row_widget)
        self.strips.append(row_widget)
        return cards

    def _toggle_order(self, checked):
        for strip in self.strips:
            strip.setVisible(checked)
        QTimer.singleShot(0, self._fit)

    def _update_labels(self):
        suggestion = self.row.suggestion
        matches = suggestion.matches if suggestion else ()
        strong = bool(suggestion and suggestion.status == 'high')
        self.material_layout.removeWidget(self.boundary_marker)
        if self.boundary is not None:
            self.material_layout.insertWidget(self.boundary, self.boundary_marker)
        self.boundary_marker.setVisible(self.boundary is not None)
        for index, button in enumerate(self.material_buttons, 1):
            references = [match for match in matches if match.material_page == index and match.within_limit]
            labels = [f'{"▶ " if index == self.material_page else ""}素材 {index}']
            added = self.boundary is not None and index <= self.boundary
            labels.append('追加する' if added else '追加しない' if self.boundary is not None else '範囲未指定')
            if references:
                labels.append('本編' + '/'.join(str(match.body_page) for match in references)
                              + (' と連続一致' if strong else ' の最良候補'))
            button.setText('\n'.join(labels))
            border = '2px solid #2677bb' if strong and references else (
                '2px dashed #cc8f24' if references else '2px solid #3f9b7b' if added else '1px solid #999')
            button.setStyleSheet(f'QToolButton {{ border: {border}; background: {"#e1f2e9" if added else "#ffffff"}; color: #202020; }}')
            button.setToolTip('クリックは表示画像の変更です。追加範囲は下のボタンで指定してください。')
        for index, button in enumerate(self.body_buttons, 1):
            match = next((item for item in matches if item.body_page == index), None)
            detail = f'最良：素材{match.material_page}' if match and match.material_page else '判定不可'
            button.setText(f'{"▶ " if index == self.body_page else ""}保存 {index}枚目\n{detail}')
            button.setToolTip(self._match_text(match))
        self.pane_labels[0].setText(f'巻頭素材 {self.material_page} / {len(self.row.pages)}枚目（取得順）')
        if self.row.body:
            total = getattr(self.row.body[self.body_page - 1], 'page_count', len(self.row.body))
            self.pane_labels[1].setText(f'保存ZIP {self.body_page} / {total}枚目（ZIP内の並び順）')
            archive = getattr(self.row.body[self.body_page - 1], 'archive', None)
            self.pane_labels[1].setToolTip(str(archive) if archive else '')
        else:
            self.pane_labels[1].setText('保存ZIPの比較画像なし')
        match = next((item for item in matches if item.body_page == self.body_page), None)
        detail = self._match_text(match)
        if self.boundary is None:
            result = '追加範囲は未指定です。保存ZIPの1枚目と同じ素材を表示して指定してください。'
        elif self.boundary == 0:
            result = '完成品：保存ZIPの1枚目 → 最後。巻頭素材は追加しません。'
        else:
            result = f'完成品：巻頭素材1〜{self.boundary}枚目を追加 │ 保存ZIPの1枚目 → 最後'
            if self.boundary < len(self.row.pages):
                result += f'\n取り込み境界：素材{self.boundary}枚目まで追加／素材{self.boundary + 1}枚目以降は追加しません。'
        self.summary.setText(result + ('\n' + detail if detail else ''))
        ready = self.worker is None and self.loaded_pair == (self.material_page, self.body_page)
        usable = bool(self.row.body and not self.row.issue)
        self.start_button.setEnabled(ready and usable and self.body_page == 1)
        self.start_button.setToolTip('保存ZIPの1枚目を表示した状態で指定します。途中ページとの一致では指定しません。')
        self.end_button.setEnabled(ready and usable)
        self.apply_button.setEnabled(ready and self.boundary is not None and (self.boundary == 0 or usable))

    @staticmethod
    def _match_text(match):
        if match is None or match.material_page is None:
            return 'この保存画像の最良候補を判定できません。'
        method = '中央領域' if match.method == 'center' else '全体／余白除去'
        next_score = str(match.runner_up) if match.runner_up is not None else 'なし'
        return (f'保存{match.body_page}枚目 → 最良は素材{match.material_page}枚目：'
                f'距離{match.distance}、次点{next_score}、{method}。'
                + ('距離・候補差の条件を通過。' if match.qualified else '距離または候補差の条件を満たしません。'))

    def _set_boundary(self, count):
        self.boundary = count
        self._update_labels()

    def _select_material(self, page):
        if 1 <= page <= len(self.row.pages):
            self.material_page = page
            self._request_pair()

    def _select_body(self, page):
        if not 1 <= page <= len(self.row.body):
            return
        self.body_page = page
        if self.boundary is not None and self.boundary + page <= len(self.row.pages):
            self.material_page = self.boundary + page
        elif self.row.suggestion:
            match = next((item for item in self.row.suggestion.matches if item.body_page == page), None)
            if match and match.material_page:
                self.material_page = match.material_page
        self._request_pair()

    def _request_pair(self):
        if self.worker is not None:
            self._update_labels()
            return
        pair = (self.material_page, self.body_page)
        if self.loaded_pair == pair:
            self._update_labels()
            return
        self.loading_pair = pair
        self.worker = self.worker_type(lambda _progress: load_pair(self.row, *pair, self._check))
        self.worker.signals.succeeded.connect(self._loaded, Qt.ConnectionType.QueuedConnection)
        self.worker.signals.failed.connect(self._failed, Qt.ConnectionType.QueuedConnection)
        self._update_labels()
        QThreadPool.globalInstance().start(self.worker)

    def _check(self):
        if self.cancel.is_set():
            raise FinalizationCancelled('比較画面を閉じました')

    def _loaded(self, images):
        self.worker = None
        if self.closing:
            return super().reject()
        self.loaded_pair = self.loading_pair
        if self.loaded_pair == (self.material_page, self.body_page):
            self._show_pair(images)
        self._request_pair()

    def _failed(self, error):
        self.worker = None
        if self.closing:
            return super().reject()
        self.evidence.setText(str(error))
        self._update_labels()

    def _show_pair(self, images):
        self.images = images
        self.overlay_item = None
        for view, data in zip(self.views, images):
            view.scene().clear()
            if data:
                view.scene().addPixmap(_pixmap(data))
        self._draw_overlay()
        self._fit()

    def _draw_overlay(self, *_args):
        if self.overlay_item is not None:
            self.views[0].scene().removeItem(self.overlay_item)
            self.overlay_item = None
        if self.overlay.isChecked() and all(self.images):
            left, right = map(_pixmap, self.images)
            right = right.scaled(left.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            self.overlay_item = self.views[0].scene().addPixmap(right)
            self.overlay_item.setPos((left.width() - right.width()) / 2, (left.height() - right.height()) / 2)
            self.overlay_item.setOpacity(self.opacity.value() / 100)

    def _sync_scroll(self, side, axis, value):
        if self._syncing or not self.synchronize.isChecked():
            return
        self._syncing = True
        try:
            source = getattr(self.views[side], axis + 'ScrollBar')()
            other = getattr(self.views[1 - side], axis + 'ScrollBar')()
            fraction = (value - source.minimum()) / max(1, source.maximum() - source.minimum())
            other.setValue(round(other.minimum() + fraction * (other.maximum() - other.minimum())))
        finally:
            self._syncing = False

    def _zoom(self, factor):
        views = self.views if self.synchronize.isChecked() else self.views[:1]
        if all(0.05 <= view.transform().m11() * factor <= 8 for view in views):
            for view in views:
                view.scale(factor, factor)

    def _original(self):
        for view in self.views:
            view.resetTransform()

    def _fit(self):
        for view in self.views:
            rect = view.scene().itemsBoundingRect()
            if not rect.isEmpty():
                view.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._fit)

    def _apply(self):
        if self.apply_button.isEnabled():
            self.accepted_count = self.boundary
            super().accept()

    def reject(self):
        if self.worker is not None:
            self.closing = True
            self.cancel.set()
        else:
            super().reject()
