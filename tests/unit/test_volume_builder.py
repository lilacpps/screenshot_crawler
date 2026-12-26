import hashlib
import io
import json
from dataclasses import replace
from pathlib import Path
from zipfile import ZipFile

import pytest
import yaml

from screenshot_crawler.batch.naming import catalog_archive_stem
from screenshot_crawler.catalog import (
    ArtifactInput,
    CatalogService,
    CatalogValidationError,
    ItemInput,
    SourceInput,
    SourceTargetInput,
    WorkInput,
)
from screenshot_crawler.maintenance.finalization_cleanup import (
    apply_cleanup,
    cleanup_history,
    cleanup_recovery_needed,
    preview_cleanup,
    recover_cleanup,
)
from screenshot_crawler.maintenance.png_webp import (
    _encode_png,
    apply_webp,
    converted_items,
    preview_webp,
)
from screenshot_crawler.maintenance.recrawl import PrepareRecrawlError, scan_catalog
from screenshot_crawler.maintenance.recrawl_apply import (
    RecrawlPaths,
    apply_archive_adoption,
    decisions,
    preview_archive_adoption,
    recover_recrawl,
    recovery_needed,
    save_decisions,
)
from screenshot_crawler.maintenance.volume_builder import export
from screenshot_crawler.maintenance.volume_builder.inventory import (
    FinalizationStale,
    digest,
    read_inventory,
)
from screenshot_crawler.maintenance.volume_builder.matching import (
    chapter,
    match_reference,
    reference_from_data,
)
from screenshot_crawler.maintenance.volume_builder.planner import Boundary, MappingDraft, build_plan
from screenshot_crawler.maintenance.volume_builder.storage import load_draft, save_draft
from screenshot_crawler.maintenance.work_completion import WorkCompletion
from screenshot_crawler.maintenance.work_finalize import (
    active_receipt,
    apply_finalization,
    finalization_recovery_needed,
    preview_finalization,
    recover_finalization,
)
from screenshot_crawler.site_adapters.piccoma.volume_mapping import (
    ReferenceBook,
    ReferenceEpisode,
    make_reference,
)
from screenshot_crawler.volume_reference import native_reference
from screenshot_crawler.watchlist.service import WatchlistService


@pytest.fixture
def library(tmp_path):
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    watchlist = tmp_path / "watchlist.yaml"
    root = tmp_path / "output" / "Books"
    work = catalog.create_work(WorkInput("chosen", "Same Title", "Writer", "漫画"))

    def configure(*keys):
        targets = [
            dict(key=key, work_key=work.work_key, site=site, url=f"https://test.invalid/{key}",
                 label=key, **({"archive_order": order} if order else {}))
            for key, site, order in keys
        ]
        watchlist.write_text(yaml.safe_dump({"targets": targets}), encoding="utf-8")

    def add(position, *, key="chapters", site="mangaone", kind="episode", label=None,
            status="completed", owner=work, ordinal=None, explicit_path=None,
            members=(("page-0001.png", b"synthetic page"),), corrupt=False):
        label = label or f"第{position}話"
        item = catalog.create_item(ItemInput(label, kind, order_label=label, status=status),
                                   work_id=owner.id)
        source = catalog.create_source(
            SourceInput(site, f"{owner.id}:{key}:{item.id}", discovery_key=key,
                        display_position=position), item_id=item.id,
        )
        if status != "completed":
            return item, source, None
        path = explicit_path or root / "漫画" / "Same Title" / (
            catalog_archive_stem(owner, item, source, archive_position=ordinal) + ".zip"
        )
        if explicit_path is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            with ZipFile(path, "w") as archive:
                for name, data in members:
                    archive.writestr(name, data)
            if corrupt:
                path.write_bytes(path.read_bytes().replace(b"synthetic", b"SYNTHETIC"))
        target = catalog.create_source_target(
            SourceTargetInput("web", f"https://test.invalid/{source.id}"), source_id=source.id,
        )
        run = catalog.create_crawl_run(
            item_id=item.id, source_id=source.id, target_id=target.id, access_strategy="direct",
        )
        catalog.mark_crawl_run_succeeded(run.id, page_count=len(members))
        data = path.read_bytes()
        catalog.create_artifact(
            ArtifactInput("archive", "zip", hashlib.sha256(data).hexdigest(), len(data),
                          "filesystem", path.as_posix(), "present"),
            item_id=item.id, crawl_run_id=run.id,
        )
        return item, source, path

    configure(("chapters", "mangaone", None))
    return catalog, watchlist, root, work, configure, add


def _webp_test_png(mode="RGBA", **options):
    from PIL import Image

    image = Image.new(mode, (96, 128))
    if mode == "P":
        image.putpalette([n for n in range(256) for _ in range(3)])
        options["transparency"] = 0
    elif mode == "RGBA":
        # Hidden RGB under zero alpha must survive as well.
        image.putpixel((1, 1), (123, 45, 67, 0))
    buffer = io.BytesIO()
    image.save(buffer, "PNG", compress_level=0, **options)
    return buffer.getvalue()


def _webp_paths(library):
    catalog, watchlist, root, _, _, _ = library
    return RecrawlPaths(catalog.path, watchlist, root, root.parent / "reimport-backup",
                        root.parent / "crawl-status", root.parent / "management")


@pytest.mark.parametrize("mode", ["RGB", "RGBA", "L", "LA", "P"])
def test_png_webp_requires_lossless_bitstream_and_exact_rgba(mode):
    from PIL import Image

    original = _webp_test_png(mode)
    converted, reason, proof = _encode_png(original)
    assert converted and converted[12:16] == b"VP8L" and len(converted) < len(original)
    assert reason == "RGBA完全一致" and proof["width"] == 96 and proof["height"] == 128
    with Image.open(io.BytesIO(original)) as source, Image.open(io.BytesIO(converted)) as target:
        assert source.convert("RGBA").tobytes() == target.convert("RGBA").tobytes()


def test_png_webp_keeps_color_metadata_and_rejects_false_codec_success(monkeypatch):
    from PIL import Image
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add(b"gAMA", (45455).to_bytes(4, "big"))
    assert _encode_png(_webp_test_png(pnginfo=info))[0] is None
    save = Image.Image.save
    original = _webp_test_png()

    def wrong_pixels(image, destination, format=None, **kwargs):
        image = Image.new("RGBA", image.size, "red")
        return save(image, destination, format, **kwargs)

    monkeypatch.setattr(Image.Image, "save", wrong_pixels)
    encoded, reason, _ = _encode_png(original)
    assert encoded is None and "画素不一致" in reason


@pytest.mark.parametrize("site", ["mangaone", "comicdays"])
def test_webp_adoption_keeps_history_and_can_export_and_finalize(library, site):
    from screenshot_crawler.maintenance.recrawl_apply import quality_approved
    from screenshot_crawler.maintenance.volume_builder.storage import read_json, work_file

    catalog, watchlist, root, work, configure, add = library
    configure(("chapters", site, None))
    png = _webp_test_png()
    unchanged_name = "page-0002.webp" if site == "mangaone" else "page-0002.jpg"
    item, source, path = add(1, site=site, members=(("page-0001.png", png),
                                                  (unchanged_name, b"unchanged-page-bytes")))
    before = path.read_bytes()
    before_watchlist = watchlist.read_bytes()
    paths = _webp_paths(library)
    report = scan_catalog(catalog, work_key=work.work_key)
    old_run = report.results[0].run
    old_item = catalog.get_item(item.id)
    preview = preview_webp(paths, work.work_key, report.results)
    assert path.read_bytes() == before and catalog.get_item(item.id) == old_item
    assert preview.results[0]["converted"] == 1
    assert apply_webp(paths, preview) == 1
    assert Path(preview.plans[0]["backup_locator"]).read_bytes() == before
    with ZipFile(path) as archive:
        assert archive.namelist() == ["page-0001.webp", unchanged_name]
        assert archive.read(unchanged_name) == b"unchanged-page-bytes"
    assert catalog.get_item(item.id) == old_item and catalog.get_crawl_run(old_run.id) == old_run
    assert watchlist.read_bytes() == before_watchlist
    after = scan_catalog(catalog, work_key=work.work_key)
    saved = decisions(paths, work.work_key, after)
    assert saved == {item.id: "accept"} and quality_approved(after.results[0], saved[item.id])
    # Comicdays still classifies by its capture formats, not by post-processing success.
    assert after.results[0].classification.value == (
        "PREFERRED_ONLY" if site == "mangaone" else "UNEXPECTED_FORMAT"
    )
    assert converted_items(paths, work.work_key, after.results) == {item.id}
    review = read_json(work_file(paths.management, "recrawl_review", work.work_key))
    proof, = review["webp_conversions"]
    assert proof["previous_artifact"]["sha256"] == hashlib.sha256(before).hexdigest()
    assert proof["pages"][0]["input_member"] == "page-0001.png"
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    draft = MappingDraft((Boundary(source.id, 1),), last_episode=source.id)
    save_draft(paths.management, inventory, draft, None)
    plan = build_plan(inventory, draft)
    generated = export.apply_export(plan, catalog=catalog.path, watchlist=watchlist, library=root,
                                    management=paths.management, root=root.parent / "final")
    assert generated.status == "generated"
    completion = WorkCompletion(work.work_key, catalog.path, watchlist, root,
                                paths.management, paths.status)
    finalization = preview_finalization(completion, paths)
    assert finalization.ready, finalization.blockers
    assert apply_finalization(completion, paths, finalization)


@pytest.mark.parametrize("stop", ["recorded", "original_moved", "converted_installed", "catalog_committed"])
def test_webp_restart_recovers_batch_files_catalog_and_decisions(library, stop):
    from screenshot_crawler.maintenance.work_deletion_gate import (
        WorkDeletionGateError,
        check_work_deletion_gate,
    )

    catalog, _, _, work, _, add = library
    paths = _webp_paths(library)
    originals = [add(n, members=(("page-0001.png", _webp_test_png()),))[2] for n in (1, 2)]
    before = [path.read_bytes() for path in originals]
    report = scan_catalog(catalog, work_key=work.work_key)
    save_decisions(paths, work.work_key, report.results, "hold")
    preview = preview_webp(paths, work.work_key, report.results)

    def interrupt(stage):
        if stage == stop:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        apply_webp(paths, preview, checkpoint=interrupt)
    assert recovery_needed(paths, work.work_key)
    assert "recrawl_recovery_required" in check_work_deletion_gate(catalog.path)
    with pytest.raises(WorkDeletionGateError):
        save_decisions(paths, work.work_key, report.results, "accept")
    committed = stop == "catalog_committed"
    assert recover_recrawl(paths, work.work_key) == ("committed" if committed else "rolled_back")
    fresh = scan_catalog(catalog, work_key=work.work_key)
    assert decisions(paths, work.work_key, fresh) == {
        row.item.id: "accept" if committed else "hold" for row in report.results
    }
    for path, original, row in zip(originals, before, fresh.results, strict=True):
        assert path.is_file() and catalog.get_item(row.item.id).status == "completed"
        assert row.artifact.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
        if not committed:
            assert path.read_bytes() == original
    assert not check_work_deletion_gate(catalog.path)
    assert not tuple(paths.library.rglob(".png-webp-*.zip"))


@pytest.mark.parametrize("fault", ["input", "scope", "stage_collision", "backup_collision", "cancel"])
def test_webp_rejects_changed_input_and_collisions_before_any_replacement(library, fault):
    from screenshot_crawler.maintenance.png_webp import _stage_path

    catalog, watchlist, _, work, configure, add = library
    _, _, path = add(1, members=(("page-0001.png", _webp_test_png()),))
    paths = _webp_paths(library)
    preview = preview_webp(paths, work.work_key, scan_catalog(catalog, work_key=work.work_key).results)
    if fault == "input":
        path.write_bytes(path.read_bytes() + b"outside edit")
    elif fault == "scope":
        configure(("chapters", "mangaone", 1))
    elif fault in {"stage_collision", "backup_collision"}:
        occupied = (_stage_path(preview.entries[0], preview.operation) if fault == "stage_collision"
                    else Path(preview.plans[0]["backup_locator"]))
        occupied.parent.mkdir(parents=True, exist_ok=True)
        occupied.write_bytes(b"protected")
    before = (path.read_bytes(), catalog.path.read_bytes(), watchlist.read_bytes())

    def check():
        if fault == "cancel":
            raise FinalizationStale("cancel")

    with pytest.raises((PrepareRecrawlError, FinalizationStale)):
        apply_webp(paths, preview, check=check)
    assert before == (path.read_bytes(), catalog.path.read_bytes(), watchlist.read_bytes())
    assert not paths.journal.exists()
    if fault.endswith("collision"):
        assert occupied.read_bytes() == b"protected"


def test_webp_unsupported_png_stays_byte_identical_but_is_explicitly_accepted(library):
    catalog, _, _, work, _, add = library
    png = _webp_test_png(icc_profile=b"synthetic-unsupported-profile")
    item, _, path = add(1, members=(("page-0001.png", png),))
    original = path.read_bytes()
    paths = _webp_paths(library)
    preview = preview_webp(paths, work.work_key, scan_catalog(catalog, work_key=work.work_key).results)
    assert preview.results[0]["converted"] == 0 and "PNGは保持" in preview.results[0]["pages"][0]["reason"]
    apply_webp(paths, preview)
    assert path.read_bytes() == original
    assert not Path(preview.plans[0]["backup_locator"]).exists()
    assert decisions(paths, work.work_key, scan_catalog(catalog, work_key=work.work_key)) == {item.id: "accept"}


@pytest.mark.parametrize("fault", ["codec", "corrupt_png", "second_move", "catalog", "review"])
def test_webp_failures_preserve_originals_or_finish_an_already_committed_adoption(library, monkeypatch, fault):
    from screenshot_crawler.maintenance import png_webp

    catalog, _, _, work, _, add = library
    paths = _webp_paths(library)
    originals = [add(n, members=(("page-0001.png", _webp_test_png()),))[2] for n in (1, 2)]
    before = [path.read_bytes() for path in originals]
    preview = preview_webp(paths, work.work_key, scan_catalog(catalog, work_key=work.work_key).results)
    if fault == "codec":
        monkeypatch.setattr(png_webp, "_encode_png", lambda _: (None, "encoder unavailable", {}))
    elif fault == "corrupt_png":
        # It must fail before preparing a preview, even when CRC/Catalog are valid.
        add(3, members=(("page-0001.png", b"not an image"),))
        with pytest.raises(OSError):
            preview_webp(paths, work.work_key, scan_catalog(catalog, work_key=work.work_key).results)
        assert before == [path.read_bytes() for path in originals]
        return
    elif fault == "catalog":
        def fail_catalog(*_, **__):
            raise OSError("simulated catalog failure")
        monkeypatch.setattr(CatalogService, "adopt_archive_fingerprints", fail_catalog)
    elif fault == "review":
        write = png_webp.write_json
        def fail_review(path, record):
            if path.parent.name == "recrawl_review":
                raise OSError("simulated review failure")
            return write(path, record)
        monkeypatch.setattr(png_webp, "write_json", fail_review)

    moves = 0
    def checkpoint(stage):
        nonlocal moves
        if stage == "converted_installed":
            moves += 1
            if fault == "second_move" and moves == 2:
                raise OSError("simulated file failure")

    with pytest.raises((PrepareRecrawlError, OSError)):
        apply_webp(paths, preview, checkpoint=checkpoint)
    if fault == "review":
        assert recovery_needed(paths, work.work_key)
        monkeypatch.undo()
        assert recover_recrawl(paths, work.work_key) == "committed"
        assert decisions(paths, work.work_key, scan_catalog(catalog, work_key=work.work_key)) == {
            row.item.id: "accept" for row in preview.entries
        }
    else:
        assert before == [path.read_bytes() for path in originals]
        assert not decisions(paths, work.work_key, scan_catalog(catalog, work_key=work.work_key))
    assert not paths.journal.exists()


