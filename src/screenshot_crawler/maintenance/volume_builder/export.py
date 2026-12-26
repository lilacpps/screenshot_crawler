"""Publish a verified Work directory under Catalog and destination exclusion."""

from __future__ import annotations

import shutil
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from uuid import UUID, uuid4

from screenshot_crawler.catalog.job_lock import CatalogJobLock
from screenshot_crawler.catalog.service import CatalogService
from screenshot_crawler.core.packaging import archive_stem, safe_component
from screenshot_crawler.maintenance.work_deletion_gate import (
    assert_work_deletion_gate_clear,
    work_deletion_admission_lock,
)
from screenshot_crawler.watchlist.service import WatchlistService

from .frontmatter import frontmatter_lock
from .frontmatter_review import frontmatter_evidence, plan_frontmatter
from .inventory import (
    FinalizationCancelled,
    FinalizationError,
    FinalizationStale,
    checked_path,
    digest,
    file_state,
    read_inventory,
)
from .packaging import archive_hash, inspect_volume, write_verified_volume
from .planner import VolumePlan, build_plan, row_label, valid_volume
from .storage import input_identity, load_draft, load_reference, read_json, work_file, write_json


def _no_op(*_args):
    return None


@dataclass(frozen=True, slots=True)
class ExportResult:
    directory: Path
    manifest: Path
    status: str


def _key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def _overlap(left: Path, right: Path) -> bool:
    a = tuple(_key(part) for part in left.parts)
    b = tuple(_key(part) for part in right.parts)
    return a[:len(b)] == b or b[:len(a)] == a


def _safe_name(name: str) -> bool:
    candidate = PureWindowsPath(name)
    reserved = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    reserved.update(f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in "123456789¹²³")
    return (
        bool(name) and name.rstrip(" .") == name and candidate.name == name
        and not any(ord(char) < 32 or char in '\\/:*?"<>|' for char in name)
        and name.split(".", 1)[0].rstrip().upper() not in reserved
        and len(name.encode("utf-16-le")) // 2 <= 255
    )


def _check_length(path: Path) -> None:
    if len(str(path).encode("utf-16-le")) // 2 > 259:
        raise FinalizationError(f"Windowsのパス上限を超えます。短い出力先を指定してください: {path}")


def _reject_alias(path: Path) -> None:
    if path.parent.is_dir():
        for entry in path.parent.iterdir():
            if _key(entry.name) == _key(path.name) and entry.name != path.name:
                raise FinalizationError(f"大文字小文字または正規化名が衝突します: {entry}")


def output_names(plan: VolumePlan, root: Path) -> tuple[Path, tuple[str, ...]]:
    work = plan.inventory.work
    metadata = {"title": work.title, "genre": work.genre, "author": work.author}
    _, title, genre, _, _ = archive_stem(metadata)
    highest = max(
        [volume.number for volume in plan.volumes if volume.number is not None]
        + [row.volume or 0 for row in plan.inventory.rows],
        default=0,
    )
    width = 3 if highest >= 100 else 2
    names = tuple(
        archive_stem({**metadata, "order": (
            f"別冊-{volume.label}" if volume.number is None else f"第{volume.number:0{width}d}巻"
        )})[0] + ".zip"
        for volume in plan.volumes
    )
    if not all(_safe_name(part) for part in (genre, title, *names)):
        raise FinalizationError("完成品のフォルダ名またはZIP名がWindowsで使えません")
    if len(set(map(_key, names))) != len(names):
        raise FinalizationError("完成品のZIP名が衝突します")
    folder = title
    naming = plan.draft.output_naming
    if naming is not None:
        if (not valid_volume(naming.volume_count)
                or type(naming.completed) is not bool or not naming.title.strip() or not naming.author.strip()):
            raise FinalizationError("作品フォルダー名の書誌を確認してください")
        if [volume.number for volume in plan.volumes if volume.number is not None] != list(range(1, naming.volume_count + 1)):
            raise FinalizationError("BOOK☆WALKERの全巻数と生成対象の巻が一致しません")
        folder = (f"{safe_component(naming.title, fallback='作品名不明')}_"
                  f"{safe_component(naming.author, fallback='著者不明')}_"
                  f"全{naming.volume_count:02d}巻" + ("(完結)" if naming.completed else ""))
        if not _safe_name(folder):
            raise FinalizationError("作品フォルダー名がWindowsで使えません")
    destination = root / genre / folder
    for name in names:
        _check_length(destination / name)
    return destination, names


