"""Compare the planned initial episode and record explicit per-volume decisions."""

from __future__ import annotations

import hashlib
import io
import zlib
from contextlib import nullcontext
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from .frontmatter import (
    current_mapping,
    decode_material_page,
    decode_page,
    frontmatter_lock,
    load_frontmatter_state,
    load_material,
    material_page_paths,
    merge_volume_starts,
)
from .frontmatter_matching import (
    ALGORITHM_VERSION,
    CENTRAL_DISTANCE,
    MIN_CANDIDATE_GAP,
    PRIMARY_DISTANCE,
    PageMatch,
    Suggestion,
    compare,
    describe,
)
from .inventory import (
    FinalizationCancelled,
    FinalizationError,
    FinalizationStale,
    checked_path,
    digest,
    file_state,
)
from .packaging import page_members
from .planner import VolumePlan
from .storage import input_identity, read_json, work_file, write_json

_ALGORITHM = {"version": ALGORITHM_VERSION, "primary": PRIMARY_DISTANCE,
              "central": CENTRAL_DISTANCE, "gap": MIN_CANDIDATE_GAP}


def _noop():
    pass


@dataclass(frozen=True, slots=True)
class BodyPage:
    archive: Path
    member: str
    sha256: str
    file_identity: tuple[int, int, int]
    page_count: int

    def preview(self):
        path = checked_path(self.archive)
        if file_state(path) != self.file_identity:
            raise FinalizationStale("確認中に本編ZIPが変わりました")
        with ZipFile(path) as archive:
            members = page_members(archive, path, self.page_count)[:3]
            info = next((member for member in members if member.filename == self.member), None)
            if info is None:
                raise FinalizationStale("確認中に本編のページ順が変わりました")
            data = archive.read(info)
        if file_state(path) != self.file_identity or hashlib.sha256(data).hexdigest() != self.sha256:
            raise FinalizationStale("確認中に本編ZIPが変わりました")
        return decode_page(io.BytesIO(data), Path(self.member).suffix)


@dataclass(frozen=True, slots=True)
class ReviewVolume:
    number: int
    snapshot: dict
    mapping: dict | None = None
    material: dict | None = None
    pages: tuple[Path, ...] = ()
    body: tuple[BodyPage, ...] = ()
    suggestion: Suggestion | None = None
    confirmed: int | None = None
    stale: bool = False
    issue: str = ""
    copy: bool = False


def _review_state(root: Path, plan: VolumePlan):
    path = work_file(root, "frontmatter/review", plan.inventory.work.work_key)
    work = input_identity(plan.inventory)
    state = read_json(path) or {"schema_version": 1, "work": work, "volumes": {}}
    if state.get("work") != work or not isinstance(state.get("volumes"), dict):
        raise FinalizationError("巻頭確認記録が現在のWorkと一致しません")
    return path, state


def _body_pages(row, check, *, evaluate):
    if row is None or row.path is None or row.artifact is None or row.page_count is None:
        return (), ()
    path = checked_path(row.path)
    before = file_state(path)
    if before != row.file_state:
        raise FinalizationStale("本編ZIPが変わりました。入力を再読込してください")
    pages, signatures = [], []
    with ZipFile(path) as archive:
        for info in page_members(archive, path, row.page_count)[:3]:
            check()
            data = archive.read(info)
            pages.append(BodyPage(path, info.filename, hashlib.sha256(data).hexdigest(), before, row.page_count))
            with decode_page(io.BytesIO(data), Path(info.filename).suffix) as image:
                if evaluate:
                    signatures.append(describe(image))
    if file_state(path) != before:
        raise FinalizationStale("検証中に本編ZIPが変わりました")
    return tuple(pages), tuple(signatures)


def _compare_material(paths, body, check):
    signatures = []
    for path in paths:
        check()
        with decode_material_page(path) as image:
            signatures.append(describe(image))
    return compare(signatures, list(body))