def test_webp_recovery_refuses_modified_backup_and_retains_the_gate(library):
    catalog, _, _, work, _, add = library
    paths = _webp_paths(library)
    _, _, path = add(1, members=(("page-0001.png", _webp_test_png()),))
    preview = preview_webp(paths, work.work_key, scan_catalog(catalog, work_key=work.work_key).results)
    def interrupt(stage):
        if stage == "converted_installed":
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        apply_webp(paths, preview, checkpoint=interrupt)
    backup = Path(preview.plans[0]["backup_locator"])
    backup.write_bytes(b"outside edit")
    installed = path.read_bytes()
    with pytest.raises(PrepareRecrawlError, match="退避ZIP"):
        recover_recrawl(paths, work.work_key)
    assert path.read_bytes() == installed and backup.read_bytes() == b"outside edit"
    assert recovery_needed(paths, work.work_key)


@pytest.mark.parametrize("sidecar_kind", ["legacy", "structured", "foreign"])
def test_webp_keeps_owned_status_and_rejects_foreign_status(library, sidecar_kind):
    from datetime import datetime

    catalog, _, root, work, _, add = library
    paths = _webp_paths(library)
    item, source, path = add(1, members=(("page-0001.png", _webp_test_png()),))
    report = scan_catalog(catalog, work_key=work.work_key)
    run = report.results[0].run
    status = paths.status / path.relative_to(root).with_suffix(".json")
    status.parent.mkdir(parents=True, exist_ok=True)
    payload = {"status": "completed", "archive_path": path.as_posix(), "page_count": 1}
    if sidecar_kind == "structured":
        stamp = datetime.fromisoformat(run.started_at).strftime("%Y%m%dT%H%M%S%f%z")
        payload["source_output_dir"] = (
            f"old-output/{source.site}/item-{item.id}-source-{source.id}-{stamp}-{'a' * 32}"
        )
    elif sidecar_kind == "foreign":
        payload["archive_path"] = "foreign.zip"
    status.write_text(json.dumps(payload), encoding="utf-8")
    before = (path.read_bytes(), status.read_bytes())
    if sidecar_kind == "foreign":
        with pytest.raises(ValueError, match="status"):
            preview_webp(paths, work.work_key, report.results)
        assert before == (path.read_bytes(), status.read_bytes())
    else:
        preview = preview_webp(paths, work.work_key, report.results)
        apply_webp(paths, preview)
        assert status.read_bytes() == before[1]
        assert not paths.journal.exists()


def test_webp_does_not_delete_a_stage_path_that_appears_during_apply(library, monkeypatch):
    from screenshot_crawler.maintenance import png_webp

    catalog, _, _, work, _, add = library
    _, _, path = add(1, members=(("page-0001.png", _webp_test_png()),))
    paths = _webp_paths(library)
    preview = preview_webp(paths, work.work_key, scan_catalog(catalog, work_key=work.work_key).results)
    convert = png_webp._convert_archive
    stage = png_webp._stage_path(preview.entries[0], preview.operation)
    original = path.read_bytes()

    def collide(row, destination, check, **kwargs):
        destination.write_bytes(b"protected concurrent file")
        return convert(row, destination, check, **kwargs)

    monkeypatch.setattr(png_webp, "_convert_archive", collide)
    with pytest.raises(FileExistsError):
        apply_webp(paths, preview)
    assert stage.read_bytes() == b"protected concurrent file" and path.read_bytes() == original
    assert not paths.journal.exists()


def test_offscreen_webp_selection_preview_cancel_and_adopt(library, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from time import monotonic, sleep

    from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit

    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog

    catalog, watchlist, root, work, _, add = library
    chosen, _, path = add(1, members=(("page-0001.png", _webp_test_png()),))
    other, _, other_path = add(2, members=(("page-0001.webp", b"untouched"),))
    originals = (path.read_bytes(), other_path.read_bytes())
    app = QApplication.instance() or QApplication([])
    dialog = WorkFinalizationDialog(work.work_key, catalog_path=catalog.path,
                                    watchlist_path=watchlist, library_root=root,
                                    management_root=root.parent / "management")

    def wait():
        deadline = monotonic() + 20
        while dialog.busy and monotonic() < deadline:
            app.processEvents()
            sleep(0.01)
        assert not dialog.busy, dialog.status.text()

    wait()
    dialog._scan_quality()
    wait()
    dialog.quality_filter.setCurrentText("すべて")
    dialog.quality_table.selectRow(1)
    assert not dialog.convert_webp_button.isEnabled()
    dialog.quality_table.selectRow(0)
    assert dialog.convert_webp_button.isEnabled()

    def confirmation(preview_dialog):
        assert preview_dialog.windowTitle() == "ロスレスWebP化して採用"
        text = preview_dialog.findChild(QPlainTextEdit).toPlainText()
        assert f"Item {chosen.id}" in text and "退避先" in text
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, "exec", confirmation)
    dialog.convert_webp_button.click()
    wait()
    assert originals == (path.read_bytes(), other_path.read_bytes())
    assert not dialog.quality_decisions
    monkeypatch.setattr(QDialog, "exec", lambda _: QDialog.DialogCode.Accepted)
    dialog.convert_webp_button.click()
    wait()
    assert dialog.quality_decisions == {chosen.id: "accept"}
    assert "WebP化して採用" in dialog.quality_table.item(0, 6).text()
    assert dialog.requires_reload and other_path.read_bytes() == originals[1]
    assert catalog.get_item(other.id).status == "completed"
    dialog.show()
    dialog.tabs.setCurrentWidget(dialog.quality_page)
    app.processEvents()
    dialog.grab().save(str(root.parent / "webp-adoption-gui.png"))
    dialog.reject()


def test_inventory_reads_the_exact_work_and_preserves_inputs(library):
    catalog, watchlist, root, work, _, add = library
    _, episode, first = add(1)
    add(2, status="pending")
    add(3, status="external")
    _, book, last = add(4, kind="book", label="第12巻")
    other = catalog.create_work(WorkInput("other", work.title, work.author, work.genre))
    add(5, owner=other, key="other-work")
    protected = [catalog.path, watchlist, first, last]
    before = [path.read_bytes() for path in protected]
    result = read_inventory(catalog.path, watchlist, root, work.work_key)
    assert not result.blockers
    assert [row.status for row in result.rows] == ["ready", "unavailable", "unavailable", "ready"]
    assert result.rows[0].source.id == episode.id
    assert result.rows[0].page_count == 1
    assert result.rows[-1].source.id == book.id and result.rows[-1].volume == 12
    assert before == [path.read_bytes() for path in protected]


def test_completion_omission_is_bound_to_the_current_source_set(library):
    catalog, watchlist, root, work, _, add = library
    item, source, _ = add(1, status="pending")
    _, completed, path = add(2)
    completion = WorkCompletion(
        work.work_key, catalog.path, watchlist, root,
        root.parent / "management", root.parent / "crawl-status",
    )
    before = (catalog.path.read_bytes(), watchlist.read_bytes(), path.read_bytes())
    inventory = completion.inventory()
    saved = completion.save_omissions(inventory, {source.id}, "取得終了を確認")
    assert saved == {source.id: "取得終了を確認"}
    assert completion.omissions(completion.inventory()) == saved
    assert catalog.get_item(item.id).status == "pending"
    assert before == (catalog.path.read_bytes(), watchlist.read_bytes(), path.read_bytes())
    completion.save_omissions(inventory, {completed.id}, "別冊")
    replacement = replace(inventory.rows[1], run=replace(inventory.rows[1].run, id=9999))
    assert completion.omissions(replace(inventory, rows=(inventory.rows[0], replacement))) == saved
    add(3, status="pending")
    assert completion.omissions(completion.inventory()) == {}
    with pytest.raises(FinalizationStale):
        completion.save_omissions(inventory, {source.id}, None)


def test_completion_renumber_is_independent_and_refreshes_input(library):
    catalog, watchlist, root, work, _, add = library
    _, _, expected = add(1)
    original = expected.rename(expected.with_name("older-name.zip"))
    _, artifact = catalog.read_work_archive_artifacts(work.work_key)[0]
    catalog.update_artifact_locators({artifact.id: (artifact.locator, original.as_posix())})
    completion = WorkCompletion(
        work.work_key, catalog.path, watchlist, root,
        root.parent / "management", root.parent / "crawl-status",
    )
    assert completion.inventory().rows[0].status == "invalid"
    preview = completion.renumber_preview()
    assert not preview.strict_blockers
    assert len(preview.executable_entries) == 1
    data = original.read_bytes()
    result = completion.renumber(preview)
    assert result.error is None and result.renamed == 1
    assert not original.exists() and expected.read_bytes() == data
    assert completion.inventory().rows[0].status == "ready"


def _completion_export(library, *, pending=False):
    catalog, watchlist, library_root, work, _, add = library
    _, source, _ = add(1, members=(("page-0001.webp", b"synthetic page"),))
    excluded = ()
    if pending:
        _, pending_source, _ = add(2, status="pending")
        excluded = (pending_source.id,)
    completion = WorkCompletion(
        work.work_key, catalog.path, watchlist, library_root,
        library_root.parent / "management", library_root.parent / "crawl-status",
    )
    paths = RecrawlPaths(
        catalog.path, watchlist, library_root, library_root.parent / "reimport-backup",
        completion.status, completion.management,
    )
    mapping = MappingDraft(
        boundaries=(Boundary(source.id, 1),), last_episode=source.id, excluded=excluded,
    )
    plan = build_plan(completion.inventory(), mapping)
    generated = export.apply_export(
        plan, catalog=catalog.path, watchlist=watchlist, library=library_root,
        management=completion.management, root=library_root.parent / "Books-finalized",
    )
    return completion, paths, generated.directory, excluded


def test_finalization_checks_omission_and_manual_archive_never_reactivates_receipt(library):
    completion, paths, output, (excluded,) = _completion_export(library, pending=True)
    blocked = preview_finalization(completion, paths)
    assert not blocked.ready and any("未収録了承" in message for message in blocked.blockers)
    completion.save_omissions(completion.inventory(), {excluded}, "未収録で確定")
    preview = preview_finalization(completion, paths)
    assert preview.ready, preview.blockers
    receipt = apply_finalization(completion, paths, preview)
    assert apply_finalization(completion, paths, preview) == receipt
    assert active_receipt(completion) == receipt and output.is_dir()
    watchlist = WatchlistService(completion.watchlist)
    watchlist.add(
        key="unrelated", work_key="unrelated", site="mangaone",
        url="https://test.invalid/unrelated", label="Unrelated",
    )
    assert active_receipt(completion) == receipt
    watchlist.set_work_archived(completion.work_key, False)
    assert active_receipt(completion) is None
    watchlist.set_work_archived(completion.work_key, True)
    assert active_receipt(completion) is None
    assert watchlist.read_document().is_archived(completion.work_key)


@pytest.mark.parametrize("stop", ["recorded", "archived"])
def test_finalize_journal_recovery_uses_watchlist_commit_state(library, stop):
    completion, paths, _, _ = _completion_export(library)
    preview = preview_finalization(completion, paths)
    assert preview.ready, preview.blockers

    def interrupt(stage):
        if stage == stop:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        apply_finalization(completion, paths, preview, checkpoint=interrupt)
    assert finalization_recovery_needed(completion)
    assert active_receipt(completion) is None
    assert recover_finalization(completion, paths) == (
        "committed" if stop == "archived" else "rolled_back"
    )
    assert not finalization_recovery_needed(completion)
    assert (active_receipt(completion) is not None) == (stop == "archived")


@pytest.mark.parametrize("field", ["decision_digest", "omission_digest", "generation_operation", "approval"])
def test_finalize_recovery_rejects_tampered_journal_evidence(library, field):
    from screenshot_crawler.maintenance.work_finalize import _journal

    completion, paths, _, _ = _completion_export(library)
    preview = preview_finalization(completion, paths)

    def interrupt(stage):
        if stage == "archived":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        apply_finalization(completion, paths, preview, checkpoint=interrupt)
    path = _journal(completion)
    state = json.loads(path.read_text(encoding="utf-8"))
    state["receipt"][field] = "0" * 32
    if field != "approval":
        updated = {name: state["receipt"][name] for name in preview.evidence}
        state["receipt"]["approval"] = digest(updated)
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(ValueError, match="承認証跡"):
        recover_finalization(completion, paths)
    assert finalization_recovery_needed(completion)
    assert active_receipt(completion) is None


def test_finalize_rechecks_output_and_accepts_a_locator_change_with_same_bytes(library):
    completion, paths, output, _ = _completion_export(library)
    catalog = CatalogService(completion.catalog)
    row, = completion.inventory().rows
    changed = row.path.parent / "retained" / row.path.name
    changed.parent.mkdir()
    row.path.rename(changed)
    catalog.update_artifact_locators({row.artifact.id: (row.artifact.locator, changed.as_posix())})
    preview = preview_finalization(completion, paths)
    assert preview.ready, preview.blockers
    (next(output.glob("*.zip"))).write_bytes(b"external modification")
    with pytest.raises(ValueError, match="終了条件が変更"):
        apply_finalization(completion, paths, preview)
    assert active_receipt(completion) is None
    assert not WatchlistService(completion.watchlist).read_document().is_archived(completion.work_key)


def test_finalization_refuses_generation_for_previous_successful_run_even_with_equal_bytes(library):
    completion, paths, _, _ = _completion_export(library)
    catalog = CatalogService(completion.catalog)
    row, = completion.inventory().rows
    old_bytes = row.path.read_bytes()
    old = row.path.rename(row.path.with_name("previous.zip"))
    catalog.update_artifact_locators({row.artifact.id: (row.artifact.locator, old.as_posix())})
    row.path.write_bytes(old_bytes)
    current = catalog.create_crawl_run(
        item_id=row.item.id, source_id=row.source.id, target_id=row.run.target_id,
        access_strategy="direct",
    )
    catalog.mark_crawl_run_succeeded(current.id, page_count=1)
    catalog.create_artifact(
        ArtifactInput("archive", "zip", row.artifact.sha256, len(old_bytes),
                      "filesystem", row.path.as_posix(), "present"),
        item_id=row.item.id, crawl_run_id=current.id,
    )
    preview = preview_finalization(completion, paths)
    assert not preview.ready
    assert "再生成" in "\n".join(preview.blockers)


