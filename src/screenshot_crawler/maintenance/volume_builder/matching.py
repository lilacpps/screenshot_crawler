"""Match only reference boundaries against the existing Work's ordered inputs."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from itertools import pairwise

from screenshot_crawler.site_adapters.piccoma.volume_mapping import (
    PiccomaReference,
    ReferenceEpisode,
    make_reference,
    normalized,
    product_id,
)
from screenshot_crawler.volume_reference import NativeVolumeReference

from .inventory import FinalizationError, InputArchive, InputInventory
from .planner import Boundary, MappingDraft, row_label
from .reference_sources import reference_location

_CHAPTER = re.compile(
    r"^(?:第\s*([1-9][0-9]*)\s*話|(?:#|act\.|episode\.)\s*([1-9][0-9]*))"
    r"(?=\s|[（(]|$)\s*(.*)$", re.IGNORECASE,
)
_PART = re.compile(r"\(\s*([1-9][0-9]*)\s*\)$|\(?\s*(前編|中編|後編)\s*\)?$")
_SPECIAL = re.compile(
    r"番外|外伝|特典|おまけ|試し読み|[0-9]+[/-][0-9]+|(?<![0-9])[0-9]+\.[0-9]+(?!\w)"
    r"|(?:第|#)\s*[0-9]+\s*話",
)
_CIRCLED = re.compile("[①-⑳]$")


@dataclass(frozen=True, slots=True)
class Chapter:
    number: int
    part: int | str | None
    subtitle: str


def chapter(value: str | None) -> Chapter | None:
    text = _CIRCLED.sub(lambda match: f"({ord(match[0]) - ord('①') + 1})", (value or "").strip())
    text = normalized(text)
    match = _CHAPTER.fullmatch(text)
    if match is None or _SPECIAL.search(match[3]):
        return None
    number = int(match[1] or match[2])
    rest = match[3]
    split = _PART.search(rest)
    part: int | str | None = None
    if split:
        part = int(split[1]) if split[1] else split[2]
        rest = rest[:split.start()].strip()
    if re.search(r"[~〜～]|^[-–—.・]\s*[0-9]+", rest):
        return None
    return Chapter(number, part, rest)


def _group_index(labels: list[Chapter | None]) -> dict[int, list[tuple[int, Chapter]]]:
    groups: dict[int, list[tuple[int, Chapter]]] = defaultdict(list)
    for index, label in enumerate(labels):
        if label is not None:
            groups[label.number].append((index, label))
    return dict(groups)


def _reference_groups(
    episodes: tuple[ReferenceEpisode, ...], last_position: int,
) -> dict[int, list[tuple[int, Chapter]]]:
    groups: dict[int, list[tuple[int, Chapter]]] = defaultdict(list)
    for index, episode in enumerate(episodes):
        if episode.position > last_position:
            continue
        label = chapter(episode.title)
        if label is not None:
            groups[label.number].append((index, label))
            continue
        # A listing row may finish one chapter and start the next. Expand only
        # this explicit split notation; local combined ZIPs remain ambiguous.
        parts = normalized(episode.title).split("/")
        if len(parts) != 2:
            continue
        left, right = (chapter(part.strip()) for part in parts)
        if (left is not None and right is not None
                and not left.subtitle and not right.subtitle
                and type(left.part) is int and left.part >= 2
                and right.number == left.number + 1 and right.part == 1):
            groups[left.number].append((index, left))
            groups[right.number].append((index, right))
    return dict(groups)


def _valid_group(group: list[tuple[int, Chapter]]) -> bool:
    if not group or any(a[0] + 1 != b[0] for a, b in pairwise(group)):
        return False
    parts = [value.part for _, value in group]
    if len(parts) == 1:
        return parts == [None]
    return parts in (["前編", "後編"], ["前編", "中編", "後編"],
                     list(range(1, len(parts) + 1)))


def _neighbors(group: list[tuple[int, Chapter]], labels: list[Chapter | None]) -> set[int]:
    left = next((item.number for item in reversed(labels[:group[0][0]]) if item), None)
    right = next((item.number for item in labels[group[-1][0] + 1:] if item), None)
    number = group[0][1].number
    return {value for value, expected in ((left, number - 1), (right, number + 1))
            if value is not None and value == expected}


def _compatible_subtitles(left: list[tuple[int, Chapter]], right: list[tuple[int, Chapter]]) -> bool:
    a = {label.subtitle for _, label in left if label.subtitle}
    b = {label.subtitle for _, label in right if label.subtitle}
    return len(a) <= 1 and len(b) <= 1 and (not a or not b or a == b)


def clear_automatic(draft: MappingDraft) -> MappingDraft:
    return replace(
        draft, boundaries=tuple(entry for entry in draft.boundaries if entry.basis == "manual"),
        last_episode=None if draft.last_episode_is_auto else draft.last_episode,
        last_episode_is_auto=False, unresolved_volumes=(), reference_evidence=None,
        separate_sources=(),
    )


def reference_from_data(data: dict) -> PiccomaReference | NativeVolumeReference:
    from screenshot_crawler.site_adapters.piccoma.volume_mapping import ReferenceBook

    try:
        if "site" in data:
            native = NativeVolumeReference.from_dict(data)
            if reference_location(native.url) != (native.site, native.product, native.url):
                raise ValueError("reference listing changed")
            return native
        observed = make_reference(
            data["product"],
            (data["title"], data["author"], tuple(ReferenceEpisode(**row) for row in data["episodes"])),
            (data["title"], tuple(ReferenceBook(**row) for row in data["books"])),
        )
        if observed.evidence_digest != data["evidence_digest"] or observed.url != data["url"]:
            raise ValueError("reference evidence changed")
    except (KeyError, TypeError, ValueError) as exc:
        raise FinalizationError("保存した公開巻情報を検証できません。取得し直してください") from exc
    return replace(observed, observed_at=data["observed_at"])


def registered_reference(inventory: InputInventory, reference: PiccomaReference | NativeVolumeReference) -> bool:
    registered = {url for site, url in inventory.source_reference_urls if site == reference.site}
    if registered:
        return registered == {reference.url}
    return reference.site == "piccoma" and {
        product_id(url) for url in inventory.piccoma_urls
    } == {reference.product}


def match_reference(
    inventory: InputInventory, draft: MappingDraft, reference: PiccomaReference | NativeVolumeReference,
    *, edition_confirmed: bool = False,
) -> tuple[MappingDraft, tuple[str, ...]]:
    base = clear_automatic(draft)
    work = inventory.work
    matching_registration = registered_reference(inventory, reference)
    if (normalized(work.title) != normalized(reference.title)
            or work.author and reference.author and normalized(work.author) != normalized(reference.author)):
        return base, ("参照作品の作品名・著者・版に差があります。手動で設定してください。",)
    if (not matching_registration and not edition_confirmed
            and not (work.author and reference.author)):
        return base, ("別サイトの作品と版が同じことを確認してください。",)
    numbered = tuple(area for area in reference.ranges if area.volume is not None)
    if reference.issues or not numbered:
        return base, reference.issues or ("確定できる巻区間がありません。",)
    active = [
        row for row in inventory.rows
        if row.status != "excluded" and row.source.id not in base.excluded
    ]
    row_positions = {row.source.id: index for index, row in enumerate(active)}
    classes = {row.source_id: row for row in base.classifications}
    kinds = [classes[row.source.id].kind if row.source.id in classes else row.kind for row in active]
    episode_labels = [
        chapter(row.item.order_label or row.item.item_title) if kind == "episode" else None
        for row, kind in zip(active, kinds, strict=True)
    ]
    last_numbered = numbered[-1].end
    reference_labels = [
        chapter(episode.title) if episode.position <= last_numbered.position else None
        for episode in reference.episodes
    ]
    actual_groups = _group_index(episode_labels)
    reference_groups = _reference_groups(reference.episodes, last_numbered.position)
    copied = {
        (classes[row.source.id].volume if row.source.id in classes else row.volume): index
        for index, (row, kind) in enumerate(zip(active, kinds, strict=True))
        if kind == "volume" and row.status == "ready"
    }
    fixed = {boundary.volume: row_positions[boundary.source_id] for boundary in base.boundaries
             if boundary.source_id in row_positions}
    fixed.update(copied)
    reference_ids = {episode.external_id for episode in reference.episodes}
    same_product = {
        row.source.external_id: index
        for index, (row, kind) in enumerate(zip(active, kinds, strict=True))
        if kind == "episode" and row.source.site == reference.site
        and (row.source.external_id in reference_ids if reference.site == "zeblack"
             else row.source.external_id.startswith(f"{reference.product}:"))
    }
    exclusively_exact = len(same_product) == sum(kind == "episode" for kind in kinds)
    matched = []
    issues = []
    unresolved = []
    for area in numbered:
        group = reference.episodes[area.start.position - 1:area.end.position]
        covered = [same_product[episode.external_id] for episode in group
                   if episode.external_id in same_product]
        if area.volume in copied:
            numbers = {
                label.number for label in reference_labels[area.start.position - 1:area.end.position]
                if label is not None
            }
            if covered or not exclusively_exact and any(number in actual_groups for number in numbers):
                unresolved.append(area.volume)
                issues.append(f"第{area.volume}巻: 既存巻と話ZIPの範囲が重複しています。")
            continue
        if area.volume in fixed:
            continue
        exact = same_product.get(area.start.external_id)
        if exclusively_exact and not covered:
            continue
        index = exact if exact is not None else _cross_site_start(
            area.start, active, actual_groups, reference_groups, episode_labels, reference_labels, reference.site,
        )
        too_late_or_early = index is not None and any(
            (other < area.volume and at >= index)
            or (other > area.volume and at <= index)
            for other, at in fixed.items()
        )
        incomplete_exact = covered and (
            len(covered) != len(group)
            or covered != list(range(covered[0], covered[0] + len(covered)))
        )
        if (index is None or too_late_or_early or active[index].status != "ready"
                or incomplete_exact):
            unresolved.append(area.volume)
            message = f"第{area.volume}巻: 取得順で開始話 {area.start.title} を一意に確定できません。"
            expected_chapter = reference_labels[area.start.position - 1]
            if exact is not None:
                candidates = [exact]
            elif expected_chapter is not None:
                candidates = [at for at, _ in actual_groups.get(expected_chapter.number, ())]
            else:
                candidates = []
            if candidates:
                hints = "、".join(
                    f"取得順{active[at].position or '不明'} {row_label(active[at])}" for at in candidates[:4]
                )
                if len(candidates) > 4:
                    hints += f"、ほか{len(candidates) - 4}件"
                message += f" 開始話の候補（手動確認） {hints}"
            issues.append(message)
        else:
            fixed[area.volume] = index
            matched.append(Boundary(active[index].source.id, area.volume, reference.site))
    last_index = same_product.get(last_numbered.external_id)
    last = base.last_episode
    if last is None and exclusively_exact and last_index is not None and active[last_index].status == "ready":
        last = active[last_index].source.id
    separate_sources = []
    for area in reference.ranges:
        if area.volume is not None:
            continue
        sources = [
            active[same_product[episode.external_id]].source.id
            for episode in reference.episodes[area.start.position - 1:area.end.position]
            if episode.external_id in same_product
        ]
        if sources:
            separate_sources.extend(sources)
            issues.append(f"『{area.label}』の入力があります。本編の出力範囲を確認してください。")
    if (last is None and not exclusively_exact and (matched or base.boundaries) and active
            and all(area.volume is not None for area in reference.ranges)
            and kinds[-1] == "episode" and active[-1].status == "ready"):
        last = active[-1].source.id
    if last is None and (matched or unresolved):
        issues.append("最終収録話をGUIで指定してください。")
    return replace(
        base, boundaries=(*base.boundaries, *matched), last_episode=last,
        last_episode_is_auto=last is not None and base.last_episode is None,
        unresolved_volumes=tuple(unresolved), reference_evidence=reference.evidence_digest,
        separate_sources=tuple(separate_sources),
    ), tuple(issues)


def _cross_site_start(
    start: ReferenceEpisode, rows: list[InputArchive], local_groups, ref_groups, local_labels, ref_labels,
    reference_site: str,
) -> int | None:
    reference_chapter = chapter(start.title)
    if reference_chapter is None:
        return None
    reference = ref_groups.get(reference_chapter.number, [])
    local = local_groups.get(reference_chapter.number, [])
    if not _valid_group(local) or not _valid_group(reference) or reference[0][0] != start.position - 1:
        return None
    if (len({rows[index].source.site for index, _ in local}) != 1
            or any(rows[index].source.site == reference_site for index, _ in local)
            or any(rows[index].status != "ready" for index, _ in local)
            or not _compatible_subtitles(reference, local)):
        return None
    if not (_neighbors(local, local_labels) & _neighbors(reference, ref_labels)):
        return None
    return local[0][0]
