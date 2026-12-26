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
from screenshot_crawler.volume_reference import NativeVolumeReference, authors_match, work_title_key

from .inventory import FinalizationError, InputArchive, InputInventory
from .planner import Boundary, MappingDraft, Supplement, row_label
from .reference_sources import reference_location

_PART = re.compile(r"\(\s*([1-9][0-9]*)\s*\)$|\(?\s*(前編|中編|後編)\s*\)?$")
# Include unsupported units to reject their split numbers as custom counters, too.
_KANJI_CHARS = "〇零一二三四五六七八九十百千壱壹弐貳貮参參肆伍陸漆捌玖拾佰仟阡万萬億兆廿卅"
_KANJI_HEADER = re.compile(rf"^(第\s*)?([{_KANJI_CHARS}0-9]+)\s*(話|回)")
_KANJI_SECOND_HEADER = re.compile(
    rf"(?:^|[\s/+&])(?:第\s*)?[{_KANJI_CHARS}]+\s*(?:話|回)(?=$|[\s(/+&])",
)
_KANJI_ALIASES = str.maketrans({
    "零": "〇", "壱": "一", "壹": "一", "弐": "二", "貳": "二", "貮": "二",
    "参": "三", "參": "三", "肆": "四", "伍": "五", "陸": "六", "漆": "七",
    "捌": "八", "玖": "九", "拾": "十", "佰": "百", "仟": "千", "阡": "千",
})
_SPECIAL = re.compile(
    r"番外|外伝|特典|おまけ|試し読み|[0-9]+[/-][0-9]+|(?<![0-9])[0-9]+\.[0-9]+(?!\w)"
    r"|第\s*[0-9]+(?:\.[0-9]+)?\s*話|#\s*[0-9]+\s*話"
    r"|(?:#|act\.|episode\.)\s*[0-9]+",
    re.IGNORECASE,
)
_COUNTER = re.compile(
    r"^(?P<prefix>(?:[#♭]|[^\W\d_]{0,24})[.:]?\s*)"
    r"(?:\((?P<bracket>[0-9]{1,6})\)|(?P<number>[0-9]{1,6}))"
    r"(?P<suffix>[^\W\d_]{0,16})(?P<separator>[.:]?)(?P<rest>.*)$",
    re.IGNORECASE,
)
_WRAPPERS = {"【": "】", "[": "]", "≪": "≫", "〈": "〉"}
_EXTRA = re.compile(
    r"番外|外伝|特典|おまけ|試し読み|特別編|休載|イラスト|オフショット|告知|お知らせ|予告"
    r"|(?:^|\W)PR(?:$|\W)", re.IGNORECASE,
)
_NON_CHAPTER = re.compile(
    r"巻|巻目|vol|volume|book|season|シーズン|期|年|月|日|版|円|ポイント|ページ数"
    r"|最終話|最終回|最終章|読み切り|読切", re.IGNORECASE,
)
_COMMON_PREFIXES = frozenset({
    "#", "♭", "act", "episode", "chapter", "scene", "lesson", "mission", "turn", "step", "day",
})


@dataclass(frozen=True, slots=True)
class Chapter:
    number: int
    part: int | str | None
    subtitle: str


def _kanji_number(value: str) -> int | None:
    """Read an explicit chapter counter, never numbers inside its subtitle or part."""
    value = value.translate(_KANJI_ALIASES)
    digits = "〇一二三四五六七八九"
    if re.fullmatch(r"[〇一二三四五六七八九]{1,6}", value):
        number = int("".join(str(digits.index(char)) for char in value))
    elif value and re.fullmatch(
        r"(?:[一二三四五六七八九]?千)?(?:[一二三四五六七八九]?百)?"
        r"(?:[一二三四五六七八九]?十)?[一二三四五六七八九]?", value,
    ):
        number, digit = 0, 0
        for char in value:
            if char in digits:
                digit = digits.index(char)
            else:
                number += (digit or 1) * {"十": 10, "百": 100, "千": 1000}[char]
                digit = 0
        number += digit
    else:
        return None
    return number or None