@contextmanager
def _locked(
    catalog: Path, watchlist: Path, library: Path, management: Path, root: Path,
) -> Iterator[tuple[Path, Path]]:
    library = checked_path(library)
    management = checked_path(management)
    root = checked_path(root)
    status_root = library.parent / "crawl-status"
    if (_overlap(root, library) or _overlap(root, status_root)
            or _overlap(root, management) or _overlap(library, management)
            or any(_overlap(root, checked_path(path)) for path in (catalog, watchlist))):
        raise FinalizationError("入力ライブラリ・取得ステータス・管理領域・出力先を別の場所にしてください")
    _reject_alias(root)
    with ExitStack() as locks:
        with work_deletion_admission_lock(catalog):
            assert_work_deletion_gate_clear(catalog)
            locks.enter_context(CatalogService(catalog).job_lock())
        locks.enter_context(WatchlistService(watchlist).edit_lock())
        locks.enter_context(CatalogJobLock(checked_path(root / "work-finalization")))
        yield root, management


def _directory_id(path: Path) -> list[int] | None:
    path = checked_path(path)
    if not path.exists():
        return None
    if not path.is_dir():
        raise FinalizationError(f"フォルダと同じ名前のファイルがあります: {path}")
    info = path.stat()
    return [info.st_dev, info.st_ino]


def _fingerprint_directory(
    path: Path, expected_names: set[str], check: Callable[[], None],
) -> dict[str, str]:
    if _directory_id(path) is None or {entry.name for entry in path.iterdir()} != expected_names:
        raise FinalizationError(f"想定外のファイルがあるか、完成品フォルダがありません: {path}")
    return {name: archive_hash(path / name, check) for name in sorted(expected_names)}


def _rename(source: Path, destination: Path) -> None:
    checked_path(source)
    checked_path(destination)
    _reject_alias(destination)
    if destination.exists():
        raise FinalizationError(f"公開／復旧先が既に存在します: {destination}")
    source.rename(destination)


def _journal_path(management: Path, work_key: str) -> Path:
    manifest = work_file(management, "finalization", work_key)
    return checked_path(manifest.with_suffix(".pending.json"))


def export_pending(management: Path, work_key: str) -> bool:
    return _journal_path(management, work_key).exists()


def _ownership(plan: VolumePlan, catalog: Path) -> dict:
    return {**input_identity(plan.inventory), "catalog_path": str(catalog.resolve())}


def _operation_paths(destination: Path, operation: str) -> tuple[Path, Path]:
    if UUID(operation).hex != operation:
        raise FinalizationError("復旧記録の操作IDに対応できません")
    stage = destination.parent / f".building-{operation}"
    backup = destination.parent / f".previous-{operation}"
    return checked_path(stage), checked_path(backup)


def _remove_stage(stage: Path, directory_id: list[int] | None, names: set[str]) -> None:
    actual = _directory_id(stage)
    if actual is None:
        return
    if actual != directory_id or any(entry.name not in names for entry in stage.iterdir()):
        raise FinalizationError(f"ステージングフォルダの所有を確認できません: {stage}")
    for entry in stage.iterdir():
        file_state(checked_path(entry))
        entry.unlink()
    stage.rmdir()


