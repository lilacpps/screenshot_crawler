"""Explicit, pixel-verified PNG compression of owned completed archives."""

from __future__ import annotations

import copy
import hashlib
import io
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4
from zipfile import ZIP_STORED, ZipFile

from PIL import Image

from screenshot_crawler.catalog import Artifact, CatalogService
from screenshot_crawler.catalog.service import now_jst
from screenshot_crawler.maintenance.recrawl import PrepareRecrawlError, ScanResult, scan_catalog
from screenshot_crawler.maintenance.recrawl_apply import (
    RecrawlPaths,
    _archive_binding,
    _belongs,
    _check_missing_path,
    _fact,
    _guard_work,
    _noop,
    _present,
    _preview_entry,
    _review_record,
    _work_binding,
    can_accept,
)
from screenshot_crawler.maintenance.volume_builder.inventory import checked_path, file_state
from screenshot_crawler.maintenance.volume_builder.packaging import archive_hash, page_members
from screenshot_crawler.maintenance.volume_builder.storage import read_json, work_file, write_json
from screenshot_crawler.maintenance.work_deletion import _move_no_clobber, _same_volume
from screenshot_crawler.maintenance.work_deletion_gate import catalog_work_lock
from screenshot_crawler.watchlist.service import WatchlistService


@dataclass(frozen=True, slots=True)
class WebPPreview:
    work_key: str
    paths: dict
    entries: tuple[ScanResult, ...]
    operation: str
    plans: tuple[dict, ...]
    results: tuple[dict, ...]


def can_convert(row: ScanResult) -> bool:
    return bool(
        can_accept(row) and row.reason is None and row.artifact and row.run
        and row.inspection and dict(row.inspection.extension_counts).get(".png", 0)
    )


def converted_items(paths: RecrawlPaths, work_key: str, entries: tuple[ScanResult, ...]) -> set[int]:
    """Show provenance only while the exact accepted archive is still current."""
    proofs = _review_record(paths, work_key).get("webp_conversions", [])
    return {
        row.item.id for row in entries for proof in proofs
        if proof.get("converted") and proof.get("work") == _work_binding(row)
        and proof.get("input") == _archive_binding(row)
        and row.artifact and proof.get("verified_at") == row.artifact.last_verified_at
    }


def _encode_png(payload: bytes) -> tuple[bytes | None, str, dict]:
    """Only eight-bit static pixels without color interpretation ambiguity."""
    with Image.open(io.BytesIO(payload)) as source:
        if source.format != "PNG":
            raise PrepareRecrawlError("PNGメンバーの実体がPNGではありません")
        if (
            payload[24] > 8 or source.mode not in {"1", "L", "LA", "P", "RGB", "RGBA"}
            or getattr(source, "n_frames", 1) != 1
            or max(source.size) > 16383 or source.width * source.height > 16_000_000
        ):
            return None, "非対応のbit深度・アニメーション・寸法", {}
        if any(key in source.info for key in ("icc_profile", "gamma", "srgb", "chromaticity", "exif")):
            return None, "色管理・EXIF情報を持つPNGは保持", {}
        original = source.convert("RGBA")
        pixels = original.tobytes()
        proof = {"width": original.width, "height": original.height,
                 "rgba_sha256": hashlib.sha256(pixels).hexdigest()}
        try:
            encoded = io.BytesIO()
            original.save(encoded, "WEBP", lossless=True, exact=True, method=4)
            data = encoded.getvalue()
            # Require the lossless bitstream, not merely a .webp suffix.
            if (
                data[:4] != b"RIFF" or data[8:16] != b"WEBPVP8L"
                or int.from_bytes(data[4:8], "little") + 8 != len(data)
                or 20 + int.from_bytes(data[16:20], "little")
                + (int.from_bytes(data[16:20], "little") & 1) != len(data)
            ):
                return None, "ロスレスVP8Lを確認できないためPNGを保持", proof
            with Image.open(io.BytesIO(data)) as decoded:
                if decoded.size != original.size or decoded.convert("RGBA").tobytes() != pixels:
                    return None, "画素不一致のためPNGを保持", proof
        except (OSError, ValueError):
            return None, "WebP変換・検証失敗のためPNGを保持", proof
        if len(data) >= len(payload):
            return None, "容量が減らないためPNGを保持", proof
        return data, "RGBA完全一致", proof


