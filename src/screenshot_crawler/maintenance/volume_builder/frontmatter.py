"""Storage and validation for optional, authorized front-matter material.

There is intentionally no browser or reader entry point in this module.
Material is accepted only from an explicitly authorized local directory or an
explicit ordered manifest supplied by the caller.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import uuid
from collections.abc import Iterable
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import mkdtemp
from typing import Any

from PIL import Image

from screenshot_crawler.catalog.job_lock import CatalogJobLock
from screenshot_crawler.site_adapters.bookwalker.discovery import (
    parse_bookwalker_product_url,
    parse_bookwalker_series_url,
)

from .inventory import (
    IMAGE_SUFFIXES,
    FinalizationError,
    InputInventory,
    checked_path,
    digest,
    file_state,
)
from .planner import VolumePlan, valid_volume
from .storage import input_identity, read_json, write_json

DEFAULT_MATERIAL_PAGES = 13
MAX_MATERIAL_PAGES = 20
MAX_IMAGE_BYTES = 128 * 1024 * 1024
MAX_IMAGE_PIXELS = 32_000_000
_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}


def merge_volume_starts(plan: VolumePlan) -> dict[int, int]:
    """Include explicitly mapped starts even when their episode ZIP is missing."""
    rows = {row.source.id: row for row in plan.inventory.rows if row.status != "excluded"}
    classified = {entry.source_id for entry in plan.draft.classifications if entry.kind == "episode"}
    starts = {}
    for boundary in plan.draft.boundaries:
        row = rows.get(boundary.source_id)
        if (row is not None and boundary.source_id not in plan.draft.excluded
                and (row.kind == "episode" or row.kind == "unknown" and row.source.id in classified)
                and valid_volume(boundary.volume)):
            if boundary.volume in starts:
                raise FinalizationError("巻開始の実巻番号が重複しています")
            starts[boundary.volume] = boundary.source_id
    copies = {entry.number for entry in plan.volumes if entry.mode == "copy"}
    copies.update(row.volume for row in rows.values() if row.kind == "volume")
    return {number: source_id for number, source_id in starts.items() if number not in copies}


@contextmanager
def frontmatter_lock(root: Path, work_key: str):
    """Serialize mapping, material publication, and review writes for one Work."""

    path = _state_path(root, work_key)
    with CatalogJobLock(path):
        yield


def _work_root(root: Path, work_key: str) -> Path:
    # Keep the derived directory compact on Windows while retaining 96 bits of
    # Work-key entropy.  The full Work identity remains in mapping.json.
    return checked_path(root / "frontmatter" / digest(work_key)[:24])


def _state_path(root: Path, work_key: str) -> Path:
    return checked_path(_work_root(root, work_key) / "mapping.json")


def _volume_root(root: Path, work_key: str, volume: int) -> Path:
    if not valid_volume(volume):
        raise FinalizationError("実巻番号が不正です")
    return checked_path(_work_root(root, work_key) / "volumes" / f"volume-{volume:05d}")


def _read_state(root: Path, inventory: InputInventory) -> dict | None:
    state = read_json(_state_path(root, inventory.work.work_key))
    if state is not None and state.get("kind") != "frontmatter":
        raise FinalizationError("巻頭管理JSONの種別が不正です")
    return state


def _state_token(state: dict | None) -> str | None:
    return digest(state) if state is not None else None


def _check_identity(state: dict, inventory: InputInventory) -> None:
    if state.get("work") != input_identity(inventory):
        raise FinalizationError("巻頭管理JSONが現在のWorkに対応していません")


def load_frontmatter_state(
    root: Path, inventory: InputInventory,
) -> tuple[dict | None, str | None, str]:
    """Load state, CAS token, and a stale explanation."""

    state = _read_state(root, inventory)
    if state is None:
        return None, None, ""
    _check_identity(state, inventory)
    return state, _state_token(state), ""


def _new_state(inventory: InputInventory) -> dict:
    return {
        "schema_version": 1,
        "kind": "frontmatter",
        "work": input_identity(inventory),
        "mappings": {},
        "materials": {},
    }


def _state_for_write(
    root: Path, inventory: InputInventory, expected_token: str | None,
) -> tuple[Path, dict]:
    path = _state_path(root, inventory.work.work_key)
    previous = _read_state(root, inventory)
    if expected_token != _state_token(previous):
        raise FinalizationError("別の画面で巻頭設定が変わりました。再読込してください")
    state = previous or _new_state(inventory)
    _check_identity(state, inventory)
    return path, state


def _require_mapping_entry(entry: dict[str, Any], volume: int) -> dict[str, Any]:
    if not isinstance(entry, dict):
        raise FinalizationError(f"第{volume}巻の紐付け形式が不正です")
    status = entry.get("status", "unresolved")
    if status not in {"unresolved", "blocked", "confirmed", "local_only"}:
        raise FinalizationError(f"第{volume}巻の紐付け状態が不正です")
    if status == "confirmed":
        product_id = entry.get("product_id")
        url = entry.get("url")
        note = entry.get("confirmation_note")
        parsed = parse_bookwalker_product_url(url) if isinstance(url, str) else None
        if parsed is None or parsed.url != url or parsed.external_id != product_id:
            raise FinalizationError(f"第{volume}巻の商品IDと正規URLを確認できません")
        if not isinstance(note, str) or not note.strip():
            raise FinalizationError(f"第{volume}巻の明示確認理由がありません")
    if status == "local_only":
        if entry.get("source") != "authorized_local":
            raise FinalizationError(f"第{volume}巻のローカル素材の根拠がありません")
        if not isinstance(entry.get("confirmation_note"), str) \
                or not entry["confirmation_note"].strip():
            raise FinalizationError(f"第{volume}巻のローカル素材確認理由がありません")
    if entry.get("reason") is not None and not isinstance(entry["reason"], str):
        raise FinalizationError(f"第{volume}巻の保留理由が不正です")
    return entry


def save_frontmatter_mapping(
    root: Path,
    inventory: InputInventory,
    mappings: dict[int | str, dict[str, Any]],
    expected_token: str | None,
) -> str:
    """CAS-replace the full mapping, preserving the other management records."""

    normalized: dict[str, dict[str, Any]] = {}
    for raw_volume, entry in mappings.items():
        try:
            volume = int(raw_volume)
        except (TypeError, ValueError) as exc:
            raise FinalizationError("実巻番号が不正です") from exc
        if not valid_volume(volume) or isinstance(raw_volume, bool) or str(volume) in normalized:
            raise FinalizationError("実巻番号が不正です")
        normalized[str(volume)] = _require_mapping_entry(entry, volume)
    path = _state_path(root, inventory.work.work_key)
    with CatalogJobLock(path):
        path, state = _state_for_write(root, inventory, expected_token)
        ids = [entry.get("product_id") for entry in normalized.values() if entry.get("status") == "confirmed"]
        if len(set(ids)) != len(ids):
            raise FinalizationError("同じBookWalker商品を複数巻に紐付けできません")
        state = {**state, "mappings": normalized,
                 "updated_at": datetime.now(UTC).isoformat()}
        write_json(path, state)
    return digest(state)


def confirm_bookwalker_mapping(
    *,
    volume: int,
    product_id: str,
    url: str,
    title: str,
    confirmation_note: str,
    series_url: str | None = None,
) -> dict[str, Any]:
    """Create a manually confirmed public-product mapping.

    Product title and series position are recorded as evidence.  This helper
    never infers a volume number from either field.
    """

    if type(volume) is not int or volume <= 0:
        raise FinalizationError("実巻番号が不正です")
    if not isinstance(product_id, str) or not product_id.strip():
        raise FinalizationError("BookWalkerの商品IDがありません")
    parsed = parse_bookwalker_product_url(url) if isinstance(url, str) else None
    if parsed is None or parsed.external_id != product_id.strip().lower() or parsed.url != url:
        raise FinalizationError("BookWalkerの正規商品URLが必要です")
    if not isinstance(title, str) or not title.strip():
        raise FinalizationError("公開商品のタイトルがありません")
    if not isinstance(confirmation_note, str) or not confirmation_note.strip():
        raise FinalizationError("明示確認理由が必要です")
    result: dict[str, Any] = {
        "status": "confirmed", "volume": volume, "product_id": parsed.external_id,
        "url": url, "title": title, "confirmation_note": confirmation_note.strip(),
        "source": "bookwalker_public_metadata",
    }
    if series_url is not None:
        if parse_bookwalker_series_url(series_url) is None:
            raise FinalizationError("BookWalkerのシリーズURLが不正です")
        result["series_url"] = series_url
    return result


def unresolved_mapping(*, volume: int, reason: str, status: str = "blocked") -> dict[str, Any]:
    """Represent incomplete metadata without guessing a product match."""

    if type(volume) is not int or volume <= 0 or status not in {"blocked", "unresolved"} \
            or not isinstance(reason, str) or not reason.strip():
        raise FinalizationError("保留中の紐付け状態または理由が不正です")
    return {"status": status, "volume": volume, "reason": reason.strip()}


def confirm_local_mapping(*, volume: int, source_label: str, confirmation_note: str) -> dict[str, Any]:
    """Record an authorized local association without claiming a BookWalker identity."""

    if type(volume) is not int or volume <= 0:
        raise FinalizationError("実巻番号が不正です")
    if not isinstance(source_label, str) or not source_label.strip():
        raise FinalizationError("ローカル素材の出所がありません")
    if not isinstance(confirmation_note, str) or not confirmation_note.strip():
        raise FinalizationError("ローカル素材の明示確認理由がありません")
    return {
        "status": "local_only", "volume": volume, "source": "authorized_local",
        "source_label": source_label.strip(), "confirmation_note": confirmation_note.strip(),
    }


def _iter_material_files(source_dir: Path) -> list[Path]:
    source_dir = checked_path(source_dir)
    if not source_dir.is_dir():
        raise FinalizationError("巻頭素材の入力先がフォルダではありません")
    entries = sorted(source_dir.iterdir(), key=lambda value: value.name.casefold())
    files: list[Path] = []
    seen: set[str] = set()
    for entry in entries:
        if entry.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        path = checked_path(entry)
        if not path.is_relative_to(source_dir) or path.parent != source_dir:
            raise FinalizationError("巻頭素材は入力フォルダ直下に置いてください")
        key = str(path).casefold()
        if key in seen:
            raise FinalizationError("同じ巻頭素材を複数回参照しています")
        seen.add(key)
        files.append(path)
    return files


def _validate_image(path: Path) -> tuple[int, int]:
    size = file_state(path)[0]
    if size <= 0 or size > MAX_IMAGE_BYTES:
        raise FinalizationError(f"巻頭素材のサイズが上限を超えています: {path.name}")
    with path.open("rb") as stream, decode_page(stream, path.suffix) as image:
        return image.size


def decode_page(source, suffix: str) -> Image.Image:
    """Decode one bounded, single-frame page using the declared image format."""

    try:
        image_format = _FORMATS[suffix.lower()]
        with Image.open(source, formats=[image_format]) as image:
            width, height = image.size
            if (width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS
                    or getattr(image, "n_frames", 1) != 1):
                raise FinalizationError("単ページ画像のサイズまたはフレーム数が範囲外です")
            return image.copy()
    except (KeyError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise FinalizationError("宣言された形式で単ページ画像を読み込めません") from exc


def decode_material_page(path: Path) -> Image.Image:
    """Decode one immutable material page for Stage 02 review.

    The returned image is detached from the file.  Callers must not write it
    back to the generation directory.
    """

    path = checked_path(path)
    if not 0 < file_state(path)[0] <= MAX_IMAGE_BYTES:
        raise FinalizationError(f"巻頭素材のサイズが上限を超えています: {path.name}")
    with path.open("rb") as stream:
        return decode_page(stream, path.suffix)


def _copy_hash(source: Path, target: Path, check=None) -> tuple[str, int]:
    before = file_state(source)
    value = hashlib.sha256()
    size = 0
    try:
        with source.open("rb") as input_stream, target.open("xb") as output_stream:
            while chunk := input_stream.read(1024 * 1024):
                if check is not None:
                    check()
                value.update(chunk)
                output_stream.write(chunk)
                size += len(chunk)
    except OSError as exc:
        raise FinalizationError(f"巻頭素材をコピーできません: {source.name}") from exc
    if file_state(source) != before:
        raise FinalizationError(f"巻頭素材が準備中に変更されました: {source.name}")
    return value.hexdigest(), size


def _hash_file(source: Path, check=None) -> str:
    before = file_state(source)
    value = hashlib.sha256()
    try:
        with source.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                if check is not None:
                    check()
                value.update(chunk)
    except OSError as exc:
        raise FinalizationError(f"巻頭素材を読み込めません: {source.name}") from exc
    if file_state(source) != before:
        raise FinalizationError(f"巻頭素材が読み込み中に変更されました: {source.name}")
    return value.hexdigest()


def _manifest_path(root: Path, work_key: str, volume: int, generation: str) -> Path:
    if not isinstance(generation, str) or re.fullmatch(r"[0-9a-f]{32}", generation) is None:
        raise FinalizationError("巻頭素材のgenerationが不正です")
    return checked_path(
        _volume_root(root, work_key, volume) / "generations" / generation / "manifest.json"
    )


def load_material(
    root: Path, work_key: str, volume: int, *, allow_stale: bool = False,
    expected_volume_start_source_id: int | None = None,
) -> dict[str, Any] | None:
    """Read the current immutable generation, validating current mapping ownership."""

    state_path = _state_path(root, work_key)
    state = read_json(state_path)
    if state is None:
        return None
    materials = state.get("materials", {})
    material = materials.get(str(volume)) if isinstance(materials, dict) else None
    generation = material.get("generation") if isinstance(material, dict) else None
    if generation is None:
        return None
    if not isinstance(generation, str) or not generation or Path(generation).name != generation:
        raise FinalizationError("巻頭素材のgeneration pointerが不正です")
    manifest = read_json(_manifest_path(root, work_key, volume, generation))
    if manifest is None or manifest.get("kind") != "frontmatter_material":
        raise FinalizationError("巻頭素材manifestが見つかりません")
    if (manifest.get("work") != state.get("work") or manifest.get("work_key") != work_key
            or manifest.get("volume") != volume or manifest.get("volume_mode") != "merge"):
        raise FinalizationError("巻頭素材manifestの所有が一致しません")
    if manifest.get("generation") != generation:
        raise FinalizationError("巻頭素材generationが一致しません")
    changed_start = (expected_volume_start_source_id is not None
                     and manifest.get("volume_start_source_id") != expected_volume_start_source_id)
    mappings = state.get("mappings", {})
    mapping = mappings.get(str(volume), {"status": "unresolved"}) \
        if isinstance(mappings, dict) else {"status": "unresolved"}
    if changed_start or manifest.get("mapping_digest") != digest(mapping):
        # Keep the immutable bytes inspectable for re-approval.  Consumers
        # must refuse to apply a stale generation until the mapping digest is
        # confirmed again.
        manifest = {**manifest, "stale": True,
                    "stale_reason": "start_changed" if changed_start else "mapping_changed"}
        if not allow_stale:
            raise FinalizationError("巻頭素材と現在の巻紐付けが一致しません")
    return manifest


def material_page_path(root: Path, work_key: str, volume: int, index: int) -> Path:
    """Return one current, non-stale page after manifest/hash checks."""

    paths = material_page_paths(root, work_key, volume)
    if type(index) is not int or not 1 <= index <= len(paths):
        raise FinalizationError("巻頭素材ページ番号が不正です")
    return paths[index - 1]


def material_page_paths(root: Path, work_key: str, volume: int, check=None) -> tuple[Path, ...]:
    """Validate one current generation once and return all safe page paths."""

    manifest = load_material(root, work_key, volume)
    if manifest is None:
        raise FinalizationError("巻頭素材が準備されていません")
    pages = manifest.get("pages")
    if (not isinstance(pages, list) or not 1 <= len(pages) <= MAX_MATERIAL_PAGES
            or manifest.get("available_count") != len(pages)
            or any(not isinstance(page, dict) for page in pages)
            or manifest.get("prefix_sha256") != digest([page.get("sha256") for page in pages])):
        raise FinalizationError("巻頭素材のページ一覧が不正です")
    generation_root = checked_path(
        _volume_root(root, work_key, volume) / "generations" / manifest["generation"]
    )
    paths: list[Path] = []
    for expected, page in enumerate(pages, 1):
        if check is not None:
            check()
        name = page.get("name")
        suffix = Path(name).suffix if isinstance(name, str) else ""
        if (page.get("index") != expected or suffix not in IMAGE_SUFFIXES
                or name != f"page-{expected:04d}{suffix}" or page.get("format") != suffix[1:]):
            raise FinalizationError("巻頭素材ページ名が不正です")
        path = checked_path(generation_root / name)
        if not path.is_file() or not 0 < file_state(path)[0] == page.get("size") <= MAX_IMAGE_BYTES \
                or _hash_file(path, check) != page.get("sha256"):
            raise FinalizationError("巻頭素材ページのSHA-256が一致しません")
        paths.append(path)
    return tuple(paths)


def prepare_local_material(
    root: Path,
    inventory: InputInventory,
    volume: int,
    source_dir: Path,
    *,
    authorization_basis: str,
    requested_count: int = DEFAULT_MATERIAL_PAGES,
    expected_token: str | None = None,
    ordered_files: Iterable[Path] | None = None,
    reapprove: bool = False,
    check=None,
    volume_mode: str = "merge",
    volume_start_source_id: int | None = None,
    source_provenance: dict[str, Any] | None = None,
    completion_reason: str | None = None,
) -> dict[str, Any]:
    """Validate and atomically publish an authorized local material generation.

    ``ordered_files`` is optional for compatibility with a directory import.
    When provided, the caller owns and explicitly supplies the page order.
    """

    if not isinstance(authorization_basis, str) or not authorization_basis.strip():
        raise FinalizationError("保存・再利用の許諾根拠を明示してください")
    if type(requested_count) is not int or not 1 <= requested_count <= MAX_MATERIAL_PAGES:
        raise FinalizationError(f"要求枚数は1〜{MAX_MATERIAL_PAGES}枚で指定してください")
    if source_provenance is not None:
        parsed = parse_bookwalker_product_url(source_provenance.get("url", ""))
        if (source_provenance.get("kind") != "bookwalker_trial" or parsed is None
                or parsed.url != source_provenance.get("url")
                or parsed.external_id != source_provenance.get("product_id")
                or completion_reason not in {"limit_reached", "source_exhausted"}):
            raise FinalizationError("BOOK☆WALKER素材の出所または終了理由が不正です")
    elif completion_reason is not None:
        raise FinalizationError("終了理由には素材の出所が必要です")
    if volume_mode != "merge":
        raise FinalizationError("既存巻ZIPのコピー対象には巻頭素材を追加できません")
    if volume_start_source_id is not None \
            and (type(volume_start_source_id) is not int or volume_start_source_id <= 0):
        raise FinalizationError("巻開始入力のSource IDが不正です")
    source_dir = checked_path(source_dir)
    management_root = checked_path(root)
    if source_dir == management_root or management_root in source_dir.parents \
            or source_dir in management_root.parents:
        raise FinalizationError("巻頭素材の入力先を管理領域の外に指定してください")
    files = list(ordered_files) if ordered_files is not None else _iter_material_files(source_dir)
    if not files:
        raise FinalizationError("有効な画像素材がありません")
    normalized: list[Path] = []
    seen: set[str] = set()
    for raw_path in files:
        path = checked_path(Path(raw_path))
        if not path.is_relative_to(source_dir) or not path.is_file():
            raise FinalizationError("明示された巻頭素材が入力フォルダ外にあります")
        if path.suffix.lower() not in IMAGE_SUFFIXES:
            raise FinalizationError(f"巻頭素材の形式が許可されていません: {path.name}")
        key = str(path).casefold()
        if key in seen:
            raise FinalizationError("同じ巻頭素材を複数回参照しています")
        seen.add(key)
        normalized.append(path)
    selected = normalized[:requested_count]
    if completion_reason == "limit_reached" and len(selected) != requested_count:
        raise FinalizationError("指定枚数に達していない素材を上限到達として保存できません")
    for path in selected:
        if check is not None:
            check()
        _validate_image(path)

    previous = load_material(root, inventory.work.work_key, volume, allow_stale=True)
    source_hashes = [_hash_file(path, check) for path in selected]
    if previous is not None:
        old_hashes = [page.get("sha256") for page in previous.get("pages", [])]
        new_hashes = source_hashes
        if (
            not previous.get("stale")
            and previous.get("volume_start_source_id") == volume_start_source_id
            and previous.get("requested_count") == requested_count
            and old_hashes == new_hashes
            and previous.get("authorization_basis") == authorization_basis.strip()
            and (source_provenance is None or previous.get("source") == source_provenance)
        ):
            with frontmatter_lock(root, inventory.work.work_key):
                _state_for_write(root, inventory, expected_token)
                material_page_paths(root, inventory.work.work_key, volume, check)
                return {**previous, "skipped": True}
        prefix_length = min(len(old_hashes), len(new_hashes))
        if (
            previous.get("volume_start_source_id") != volume_start_source_id
            or old_hashes[:prefix_length] != new_hashes[:prefix_length]
        ) and not reapprove:
            raise FinalizationError(
                "既存素材の巻開始入力または先頭画像が変わりました。"
                "reapprove=Trueで明示的に再準備してください"
            )

    work_key = inventory.work.work_key
    volume_root = _volume_root(root, work_key, volume)
    generations = checked_path(volume_root / "generations")
    generations.mkdir(parents=True, exist_ok=True)
    generation = uuid.uuid4().hex
    temporary = Path(mkdtemp(prefix=".t-", dir=generations))
    published = checked_path(generations / generation)
    try:
        pages: list[dict[str, Any]] = []
        for index, source in enumerate(selected, 1):
            target = temporary / f"page-{index:04d}{source.suffix.lower()}"
            sha256, size = _copy_hash(source, target, check)
            _validate_image(target)
            if sha256 != source_hashes[index - 1] or file_state(target)[0] != size \
                    or _hash_file(target, check) != source_hashes[index - 1]:
                raise FinalizationError(f"巻頭素材のコピー検証に失敗しました: {source.name}")
            pages.append({
                "index": index, "name": target.name, "source_name": source.name,
                "format": source.suffix.lower().lstrip("."), "sha256": sha256,
                "size": size,
            })
        status = "limit_reached" if len(normalized) > requested_count else "source_exhausted"
        manifest: dict[str, Any] = {
            "schema_version": 1, "kind": "frontmatter_material", "work_key": work_key,
            "work": input_identity(inventory), "volume": volume, "volume_mode": volume_mode,
            "volume_start_source_id": volume_start_source_id,
            "generation": generation,
            "source": source_provenance or {"kind": "authorized_local", "directory_name": source_dir.name},
            "authorization_basis": authorization_basis.strip(),
            "requested_count": requested_count, "available_count": len(selected),
            "status": completion_reason or status, "observed_at": datetime.now(UTC).isoformat(),
            "prefix_sha256": digest([page["sha256"] for page in pages]),
            "mapping_digest": None,
            "pages": pages,
        }
        with frontmatter_lock(root, work_key):
            state_path, state = _state_for_write(root, inventory, expected_token)
            mapping = state["mappings"].get(str(volume), {"status": "unresolved"})
            manifest["mapping_digest"] = digest(mapping)
            write_json(temporary / "manifest.json", manifest)
            if check is not None:
                check()
            os.rename(temporary, published)
            materials = {**state["materials"], str(volume): {"generation": generation}}
            write_json(state_path, {**state, "materials": materials})
    finally:
        if temporary.exists():
            shutil.rmtree(checked_path(temporary), ignore_errors=True)
    return manifest


def material_status(root: Path, work_key: str, volume: int) -> dict[str, Any]:
    manifest = load_material(root, work_key, volume, allow_stale=True)
    if manifest is None:
        return {"status": "not_prepared", "volume": volume}
    return {
        "status": manifest["status"], "volume": volume,
        "generation": manifest["generation"], "pages": manifest["available_count"],
        "requested_count": manifest["requested_count"],
        "stale": bool(manifest.get("stale")),
        "reason": manifest.get("stale_reason"),
    }


def cleanup_material(
    root: Path,
    inventory: InputInventory,
    volume: int,
    generation: str,
    *,
    expected_token: str | None = None,
    invalidate_current: bool = False,
) -> str:
    """Explicitly remove one owned generation after rechecking the Work lock."""

    manifest_path = _manifest_path(root, inventory.work.work_key, volume, generation)
    generation_path = manifest_path.parent
    state_path = _state_path(root, inventory.work.work_key)
    with CatalogJobLock(state_path):
        _, state = _state_for_write(root, inventory, expected_token)
        manifest = read_json(manifest_path)
        if (manifest is None or manifest.get("kind") != "frontmatter_material"
                or manifest.get("work") != state["work"] or manifest.get("volume") != volume
                or manifest.get("generation") != generation):
            raise FinalizationError("削除対象の巻頭素材所有を確認できません")
        allowed = {"manifest.json"}
        for index, page in enumerate(manifest["pages"], 1):
            name = page["name"]
            if name not in {f"page-{index:04d}{suffix}" for suffix in IMAGE_SUFFIXES}:
                raise FinalizationError("削除対象の巻頭素材ページ名が不正です")
            allowed.add(name)
        entries = list(generation_path.iterdir())
        if any(entry.name not in allowed for entry in entries):
            raise FinalizationError("巻頭素材フォルダに未確認のファイルがあります")
        for entry in entries:
            file_state(checked_path(entry))
        materials = state.get("materials", {})
        record = materials.get(str(volume), {}) if isinstance(materials, dict) else {}
        current = record.get("generation") if isinstance(record, dict) else None
        if current == generation:
            if not invalidate_current:
                raise FinalizationError(
                    "現在参照中の素材は明示的に無効化してから削除してください"
                )
            materials = dict(state.get("materials", {}))
            materials[str(volume)] = {"generation": None, "status": "invalidated", "pages": 0}
            state = {**state, "materials": materials, "updated_at": datetime.now(UTC).isoformat()}
            write_json(state_path, state)
        for entry in entries:
            if entry != manifest_path:
                entry.unlink()
        manifest_path.unlink()
        generation_path.rmdir()
    return _state_token(state) or ""



def update_mapping(root, plan, volume, entry, token):
    update_mappings(root, plan, {volume: entry}, token)


def update_mappings(root, plan, entries, token):
    """Apply a reviewed set together so product swaps never publish duplicates."""
    starts = merge_volume_starts(plan)
    if not entries or any(type(volume) is not int or volume not in starts for volume in entries):
        raise FinalizationError("保存済みの話統合巻を指定してください")
    state, actual, _ = load_frontmatter_state(root, plan.inventory)
    if token != actual:
        raise FinalizationError("巻頭設定が変わりました。再読込してください")
    mappings = dict(state["mappings"]) if state else {}
    for volume, entry in entries.items():
        if entry is None:
            mappings.pop(str(volume), None)
        else:
            mappings[str(volume)] = {**entry, "binding": _volume_binding(plan, starts[volume])}
    save_frontmatter_mapping(root, plan.inventory, mappings, token)


def _volume_binding(plan: VolumePlan, source_id: int) -> dict:
    row = next(row for row in plan.inventory.rows if row.source.id == source_id)
    work = plan.inventory.work
    return {"title": work.title, "author": work.author, "source_id": source_id,
            "source_created_at": row.source.created_at, "external_id": row.source.external_id,
            "site": row.source.site, "item_id": row.item.id, "item_created_at": row.item.created_at}


def current_mapping(plan: VolumePlan, state: dict | None, volume: int, source_id: int) -> dict | None:
    entry = (state or {}).get("mappings", {}).get(str(volume))
    if entry is not None and entry.get("binding") == _volume_binding(plan, source_id):
        return entry
    return None


def prepare_volume(root, plan, volume, directory, *, authorization, files, count, replace, check=None):
    starts = merge_volume_starts(plan)
    if volume not in starts:
        raise FinalizationError("保存済みの話統合巻を指定してください")
    state, token, _ = load_frontmatter_state(root, plan.inventory)
    mapping = current_mapping(plan, state, volume, starts[volume])
    if mapping is None or mapping.get("status") not in {"confirmed", "local_only"}:
        raise FinalizationError("素材準備の前に現在の巻との対応を確認してください")
    return prepare_local_material(
        root, plan.inventory, volume, directory, authorization_basis=authorization,
        requested_count=count, expected_token=token, ordered_files=files, reapprove=replace,
        volume_start_source_id=starts[volume], check=check,
    )