def _saved_suggestion(previous, token, page_count, body_count):
    if previous.get("suggestion_input") != token or previous.get("algorithm") != _ALGORITHM:
        return None
    try:
        data = dict(previous["suggestion"])
        data['matches'] = tuple(PageMatch(**match) for match in data.get('matches', ()))
        value = Suggestion(**data)
    except (KeyError, TypeError, ValueError):
        return None
    if (value.status not in {"high", "review", "unknown"} or not isinstance(value.reason, str)
            or type(value.sequence) is not int or not 0 <= value.sequence <= body_count):
        return None
    for number, maximum in ((value.count, page_count), (value.material_page, page_count),
                            (value.body_page, body_count), (value.distance, 256), (value.runner_up, 256)):
        if number is not None and (type(number) is not int or not 0 <= number <= maximum):
            return None
    if value.material_page == 0 or value.body_page == 0:
        return None
    if len(value.matches) != body_count:
        return None
    for index, match in enumerate(value.matches, 1):
        if (type(match.body_page) is not int or match.body_page != index
                or type(match.qualified) is not bool or not isinstance(match.method, str)
                or match.method not in {'page', 'center'}):
            return None
        for number, maximum in ((match.material_page, page_count), (match.distance, 255),
                                (match.runner_up, 255)):
            if number is not None and (type(number) is not int or not 0 <= number <= maximum):
                return None
        if match.material_page == 0:
            return None
        if match.qualified and (match.material_page is None or match.distance is None
                               or match.distance > (CENTRAL_DISTANCE if match.method == 'center' else PRIMARY_DISTANCE)
                               or match.runner_up is not None and match.runner_up - match.distance < MIN_CANDIDATE_GAP):
            return None
    if value.status == "high" and (value.body_page != 1 or value.material_page is None
                                   or value.count != value.material_page - 1 or value.sequence != 3
                                   or len(value.matches) != 3
                                   or any(not match.qualified or match.material_page != value.material_page + index
                                          for index, match in enumerate(value.matches))):
        return None
    if value.status != 'high' and value.count is not None:
        return None
    return value


def _volume_review(root, plan, state, volume, source_id, previous, *, evaluate, check):
    key = plan.inventory.work.work_key
    mapping = current_mapping(plan, state, volume, source_id)
    planned = next((entry for entry in plan.volumes if entry.number == volume), None)
    row = planned.rows[0] if planned is not None and planned.rows[0].source.id == source_id else None
    body, pages, material, issue = (), (), None, ""
    try:
        body, body_signatures = _body_pages(row, check, evaluate=evaluate)
    except (BadZipFile, OSError, zlib.error, FinalizationError) as exc:
        if isinstance(exc, (FinalizationCancelled, FinalizationStale)):
            raise
        issue = f"本編先頭画像を確認できません: {exc}"
    try:
        material = load_material(root, key, volume, allow_stale=True,
                                 expected_volume_start_source_id=source_id)
        if material is not None:
            if mapping is None or material.get("stale"):
                issue = "紐付けまたは巻開始が変わりました。素材を再準備してください"
            else:
                pages = material_page_paths(root, key, volume, check)
    except (OSError, FinalizationError) as exc:
        if isinstance(exc, FinalizationCancelled):
            raise
        issue = str(exc)
    if not body and not issue:
        issue = "確定した巻開始の話ZIPを確認できません"
    if not material and not issue:
        issue = "巻頭素材を準備してください"
    preceding = next((entry for entry in reversed(plan.inventory.rows)
                      if row is not None and row.position is not None and entry.position is not None
                      and entry.position < row.position and entry.status != "excluded"), None)
    included = {item.source.id for entry in plan.volumes for item in entry.rows}
    if preceding is not None and preceding.source.id not in included:
        issue = "開始話の直前に未収録の入力があります。実際の先頭を確認してください"

    snapshot = {
        "start_source_id": source_id,
        "mapping": digest(mapping) if mapping else None,
        "material": digest(material) if material else None,
        "pages_verified": bool(pages),
        "omitted_predecessor": preceding.source.id if preceding and preceding.source.id not in included else None,
        "body": ({"item": row.item.id, "source": row.source.id, "artifact": row.artifact.id,
                  "hashes": [page.sha256 for page in body]} if body else None),
    }
    token = digest(snapshot)
    saved_confirmation = previous.get("confirmed")
    approved = saved_confirmation.get("count") if isinstance(saved_confirmation, dict) else None
    stale = saved_confirmation is not None and (
        type(approved) is not int or not 0 <= approved <= len(pages) or bool(approved and (not body or issue))
        or saved_confirmation.get("input") != token
    )
    confirmed = None if stale else approved
    suggestion = None
    if evaluate and body and pages and not issue:
        try:
            suggestion = _compare_material(pages, body_signatures, check)
        except (OSError, FinalizationError) as exc:
            if isinstance(exc, FinalizationCancelled):
                raise
            issue = str(exc)
    elif not issue:
        suggestion = _saved_suggestion(previous, token, len(pages), len(body))
    return ReviewVolume(volume, snapshot, mapping, material, pages, body, suggestion,
                        confirmed, stale, issue)


