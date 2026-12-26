"""Artificial all-volume review, atomic reassignment, and serial preparation."""

import json
from contextlib import asynccontextmanager
from dataclasses import replace

import pytest
from PIL import Image

from screenshot_crawler.catalog import WorkInput
from screenshot_crawler.core.errors import AccessStopError
from screenshot_crawler.maintenance.volume_builder import frontmatter_bookwalker as preparation
from screenshot_crawler.maintenance.volume_builder import frontmatter_mapping as mapping
from screenshot_crawler.maintenance.volume_builder import frontmatter_reference as reference_module
from screenshot_crawler.maintenance.volume_builder.frontmatter import (
    confirm_bookwalker_mapping,
    load_frontmatter_state,
    load_material,
    update_mappings,
)
from screenshot_crawler.maintenance.volume_builder.frontmatter_bookwalker import (
    VolumePreparation,
    VolumePreparationResult,
)
from screenshot_crawler.maintenance.volume_builder.frontmatter_reference import SeriesReference
from screenshot_crawler.maintenance.volume_builder.inventory import (
    FinalizationCancelled,
    FinalizationError,
    read_inventory,
)
from screenshot_crawler.maintenance.volume_builder.planner import Boundary, MappingDraft, build_plan
from screenshot_crawler.maintenance.volume_builder.storage import save_draft
from screenshot_crawler.site_adapters.bookwalker.discovery import BookWalkerListedProduct
from screenshot_crawler.site_adapters.bookwalker.work_search import (
    SearchPage,
    WorkCandidate,
    exact_candidate,
)
from tests.unit.test_volume_builder import library as volume_library

library = volume_library


@pytest.mark.parametrize('case', ['exact', 'author_missing', 'author_mismatch', 'genre_missing',
                                 'genre_mismatch', 'edition', 'partial', 'ambiguous', 'unknown_competitor'])
def test_bookwalker_search_auto_selection_requires_complete_exact_metadata(case):
    from types import SimpleNamespace
    candidate = WorkCandidate(product(1).url, 'Same Title（Test Label）', 'Writer', 'マンガ', 'Test Label')
    work = SimpleNamespace(title='Ｓａｍｅ Title', author='Writer', genre='漫画')
    if case == 'author_missing':
        work.author = None
    elif case == 'author_mismatch':
        work.author = 'Other'
    elif case == 'genre_missing':
        work.genre = None
    elif case == 'genre_mismatch':
        work.genre = '小説'
    elif case == 'edition':
        candidate = replace(candidate, title='Same Title 新装版（Test Label）')
    candidates = (candidate, replace(candidate, url=product(2).url)) if case == 'ambiguous' else (candidate,)
    if case == 'unknown_competitor':
        candidates += (replace(candidate, url=product(2).url, author=None),)
    assert exact_candidate(SearchPage(candidates, case != 'partial'), work) == (candidate if case == 'exact' else None)


def product(number, *, actual=None, special=False):
    identity = f"00000000-0000-4000-8000-{number:012d}"
    return BookWalkerListedProduct(identity, f"https://bookwalker.jp/de{identity}/",
                                   f"Same Title {number if actual is None else actual}", special)


def reference(*products):
    return SeriesReference("https://bookwalker.jp/series/900/list/", "Same Title", "listing-proof",
                           tuple(products or (product(3), product(2), product(1))), False)


def multi_volume(library):
    catalog, watchlist, root, work, _, add = library
    sources = [add(number)[1] for number in (1, 2, 3)]
    inventory = read_inventory(catalog.path, watchlist, root, work.work_key)
    draft = MappingDraft(tuple(Boundary(source.id, number) for number, source in enumerate(sources, 1)),
                         last_episode=sources[-1].id)
    plan = build_plan(inventory, draft)
    management = root.parent / "management"
    save_draft(management, inventory, draft, None)
    runtime = root.parent / "runtime.yaml"
    runtime.write_text("sites:\n  bookwalker:\n    inter_candidate_delay_ms: 0\n")
    return plan, management, {"catalog": catalog.path, "runtime": runtime}, watchlist, root


