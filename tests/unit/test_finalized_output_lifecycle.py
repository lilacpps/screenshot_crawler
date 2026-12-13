"""Completed output names and regeneration after manual backup moves."""

import json
import shutil
from dataclasses import replace

import pytest

from screenshot_crawler.maintenance.volume_builder import export, output_naming
from screenshot_crawler.maintenance.volume_builder.inventory import read_inventory
from screenshot_crawler.maintenance.volume_builder.planner import (
    MappingDraft,
    OutputNaming,
    build_plan,
)
from screenshot_crawler.maintenance.volume_builder.storage import load_draft, save_draft
from tests.unit.test_frontmatter_mapping import multi_volume, product, reference
from tests.unit.test_volume_builder import library as volume_library

library = volume_library


def naming(completed=True):
    return OutputNaming("Same Title", "Public Writer", 3, completed,
                        "https://bookwalker.jp/series/900/list/", "public-proof")


def prepared(library):
    catalog, watchlist, root, work, _, add = library
    for volume in (1, 2, 3):
        add(volume, kind="book", label=f"第{volume}巻")
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    plan = build_plan(inventory, MappingDraft())
    args = {"catalog": catalog.path, "watchlist": watchlist, "library": root,
            "management": root.parent / "management", "root": root.parent / "final"}
    return plan, args


def contents(path):
    return {file.name: file.read_bytes() for file in path.iterdir()}


@pytest.mark.parametrize("completed", [True, False])
def test_public_name_and_completion_toggle_survive_save(library, completed):
    plan, args = prepared(library)
    draft = replace(plan.draft, output_naming=naming(completed))
    save_draft(args["management"], plan.inventory, draft, None)
    restored, warning, _ = load_draft(args["management"], plan.inventory)
    assert not warning and restored == draft
    result = export.apply_export(build_plan(plan.inventory, restored), **args)
    assert result.directory.name == "Same Title_Public Writer_全03巻" + ("(完結)" if completed else "")
    assert sorted(path.name for path in result.directory.iterdir()) == [
        f"Same Title-第0{volume}巻-Writer.zip" for volume in (1, 2, 3)
    ]  # Folder bibliographic choices do not change the ZIP contract.
    assert export.apply_export(build_plan(plan.inventory, restored), **args).status == "already_generated"
    from screenshot_crawler.maintenance.work_completion import WorkCompletion
    from screenshot_crawler.maintenance.work_finalize import (
        generation_manifest,
        verify_generated_output,
    )
    completion = WorkCompletion(plan.inventory.work.work_key, args["catalog"], args["watchlist"], args["library"],
                                args["management"], args["library"].parent / "crawl-status")
    assert verify_generated_output(completion, generation_manifest(completion)) == result.directory


@pytest.mark.parametrize("count,expected", [(1, "全01巻"), (4, "全04巻"), (12, "全12巻"), (100, "全100巻")])
def test_folder_volume_count_uses_actual_volumes_and_minimum_two_digits(library, count, expected):
    plan, args = prepared(library)
    public = replace(naming(), volume_count=count)
    plan = replace(plan, draft=replace(plan.draft, output_naming=public),
                   volumes=tuple(replace(plan.volumes[0], number=number) for number in range(1, count + 1)))
    destination, _ = export.output_names(plan, args["root"])
    assert destination.name == f"Same Title_Public Writer_{expected}(完結)"


