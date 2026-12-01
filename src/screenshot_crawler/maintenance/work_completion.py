"""Work-scoped state shared by the finalization tools."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.maintenance.archive_renumber import (
    ArchiveRenumberPlan,
    ArchiveRenumberResult,
    apply_archive_renumber_plan,
    build_archive_renumber_plan,
)
from screenshot_crawler.maintenance.volume_builder.export import export_pending
from screenshot_crawler.maintenance.volume_builder.inventory import (
    FinalizationCancelled,
    FinalizationError,
    FinalizationStale,
    InputArchive,
    InputInventory,
    checked_path,
    file_state,
    path_key,
    read_inventory,
)
from screenshot_crawler.maintenance.volume_builder.packaging import archive_hash
from screenshot_crawler.maintenance.volume_builder.storage import (
    input_identity,
    read_json,
    work_file,
    write_json,
)
from screenshot_crawler.maintenance.work_deletion_gate import catalog_work_lock
from screenshot_crawler.watchlist.models import WatchlistSnapshot
from screenshot_crawler.watchlist.service import WatchlistService


def omission_identity(row: InputArchive) -> dict:
    return {
        "item_id": row.item.id,
        "item_status": row.item.status,
        "source_id": row.source.id,
        "input_status": row.status,
        "run_id": row.run.id if row.run else None,
        "artifact_id": row.artifact.id if row.artifact else None,
        "sha256": row.artifact.sha256.lower() if row.status == "ready" and row.artifact else None,
    }


@dataclass(frozen=True, slots=True)
class WorkCompletion:
    work_key: str
    catalog: Path
    watchlist: Path
    library: Path
    management: Path
    status: Path

    def inventory(self, *, check=None) -> InputInventory:
        return read_inventory(self.catalog, self.watchlist, self.library, self.work_key, check=check)

    @contextmanager
    def active_operation(self) -> Iterator[WatchlistSnapshot]:
        service = WatchlistService(self.watchlist)
        with catalog_work_lock(self.catalog), service.edit_lock():
            document = service.read_document(require_file=True)
            if document.is_archived(self.work_key):
                raise FinalizationError(f"Archived Work: {self.work_key}")
            if export_pending(self.management, self.work_key):
                raise FinalizationError("巻の公開が復旧待ちです。先に公開を復旧してください")
            yield document

    def renumber_preview(self, *, check=None) -> ArchiveRenumberPlan:
        plan = build_archive_renumber_plan(
            CatalogService(self.catalog), work_key=self.work_key, status_dir=self.status,
            watchlist=WatchlistService(self.watchlist), check=check,
        )
        return replace(plan, strict_blockers=(
            *plan.strict_blockers, *self._renumber_ownership_errors(plan, check=check),
        ))

    def _renumber_ownership_errors(self, plan: ArchiveRenumberPlan, *, check=None) -> tuple[str, ...]:
        if not plan.executable_entries:
            return ()
        paths: dict[str, list[int]] = {}
        for artifact in plan.catalog.read_all_archive_references():
            if artifact.storage_backend == "filesystem" and artifact.locator:
                paths.setdefault(path_key(Path(artifact.locator)), []).append(artifact.id)
        library = checked_path(self.library)
        errors = []
        check = check or (lambda: None)
        for entry in plan.executable_entries:
            check()
            try:
                if entry.artifact is None or entry.old_path is None or entry.new_path is None:
                    raise FinalizationError("CatalogのZIP参照が不明です")
                old_path = checked_path(entry.old_path)
                new_path = checked_path(entry.new_path)
                if not old_path.is_relative_to(library) or not new_path.is_relative_to(library):
                    raise FinalizationError("入力ライブラリの外です")
                if paths.get(path_key(old_path)) != [entry.artifact.id]:
                    raise FinalizationError("他のArtifactも同じZIPを参照しています")
                if (
                    file_state(old_path)[0] != entry.artifact.byte_size
                    or archive_hash(old_path, check) != entry.artifact.sha256.lower()
                ):
                    raise FinalizationError("ZIPの実測値がCatalogと一致しません")
                if entry.status_path is not None:
                    file_state(checked_path(entry.status_path))
            except FinalizationCancelled:
                raise
            except (OSError, ValueError) as exc:
                errors.append(f"Source {entry.source.id}: {exc}")
        return tuple(errors)

    def renumber(self, plan: ArchiveRenumberPlan) -> ArchiveRenumberResult:
        with self.active_operation():
            if (
                plan.work_key != self.work_key or plan.catalog.path.resolve() != self.catalog.resolve()
                or plan.watchlist_path is None or plan.watchlist_path.resolve() != self.watchlist.resolve()
                or plan.status_dir.resolve() != self.status.resolve()
            ):
                raise FinalizationStale("採番対象が変わりました")
            if errors := self._renumber_ownership_errors(plan):
                raise FinalizationStale("\n".join(errors))
            return apply_archive_renumber_plan(plan)

    def omissions(self, inventory: InputInventory) -> dict[int, str]:
        data = read_json(work_file(self.management, "finalization_omissions", self.work_key))
        if data is None:
            return {}
        if data.get("work") != input_identity(inventory) or data.get("catalog") != str(self.catalog.resolve()):
            raise FinalizationError("未収録了承の記録が現在の作品に対応していません")
        if data.get("layout_revision") != inventory.layout_revision:
            return {}
        entries = data.get("entries")
        if not isinstance(entries, dict):
            raise FinalizationError("未収録了承の記録を確認できません")
        result = {}
        for row in inventory.rows:
            evidence = entries.get(str(row.source.id))
            if (
                isinstance(evidence, dict) and evidence.get("input") == omission_identity(row)
                and isinstance(evidence.get("reason"), str) and evidence["reason"].strip()
            ):
                result[row.source.id] = evidence["reason"]
        return result

    def save_omissions(
        self, preview: InputInventory, source_ids: set[int], reason: str | None,
    ) -> dict[int, str]:
        if not source_ids or (reason is not None and not reason.strip()):
            raise FinalizationError("未収録の対象と理由を指定してください")
        with self.active_operation():
            inventory = self.inventory()
            if inventory.revision != preview.revision or inventory.blockers:
                raise FinalizationStale("取得範囲または入力が変わりました。再確認してください")
            rows = {row.source.id: row for row in inventory.rows if row.status in {"ready", "unavailable"}}
            if not source_ids <= rows.keys():
                raise FinalizationError("選択した入力の所属と状態を確認してください")
            reasons = self.omissions(inventory)
            for source_id in source_ids:
                if reason is None:
                    reasons.pop(source_id, None)
                else:
                    reasons[source_id] = reason.strip()
            write_json(work_file(self.management, "finalization_omissions", self.work_key), {
                "schema_version": 1,
                "work": input_identity(inventory),
                "catalog": str(self.catalog.resolve()),
                "layout_revision": inventory.layout_revision,
                "entries": {
                    str(source_id): {"input": omission_identity(rows[source_id]), "reason": value}
                    for source_id, value in reasons.items() if source_id in rows
                },
            })
            return reasons