def confirmed(plan, root, numbers=(1, 2, 3)):
    _, token, _ = load_frontmatter_state(root, plan.inventory)
    update_mappings(root, plan, {number: confirm_bookwalker_mapping(
        volume=number, product_id=product(number).external_id, url=product(number).url,
        title=product(number).title, confirmation_note="Synthetic reviewed assignment",
    ) for number in numbers}, token)


@pytest.fixture
def public_metadata(monkeypatch):
    calls = []

    class Session:
        async def observe(self, operation):
            return await operation(None)

    @asynccontextmanager
    async def session(*_args):
        yield Session()

    async def author(_self, _page, item):
        calls.append(item.external_id)
        return "Writer"

    monkeypatch.setattr(mapping, "public_reference_session", session)
    monkeypatch.setattr(reference_module, "public_reference_session", session)
    monkeypatch.setattr(mapping.BookWalkerDiscoveryAdapter, "preview_frontmatter_author", author)
    return calls


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['auto', 'ambiguous', 'empty', 'partial', 'saved', 'registered',
                                 'conflict', 'manual', 'missing_product', 'cancel', 'access'])
async def test_series_lookup_precedence_review_and_no_writes(library, public_metadata, monkeypatch, mode):
    plan, root, args, watchlist, _ = multi_volume(library)
    candidate = WorkCandidate(product(1).url, 'Same Title', 'Writer', 'マンガ')
    events = []
    monkeypatch.setattr(mapping, 'registered_series', lambda *_args: (
        (reference().url,) if mode == 'registered' else
        (reference().url, 'https://bookwalker.jp/series/901/list/') if mode == 'conflict' else ()
    ))
    if mode == 'saved':
        update_mappings(root, plan, {1: confirm_bookwalker_mapping(
            volume=1, product_id=product(1).external_id, url=product(1).url,
            title=product(1).title, confirmation_note='Synthetic review', series_url=reference().url,
        )}, None)
    before = load_frontmatter_state(root, plan.inventory)[0]
    before_inputs = args['catalog'].read_bytes(), watchlist.read_bytes()

    async def search(_page, _title):
        events.append('search')
        if mode == 'access':
            raise AccessStopError(reason='http_429', site='bookwalker', url=candidate.url)
        candidates = () if mode == 'empty' else (candidate, replace(candidate, url=product(2).url)) if mode == 'ambiguous' else (candidate,)
        return SearchPage(candidates, mode != 'partial')

    async def series(_page, selected):
        events.append(('product', selected.url))
        return reference().url

    async def listing(_self, _page, _target):
        from types import SimpleNamespace
        events.append('listing')
        return SimpleNamespace(digest='listing-proof'), (() if mode == 'missing_product' else reference().products), 'Same Title'

    monkeypatch.setattr(mapping, 'search_works', search)
    monkeypatch.setattr(mapping, 'candidate_series_url', series)
    monkeypatch.setattr(reference_module.BookWalkerDiscoveryAdapter, 'preview_frontmatter_series', listing)

    def check():
        if mode == 'cancel' and events:
            raise FinalizationCancelled('Synthetic cancellation')

    async def lookup():
        return await mapping.find_mapping_reference(root, plan, watchlist=watchlist, check=check,
                                                    candidate=candidate if mode == 'manual' else None, **args)
    if mode in {'missing_product', 'cancel', 'access'}:
        with pytest.raises((FinalizationError, AccessStopError)):
            await lookup()
    else:
        result = await lookup()
        assert bool(result.reference) == (mode in {'auto', 'saved', 'registered', 'manual'})
        assert len(result.candidates) == (2 if mode == 'ambiguous' else 1 if mode == 'partial' else 0)
    if mode in {'saved', 'registered'}:
        assert events == ['listing']
    elif mode == 'conflict':
        assert not events
    elif mode == 'manual':
        assert events == [('product', candidate.url), 'listing']
    assert load_frontmatter_state(root, plan.inventory)[0] == before
    assert (args['catalog'].read_bytes(), watchlist.read_bytes()) == before_inputs