def read_reviews(root, plan, *, evaluate=False, check=_noop, progress=lambda _message: None):
    """Read current inputs and stored decisions. Explicit detection saves suggestions."""
    work_key = plan.inventory.work.work_key
    with frontmatter_lock(root, work_key) if evaluate else nullcontext():
        path, state = _review_state(root, plan)
        mapping, mapping_token, _ = load_frontmatter_state(root, plan.inventory)
        rows = [ReviewVolume(entry.number, {}, copy=True) for entry in plan.volumes if entry.mode == "copy"]
        for volume, source_id in merge_volume_starts(plan).items():
            check()
            if evaluate:
                progress(f"第{volume}巻を照合中…")
            previous = state["volumes"].get(str(volume), {})
            row = _volume_review(root, plan, mapping, volume, source_id, previous,
                                 evaluate=evaluate, check=check)
            rows.append(row)
            if evaluate:
                state["volumes"][str(volume)] = {
                    **previous, "suggestion_input": digest(row.snapshot), "algorithm": _ALGORITHM,
                    "suggestion": asdict(row.suggestion) if row.suggestion else None,
                }
        check()
        if evaluate:
            write_json(path, state)
        else:
            _, latest_mapping, _ = load_frontmatter_state(root, plan.inventory)
            _, latest_state = _review_state(root, plan)
            if mapping_token != latest_mapping or state != latest_state:
                raise FinalizationStale("確認中に巻頭設定が変わりました。再読込してください")
        return tuple(sorted(rows, key=lambda row: row.number))


def confirm_reviews(root, plan, preview, choices, *, check=_noop):
    """Resolve selected ends against the same material and first episode preview."""
    with frontmatter_lock(root, plan.inventory.work.work_key):
        current = {row.number: row for row in read_reviews(root, plan, check=check)}
        shown = {row.number: row for row in preview}
        path, state = _review_state(root, plan)
        for number, count in choices.items():
            row = current.get(number)
            before = shown.get(number)
            if (row is None or before is None or row.copy or before.snapshot != row.snapshot
                    or (before.confirmed, before.stale) != (row.confirmed, row.stale)):
                raise FinalizationStale("巻頭の素材、本編、または承認が変わりました。再読込してください")
            if type(count) is not int or not 0 <= count <= len(row.pages) or (count and (not row.body or row.issue)):
                raise FinalizationError("照合できる素材と本編を確認し、挿入枚数を指定してください")
            key = str(number)
            state["volumes"][key] = {**state["volumes"].get(key, {}), "confirmed": {
                "input": digest(row.snapshot), "count": count,
            }}
            current[number] = replace(row, confirmed=count, stale=False)
        check()
        write_json(path, state)
        return tuple(current.values())


def plan_frontmatter(root: Path, plan: VolumePlan, *, check=_noop) -> VolumePlan:
    """Bind every merged volume to its current explicit approval for preview/apply."""
    current = {row.number: row for row in read_reviews(root, plan, check=check) if not row.copy}
    selections = []
    problems = []
    for volume in plan.volumes:
        if volume.mode == "copy" or volume.number is None:
            continue
        row = current.get(volume.number)
        if row is None or row.confirmed is None:
            reason = "入力変更により承認失効" if row and row.stale else "未確定"
            detail = f"（{row.issue}）" if row and row.issue else ""
            problems.append(f"第{volume.number}巻 {reason}{detail}")
        else:
            selections.append(row)
    if problems:
        raise FinalizationError("巻頭ページの確定が必要です。\n" + "\n".join(problems))
    return replace(plan, frontmatter=tuple(selections))


def frontmatter_evidence(plan: VolumePlan) -> list[dict] | None:
    if plan.frontmatter is None:
        return None
    return [{
        "volume": row.number, "added_count": row.confirmed, "approval_input": row.snapshot,
        "mapping": row.mapping,
        "material": ({"generation": row.material["generation"], "source": row.material["source"],
                      "authorization_basis": row.material["authorization_basis"],
                      "pages": row.material["pages"]} if row.material else None),
    } for row in plan.frontmatter]