def test_offscreen_end_tab_is_independent_and_disables_archived_operations(library, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from time import monotonic, sleep

    from PySide6.QtWidgets import QApplication, QMessageBox

    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog

    app = QApplication.instance() or QApplication([])
    completion, _, _, _ = _completion_export(library)
    dialog = WorkFinalizationDialog(
        completion.work_key, catalog_path=completion.catalog, watchlist_path=completion.watchlist,
        library_root=completion.library, management_root=completion.management,
    )

    def wait():
        deadline = monotonic() + 20
        while dialog.busy and monotonic() < deadline:
            app.processEvents()
            sleep(0.01)
        assert not dialog.busy, dialog.status.text()

    wait()
    dialog._preview_end()
    wait()
    assert dialog.apply_end_button.isEnabled(), dialog.end_summary.toPlainText()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    dialog.apply_end_button.click()
    wait()
    assert dialog.archive_committed and active_receipt(completion)
    assert not dialog.acquisition_page.isEnabled()
    assert not dialog.quality_page.isEnabled()
    assert "終了確定済み" in dialog.end_summary.toPlainText()
    dialog.reject()


def _archived_for_cleanup(library):
    completion, paths, output, _ = _completion_export(library)
    row, = completion.inventory().rows
    preview = preview_finalization(completion, paths)
    assert preview.ready, preview.blockers
    apply_finalization(completion, paths, preview)
    return completion, row, output


def test_cleanup_retires_restores_and_resumes_explicit_delete_with_moved_output(library):
    completion, row, output = _archived_for_cleanup(library)
    catalog = CatalogService(completion.catalog)
    src = row.path
    status = completion.status / src.relative_to(completion.library).with_suffix(".json")
    status.parent.mkdir(parents=True)
    status.write_text(json.dumps({"archive_path": src.as_posix(), "page_count": 1, "status": "completed"}))
    zip_bytes, status_bytes = src.read_bytes(), status.read_bytes()
    relocated_output = output.rename(output.parent / "moved")
    work_watchlist = completion.watchlist.read_bytes()
    finished = {p.name: p.read_bytes() for p in relocated_output.iterdir()}
    with pytest.raises(ValueError, match="保存先"):
        preview_cleanup(completion)

    plan = preview_cleanup(completion, directory=relocated_output)
    assert len(plan.records) == 1 and plan.bytes == len(zip_bytes) + len(status_bytes)
    assert apply_cleanup(completion, plan).completed == 1
    record, = cleanup_history(completion)
    assert not src.exists() and not status.exists()
    assert Path(record["moves"][0]["new"]).read_bytes() == zip_bytes
    assert catalog.get_item(row.item.id) == row.item
    restore = preview_cleanup(completion, action="restore", selected=record["id"])
    assert apply_cleanup(completion, restore).completed == 1
    assert src.read_bytes() == zip_bytes and status.read_bytes() == status_bytes
    assert catalog.get_artifact(row.artifact.id) == row.artifact

    assert apply_cleanup(completion, preview_cleanup(completion, directory=relocated_output)).completed == 1
    record = next(value for value in cleanup_history(completion) if value["phase"] == "retired")
    delete = preview_cleanup(completion, action="delete", selected=record["id"], directory=relocated_output)

    def interrupt(stage):
        if stage == "file_deleted":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        apply_cleanup(completion, delete, checkpoint=interrupt)
    assert cleanup_recovery_needed(completion)
    assert recover_cleanup(completion) == "committed"
    assert not cleanup_recovery_needed(completion)
    assert catalog.get_artifact(row.artifact.id).state == "deleted"
    assert catalog.get_item(row.item.id) == row.item
    assert all(not Path(move["new"]).exists() for move in record["moves"])
    assert completion.watchlist.read_bytes() == work_watchlist
    assert {p.name: p.read_bytes() for p in relocated_output.iterdir()} == finished


def test_cleanup_restart_rolls_back_before_catalog_commit(library):
    completion, row, _ = _archived_for_cleanup(library)
    catalog = CatalogService(completion.catalog)
    original = row.path.read_bytes()
    preview = preview_cleanup(completion)

    def interrupt(stage):
        if stage == "file_moved":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        apply_cleanup(completion, preview, checkpoint=interrupt)
    assert not row.path.exists() and cleanup_recovery_needed(completion)
    assert recover_cleanup(completion) == "rolled_back"
    assert row.path.read_bytes() == original
    assert catalog.get_artifact(row.artifact.id) == row.artifact


def test_cleanup_skips_missing_zip_and_requires_current_archive_receipt(library):
    completion, row, output = _archived_for_cleanup(library)
    catalog = CatalogService(completion.catalog)
    row.path.unlink()
    plan = preview_cleanup(completion)
    assert not plan.records and any("既にありません" in reason for reason in plan.exclusions)
    assert catalog.get_item(row.item.id) == row.item and output.is_dir()
    watchlist = WatchlistService(completion.watchlist)
    watchlist.set_work_archived(completion.work_key, False)
    watchlist.set_work_archived(completion.work_key, True)
    with pytest.raises(ValueError, match="有効な終了確定"):
        preview_cleanup(completion)


def test_cleanup_rejects_foreign_reference_and_keeps_finished_output(library):
    completion, row, output = _archived_for_cleanup(library)
    catalog = CatalogService(completion.catalog)
    other = catalog.create_work(WorkInput("other", "Same Title", "Writer", "漫画"))
    other_item = catalog.create_item(ItemInput("Same episode"), work_id=other.id)
    catalog.create_artifact(
        ArtifactInput("archive", "zip", row.artifact.sha256, row.artifact.byte_size,
                      "filesystem", row.path.as_posix(), "present"),
        item_id=other_item.id,
    )
    preview = preview_cleanup(completion)
    assert not preview.records and any("共有" in reason for reason in preview.exclusions)
    assert row.path.is_file() and output.is_dir()


def test_cleanup_restore_requires_retirement_receipt_still_active(library):
    completion, row, output = _archived_for_cleanup(library)
    catalog = CatalogService(completion.catalog)
    assert apply_cleanup(completion, preview_cleanup(completion)).completed == 1
    record, = cleanup_history(completion)
    stale_restore = preview_cleanup(completion, action="restore", selected=record["id"])
    WatchlistService(completion.watchlist).set_work_archived(completion.work_key, False)
    with pytest.raises(ValueError, match="終了確定が有効"):
        apply_cleanup(completion, stale_restore)
    assert not row.path.exists() and Path(record["moves"][0]["new"]).is_file()
    assert catalog.get_item(row.item.id) == row.item and output.is_dir()


def test_work_deletion_preview_recognizes_retired_archive_without_selecting_output(library):
    from screenshot_crawler.maintenance.work_deletion import WorkDeletionPreviewService
    from screenshot_crawler.management.jobs import JobStore

    completion, row, output = _archived_for_cleanup(library)
    preview = preview_cleanup(completion)
    assert apply_cleanup(completion, preview).completed == 1
    store = JobStore(completion.management / "jobs.sqlite", catalog_path=completion.catalog)
    store.initialize()
    deletion = WorkDeletionPreviewService()
    deletion.bind_management_stores(completion.catalog, [store.path])
    plan = deletion.preview(
        completion.work_key, catalog_path=completion.catalog, watchlist_path=completion.watchlist,
        management_paths=(store.path,), library_root=completion.library,
        status_root=completion.status, trash_root=completion.library.parent / "trash" / "work-deletion",
    )
    assert plan.ready, plan.blockers
    artifact, = plan.artifacts
    assert artifact.artifact_id == row.artifact.id and artifact.move_eligible
    assert not Path(artifact.source_path).is_relative_to(output)
    assert output.is_dir()


def test_offscreen_work_completion_through_normal_batch_and_cleanup(library, monkeypatch):
    import asyncio
    from datetime import datetime, timedelta
    from time import monotonic, sleep

    from screenshot_crawler.batch import BatchExecutor, BatchPlanner
    from screenshot_crawler.catalog.service import JST
    from screenshot_crawler.site_adapters.registry import AdapterRegistry
    from screenshot_crawler.site_policies import MangaOneSitePolicy, SitePolicyRegistry
    from tests.unit.test_batch_executor import EmptyManifestRunner, FakeAdapter

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QItemSelectionModel
    from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog

    app = QApplication.instance() or QApplication([])
    catalog, watchlist, root, work, _, add = library
    one, one_source, ready = add(1)
    two, two_source, before_recrawl = add(2)
    three, three_source, _ = add(3)
    other = catalog.create_work(WorkInput("other", work.title, "External owner", work.genre))
    _, _, unrelated = add(9, owner=other, key="other")
    unrelated_bytes = unrelated.read_bytes()
    catalog.update_source_external_state(two_source.site, two_source.external_id, access_mode="free")
    catalog.update_source_external_state(three_source.site, three_source.external_id, access_mode="quota")

    initial = ready.rename(ready.with_name("old-number.zip"))
    first_zip = next(archive for _, archive in catalog.read_work_archive_artifacts(work.work_key)
                     if archive.item_id == one.id)
    catalog.update_artifact_locators({first_zip.id: (first_zip.locator, initial.as_posix())})
    initial_bytes = initial.read_bytes()
    output_root = root.parent / "Books-finalized"
    kwargs = {
        "catalog_path": catalog.path, "watchlist_path": watchlist, "library_root": root,
        "management_root": root.parent / "management", "output_root": output_root,
    }
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)

    def wait(dialog):
        deadline = monotonic() + 20
        while dialog.busy and monotonic() < deadline:
            app.processEvents()
            sleep(0.01)
        assert not dialog.busy, dialog.status.text()

    dialog = WorkFinalizationDialog(work.work_key, **kwargs)
    wait(dialog)
    dialog._refresh_acquisition()
    wait(dialog)
    assert dialog.acquisition_table.rowCount() == 3
    dialog._scan_quality()
    wait(dialog)
    dialog.quality_table.selectRow(0)
    dialog.accept_quality_button.click()
    wait(dialog)
    selection = dialog.quality_table.selectionModel()
    for index in (1, 2):
        selection.select(
            dialog.quality_table.model().index(index, 0),
            QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
        )
    dialog.prepare_recrawl_button.click()
    wait(dialog)
    assert catalog.get_item(two.id).status == catalog.get_item(three.id).status == "pending"
    assert not before_recrawl.exists()
    dialog.reject()

    class WaitingQuotaPolicy(MangaOneSitePolicy):
        def available_quota(self, sources, now):
            return 0

    watch = WatchlistService(watchlist)
    policies = SitePolicyRegistry()
    policies.register("mangaone", WaitingQuotaPolicy)
    adapters = AdapterRegistry()
    adapters.register("mangaone", FakeAdapter)
    planner = BatchPlanner(catalog, policies, watchlist=watch, library_dir=root)
    executor = BatchExecutor(
        catalog, policies, adapters, watchlist=watch, library_dir=root, runner_factory=EmptyManifestRunner,
    )
    now = datetime(2026, 12, 1, 10, tzinfo=JST)
    ordinary = planner.plan(site="mangaone", now=now)
    assert [candidate.item_id for candidate in ordinary.candidates] == [two.id]
    assert any(skip.item_id == three.id and skip.reason == "quota_exhausted" for skip in ordinary.skipped)
    asyncio.run(executor.execute_candidate(
        object(), ordinary.candidates[0], output_root=root.parent / "batch", library_dir=root, now=now,
    ))
    assert catalog.get_item(three.id).status == "pending"
    partial = WorkFinalizationDialog(work.work_key, **kwargs)
    wait(partial)
    partial._scan_quality()
    wait(partial)
    assert partial.quality_decisions == {one.id: "accept"}
    assert {result.item.id for result in partial.quality_report.results} == {one.id, two.id}
    partial.reject()

    later = now + timedelta(days=4)
    catalog.record_quota_access(
        three_source.id, quota_started_at=later, access_granted_until=later + timedelta(days=1),
    )
    later_plan = planner.plan(site="mangaone", now=later)
    assert [candidate.item_id for candidate in later_plan.candidates] == [three.id]
    asyncio.run(executor.execute_candidate(
        object(), later_plan.candidates[0], output_root=root.parent / "batch", library_dir=root, now=later,
    ))
    final = WorkFinalizationDialog(work.work_key, **kwargs)
    wait(final)
    final._preview_renumber()
    wait(final)
    final.apply_renumber_button.click()
    wait(final)
    assert ready.read_bytes() == initial_bytes and not initial.exists()
    final._scan_quality()
    wait(final)
    assert final.quality_decisions == {one.id: "accept"}
    final.quality_table.selectAll()
    final.accept_quality_button.click()
    wait(final)
    final.table.selectRow(0)
    final.start_button.click()
    final.table.selectRow(2)
    final.end_button.click()
    assert final.plan.ready and final.plan.volumes[0].rows[0].source.id == one_source.id
    final.generate_button.click()
    wait(final)
    final._preview_end()
    wait(final)
    assert final.apply_end_button.isEnabled(), final.end_summary.toPlainText()
    final.apply_end_button.click()
    wait(final)
    receipt = active_receipt(final.completion)
    assert receipt and watch.read_document().is_archived(work.work_key)
    assert not planner.plan(site="mangaone", selected_keys=("chapters",), now=later).candidates
    finished, = Path(receipt["directory"]).iterdir()
    finished_bytes = finished.read_bytes()

    assert not final.cleanup_output.text()  # no folder selection is required
    with monkeypatch.context() as patch:
        patch.setattr(QMessageBox, 'question', lambda *_: QMessageBox.StandardButton.No)
        final.retire_button.click()
        wait(final)
        assert not cleanup_history(final.completion)
    final.retire_button.click()
    wait(final)
    assert len(cleanup_history(final.completion)) == 3
    final.cleanup_records.setCurrentIndex(1)
    final.preview_delete_button.click()
    wait(final)
    assert final.cleanup_plan and final.cleanup_plan.action == "delete"
    monkeypatch.setattr(QInputDialog, "getText", lambda *_: ("", True))
    final.apply_cleanup_button.click()
    assert len([entry for entry in cleanup_history(final.completion) if entry["phase"] == "retired"]) == 3
    monkeypatch.setattr(QInputDialog, "getText", lambda *_: ("削除", True))
    final.apply_cleanup_button.click()
    wait(final)
    assert len([entry for entry in cleanup_history(final.completion) if entry["phase"] == "deleted"]) == 1
    assert [catalog.get_item(item.id).status for item in (one, two, three)] == ["completed"] * 3
    assert unrelated.read_bytes() == unrelated_bytes and finished.read_bytes() == finished_bytes
    final.reject()


def test_finalize_and_retire_all_assigned_keys_across_sites(library):
    catalog, watchlist, root, work, configure, add = library
    configure(("book-a", "bookwalker", 10), ("book-b", "ebookjapan", 20))
    first, first_source, first_zip = add(
        3, key="book-a", site="bookwalker", kind="book", label="第1巻", ordinal=1,
        members=(("page-0001.jpg", b"first volume"),),
    )
    second, second_source, second_zip = add(
        4, key="book-b", site="ebookjapan", kind="book", label="第2巻", ordinal=2,
        members=(("page-0001.webp", b"second volume"),),
    )
    completion = WorkCompletion(
        work.work_key, catalog.path, watchlist, root,
        root.parent / "management", root.parent / "crawl-status",
    )
    paths = RecrawlPaths(
        catalog.path, watchlist, root, root.parent / "reimport-backup",
        completion.status, completion.management,
    )
    original = {first_source.id: first_zip.read_bytes(), second_source.id: second_zip.read_bytes()}
    plan = build_plan(completion.inventory(), MappingDraft())
    assert plan.ready, plan.blockers
    output = export.apply_export(
        plan, catalog=catalog.path, watchlist=watchlist, library=root,
        management=completion.management, root=root.parent / "Books-finalized",
    )
    preview = preview_finalization(completion, paths)
    assert preview.ready, preview.blockers
    apply_finalization(completion, paths, preview)
    cleanup = preview_cleanup(completion)
    assert {row["source_id"] for row in cleanup.records} == set(original)
    assert apply_cleanup(completion, cleanup).completed == 2
    for record in cleanup_history(completion):
        assert Path(record["moves"][0]["new"]).read_bytes() == original[record["source_id"]]
    assert [p.read_bytes() for p in sorted(output.directory.iterdir())] == list(original.values())
    assert catalog.get_item(first.id).status == catalog.get_item(second.id).status == "completed"


def test_inventory_requires_unique_work_wide_order_and_actual_prefix(library):
    catalog, watchlist, root, work, configure, add = library
    configure(("chapters", "mangaone", None), ("volumes", "bookwalker", None))
    add(1)
    add(9, key="volumes", site="bookwalker", kind="book", label="第12巻")
    initial = read_inventory(catalog.path, watchlist, root, work.work_key)
    assert initial.blockers
    configure(("chapters", "mangaone", 1), ("volumes", "bookwalker", 2))
    ordered = read_inventory(catalog.path, watchlist, root, work.work_key)
    assert not ordered.blockers
    assert [row.position for row in ordered.rows] == [1, 2]
    assert [row.status for row in ordered.rows] == ["ready", "invalid"]
    assert initial.revision != ordered.revision


@pytest.mark.parametrize("fault", ["alias", "gone", "changed", "unknown", "volume_unknown"])
def test_inventory_does_not_silently_adopt_ambiguous_or_missing_archives(library, fault):
    catalog, watchlist, root, work, _, add = library
    kind = {"unknown": None, "volume_unknown": "volume"}.get(fault, "episode")
    _, _, path = add(1, kind=kind)
    assert isinstance(path, Path)
    if fault == "alias":
        other = catalog.create_work(WorkInput("other", work.title, work.author, work.genre))
        add(1, owner=other, explicit_path=path)
    elif fault == "gone":
        path.unlink()
    elif fault == "changed":
        original = path.read_bytes()
        path.write_bytes(original.replace(b"synthetic", b"SYNTHETIC"))
    result = read_inventory(catalog.path, watchlist, root, work.work_key)
    assert len(result.rows) == 1
    if fault in {"unknown", "volume_unknown"}:
        assert result.rows[0].needs_classification
    else:
        assert result.rows[0].status == "invalid"