@pytest.mark.parametrize('mode', ['auto', 'choose', 'empty', 'error', 'stale'])
def test_search_gui_loads_candidates_without_confirming_or_capturing(library, monkeypatch, mode):
    from time import monotonic, sleep

    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication

    from screenshot_crawler.gui import bookwalker_frontmatter as gui
    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog, _Worker

    plan, root, args, watchlist, library_root = multi_volume(library)
    app = QApplication.instance() or QApplication([])
    owner = WorkFinalizationDialog(plan.inventory.work.work_key, catalog_path=args['catalog'],
                                   watchlist_path=watchlist, library_root=library_root,
                                   management_root=root, runtime_path=args['runtime'])

    def wait(dialog):
        deadline = monotonic() + 20
        while dialog.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(.01)
        app.processEvents()
        assert dialog.worker is None, dialog.status.text()

    wait(owner)
    dialog = gui.BookWalkerPreparationDialog(owner, _Worker)
    wait(dialog)
    calls = []
    candidate = WorkCandidate(product(1).url, 'Same Title', None, 'マンガ')

    async def find(*_args, **kwargs):
        calls.append(kwargs)
        if mode == 'error':
            raise FinalizationError('Synthetic search failure; URL can be entered manually')
        if mode == 'stale':
            catalog = library[0]
            catalog.upsert_work(WorkInput(plan.inventory.work.work_key, 'Changed Title', 'Writer', '漫画'))
        if mode in {'auto', 'stale'} or kwargs.get('candidate'):
            return mapping.SeriesSearch(reference(), message='Synthetic URL found')
        return mapping.SeriesSearch(None, (candidate,) if mode == 'choose' else (), 'Synthetic manual fallback')

    monkeypatch.setattr(gui, 'find_mapping_reference', find)
    dialog.fetch_button.click()  # Blank URL starts lookup automatically.
    wait(dialog)
    assert len(calls) == 1 and not calls[0]['search_only']
    if mode == 'choose':
        assert dialog.candidate_combo.count() == 2 and not dialog.candidate_button.isEnabled()
        assert dialog.reference is None
        dialog.candidate_combo.setCurrentIndex(1)
        assert dialog.candidate_button.isEnabled()
        dialog.candidate_button.click()
        wait(dialog)
        assert calls[-1]['candidate'] == candidate
    if mode in {'auto', 'choose'}:
        assert dialog.series_url.text() == reference().url
        assert dialog.save_button.isEnabled() and not dialog.prepare_button.isEnabled()
    else:
        assert not dialog.series_url.text() and dialog.reference is None
        assert not dialog.save_button.isEnabled() and not dialog.prepare_button.isEnabled()
        assert dialog.series_url.isEnabled() and dialog.fetch_button.isEnabled()
        assert ('再読込' in dialog.status.text()) == (mode == 'stale')
    assert load_frontmatter_state(root, plan.inventory)[0] is None
    dialog.reject()
    owner.reject()


@pytest.mark.parametrize("bracketed", [False, True])
def test_all_volume_inference_is_number_based_and_preserves_manual_mapping(library, bracketed):
    plan, root, _, _, _ = multi_volume(library)
    ref = reference(product(3), product(22, actual=2), product(1), product(2), product(9, actual=1, special=True))
    if bracketed:
        # Release order is not a volume number; volume 11 must never become volume 1.
        ref = replace(ref, title="【架空作品】", products=tuple(
            replace(item, title=item.title.replace("Same Title", "【架空作品】"))
            for item in (product(11), product(12), *ref.products)
        ))
    proposals = mapping.propose_mappings(plan, None, ref)
    assert [(row.number, row.status) for row in proposals] == [(1, "suggested"), (2, "ambiguous"), (3, "suggested")]
    assert proposals[0].product_id == product(1).external_id and proposals[1].product_id is None
    confirmed(plan, root, (1,))
    state = load_frontmatter_state(root, plan.inventory)[0]
    assert mapping.propose_mappings(plan, state, ref)[0].status == "confirmed"
    without_one = reference(product(2), product(3))
    assert mapping.propose_mappings(plan, state, without_one)[0].status == "missing"