def _recover(path: Path, manifest: Path, root: Path, journal: dict) -> Path:
    destination = checked_path(Path(journal["output"]))
    if not destination.is_relative_to(root) or len(destination.relative_to(root).parts) != 2:
        raise FinalizationError("復旧記録と現在の出力先が一致しません")
    old_output = checked_path(Path(journal.get("old_output", journal["output"])))
    if not old_output.is_relative_to(root) or len(old_output.relative_to(root).parts) != 2:
        raise FinalizationError("旧完成品の復旧先と出力ルートが一致しません")
    stage, backup = _operation_paths(destination, journal["operation"])
    stage_id, old_id = journal["stage_id"], journal["old_id"]
    names = set(journal["names"])
    current = read_json(manifest)
    committed = current is not None and current.get("operation") == journal["operation"]
    published_id = _directory_id(destination)
    backup_id = _directory_id(backup)
    if committed:
        if (published_id != stage_id or stage_id is None or (backup_id != old_id)
                or _directory_id(stage) is not None
                or _fingerprint_directory(destination, names, _no_op) != journal["new_hashes"]):
            raise FinalizationError("公開済み出力と記録の一致を確認できません")
    else:
        if stage_id is not None and published_id == stage_id:
            if _fingerprint_directory(destination, names, _no_op) != journal["new_hashes"]:
                raise FinalizationError("公開済みの新しい巻が変更されており復旧できません")
            _rename(destination, stage)
            published_id = None
        if backup_id is not None:
            if (backup_id != old_id or _directory_id(old_output) is not None
                    or _fingerprint_directory(backup, set(journal["old_hashes"]), _no_op)
                    != journal["old_hashes"]):
                raise FinalizationError("退避した完成品の所有を確認できません")
            _rename(backup, old_output)
        elif old_id is not None and _directory_id(old_output) != old_id:
            raise FinalizationError("復旧すべき旧完成品がありません")
        elif old_id is None and published_id is not None:
            # The destination was created by another writer before publication.
            # Never move it; the still-owned stage can be discarded.
            pass
        _remove_stage(stage, stage_id, names)
    path.unlink()
    return destination


def recover_export(
    work_key: str, *, catalog: Path, watchlist: Path, library: Path, management: Path, root: Path,
) -> ExportResult:
    with _locked(catalog, watchlist, library, management, root) as (output, records):
        manifest = work_file(records, "finalization", work_key)
        with CatalogJobLock(manifest):
            pending = _journal_path(records, work_key)
            journal = read_json(pending)
            if journal is None:
                raise FinalizationError("復旧待ちの操作がありません")
            owner = journal.get("work", {})
            if (owner.get("work_key") != work_key
                    or owner.get("catalog_path") != str(catalog.resolve())):
                raise FinalizationError("復旧記録がこのCatalog・Workに属しません")
            return ExportResult(_recover(pending, manifest, output, journal), manifest, "recovered")


def apply_export(
    approved: VolumePlan, *, catalog: Path, watchlist: Path, library: Path, management: Path,
    root: Path, replace_existing: bool = False, cancelled: Callable[[], bool] = lambda: False,
    progress: Callable[[str], None] = _no_op,
    expected_generation: str | None = None,
) -> ExportResult:
    def check() -> None:
        if cancelled():
            raise FinalizationCancelled("生成を取り消しました")

    work_key = approved.inventory.work.work_key
    with _locked(catalog, watchlist, library, management, root) as (output, records):
        manifest = work_file(records, "finalization", work_key)
        mapping = work_file(records, "volume_mapping", work_key)
        with CatalogJobLock(manifest), CatalogJobLock(mapping), ExitStack() as locks:
            if approved.frontmatter is not None:
                locks.enter_context(frontmatter_lock(records, work_key))
            pending = _journal_path(records, work_key)
            if read_json(pending) is not None:
                raise FinalizationError("復旧待ちの操作があります。先に復旧を実行してください")
            check()
            progress("入力ZIPと巻設定を再確認中…")
            inventory = read_inventory(catalog, watchlist, library, work_key, check=check)
            plan = build_plan(inventory, approved.draft)
            if inventory.revision != approved.inventory.revision or not plan.ready:
                raise FinalizationStale("入力または巻設定が変わりました。再読込して確認してください")
            if plan.draft.reference_evidence is not None:
                stored = load_reference(records, inventory)
                if not stored or stored.get("evidence_digest") != plan.draft.reference_evidence:
                    raise FinalizationStale("公開巻情報が変わりました。開始話を再照合してください")
            if approved.frontmatter is not None:
                plan = _recheck_frontmatter(records, plan, frontmatter_evidence(approved), check)
            destination, names = output_names(plan, output)
            owner = _ownership(plan, catalog)
            return _publish(
                plan, output, destination, names, pending, manifest, owner, replace_existing,
                check, progress, lambda: read_inventory(catalog, watchlist, library, work_key, check=check),
                records,
                expected_generation,
            )


