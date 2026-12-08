"""Produce a deterministic, inspectable volume plan from explicit row decisions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .inventory import InputArchive, InputInventory

if TYPE_CHECKING:
    from .frontmatter_review import ReviewVolume

MAX_VOLUME = 99_999


@dataclass(frozen=True, slots=True)
class Boundary:
    source_id: int
    volume: int
    basis: str = "manual"


@dataclass(frozen=True, slots=True)
class Classification:
    source_id: int
    kind: str
    volume: int | None = None


@dataclass(frozen=True, slots=True)
class OutputNaming:
    title: str
    author: str
    volume_count: int
    completed: bool = True
    source_url: str = ""
    source_digest: str = ""


@dataclass(frozen=True, slots=True)
class MappingDraft:
    boundaries: tuple[Boundary, ...] = ()
    classifications: tuple[Classification, ...] = ()
    excluded: tuple[int, ...] = ()
    last_episode: int | None = None
    last_episode_is_auto: bool = False
    unresolved_volumes: tuple[int, ...] = ()
    reference_evidence: str | None = None
    separate_sources: tuple[int, ...] = ()
    output_naming: OutputNaming | None = None


@dataclass(frozen=True, slots=True)
class PlannedVolume:
    number: int
    mode: str
    rows: tuple[InputArchive, ...]

    @property
    def page_count(self) -> int:
        return sum(row.page_count or 0 for row in self.rows)


@dataclass(frozen=True, slots=True)
class VolumePlan:
    inventory: InputInventory
    draft: MappingDraft
    volumes: tuple[PlannedVolume, ...]
    omissions: tuple[InputArchive, ...]
    blockers: tuple[str, ...]
    frontmatter: tuple[ReviewVolume, ...] | None = None

    @property
    def ready(self) -> bool:
        return bool(self.volumes) and not self.blockers


def valid_volume(value: object) -> bool:
    return type(value) is int and 1 <= value <= MAX_VOLUME


def row_label(row: InputArchive) -> str:
    return row.item.item_title or row.item.order_label or f"Item {row.item.id}"


def build_plan(inventory: InputInventory, draft: MappingDraft) -> VolumePlan:
    blockers = list(inventory.blockers)
    omissions: list[InputArchive] = []
    groups: dict[int, tuple[str, list[InputArchive]]] = {}
    scope = {row.source.id: row for row in inventory.rows if row.status != "excluded"}
    starts = {entry.source_id: entry for entry in draft.boundaries}
    classes = {entry.source_id: entry for entry in draft.classifications}
    excluded = set(draft.excluded)
    separate = set(draft.separate_sources)
    if (len(starts) != len(draft.boundaries) or len(classes) != len(draft.classifications)
            or not (set(starts) | set(classes) | excluded | separate) <= scope.keys()):
        blockers.append("設定に重複または現在の範囲外のSourceがあります")
    closing = scope.get(draft.last_episode)
    if draft.last_episode is not None and closing is None:
        blockers.append("最終収録話が現在の範囲にありません")
    last_position = closing.position if closing else None
    previous_volume = 0
    current: int | None = None
    merged = False

    def start_volume(number: int, mode: str, row: InputArchive) -> None:
        nonlocal previous_volume
        if number in groups or number <= previous_volume:
            blockers.append(f"{row_label(row)}: 第{number}巻が重複、または巻順が逆転しています")
            return
        groups[number] = (mode, [row])
        previous_volume = number

    for source_id, row in scope.items():
        boundary = starts.get(source_id)
        override = classes.get(source_id)
        label = row_label(row)
        kind, number = row.kind, row.volume
        if override:
            if not row.needs_classification or (kind == "volume" and override.kind != "volume"):
                blockers.append(f"{label}: 確認済み種別は変更できません")
            kind, number = override.kind, override.volume
        if row.status == "invalid":
            blockers.append(f"{label}: {row.issue}")
            current = None
            continue
        if source_id in excluded:
            if boundary or source_id == draft.last_episode:
                blockers.append(f"{label}: 境界と除外を同時に指定できません")
            if kind != "episode":
                current = None
            omissions.append(row)
            continue
        if source_id in separate:
            blockers.append(f"{label}: 参照一覧の別冊に属します。本編の出力範囲から除外してください")
            current = None
            continue
        if row.status != "ready":
            blockers.append(f"{label}: {row.issue}。範囲から除く場合は明示してください")
            if kind != "episode" or boundary:
                current = None
            continue
        if kind == "volume":
            current = None
            if boundary or source_id == draft.last_episode:
                blockers.append(f"{label}: 既存巻は話の境界に指定できません")
            if valid_volume(number):
                start_volume(number, "copy", row)
            else:
                blockers.append(f"{label}: 実巻番号を指定してください")
            continue
        if kind != "episode":
            blockers.append(f"{label}: 入力種別を確認してください")
            current = None
            continue
        if last_position is not None and (row.position is None or row.position > last_position):
            blockers.append(f"{label}: 最終収録話より後の入力を除外または再指定してください")
            continue
        if boundary:
            if not valid_volume(boundary.volume):
                blockers.append(f"{label}: 有効な実巻番号を指定してください")
                current = None
                continue
            current = boundary.volume
            start_volume(current, "merge", row)
            merged = True
        elif current is None:
            blockers.append(f"{label}: 巻開始位置が未指定です")
        elif current in groups and groups[current][0] == "merge":
            groups[current][1].append(row)
    if merged and closing is None:
        blockers.append("最終収録話を指定してください")
    if closing and not any(
        mode == "merge" and any(row.source.id == closing.source.id for row in rows)
        for mode, rows in groups.values()
    ):
        blockers.append("最終収録話は統合対象の取得済み話ZIPを選んでください")
    manually_resolved = {boundary.volume for boundary in draft.boundaries if boundary.basis == "manual"}
    blockers.extend(f"第{number}巻: 照合できない巻開始話を手動で確認してください"
                    for number in draft.unresolved_volumes if number not in manually_resolved)
    return VolumePlan(
        inventory, draft,
        tuple(PlannedVolume(number, mode, tuple(rows)) for number, (mode, rows) in groups.items()),
        tuple(omissions), tuple(blockers),
    )