@pytest.mark.asyncio
@pytest.mark.parametrize("unnumbered", [False, True])
async def test_manual_number_override_and_atomic_swap_require_review(library, public_metadata, unnumbered):
    plan, root, args, _, _ = multi_volume(library)
    ref = reference(replace(product(2), title="Same Title 下"),
                    replace(product(1), title="Same Title 上")) if unnumbered else reference()
    if unnumbered:
        assert ref.candidates(1) == ref.candidates(2) == ()
    confirmed(plan, root, (1, 2))
    _, token, _ = load_frontmatter_state(root, plan.inventory)
    with pytest.raises(FinalizationError):
        await reference_module.select_product(plan.inventory, ref, args["runtime"], 1,
                                              product(2).external_id, "reviewed")
    assert not public_metadata
    await mapping.confirm_mappings(
        root, plan, ref, {1: product(2).external_id, 2: product(1).external_id},
        expected_token=token, note="Manually checked different volume numbering", **args,
    )
    state = load_frontmatter_state(root, plan.inventory)[0]
    assert state["mappings"]["1"]["product_id"] == product(2).external_id
    assert state["mappings"]["1"]["volume_override"]
    assert state["mappings"]["1"]["public_volume"] == (None if unnumbered else "2")
    assert state["mappings"]["2"]["product_id"] == product(1).external_id
    assert public_metadata == [product(2).external_id]
    assert state["mappings"]["2"]["public_author_scope"] == "representative_first_volume"
    assert state["mappings"]["2"]["public_author_source_url"] == product(2).url
    assert mapping.propose_mappings(plan, state, ref)[0].product_id == product(2).external_id

    # A later partial save can still use the confirmed first volume, including an unnumbered one.
    selections = {2: product(1).external_id}
    authors = await mapping.read_mapping_authors(root, ref, selections, plan=plan, **args)
    assert authors == {product(2).external_id: "Writer"}
    await mapping.confirm_mappings(
        root, plan, ref, selections, expected_token=load_frontmatter_state(root, plan.inventory)[1],
        expected_authors=authors, note="Reviewed partial selection", **args,
    )
    assert public_metadata == [product(2).external_id, product(2).external_id]


@pytest.mark.parametrize("approve", [False, True])
def test_single_volume_gui_manually_assigns_an_unnumbered_public_product(
    library, public_metadata, monkeypatch, approve,
):
    from time import monotonic, sleep

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QInputDialog

    from screenshot_crawler.gui import frontmatter as gui
    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog, _Worker

    plan, root, args, watchlist, library_root = multi_volume(library)
    ref = reference(replace(product(2), title="Same Title 下"),
                    replace(product(1), title="Same Title 上"))
    async def read(*_args, **_kwargs):
        return ref
    monkeypatch.setattr(gui, "read_series", read)
    choices = []
    def choose(_parent, _title, _label, items, *_args, **_kwargs):
        choices.extend(items)
        return items[1], True
    monkeypatch.setattr(QInputDialog, "getItem", choose)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_args, **_kwargs: ("Reviewed upper volume", approve))
    app = QApplication.instance() or QApplication([])
    owner = WorkFinalizationDialog(plan.inventory.work.work_key, catalog_path=args["catalog"],
                                   watchlist_path=watchlist, library_root=library_root,
                                   management_root=root, runtime_path=args["runtime"])
    def wait(dialog):
        deadline = monotonic() + 20
        while (dialog.worker is not None or getattr(dialog, "thumbnail_worker", None) is not None) and monotonic() < deadline:
            app.processEvents()
            sleep(.01)
        app.processEvents()
        assert dialog.worker is None, dialog.status.text()
    wait(owner)
    dialog = gui.FrontmatterDialog(owner, _Worker)
    wait(dialog)
    dialog.table.selectRow(0)
    dialog._map_public()
    wait(dialog)
    assert len(choices) == 2 and "上" in choices[1]
    state = load_frontmatter_state(root, plan.inventory)[0]
    if approve:
        saved = state["mappings"]["1"]
        assert saved["product_id"] == product(1).external_id
        assert saved["title"] == "Same Title 上"
        assert saved["volume_override"] and saved["public_volume"] is None
        assert public_metadata == [product(1).external_id]
    else:
        assert state is None and not public_metadata
    dialog.reject()
    owner.reject()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["duplicate", "foreign", "review_product_changed", "cas", "layout"])
