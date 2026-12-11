"""Durable preparation and reversal of selected Catalog ZIPs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from uuid import UUID, uuid4

from screenshot_crawler.batch.archive_guard import (
    _parse_batch_output_identity,
    _validate_same_source_status,
)
from screenshot_crawler.catalog import Artifact, CatalogService, Item
from screenshot_crawler.catalog.service import now_jst
from screenshot_crawler.maintenance.recrawl import (
    AMBIGUOUS_ARTIFACT,
    BROKEN,
    CATALOG_FINGERPRINT_MISMATCH,
    MISSING,
    PREFERRED_ONLY,
    ApplyReport,
    PrepareRecrawlError,
    ScanReport,
    ScanResult,
    scan_catalog,
)
from screenshot_crawler.maintenance.volume_builder.export import export_pending
from screenshot_crawler.maintenance.volume_builder.inventory import checked_path, file_state
from screenshot_crawler.maintenance.volume_builder.packaging import archive_hash
from screenshot_crawler.maintenance.volume_builder.storage import read_json, work_file, write_json
from screenshot_crawler.maintenance.work_deletion import _move_no_clobber
from screenshot_crawler.maintenance.work_deletion_gate import (
    catalog_work_lock,
    work_deletion_gate_path,
)
from screenshot_crawler.watchlist.service import WatchlistService


def _noop(*_):
    pass


@dataclass(frozen=True, slots=True)
class RecrawlPaths:
    catalog: Path
    watchlist: Path
    library: Path
    backup: Path
    status: Path
    management: Path

    @property
    def journal(self) -> Path:
        return checked_path(work_deletion_gate_path(self.catalog) / "recrawl-pending.json")

    def identity(self) -> dict[str, str]:
        return {name: str(checked_path(path)) for name, path in asdict(self).items()}

    def history(self, work_key: str) -> Path:
        return work_file(self.management, "recrawl_history", work_key)


@dataclass(frozen=True, slots=True)
class RecrawlPreview:
    entries: tuple[ScanResult, ...]
    plans: tuple[dict, ...]
    timestamp: str


@dataclass(frozen=True, slots=True)
class ArchiveAdoptionPreview:
    work_key: str
    paths: dict[str, str]
    entries: tuple[ScanResult, ...]


def _work_binding(row: ScanResult) -> dict:
    return {"work_key": row.work.work_key, "work_id": row.work.id, "created_at": row.work.created_at}


def _belongs(catalog: CatalogService, binding: dict) -> bool:
    work = catalog.find_work(binding["work_key"])
    return work is not None and (work.id, work.created_at) == (binding["work_id"], binding["created_at"])


def _latest_run_id(catalog: CatalogService, item_id: int) -> int | None:
    return catalog.latest_successful_run_id(item_id)


def _archive_binding(row: ScanResult) -> dict:
    return {
        "scope": row.scope_revision,
        "policy": row.policy_revision,
        "item_id": row.item.id,
        "source_id": row.source.id if row.source else None,
        "run_id": row.run.id if row.run else None,
        "artifact_id": row.artifact.id if row.artifact else None,
        "sha256": row.sha256,
    }


def _review_record(paths: RecrawlPaths, work_key: str) -> dict:
    catalog = str(paths.catalog.resolve())
    stored = read_json(work_file(paths.management, "recrawl_review", work_key))
    if stored is None:
        return {"schema_version": 1, "catalog": catalog, "entries": {}, "adoptions": []}
    if (
        stored.get("catalog") != catalog or not isinstance(stored.get("entries"), dict)
        or not isinstance(stored.setdefault("adoptions", []), list)
    ):
        raise PrepareRecrawlError("品質判断の保存先が現在のCatalogに対応していません")
    return stored


def decisions(paths: RecrawlPaths, work_key: str, report: ScanReport) -> dict[int, str]:
    stored = _review_record(paths, work_key)
    adoptions = {
        (entry["input"]["artifact_id"], entry["verified_at"]): entry
        for entry in stored["adoptions"]
    }
    result = {}
    for row in report.results:
        verified_at = row.artifact.last_verified_at if row.artifact else None
        adopted = adoptions.get((row.artifact.id, verified_at)) if row.artifact else None
        saved = stored["entries"].get(str(row.item.id))
        if (isinstance(saved, dict) and saved.get("work") == _work_binding(row)
                and saved.get("input") == _archive_binding(row)
                and (not adopted or saved.get("archive_verified_at") == verified_at)
                and saved.get("decision") in {"accept", "hold"}):
            result[row.item.id] = saved["decision"]
        elif (
            adopted and row.artifact is not None and can_accept(row)
            and adopted["work"] == _work_binding(row) and adopted["input"] == _archive_binding(row)
            and adopted["byte_size"] == row.artifact.byte_size
        ):
            result[row.item.id] = "accept"
    return result


def can_accept(row: ScanResult) -> bool:
    return (
        row.classification not in {AMBIGUOUS_ARTIFACT, BROKEN, MISSING}
        and row.sha256 is not None and row.inspection is not None and row.inspection.page_count > 0
    )


def quality_approved(row: ScanResult, decision: str | None) -> bool:
    return can_accept(row) and (
        decision == "accept" or (row.classification is PREFERRED_ONLY and decision is None)
    )


def _scan(paths: RecrawlPaths, **kwargs) -> ScanReport:
    return scan_catalog(CatalogService(paths.catalog), watchlist=WatchlistService(paths.watchlist), **kwargs)


def _require_fresh(paths: RecrawlPaths, entries: tuple[ScanResult, ...]) -> None:
    current = _scan(paths, item_ids=[row.item.id for row in entries])
    if current.results != tuple(sorted(entries, key=lambda row: row.item.id)):
        raise PrepareRecrawlError("品質確認後に範囲または入力ZIPが変わりました")


def _guard_work(paths: RecrawlPaths, work_key: str, *, recover: bool = False) -> None:
    document = WatchlistService(paths.watchlist).read_document(require_file=True)
    if not recover and document.is_archived(work_key):
        raise PrepareRecrawlError(f"Archived Work: {work_key}")
    if not recover and export_pending(paths.management, work_key):
        raise PrepareRecrawlError("巻の公開が復旧待ちです")


def save_decisions(
    paths: RecrawlPaths, work_key: str, entries: tuple[ScanResult, ...], decision: str,
) -> None:
    if (
        not entries or decision not in {"accept", "hold"}
        or any(row.work.work_key != work_key for row in entries)
        or (decision == "accept" and any(not can_accept(row) for row in entries))
    ):
        raise PrepareRecrawlError("品質判断を保存できる対象と内容を選択してください")
    watchlist = WatchlistService(paths.watchlist)
    with catalog_work_lock(paths.catalog), watchlist.edit_lock():
        _guard_work(paths, work_key)
        _require_fresh(paths, entries)
        record = work_file(paths.management, "recrawl_review", work_key)
        stored = _review_record(paths, work_key)
        for row in entries:
            stored["entries"][str(row.item.id)] = {
                "work": _work_binding(row), "input": _archive_binding(row), "decision": decision,
                "archive_verified_at": row.artifact.last_verified_at if row.artifact else None,
            }
        write_json(record, stored)


def preview_archive_adoption(
    paths: RecrawlPaths, work_key: str, selected: tuple[ScanResult, ...], *, check=None,
) -> ArchiveAdoptionPreview:
    if (
        not selected or len({row.item.id for row in selected}) != len(selected)
        or any(row.work.work_key != work_key or row.reason != CATALOG_FINGERPRINT_MISMATCH
               for row in selected)
    ):
        raise PrepareRecrawlError("Catalogと一致しない現役ZIPを選択してください")
    _guard_work(paths, work_key)
    catalog = CatalogService(paths.catalog)
    entries = scan_catalog(
        catalog, work_key=work_key, item_ids=[row.item.id for row in selected],
        watchlist=WatchlistService(paths.watchlist), library_dir=paths.library,
        check=check, inspect_mismatches=True,
    ).results
    previous = {row.item.id: row for row in selected}
    for row in entries:
        expected = previous[row.item.id]
        if replace(row, inspection=None, mismatched_file_state=None) != replace(
            expected, inspection=None, mismatched_file_state=None,
        ):
            raise PrepareRecrawlError("選択したZIPまたはCatalog記録が変わりました。再検査してください")
        if (
            row.artifact is None or row.run is None or row.sha256 is None
            or row.mismatched_file_state is None or row.inspection is None
            or row.inspection.classification in {BROKEN, MISSING}
            or not row.inspection.page_count or row.run.page_count != row.inspection.page_count
            or catalog.latest_successful_run_id(row.item.id) != row.run.id
        ):
            label = row.item.item_title or row.item.order_label or f"Item {row.item.id}"
            reason = row.inspection.reason if row.inspection else None
            raise PrepareRecrawlError(f"{label}: ZIPを採用できません。{reason or '取得記録と照合できません'}")
    return ArchiveAdoptionPreview(work_key, paths.identity(), entries)


def apply_archive_adoption(paths: RecrawlPaths, preview: ArchiveAdoptionPreview) -> int:
    watchlist = WatchlistService(paths.watchlist)
    with catalog_work_lock(paths.catalog), watchlist.edit_lock():
        if paths.identity() != preview.paths or preview_archive_adoption(
            paths, preview.work_key, preview.entries,
        ) != preview:
            raise PrepareRecrawlError("確認したZIPまたは取得範囲が変わりました。再検査してください")
        catalog = CatalogService(paths.catalog)
        stamp = now_jst()
        stored = _review_record(paths, preview.work_key)
        replacements = {}
        for row in preview.entries:
            archive = row.artifact
            assert archive and row.sha256 and row.mismatched_file_state
            size = row.mismatched_file_state[0]
            stored["adoptions"].append({
                "work": _work_binding(row), "input": _archive_binding(row),
                "byte_size": size, "verified_at": stamp.isoformat(),
                "previous_artifact": asdict(archive),
            })
            replacements[archive] = (row.sha256, size)
        # This approval can only be used once the Catalog has the same verification
        # timestamp and the normal scan has proved that the new fingerprint matches.
        write_json(work_file(paths.management, "recrawl_review", preview.work_key), stored)
        for row in preview.entries:
            assert row.artifact and row.artifact.locator
            if file_state(checked_path(Path(row.artifact.locator))) != row.mismatched_file_state:
                raise PrepareRecrawlError("確認したZIPが変わりました。再検査してください")
        catalog.adopt_archive_fingerprints(replacements, verified_at=stamp)
        return len(replacements)


def _fact(path: Path) -> tuple[int, str]:
    return file_state(path)[0], archive_hash(path, _noop)


def _present(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _move_fact(old: Path, new: Path, size: int, sha: str) -> dict:
    if _present(new):
        raise PrepareRecrawlError(f"backup_collision: {new}")
    return {"old": str(old), "new": str(new), "size": size, "sha256": sha}


def _preview_entry(paths: RecrawlPaths, row: ScanResult, timestamp: str) -> dict:
    catalog = CatalogService(paths.catalog)
    _guard_work(paths, row.work.work_key)
    archive, source, run = row.artifact, row.source, row.run
    if (
        row.classification is AMBIGUOUS_ARTIFACT or archive is None or source is None
        or run is None or not archive.locator or _latest_run_id(catalog, row.item.id) != run.id
    ):
        raise PrepareRecrawlError("現役ZIPの所属と最新の成功Runを確認できません")
    root = checked_path(paths.library)
    backup = checked_path(paths.backup)
    status = checked_path(paths.status)
    management = checked_path(paths.management)
    if any(a.is_relative_to(b) or b.is_relative_to(a) for a, b in (
        (root, backup), (root, status), (backup, status),
        (management, root), (management, backup), (management, status),
    )):
        raise PrepareRecrawlError("Library・status・管理記録・退避先の範囲が重なっています")
    old = checked_path(Path(archive.locator))
    if not old.is_relative_to(root):
        raise PrepareRecrawlError("ZIPが入力ライブラリの外にあります")
    if Path(timestamp).name != timestamp or timestamp in {"", ".", ".."}:
        raise PrepareRecrawlError("無効な退避先の名前です")
    paths_to_move = []
    missing = row.classification is MISSING
    new = checked_path(backup / timestamp / old.relative_to(root))
    if missing:
        if _present(old):
            raise PrepareRecrawlError("欠損と判定したZIPが存在します。再検査してください")
    else:
        if row.sha256 is None or _fact(old) != (archive.byte_size, row.sha256):
            raise PrepareRecrawlError("退避予定のZIPの所有・内容を確認できません")
        paths_to_move.append(_move_fact(old, new, archive.byte_size, row.sha256))
    sidecar = checked_path(status / old.relative_to(root).with_suffix(".json"))
    retained_status = None
    absent_status = None
    if _present(sidecar):
        size, sha = _fact(sidecar)
        if size > 1024**2:
            raise PrepareRecrawlError("status JSONが大きすぎます")
        payload = sidecar.read_bytes()
        if hashlib.sha256(payload).hexdigest() != sha:
            raise PrepareRecrawlError("確認中にstatus JSONが変わりました")
        target = catalog.get_source_target(run.target_id)
        _validate_same_source_status(
            catalog, payload, work=row.work, item=row.item, source=source, target=target,
            archive_path=old,
        )
        if _parse_batch_output_identity(json.loads(payload).get("source_output_dir")) is None and not missing:
            paths_to_move.append(_move_fact(
                sidecar, checked_path(backup / timestamp / ".crawl-status" / sidecar.relative_to(status)),
                size, sha,
            ))
        else:
            retained_status = {"path": str(sidecar), "size": size, "sha256": sha}
    else:
        absent_status = str(sidecar)
    return {
        "work": _work_binding(row), "latest_run_id": run.id, "moves": paths_to_move,
        "missing_path": str(old) if missing else None,
        "backup_locator": archive.locator if missing else new.as_posix(),
        "missing": missing,
        "retained_status": retained_status,
        "absent_status": absent_status,
        "archive_ids": _item_archive_ids(catalog, row.work.work_key, row.item.id),
        "source_id": source.id,
    }


def preview_recrawl(
    paths: RecrawlPaths, entries: tuple[ScanResult, ...], *, timestamp: str | None = None,
) -> RecrawlPreview:
    if not entries or len({row.item.id for row in entries}) != len(entries):
        raise PrepareRecrawlError("再取得する行を一意に指定してください")
    timestamp = timestamp if timestamp is not None else uuid4().hex
    entries = tuple(sorted(entries, key=lambda row: row.item.id))
    return RecrawlPreview(entries, tuple(_preview_entry(paths, row, timestamp) for row in entries), timestamp)


def _journal_record(paths: RecrawlPaths, row: ScanResult, move_plan: dict) -> dict:
    assert row.artifact is not None
    stamp = now_jst().isoformat()
    return {
        "schema_version": 1, "phase": "preparing", "operation": uuid4().hex,
        "paths": paths.identity(), "work": move_plan["work"], "run_id": move_plan["latest_run_id"],
        "archive_ids": move_plan["archive_ids"], "source_id": move_plan["source_id"],
        "moves": move_plan["moves"], "missing_path": move_plan["missing_path"],
        "retained_status": move_plan["retained_status"],
        "absent_status": move_plan["absent_status"],
        "item_before": asdict(row.item), "archive_before": asdict(row.artifact),
        "item_after": asdict(replace(row.item, status="pending", completed_at=None, updated_at=stamp)),
        "archive_after": asdict(replace(
            row.artifact, locator=move_plan["backup_locator"], updated_at=stamp,
            state="missing" if move_plan["missing"] else "present",
        )),
        "undo": False,
    }


def _read_history(paths: RecrawlPaths, work_key: str) -> dict:
    overall = read_json(paths.history(work_key))
    if overall is None:
        return {"schema_version": 1, "paths": paths.identity(), "operations": {}}
    if overall.get("paths") != paths.identity() or not isinstance(overall.get("operations"), dict):
        raise PrepareRecrawlError("再取得履歴が現在のCatalogと保存先に対応していません")
    return overall


def recrawl_history(paths: RecrawlPaths, work_key: str) -> tuple[dict, ...]:
    return tuple(_read_history(paths, work_key)["operations"].values())


def _item_archive_ids(catalog: CatalogService, work_key: str, item_id: int) -> list[int]:
    return sorted(
        archive.id for archive in catalog.read_work_archive_references(work_key)
        if archive.item_id == item_id
    )


def _state(catalog: CatalogService, record: dict) -> str:
    if not _belongs(catalog, record["work"]):
        raise PrepareRecrawlError("Workの同一性が変わりました")
    item = catalog.get_item(record["item_before"]["id"])
    artifact = catalog.get_artifact(record["archive_before"]["id"])
    if item.work_id != record["work"]["work_id"] or artifact.item_id != item.id:
        raise PrepareRecrawlError("再取得journalのItemとZIPの所属を確認できません")
    if (
        _latest_run_id(catalog, item.id) != record["run_id"]
        or _item_archive_ids(catalog, record["work"]["work_key"], item.id) != record["archive_ids"]
    ):
        raise PrepareRecrawlError("成功RunまたはArtifactが変わったため復元できません")
    for name in ("before", "after"):
        if asdict(item) == record[f"item_{name}"] and asdict(artifact) == record[f"archive_{name}"]:
            return name
    raise PrepareRecrawlError("Catalogの前後状態を証明できません")


def _check_missing_path(record: dict) -> None:
    if record["missing_path"] is not None and _present(checked_path(Path(record["missing_path"]))):
        raise PrepareRecrawlError("未取得のはずのZIPが現れました")
    sidecar = record.get("retained_status")
    if sidecar and _fact(checked_path(Path(sidecar["path"]))) != (sidecar["size"], sidecar["sha256"]):
        raise PrepareRecrawlError("保持するstatus JSONが変わりました")
    if (absent := record.get("absent_status")) and _present(checked_path(Path(absent))):
        raise PrepareRecrawlError("未記録のstatus JSONが現れました")


def _reconcile_file(move: dict, direction: str) -> None:
    old = checked_path(Path(move["old"]))
    new = checked_path(Path(move["new"]))
    src, dst = (old, new) if direction == "after" else (new, old)
    expected = (move["size"], move["sha256"])
    if _present(src) and not _present(dst):
        _move_no_clobber(src, dst, *expected)
    elif _present(src) or not _present(dst) or _fact(dst) != expected:
        raise PrepareRecrawlError(f"退避元と退避先のどちらにも一意なZIPを確認できません: {dst}")


def _verify_record(paths: RecrawlPaths, record: dict) -> None:
    if record.get("paths") != paths.identity() or UUID(record["operation"]).hex != record["operation"]:
        raise PrepareRecrawlError("再取得journalの対象を証明できません")
    library = checked_path(paths.library)
    backup = checked_path(paths.backup)
    status = checked_path(paths.status)
    original, stored = (
        (record["archive_after"], record["archive_before"]) if record["undo"]
        else (record["archive_before"], record["archive_after"])
    )
    original_path = checked_path(Path(original["locator"]))
    stored_path = checked_path(Path(stored["locator"]))
    if not original_path.is_relative_to(library):
        raise PrepareRecrawlError("再取得journalの元ZIPが入力ライブラリの外です")
    status_path = checked_path(status / original_path.relative_to(library).with_suffix(".json"))
    seen_zip = False
    seen_status = False
    for move in record["moves"]:
        old, new = (checked_path(Path(move[name])) for name in ("old", "new"))
        base, backup_path = (new, old) if record["undo"] else (old, new)
        if (
            not seen_zip and base == original_path and backup_path == stored_path
            and backup_path.is_relative_to(backup)
            and (move["size"], move["sha256"]) == (original["byte_size"], original["sha256"].lower())
        ):
            seen_zip = True
        elif not seen_status and base == status_path and backup_path.is_relative_to(backup):
            seen_status = True
        else:
            raise PrepareRecrawlError("退避journalのパスが記録されたZIP/statusに対応していません")
    if record["missing_path"] is None and not seen_zip:
        raise PrepareRecrawlError("退避journalに元ZIPがありません")
    if record.get("retained_status") and checked_path(
        Path(record["retained_status"]["path"])
    ) != status_path:
        raise PrepareRecrawlError("保持するstatus JSONが元ZIPに対応していません")
    if record.get("absent_status") and checked_path(Path(record["absent_status"])) != status_path:
        raise PrepareRecrawlError("status JSONの確認パスが元ZIPに対応していません")
    if record["missing_path"] is not None and not checked_path(
        Path(record["missing_path"])
    ).is_relative_to(library):
        raise PrepareRecrawlError("欠損ZIPのパスが入力ライブラリの外です")


def _finish(paths: RecrawlPaths, record: dict, direction: str) -> str:
    _verify_record(paths, record)
    _check_missing_path(record)
    moves = record["moves"] if direction == "after" else reversed(record["moves"])
    for move in moves:
        _reconcile_file(move, direction)
    if direction == "after":
        work_key = record["work"]["work_key"]
        history = _read_history(paths, work_key)
        operations = history["operations"]
        if record["undo"]:
            operations[record["original_operation"]]["phase"] = "restored"
        else:
            operations[record["operation"]] = {**record, "phase": "prepared"}
        write_json(paths.history(work_key), history)
    paths.journal.unlink()
    return "committed" if direction == "after" else "rolled_back"


def _apply_record(paths: RecrawlPaths, record: dict, *, checkpoint=_noop) -> str:
    catalog = CatalogService(paths.catalog)
    _verify_record(paths, record)
    if _state(catalog, record) != "before" or _present(paths.journal):
        raise PrepareRecrawlError("再取得準備の前状態を確認できません")
    _check_missing_path(record)
    for move in record["moves"]:
        if _present(checked_path(Path(move["new"]))):
            raise PrepareRecrawlError(f"backup_collision: {move['new']}")
    write_json(paths.journal, record)
    try:
        checkpoint("recorded")
        for move in record["moves"]:
            _reconcile_file(move, "after")
            checkpoint("file_moved")
        catalog.transition_archive_maintenance(
            item=Item(**record["item_before"]), archive=Artifact(**record["archive_before"]),
            next_item=Item(**record["item_after"]), next_archive=Artifact(**record["archive_after"]),
            latest_run_id=record["run_id"], expected_archive_ids=record["archive_ids"],
        )
        checkpoint("catalog_committed")
        return _finish(paths, record, "after")
    except Exception:
        try:
            recovery = _finish(paths, record, _state(catalog, record))
        except Exception as exc:
            raise PrepareRecrawlError(f"RECOVERY_REQUIRED: {paths.journal}") from exc
        if recovery == "committed":
            return recovery
        raise


def apply_selected(paths: RecrawlPaths, preview: RecrawlPreview, *, checkpoint=_noop) -> ApplyReport:
    watchlist = WatchlistService(paths.watchlist)
    report = ApplyReport()
    with catalog_work_lock(paths.catalog), watchlist.edit_lock():
        _require_fresh(paths, preview.entries)
        fresh = preview_recrawl(paths, preview.entries, timestamp=preview.timestamp)
        if fresh != preview:
            raise PrepareRecrawlError("退避のプレビューが変更されました")
        for entry, plan in zip(preview.entries, fresh.plans, strict=True):
            record = _journal_record(paths, entry, plan)
            try:
                _apply_record(paths, record, checkpoint=checkpoint)
            except Exception as exc:  # noqa: BLE001 - report exact committed rows and stop on recovery
                report.failed += 1
                report.details.append(f"FAILED item={entry.item.id}: {exc}")
                if _present(paths.journal):
                    break
            else:
                report.archives_moved += int(not plan["missing"])
                report.artifacts_marked_missing += int(plan["missing"])
                report.items_returned_pending += 1
                report.details.append(f"PREPARED item={entry.item.id} operation={record['operation']}")
    return report


def recovery_needed(paths: RecrawlPaths, work_key: str) -> bool:
    state = read_json(paths.journal)
    return state is not None and state.get("work", {}).get("work_key") == work_key


def recover_recrawl(paths: RecrawlPaths, work_key: str) -> str:
    watchlist = WatchlistService(paths.watchlist)
    with catalog_work_lock(paths.catalog, recovery_marker=paths.journal), watchlist.edit_lock():
        _guard_work(paths, work_key, recover=True)
        state = read_json(paths.journal)
        if state is None or state.get("work", {}).get("work_key") != work_key:
            raise PrepareRecrawlError("このWorkの復旧待ちの再取得準備がありません")
        if state.get("kind") == "png_webp":
            from screenshot_crawler.maintenance.png_webp import recover_webp

            return recover_webp(paths, state)
        return _finish(paths, state, _state(CatalogService(paths.catalog), state))


def undo_recrawl(paths: RecrawlPaths, work_key: str, operation: str) -> str:
    watchlist = WatchlistService(paths.watchlist)
    with catalog_work_lock(paths.catalog), watchlist.edit_lock():
        _guard_work(paths, work_key)
        original = _read_history(paths, work_key)["operations"].get(operation)
        if not isinstance(original, dict) or original.get("phase") != "prepared" or original["missing_path"]:
            raise PrepareRecrawlError("戻せる退避済みZIPを確認できません")
        catalog = CatalogService(paths.catalog)
        source = catalog.get_source(original["source_id"])
        if not source.acquisition_enabled or source.item_id != original["item_before"]["id"]:
            raise PrepareRecrawlError("取得担当が変わったため復元できません")
        if _state(catalog, original) != "after":
            raise PrepareRecrawlError("現在の取得履歴は再取得準備後の状態と一致しません")
        restored = {**original, "phase": "restoring", "undo": True,
                    "operation": uuid4().hex, "original_operation": operation}
        for kind in ("item", "archive"):
            restored[f"{kind}_before"] = original[f"{kind}_after"]
            restored[f"{kind}_after"] = original[f"{kind}_before"]
        restored["moves"] = [
            {**move, "old": move["new"], "new": move["old"]} for move in reversed(original["moves"])
        ]
        return _apply_record(paths, restored)


def apply_compat(
    paths: RecrawlPaths, scan: ScanReport, *, timestamp: str | None, ignore_missing: bool,
) -> ApplyReport:
    result = ApplyReport()
    candidates = scan.recrawl_results(ignore_missing=ignore_missing)
    result.skipped_ambiguous = len(scan.manual_review_results())
    for row in candidates:
        try:
            changed = apply_selected(paths, preview_recrawl(paths, (row,), timestamp=timestamp))
        except (OSError, RuntimeError, ValueError) as exc:
            result.failed += 1
            result.details.append(f"FAILED item={row.item.id}: {exc}")
        else:
            result.failed += changed.failed
            result.archives_moved += changed.archives_moved
            result.artifacts_marked_missing += changed.artifacts_marked_missing
            result.items_returned_pending += changed.items_returned_pending
            result.details.extend(changed.details)
        if _present(paths.journal):
            break
    return result
