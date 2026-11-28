import hashlib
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
    ItemInput,
    SourceInput,
    SourceTargetInput,
    WorkInput,
)
from screenshot_crawler.maintenance.volume_builder import export
from screenshot_crawler.maintenance.volume_builder.inventory import read_inventory
from screenshot_crawler.maintenance.volume_builder.matching import (
    chapter,
    match_reference,
    reference_from_data,
)
from screenshot_crawler.maintenance.volume_builder.planner import Boundary, MappingDraft, build_plan
from screenshot_crawler.maintenance.volume_builder.storage import load_draft, save_draft
from screenshot_crawler.site_adapters.piccoma.volume_mapping import (
    ReferenceBook,
    ReferenceEpisode,
    make_reference,
)
from screenshot_crawler.volume_reference import native_reference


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
    (("第29話", "第30話②", "第30話③", "第31話", "第32話", "第33話"), False),
    (("第29話", "第30話①", "第30話③", "第31話", "第32話", "第33話"), False),
    (("第29話", "第30話〜第31話", "第32話", "第33話"), False),
    (("第29話", "第30話", "第31話", "第30話", "第32話", "第33話"), False),
])
def test_cross_site_start_matches_only_the_unique_leading_part(library, labels, found):
    catalog, watchlist, root, work, _, add = library
    rows = [add(index, label=label) for index, label in enumerate(labels, 1)]
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    reference = _split_reference(work)
    draft, issues = match_reference(inventory, MappingDraft(), reference)
    matches = {item.volume: item.source_id for item in draft.boundaries}
    if found:
        assert matches[2] == rows[1][1].id
    else:
        assert 2 not in matches and 2 in draft.unresolved_volumes
        if any(chapter(label) and chapter(label).number == 30 for label in labels):
            assert any("第2巻" in issue and "開始話の候補（手動確認）" in issue for issue in issues)
    assert draft.last_episode is None and not build_plan(inventory, draft).ready


@pytest.mark.parametrize("label", [
    "番外編 第30話", "第30話 特典", "第30.5話", "第30巻", "第30話 11/27", "第30話～第31話",
])
def test_matcher_refuses_extras_ranges_dates_and_decimal_chapters(label):
    assert chapter(label) is None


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
def test_exact_product_uses_ids_and_blocks_a_partial_volume(library, site):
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
    )
    draft, issues = match_reference(inventory, MappingDraft(), reference)
    assert not issues and build_plan(inventory, draft).ready
    assert {boundary.basis for boundary in draft.boundaries} == {site}
    assert draft.last_episode == rows[-1].source.id and draft.last_episode_is_auto
    partial = replace(inventory, rows=(*rows[:2], *rows[3:]))
    draft, issues = match_reference(partial, MappingDraft(), reference)
    assert issues and draft.unresolved_volumes == (2,) and not build_plan(partial, draft).ready


def test_unnumbered_supplement_is_shown_and_cannot_leak_into_the_last_main_volume(library):
    catalog, watchlist, root, work, _, add = library
    title = "がっこうぐらし！"
    product = "15876"
    for index in range(1, 14):
        add(index)
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    episodes = tuple(
        ReferenceEpisode(f"{product}:{index}", f"合成第{index}話", index, True, True, f"episode-{index}")
        for index in range(1, 14)
    )
    books = tuple(
        ReferenceBook(f"{product}:b{index}", f"第{index}巻", index, f"c{index}")
        for index in range(1, 13)
    ) + (ReferenceBook(f"{product}:special", f"{title}～おたより～", None, "special"),)
    rows = tuple(
        replace(row, source=replace(row.source, site="piccoma", external_id=episode.external_id))
        for row, episode in zip(inventory.rows, episodes, strict=True)
    )
    inventory = replace(
        inventory, work=replace(work, title=title), rows=rows,
        piccoma_urls=(f"https://piccoma.com/web/viewer/{product}/1",),
    )
    reference = make_reference(product, (title, work.author, episodes), (title, books))
    assert reference.to_dict()["ranges"][-1]["label"] == f"{title}～おたより～"
    draft, issues = match_reference(inventory, MappingDraft(), reference)
    assert issues and draft.last_episode == rows[11].source.id
    assert draft.separate_sources == (rows[12].source.id,)
    assert not build_plan(inventory, replace(draft, last_episode=rows[12].source.id)).ready
    plan = build_plan(inventory, replace(draft, excluded=draft.separate_sources))
    assert plan.ready and plan.volumes[-1].number == 12
    assert plan.omissions == (rows[12],)
    directory = root.parent / "management"
    token = save_draft(directory, inventory, draft, None)
    assert load_draft(directory, inventory) == (draft, "", token)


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


@pytest.mark.parametrize("site", ["piccoma", "zeblack"])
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
    for index, label in enumerate(("第29話", "第30話①", "第30話②", "第31話", "第32話", "第33話"), 1):
        add(index, label=label)
    protected = {
        file: file.read_bytes()
        for file in (catalog.path, watchlist, *root.rglob("*.zip"))
    }
    monkeypatch.chdir(root.parent.parent)
    reference = _split_reference(work, site)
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
        assert not dialog.generate_button.isEnabled()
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