def test_manual_plan_keeps_extra_in_previous_volume_and_requires_explicit_omissions(library):
    catalog, watchlist, root, work, _, add = library
    _, first, _ = add(1)
    _, extra, _ = add(2, label="extra")
    _, second, _ = add(3)
    _, missing, _ = add(4, status="pending")
    add(5, kind="book", label="第9巻")
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    draft = MappingDraft((Boundary(first.id, 3), Boundary(second.id, 4)), last_episode=second.id)
    assert not build_plan(inventory, draft).ready
    draft = MappingDraft(draft.boundaries, excluded=(missing.id,), last_episode=second.id)
    plan = build_plan(inventory, draft)
    assert plan.ready
    assert [[row.source.id for row in volume.rows] for volume in plan.volumes[:2]] == [
        [first.id, extra.id], [second.id],
    ]
    assert [(volume.number, volume.mode) for volume in plan.volumes] == [
        (3, "merge"), (4, "merge"), (9, "copy"),
    ]
    mapping = root.parent / "management"
    token = save_draft(mapping, inventory, draft, None)
    assert load_draft(mapping, inventory) == (draft, "", token)
    add(6)
    stale = read_inventory(catalog.path, watchlist, root, work.work_key)
    reopened, warning, previous_token = load_draft(mapping, stale)
    assert reopened == MappingDraft() and warning and previous_token == token


def test_unconfirmed_kind_and_duplicate_volume_block_plan(library):
    catalog, watchlist, root, work, _, add = library
    _, first, _ = add(1)
    add(2, kind="book", label="第1巻")
    add(3, kind=None)
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    plan = build_plan(inventory, MappingDraft((Boundary(first.id, 1),), last_episode=first.id))
    assert not plan.ready
    assert "重複" in "\n".join(plan.blockers) and "入力種別" in "\n".join(plan.blockers)


