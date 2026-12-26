"""Store per-Work decisions independently of the Catalog and finalized archives."""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile

from screenshot_crawler.catalog.job_lock import CatalogJobLock

from .inventory import FinalizationError, InputInventory, checked_path, digest, file_state
from .planner import Boundary, Classification, MappingDraft, OutputNaming, Supplement, valid_volume
from .reference_sources import SITE_LABELS


def work_file(root: Path, directory: str, work_key: str) -> Path:
    return checked_path(root / directory / f"{digest(work_key)}.json")


def read_json(path: Path) -> dict | None:
    try:
        file_state(checked_path(path))
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise FinalizationError(f"管理JSONを読み込めません: {path}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise FinalizationError(f"管理JSONの形式に対応していません: {path}")
    return payload


def write_json(path: Path, data: dict) -> None:
    path = checked_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False,
        ) as stream:
            temp = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def input_identity(inventory: InputInventory) -> dict:
    work = inventory.work
    return {"work_key": work.work_key, "work_id": work.id, "created_at": work.created_at}


def load_draft(
    root: Path, inventory: InputInventory,
) -> tuple[MappingDraft, str, str | None]:
    path = work_file(root, "volume_mapping", inventory.work.work_key)
    data = read_json(path)
    if data is None:
        return MappingDraft(), "", None
    token = digest(data)
    if (data.get("work") != input_identity(inventory)
            or data.get("layout_revision") != inventory.layout_revision):
        return MappingDraft(), "取得範囲か順序が変わりました。境界を設定し直してください。", token
    try:
        draft = parse_draft(data["draft"])
    except (ValueError, KeyError, TypeError) as exc:
        raise FinalizationError(f"境界設定を読めません: {path}") from exc
    if data.get("revision") != inventory.revision:
        return draft, "入力ZIPが変わりました。境界とプレビューを再確認してください。", token
    return draft, "", token


def parse_draft(raw: dict) -> MappingDraft:
    draft = MappingDraft(
        tuple(Boundary(**record) for record in raw["boundaries"]),
        tuple(Classification(**record) for record in raw["classifications"]),
        tuple(raw["excluded"]),
        raw["last_episode"],
        raw.get("last_episode_is_auto", False),
        tuple(raw.get("unresolved_volumes", ())),
        raw.get("reference_evidence"),
        tuple(raw.get("separate_sources", ())),
        OutputNaming(**raw["output_naming"]) if raw.get("output_naming") is not None else None,
        tuple(Supplement(record["label"], tuple(record["source_ids"]))
              for record in raw.get("supplements", ())),
    )
    ids = [entry.source_id for entry in (*draft.boundaries, *draft.classifications)]
    ids.extend(draft.excluded)
    ids.extend(draft.separate_sources)
    ids.extend(source_id for entry in draft.supplements for source_id in entry.source_ids)
    if draft.last_episode is not None:
        ids.append(draft.last_episode)
    if any(type(value) is not int or value <= 0 for value in ids):
        raise ValueError("invalid Source ID")
    if any(not isinstance(entry.label, str) or not entry.label.strip() or not entry.source_ids
           or len(set(entry.source_ids)) != len(entry.source_ids) for entry in draft.supplements):
        raise ValueError("invalid supplement")
    if any(not valid_volume(entry.volume) or entry.basis != "manual" and entry.basis not in SITE_LABELS
           for entry in draft.boundaries):
        raise ValueError("invalid boundary")
    if (type(draft.last_episode_is_auto) is not bool
            or any(not valid_volume(number) for number in draft.unresolved_volumes)
            or draft.reference_evidence is not None and not isinstance(draft.reference_evidence, str)):
        raise ValueError("invalid matching evidence")
    if any(
        not (entry.kind == "episode" and entry.volume is None
             or entry.kind == "volume" and valid_volume(entry.volume))
        for entry in draft.classifications
    ):
        raise ValueError("invalid classification")
    naming = draft.output_naming
    if naming is not None and (
        not all(isinstance(value, str) and value.strip() for value in
                (naming.title, naming.author, naming.source_url, naming.source_digest))
        or not valid_volume(naming.volume_count) or type(naming.completed) is not bool
    ):
        raise ValueError("invalid output naming")
    return draft


def save_draft(
    root: Path, inventory: InputInventory, draft: MappingDraft, expected_token: str | None,
) -> str:
    path = work_file(root, "volume_mapping", inventory.work.work_key)
    with CatalogJobLock(path):
        previous = read_json(path)
        if expected_token != (digest(previous) if previous is not None else None):
            raise FinalizationError("別の画面で境界設定が変わりました。再読込してください")
        data = {
            **({"reference": previous["reference"]}
               if previous and previous.get("work") == input_identity(inventory)
               and "reference" in previous else {}),
            "schema_version": 1,
            "work": input_identity(inventory),
            "layout_revision": inventory.layout_revision,
            "revision": inventory.revision,
            "draft": asdict(draft),
        }
        write_json(path, data)
    return digest(data)


def load_reference(root: Path, inventory: InputInventory) -> dict | None:
    path = work_file(root, "volume_mapping", inventory.work.work_key)
    data = read_json(path)
    if data is not None and data.get("work") == input_identity(inventory):
        reference = data.get("reference")
        return reference if isinstance(reference, dict) else None
    return None


def save_reference(
    root: Path, inventory: InputInventory, reference: dict, expected_token: str | None,
) -> str:
    path = work_file(root, "volume_mapping", inventory.work.work_key)
    with CatalogJobLock(path):
        previous = read_json(path)
        if expected_token != (digest(previous) if previous is not None else None):
            raise FinalizationError("別の画面で巻設定が変わりました。再読込してください")
        if previous is None or previous.get("work") != input_identity(inventory):
            previous = {
                "schema_version": 1, "work": input_identity(inventory),
                "layout_revision": inventory.layout_revision, "revision": inventory.revision,
                "draft": asdict(MappingDraft()),
            }
        data = {**previous, "reference": reference}
        write_json(path, data)
    return digest(data)