def _convert_archive(row: ScanResult, destination: Path, check, *, created=_noop) -> dict:
    assert row.artifact and row.artifact.locator and row.run
    original = checked_path(Path(row.artifact.locator))
    evidence = []
    with ZipFile(original) as source, ZipFile(destination, "x") as output:
        created(destination)
        members = page_members(source, original, row.run.page_count)
        output.comment = source.comment
        for member in members:
            check()
            payload = source.read(member)  # also verifies CRC
            data, reason, proof = None, "変更なし", {}
            if Path(member.filename).suffix.lower() == ".png":
                data, reason, proof = _encode_png(payload)
            changed = data is not None
            target = copy.copy(member)
            if changed:
                target.filename = str(Path(member.filename).with_suffix(".webp"))
                target.compress_type = ZIP_STORED
            saved = data if changed else payload
            output.writestr(target, saved)
            evidence.append({
                "input_member": member.filename, "member": target.filename,
                "input_sha256": hashlib.sha256(payload).hexdigest(),
                "sha256": hashlib.sha256(saved).hexdigest(),
                "input_size": len(payload), "size": len(saved),
                "converted": changed, "reason": reason, **proof,
            })
    with destination.open("r+b") as stream:
        os.fsync(stream.fileno())
    with ZipFile(destination) as output:
        for member, expected in zip(page_members(output, destination, len(evidence)), evidence, strict=True):
            check()
            if (member.filename != expected["member"]
                    or hashlib.sha256(output.read(member)).hexdigest() != expected["sha256"]):
                raise PrepareRecrawlError("変換したZIPの検証に失敗しました")
    converted = sum(page["converted"] for page in evidence)
    size = destination.stat().st_size
    # Recompression of unchanged members must not enlarge the archive overall.
    if not converted or size >= row.artifact.byte_size:
        for page in evidence:
            if page["converted"]:
                page["reason"] = "ZIP容量が減らないためPNGを保持"
            page.update(member=page["input_member"], sha256=page["input_sha256"],
                        size=page["input_size"], converted=False)
        size, sha = row.artifact.byte_size, row.sha256
        converted = 0
    else:
        sha = archive_hash(destination, check)
    return {"sha256": sha, "byte_size": size, "converted": converted, "pages": evidence}


def _current(paths, work_key, selected, *, check=_noop):
    _guard_work(paths, work_key)
    if (not selected or len({row.item.id for row in selected}) != len(selected)
            or any(row.work.work_key != work_key or not can_convert(row) for row in selected)):
        raise PrepareRecrawlError("採用できるPNG入りの現役ZIPを選択してください")
    entries = scan_catalog(
        CatalogService(paths.catalog), work_key=work_key, item_ids=[row.item.id for row in selected],
        watchlist=WatchlistService(paths.watchlist), library_dir=paths.library, check=check,
    ).results
    if entries != tuple(sorted(selected, key=lambda row: row.item.id)):
        raise PrepareRecrawlError("品質確認後に範囲または入力ZIPが変わりました")
    return entries


def preview_webp(paths: RecrawlPaths, work_key: str, selected: tuple[ScanResult, ...],
                 *, check=_noop) -> WebPPreview:
    entries = _current(paths, work_key, selected, check=check)
    operation = uuid4().hex
    plans = tuple(_preview_entry(paths, row, f"png-webp-{operation}") for row in entries)
    if any(not _same_volume(Path(row.artifact.locator), Path(plan["backup_locator"]))
           for row, plan in zip(entries, plans, strict=True)):
        raise PrepareRecrawlError("元ZIPと退避先は同一ボリュームにしてください")
    results = []
    with TemporaryDirectory(prefix="crawler-webp-") as temp:
        for row in entries:
            check()
            results.append(_convert_archive(row, Path(temp) / f"{row.item.id}.zip", check))
    _current(paths, work_key, entries, check=check)
    return WebPPreview(work_key, paths.identity(), entries, operation, plans, tuple(results))


def _stage_path(row: ScanResult, operation: str) -> Path:
    assert row.artifact and row.artifact.locator
    original = checked_path(Path(row.artifact.locator))
    return checked_path(original.with_name(f".png-webp-{operation}-{row.artifact.id}.zip"))