def test_offscreen_manual_plan_workflow(library, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from time import monotonic, sleep

    from PySide6.QtWidgets import QApplication, QMessageBox

    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog

    app = QApplication.instance() or QApplication([])
    catalog, watchlist, root, work, _, add = library
    add(1)
    add(2)

    def wait(dialog):
        deadline = monotonic() + 20
        while dialog.busy and monotonic() < deadline:
            app.processEvents()
            sleep(0.01)
        assert not dialog.busy, dialog.status.text()

    paths = {
        "catalog_path": catalog.path, "watchlist_path": watchlist,
        "library_root": root, "management_root": root.parent / "management",
    }
    dialog = WorkFinalizationDialog(work.work_key, **paths)
    dialog.open()
    wait(dialog)
    dialog._refresh_acquisition()
    wait(dialog)
    assert dialog.acquisition_table.rowCount() == 2
    assert "完了一覧の証拠" in dialog.acquisition_summary.toPlainText()
    assert dialog.acquisition_filter.currentText() == "すべて"
    dialog.acquisition_filter.setCurrentText("要確認のみ")
    assert dialog.acquisition_table.rowCount() == 0
    assert dialog.acquisition_counts.text() == "表示 0件 ／ 全 2件 ／ 要確認 0件"
    dialog.acquisition_filter.setCurrentText("すべて")
    dialog._preview_renumber()
    wait(dialog)
    assert dialog.renumber_plan.work_key == work.work_key
    assert not dialog.apply_renumber_button.isEnabled()
    assert dialog.renumber_table.rowCount() == 2
    assert dialog.renumber_table.item(0, 0).text() == "001"
    assert dialog.renumber_table.item(0, 4).text() == "変更なし"
    assert "採番の適用は不要" in dialog.renumber_overview.text()
    dialog.table.selectRow(0)
    dialog.number.setValue(3)
    dialog.start_button.click()
    assert not dialog.plan.ready
    dialog.table.selectRow(1)
    dialog.end_button.click()
    assert dialog.plan.ready and dialog.dirty
    dialog.save_button.click()
    wait(dialog)
    assert not dialog.dirty
    dialog.reject()
    reopened = WorkFinalizationDialog(work.work_key, **paths)
    wait(reopened)
    assert reopened.plan.ready and reopened.plan.volumes[0].number == 3
    reopened.reference = {"ranges": [{
        "volume": None, "label": "合成別冊", "start": {"title": "前編"}, "end": {"title": "後編"},
    }]}
    reopened._render_reference()
    assert "別冊 合成別冊　前編 ～ 後編" in reopened.reference_summary.toPlainText()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    out = root.parent / "Books-finalized"
    reopened.output_root.setText(str(out))
    reopened.generate_button.click()
    wait(reopened)
    assert (out / "漫画" / "Same Title" / "Same Title-第03巻-Writer.zip").is_file()
    reopened.reject()


def test_offscreen_renumber_shows_work_order_and_blocking_reasons(library, monkeypatch):
    from time import monotonic, sleep

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QMessageBox

    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog

    app = QApplication.instance() or QApplication([])
    catalog, watchlist, root, work, configure, add = library
    configure(("volumes", "bookwalker", 1), ("chapters", "mangaone", 2))
    _, _, changed = add(2, ordinal=3)
    _, _, book = add(1, key="volumes", site="bookwalker", kind="book", label="第1巻", ordinal=1)
    chapter, _, planned = add(1, ordinal=2)
    original = planned.rename(planned.with_name("older-name.zip"))
    artifact = next(artifact for _, artifact in catalog.read_work_archive_artifacts(work.work_key)
                    if artifact.item_id == chapter.id)
    catalog.update_artifact_locators({artifact.id: (artifact.locator, original.as_posix())})
    original_pages = changed.read_bytes()
    with ZipFile(changed, "w") as zipped:
        zipped.writestr("page-0001.png", b"different page")
    observed = [original, book, changed, catalog.path, watchlist]
    before = [path.read_bytes() for path in observed]

    dialog = WorkFinalizationDialog(
        work.work_key, catalog_path=catalog.path, watchlist_path=watchlist,
        library_root=root, management_root=root.parent / "management",
    )

    def wait():
        deadline = monotonic() + 20
        while dialog.busy and monotonic() < deadline:
            app.processEvents()
            sleep(0.01)
        assert not dialog.busy, dialog.status.text()

    wait()
    dialog.tabs.setCurrentWidget(dialog.renumber_page)
    dialog._preview_renumber()
    wait()
    table = dialog.renumber_table

    def rows(column):
        return [table.item(index, column).text() for index in range(table.rowCount())]

    assert rows(0) == ["001", "002", "003"]
    assert rows(1) == ["第1巻", "第1話", "第2話"]
    assert rows(2) == [book.name, original.name, changed.name]
    assert rows(3) == [book.name, planned.name, changed.name]
    assert rows(4) == ["変更なし", "改名予定", "要確認"]
    assert "取得記録JSON" in table.item(0, 5).text()
    assert "品質確認・再取得準備" in table.item(2, 5).text()
    assert not dialog.apply_renumber_button.isEnabled()
    assert "改名予定 1件" in dialog.renumber_overview.text()
    dialog.renumber_filter.setCurrentText("改名予定")
    assert rows(1) == ["第1話"]
    assert "ZIPのみ改名" in table.item(0, 5).text()
    assert str(original) in dialog.renumber_summary.toPlainText()
    assert str(planned) in dialog.renumber_summary.toPlainText()
    dialog.renumber_filter.setCurrentText("要確認")
    assert rows(1) == ["第2話"]
    assert [path.read_bytes() for path in observed] == before
    assert not planned.exists()

    changed.write_bytes(original_pages)
    dialog._preview_renumber()
    wait()
    assert table.rowCount() == 0
    assert dialog.apply_renumber_button.isEnabled()

    def confirm(_dialog, _title, message, *_args):
        assert "取得記録JSONのない 1 件" in message
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", confirm)
    dialog.apply_renumber_button.click()
    wait()
    assert planned.read_bytes() == before[0] and not original.exists()
    assert catalog.get_artifact(artifact.id).locator == planned.as_posix()
    assert not dialog.completion.status.exists()
    dialog._preview_renumber()
    wait()
    assert table.rowCount() == 0
    assert "変更なし 3件 ／ 要確認 0件" in dialog.renumber_overview.text()
    assert "採番の適用は不要" in dialog.renumber_overview.text()
    dialog.reject()


def test_offscreen_acquisition_review_filter_preserves_selected_source(library, monkeypatch):
    from time import monotonic, sleep

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog

    app = QApplication.instance() or QApplication([])
    catalog, watchlist, root, work, _, add = library
    _, ready, _ = add(1)
    _, pending, _ = add(2, status="pending")
    _, missing, path = add(3)
    path.unlink()
    _, unknown, _ = add(4, kind=None)
    dialog = WorkFinalizationDialog(
        work.work_key, catalog_path=catalog.path, watchlist_path=watchlist,
        library_root=root, management_root=root.parent / "management",
    )

    def wait():
        deadline = monotonic() + 20
        while dialog.busy and monotonic() < deadline:
            app.processEvents()
            sleep(0.01)
        assert not dialog.busy, dialog.status.text()

    try:
        wait()
        assert dialog.acquisition_table.rowCount() == 4
        dialog.acquisition_table.selectRow(0)
        dialog.acquisition_filter.setCurrentText("要確認のみ")
        assert not dialog._selected_acquisition()
        assert [row.source.id for row in dialog.acquisition_rows] == [pending.id, missing.id, unknown.id]
        assert "入力種別・巻番号未確定" in dialog.acquisition_table.item(2, 6).text()
        dialog.acquisition_table.selectRow(0)
        assert [row.source.id for row in dialog._selected_acquisition()] == [pending.id]
        assert dialog.omit_button.isEnabled()
        dialog._save_omissions("未収録を了承")
        wait()
        assert dialog.completion.omissions(dialog.acquisition_inventory) == {pending.id: "未収録を了承"}
        assert ready.id not in dialog.acquisition_reasons
        assert [row.source.id for row in dialog.acquisition_rows] == [missing.id, unknown.id]
        dialog.acquisition_table.selectRow(0)
        assert not dialog.omit_button.isEnabled()
        dialog._refresh_acquisition()
        wait()
        assert dialog.acquisition_filter.currentText() == "要確認のみ"
        assert [row.source.id for row in dialog.acquisition_rows] == [missing.id, unknown.id]
        # A filtered-out normal row must not conceal a whole-inventory warning.
        inventory = replace(dialog.acquisition_inventory, blockers=("全体の確認が必要",), rows=tuple(
            replace(row, status="excluded") if row.source.id == ready.id else row
            for row in dialog.acquisition_inventory.rows
        ))
        dialog._render_acquisition((inventory, dialog.acquisition_reasons, "了承の警告"))
        assert [row.source.id for row in dialog.acquisition_rows] == [missing.id, unknown.id]
        assert "全体の確認が必要" in dialog.acquisition_summary.toPlainText()
        assert "了承の警告" in dialog.acquisition_summary.toPlainText()
        dialog.acquisition_filter.setCurrentText("すべて")
        assert dialog.acquisition_table.rowCount() == 4
    finally:
        dialog.reject()


@pytest.mark.parametrize("site", ["mangaone", "piccoma", "championcross", "mangapark"])
def test_offscreen_quality_can_prepare_one_selected_row(library, monkeypatch, site):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from time import monotonic, sleep

    from PySide6.QtWidgets import QApplication, QMessageBox

    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog

    app = QApplication.instance() or QApplication([])
    catalog, watchlist, root, work, configure, add = library
    configure(("chapters", site, None))
    first, _, first_path = add(1, site=site, members=(("page-0001.webp", b"preferred page"),))
    second, _, second_path = add(2, site=site)
    dialog = WorkFinalizationDialog(
        work.work_key, catalog_path=catalog.path, watchlist_path=watchlist,
        library_root=root, management_root=root.parent / "management",
    )

    def wait():
        deadline = monotonic() + 20
        while dialog.busy and monotonic() < deadline:
            app.processEvents()
            sleep(0.01)
        assert not dialog.busy, dialog.status.text()

    wait()
    dialog._scan_quality()
    wait()
    assert dialog.quality_filter.currentText() == "PREFERRED_ONLY 以外"
    assert [row.item.id for row in dialog.quality_rows] == [second.id]
    assert dialog.quality_table.rowCount() == 1
    assert dialog.quality_counts.text() == "PREFERRED_ONLY 1件 ／ それ以外 1件 ／ 要確認 1件"
    for option, expected in (("PREFERRED_ONLY", first), ("PREFERRED_ONLY 以外", second),
                             ("FALLBACK_INCLUDED", second)):
        dialog.quality_filter.setCurrentText(option)
        assert [row.item.id for row in dialog.quality_rows] == [expected.id]
        assert dialog.quality_table.rowCount() == 1
    dialog.quality_filter.setCurrentText("すべて")
    dialog.quality_table.selectRow(0)
    dialog.accept_quality_button.click()
    wait()
    assert dialog.quality_decisions == {first.id: "accept"}
    dialog.quality_table.selectRow(1)
    dialog.accept_quality_button.click()
    wait()
    assert dialog.quality_counts.text() == "PREFERRED_ONLY 1件 ／ それ以外 1件 ／ 要確認 0件"
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    dialog.quality_table.selectRow(1)
    dialog.prepare_recrawl_button.click()
    wait()
    assert first_path.exists() and catalog.get_item(first.id).status == "completed"
    assert not second_path.exists() and catalog.get_item(second.id).status == "pending"
    assert "再取得準備 1" in dialog.status.text()
    dialog._scan_quality()
    wait()
    assert dialog.quality_counts.text() == "PREFERRED_ONLY 1件 ／ それ以外 0件 ／ 要確認 0件"
    dialog.reject()


def test_offscreen_adopts_mismatched_zip_and_finishes_work(library, monkeypatch):
    from time import monotonic, sleep

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPlainTextEdit, QPushButton

    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog

    app = QApplication.instance() or QApplication([])
    catalog, watchlist, root, work, configure, add = library
    configure(("chapters", "jumpplus", None))
    item, source, path = add(1, site="jumpplus")
    run, old_artifact = catalog.read_work_archive_artifacts(work.work_key)[0]
    with ZipFile(path, "w") as zipped:
        zipped.writestr("page-0001.jpg", b"synthetic replacement image")
    approved = path.read_bytes()
    output = root.parent / "Books-finalized"
    dialog = WorkFinalizationDialog(
        work.work_key, catalog_path=catalog.path, watchlist_path=watchlist,
        library_root=root, management_root=root.parent / "management", output_root=output,
    )

    def wait():
        deadline = monotonic() + 20
        while dialog.busy and monotonic() < deadline:
            app.processEvents()
            sleep(0.01)
        assert not dialog.busy, dialog.status.text()

    def preview_result(preview, *, confirm):
        detail = preview.findChild(QPlainTextEdit).toPlainText()
        assert old_artifact.sha256 in detail
        assert hashlib.sha256(approved).hexdigest() in detail
        assert "CRC確認済み" in detail and ".jpg 1枚" in detail
        label = "このZIPを使う" if confirm else "キャンセル"
        next(button for button in preview.findChildren(QPushButton) if button.text() == label).click()
        return preview.result()

    wait()
    assert [dialog.tabs.tabText(index) for index in range(dialog.tabs.count())] == [
        "取得状況", "品質確認・再取得準備", "採番整理", "巻統合・完成品生成", "終了確定", "元ZIP整理",
    ]
    assert dialog.tabs.currentWidget() is dialog.acquisition_page
    assert dialog.acquisition_table.rowCount() == 1
    dialog.tabs.setCurrentWidget(dialog.quality_page)
    dialog._scan_quality()
    wait()
    dialog.quality_filter.setCurrentText("PREFERRED_ONLY 以外")
    dialog.quality_table.selectRow(0)
    assert dialog.adopt_zip_button.isEnabled()
    assert not dialog.accept_quality_button.isEnabled()
    assert not dialog.prepare_recrawl_button.isEnabled()
    dialog.hold_quality_button.click()
    wait()
    assert dialog.quality_decisions == {item.id: "hold"}
    dialog.quality_table.selectRow(0)
    monkeypatch.setattr(QDialog, "exec", lambda preview: preview_result(preview, confirm=False))
    dialog.adopt_zip_button.click()
    wait()
    assert catalog.get_artifact(old_artifact.id) == old_artifact

    monkeypatch.setattr(QDialog, "exec", lambda preview: preview_result(preview, confirm=True))
    dialog.adopt_zip_button.click()
    wait()
    current = catalog.get_artifact(old_artifact.id)
    assert (current.sha256, current.byte_size) == (hashlib.sha256(approved).hexdigest(), len(approved))
    assert catalog.get_item(item.id) == item and catalog.get_crawl_run(run.id) == run
    assert path.read_bytes() == approved
    assert dialog.quality_decisions == {item.id: "accept"}
    assert dialog.quality_table.rowCount() == 0
    assert dialog.quality_counts.text() == "PREFERRED_ONLY 1件 ／ それ以外 0件 ／ 要確認 0件"
    assert "1 件を採用" in dialog.status.text()

    dialog.tabs.setCurrentWidget(dialog.volume_page)
    dialog.reload_button.click()
    wait()
    dialog.table.selectRow(0)
    dialog.start_button.click()
    dialog.end_button.click()
    assert dialog.plan.ready and dialog.plan.volumes[0].rows[0].source.id == source.id
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    dialog.generate_button.click()
    wait()
    dialog._preview_end()
    wait()
    assert dialog.finalization_plan.ready, dialog.end_summary.toPlainText()
    dialog.apply_end_button.click()
    wait()
    assert active_receipt(dialog.completion)
    assert preview_cleanup(dialog.completion).records
    dialog.reject()


@pytest.mark.parametrize("change", ["crc", "page_count", "page_order", "shared_path", "after_preview"])
def test_adoption_rejects_unverified_or_changed_zip(library, change):
    catalog, watchlist, root, work, _, add = library
    item, _, path = add(1)
    second, _, second_path = add(2)
    first_artifact, second_artifact = catalog.read_work_archive_references(work.work_key)
    paths = RecrawlPaths(
        catalog.path, watchlist, root, root.parent / "backup", root.parent / "crawl-status",
        root.parent / "management",
    )
    watched = WatchlistService(watchlist)

    def scan():
        return scan_catalog(catalog, work_key=work.work_key, watchlist=watched, library_dir=root)

    for target in (path, second_path):
        with ZipFile(target, "w") as zipped:
            zipped.writestr("page-0003.png" if change == "page_order" else "page-0001.png", b"new content")
            if change == "page_count":
                zipped.writestr("page-0002.png", b"extra content")
    if change == "crc":
        path.write_bytes(path.read_bytes().replace(b"new content", b"bad content"))
    if change == "shared_path":
        catalog.create_artifact(
            ArtifactInput("diagnostic", "txt", "0" * 64, 1, "filesystem", str(path), "unknown"),
            item_id=second.id,
        )
    selected = scan().results
    if change == "after_preview":
        plan = preview_archive_adoption(paths, work.work_key, selected)
        with ZipFile(second_path, "w") as zipped:
            zipped.writestr("page-0001.png", b"changed after approval")
        with pytest.raises(PrepareRecrawlError, match="変わりました"):
            apply_archive_adoption(paths, plan)
    else:
        with pytest.raises(PrepareRecrawlError, match="採用できません|変わりました"):
            preview_archive_adoption(paths, work.work_key, selected)
    assert catalog.read_work_archive_references(work.work_key) == (first_artifact, second_artifact)
    assert catalog.get_item(item.id).status == catalog.get_item(second.id).status == "completed"
    assert decisions(paths, work.work_key, scan()) == {}


def test_adoption_can_retry_after_catalog_transaction_rolls_back(library, monkeypatch):
    catalog, watchlist, root, work, _, add = library
    _, _, one = add(1)
    _, _, two = add(2)
    before = catalog.read_work_archive_references(work.work_key)
    for path in (one, two):
        with ZipFile(path, "w") as zipped:
            zipped.writestr("page-0001.webp", b"new synthetic content")
    paths = RecrawlPaths(
        catalog.path, watchlist, root, root.parent / "backup", root.parent / "crawl-status",
        root.parent / "management",
    )
    watched = WatchlistService(watchlist)

    def scan():
        return scan_catalog(catalog, work_key=work.work_key, watchlist=watched, library_dir=root)

    initial = scan()
    plan = preview_archive_adoption(paths, work.work_key, initial.results)
    write = CatalogService.adopt_archive_fingerprints

    def stale_last_artifact(service, replacements, *, verified_at):
        first, last = replacements
        write(service, {
            first: replacements[first],
            replace(last, updated_at="stale"): replacements[last],
        }, verified_at=verified_at)

    with monkeypatch.context() as patch:
        patch.setattr(CatalogService, "adopt_archive_fingerprints", stale_last_artifact)
        with pytest.raises(CatalogValidationError, match="changed since review"):
            apply_archive_adoption(paths, plan)
    assert catalog.read_work_archive_references(work.work_key) == before
    assert decisions(paths, work.work_key, scan()) == {}

    assert apply_archive_adoption(paths, plan) == 2
    assert decisions(paths, work.work_key, scan()) == {row.item.id: "accept" for row in initial.results}
    with pytest.raises(PrepareRecrawlError, match="変わりました"):
        apply_archive_adoption(paths, plan)


def _export_fixture(library):
    catalog, watchlist, root, work, _, add = library
    _, first, one = add(1)
    _, second, two = add(2, members=(("page-0001.webp", b"next page WebP"),))
    _, _, book = add(3, kind="book", label="第100巻")
    sidecar = root.parent / "crawl-status" / "source.json"
    sidecar.parent.mkdir()
    sidecar.write_text('{"status":"completed"}', encoding="utf-8")
    plan = build_plan(
        read_inventory(catalog.path, watchlist, root, work.work_key),
        MappingDraft((Boundary(first.id, 98),), last_episode=second.id),
    )
    args = {
        "catalog": catalog.path, "watchlist": watchlist, "library": root,
        "management": root.parent / "management", "root": root.parent / "final",
    }
    return plan, args, (catalog.path, watchlist, one, two, sidecar, book)


def test_frontmatter_cli_prepares_a_mapped_volume_without_an_episode_zip(library, capsys):
    from PIL import Image

    from screenshot_crawler.cli import _parser, _run_work
    from screenshot_crawler.maintenance.volume_builder.storage import save_draft

    catalog, watchlist, root, work, _, add = library
    _, missing, _ = add(1, status="pending")
    management = root.parent / "management"
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    save_draft(management, inventory, MappingDraft((Boundary(missing.id, 5),)), None)
    initial = catalog.path.read_bytes(), watchlist.read_bytes()
    directory = root.parent / "authorized"
    directory.mkdir()
    Image.new("RGB", (32, 48), "blue").save(directory / "page.png")
    manifest = root.parent / "prepare.json"
    manifest.write_text(json.dumps([{
        "work_key": work.work_key, "volume": 5, "authorization": "permission record",
        "directory": directory.name, "files": ["page.png"],
    }]), encoding="utf-8")
    prefix = ["work", "frontmatter", "--catalog", str(catalog.path), "--watchlist", str(watchlist),
              "--library-root", str(root)]

    def run(*options):
        _run_work(_parser().parse_args([*prefix, *options]))
        return json.loads(capsys.readouterr().out)

    run("map", work.work_key, "5", "--local-source", "authorized", "--confirm", "edition and volume verified")
    prepared, = run("prepare", "--manifest", str(manifest))
    assert prepared["available_count"] == 1
    assert prepared["volume_start_source_id"] == missing.id
    status, = run("status", work.work_key)
    assert status["generation"] == prepared["generation"] and status["status"] == "source_exhausted"
    assert (catalog.path.read_bytes(), watchlist.read_bytes()) == initial

    from screenshot_crawler.maintenance.volume_builder.frontmatter_review import read_reviews

    draft, _, _ = load_draft(management, inventory)
    review, = read_reviews(management, build_plan(inventory, draft), evaluate=True)
    assert review.confirmed is None and review.suggestion is None
    assert "話ZIP" in review.issue


def _frontmatter_fixture(library, *, second_merge=False):
    import io

    from PIL import Image

    from screenshot_crawler.maintenance.volume_builder.frontmatter import (
        confirm_local_mapping,
        prepare_volume,
        update_mapping,
    )
    from tests.unit.test_frontmatter_matching import synthetic_page

    catalog, watchlist, root, work, _, add = library
    assets = root.parent / "authorized"
    assets.mkdir(parents=True)
    files = []
    for number in range(7):
        image = synthetic_page(500 + number)
        path = assets / f"page-{number + 1:04d}.png"
        image.save(path)
        files.append(path)
    body = []
    for index, path in enumerate(files[4:], 1):
        stream = io.BytesIO()
        with Image.open(path) as image:
            image.save(stream, "WEBP", lossless=True)
        body.append((f"page-{index:04d}.webp", stream.getvalue()))
    _, first, source = add(1, members=body)
    second = add(2, members=body)[1] if second_merge else None
    _, _, book = add(3 if second_merge else 2, kind="book", label="第5巻" if second_merge else "第4巻",
                     members=(("page-0001.webp", b"fixture"),))
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    boundaries = (Boundary(first.id, 3),) + ((Boundary(second.id, 4),) if second else ())
    mapping = MappingDraft(boundaries, last_episode=second.id if second else first.id)
    plan = build_plan(inventory, mapping)
    management = root.parent / "management"
    save_draft(management, inventory, mapping, None)
    update_mapping(management, plan, 3, confirm_local_mapping(
        volume=3, source_label="Synthetic volume", confirmation_note="manually verified",
    ), None)
    prepare_volume(management, plan, 3, assets, authorization="synthetic owned images", files=files,
                   count=10, replace=False)
    if second:
        from screenshot_crawler.maintenance.volume_builder.frontmatter import load_frontmatter_state
        _, token, _ = load_frontmatter_state(management, inventory)
        update_mapping(management, plan, 4, confirm_local_mapping(
            volume=4, source_label="Synthetic next volume", confirmation_note="manually verified",
        ), token)
        prepare_volume(management, plan, 4, assets, authorization="synthetic owned images", files=files,
                       count=12, replace=False)
    args = {"catalog": catalog.path, "watchlist": watchlist, "library": root,
            "management": management, "root": root.parent / "final"}
    return plan, args, (source, book), files


@pytest.mark.parametrize('second_merge', [False, True])
def test_frontmatter_gui_restores_confirmations_and_marks_changed_material_stale(library, monkeypatch, second_merge):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from time import monotonic, sleep

    from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox, QPushButton, QToolButton

    from screenshot_crawler.gui.bookwalker_frontmatter import BookWalkerPreparationDialog
    from screenshot_crawler.gui.frontmatter import FrontmatterDialog, _ImagePreviewDialog
    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog, _Worker
    from screenshot_crawler.maintenance.volume_builder.frontmatter import prepare_volume
    from screenshot_crawler.maintenance.volume_builder.frontmatter_review import read_reviews

    plan, args, _, files = _frontmatter_fixture(library, second_merge=second_merge)
    app = QApplication.instance() or QApplication([])
    owner = WorkFinalizationDialog(plan.inventory.work.work_key, catalog_path=args["catalog"],
                                   watchlist_path=args["watchlist"], library_root=args["library"],
                                   management_root=args["management"], output_root=args["root"])
    owner.show()

    def wait(dialog):
        deadline = monotonic() + 20
        while monotonic() < deadline:
            app.processEvents()
            if dialog.worker is None and getattr(dialog, "thumbnail_worker", None) is None:
                app.processEvents()  # flush scheduled thumbnail work before declaring idle
                if dialog.worker is None and getattr(dialog, "thumbnail_worker", None) is None:
                    break
            sleep(0.01)
        app.processEvents()
        assert dialog.worker is None, dialog.status.text()

    wait(owner)
    assert owner.frontmatter_button.isEnabled()
    assert owner.bookwalker_frontmatter_button.isEnabled()
    saved = owner.saved_draft
    owner.saved_draft = MappingDraft()
    owner._refresh_actions()
    assert not owner.bookwalker_frontmatter_button.isEnabled()
    assert "巻設定を保存" in owner.bookwalker_frontmatter_button.toolTip()
    owner.saved_draft = saved
    owner._refresh_actions()
    opened = []

    def open_preparation(dialog):
        wait(dialog)
        opened.append(isinstance(dialog, BookWalkerPreparationDialog))
        dialog.reject()

    with monkeypatch.context() as patch:
        patch.setattr(BookWalkerPreparationDialog, "exec", open_preparation)
        owner.bookwalker_frontmatter_button.click()
    assert opened == [True]
    dialog = FrontmatterDialog(owner, _Worker)
    dialog.show()
    wait(dialog)
    assert dialog.table.rowCount() == (3 if second_merge else 2)
    assert dialog.bookwalker_prepare_button.isEnabled()  # opens public mapping for local-only rows
    assert "紐付け" in dialog.bookwalker_prepare_button.toolTip()
    assert all(row.confirmed is None for row in dialog.rows)
    assert dialog.rows[0].suggestion.status == "high"
    assert dialog.rows[0].suggestion.count == 4 and dialog.rows[0].confirmed is None
    assert dialog.table.cellWidget(0, 2).findChildren(QToolButton)[3].icon().isNull() is False
    from screenshot_crawler.maintenance.volume_builder.frontmatter_matching import (
        PageMatch,
        Suggestion,
    )

    weak = replace(dialog.rows[0], number=99, suggestion=Suggestion(
        'review', None, 6, 2, 20, 60, 0, '照合NG：本編途中だけの参考一致',
        (PageMatch(1, None, None, None, 'page', False),
         PageMatch(2, 6, 20, 60, 'page', True),
         PageMatch(3, None, None, None, 'page', False)),
    ))
    weak_strip = dialog._strip(weak)
    weak_buttons = weak_strip.findChildren(QToolButton)
    assert 'dashed #cc8f24' in weak_buttons[5].styleSheet()
    assert not any('#2677bb' in button.styleSheet() for button in weak_buttons)
    assert dialog._count(weak) is None
    assert '途中ページの一致' in dialog._description(weak)
    weak_strip.deleteLater()
    dialog.table.cellWidget(0, 2).findChildren(QToolButton)[4].click()
    assert dialog.choices[3] == 4  # click the matching first body page, not its predecessor
    assert read_reviews(args['management'], plan)[0].confirmed is None
    previews = []
    def show_comparison(preview):
        preview.show()
        app.processEvents()
        assert len(preview.views) == 2
        assert len(preview.material_buttons) == 7 and len(preview.body_buttons) == 3
        assert preview.boundary == 4 and preview.material_page == 5 and preview.body_page == 1
        assert '5 / 7' in preview.pane_labels[0].text()
        assert '1 / 3枚目' in preview.pane_labels[1].text()
        assert '巻頭素材1〜4枚目を追加' in preview.summary.text()
        assert '保存ZIPの1枚目 → 最後' in preview.summary.text()
        assert preview.material_layout.indexOf(preview.boundary_marker) == 4
        assert all('#2677bb' in button.styleSheet() for button in preview.material_buttons[4:7])
        view = preview.views[0]
        assert view.scene().itemsBoundingRect().width() == 220  # original pixels, not a thumbnail
        buttons = {button.text(): button for button in preview.findChildren(QPushButton)}
        buttons['原寸 100%'].click()
        assert view.transform().m11() == 1
        buttons['拡大 ＋'].click()
        assert view.transform().m11() == pytest.approx(1.25)
        buttons['縮小 −'].click()
        assert view.transform().m11() == pytest.approx(1)
        buttons['全体表示'].click()
        height = view.height()
        preview.show_order.setChecked(False)
        app.processEvents()
        assert view.height() > height
        assert '巻頭素材1〜4枚目を追加' in preview.summary.text()
        preview.show_order.setChecked(True)
        app.processEvents()
        preview.body_buttons[1].click()
        wait(preview)
        assert preview.material_page == 6 and preview.body_page == 2
        assert not preview.start_button.isEnabled()
        assert preview.boundary == 4  # inspecting later pages never changes insertion count
        preview.body_buttons[0].click()
        wait(preview)
        assert preview.material_page == 5 and preview.start_button.isEnabled()
        preview.material_buttons[0].click()
        preview.material_buttons[4].click()
        wait(preview)
        assert preview.loaded_pair == (5, 1) and preview.worker is None
        preview.end_button.click()
        assert preview.boundary == 5 and '素材5枚目まで追加' in preview.summary.text()
        preview.start_button.click()
        assert preview.boundary == 4
        buttons['追加なし（0枚）'].click()
        assert preview.boundary == 0 and '巻頭素材は追加しません' in preview.summary.text()
        assert preview.material_layout.indexOf(preview.boundary_marker) == 0
        preview.start_button.click()
        assert preview.boundary == 4
        preview.overlay.setChecked(True)
        preview.opacity.setValue(35)
        assert preview.overlay_item.opacity() == pytest.approx(.35)
        preview.overlay.setChecked(False)
        assert preview.overlay_item is None
        buttons['原寸 100%'].click()
        preview._zoom(4)
        left_bar, right_bar = (view.horizontalScrollBar() for view in preview.views)
        left_bar.setValue(left_bar.maximum())
        assert right_bar.value() == right_bar.maximum()
        buttons['全体表示'].click()
        preview.grab().save(str(args['management'].parent / 'zoom-preview.png'))
        preview.apply_button.click()
        previews.append(preview.accepted_count)
        return preview.result()
    with monkeypatch.context() as patch:
        patch.setattr(_ImagePreviewDialog, 'exec', show_comparison)
        dialog.compare_button.click()
        wait(dialog)
    assert previews == [4] and dialog.choices[3] == 4
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    if second_merge:
        dialog._choose(4, 2)  # change only the incorrectly proposed volume
        dialog.filter.setCurrentIndex(2)  # all high-confidence volumes are hidden
    dialog.confirm_all_button.click()
    wait(dialog)
    assert read_reviews(args["management"], plan)[0].confirmed == 4
    if second_merge:
        assert read_reviews(args["management"], plan)[1].confirmed == 2
        dialog.filter.setCurrentIndex(0)
    owner.use_frontmatter.setChecked(True)
    owner.generate_button.click()
    wait(owner)
    final, = args["root"].glob("*/*/*03*.zip")
    with ZipFile(final) as archive:
        assert archive.read("page-0001.png") == files[0].read_bytes()
        assert archive.namelist()[-1] == "page-0007.webp"
    dialog.table.selectRow(0)
    dialog._zero()
    dialog._confirm_selected()
    wait(dialog)
    dialog.reload(evaluate=True)
    wait(dialog)
    assert dialog.rows[0].confirmed == 0 and dialog.rows[0].suggestion.count == 4
    from screenshot_crawler.maintenance.volume_builder.inventory import FinalizationCancelled

    def cancel():
        raise FinalizationCancelled("test cancellation")

    with pytest.raises(FinalizationCancelled):
        read_reviews(args["management"], plan, evaluate=True, check=cancel)
    assert read_reviews(args["management"], plan)[0].confirmed == 0
    dialog.reject()
    reopened = FrontmatterDialog(owner, _Worker)
    wait(reopened)
    assert reopened.rows[0].confirmed == 0
    prepare_volume(args["management"], plan, 3, files[0].parent, authorization="synthetic owned images",
                   files=files, count=15, replace=False)
    reopened.reload()
    wait(reopened)
    assert reopened.rows[0].stale and reopened.rows[0].confirmed is None
    from types import SimpleNamespace

    from screenshot_crawler.gui import frontmatter as frontmatter_gui
    from screenshot_crawler.maintenance.volume_builder.frontmatter import confirm_bookwalker_mapping

    product_id = "6de7534d-7022-481d-b2d3-05f03f384454"
    product = SimpleNamespace(title="Synthetic 3", external_id=product_id)
    mapped = []

    async def read_series(*_args):
        return SimpleNamespace(products=(product,), candidates=lambda _number: (product,))

    async def select_product(_inventory, _reference, _runtime, number, selected_id, note, *, allow_volume_override):
        assert allow_volume_override is True
        mapped.append((number, selected_id))
        return confirm_bookwalker_mapping(
            volume=number, product_id=selected_id, url=f"https://bookwalker.jp/de{selected_id}/",
            title=product.title, confirmation_note=note,
        )

    reopened.table.selectRow(0)
    assert reopened.bookwalker_prepare_button.isEnabled()
    prepared = []

    async def prepare_bookwalker(root, current_plan, volume, **kwargs):
        prepared.append((root, volume, kwargs["count"], kwargs["catalog"]))
        kwargs["check"]()
        assert kwargs["fresh_plan"]().draft == current_plan.draft
        return {"available_count": 7, "status": "source_exhausted"}

    monkeypatch.setattr(frontmatter_gui, "prepare_bookwalker_volume", prepare_bookwalker)
    monkeypatch.setattr(frontmatter_gui, "read_series", read_series)
    monkeypatch.setattr(frontmatter_gui, "select_product", select_product)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *_args, **_kwargs: ("", False))
    reopened.bookwalker_prepare_button.click()
    wait(reopened)
    assert not mapped and not prepared  # canceling product selection must not capture
    assert reopened.bookwalker_prepare_button.isEnabled()
    monkeypatch.setattr(QInputDialog, "getItem", lambda *_args, **_kwargs: (_args[3][0], True))
    monkeypatch.setattr(QInputDialog, "getText", lambda *_args: ("Synthetic edition verified", True))
    def default_count(*args):
        assert args[3] == 13
        return args[3], True
    monkeypatch.setattr(QInputDialog, "getInt", default_count)
    reopened.bookwalker_prepare_button.click()
    wait(reopened)
    assert mapped == [(3, product_id)]
    assert prepared == [(args["management"], 3, 13, args["catalog"])]
    assert "7 枚" in reopened.status.text() and "提供終了" in reopened.status.text()
    reopened.table.selectRow(len(reopened.visible) - 1)
    assert not reopened.bookwalker_prepare_button.isEnabled()  # existing volume copy
    assert "既存巻ZIP" in reopened.bookwalker_prepare_button.toolTip()
    reopened.reject()
    owner.reject()