async def test_mapping_failure_never_partially_publishes(library, public_metadata, monkeypatch, failure):
    plan, root, args, _, _ = multi_volume(library)
    confirmed(plan, root)
    before, token, _ = load_frontmatter_state(root, plan.inventory)
    selections = {1: product(2).external_id, 2: product(1).external_id}
    if failure == "duplicate":
        selections = {1: product(2).external_id}
    elif failure == "foreign":
        selections[1] = product(99).external_id
    if failure == "cas":
        update_mappings(root, plan, {3: None}, token)
        before = load_frontmatter_state(root, plan.inventory)[0]
    changed = replace(plan, inventory=replace(plan.inventory, layout_revision="changed"))
    with pytest.raises(FinalizationError):
        await mapping.confirm_mappings(
            root, plan, reference(), selections, expected_token=token, note="reviewed", **args,
            fresh_plan=lambda: changed if failure == "layout" else plan,
            expected_authors={product(1 if failure == "review_product_changed" else 2).external_id: "Writer"},
        )
    assert load_frontmatter_state(root, plan.inventory)[0] == before
    assert not public_metadata  # Approval reuses the displayed evidence without another GET.


@pytest.mark.asyncio
@pytest.mark.parametrize('local_author, public_author, local_title, warning_count', [
    ('Writer', 'Writer', 'Same Title', 0),
    (None, 'Writer', 'Same Title', 1),
    ('Different Writer', 'Writer', 'Same Title', 1),
    ('Writer', None, 'Same Title', 1),
    ('Writer', 'Writer', 'Local Title', 1),
])
async def test_public_metadata_is_saved_with_warnings_without_changing_catalog(
    library, public_metadata, monkeypatch, local_author, public_author, local_title, warning_count,
):
    catalog, _, _, work, _, _ = library
    catalog.upsert_work(WorkInput(work.work_key, local_title, local_author, work.genre))
    plan, root, args, watchlist, _ = multi_volume(library)
    before_catalog, before_watchlist = args['catalog'].read_bytes(), watchlist.read_bytes()

    async def author(_self, _page, item):
        public_metadata.append(item.external_id)
        return public_author

    monkeypatch.setattr(mapping.BookWalkerDiscoveryAdapter, 'preview_frontmatter_author', author)
    selections = {1: product(1).external_id, 2: product(2).external_id, 3: product(3).external_id}
    authors = await mapping.read_mapping_authors(root, reference(), selections, **args)
    assert authors == {product(1).external_id: public_author}
    assert load_frontmatter_state(root, plan.inventory)[0] is None  # review never publishes
    await mapping.confirm_mappings(root, plan, reference(), selections,
                                   expected_token=None, expected_authors=authors, note='Reviewed public metadata', **args)
    assert public_metadata == [product(1).external_id]
    saved = load_frontmatter_state(root, plan.inventory)[0]['mappings']['1']
    assert saved['status'] == 'confirmed' and saved['public_author'] == public_author
    assert saved['public_series_title'] == 'Same Title' and saved['metadata_authority'] == 'bookwalker_public'
    assert len(saved['metadata_warnings']) == warning_count
    assert saved['public_author_source_url'] == product(1).url
    assert args['catalog'].read_bytes() == before_catalog and watchlist.read_bytes() == before_watchlist