def _recheck_frontmatter(records, plan, expected, check):
    saved, _, token = load_draft(records, plan.inventory)
    if token is not None and saved != plan.draft:
        raise FinalizationStale(
            "生成計画と保存済みの巻設定が一致しません。終了処理の「入力を再読込」で最新設定を読み、"
            "開始話・最終収録話・フォルダー名を確認してから、もう一度生成してください"
        )
    try:
        prepared = plan_frontmatter(records, plan, check=check)
    except FinalizationCancelled:
        raise
    except FinalizationError as exc:
        raise FinalizationStale(str(exc)) from exc
    if frontmatter_evidence(prepared) != expected:
        raise FinalizationStale("巻頭の承認または素材が変わりました。再確認してください")
    return prepared


def generation_plan_digest(record: dict) -> str:
    values = (record["input_revision"], record["mapping"],
              {"work": record["work"], "output": record["output"]})
    if "layout_revision" in record:
        values += (record["layout_revision"],)
    if "frontmatter" in record:
        values += (record["frontmatter"],)
    return digest(values)


def _publish(
    plan, root, destination, names, pending, manifest, owner, replace_existing, check, progress,
    reread, records, expected_generation=None,
):
    _reject_alias(destination.parent)
    _reject_alias(destination)
    previous = read_json(manifest)
    if expected_generation is not None and (not previous or previous.get("operation") != expected_generation):
        raise FinalizationStale("確認後に完成品の生成記録が変わりました。再確認してください")
    old_output = destination
    if previous is not None:
        try:
            valid = (previous.get("verified") is True and previous.get("work") == owner
                     and UUID(previous["operation"]).hex == previous["operation"]
                     and generation_plan_digest(previous) == previous["plan_digest"])
        except (KeyError, TypeError, ValueError, AttributeError):
            valid = False
        if not valid:
            raise FinalizationError("このWorkの生成記録の所有または計画digestを確認できません")
        old_output = checked_path(Path(previous["output"]))
        if not old_output.is_relative_to(root) or len(old_output.relative_to(root).parts) != 2:
            raise FinalizationError("このWorkの生成記録は別の出力先に属します")
        if old_output != destination and _directory_id(destination) is not None:
            raise FinalizationError("新しい作品フォルダー名の出力先が既に存在します")
    old_id = _directory_id(old_output)
    binding = {"work": owner, "output": str(destination)}
    mapping = asdict(plan.draft)
    if not plan.draft.separate_sources:
        # Preserve the digest of plans saved before named supplements were tracked.
        mapping.pop("separate_sources")
    if plan.draft.output_naming is None:
        mapping.pop("output_naming")  # Keep legacy generation digests stable.
    if not plan.draft.supplements:
        mapping.pop("supplements")
    materials = frontmatter_evidence(plan)
    plan_record = {**binding, "input_revision": plan.inventory.revision, "mapping": mapping,
                   "layout_revision": plan.inventory.layout_revision}
    if materials is not None:
        plan_record["frontmatter"] = materials
    legacy_digest = generation_plan_digest({key: val for key, val in plan_record.items() if key != "layout_revision"})
    plan_digest = generation_plan_digest(plan_record)
    old_hashes = {}
    if old_id is not None:
        if previous is None:
            raise FinalizationError("既存フォルダの所有を証明できません。出力先を確認してください")
        recorded = {record["file"]: record["sha256"] for record in previous["volumes"]}
        old_hashes = _fingerprint_directory(old_output, set(recorded), check)
        if recorded != old_hashes:
            raise FinalizationError("既存完成品のSHA-256が生成記録と一致しません")
        previous_digest = plan_digest if "layout_revision" in previous else legacy_digest
        if (previous.get("plan_digest") == previous_digest and previous.get("directory_id") == old_id
                and old_output == destination):
            return ExportResult(destination, manifest, "already_generated")
        if not replace_existing:
            raise FinalizationError("既存品の再生成を承認してください")
    elif previous is not None:
        if not replace_existing:
            raise FinalizationError("前回の完成品は移動済みまたは不在です。記録を保持して再生成する承認が必要です")

    required = 0
    selected = {row.number: row for row in (plan.frontmatter or ())}
    for volume in plan.volumes:
        check()
        row = selected.get(volume.number)
        count = row.confirmed if row else 0
        prefix_bytes = sum(page["size"] for page in row.material["pages"][:count]) if count else 0
        unpacked = inspect_volume(volume, prefix_count=count, prefix_bytes=prefix_bytes)
        required += (sum(row.file_state[0] for row in volume.rows)
                     if volume.mode == "copy" else unpacked + unpacked // 100 + 1024 * (volume.page_count + count))
    if shutil.disk_usage(root).free < required:
        raise FinalizationError("完成品の生成に必要な空き容量がありません")
    operation = uuid4().hex
    stage, backup = _operation_paths(destination, operation)
    for name in names:
        _check_length(stage / name)
        _check_length(backup / name)
    checked_path(destination.parent).mkdir(parents=True, exist_ok=True)
    if previous is not None:
        history = records / "finalization_history" / manifest.stem / f"{previous['operation']}.json"
        stored = read_json(history)
        if stored is not None and stored != previous:
            raise FinalizationError("旧生成記録の履歴が一致しません")
        if stored is None:
            write_json(history, previous)
    journal = {
        "schema_version": 1, **binding, "operation": operation, "names": list(names),
        "stage_id": None, "old_id": old_id, "old_hashes": old_hashes, "new_hashes": {},
        "old_output": str(old_output),
    }
    write_json(pending, journal)
    try:
        stage.mkdir()
        journal["stage_id"] = _directory_id(stage)
        write_json(pending, journal)
        volumes = []
        for volume, name in zip(plan.volumes, names, strict=True):
            check()
            progress(f"{volume.display_label}を生成・検証中…")
            frontmatter = selected.get(volume.number)
            if frontmatter is None:
                volumes.append(write_verified_volume(volume, stage / name, check))
            else:
                volumes.append(write_verified_volume(volume, stage / name, check, frontmatter=frontmatter))
        check()
        progress("公開前に入力ZIPの変更を確認中…")
        current = reread()
        if current.revision != plan.inventory.revision:
            raise FinalizationStale("生成中に入力が変わりました。再読込してください")
        if materials is not None:
            _recheck_frontmatter(records, build_plan(current, plan.draft), materials, check)
        journal["new_hashes"] = {record["file"]: record["sha256"] for record in volumes}
        write_json(pending, journal)
        if old_id is not None and (
            _directory_id(old_output) != old_id
            or _fingerprint_directory(old_output, set(old_hashes), check) != old_hashes
        ):
            raise FinalizationError("生成中に既存の完成品が変わりました")
        check()
        progress("検証済みの完成品を公開中…")
        if old_id is not None:
            _rename(old_output, backup)
        _rename(stage, destination)
        write_json(manifest, {
            "schema_version": 1, **plan_record, "operation": operation, "plan_digest": plan_digest,
            "verified_at": datetime.now(UTC).isoformat(),
            "verified": True, "directory_id": journal["stage_id"],
            "previous_directory": str(backup) if old_id is not None else None,
            "volumes": volumes,
            "inputs": [
                {
                    "item_id": row.item.id, "source_id": row.source.id, "run_id": row.run.id,
                    "artifact_id": row.artifact.id, "locator": str(row.path),
                    "sha256": row.artifact.sha256, "position": row.position,
                }
                for volume in plan.volumes for row in volume.rows
            ],
            "omissions": [
                {"source_id": row.source.id, "item_id": row.item.id, "label": row_label(row),
                 "reason": row.issue or "手動指定"}
                for row in plan.omissions
            ],
        })
    except Exception:
        try:
            _recover(pending, manifest, root, journal)
        except Exception as recovery:
            raise FinalizationError(f"復旧待ち: {recovery}") from recovery
        raise
    pending.unlink()
    return ExportResult(destination, manifest, "generated")