@pytest.mark.parametrize("state", ["present", "moved", "root_moved", "restored", "deleted"])
def test_regeneration_keeps_previous_record_and_external_backup(library, state, tmp_path):
    plan, args = prepared(library)
    first = export.apply_export(plan, **args)
    old_manifest = first.manifest.read_bytes()
    snapshot = contents(first.directory)
    external = tmp_path / "external-backup"
    if state == "moved":
        first.directory.rename(external)
    elif state == "root_moved":
        args["root"].rename(external)
    elif state == "restored":
        first.directory.rename(external)
        shutil.copytree(external, first.directory)
    elif state == "deleted":
        shutil.rmtree(first.directory)
    changed = build_plan(plan.inventory, replace(plan.draft, output_naming=naming()))
    with pytest.raises(export.FinalizationError, match="承認"):
        export.apply_export(changed, **args)
    assert first.manifest.read_bytes() == old_manifest
    result = export.apply_export(changed, **args, replace_existing=True)
    assert result.status == "generated"
    assert contents(result.directory) == snapshot
    assert not first.directory.exists()
    history, = (args["management"] / "finalization_history" / first.manifest.stem).glob("*.json")
    assert history.read_bytes() == old_manifest
    record = json.loads(result.manifest.read_text(encoding="utf-8"))
    if state in {"present", "restored"}:
        assert contents(type(first.directory)(record["previous_directory"])) == snapshot
    else:
        assert record["previous_directory"] is None
    if state in {"moved", "restored"}:
        assert contents(external) == snapshot
    elif state == "root_moved":
        assert contents(external / first.directory.relative_to(args["root"])) == snapshot


@pytest.mark.parametrize("moved", [False, True])
@pytest.mark.parametrize("fault", ["manifest", "crash"])
def test_named_regeneration_rollback_restores_original_path(library, monkeypatch, tmp_path, moved, fault):
    plan, args = prepared(library)
    first = export.apply_export(plan, **args)
    original_record = first.manifest.read_bytes()
    snapshot = contents(first.directory)
    external = tmp_path / "external"
    if moved:
        first.directory.rename(external)
    changed = build_plan(plan.inventory, replace(plan.draft, output_naming=naming()))
    real_write = export.write_json
    def fail(path, value):
        if path == first.manifest:
            if fault == "crash":
                raise KeyboardInterrupt
            raise OSError("synthetic publication failure")
        return real_write(path, value)
    with monkeypatch.context() as patch:
        patch.setattr(export, "write_json", fail)
        with pytest.raises(KeyboardInterrupt if fault == "crash" else OSError):
            export.apply_export(changed, **args, replace_existing=True)
    if fault == "crash":
        export.recover_export(plan.inventory.work.work_key, **args)
    assert first.manifest.read_bytes() == original_record
    assert contents(external if moved else first.directory) == snapshot
    assert not export.output_names(changed, args["root"])[0].exists()
    assert export.apply_export(changed, **args, replace_existing=True).status == "generated"


@pytest.mark.parametrize("fault", ["collision", "changed_old", "confirmation_changed", "incomplete_volumes"])
def test_named_generation_rejects_unowned_or_changed_evidence(library, fault):
    plan, args = prepared(library)
    first = export.apply_export(plan, **args)
    old_record = first.manifest.read_bytes()
    changed = build_plan(plan.inventory, replace(plan.draft, output_naming=naming()))
    target = export.output_names(changed, args["root"])[0]
    extra = {}
    if fault == "collision":
        target.mkdir()
        (target / "keep.txt").write_text("unrelated", encoding="utf-8")
    elif fault == "changed_old":
        next(first.directory.glob("*.zip")).write_bytes(b"modified")
    elif fault == "confirmation_changed":
        extra["expected_generation"] = "another-generation"
    else:
        changed = build_plan(plan.inventory, replace(plan.draft, output_naming=replace(naming(), volume_count=4)))
    with pytest.raises(export.FinalizationError):
        export.apply_export(changed, **args, replace_existing=True, **extra)
    assert first.manifest.read_bytes() == old_record
    if fault == "collision":
        assert (target / "keep.txt").read_text(encoding="utf-8") == "unrelated"


def test_moved_output_can_regenerate_with_original_name(library):
    plan, args = prepared(library)
    first = export.apply_export(plan, **args)
    backup = first.directory.with_name("manual-backup")
    first.directory.rename(backup)
    snapshot = contents(backup)
    with pytest.raises(export.FinalizationError, match="承認"):
        export.apply_export(plan, **args)
    result = export.apply_export(plan, **args, replace_existing=True)
    assert result.directory == first.directory
    assert contents(backup) == contents(result.directory) == snapshot