def test_frontmatter_bulk_confirmation_does_not_partially_save_when_last_volume_changes(library):
    from screenshot_crawler.maintenance.volume_builder.frontmatter_review import (
        confirm_reviews,
        read_reviews,
    )

    plan, args, _, files = _frontmatter_fixture(library, second_merge=True)
    preview = read_reviews(args['management'], plan, evaluate=True)
    preview[1].pages[0].write_bytes(files[-1].read_bytes())
    with pytest.raises(FinalizationStale):
        confirm_reviews(args['management'], plan, preview, {3: 4, 4: 2})
    assert read_reviews(args['management'], plan)[0].confirmed is None


@pytest.mark.parametrize("failure", [None, "capture", "cancel", "mapping"])
def test_bookwalker_frontmatter_preparation_publishes_only_valid_prefix(library, monkeypatch, failure):
    import asyncio
    import shutil

    from screenshot_crawler.maintenance.volume_builder import frontmatter_bookwalker as service
    from screenshot_crawler.maintenance.volume_builder.frontmatter import (
        confirm_bookwalker_mapping,
        load_frontmatter_state,
        load_material,
        update_mapping,
    )
    from screenshot_crawler.maintenance.volume_builder.inventory import FinalizationCancelled

    plan, args, _, files = _frontmatter_fixture(library)
    root = args["management"]
    old = load_material(root, plan.inventory.work.work_key, 3)
    _, token, _ = load_frontmatter_state(root, plan.inventory)
    product_id = "6de7534d-7022-481d-b2d3-05f03f384454"
    mapping = confirm_bookwalker_mapping(
        volume=3, product_id=product_id, url=f"https://bookwalker.jp/de{product_id}/",
        title="Synthetic 3", confirmation_note="Synthetic work and edition verified",
    )
    update_mapping(root, plan, 3, mapping, token)
    calls = []

    async def capture(url, directory, count, runtime, check, progress):
        calls.append((url, count))
        assert url == mapping["url"]
        assert not directory.is_relative_to(root)
        if failure == "capture":
            raise RuntimeError("synthetic capture failure")
        if failure == "cancel":
            raise FinalizationCancelled("synthetic cancellation")
        if failure == "mapping":
            _, current_token, _ = load_frontmatter_state(root, plan.inventory)
            update_mapping(root, plan, 3, None, current_token)
        directory.mkdir()
        result = []
        for source in files[:count]:
            target = directory / source.name
            shutil.copyfile(source, target)
            result.append(target)
        return tuple(result), "limit_reached"

    monkeypatch.setattr(service, "_capture", capture)
    kwargs = {"runtime": Path("missing.yaml"), "catalog": args["catalog"],
              "authorization": "User confirmed reuse", "count": 3, "fresh_plan": lambda: plan}
    if failure:
        with pytest.raises((RuntimeError, ValueError)):
            asyncio.run(service.prepare_bookwalker_volume(root, plan, 3, **kwargs))
        assert load_material(root, plan.inventory.work.work_key, 3, allow_stale=True)["generation"] == old["generation"]
    else:
        prepared = asyncio.run(service.prepare_bookwalker_volume(root, plan, 3, **kwargs))
        assert prepared["source"] == {"kind": "bookwalker_trial", "url": mapping["url"],
                                      "product_id": product_id, "capture_policy": "source-native-full-pixel-v2"}
        assert prepared["available_count"] == 3 and prepared["status"] == "limit_reached"
        assert prepared["authorization_basis"] == kwargs["authorization"]
        reused = asyncio.run(service.prepare_bookwalker_volume(root, plan, 3, **kwargs))
        assert reused["skipped"] and reused["generation"] == prepared["generation"]
        assert len(calls) == 1
    assert not list(root.parent.glob(".bw-frontmatter-*"))


def test_frontmatter_export_staging_receipt_and_cleanup_without_material(library, monkeypatch):
    from screenshot_crawler.maintenance.volume_builder.frontmatter import (
        cleanup_material,
        load_frontmatter_state,
    )
    from screenshot_crawler.maintenance.volume_builder.frontmatter_review import (
        confirm_reviews,
        plan_frontmatter,
        read_reviews,
    )
    from screenshot_crawler.maintenance.work_finalize import (
        generation_manifest,
        verify_generated_output,
    )

    plan, args, originals, files = _frontmatter_fixture(library)
    catalog, watchlist, source, copy = args["catalog"], args["watchlist"], *originals
    before = {path: path.read_bytes() for path in (catalog, watchlist, source, copy)}
    checked = read_reviews(args["management"], plan, evaluate=True)
    assert checked[0].suggestion.count == 4 and checked[0].confirmed is None
    with pytest.raises(ValueError, match="未確定"):
        plan_frontmatter(args["management"], plan)
    original = export.apply_export(plan, **args)
    original_manifest = original.manifest.read_bytes()
    original_output = {path.name: path.read_bytes() for path in original.directory.iterdir()}
    assert "frontmatter" not in json.loads(original_manifest)
    confirm_reviews(args["management"], plan, checked, {3: 4})
    approved = plan_frontmatter(args["management"], plan)
    with pytest.raises(ValueError, match="再生成を承認"):
        export.apply_export(approved, **args)

    writer = export.write_json

    def prevent_manifest(path, record):
        if path == original.manifest and record.get("frontmatter"):
            raise OSError("simulated manifest write failure")
        writer(path, record)

    with monkeypatch.context() as patch:
        patch.setattr(export, "write_json", prevent_manifest)
        with pytest.raises(OSError, match="simulated"):
            export.apply_export(approved, **args, replace_existing=True)
    assert original.manifest.read_bytes() == original_manifest
    assert {path.name: path.read_bytes() for path in original.directory.iterdir()} == original_output
    result = export.apply_export(approved, **args, replace_existing=True)
    assert result.status == "generated"
    assert export.apply_export(approved, **args).status == "already_generated"
    merged, = result.directory.glob("*03*.zip")
    copied, = result.directory.glob("*04*.zip")
    assert copied.read_bytes() == before[copy]
    with ZipFile(merged) as archive, ZipFile(source) as episode:
        assert [archive.read(f"page-{number:04d}.png") for number in range(1, 5)] == [
            path.read_bytes() for path in files[:4]
        ]
        assert [archive.read(name) for name in archive.namelist()[4:]] == [episode.read(name) for name in episode.namelist()]
    assert all(path.read_bytes() == data for path, data in before.items())

    completion = WorkCompletion(plan.inventory.work.work_key, catalog, watchlist, args["library"],
                                args["management"], args["library"].parent / "crawl-status")
    paths = RecrawlPaths(catalog, watchlist, args["library"], args["library"].parent / "reimport-backup",
                         completion.status, completion.management)
    material = approved.frontmatter[0].material
    _, token, _ = load_frontmatter_state(args["management"], plan.inventory)
    cleanup_material(args["management"], plan.inventory, 3, material["generation"],
                     expected_token=token, invalidate_current=True)
    with pytest.raises(FinalizationStale, match="承認失効"):
        export.apply_export(approved, **args)
    manifest = generation_manifest(completion)
    assert manifest["frontmatter"][0]["added_count"] == 4
    assert verify_generated_output(completion, manifest) == result.directory
    preview = preview_finalization(completion, paths)
    assert preview.ready, preview.blockers
    receipt = apply_finalization(completion, paths, preview)
    assert receipt["generation_operation"] == manifest["operation"]
    cleanup = preview_cleanup(completion)
    assert len(cleanup.records) == 2
    assert apply_cleanup(completion, cleanup).completed == 2
    assert verify_generated_output(completion, manifest) == result.directory


def test_frontmatter_changed_during_export_rolls_back_and_zero_requires_approval(library):
    from screenshot_crawler.maintenance.volume_builder.frontmatter_review import (
        confirm_reviews,
        plan_frontmatter,
        read_reviews,
    )

    plan, args, (episode, _), _ = _frontmatter_fixture(library)
    preview = read_reviews(args["management"], plan, evaluate=True)
    confirm_reviews(args["management"], plan, preview, {3: 4})
    approved = plan_frontmatter(args["management"], plan)
    source_bytes = episode.read_bytes()
    material = approved.frontmatter[0].pages[0]

    def change_material(message):
        if "公開前" in message:
            raw = material.read_bytes()
            material.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))

    with pytest.raises(FinalizationStale, match="承認失効"):
        export.apply_export(approved, **args, progress=change_material)
    assert not export.export_pending(args["management"], plan.inventory.work.work_key)
    assert not tuple(args["root"].rglob("*.zip"))
    assert episode.read_bytes() == source_bytes
    with pytest.raises(ValueError, match="承認失効"):
        plan_frontmatter(args["management"], plan)
    after = read_reviews(args["management"], plan)
    confirm_reviews(args["management"], plan, after, {3: 0})
    result = export.apply_export(plan_frontmatter(args["management"], plan), **args)
    assert json.loads(result.manifest.read_text(encoding="utf-8"))["frontmatter"][0]["added_count"] == 0
    merged, = result.directory.glob("*03*.zip")
    with ZipFile(merged) as archive, ZipFile(episode) as input_archive:
        assert archive.namelist() == input_archive.namelist()


