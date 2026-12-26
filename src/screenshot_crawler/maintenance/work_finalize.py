"""Verify generated volumes and commit a Work's finalization receipt."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import BadZipFile, ZipFile

from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.catalog.job_lock import CatalogJobLock
from screenshot_crawler.maintenance.recrawl import scan_catalog
from screenshot_crawler.maintenance.recrawl_apply import (
    RecrawlPaths,
    decisions,
    quality_approved,
    recrawl_history,
)
from screenshot_crawler.maintenance.volume_builder.export import (
    _directory_id,
    _fingerprint_directory,
    _key,
    _safe_name,
    export_pending,
    generation_plan_digest,
    output_names,
)
from screenshot_crawler.maintenance.volume_builder.inventory import (
    IMAGE_SUFFIXES,
    FinalizationError,
    checked_path,
    digest,
)
from screenshot_crawler.maintenance.volume_builder.packaging import (
    _page_evidence,
    page_members,
    stream_hash,
)
from screenshot_crawler.maintenance.volume_builder.planner import MappingDraft, build_plan
from screenshot_crawler.maintenance.volume_builder.storage import (
    input_identity,
    load_draft,
    load_reference,
    parse_draft,
    read_json,
    work_file,
    write_json,
)
from screenshot_crawler.maintenance.work_completion import WorkCompletion
from screenshot_crawler.maintenance.work_deletion_gate import (
    catalog_work_lock,
    work_deletion_gate_path,
)
from screenshot_crawler.watchlist.service import WatchlistService


def _noop(*_):
    pass


@dataclass(frozen=True, slots=True)
class FinalizationPreview:
    work_key: str
    blockers: tuple[str, ...]
    evidence: dict | None = None
    mapping: MappingDraft | None = None

    @property
    def ready(self) -> bool:
        return not self.blockers and self.evidence is not None


def _journal(completion: WorkCompletion) -> Path:
    return checked_path(work_deletion_gate_path(completion.catalog) / "finalize-pending.json")


def finalization_recovery_needed(completion: WorkCompletion) -> bool:
    record = read_json(_journal(completion))
    return record is not None and record.get("work_key") == completion.work_key


def generation_manifest(completion: WorkCompletion) -> dict:
    path = work_file(completion.management, "finalization", completion.work_key)
    manifest = read_json(path)
    if not manifest or manifest.get("verified") is not True:
        raise FinalizationError("検証済みの巻生成記録がありません")
    try:
        if (
            UUID(manifest["operation"]).hex != manifest["operation"]
            or generation_plan_digest(manifest) != manifest["plan_digest"]
        ):
            raise FinalizationError("巻生成記録の計画digestが一致しません")
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise FinalizationError("巻生成記録の形式を確認できません") from exc
    return manifest


def verify_generated_output(
    completion: WorkCompletion, manifest: dict, *, directory: Path | None = None, check=_noop,
) -> Path:
    recorded = checked_path(Path(manifest["output"]))
    output = recorded if directory is None else checked_path(directory)
    for path in (
        completion.catalog, completion.watchlist, completion.library, completion.status, completion.management,
    ):
        protected = checked_path(path)
        if output.is_relative_to(protected) or protected.is_relative_to(output):
            raise FinalizationError("完成品の場所と管理対象の場所が重なっています")
    if directory is None and _directory_id(output) != manifest.get("directory_id"):
        raise FinalizationError("完成品フォルダの所有と当初の保存先を確認してください")
    volumes = manifest.get("volumes")
    if not isinstance(volumes, list) or not volumes:
        raise FinalizationError("巻生成記録に完成品がありません")
    hashes = {}
    try:
        for volume in volumes:
            file = volume["file"]
            if not _safe_name(file) or _key(file) in {_key(value) for value in hashes}:
                raise FinalizationError("完成品の名前が不正または重複しています")
            hashes[file] = volume["sha256"]
        if _fingerprint_directory(output, set(hashes), check) != hashes:
            raise FinalizationError("完成品ZIPのSHA-256が生成記録と一致しません")
        for volume in volumes:
            path = checked_path(output / volume["file"])
            pages = volume["pages"]
            if not isinstance(pages, list) or len(pages) != volume["page_count"]:
                raise FinalizationError("生成記録のページ対応に不足があります")
            with ZipFile(path) as zip_file:
                for member, page in zip(page_members(zip_file, path, len(pages)), pages, strict=True):
                    with zip_file.open(member) as stream:
                        if (
                            member.filename != page["member"] or member.CRC != page["crc32"]
                            or stream_hash(stream, check) != page["sha256"]
                        ):
                            raise FinalizationError("完成品ZIPの収録ページが生成記録と一致しません")
    except (BadZipFile, KeyError, TypeError, OSError) as exc:
        raise FinalizationError("完成品と生成記録の完全な照合に失敗しました") from exc
    return output


def _current_plan(completion, inventory, manifest, mapping):
    owner = {**input_identity(inventory), "catalog_path": str(completion.catalog.resolve())}
    if manifest.get("work") != owner:
        raise FinalizationError("巻生成記録が現在のWork/Catalogに対応していません")
    layout = manifest.get("layout_revision")
    if (
        layout is not None and layout != inventory.layout_revision
        or layout is None and manifest["input_revision"] != inventory.revision
    ):
        raise FinalizationError("入力と取得範囲が生成時から変わりました。完成品を再生成してください")
    try:
        generated_mapping = parse_draft(manifest["mapping"])
    except (ValueError, TypeError, KeyError) as exc:
        raise FinalizationError("生成記録の巻設定を検証できません") from exc
    saved, _, token = load_draft(completion.management, inventory)
    if (mapping is not None and mapping != generated_mapping) or (
        mapping is None and token is not None and saved != generated_mapping
    ):
        raise FinalizationError("現在の巻設定は生成済みの設定と一致しません")
    if generated_mapping.reference_evidence is not None:
        current_reference = load_reference(completion.management, inventory)
        if (
            current_reference is None or current_reference.get("evidence_digest")
            != generated_mapping.reference_evidence
        ):
            raise FinalizationError("公開巻情報が生成記録と一致しません")
    return build_plan(inventory, generated_mapping)


def _verify_inputs(plan, manifest, check) -> None:
    expected_rows = [row for volume in plan.volumes for row in volume.rows]
    fields = ("item_id", "source_id", "run_id", "artifact_id", "sha256", "position")
    expected = [
        (row.item.id, row.source.id, row.run.id, row.artifact.id, row.artifact.sha256, row.position)
        for row in expected_rows
    ]
    try:
        actual = [tuple(entry[key] for key in fields) for entry in manifest["inputs"]]
        omissions = [(row["source_id"], row["item_id"]) for row in manifest["omissions"]]
        if expected != actual or omissions != [(row.source.id, row.item.id) for row in plan.omissions]:
            raise FinalizationError("収録入力や除外範囲が変わりました。完成品を再生成してください")
        output = Path(manifest["output"])
        expected_directory, names = output_names(plan, output.parent.parent)
        if output != expected_directory:
            raise FinalizationError("完成品の保存先が巻設定と一致しません")
        if len(plan.volumes) != len(manifest["volumes"]):
            raise FinalizationError("巻数が生成記録と一致しません")
        material = _frontmatter_records(plan, manifest)
        for volume, name, record in zip(plan.volumes, names, manifest["volumes"], strict=True):
            if volume.number is None and record.get("label") != volume.label:
                raise FinalizationError("別冊の名称が生成記録と一致しません")
            pages = _verified_prefix(material.get(volume.number), record["pages"])
            if (volume.number, volume.mode, name, volume.page_count + len(pages)) != (
                record["volume"], record["mode"], record["file"], record["page_count"],
            ):
                raise FinalizationError("巻構成やページ数が生成記録と一致しません")
            for row in volume.rows:
                for proof in _page_evidence(row, check, None, 1):
                    if volume.mode == "merge":
                        proof["member"] = f"page-{len(pages) + 1:04d}{Path(proof['member']).suffix}"
                    pages.append(proof)
            if pages != record["pages"]:
                raise FinalizationError("巻の収録順と実測ページが生成記録と一致しません")
            if volume.mode == "copy" and record["sha256"] != volume.rows[0].artifact.sha256.lower():
                raise FinalizationError("そのまま収録した巻の実測SHAが一致しません")
    except (IndexError, KeyError, TypeError) as exc:
        raise FinalizationError("生成記録に完全な収録証拠がありません") from exc


def _frontmatter_records(plan, manifest) -> dict:
    if "frontmatter" not in manifest:
        return {}
    entries = manifest["frontmatter"]
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise FinalizationError("巻頭追加の生成記録が不正です")
    numbers = [volume.number for volume in plan.volumes
               if volume.mode == "merge" and volume.number is not None]
    if [entry.get("volume") for entry in entries] != numbers:
        raise FinalizationError("巻頭追加の生成記録と話統合巻が一致しません")
    return {entry["volume"]: entry for entry in entries}


def _verified_prefix(selection: dict | None, output_pages: list[dict]) -> list[dict]:
    """Check stored insertion evidence independently of retained material files."""
    if selection is None:
        return []
    count = selection["added_count"]
    if type(count) is not int or count < 0 or count > len(output_pages):
        raise FinalizationError("巻頭追加枚数の生成記録が不正です")
    if count == 0:
        return []
    material = selection["material"]
    approval = selection["approval_input"]
    if (not isinstance(material, dict) or not isinstance(approval, dict)
            or approval.get("pages_verified") is not True or not approval.get("body")
            or not isinstance(material.get("pages"), list) or count > len(material["pages"])):
        raise FinalizationError("巻頭ページの承認証拠がありません")
    prefix = output_pages[:count]
    for index, (page, source) in enumerate(zip(prefix, material["pages"][:count], strict=True), 1):
        member = source["name"]
        suffix = Path(member).suffix
        if (suffix not in IMAGE_SUFFIXES or member != f"page-{index:04d}{suffix}"
                or page.get("frontmatter_index") != index or page.get("member") != member
                or page.get("sha256") != source["sha256"] or "source_id" in page):
            raise FinalizationError("巻頭素材と生成ZIPの先頭ページ記録が一致しません")
    return prefix


def preview_finalization(
    completion: WorkCompletion, paths: RecrawlPaths, *, mapping: MappingDraft | None = None, check=_noop,
) -> FinalizationPreview:
    key = completion.work_key
    if any(getattr(paths, name).resolve() != getattr(completion, name).resolve() for name in (
        "catalog", "watchlist", "library", "status", "management",
    )):
        raise FinalizationError("終了確定と品質確認の保存先が一致しません")
    with catalog_work_lock(completion.catalog):
        document = WatchlistService(completion.watchlist).read_document(require_file=True)
        if document.is_archived(key):
            return FinalizationPreview(key, ("アーカイブ済みです。履歴は終了確定済みの表示を確認してください",))
        if export_pending(completion.management, key):
            return FinalizationPreview(key, ("巻の公開が復旧待ちです",))
        try:
            inventory = completion.inventory(check=check)
            manifest = generation_manifest(completion)
            plan = _current_plan(completion, inventory, manifest, mapping)
            blockers = list(plan.blockers)
            if not plan.volumes:
                blockers.append("確認できる完成巻がありません")
            acknowledgements = completion.omissions(inventory)
            for row in plan.omissions:
                if row.source.id not in acknowledgements:
                    blockers.append(f"Source {row.source.id} の未収録了承が必要です")
            current_pending = {row.item.id for row in inventory.rows if row.item.status == "pending"}
            for record in recrawl_history(paths, key):
                if (
                    record["phase"] == "prepared" and record["work"] == input_identity(inventory)
                    and record["item_before"]["id"] in current_pending
                ):
                    blockers.append(f"Item {record['item_before']['id']} は再取得準備後のpendingです")
            scan = scan_catalog(
                CatalogService(completion.catalog), work_key=key,
                watchlist=WatchlistService(completion.watchlist), library_dir=completion.library, check=check,
            )
            reviewed = decisions(paths, key, scan)
            quality = {row.source.id: row for row in scan.results if row.source is not None}
            quality_evidence = []
            for volume in plan.volumes:
                for row in volume.rows:
                    result = quality.get(row.source.id)
                    decision = reviewed.get(row.item.id)
                    if (
                        result is None or result.artifact != row.artifact or not quality_approved(result, decision)
                    ):
                        blockers.append(f"Source {row.source.id} の現在のZIPに品質判断が必要です")
                    else:
                        quality_evidence.append((
                            row.source.id, result.sha256, result.policy_revision, decision or "preferred",
                        ))
            if blockers:
                return FinalizationPreview(key, tuple(dict.fromkeys(blockers)))
            _verify_inputs(plan, manifest, check)
            directory = verify_generated_output(completion, manifest, check=check)
        except FinalizationError as exc:
            return FinalizationPreview(key, (str(exc),))
    return FinalizationPreview(key, (), {
        "work": input_identity(inventory),
        "watchlist_revision": document.revision,
        "paths": paths.identity(),
        "manifest_digest": digest(manifest),
        "generation_operation": manifest["operation"],
        "directory": str(directory),
        "decision_digest": digest(quality_evidence),
        "omission_digest": digest([(row.source.id, acknowledgements[row.source.id]) for row in plan.omissions]),
    }, mapping)


def _receipt_store(completion: WorkCompletion) -> tuple[Path, dict]:
    path = work_file(completion.management, "finalization_receipts", completion.work_key)
    catalog = str(completion.catalog.resolve())
    store = read_json(path) or {"schema_version": 1, "catalog": catalog, "receipts": {}}
    if store.get("catalog") != catalog or not isinstance(store.get("receipts"), dict):
        raise FinalizationError("終了確定の保存先が現在のCatalogに対応していません")
    return path, store


def _verify_receipt(completion: WorkCompletion, receipt: dict) -> None:
    try:
        evidence = {
            name: receipt[name] for name in (
                "work", "watchlist_revision", "paths", "manifest_digest", "generation_operation",
                "directory", "decision_digest", "omission_digest",
            )
        }
        approved = digest(evidence)
        nonce = receipt["nonce"]
        if (
            UUID(nonce).hex != nonce or receipt["approval"] != approved
            or receipt["operation"] != digest((nonce, approved))[:32]
        ):
            raise FinalizationError("終了確定の承認証跡が記録された操作IDと一致しません")
    except (AttributeError, KeyError, TypeError) as exc:
        raise FinalizationError("終了確定の承認証跡が不完全です") from exc
    work = CatalogService(completion.catalog).find_work(completion.work_key)
    if (
        work is None or receipt["work"] != {
            "work_key": work.work_key, "work_id": work.id, "created_at": work.created_at,
        }
        or any(receipt["paths"].get(name) != str(getattr(completion, name).resolve()) for name in (
            "catalog", "watchlist", "library", "status", "management",
        ))
    ):
        raise FinalizationError("終了確定記録の現在のWorkを証明できません")


def active_receipt(completion: WorkCompletion) -> dict | None:
    document = WatchlistService(completion.watchlist).read_document(require_file=True)
    operation = document.archive_receipt(completion.work_key)
    if operation is None:
        return None
    _, store = _receipt_store(completion)
    receipt = store["receipts"].get(operation)
    if receipt is None:
        return None
    _verify_receipt(completion, receipt)
    if receipt["operation"] != operation:
        raise FinalizationError("終了確定記録とWatchlistの操作IDが一致しません")
    return receipt


def _persist_receipt(completion, receipt):
    _verify_receipt(completion, receipt)
    path, store = _receipt_store(completion)
    operation = receipt["operation"]
    previous = store["receipts"].get(operation)
    if previous is not None and previous != receipt:
        raise FinalizationError("同じ操作IDの終了確定記録が一致しません")
    store["receipts"][operation] = receipt
    write_json(path, store)


def apply_finalization(
    completion: WorkCompletion, paths: RecrawlPaths, preview: FinalizationPreview, *, checkpoint=_noop,
) -> dict:
    if not preview.ready or preview.work_key != completion.work_key:
        raise FinalizationError("完了条件を満たしたプレビューが必要です")
    service = WatchlistService(completion.watchlist)
    with catalog_work_lock(completion.catalog), service.edit_lock():
        previous = active_receipt(completion)
        if previous and previous.get("approval") == digest(preview.evidence):
            return previous
        directory = checked_path(Path(preview.evidence["directory"]))
        with CatalogJobLock(directory.parent.parent / "work-finalization"):
            fresh = preview_finalization(completion, paths, mapping=preview.mapping)
            if fresh != preview:
                raise FinalizationError("終了条件が変更されました。プレビューから確認してください")
            nonce = uuid4().hex
            approved = digest(preview.evidence)
            operation = digest((nonce, approved))[:32]
            receipt = {
                **preview.evidence, "operation": operation, "approval": approved, "nonce": nonce,
                "verified_at": datetime.now(UTC).isoformat(),
            }
            _receipt_store(completion)
            journal = _journal(completion)
            write_json(journal, {
                "schema_version": 1, "phase": "finalizing", "work_key": completion.work_key,
                "receipt": receipt,
            })
            checkpoint("recorded")
            saved = service.set_work_archived(
                completion.work_key, True, expected_revision=preview.evidence["watchlist_revision"],
                receipt_id=operation,
            )
            if saved.archive_receipt(completion.work_key) != operation:
                raise FinalizationError("アーカイブの永続状態を確認できません")
            checkpoint("archived")
            _persist_receipt(completion, receipt)
            if active_receipt(completion) != receipt:
                raise FinalizationError("終了確定の永続状態を確認できません")
            journal.unlink()
            return receipt


def recover_finalization(completion: WorkCompletion, paths: RecrawlPaths) -> str:
    service = WatchlistService(completion.watchlist)
    journal = _journal(completion)
    with catalog_work_lock(completion.catalog, recovery_marker=journal), service.edit_lock():
        state = read_json(journal)
        if state is None or state.get("work_key") != completion.work_key:
            raise FinalizationError("このWorkの終了確定に復旧待ちはありません")
        receipt = state["receipt"]
        _verify_receipt(completion, receipt)
        if receipt["paths"] != paths.identity():
            raise FinalizationError("終了確定の復旧記録が現在の保存先と一致しません")
        document = service.read_document(require_file=True)
        if document.archive_receipt(completion.work_key) == receipt["operation"]:
            directory = checked_path(Path(receipt["directory"]))
            with CatalogJobLock(directory.parent.parent / "work-finalization"):
                manifest = generation_manifest(completion)
                if (
                    receipt["manifest_digest"] != digest(manifest)
                    or receipt["generation_operation"] != manifest["operation"]
                    or receipt["directory"] != manifest["output"]
                    or manifest["work"] != {**receipt["work"], "catalog_path": str(completion.catalog.resolve())}
                ):
                    raise FinalizationError("復旧時に巻生成記録の変更を検出しました")
                verify_generated_output(completion, manifest)
                _persist_receipt(completion, receipt)
                if active_receipt(completion) != receipt:
                    raise FinalizationError("復旧後の終了記録を確認できません")
            result = "committed"
        elif not document.is_archived(completion.work_key):
            result = "rolled_back"
        else:
            raise FinalizationError("終了確定の前後状態を証明できません")
        journal.unlink()
        return result