def test_named_publish_collision_preserves_other_folder_and_restores_old(library, monkeypatch):
    plan, args = prepared(library)
    first = export.apply_export(plan, **args)
    snapshot, record = contents(first.directory), first.manifest.read_bytes()
    changed = build_plan(plan.inventory, replace(plan.draft, output_naming=naming()))
    destination, _ = export.output_names(changed, args["root"])
    rename = export._rename
    def concurrent(source, target):
        if source.name.startswith(".building-"):
            destination.mkdir()
            (destination / "foreign.txt").write_text("foreign", encoding="utf-8")
        return rename(source, target)
    monkeypatch.setattr(export, "_rename", concurrent)
    with pytest.raises(export.FinalizationError, match="既に存在"):
        export.apply_export(changed, **args, replace_existing=True)
    assert contents(first.directory) == snapshot
    assert first.manifest.read_bytes() == record
    assert (destination / "foreign.txt").read_text(encoding="utf-8") == "foreign"
    assert not export.export_pending(args["management"], plan.inventory.work.work_key)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["normal", "gap", "duplicate", "unknown", "author_missing", "temporary_free"])
async def test_name_reads_public_numbered_main_volumes_only(monkeypatch, case):
    products = (product(1), product(2), product(3), replace(product(4), special=True))
    if case == "gap":
        products = (product(1), product(3))
    elif case == "duplicate":
        products = (product(1), replace(product(2), title="Same Title 1"))
    elif case == "unknown":
        products = (replace(product(1), title="Unknown number"),)
    elif case == "temporary_free":
        products += (replace(product(7), title='Same Title【期間限定無料】 1'),)
    async def read(*_args, **_kwargs):
        return reference(*products)
    async def authors(*_args, **_kwargs):
        return {product(1).external_id: None if case == "author_missing" else "Public Writer"}
    monkeypatch.setattr(output_naming, "read_mapping_reference", read)
    monkeypatch.setattr(output_naming, "read_mapping_authors", authors)
    request = output_naming.read_output_naming(
        None, None, catalog=None, watchlist=None, runtime=None, url="", check=lambda: None, progress=lambda _: None,
    )
    if case == "normal":
        result = await request
        assert result.author == "Public Writer" and result.volume_count == 3
        assert result.completed is True and result.source_url == reference().url
    else:
        with pytest.raises(export.FinalizationError):
            await request


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["normal", "incomplete", "stale", "foreign", "changed"])
async def test_folder_count_accepts_only_complete_current_reviewed_upper_lower_mapping(
    library, monkeypatch, case,
):
    from screenshot_crawler.maintenance.volume_builder.frontmatter import (
        load_frontmatter_state,
        update_mappings,
    )
    from screenshot_crawler.maintenance.volume_builder.frontmatter_reference import (
        confirmed_product,
    )

    plan, root, args, _, _ = multi_volume(library)
    plan = build_plan(plan.inventory, replace(plan.draft, boundaries=plan.draft.boundaries[:2]))
    upper, lower = replace(product(1), title="Same Title 上"), replace(product(2), title="Same Title 下")
    ref = reference(lower, upper, replace(product(9), special=True))
    entries = {number: confirmed_product(plan.inventory, ref, number, item, "Public Writer", "Reviewed",
                                         allow_volume_override=True)
               for number, item in ((1, upper), (2, lower))}
    if case == "incomplete":
        del entries[2]
    elif case == "stale":
        entries[2]["series_digest"] = "old-listing"
    elif case == "foreign":
        entries[2]["series_url"] = "https://bookwalker.jp/series/999/list/"
    update_mappings(root, plan, entries, load_frontmatter_state(root, plan.inventory)[1])
    calls = []
    async def read(*_args, **_kwargs):
        return ref
    async def authors(_root, _reference, selections, **_kwargs):
        calls.append(selections)
        if case == "changed":
            swapped = {number: confirmed_product(plan.inventory, ref, number, item, "Public Writer", "Changed",
                                                 allow_volume_override=True)
                       for number, item in ((1, lower), (2, upper))}
            update_mappings(root, plan, swapped, load_frontmatter_state(root, plan.inventory)[1])
        return {upper.external_id: "Public Writer"}
    monkeypatch.setattr(output_naming, "read_mapping_reference", read)
    monkeypatch.setattr(output_naming, "read_mapping_authors", authors)
    request = output_naming.read_output_naming(
        root, plan, catalog=args["catalog"], watchlist=None, runtime=args["runtime"], url=ref.url,
        check=lambda: None, progress=lambda _: None,
    )
    if case == "normal":
        result = await request
        assert result.volume_count == 2 and result.author == "Public Writer"
        assert calls == [{1: upper.external_id}]  # Upper is not the first listing row.
        draft = replace(plan.draft, output_naming=result)
        save_draft(root, plan.inventory, draft, load_draft(root, plan.inventory)[2])
        assert load_draft(root, plan.inventory)[0] == draft
        assert "全02巻" in export.output_names(build_plan(plan.inventory, draft), root.parent / "final")[0].name
    else:
        with pytest.raises(export.FinalizationError, match="手動指定"):
            await request
        assert calls == ([{1: upper.external_id}] if case == "changed" else [])