def _counter(value: str | None) -> tuple[Chapter, str, bool] | None:
    text = (value or "").strip()
    # Preserve circled split numbers before NFKC, including inside a header wrapper.
    text = re.sub(r"[①-⑳](?=[】\]≫〉]?$)",
                  lambda match: f"({ord(match[0]) - ord('①') + 1})", text)
    text = normalized(text)
    if _EXTRA.search(text):
        return None
    if text[:1] in _WRAPPERS:
        closing = text.find(_WRAPPERS[text[0]], 1)
        if closing < 0:
            return None
        text = text[1:closing] + " " + text[closing + 1:].strip()
    text = text.strip()
    header = _KANJI_HEADER.match(text)
    if header is not None and any(char in _KANJI_CHARS for char in header[2]):
        number = _kanji_number(header[2])
        if number is None:
            return None
        text = f"{header[1] or ''}{number}{header[3]}{text[header.end():]}"
    text = re.sub(r"^((?:第\s*)?[0-9]+)\s+(話|回)(?=\s|\(|$)", r"\1\2", text)
    match = _COUNTER.fullmatch(text.strip())
    if match is None:
        return None
    number = int(match["number"] or match["bracket"])
    prefix = match["prefix"].strip().rstrip(".:").casefold()
    suffix = match["suffix"].casefold()
    separator, rest = match["separator"], match["rest"]
    inline_part = re.fullmatch(r"(話|回)(前編|中編|後編)", suffix)
    if inline_part:
        suffix, rest = inline_part[1], inline_part[2] + rest
    if (number == 0 or _NON_CHAPTER.fullmatch(prefix) or _NON_CHAPTER.fullmatch(suffix)
            or separator == "." and rest[:1].isdigit()):
        return None
    if (rest and not separator
            and not re.match(r"\s|\(|[-・:]?\(?[前中後]編|[「『]", rest)):
        return None
    if not prefix and suffix in {"st", "nd", "rd", "th"}:
        ordinal = ("th" if 10 <= number % 100 <= 20
                   else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th"))
        unit = re.fullmatch(r"\s+([A-Za-z]+)(?:\s+(.*))?", rest)
        if suffix != ordinal or unit is None:
            return None
        suffix, rest = "ordinal " + unit[1].casefold(), unit[2] or ""
    rest = rest.strip()
    if _SPECIAL.search(rest) or _KANJI_SECOND_HEADER.search(rest):
        return None
    leading_part = re.match(r"^\(\s*([1-9][0-9]*)\s*\)(?:\s+|$)", rest)
    part: int | str | None = int(leading_part[1]) if leading_part else None
    if leading_part:
        rest = rest[leading_part.end():].strip()
    split = _PART.search(rest)
    if split:
        if part is not None:
            return None
        part = int(split[1]) if split[1] else split[2]
        rest = rest[:split.start()].strip()
        if split[2] and rest in {"-", "・", ":"}:
            rest = ""
    for tail in [rest, *re.findall(r"[/+&]\s*(.+)", rest)]:
        second = _COUNTER.fullmatch(tail)
        if (second is not None and (second["prefix"].strip() or second["suffix"])
                and (tail != rest or (
                    second["prefix"].strip().rstrip(".:").casefold() == prefix
                    and second["suffix"].casefold() == suffix
                ))
                and (not second["rest"] or second["rest"][:1].isspace())):
            return None
    if re.search(r"[~〜～]|^[-–—.・]\s*[0-9]+", rest):
        return None
    common = ((prefix in {"", "第"} and suffix in {"話", "回"})
              or prefix in _COMMON_PREFIXES and not suffix)
    template = f"{prefix}|{'()' if match['bracket'] else ''}|{suffix}|{separator}"
    return Chapter(number, part, rest), template, common


def chapter(value: str | None) -> Chapter | None:
    candidate = _counter(value)
    return candidate[0] if candidate is not None and candidate[2] else None


def chapter_labels(values: list[str | None]) -> list[Chapter | None]:
    """Recognize custom counters only with a consistent ordered run in this Work."""
    candidates = [_counter(value) for value in values]
    templates: dict[str, list[int]] = defaultdict(list)
    for candidate in candidates:
        if candidate is not None:
            templates[candidate[1]].append(candidate[0].number)
    proven = set()
    for template, numbers in templates.items():
        distinct = list(dict.fromkeys(numbers))
        if (len(distinct) < 3 or numbers != sorted(numbers) and numbers != sorted(numbers, reverse=True)
                or not any(abs(a - b) == abs(b - c) == 1
                           for a, b, c in zip(distinct, distinct[1:], distinct[2:]))):
            continue
        proven.add(template)
    return [candidate[0] if candidate is not None and (candidate[2] or candidate[1] in proven)
            else None for candidate in candidates]


def _group_index(labels: list[Chapter | None]) -> dict[int, list[tuple[int, Chapter]]]:
    groups: dict[int, list[tuple[int, Chapter]]] = defaultdict(list)
    for index, label in enumerate(labels):
        if label is not None:
            groups[label.number].append((index, label))
    return dict(groups)


def _reference_groups(
    episodes: tuple[ReferenceEpisode, ...], last_position: int, labels: list[Chapter | None],
) -> dict[int, list[tuple[int, Chapter]]]:
    groups: dict[int, list[tuple[int, Chapter]]] = defaultdict(list)
    for index, episode in enumerate(episodes):
        if episode.position > last_position:
            continue
        label = labels[index]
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
        # Keep the observed separation guard until a new reference is matched.
        # Removing a named group must not append its inputs to a manual main volume.
        supplements=(),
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
    if (work_title_key(work.title) != work_title_key(reference.title)
            or work.author and reference.author and not authors_match(work.author, reference.author)):
        return base, ("参照作品の作品名・著者・版に差があります。手動で設定してください。",)
    if (not matching_registration and not edition_confirmed
            and not (work.author and reference.author)):
        return base, ("別サイトの作品と版が同じことを確認してください。",)
    numbered = tuple(area for area in reference.ranges if area.volume is not None)
    if reference.issues or not numbered:
        return base, reference.issues or ("確定できる巻区間がありません。",)
    partial_reference = isinstance(reference, PiccomaReference) and bool(reference.unmapped_books)
    active = [
        row for row in inventory.rows
        if row.status != "excluded" and row.source.id not in base.excluded
    ]
    row_positions = {row.source.id: index for index, row in enumerate(active)}
    classes = {row.source_id: row for row in base.classifications}
    kinds = [classes[row.source.id].kind if row.source.id in classes else row.kind for row in active]
    episode_labels = chapter_labels([
        (row.item.order_label or row.item.item_title) if kind == "episode" else None
        for row, kind in zip(active, kinds, strict=True)
    ])
    last_numbered = numbered[-1].end
    reference_labels = chapter_labels([
        episode.title if episode.position <= last_numbered.position else None
        for episode in reference.episodes
    ])
    actual_groups = _group_index(episode_labels)
    reference_groups = _reference_groups(reference.episodes, last_numbered.position, reference_labels)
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
    issues = list(reference.notices) if isinstance(reference, PiccomaReference) else []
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
    if last is None and partial_reference and not exclusively_exact and (matched or base.boundaries):
        end = _cross_site_end(
            last_numbered, reference.episodes, active, actual_groups, reference_groups,
            episode_labels, reference_labels, reference.site,
        )
        if end is not None:
            last = active[end].source.id
    separate_sources = []
    supplements = []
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
            group = reference.episodes[area.start.position - 1:area.end.position]
            covered = [same_product[episode.external_id] for episode in group
                       if episode.external_id in same_product]
            named = any(book.number is None and book.label == area.label for book in reference.books)
            unique = all(sum(row.source.site == reference.site
                             and row.source.external_id == episode.external_id for row in active) == 1
                         for episode in group)
            if (named and len(covered) == len(group) and unique
                    and covered == list(range(covered[0], covered[0] + len(covered)))
                    and all(active[index].status == "ready" for index in covered)):
                supplements.append(Supplement(area.label, tuple(sources)))
            else:
                issues.append(f"『{area.label}』の別冊区間を確定できません。入力の欠落・順序・取得状態を確認してください。")
    if (last is None and not partial_reference and not exclusively_exact
            and (matched or base.boundaries) and active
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
        supplements=tuple(supplements),
    ), tuple(issues)


def _cross_site_end(
    end: ReferenceEpisode, episodes: tuple[ReferenceEpisode, ...], rows: list[InputArchive],
    local_groups, ref_groups, local_labels, ref_labels, reference_site: str,
) -> int | None:
    label = ref_labels[end.position - 1]
    if label is None:
        return None
    group = ref_groups.get(label.number, [])
    if not group or group[-1][0] != end.position - 1:
        return None
    start = _cross_site_start(
        episodes[group[0][0]], rows, local_groups, ref_groups, local_labels, ref_labels,
        reference_site,
    )
    return local_groups[label.number][-1][0] if start is not None else None


def _cross_site_start(
    start: ReferenceEpisode, rows: list[InputArchive], local_groups, ref_groups, local_labels, ref_labels,
    reference_site: str,
) -> int | None:
    reference_chapter = ref_labels[start.position - 1]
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