def test_export_mixed_work_and_idempotency(library):
    plan, args, source = _export_fixture(library)
    before = [path.read_bytes() for path in source]
    result = export.apply_export(plan, **args)
    assert result.status == "generated"
    archives = {path.name: path for path in result.directory.iterdir()}
    assert archives["Same Title-第100巻-Writer.zip"].read_bytes() == before[-1]
    name = "Same Title-第098巻-Writer.zip"
    with ZipFile(archives[name]) as zip_file:
        assert zip_file.namelist() == ["page-0001.png", "page-0002.webp"]
        assert zip_file.read("page-0001.png") == b"synthetic page"
        assert zip_file.read("page-0002.webp") == b"next page WebP"
    manifest = json.loads(result.manifest.read_text(encoding="utf-8"))
    assert manifest["verified"] and len(manifest["volumes"][0]["pages"]) == 2
    assert "separate_sources" not in manifest["mapping"]
    assert export.apply_export(plan, **args).status == "already_generated"
    assert before == [path.read_bytes() for path in source]


def test_volume_only_work_exports_without_piccoma_or_manual_boundaries(library):
    catalog, watchlist, root, work, _, add = library
    _, _, original = add(1, kind="book", label="第7巻")
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    plan = build_plan(inventory, MappingDraft())
    assert plan.ready and plan.volumes[0].mode == "copy"
    result = export.apply_export(
        plan, catalog=catalog.path, watchlist=watchlist, library=root,
        management=root.parent / "management", root=root.parent / "final",
    )
    assert (result.directory / "Same Title-第07巻-Writer.zip").read_bytes() == original.read_bytes()


@pytest.mark.parametrize("fault", [
    "cancel", "cancel_hash", "stale", "overlap", "sidecar_overlap", "unowned", "low_space",
])
def test_export_stops_before_publication(library, monkeypatch, fault):
    plan, args, source = _export_fixture(library)
    destination, _ = export.output_names(plan, args["root"])
    if fault == "cancel":
        args["cancelled"] = lambda: True
    elif fault == "cancel_hash":
        ticks = iter((False, False, True))
        args["cancelled"] = lambda: next(ticks, True)
    elif fault == "stale":
        source[2].touch()
    elif fault == "overlap":
        args["root"] = args["library"] / "nested"
    elif fault == "sidecar_overlap":
        args["root"] = args["library"].parent / "crawl-status"
    elif fault == "unowned":
        destination.mkdir(parents=True)
        (destination / "user.txt").write_bytes(b"protected")
    elif fault == "low_space":
        usage = export.shutil.disk_usage(args["root"].parent)
        monkeypatch.setattr(export.shutil, "disk_usage", lambda _: usage._replace(free=0))
    with pytest.raises(export.FinalizationError):
        export.apply_export(plan, **args)
    if fault == "unowned":
        assert list(destination.iterdir()) == [destination / "user.txt"]
    else:
        assert not destination.exists()