def _record(paths: RecrawlPaths, preview: WebPPreview, stamp) -> dict:
    before_review = read_json(work_file(paths.management, "recrawl_review", preview.work_key))
    review = _review_record(paths, preview.work_key)
    rows = []
    for row, plan, result in zip(preview.entries, preview.plans, preview.results, strict=True):
        archive = row.artifact
        assert archive
        after = replace(archive, sha256=result["sha256"], byte_size=result["byte_size"],
                        last_verified_at=stamp.isoformat(), updated_at=stamp.isoformat())
        binding = _archive_binding(replace(row, artifact=after, sha256=after.sha256))
        review["entries"][str(row.item.id)] = {
            "work": _work_binding(row), "input": binding, "decision": "accept",
            "archive_verified_at": stamp.isoformat(),
        }
        review.setdefault("webp_conversions", []).append({
            "operation": preview.operation, "work": _work_binding(row), "input": binding,
            "verified_at": stamp.isoformat(), "previous_artifact": asdict(archive),
            "backup_locator": plan["backup_locator"] if result["converted"] else None,
            **result,
        })
        status = plan["retained_status"]
        if status is None and len(plan["moves"]) > 1:
            move = plan["moves"][1]
            status = {"path": move["old"], "size": move["size"], "sha256": move["sha256"]}
        rows.append({
            "item": asdict(row.item), "source": asdict(row.source), "run": asdict(row.run),
            "before": asdict(archive), "after": asdict(after),
            "backup": plan["backup_locator"], "stage": str(_stage_path(row, preview.operation)),
            "converted": result["converted"], "retained_status": status,
            "absent_status": plan["absent_status"], "missing_path": None,
        })
    return {
        "schema_version": 1, "kind": "png_webp", "phase": "preparing",
        "operation": preview.operation, "paths": paths.identity(),
        "work": _work_binding(preview.entries[0]), "rows": rows,
        "review_before": before_review, "review_after": review,
    }


def _catalog_state(paths: RecrawlPaths, record: dict) -> str:
    catalog = CatalogService(paths.catalog)
    if not _belongs(catalog, record["work"]):
        raise PrepareRecrawlError("Workの同一性が変わりました")
    states = []
    for row in record["rows"]:
        before = row["before"]
        if (asdict(catalog.get_item(before["item_id"])) != row["item"]
                or asdict(catalog.get_source(row["source"]["id"])) != row["source"]
                or asdict(catalog.get_crawl_run(row["run"]["id"])) != row["run"]
                or catalog.latest_successful_run_id(before["item_id"]) != row["run"]["id"]):
            raise PrepareRecrawlError("取得担当または取得履歴が変わりました")
        actual = asdict(catalog.get_artifact(before["id"]))
        states.append("before" if actual == before else "after" if actual == row["after"] else "other")
    if not states or len(set(states)) != 1 or states[0] == "other":
        raise PrepareRecrawlError("WebP変換のCatalog前後状態を証明できません")
    return states[0]


def _validate_record(paths: RecrawlPaths, record: dict) -> None:
    if (record.get("paths") != paths.identity() or record.get("kind") != "png_webp"
            or UUID(record["operation"]).hex != record["operation"]):
        raise PrepareRecrawlError("WebP変換journalの対象を確認できません")
    library = checked_path(paths.library)
    seen = set()
    for row in record["rows"]:
        before, after = row["before"], row["after"]
        if (before["id"] in seen or row["item"]["work_id"] != record["work"]["work_id"]
                or before["item_id"] != row["item"]["id"]
                or before["crawl_run_id"] != row["run"]["id"]
                or row["run"]["source_id"] != row["source"]["id"]
                or {key: value for key, value in before.items()
                    if key not in {"sha256", "byte_size", "last_verified_at", "updated_at"}}
                != {key: value for key, value in after.items()
                    if key not in {"sha256", "byte_size", "last_verified_at", "updated_at"}}
                or (not row["converted"] and (before["sha256"], before["byte_size"])
                    != (after["sha256"], after["byte_size"]))):
            raise PrepareRecrawlError("WebP変換journalの取得記録が一致しません")
        seen.add(before["id"])
        original = checked_path(Path(row["before"]["locator"]))
        backup = checked_path(paths.backup / f"png-webp-{record['operation']}" / original.relative_to(library))
        stage = checked_path(original.with_name(f".png-webp-{record['operation']}-{row['before']['id']}.zip"))
        if (checked_path(Path(row["backup"])) != backup or checked_path(Path(row["stage"])) != stage
                or row["after"]["locator"] != row["before"]["locator"]):
            raise PrepareRecrawlError("WebP変換journalのパスが一致しません")
        expected_status = checked_path(paths.status / original.relative_to(library).with_suffix(".json"))
        status = row.get("retained_status")
        if ((status and checked_path(Path(status["path"])) != expected_status)
                or (row.get("absent_status") and checked_path(Path(row["absent_status"])) != expected_status)):
            raise PrepareRecrawlError("WebP変換journalのstatusパスが一致しません")
        _check_missing_path(row)


def _remove_verified(path: Path, expected: tuple) -> None:
    if _present(path):
        if _fact(path) != expected:
            raise PrepareRecrawlError(f"一時ZIPが変更されています: {path}")
        path.unlink()