@pytest.mark.asyncio
async def test_new_series_can_be_reviewed_despite_local_title_difference(library, public_metadata, monkeypatch):
    plan, _, args, watchlist, _ = multi_volume(library)

    async def listing(_self, _page, _target):
        from types import SimpleNamespace
        return SimpleNamespace(digest='public-proof'), reference().products, 'Public Title'

    monkeypatch.setattr(reference_module.BookWalkerDiscoveryAdapter, 'preview_frontmatter_series', listing)
    result = await reference_module.read_series(plan.inventory, watchlist, args['runtime'], reference().url)
    assert result.title == 'Public Title' and not result.registered
    assert reference_module.metadata_warnings(plan.inventory.work, result, 'Writer') == (
        '作品名が異なります：Work「Same Title」／BOOK☆WALKER「Public Title」',
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [None, "local", "access", "cancel", "unexpected", "mapping"])
async def test_bulk_preparation_is_serial_and_stops_on_global_failure(library, monkeypatch, failure):
    plan, root, args, _, _ = multi_volume(library)
    confirmed(plan, root)
    calls = []

    async def prepare(_root, _plan, number, **kwargs):
        calls.append((number, kwargs["count"]))
        if number == 2:
            if failure == "local":
                raise FinalizationError("Synthetic bad image")
            if failure == "access":
                raise AccessStopError(reason="http_429", site="bookwalker", url=product(2).url)
            if failure == "cancel":
                raise FinalizationCancelled("Synthetic cancel")
            if failure == "unexpected":
                raise RuntimeError("Synthetic connection lost")
        if number == 1 and failure == "mapping":
            _, token, _ = load_frontmatter_state(root, plan.inventory)
            update_mappings(root, plan, {2: None}, token)
        return {"available_count": number, "status": "limit_reached", "skipped": number == 1}

    monkeypatch.setattr(preparation, "prepare_bookwalker_volume", prepare)
    results = await preparation.prepare_bookwalker_volumes(
        root, plan, [VolumePreparation(1), VolumePreparation(2, 15), VolumePreparation(3, 20)],
        authorization="Synthetic user request", **args,
    )
    expected = ("cancelled" if failure == "cancel" else "stopped") if failure in {"access", "cancel", "unexpected", "mapping"} else "failed" if failure == "local" else "prepared"
    assert [row.status for row in results] == ["skipped", expected,
                                              "not_attempted" if expected in {"stopped", "cancelled"} else "prepared"]
    assert calls[0] == (1, 13)
    assert len(calls) == (1 if failure == "mapping" else 2 if expected in {"stopped", "cancelled"} else 3)


@pytest.mark.asyncio
@pytest.mark.parametrize('redirect', [False, True])
async def test_bulk_materials_persist_and_rerun_skips_without_capture(library, monkeypatch, redirect):
    from tests.helpers.bookwalker_trial_redirect import trial_redirect_proof
    plan, root, args, _, _ = multi_volume(library)
    confirmed(plan, root)
    calls = []

    async def capture(url, directory, count, _runtime, check, _progress):
        calls.append(url)
        directory.mkdir()
        files = []
        for index in range(count):
            check()
            path = directory / f"page-{index + 1:04d}.png"
            Image.new("RGB", (8, 8), (index, 50, 70)).save(path)
            files.append(path)
        if redirect:
            (directory / 'entry-provenance.json').write_text(
                json.dumps(trial_redirect_proof(url)), encoding='utf-8',
            )
        return tuple(files), "limit_reached"

    monkeypatch.setattr(preparation, "_capture", capture)
    requests = [VolumePreparation(number, number) for number in (1, 2, 3)]
    first = await preparation.prepare_bookwalker_volumes(root, plan, requests, authorization="Synthetic owned images", **args)
    assert [row.pages for row in first] == [1, 2, 3]
    source = load_material(root, plan.inventory.work.work_key, 1)['source']
    assert ('trial_redirect' in source) == redirect
    generations = [load_material(root, plan.inventory.work.work_key, number)["generation"] for number in (1, 2, 3)]
    second = await preparation.prepare_bookwalker_volumes(root, plan, requests, authorization="Synthetic owned images", **args)
    assert all(row.status == "skipped" for row in second) and len(calls) == 3
    assert [load_material(root, plan.inventory.work.work_key, number)["generation"] for number in (1, 2, 3)] == generations


