"""Retire only original ZIPs whose content is proven in the completed volumes."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import UUID, uuid4

from screenshot_crawler.batch.archive_guard import _validate_same_source_status
from screenshot_crawler.catalog import Artifact, CatalogService, Item
from screenshot_crawler.catalog.job_lock import CatalogJobLock
from screenshot_crawler.catalog.service import now_jst
from screenshot_crawler.maintenance.recrawl_apply import (
    _fact,
    _item_archive_ids,
    _move_fact,
    _present,
    _reconcile_file,
    _state,
)
from screenshot_crawler.maintenance.volume_builder.export import export_pending
from screenshot_crawler.maintenance.volume_builder.inventory import (
    FinalizationCancelled,
    FinalizationError,
    checked_path,
    digest,
    path_key,
)
from screenshot_crawler.maintenance.volume_builder.storage import read_json, work_file, write_json
from screenshot_crawler.maintenance.work_completion import WorkCompletion
from screenshot_crawler.maintenance.work_deletion_gate import (
    catalog_work_lock,
    work_deletion_gate_path,
)
from screenshot_crawler.maintenance.work_finalize import (
    active_receipt,
    generation_manifest,
    verify_generated_output,
)
from screenshot_crawler.watchlist.service import WatchlistService


def _noop(*_):
    pass


@dataclass(frozen=True, slots=True)
class CleanupPreview:
    action: str
    directory: Path | None
    records: tuple[dict, ...]
    exclusions: tuple[str, ...] = ()
    operation: str = ""

    @property
    def bytes(self) -> int:
        return sum(move["size"] for row in self.records for move in row["moves"])


@dataclass(frozen=True, slots=True)
class CleanupResult:
    completed: int
    errors: tuple[str, ...]


def _trash(completion: WorkCompletion) -> Path:
    history = completion.library.with_name(completion.library.name + "-history")
    return checked_path(history / "finalization")


def _journal(completion: WorkCompletion) -> Path:
    return checked_path(work_deletion_gate_path(completion.catalog) / "cleanup-pending.json")


def _binding(completion: WorkCompletion) -> dict[str, str]:
    return {
        name: str(checked_path(getattr(completion, name)))
        for name in ("catalog", "watchlist", "library", "management", "status")
    }


def _history(completion: WorkCompletion) -> tuple[Path, dict]:
    path = work_file(completion.management, "finalization_cleanup", completion.work_key)
    binding = _binding(completion)
    data = read_json(path) or {"schema_version": 1, "paths": binding, "records": {}}
    if data.get("paths") != binding or not isinstance(data.get("records"), dict):
        raise FinalizationError("元ZIP整理の記録と現在の保存先が一致しません")
    return path, data


def cleanup_history(completion: WorkCompletion) -> tuple[dict, ...]:
    return tuple(_history(completion)[1]["records"].values())


def cleanup_recovery_needed(completion: WorkCompletion) -> bool:
    data = read_json(_journal(completion))
    return data is not None and data.get("work", {}).get("work_key") == completion.work_key


def _verified_completion(completion: WorkCompletion, directory, check):
    receipt = active_receipt(completion)
    if receipt is None or export_pending(completion.management, completion.work_key):
        raise FinalizationError("元ZIPを整理するには現在有効な終了確定と完成品が必要です")
    manifest = generation_manifest(completion)
    if (
        receipt["manifest_digest"] != digest(manifest)
        or receipt["generation_operation"] != manifest["operation"]
        or manifest["work"] != {**receipt["work"], "catalog_path": str(completion.catalog.resolve())}
    ):
        raise FinalizationError("終了確定と巻生成の記録が対応していません")
    output = verify_generated_output(completion, manifest, directory=directory, check=check)
    trash = _trash(completion)
    protected = [
        output, checked_path(Path(manifest["output"])), *map(Path, _binding(completion).values()),
    ]
    if any(trash.is_relative_to(path) or path.is_relative_to(trash) for path in protected):
        raise FinalizationError("完成品・Library・管理領域と退避先を別の場所にしてください")
    return receipt, manifest, output


def _retire_entries(completion, receipt, manifest, operation, check):
    catalog = CatalogService(completion.catalog)
    work = catalog.find_work(completion.work_key)
    items, sources = catalog.read_work_items_and_sources(work.id)
    by_item = {item.id: item for item in items}
    by_source = {source.id: source for source in sources}
    archives = {}
    for run, artifact in catalog.read_work_archive_artifacts(completion.work_key):
        archives.setdefault(run.source_id, []).append((run, artifact))
    aliases: dict[str, list[int]] = {}
    for artifact in catalog.read_all_archive_references():
        if artifact.storage_backend == "filesystem" and artifact.locator:
            aliases.setdefault(path_key(Path(artifact.locator)), []).append(artifact.id)
    recorded_ids = {entry["artifact_id"] for entry in manifest["inputs"]}
    if len(recorded_ids) != len(manifest["inputs"]):
        raise FinalizationError("同じArtifactを複数回含む収録証跡です")
    history = {
        row["archive_after"]["id"] for row in cleanup_history(completion)
        if row["phase"] in {"retired", "deleted"} and row["receipt"] == receipt["operation"]
    }
    exclusions = [
        f"Source {row['source_id']}: 完成品に未収録"
        for row in manifest["omissions"]
    ]
    library = checked_path(completion.library)
    status = checked_path(completion.status)
    root = checked_path(_trash(completion) / operation)
    records = []
    for entry in manifest["inputs"]:
        check()
        artifact_id = entry["artifact_id"]
        source = by_source.get(entry["source_id"])
        item = by_item.get(entry["item_id"])
        try:
            if artifact_id in history:
                raise FinalizationError("整理済み")
            candidates = archives.get(entry["source_id"], ())
            latest = max((run.id for run, _ in candidates), default=None)
            current = [(run, artifact) for run, artifact in candidates if run.id == latest]
            if (
                source is None or item is None or item.status != "completed"
                or not source.acquisition_enabled or source.item_id != item.id
                or len(current) != 1 or latest != entry["run_id"]
                or catalog.latest_successful_run_id(item.id) != latest
            ):
                raise FinalizationError("現在の担当Source・完了状態・最新成功Runが一致しません")
            run, artifact = current[0]
            if (
                artifact.id != artifact_id or artifact.item_id != item.id
                or run.item_id != item.id or run.site_snapshot != source.site
                or run.external_id_snapshot != source.external_id or not artifact.locator
                or artifact.sha256 != entry["sha256"] or artifact.storage_backend != "filesystem"
                or artifact.state != "present"
            ):
                raise FinalizationError("収録時のArtifactを証明できません")
            raw = Path(artifact.locator)
            if ".." in raw.parts:
                raise FinalizationError("元ZIPのlocatorが不正です")
            old = checked_path(raw)
            if not old.is_relative_to(library) or aliases.get(path_key(old)) != [artifact.id]:
                raise FinalizationError("ライブラリ外または共有ZIPです")
            if not _present(old):
                raise FinalizationError("元ZIPは既にありません")
            if _fact(old) != (artifact.byte_size, artifact.sha256.lower()):
                raise FinalizationError("元ZIPの実測値が収録時の記録と一致しません")
            relative = old.relative_to(library)
            moved = checked_path(root / "Books" / relative)
            moves = [_move_fact(old, moved, artifact.byte_size, artifact.sha256.lower())]
            sidecar = checked_path(status / relative.with_suffix(".json"))
            if _present(sidecar):
                size, sha = _fact(sidecar)
                if size > 1024**2:
                    raise FinalizationError("status JSONが大きすぎます")
                _validate_same_source_status(
                    catalog, sidecar.read_bytes(), work=work, item=item, source=source,
                    target=catalog.get_source_target(run.target_id), archive_path=old,
                )
                if _fact(sidecar) != (size, sha):
                    raise FinalizationError("確認中にstatus JSONが変わりました")
                moves.append(_move_fact(
                    sidecar, checked_path(root / "crawl-status" / sidecar.relative_to(status)), size, sha,
                ))
            records.append({
                "work": receipt["work"], "receipt": receipt["operation"], "run_id": run.id,
                "source_id": source.id, "archive_ids": _item_archive_ids(catalog, completion.work_key, item.id),
                "moves": moves, "item_before": asdict(item), "item_after": asdict(item),
                "archive_before": asdict(artifact),
                "archive_after": {**asdict(artifact), "locator": moved.as_posix()},
            })
        except FinalizationCancelled:
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            exclusions.append(f"Source {entry['source_id']}: {exc}")
    return tuple(records), tuple(exclusions)


def _stored_record(completion: WorkCompletion, selected: str, action: str) -> dict:
    record = _history(completion)[1]["records"].get(selected)
    if not isinstance(record, dict) or record.get("phase") != "retired":
        raise FinalizationError("整理対象の退避済みZIPを確認できません")
    _validate_record(completion, record)
    if _state(CatalogService(completion.catalog), record) != "after":
        raise FinalizationError("退避時のCatalog状態と一致しません")
    _require_unique_archive_path(completion, record["archive_after"], record["archive_before"]["locator"])
    for move in record["moves"]:
        if _fact(checked_path(Path(move["new"]))) != (move["size"], move["sha256"]):
            raise FinalizationError("退避済みファイルが変わりました")
        if action == "restore" and _present(checked_path(Path(move["old"]))):
            raise FinalizationError("復元先に別のファイルがあります")
    return record


def _require_unique_archive_path(
    completion: WorkCompletion, archive: dict, original_locator: str,
) -> None:
    stored = path_key(Path(archive["locator"]))
    original = path_key(Path(original_locator))
    for reference in CatalogService(completion.catalog).read_all_archive_references():
        if (
            reference.id != archive["id"] and reference.storage_backend == "filesystem"
            and reference.locator and path_key(Path(reference.locator)) in {stored, original}
        ):
            raise FinalizationError("他のArtifactが元ZIPまたは退避先を参照しています")


def preview_cleanup(
    completion: WorkCompletion, *, action: str = "retire", directory: Path | None = None,
    selected: str | None = None, operation: str | None = None, check=_noop,
) -> CleanupPreview:
    if action not in {"retire", "restore", "delete"}:
        raise FinalizationError("無効な整理操作です")
    if operation is None:
        operation = uuid4().hex
    if UUID(operation).hex != operation:
        raise FinalizationError("整理操作IDが不正です")
    with catalog_work_lock(completion.catalog):
        if action == "restore":
            receipt = active_receipt(completion)
            if receipt is None:
                raise FinalizationError("元ZIPの復元には退避時の終了確定が有効である必要があります")
            record = _stored_record(completion, selected, action)
            if record["receipt"] != receipt["operation"]:
                raise FinalizationError("退避時と現在の終了確定記録が異なります")
            return CleanupPreview(action, None, (record,), operation=operation)
        receipt, manifest, output = _verified_completion(completion, directory, check)
        if action == "delete":
            record = _stored_record(completion, selected, action)
            if record["receipt"] != receipt["operation"]:
                raise FinalizationError("退避時と現在の終了確定記録が異なります")
            return CleanupPreview(action, output, (record,), operation=operation)
        records, excluded = _retire_entries(completion, receipt, manifest, operation, check)
        return CleanupPreview(action, output, records, excluded, operation)


def _validate_record(completion: WorkCompletion, record: dict) -> None:
    if (
        record["paths"] != _binding(completion)
        or record["work"]["work_key"] != completion.work_key
        or UUID(record["id"]).hex != record["id"]
        or UUID(record["directory_id"]).hex != record["directory_id"]
        or record["action"] not in {"retire", "restore", "delete"}
        or record["item_before"] != record["item_after"]
        or record["item_before"]["status"] != "completed"
    ):
        raise FinalizationError("元ZIP整理journalの対象が一致しません")
    library = checked_path(completion.library)
    status = checked_path(completion.status)
    retired_root = checked_path(_trash(completion) / record["directory_id"])
    moves = record["moves"]
    restoring = record["action"] == "restore"
    archive = record["archive_after"] if restoring else record["archive_before"]
    original = checked_path(Path(archive["locator"]))
    if record["action"] == "delete":
        original = checked_path(Path(record["original_archive_locator"]))
    if not original.is_relative_to(library):
        raise FinalizationError("元ZIPのパスを証明できません")
    rel = original.relative_to(library)
    archived = checked_path(retired_root / "Books" / rel)
    archive_after = record["archive_after"]
    archive_before = record["archive_before"]
    expected_paths = {
        "retire": (original, archived),
        "restore": (archived, original),
        "delete": (archived, archived),
    }
    if (
        tuple(checked_path(Path(value["locator"])) for value in (archive_before, archive_after))
        != expected_paths[record["action"]]
        or archive_before["state"] != "present"
        or archive_after["state"] != ("deleted" if record["action"] == "delete" else "present")
    ):
        raise FinalizationError("元ZIP整理で変更するCatalog locatorまたは状態が一致しません")
    expected = [(original, archived)]
    if len(moves) == 2:
        status_rel = rel.with_suffix(".json")
        expected.append((checked_path(status / status_rel), checked_path(retired_root / "crawl-status" / status_rel)))
    if len(expected) != len(moves):
        raise FinalizationError("元ZIPの移動記録に対応できません")
    for move, pair in zip(moves, expected, strict=True):
        if tuple(checked_path(Path(move[key])) for key in ("old", "new")) != (pair[::-1] if restoring else pair):
            raise FinalizationError("元ZIP・statusの移動記録が期待パスと一致しません")
    if (moves[0]["size"], moves[0]["sha256"]) != (archive["byte_size"], archive["sha256"].lower()):
        raise FinalizationError("元ZIPのSHAまたはサイズが整理記録と一致しません")


def _commit_state(completion: WorkCompletion, record: dict) -> None:
    CatalogService(completion.catalog).transition_archive_maintenance(
        item=Item(**record["item_before"]), archive=Artifact(**record["archive_before"]),
        next_item=Item(**record["item_after"]), next_archive=Artifact(**record["archive_after"]),
        latest_run_id=record["run_id"], expected_archive_ids=record["archive_ids"],
    )


def _finish_move(completion: WorkCompletion, record: dict, direction: str):
    moves = record["moves"] if direction == "after" else reversed(record["moves"])
    for move in moves:
        _reconcile_file(move, direction)
    if direction == "after":
        path, history = _history(completion)
        if record["action"] == "restore":
            history["records"][record["id"]]["phase"] = "restored"
        else:
            history["records"][record["id"]] = {**record, "phase": "retired"}
        write_json(path, history)
    _journal(completion).unlink()
    return "committed" if direction == "after" else "rolled_back"


def _finish_delete(completion: WorkCompletion, record: dict, checkpoint=_noop):
    path, history = _history(completion)
    prior = history["records"].get(record["id"])
    if (
        not isinstance(prior, dict) or prior.get("phase") not in {"retired", "deleted"}
        or prior["moves"] != record["moves"] or prior["receipt"] != record["receipt"]
        or prior["archive_after"] != record["archive_before"]
        or prior["archive_before"]["locator"] != record["original_archive_locator"]
    ):
        raise FinalizationError("永久削除のjournalと退避時の事実が一致しません")
    _require_unique_archive_path(completion, record["archive_before"], record["original_archive_locator"])
    state = _state(CatalogService(completion.catalog), record)
    if state == "before":
        for move in reversed(record["moves"]):
            file = checked_path(Path(move["new"]))
            if _present(file):
                if _fact(file) != (move["size"], move["sha256"]):
                    raise FinalizationError("削除予定ファイルが変わりました")
                file.unlink()
                checkpoint("file_deleted")
        _commit_state(completion, record)
        checkpoint("catalog_committed")
    if any(_present(checked_path(Path(move["new"]))) for move in record["moves"]):
        raise FinalizationError("削除後のファイル不在を確認できません")
    history["records"][record["id"]]["phase"] = "deleted"
    write_json(path, history)
    _journal(completion).unlink()
    return "committed"


def _apply_entry(completion, preview, row, checkpoint):
    stamp = now_jst().isoformat()
    record = {
        **row, "schema_version": 1, "phase": "cleaning", "action": preview.action,
        "paths": _binding(completion), "output": str(preview.directory) if preview.directory else None,
    }
    if preview.action == "retire":
        record["id"], record["directory_id"] = uuid4().hex, preview.operation
        record["archive_after"] = {**record["archive_after"], "updated_at": stamp}
    elif preview.action == "restore":
        record["archive_before"], record["archive_after"] = row["archive_after"], row["archive_before"]
        record["moves"] = [{**move, "old": move["new"], "new": move["old"]} for move in row["moves"]]
    else:
        record["original_archive_locator"] = row["archive_before"]["locator"]
        record["archive_before"] = row["archive_after"]
        record["archive_after"] = {**row["archive_after"], "state": "deleted", "updated_at": stamp}
    _validate_record(completion, record)
    if _state(CatalogService(completion.catalog), record) != "before":
        raise FinalizationError("元ZIP整理前のCatalog状態が変わりました")
    write_json(_journal(completion), record)
    checkpoint("recorded")
    if preview.action == "delete":
        return _finish_delete(completion, record, checkpoint)
    try:
        for move in record["moves"]:
            _reconcile_file(move, "after")
            checkpoint("file_moved")
        _commit_state(completion, record)
        checkpoint("catalog_committed")
        return _finish_move(completion, record, "after")
    except Exception:
        if _finish_move(completion, record, _state(CatalogService(completion.catalog), record)) == "committed":
            return "committed"
        raise


def _apply_cleanup(completion, preview, checkpoint) -> CleanupResult:
    selected = preview.records[0]["id"] if preview.action in {"restore", "delete"} else None
    current = preview_cleanup(
        completion, action=preview.action, directory=preview.directory,
        selected=selected, operation=preview.operation,
    )
    if current != preview:
        raise FinalizationError("元ZIP整理のプレビューが変わりました")
    completed = 0
    errors = []
    for row in current.records:
        try:
            _apply_entry(completion, current, row, checkpoint)
        except Exception as exc:  # noqa: BLE001 - report committed rows and preserve the journal
            errors.append(str(exc))
            if _present(_journal(completion)):
                errors.append(f"RECOVERY_REQUIRED: {_journal(completion)}")
                break
        else:
            completed += 1
    return CleanupResult(completed, tuple(errors))


def apply_cleanup(completion: WorkCompletion, preview: CleanupPreview, *, checkpoint=_noop) -> CleanupResult:
    if not preview.records:
        raise FinalizationError("整理するファイルがありません")
    watchlist = WatchlistService(completion.watchlist)
    with catalog_work_lock(completion.catalog), watchlist.edit_lock():
        if preview.directory is None:
            return _apply_cleanup(completion, preview, checkpoint)
        location = checked_path(preview.directory)
        with CatalogJobLock(location.parent.parent / "work-finalization"):
            return _apply_cleanup(completion, preview, checkpoint)


def recover_cleanup(completion: WorkCompletion) -> str:
    journal = _journal(completion)
    watchlist = WatchlistService(completion.watchlist)
    with catalog_work_lock(completion.catalog, recovery_marker=journal), watchlist.edit_lock():
        record = read_json(journal)
        if not record:
            raise FinalizationError("復旧待ちの元ZIP整理はありません")
        _validate_record(completion, record)
        if record["action"] == "delete":
            directory = checked_path(Path(record["output"]))
            with CatalogJobLock(directory.parent.parent / "work-finalization"):
                receipt, _, _ = _verified_completion(completion, directory, _noop)
                if receipt["operation"] != record["receipt"]:
                    raise FinalizationError("整理時の終了確定を確認できません")
                return _finish_delete(completion, record)
        return _finish_move(completion, record, _state(CatalogService(completion.catalog), record))