@pytest.mark.parametrize("fault", ["manifest", "crash"])
def test_failed_regeneration_restores_previous_complete_work(library, monkeypatch, fault):
    plan, args, _ = _export_fixture(library)
    first = export.apply_export(plan, **args)
    snapshot = {path.name: path.read_bytes() for path in first.directory.iterdir()}
    draft = replace(plan.draft, boundaries=(Boundary(plan.draft.boundaries[0].source_id, 99),))
    changed = build_plan(plan.inventory, draft)
    real_write = export.write_json

    def fail_manifest(path, data):
        if path == first.manifest:
            if fault == "manifest":
                raise OSError("simulated manifest failure")
            raise KeyboardInterrupt
        real_write(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(export, "write_json", fail_manifest)
        with pytest.raises(OSError if fault == "manifest" else KeyboardInterrupt):
            export.apply_export(changed, **args, replace_existing=True)
    if fault == "crash":
        assert export.export_pending(args["management"], plan.inventory.work.work_key)
        with pytest.raises(export.FinalizationError, match="復旧待ち"):
            export.apply_export(changed, **args, replace_existing=True)
        assert export.recover_export(plan.inventory.work.work_key, **args).status == "recovered"
    assert {path.name: path.read_bytes() for path in first.directory.iterdir()} == snapshot
    assert export.apply_export(plan, **args).status == "already_generated"
    with pytest.raises(export.FinalizationError, match="再生成"):
        export.apply_export(changed, **args)
    assert export.apply_export(changed, **args, replace_existing=True).status == "generated"


@pytest.mark.parametrize("names", [
    ("page-0002.jpg", "page-0001.png"), ("../bad.png",), ("page-0001.png", "unknown.txt"),
    ("page-0001.png", "page-0001.jpg"), ("page-0001.png", "page-0001.png"),
])
def test_zip_member_order_and_safety(names, tmp_path):
    from screenshot_crawler.maintenance.volume_builder.packaging import page_members

    archive_path = tmp_path / "unsafe.zip"
    with ZipFile(archive_path, "w") as archive:
        for name in names:
            archive.writestr(name, b"synthetic")
    with ZipFile(archive_path) as archive, pytest.raises(export.FinalizationError):
        page_members(archive, archive_path, len(names))


def _split_reference(work, site="piccoma"):
    labels = ("第29話", "第30話 (1)", "第30話 (2)", "第31話", "第32話", "第33話")
    episodes = tuple(
        ReferenceEpisode(f"98:{index}", label, index,
                         index in {1, 2, 4}, index in {1, 3, 6}, f"episode-{index}")
        for index, label in enumerate(labels, 1)
    )
    books = tuple(ReferenceBook(f"98:{number + 10}", f"第{number}巻", number, f"c{number}")
                  for number in (1, 2, 3))
    if site == "zeblack":
        groups = [
            (book, [(str(episode.position), episode.title) for episode in episodes[start:end]])
            for book, (start, end) in zip(books, ((0, 1), (1, 3), (3, 6)), strict=True)
        ]
        return native_reference(
            site, "98", "https://zebrack-comic.shueisha.co.jp/title/98/chapter/list",
            work.title, work.author, groups,
        )
    return make_reference("98", (work.title, work.author, episodes), (work.title, books))


@pytest.mark.parametrize(("labels", "found"), [
    (("第29話", "第３０話①", "第30話②", "第30話③", "第31話", "第32話", "第33話"), True),
    (("第29話", "#30 前編", "#30 中編", "#30 後編", "第31話", "第32話", "第33話"), True),
    (("第29話", "第30話", "第31話", "第32話", "第33話"), True),
    (("拷問29", "拷問30", "拷問31", "拷問32", "拷問33"), True),
    (("航海29", "航海30", "航海31", "航海32", "航海33"), True),
    (("第二十九話", "第三十話", "第三十一話", "第三十二話", "第三十三話"), True),
    (("第弐拾玖話", "第参拾話 (1)", "第参拾話 (2)", "第三十一話", "第三十二話", "第三十三話"), True),
    (("第二十九話", "第三十話 (2)", "第三十一話", "第三十二話", "第三十三話"), False),
    (("第二十九話", "第三十話 (1)", "第三十話 (3)", "第三十一話", "第三十二話", "第三十三話"), False),
    (("第二十九話", "第三十話", "第三十一話", "第三十話", "第三十二話", "第三十三話"), False),
    (("第29話", "第30話②", "第30話③", "第31話", "第32話", "第33話"), False),
    (("航海29", "航海30②", "航海30③", "航海31", "航海32", "航海33"), False),
    (("第29話", "第30話①", "第30話③", "第31話", "第32話", "第33話"), False),
    (("第29話", "第30話〜第31話", "第32話", "第33話"), False),
    (("第29話", "第30話", "第31話", "第30話", "第32話", "第33話"), False),
])
@pytest.mark.parametrize("reference_kanji", [False, True])
def test_cross_site_start_matches_only_the_unique_leading_part(library, labels, found, reference_kanji):
    catalog, watchlist, root, work, _, add = library
    rows = [add(index, label=label) for index, label in enumerate(labels, 1)]
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    reference = _split_reference(work)
    if reference_kanji:
        titles = ("第弐拾玖話", "第参拾話 (1)", "第参拾話 (2)", "第三十一話", "第三十二話", "第三十三話")
        episodes = tuple(replace(episode, title=title)
                         for episode, title in zip(reference.episodes, titles, strict=True))
        reference = make_reference("98", (work.title, work.author, episodes),
                                   (work.title, reference.books))
    draft, issues = match_reference(inventory, MappingDraft(), reference)
    matches = {item.volume: item.source_id for item in draft.boundaries}
    if found:
        assert matches[2] == rows[1][1].id
    else:
        assert 2 not in matches and 2 in draft.unresolved_volumes
        if any(chapter(label) and chapter(label).number == 30 for label in labels):
            assert any("第2巻" in issue and "開始話の候補（手動確認）" in issue for issue in issues)
    assert draft.last_episode == (rows[-1][1].id if draft.boundaries else None)
    assert draft.last_episode_is_auto == bool(draft.boundaries)
    assert build_plan(inventory, draft).ready == found


@pytest.mark.parametrize("label", [
    "番外編 第30話", "第30話 特典", "第30.5話", "第30巻", "第30話 11/27", "第30話～第31話",
    "第30話 2.5", "第30話 2026/11/27", "第30話 11-27",
    "拷問30.5", "拷問30〜31", "拷問30 番外編", "拷問30 / 拷問31", "拷問30 第31話",
    "拷問30 / #31", "拷問30 / EPISODE.31", "第30話 / #31",
    "第三十話 特典", "第三十巻", "第三十話～第三十一話", "第三十話 / 第三十一話",
    "第三十話 / 第31話", "第30話 / 第三十一話",
])
def test_matcher_refuses_extras_ranges_dates_and_decimal_chapters(label):
    assert chapter(label) is None


@pytest.mark.parametrize("site", ["piccoma", "zeblack"])
@pytest.mark.parametrize("compound", [
    "第30話 (2)／第31話 (1)",
    "第30話 (3)／第31話 (1)",
    "第30話 (2)／第32話 (1)",
    "第30話 (2)／第31話 (2)",
    "第三十話 (2)／第三十一話 (1)",
    "第三十話 (2)／第三十二話 (1)",
    "第三十話 (2)／第三十一話 (2)",
])
def test_cross_site_reference_compound_rows_preserve_only_proven_starts(library, site, compound):
    catalog, watchlist, root, work, _, add = library
    labels = ("第29話", "第30話 2.5次元の教室", "第31話", "第32話", "第33話")
    rows = [add(index, label=label) for index, label in enumerate(labels, 1)]
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    reference = _split_reference(work)
    titles = ("第29話", "第30話 (1)", compound, "第31話 (2)", "第32話", "第33話")
    episodes = tuple(replace(episode, title=title)
                     for episode, title in zip(reference.episodes, titles, strict=True))
    if site == "piccoma":
        reference = make_reference("98", (work.title, work.author, episodes),
                                   (work.title, reference.books))
    else:
        reference = native_reference(
            site, "98", "https://zebrack-comic.shueisha.co.jp/title/98/chapter/list",
            work.title, work.author,
            [(book, [(str(episode.position), episode.title) for episode in episodes[start:end]])
             for book, (start, end) in zip(reference.books, ((0, 1), (1, 5), (5, 6)), strict=True)],
        )
    draft, _ = match_reference(inventory, MappingDraft(), reference)
    starts = {entry.volume: entry.source_id for entry in draft.boundaries}
    valid = compound in {"第30話 (2)／第31話 (1)", "第三十話 (2)／第三十一話 (1)"}
    assert (starts.get(2) == rows[1][1].id) == valid
    assert (2 in draft.unresolved_volumes) != valid
    # A later part cannot start a volume, even when its leading part is in a compound row.
    if site == "piccoma":
        assert 3 in draft.unresolved_volumes
    assert chapter(labels[1]).number == 30


@pytest.mark.parametrize("tail", [
    "ready", "missing", "volume", "unknown", "excluded", "excluded_by_draft", "manual", "supplement",
])
def test_cross_site_last_episode_defaults_only_to_a_ready_episode_tail(library, tail):
    catalog, watchlist, root, work, _, add = library
    rows = [add(index, label=f"第{number}話") for index, number in enumerate(range(29, 34), 1)]
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    last = inventory.rows[-1]
    if tail in {"missing", "excluded"}:
        inventory = replace(inventory, rows=(*inventory.rows[:-1], replace(last, status=tail)))
    elif tail in {"volume", "unknown"}:
        inventory = replace(inventory, rows=(*inventory.rows[:-1], replace(last, kind=tail, volume=9)))
    base = MappingDraft(last_episode=rows[2][1].id) if tail == "manual" else MappingDraft()
    if tail == "excluded_by_draft":
        base = replace(base, excluded=(rows[-1][1].id,))
    reference = _split_reference(work)
    if tail == "supplement":
        reference = make_reference(
            "98", (work.title, work.author, reference.episodes),
            (work.title, (*reference.books[:-1], replace(reference.books[-1], number=None))),
        )
    draft, _ = match_reference(inventory, base, reference)
    expected = {"ready": rows[-1][1].id, "excluded": rows[-2][1].id,
                "excluded_by_draft": rows[-2][1].id, "manual": rows[2][1].id}.get(tail)
    assert draft.last_episode == expected
    assert draft.last_episode_is_auto == (tail in {"ready", "excluded", "excluded_by_draft"})


def test_matching_never_overwrites_manual_boundaries(library):
    catalog, watchlist, root, work, _, add = library
    add(1, label="第29話")
    _, pinned, _ = add(2, label="第30話")
    _, last, _ = add(3, label="第31話")
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    manual = Boundary(pinned.id, 2)
    draft, _ = match_reference(
        inventory, MappingDraft((manual,), last_episode=last.id), _split_reference(work),
    )
    assert manual in draft.boundaries and draft.last_episode == last.id
    assert sum(boundary.volume == 2 for boundary in draft.boundaries) == 1


@pytest.mark.parametrize("site", ["piccoma", "zeblack"])
@pytest.mark.parametrize("brackets", [False, True])
def test_exact_product_uses_ids_and_blocks_a_partial_volume(library, site, brackets):
    catalog, watchlist, root, work, _, add = library
    reference = _split_reference(work, site)
    for index, _ in enumerate(reference.episodes, 1):
        add(index, label=f"Display label {index}")
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    rows = tuple(
        replace(row, source=replace(row.source, site=site, external_id=episode.external_id))
        for row, episode in zip(inventory.rows, reference.episodes, strict=True)
    )
    inventory = replace(
        inventory, rows=rows, source_reference_urls=((site, reference.url),),
        work=replace(work, title=f"〖{work.title}〗") if brackets else work,
    )
    if brackets:
        reference = replace(reference, title=f"【{work.title}】")
    draft, issues = match_reference(inventory, MappingDraft(), reference)
    assert not issues and build_plan(inventory, draft).ready
    assert {boundary.basis for boundary in draft.boundaries} == {site}
    assert draft.last_episode == rows[-1].source.id and draft.last_episode_is_auto
    partial = replace(inventory, rows=(*rows[:2], *rows[3:]))
    draft, issues = match_reference(partial, MappingDraft(), reference)
    assert issues and draft.unresolved_volumes == (2,) and not build_plan(partial, draft).ready


@pytest.mark.parametrize("mode", ["exact", "cross_site", "later", "missing_end", "split_end", "manual_end"])
def test_partial_piccoma_reference_matches_confirmed_volumes_and_bounds_the_last_one(library, mode):
    catalog, watchlist, root, work, _, add = library
    reference = _split_reference(work)
    episodes = reference.episodes
    if mode == "split_end":
        episodes = (*episodes[:-1], replace(episodes[-1], title="第33話 (1)", last=False),
                    ReferenceEpisode("98:7", "第33話 (2)", 7, False, True, "episode-7"))
    reference = make_reference(
        "98", (work.title, work.author, episodes),
        (work.title, (*reference.books, ReferenceBook("98:14", "第4巻", 4, "c4"))),
    )
    for index, episode in enumerate(episodes, 1):
        label = "終了未確認" if mode == "missing_end" and index == len(episodes) else episode.title
        add(index, label=label)
    if mode in {"later", "missing_end", "manual_end"}:
        add(len(episodes) + 1, label="第34話")
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    if mode == "exact":
        rows = tuple(
            replace(row, source=replace(row.source, site="piccoma", external_id=episode.external_id))
            for row, episode in zip(inventory.rows, episodes, strict=True)
        )
        inventory = replace(inventory, rows=rows, source_reference_urls=(("piccoma", reference.url),))
    manual = inventory.rows[-1].source.id if mode == "manual_end" else None
    draft, issues = match_reference(inventory, MappingDraft(last_episode=manual), reference)
    assert [entry.volume for entry in draft.boundaries] == [1, 2, 3]
    assert not draft.unresolved_volumes
    assert any("第4巻" in issue and "自動照合の対象外" in issue for issue in issues)
    expected_last = (None if mode == "missing_end" else
                     manual if mode == "manual_end" else inventory.rows[len(episodes) - 1].source.id)
    assert draft.last_episode == expected_last
    assert draft.last_episode_is_auto == (mode not in {"missing_end", "manual_end"})
    plan = build_plan(inventory, draft)
    # Later local chapters are never silently appended to the last confirmed volume.
    assert plan.ready == (mode in {"exact", "cross_site", "split_end", "manual_end"})
    if mode == "later":
        last_source = inventory.rows[-1].source.id
        plan = build_plan(inventory, replace(draft, excluded=(last_source,)))
        assert plan.ready
        assert plan.volumes[-1].rows[-1].source.id == expected_last


@pytest.mark.parametrize("fault", [None, "missing", "reordered", "unavailable", "duplicate", "partial_exclusion", "manual_overlap"])
def test_named_supplement_is_a_separate_complete_volume(library, fault):
    catalog, watchlist, root, work, _, add = library
    title = "がっこうぐらし！"
    product = "15876"
    for index in range(1, 16):
        add(index)
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    episodes = tuple(
        ReferenceEpisode(f"{product}:{index}", f"合成第{index}話", index,
                         index <= 13, index <= 12 or index == 15, f"episode-{index}")
        for index in range(1, 16)
    )
    books = tuple(
        ReferenceBook(f"{product}:b{index}", f"第{index}巻", index, f"c{index}")
        for index in range(1, 13)
    ) + (ReferenceBook(f"{product}:special", f"{title}～おたより～", None, "special"),)
    rows = tuple(
        replace(row, source=replace(row.source, site="piccoma", external_id=episode.external_id))
        for row, episode in zip(inventory.rows, episodes, strict=True)
    )
    if fault == "missing":
        rows = (*rows[:13], rows[14])
    elif fault == "reordered":
        rows = (*rows[:13], rows[14], rows[13])
    elif fault == "unavailable":
        rows = (*rows[:13], replace(rows[13], status="unavailable"), rows[14])
    elif fault == "duplicate":
        rows = (*rows[:13], replace(rows[13], source=replace(rows[13].source, external_id=rows[12].source.external_id)), rows[14])
    inventory = replace(
        inventory, work=replace(work, title=title), rows=rows,
        piccoma_urls=(f"https://piccoma.com/web/viewer/{product}/1",),
    )
    reference = make_reference(product, (title, work.author, episodes), (title, books))
    assert reference.to_dict()["ranges"][-1]["label"] == f"{title}～おたより～"
    base = MappingDraft(excluded=(rows[13].source.id,)) if fault == "partial_exclusion" else MappingDraft()
    draft, issues = match_reference(inventory, base, reference)
    assert draft.last_episode == (None if fault == "duplicate" else rows[11].source.id)
    if fault == "manual_overlap":
        draft = replace(draft, boundaries=(*draft.boundaries, Boundary(rows[12].source.id, 13)))
    plan = build_plan(inventory, draft)
    if fault:
        assert not plan.ready
        assert bool(draft.supplements) == (fault == "manual_overlap")
        return
    assert not issues
    assert draft.separate_sources == tuple(row.source.id for row in rows[12:])
    assert draft.supplements[0].source_ids == draft.separate_sources
    assert plan.ready and len(plan.volumes) == 13
    assert plan.volumes[11].number == 12 and plan.volumes[11].rows == (rows[11],)
    assert plan.volumes[-1].number is None and plan.volumes[-1].rows == rows[12:]
    assert plan.volumes[-1].label == f"{title}～おたより～"
    from screenshot_crawler.maintenance.volume_builder.matching import clear_automatic

    manual = replace(draft, boundaries=tuple(replace(entry, basis="manual") for entry in draft.boundaries),
                     last_episode=rows[-1].source.id, last_episode_is_auto=False)
    cleared = clear_automatic(clear_automatic(manual))
    assert not cleared.supplements and cleared.separate_sources == draft.separate_sources
    assert not build_plan(inventory, cleared).ready
    assert not build_plan(inventory, replace(draft, excluded=(rows[13].source.id,))).ready
    assert not build_plan(replace(inventory, rows=rows[:-1]), draft).ready
    assert not build_plan(inventory, replace(draft, supplements=(replace(
        draft.supplements[0], source_ids=tuple(reversed(draft.separate_sources)),
    ),))).ready
    assert not build_plan(inventory, replace(draft, last_episode=rows[13].source.id)).ready
    plan = build_plan(inventory, replace(draft, excluded=draft.separate_sources))
    assert plan.ready and plan.volumes[-1].number == 12
    assert plan.omissions == rows[12:]
    directory = root.parent / "management"
    token = save_draft(directory, inventory, draft, None)
    assert load_draft(directory, inventory) == (draft, "", token)


def test_supplement_export_gui_frontmatter_and_finalization_keep_a_named_separate_zip(library, monkeypatch):
    from time import monotonic, sleep

    from screenshot_crawler.maintenance.volume_builder.frontmatter_review import (
        confirm_reviews,
        plan_frontmatter,
        read_reviews,
    )
    from screenshot_crawler.maintenance.volume_builder.planner import OutputNaming, Supplement

    catalog, watchlist, root, work, _, add = library
    sources = [add(number, members=(("page-0001.webp", b"synthetic page"),))[1]
               for number in (1, 2, 3)]
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    supplement = Supplement("合成別冊", tuple(source.id for source in sources[1:]))
    draft = MappingDraft((Boundary(sources[0].id, 1),), last_episode=sources[0].id,
                         separate_sources=supplement.source_ids, supplements=(supplement,),
                         output_naming=OutputNaming(work.title, work.author, 1, source_url="synthetic", source_digest="proof"))
    plan = build_plan(inventory, draft)
    assert plan.ready
    management = root.parent / "management"
    save_draft(management, inventory, draft, None)
    reviews = read_reviews(management, plan)
    assert [row.number for row in reviews] == [1]
    confirm_reviews(management, plan, reviews, {1: 0})
    plan = plan_frontmatter(management, plan)
    args = {"catalog": catalog.path, "watchlist": watchlist, "library": root,
            "management": management, "root": root.parent / "final"}
    originals = {row.path: row.path.read_bytes() for row in inventory.rows}
    result = export.apply_export(plan, **args)
    manifest = json.loads(result.manifest.read_text(encoding="utf-8"))
    assert len(manifest["volumes"]) == 2
    separate = manifest["volumes"][-1]
    assert separate["volume"] is None and separate["label"] == supplement.label
    assert "別冊-合成別冊" in separate["file"] and "全01巻" in result.directory.name
    with ZipFile(result.directory / separate["file"]) as stream:
        assert stream.namelist() == ["page-0001.webp", "page-0002.webp"]
        assert all(stream.read(name) == b"synthetic page" for name in stream.namelist())
    assert export.apply_export(plan, **args).status == "already_generated"
    completion = WorkCompletion(work.work_key, catalog.path, watchlist, root, management,
                                root.parent / "crawl-status")
    paths = RecrawlPaths(catalog.path, watchlist, root, root.parent / "backup", completion.status, management)
    finalized = preview_finalization(completion, paths, mapping=draft)
    assert finalized.ready, finalized.blockers
    original_manifest = result.manifest.read_bytes()
    manifest["volumes"][-1]["label"] = "別の冊子"
    result.manifest.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    assert any("別冊" in issue for issue in preview_finalization(completion, paths, mapping=draft).blockers)
    result.manifest.write_bytes(original_manifest)
    assert originals == {path: path.read_bytes() for path in originals}

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog

    app = QApplication.instance() or QApplication([])
    dialog = WorkFinalizationDialog(work.work_key, catalog_path=catalog.path, watchlist_path=watchlist,
                                   library_root=root, management_root=management)
    deadline = monotonic() + 20
    while dialog.busy and monotonic() < deadline:
        app.processEvents()
        sleep(.01)
    assert not dialog.busy
    assert dialog.plan.ready and "別冊 合成別冊　統合" in dialog.preview.toPlainText()
    assert "第None巻" not in dialog.preview.toPlainText()
    dialog.reject()
    receipt = apply_finalization(completion, paths, preview_finalization(completion, paths))
    assert active_receipt(completion) == receipt
    assert WatchlistService(watchlist).read_document().is_archived(work.work_key)


def test_matching_stops_when_an_episode_overlaps_an_existing_volume(library):
    catalog, watchlist, root, work, _, add = library
    add(1, label="第29話")
    add(2, label="第30話")
    add(3, kind="book", label="第2巻")
    add(4, label="第31話")
    add(5, label="第32話")
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    draft, issues = match_reference(inventory, MappingDraft(), _split_reference(work))
    assert 2 in draft.unresolved_volumes
    assert any("重複" in issue for issue in issues)
    assert not build_plan(inventory, draft).ready


def test_mixed_product_block_does_not_hide_missing_exact_parts(library):
    catalog, watchlist, root, work, _, add = library
    reference = _split_reference(work)
    for index, label in enumerate(("第29話", "第30話(1)", "第30話②", "第31話", "第32話", "第33話"), 1):
        add(index, label=label)
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    rows = list(inventory.rows)
    rows[1] = replace(rows[1], source=replace(rows[1].source, site="piccoma", external_id="98:2"))
    inventory = replace(inventory, rows=tuple(rows))
    draft, _ = match_reference(inventory, MappingDraft(), reference)
    assert 2 in draft.unresolved_volumes and not build_plan(inventory, draft).ready


def test_invalid_crc_is_rejected_even_when_catalog_hash_matches(library):
    catalog, watchlist, root, work, _, add = library
    _, source, original = add(1, corrupt=True)
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    plan = build_plan(inventory, MappingDraft((Boundary(source.id, 1),), last_episode=source.id))
    assert plan.ready
    out = root.parent / "final"
    with pytest.raises(export.FinalizationError, match="CRC"):
        export.apply_export(
            plan, catalog=catalog.path, watchlist=watchlist, library=root,
            management=root.parent / "management", root=out,
        )
    assert not export.export_pending(root.parent / "management", work.work_key)
    assert not list(out.rglob("*.zip")) and original.is_file()


def test_catalog_lock_blocks_export_in_parallel(library):
    from concurrent.futures import ThreadPoolExecutor

    from screenshot_crawler.catalog.job_lock import CatalogJobLockError

    plan, args, _ = _export_fixture(library)
    with ThreadPoolExecutor(max_workers=1) as pool, CatalogService(args["catalog"]).job_lock():
        attempt = pool.submit(export.apply_export, plan, **args)
        with pytest.raises(CatalogJobLockError):
            attempt.result(timeout=10.0)


@pytest.mark.parametrize("site", ["piccoma", "piccoma_partial", "piccoma_custom", "piccoma_generic", "zeblack"])
def test_work_row_search_match_manual_override_and_export(library, monkeypatch, site):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from time import monotonic, sleep

    from PySide6.QtWidgets import QApplication, QMessageBox

    from screenshot_crawler.gui import work_finalization
    from screenshot_crawler.gui.main_window import MainWindow
    from screenshot_crawler.maintenance.volume_builder.piccoma_reference import ReferenceSearch
    from screenshot_crawler.management.inventory import InventoryService

    catalog, watchlist, root, work, _, add = library
    if site == "piccoma_custom":
        work = catalog.upsert_work(WorkInput(work.work_key, work.title, "合成原作者/合成漫画家", work.genre))
    if site == "zeblack":
        work = catalog.upsert_work(WorkInput(work.work_key, "〖Same Title〗", work.author, work.genre))
    for index, label in enumerate(("第29話", "第30話①", "第30話②", "第31話", "第32話", "第33話"), 1):
        if site == "piccoma_custom":
            label = label.replace("第", "拷問").replace("話", "")
        add(index, label=label, owner=work)
    protected = {
        file: file.read_bytes()
        for file in (catalog.path, watchlist, *root.rglob("*.zip"))
    }
    monkeypatch.chdir(root.parent.parent)
    reference = _split_reference(work, site)
    if site == "zeblack":
        reference = replace(reference, title="【Same Title】")
        reference = replace(reference, evidence_digest=reference.fingerprint())
    if site == "piccoma_generic":
        reference = make_reference(
            "98", (work.title, work.author, tuple(
                replace(episode, title=episode.title.replace("第", "航海").replace("話", ""))
                for episode in reference.episodes
            )), (work.title, reference.books),
        )
    if site == "piccoma_custom":
        reference = make_reference(
            "98", (work.title, "合成原作者 合成漫画家", tuple(
                replace(episode, title=episode.title.replace("第", "拷問").replace("話", ""))
                for episode in reference.episodes
            )), (work.title, reference.books),
        )
    if site == "piccoma_partial":
        reference = make_reference(
            "98", (work.title, work.author, reference.episodes),
            (work.title, (*reference.books, ReferenceBook("98:14", "第4巻", 4, "c4"))),
        )
    assert reference_from_data(reference.to_dict()) == reference

    async def fake_reference(*_args):
        return ReferenceSearch(reference, (), "tested")

    monkeypatch.setattr(work_finalization, "discover_reference", fake_reference)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    app = QApplication.instance() or QApplication([])
    window = MainWindow(
        catalog.path, watchlist, auto_load=False,
        management_path=root.parent / "management" / "manager.sqlite",
    )
    window.set_snapshot(InventoryService().load(catalog.path, watchlist))
    node = next(node for node in window.model._nodes.values() if node.kind == "work")
    action = next(
        entry for entry in window._archive_context_menu(window.model.index_for_node(node.node_id)).actions()
        if entry.objectName() == "finalize_work_action"
    )
    action.trigger()
    dialog = window._work_finalization_dialog

    def wait():
        deadline = monotonic() + 20
        while dialog.busy and monotonic() < deadline:
            app.processEvents()
            sleep(0.01)
        assert not dialog.busy, dialog.status.text()

    try:
        wait()
        dialog.search_button.click()
        wait()
        dialog.match_button.click()
        assert len(dialog.draft.boundaries) == 3
        if site == "piccoma_partial":
            assert "第4巻: 話一覧で巻区間を確認できない" in dialog.reference_summary.toPlainText()
            assert "第4巻: 話一覧で巻区間を確認できない" in dialog.preview.toPlainText()
            assert not dialog.draft.unresolved_volumes
        assert dialog.draft.last_episode == dialog.inventory.rows[-1].source.id
        assert dialog.draft.last_episode_is_auto and dialog.generate_button.isEnabled()
        dialog.table.selectRow(1)
        dialog.number.setValue(2)
        dialog.start_button.click()
        assert sum(boundary.basis == "manual" for boundary in dialog.draft.boundaries) == 1
        dialog.table.selectRow(5)
        dialog.end_button.click()
        assert dialog.generate_button.isEnabled()
        dialog.generate_button.click()
        wait()
        assert len(list((root.parent / "Books-finalized").rglob("*.zip"))) == 3
        assert all(file.read_bytes() == data for file, data in protected.items())
        archive = next(root.rglob("*.zip"))
        stamp = archive.stat()
        import os

        os.utime(archive, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 2_000_000_000))
        dialog.generate_button.click()
        wait()
        assert dialog.requires_reload and not dialog.generate_button.isEnabled()
    finally:
        window.close()