@pytest.mark.asyncio
@pytest.mark.parametrize('case', [
    'normal', 'multiple_free', 'new_volume', 'fractional_volume', 'orphan_free', 'other_title',
    'other_edition', 'unknown_free_marker', 'free_selected', 'incomplete', 'stale',
    'duplicate_counterpart', 'changed',
])
async def test_folder_count_deduplicates_only_explicit_free_editions_of_reviewed_products(
    library, monkeypatch, case,
):
    from screenshot_crawler.maintenance.volume_builder.frontmatter import (
        load_frontmatter_state,
        update_mappings,
    )
    from screenshot_crawler.maintenance.volume_builder.frontmatter_reference import (
        confirmed_product,
    )

    plan, root, args, _, _ = multi_volume(library)
    regular = [product(number) for number in (1, 2, 3)]
    free = replace(product(7), title='Same Title【期間限定無料】 1')
    extras = []
    if case == 'multiple_free':
        extras = [replace(product(8), title='Same Title【期間限定無料】  1')]
    elif case == 'new_volume':
        extras = [product(4)]
    elif case == 'fractional_volume':
        extras = [replace(product(8), title='Same Title 7.5')]
    elif case == 'orphan_free':
        free = replace(free, title='Same Title【期間限定無料】 4')
    elif case == 'other_title':
        free = replace(free, title='Other Title【期間限定無料】 1')
    elif case == 'other_edition':
        free = replace(free, title='Same Title【特装版】【期間限定無料】 1')
    elif case == 'unknown_free_marker':
        free = replace(free, title='Same Title【無料】 1')
    elif case == 'duplicate_counterpart':
        regular[1] = replace(regular[1], title='Same Title 1')
    ref = reference(free, *reversed(regular), *extras)
    entries = {number: confirmed_product(plan.inventory, ref, number, item, 'Public Writer', 'Reviewed',
                                         allow_volume_override=True)
               for number, item in enumerate(regular, 1)}
    if case == 'free_selected':
        entries[1] = confirmed_product(plan.inventory, ref, 1, free, 'Public Writer', 'Reviewed')
    elif case == 'incomplete':
        del entries[3]
    elif case == 'stale':
        entries[3]['series_digest'] = 'old'
    update_mappings(root, plan, entries, load_frontmatter_state(root, plan.inventory)[1])
    calls = []

    async def authors(_root, _reference, selections, **_kwargs):
        calls.append(selections)
        if case == 'changed':
            changed = confirmed_product(plan.inventory, ref, 1, free, 'Public Writer', 'Changed')
            update_mappings(root, plan, {1: changed}, load_frontmatter_state(root, plan.inventory)[1])
        return {regular[0].external_id: 'Public Writer'}

    monkeypatch.setattr(output_naming, 'read_mapping_authors', authors)
    request = output_naming.read_output_naming(
        root, plan, catalog=args['catalog'], watchlist=None, runtime=args['runtime'], url=ref.url,
        check=lambda: None, progress=lambda _: None, reference=ref,
    )
    if case in {'normal', 'multiple_free'}:
        result = await request
        assert result.volume_count == 3 and result.author == 'Public Writer'
        named = build_plan(plan.inventory, replace(plan.draft, output_naming=result))
        assert export.output_names(named, root.parent / 'final')[0].name == 'Same Title_Public Writer_全03巻(完結)'
    else:
        with pytest.raises(export.FinalizationError, match='手動指定'):
            await request
    assert calls == ([{1: regular[0].external_id}] if case in {'normal', 'multiple_free', 'changed'} else [])