def _finish_webp(paths: RecrawlPaths, record: dict, direction: str) -> str:
    _validate_record(paths, record)
    review_path = work_file(paths.management, "recrawl_review", record["work"]["work_key"])
    actual_review = read_json(review_path)
    if actual_review not in (record["review_before"], record["review_after"]):
        raise PrepareRecrawlError("品質判断の記録が変更されています")
    for row in record["rows"]:
        backup, stage = (checked_path(Path(row[name])) for name in ("backup", "stage"))
        original = checked_path(Path(row["before"]["locator"]))
        before = (row["before"]["byte_size"], row["before"]["sha256"].lower())
        after = (row["after"]["byte_size"], row["after"]["sha256"].lower())
        if not row["converted"]:
            if _fact(original) != before:
                raise PrepareRecrawlError("保持するZIPが変更されています")
            continue
        if direction == "after":
            if _fact(backup) != before or _fact(original) != after:
                raise PrepareRecrawlError("変換後ZIPまたは退避ZIPが一致しません")
        elif _present(backup):
            if _fact(backup) != before:
                raise PrepareRecrawlError("退避ZIPが変更されています")
            _remove_verified(original, after)
            _move_no_clobber(backup, original, *before)
        elif _fact(original) != before:
            raise PrepareRecrawlError("変換前ZIPを確認できません")
        _remove_verified(stage, after)
    if direction == "after":
        write_json(review_path, record["review_after"])
    elif actual_review != record["review_before"]:
        if record["review_before"] is None:
            review_path.unlink()
        else:
            write_json(review_path, record["review_before"])
    paths.journal.unlink()
    return "committed" if direction == "after" else "rolled_back"


def recover_webp(paths: RecrawlPaths, record: dict) -> str:
    """Called only by recover_recrawl under its Catalog/Watchlist recovery locks."""
    _validate_record(paths, record)
    return _finish_webp(paths, record, _catalog_state(paths, record))


def apply_webp(paths: RecrawlPaths, preview: WebPPreview, *, checkpoint=_noop, check=_noop) -> int:
    watchlist = WatchlistService(paths.watchlist)
    staged = []
    with catalog_work_lock(paths.catalog), watchlist.edit_lock():
        if paths.identity() != preview.paths:
            raise PrepareRecrawlError("WebP変換の保存先が変わりました")
        _current(paths, preview.work_key, preview.entries, check=check)
        if tuple(_preview_entry(paths, row, f"png-webp-{preview.operation}")
                 for row in preview.entries) != preview.plans:
            raise PrepareRecrawlError("変換のプレビュー後に入力状態が変わりました")
        stamp = now_jst()
        record = _record(paths, preview, stamp)
        try:
            # All encoding/verification finishes before any original ZIP is moved.
            for row, expected in zip(preview.entries, preview.results, strict=True):
                if not expected["converted"]:
                    continue
                stage = _stage_path(row, preview.operation)
                if _present(stage):
                    raise PrepareRecrawlError(f"一時ZIPの保存先が使用中です: {stage}")
                def created(path):
                    staged.append((path, file_state(path)[2]))

                if _convert_archive(row, stage, check, created=created) != expected:
                    raise PrepareRecrawlError("変換結果がプレビューと一致しません")
            _current(paths, preview.work_key, preview.entries, check=check)
            _validate_record(paths, record)
            if _catalog_state(paths, record) != "before":
                raise PrepareRecrawlError("変換前の取得記録を確認できません")
            check()
            write_json(paths.journal, record)
        except BaseException:
            # No original or Catalog mutation has occurred yet; only our exclusive creations.
            if not _present(paths.journal):
                for stage, inode in staged:
                    if _present(stage) and file_state(checked_path(stage))[2] == inode:
                        stage.unlink()
            raise
        try:
            checkpoint("recorded")
            for row in record["rows"]:
                if not row["converted"]:
                    continue
                original = checked_path(Path(row["before"]["locator"]))
                _move_no_clobber(original, checked_path(Path(row["backup"])),
                                 row["before"]["byte_size"], row["before"]["sha256"])
                checkpoint("original_moved")
                _move_no_clobber(checked_path(Path(row["stage"])), original,
                                 row["after"]["byte_size"], row["after"]["sha256"])
                checkpoint("converted_installed")
            CatalogService(paths.catalog).adopt_archive_fingerprints({
                Artifact(**row["before"]): (row["after"]["sha256"], row["after"]["byte_size"])
                for row in record["rows"]
            }, verified_at=stamp)
            checkpoint("catalog_committed")
            _finish_webp(paths, record, "after")
        except Exception:
            try:
                recovered = recover_webp(paths, record)
            except Exception as exc:
                raise PrepareRecrawlError(f"RECOVERY_REQUIRED: {paths.journal}") from exc
            if recovered != "committed":
                raise
    return len(preview.entries)