@pytest.mark.asyncio
async def test_bulk_cancel_during_pacing_preserves_finished_volumes(library, monkeypatch):
    plan, root, args, _, _ = multi_volume(library)
    confirmed(plan, root)
    args["runtime"].write_text("sites:\n  bookwalker:\n    inter_candidate_delay_ms: 10000\n")
    calls = []

    async def prepare(_root, _plan, number, **_kwargs):
        calls.append(number)
        return {"available_count": 10, "status": "limit_reached"}

    def check():
        if calls:
            raise FinalizationCancelled("Cancel before the next volume")

    monkeypatch.setattr(preparation, "prepare_bookwalker_volume", prepare)
    results = await preparation.prepare_bookwalker_volumes(
        root, plan, [VolumePreparation(number) for number in (1, 2, 3)],
        authorization="Synthetic owned images", check=check, **args,
    )
    assert calls == [1]
    assert [row.status for row in results] == ["prepared", "cancelled", "not_attempted"]


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", ["duplicate", "count", "unconfirmed"])
async def test_bulk_preflight_rejects_invalid_selection_before_capture(library, monkeypatch, invalid):
    plan, root, args, _, _ = multi_volume(library)
    confirmed(plan, root, (1, 2))
    calls = []

    async def prepare(*_args, **_kwargs):
        calls.append(True)
        raise AssertionError("Must reject before capture")

    requests = [VolumePreparation(1), VolumePreparation(1)] if invalid == "duplicate" else (
        [VolumePreparation(1, 21)] if invalid == "count" else [VolumePreparation(1), VolumePreparation(3)]
    )
    monkeypatch.setattr(preparation, "prepare_bookwalker_volume", prepare)
    with pytest.raises(FinalizationError):
        await preparation.prepare_bookwalker_volumes(root, plan, requests, authorization="Synthetic", **args)
    assert not calls