def test_folder_name_gui_uses_public_metadata_and_saves_checkbox(library, monkeypatch):
    from time import monotonic, sleep

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

    from screenshot_crawler.gui import work_finalization as gui

    plan, args = prepared(library)
    first = export.apply_export(plan, **args)
    app = QApplication.instance() or QApplication([])
    def opened():
        return gui.WorkFinalizationDialog(
            plan.inventory.work.work_key, catalog_path=args["catalog"], watchlist_path=args["watchlist"],
            library_root=args["library"], management_root=args["management"], output_root=args["root"],
        )
    def wait(dialog):
        deadline = monotonic() + 20
        while dialog.busy and monotonic() < deadline:
            app.processEvents()
            sleep(.01)
        app.processEvents()
        assert not dialog.busy, dialog.status.text()
    dialog = opened()
    wait(dialog)
    async def public(*_args, **_kwargs):
        return naming()
    monkeypatch.setattr(gui, "read_output_naming", public)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_args, **_kwargs: (naming().source_url, True))
    dialog.naming_button.click()
    wait(dialog)
    assert "Same Title_Public Writer_全03巻(完結)" in dialog.naming_preview.text()
    dialog.naming_completed.setChecked(False)
    assert "(完結)" not in dialog.naming_preview.text()
    dialog.save_button.click()
    wait(dialog)
    dialog.reject()
    reopened = opened()
    wait(reopened)
    assert reopened.draft.output_naming == naming(False)
    assert not reopened.naming_completed.isChecked()
    first.directory.rename(first.directory.with_name("external-backup"))
    questions, calls = [], []
    def question(*args):
        questions.append(args[2])
        return QMessageBox.StandardButton.Yes
    def generate(_plan, **kwargs):
        calls.append(kwargs)
        return export.ExportResult(export.output_names(_plan, args["root"])[0], first.manifest, "generated")
    monkeypatch.setattr(QMessageBox, "question", question)
    monkeypatch.setattr(gui, "apply_export", generate)
    reopened._confirm_generation(reopened.plan)
    wait(reopened)
    assert "移動済みまたは不在" in questions[0] and "履歴として保持" in questions[0]
    assert calls[0]["replace_existing"] is True
    assert calls[0]["expected_generation"] == json.loads(first.manifest.read_text(encoding="utf-8"))["operation"]
    reopened.reject()


