"""Editor shared by new and existing GUI execution presets."""

from __future__ import annotations

from collections import Counter

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from screenshot_crawler.management.schedule_requests import (
    action_capabilities,
    validate_schedule_choices,
)
from screenshot_crawler.management.schedule_store import ScheduleConfig

ACTION_LABELS = {
    "batch_run": "Batch Run",
    "grant_only": "Grant-only",
    "discover_incremental": "Incremental Discovery",
    "discover_full": "Full Discovery",
}
WEEKDAY_LABELS = ("月", "火", "水", "木", "金", "土", "日")
RESOURCE_WARNING = "Batch Run と Grant-only は、対応サイトの無料チケットなどの利用権を消費する場合があります。"


class ScheduleDialog(QDialog):
    def __init__(self, site_counts: Counter[str], config: ScheduleConfig | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("スケジュールを編集" if config else "スケジュールを追加")
        self.resize(650, 590)
        self.config: ScheduleConfig | None = None
        self._site_counts = site_counts
        self._selected_sites = set(config.sites if config else ())
        self._saved_resources = dict(config.resources_by_site if config else ())
        self._site_controls: dict[str, tuple[QCheckBox, QComboBox]] = {}
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name_edit = QLineEdit(config.name if config else "")
        self.time_edit = QLineEdit(config.time if config else "09:00")
        self.time_edit.setMaxLength(5)
        form.addRow("名前", self.name_edit)
        form.addRow("時刻 (HH:mm / JST)", self.time_edit)
        weekdays = QHBoxLayout()
        self.weekdays = tuple(QCheckBox(name) for name in WEEKDAY_LABELS)
        for index, checkbox in enumerate(self.weekdays):
            checkbox.setChecked(config is None or index in config.weekdays)
            weekdays.addWidget(checkbox)
        daily = QPushButton("毎日")
        daily.clicked.connect(self._select_daily)
        weekdays.addWidget(daily)
        weekdays.addStretch()
        form.addRow("曜日", weekdays)
        self.enabled = QCheckBox("定期実行を有効にする")
        self.enabled.setChecked(bool(config and config.enabled))
        form.addRow("個別設定", self.enabled)
        self.action = QComboBox()
        for value, label in ACTION_LABELS.items():
            self.action.addItem(label, value)
        self.action.setCurrentIndex(self.action.findData(config.action if config else "discover_incremental"))
        form.addRow("処理", self.action)
        self.limit = QLineEdit(str(config.limit) if config and config.limit is not None else "")
        self.limit.setPlaceholderText("空欄で無制限")
        self.limit_label = QLabel()
        form.addRow(self.limit_label, self.limit)
        layout.addLayout(form)

        self.all_sites = QCheckBox("対応する全サイトを対象にする（今後追加される対応サイトを含む）")
        self.all_sites.setChecked(bool(config and config.all_sites))
        layout.addWidget(self.all_sites)
        default_row = QHBoxLayout()
        self.default_label = QLabel("全サイトの既定 Resource")
        self.default_resource = QComboBox()
        self.default_resource.addItem("選択してください", None)
        self.default_resource.addItem("all（Site Policy が対応する全 Resource）", "all")
        if config and config.default_resource:
            self.default_resource.setCurrentIndex(self.default_resource.findData(config.default_resource))
        default_row.addWidget(self.default_label)
        default_row.addWidget(self.default_resource, 1)
        layout.addLayout(default_row)

        self.site_scroll = QScrollArea()
        self.site_scroll.setWidgetResizable(True)
        layout.addWidget(self.site_scroll, 1)
        self.approval = QCheckBox("保存する対象と Resource で、利用権を消費する可能性を承認する")
        self.approval.setChecked(bool(config and config.allow_resource_consumption))
        self.approval.setToolTip(RESOURCE_WARNING)
        self.resource_warning = QLabel(RESOURCE_WARNING)
        self.resource_warning.setWordWrap(True)
        layout.addWidget(self.resource_warning)
        layout.addWidget(self.approval)
        self.full_warning = QLabel()
        self.full_warning.setWordWrap(True)
        layout.addWidget(self.full_warning)
        self.full_approval = QCheckBox("対象サイト全体のFull Discoveryを承認する")
        self.full_approval.setChecked(bool(config and config.allow_full_discovery))
        layout.addWidget(self.full_approval)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #ae2d25")
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("キャンセル")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.action.currentIndexChanged.connect(self._action_changed)
        self.all_sites.toggled.connect(self._scope_changed)
        self.default_resource.currentIndexChanged.connect(self._reset_approval)
        self._rebuild_sites()

    def _select_daily(self) -> None:
        for checkbox in self.weekdays:
            checkbox.setChecked(True)

    def _reset_approval(self) -> None:
        self.approval.setChecked(False)
        self.full_approval.setChecked(False)

    def _capture_draft(self) -> None:
        self._selected_sites = {site for site, (check, _) in self._site_controls.items() if check.isChecked()}
        self._saved_resources = {
            site: combo.currentData() for site, (_, combo) in self._site_controls.items()
            if combo.currentData() is not None
        }

    def _action_changed(self) -> None:
        self._capture_draft()
        self._reset_approval()
        self._rebuild_sites()

    def _scope_changed(self) -> None:
        self._reset_approval()
        self._update_scope_controls()

    def _rebuild_sites(self) -> None:
        action = self.action.currentData()
        capabilities = action_capabilities(action)
        is_grant = action == "grant_only"
        self.limit_label.setText("最大試行数 / サイト" if is_grant else "最大取得数 / サイト")
        self.limit_label.setVisible(not action.startswith("discover_"))
        self.limit.setVisible(not action.startswith("discover_"))
        can_consume = action in {"batch_run", "grant_only"}
        self.approval.setVisible(can_consume)
        self.resource_warning.setVisible(can_consume)
        self.full_approval.setVisible(action == "discover_full")
        self.full_warning.setVisible(action == "discover_full")
        site_panel = QWidget()
        rows = QVBoxLayout(site_panel)
        self._site_controls.clear()
        for site in sorted(capabilities.keys() | self._selected_sites | self._saved_resources.keys()):
            count = self._site_counts[site]
            note = "（Watchlist に未登録）" if not count else f"（{count} key）"
            if site not in capabilities:
                note += " 対応外"
            check = QCheckBox(site + note)
            check.setChecked(site in self._selected_sites)
            resource = QComboBox()
            resource.addItem("指定なし / 全サイトの既定", None)
            if site in capabilities and is_grant:
                resource.addItem("all", "all")
                for value in capabilities[site]:
                    resource.addItem(value, value)
            saved = self._saved_resources.get(site)
            if saved is not None and resource.findData(saved) == -1:
                resource.addItem(f"{saved}（現在は対応外）", saved)
            if saved is not None:
                resource.setCurrentIndex(resource.findData(saved))
            resource.setVisible(is_grant)
            check.toggled.connect(self._scope_changed)
            resource.currentIndexChanged.connect(self._reset_approval)
            row = QHBoxLayout()
            row.addWidget(check, 1)
            row.addWidget(resource, 1)
            rows.addLayout(row)
            self._site_controls[site] = check, resource
        rows.addStretch()
        self.site_scroll.setWidget(site_panel)
        self._update_scope_controls()

    def _update_scope_controls(self) -> None:
        all_sites = self.all_sites.isChecked()
        all_grants = all_sites and self.action.currentData() == "grant_only"
        self.default_label.setVisible(all_grants)
        self.default_resource.setVisible(all_grants)
        for check, resource in self._site_controls.values():
            check.setEnabled(not all_sites)
            resource.setEnabled(all_sites or check.isChecked())
        selected = [site for site, (check, _) in self._site_controls.items()
                    if all_sites or check.isChecked()]
        scope = "対応する全サイト" if all_sites else ", ".join(selected) or "未選択"
        count = sum(self._site_counts[site] for site in selected)
        self.full_warning.setText(
            f"対象: {scope} / 現在 {count} key。Incremental対象OFFと今後追加する作品も含め、"
            "アーカイブを除く全登録作品を実行時の最新Watchlistから選びます。"
        )

    def _save(self) -> None:
        self._capture_draft()
        action = self.action.currentData()
        all_sites = self.all_sites.isChecked()
        sites = () if all_sites else tuple(self._selected_sites)
        is_grant = action == "grant_only"
        limit = self.limit.text().strip() if not action.startswith("discover_") else ""
        try:
            config = ScheduleConfig(
                name=self.name_edit.text(), time=self.time_edit.text().strip(),
                weekdays=tuple(day for day, checkbox in enumerate(self.weekdays) if checkbox.isChecked()),
                action=action, enabled=self.enabled.isChecked(), all_sites=all_sites, sites=sites,
                resources_by_site=tuple(
                    (site, resource) for site, resource in self._saved_resources.items()
                    if is_grant and (all_sites or site in sites)
                ),
                default_resource=self.default_resource.currentData() if is_grant and all_sites else None,
                limit=int(limit) if limit else None,
                allow_resource_consumption=self.approval.isChecked() if action in {"grant_only", "batch_run"} else False,
                allow_full_discovery=self.full_approval.isChecked() if action == "discover_full" else False,
            )
            validate_schedule_choices(config)
        except (ValueError, TypeError) as exc:
            self.error.setText(str(exc))
            return
        self.config = config
        self.accept()