@pytest.mark.parametrize('work_author', ['Writer', None, 'Different Writer'])
@pytest.mark.parametrize('unnumbered', [False, True])
def test_all_volume_gui_infers_edits_saves_and_prepares_selected_counts(library, public_metadata, monkeypatch, work_author, unnumbered):
    from time import monotonic, sleep

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QMessageBox

    from screenshot_crawler.gui import bookwalker_frontmatter as gui
    from screenshot_crawler.gui.work_finalization import WorkFinalizationDialog, _Worker

    catalog, _, _, work, _, _ = library
    catalog.upsert_work(WorkInput(work.work_key, work.title, work_author, work.genre))
    plan, root, args, watchlist, library_root = multi_volume(library)
    ref = reference(*(replace(product(n), title=f"Same Title {label}")
                      for n, label in ((3, "下"), (2, "中"), (1, "上")))) if unnumbered else reference()
    app = QApplication.instance() or QApplication([])
    owner = WorkFinalizationDialog(plan.inventory.work.work_key, catalog_path=args["catalog"],
                                   watchlist_path=watchlist, library_root=library_root,
                                   management_root=root, runtime_path=args["runtime"])

    def wait(dialog):
        deadline = monotonic() + 20
        while dialog.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(.01)
        app.processEvents()
        assert dialog.worker is None, dialog.status.text()

    wait(owner)
    dialog = gui.BookWalkerPreparationDialog(owner, _Worker)
    wait(dialog)
    assert dialog.table.rowCount() == 3 and not dialog.prepare_button.isEnabled()
    assert [count.value() for count in dialog.counts.values()] == [13, 13, 13]
    records = dialog.records
    dialog.records = tuple((proposal, {"requested_count": count, "available_count": count})
                           for (proposal, _material), count in zip(records, (10, 12, 18), strict=True))
    dialog._render({})
    assert [count.value() for count in dialog.counts.values()] == [13, 13, 18]
    dialog.counts[1].setValue(8)
    dialog._render(dialog._edits())
    assert dialog.counts[1].value() == 8  # Explicit edits in this dialog are retained.
    dialog.records = records
    dialog._render({})

    async def read_reference(*_args, **_kwargs):
        return ref

    monkeypatch.setattr(gui, "read_mapping_reference", read_reference)
    dialog.series_url.setText(ref.url)  # This case exercises the explicit URL path.
    confirmations = []
    decision = [QMessageBox.StandardButton.No]
    def approve(*args):
        confirmations.append(args[2])
        return decision[0]
    monkeypatch.setattr(QMessageBox, "question", approve)
    dialog.fetch_button.click()
    wait(dialog)
    if unnumbered:
        assert not dialog.save_button.isEnabled()
        assert all(combo.currentData() is None for combo in dialog.combos.values())
        for number, combo in dialog.combos.items():
            combo.setCurrentIndex(combo.findData(product(number).external_id))
    assert dialog.save_button.isEnabled() and not dialog.prepare_button.isEnabled()
    dialog.combos[2].setCurrentIndex(dialog.combos[2].findData(product(3).external_id))
    assert not dialog.save_button.isEnabled()  # duplicate until the swap is complete
    dialog.combos[3].setCurrentIndex(dialog.combos[3].findData(product(2).external_id))
    dialog.counts[1].setValue(15)
    dialog.counts[2].setValue(20)
    dialog.save_button.click()
    wait(dialog)
    assert load_frontmatter_state(root, plan.inventory)[0] is None
    assert '保存を取り消しました' in dialog.status.text()
    decision[0] = QMessageBox.StandardButton.Yes
    dialog.save_button.click()
    wait(dialog)
    assert dialog.prepare_button.isEnabled()
    assert '先頭巻で確認した作品の公開著者：Writer' in confirmations[-1]
    assert public_metadata == [product(1).external_id, product(1).external_id]  # cancelled review, then approved review
    assert ('注意：' in confirmations[-1]) == (work_author != 'Writer')
    dialog.series_url.setText("https://bookwalker.jp/series/999/list/")
    assert not dialog.save_button.isEnabled() and not dialog.prepare_button.isEnabled()
    dialog.series_url.setText(reference().url)
    assert dialog.prepare_button.isEnabled()
    state = load_frontmatter_state(root, plan.inventory)[0]
    assert state["mappings"]["2"]["volume_override"]
    assert state["mappings"]["3"]["product_id"] == product(2).external_id
    captured = []

    async def prepare(_root, _plan, requests, **_kwargs):
        captured.extend((row.number, row.count) for row in requests)
        return (VolumePreparationResult(1, "prepared", 15, "limit_reached"),
                VolumePreparationResult(2, "skipped", 10, "source_exhausted"),
                VolumePreparationResult(3, "failed", detail="Synthetic failure"))

    monkeypatch.setattr(gui, "prepare_bookwalker_volumes", prepare)
    dialog.prepare_button.click()
    wait(dialog)
    assert captured == [(1, 15), (2, 20), (3, 13)]
    assert "準備完了 1巻" in dialog.status.text() and "失敗 1巻" in dialog.status.text()
    assert "指定枚数に到達" in dialog.table.item(dialog.indexes[1], 6).text()
    dialog.reject()
    reopened = gui.BookWalkerPreparationDialog(owner, _Worker)
    wait(reopened)
    assert reopened.combos[2].currentData() == product(3).external_id
    reopened.reject()
    owner.reject()