@pytest.mark.parametrize("automatic", [False, True])
@pytest.mark.parametrize("conflict", [False, True])
def test_folder_name_default_and_generation_save_without_false_stale(library, monkeypatch, automatic, conflict):
    from time import monotonic, sleep

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

    from screenshot_crawler.gui import work_finalization as gui

    plan, args = prepared(library)
    save_draft(args["management"], plan.inventory, plan.draft, None)
    calls = []
    async def public(*_args, **kwargs):
        calls.append(kwargs["url"])
        return naming()
    monkeypatch.setattr(gui, "read_output_naming", public)
    if automatic:
        monkeypatch.setattr(gui.WorkFinalizationDialog, "_output_name_url", lambda _self: naming().source_url)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_args, **_kwargs: (naming().source_url, True))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    app = QApplication.instance() or QApplication([])
    dialog = gui.WorkFinalizationDialog(
        plan.inventory.work.work_key, catalog_path=args["catalog"], watchlist_path=args["watchlist"],
        library_root=args["library"], management_root=args["management"], output_root=args["root"],
    )
    def wait():
        deadline = monotonic() + 20
        while dialog.busy and monotonic() < deadline:
            app.processEvents()
            sleep(.01)
        app.processEvents()
        assert not dialog.busy, dialog.status.text()
    wait()
    if automatic:
        assert dialog.draft.output_naming == naming() and not dialog.dirty
        assert load_draft(args["management"], plan.inventory)[0].output_naming == naming()
    else:
        assert not calls
        dialog.naming_button.click()
        wait()
    assert calls == [naming().source_url]
    dialog.naming_completed.setChecked(False)
    dialog.use_frontmatter.setChecked(True)
    if conflict:
        stored, _, token = load_draft(args["management"], plan.inventory)
        save_draft(args["management"], plan.inventory, replace(stored, last_episode_is_auto=True), token)
    dialog.generate_button.click()
    wait()
    record = export.work_file(args["management"], "finalization", plan.inventory.work.work_key)
    if conflict:
        assert not record.exists()
        assert "別の画面" in dialog.status.text()
        assert load_draft(args["management"], plan.inventory)[0].last_episode_is_auto
        dialog.draft = dialog.saved_draft  # discard the synthetic unsaved UI change on close
    else:
        assert record.exists(), dialog.status.text()
        assert load_draft(args["management"], plan.inventory)[0].output_naming == naming(False)
        assert not dialog.requires_reload and not dialog.dirty
        data = json.loads(record.read_text(encoding="utf-8"))
        assert "frontmatter" in data
        assert type(args["root"])(data["output"]).name == "Same Title_Public Writer_全03巻"
    dialog.reject()


@pytest.mark.asyncio
async def test_folder_name_reuses_reviewed_listing_and_author_without_network(library, monkeypatch):
    plan, root, args, watchlist, _ = multi_volume(library)
    async def unexpected(*_args, **_kwargs):
        raise AssertionError("Reviewed bibliography must not be fetched again")
    monkeypatch.setattr(output_naming, "read_mapping_reference", unexpected)
    monkeypatch.setattr(output_naming, "read_mapping_authors", unexpected)
    result = await output_naming.read_output_naming(
        root, plan, catalog=args["catalog"], watchlist=watchlist, runtime=args["runtime"],
        url=reference().url, check=lambda: None, progress=lambda _: None,
        reference=reference(), authors={product(1).external_id: "Writer"},
    )
    assert result.author == "Writer" and result.volume_count == 3


@pytest.mark.parametrize("source", ["registered", "mapping", "ambiguous", "existing", "missing"])
def test_default_folder_name_source_is_unique_and_preserves_existing(library, monkeypatch, source):
    from types import SimpleNamespace

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog
    from screenshot_crawler.maintenance.volume_builder import frontmatter_reference
    from screenshot_crawler.maintenance.volume_builder.frontmatter import (
        load_frontmatter_state,
        update_mappings,
    )

    plan, root, _, watchlist, _ = multi_volume(library)
    urls = () if source in {"mapping", "missing"} else (reference().url,)
    if source == "ambiguous":
        urls += ("https://bookwalker.jp/series/901/list/",)
    monkeypatch.setattr(frontmatter_reference, "registered_series", lambda *_args: urls)
    if source == "mapping":
        entry = frontmatter_reference.confirmed_product(
            plan.inventory, reference(), 1, product(1), "Writer", "Reviewed",
        )
        update_mappings(root, plan, {1: entry}, load_frontmatter_state(root, plan.inventory)[1])
    draft = replace(plan.draft, output_naming=naming()) if source == "existing" else plan.draft
    owner = SimpleNamespace(draft=draft, plan=plan, management_root=root, inventory=plan.inventory,
                            watchlist_path=watchlist, work_key=plan.inventory.work.work_key)
    assert WorkFinalizationDialog._output_name_url(owner) == (
        "" if source in {"ambiguous", "missing"} else reference().url
    )
