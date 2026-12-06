from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from screenshot_crawler.core.errors import (
    UnknownPageStateError,
    UnsupportedAccessStrategyError,
)
from screenshot_crawler.core.models import RunConfig
from screenshot_crawler.core.runner import CrawlerRunner
from screenshot_crawler.core.state import PageState
from screenshot_crawler.site_adapters.mangapark import MangaParkAdapter
from screenshot_crawler.site_adapters.mangapark import adapter as mangapark_adapter
from screenshot_crawler.site_adapters.mangapark import discovery as mangapark_discovery

pytestmark = pytest.mark.asyncio(loop_scope="module")

BASE = "https://manga-park.com"
WORK_ID = "31705"
EPISODE_ID = "383001"
SOURCE_URL = f"{BASE}/title/{WORK_ID}#chapter-{EPISODE_ID}"
BADGE_PATH = "/assets/img/mangadetail_badge_free.svg"
SYNTHETIC_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="18" '
    'viewBox="0 0 24 18"><rect width="24" height="18" fill="#137a32"/></svg>'
)


def _work_document(
    *,
    page_sets: list[list[str]],
    total_slots: int,
    intro: bool = False,
    start_slot: int = 1,
    delayed_counter_ms: int = 0,
    delayed_replacement_ms: int = 0,
    permanent_stale_spread: bool = False,
    free_badge: bool = True,
) -> str:
    encoded = json.dumps(page_sets)
    title = "Synthetic chapter"
    badge_markup = (
        f'<div class="free-badge"><img src="{BADGE_PATH}"></div>'
        if free_badge else '<div class="free-badge"></div>'
    )
    return f'''<!doctype html><html><head><meta charset="utf-8"><style>
      * {{ box-sizing: border-box }} body {{ margin:0 }} .hidden {{ display:none }}
      .main-container {{ width:1000px; margin:0 auto }}
      .chapter-container {{ position:relative; display:flex; width:600px; height:70px }}
      .free-badge {{ width:80px; height:25px }} .free-badge img {{ width:60px; height:20px }}
      .thumbnail img {{ width:20px; height:20px }}
      .viewer {{ width:1000px; height:520px; position:relative; background:#eee }}
      .viewer .ui {{ display:none }} #minobi {{ width:100%; height:420px; display:flex;
        align-items:center; justify-content:center }}
      .manga-face.active {{ width:100%; display:flex; flex-direction:row-reverse;
        align-items:center; justify-content:center }}
      .manga-page {{ width:280px; height:360px; display:block }}
      .manga-page-image img.manga-image {{ display:block; width:100%; height:100%; object-fit:fill }}
      .manga-page-html {{ width:100%; height:360px; display:flex; align-items:center;
        justify-content:center }}
      #minobi-seekbar-pagecounter {{ position:absolute; bottom:4px; left:4px }}
      #minobi-seekbar-pagecounter span {{ display:inline-block; margin-right:8px }}
      .viewer-end-page {{ position:absolute; inset:0; background:#ddd }}
      </style></head><body id="title_page"><div class="main-container">
      <div class="row title header-sp"><div class="titleMain"><div class="titleInfo"><div>
        <h1 class="txtColorSubject">Synthetic Work</h1>
      </div></div></div></div>
      <div class="row title"><div class="chapter"><ul>
        <li data-chapter-id="{EPISODE_ID}" data-chapter-name="1" data-url="/chapter/{EPISODE_ID}">
          <div class="chapter-container pointer">
            {badge_markup}
            <div class="thumbnail"><img class="chapterThumb" src="/synthetic-thumbnail.png"></div>
            <div class="info"><div class="info-body"><p class="chapterTitle">{title}</p></div>
              <div class="info-footer"><div class="flex"><div></div><div></div></div>
                <div class="flex"><div></div><div></div></div><div class="date"><span>2026/1/2</span></div>
              </div>
            </div>
          </div>
        </li>
      </ul></div></div>
      <div class="viewer-base"></div><div class="viewer-end-page hidden"></div>
      <div class="popup-container"><div class="popup popupLoginRequired hidden">Login</div></div>
      <footer id="footer"></footer></div>
      <script>
      const slides={encoded}; const total={total_slots}; const hasIntro={str(intro).lower()};
      let cursor={start_slot}; const base=document.querySelector('.viewer-base');
      const end=document.querySelector('.viewer-end-page');
      const urls=new Map();
      function blobUrl(color) {{
        if(!urls.has(color)) {{
          const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="4" height="3" viewBox="0 0 4 3"><rect width="4" height="3" fill="${{color}}"/><rect width="1" height="1" fill="#ffffff"/><rect x="3" y="2" width="1" height="1" fill="#000000"/></svg>`;
          urls.set(color,URL.createObjectURL(new Blob([svg],{{type:'image/svg+xml'}})));
        }}
        return urls.get(color);
      }}
      function pageMarkup(color) {{
        return `<div class="manga-page manga-page-image"><img class="manga-image" src="${{blobUrl(color)}}"></div>`;
      }}
      function spreadFor(slot) {{
        if(hasIntro && slot===1) return ['intro'];
        let next=hasIntro?2:1;
        for(const spread of slides) {{
          if(slot===next) return spread;
          next+=spread.length;
        }}
        return [];
      }}
      function updateViewer() {{
        let viewer=base.querySelector('.viewer');
        if(!viewer) {{
          viewer=document.createElement('div');viewer.className='viewer';
          viewer.innerHTML='<div class="ui"><span class="title-name">{title}</span></div><div id="minobi"></div><div id="minobi-seekbar-pagecounter"><span class="numerator"></span><span class="denominator"></span></div>';
          base.append(viewer);
        }}
        if(!viewer.querySelector('#minobi')) {{
          viewer.insertAdjacentHTML('beforeend','<div id="minobi"></div><div id="minobi-seekbar-pagecounter"><span class="numerator"></span><span class="denominator"></span></div>');
        }}
        const pages=spreadFor(cursor);
        const minobi=viewer.querySelector('#minobi');
        const markup=pages.map(value=>value==='intro'
          ? '<div class="manga-page manga-page-html"><button class="go-to-next-page">Next</button></div>'
          : pageMarkup(value)).join('');
        minobi.innerHTML=`<div class="manga-face active">${{markup}}</div>`;
        viewer.querySelector('.numerator').textContent=String(cursor);
        viewer.querySelector('.denominator').textContent=String(total);
      }}
      document.querySelector('.chapter-container').addEventListener('click',()=>{{
        window.__readerOpened=true;
        if({delayed_counter_ms} > 0) {{
          const viewer=document.createElement('div');viewer.className='viewer';
          viewer.innerHTML='<div class="ui"><span class="title-name">{title}</span></div>';
          base.append(viewer);
          setTimeout(updateViewer,{delayed_counter_ms});
        }} else updateViewer();
      }});
      window.addEventListener('keydown',event=>{{
        if(event.key==='ArrowLeft') {{
          const spread=spreadFor(cursor);const count=spread.length;
          if(cursor+count>total) end.classList.remove('hidden');
          else {{
            cursor+=count;
            const viewer=base.querySelector('.viewer');
            viewer.querySelector('.numerator').textContent=String(cursor);
            if({delayed_replacement_ms} > 0) setTimeout(updateViewer,{delayed_replacement_ms});
            else if(!{str(permanent_stale_spread).lower()}) updateViewer();
          }}
        }} else if(event.key==='ArrowRight' && cursor>1) {{
          cursor=1;updateViewer();
        }}
      }});
      </script></body></html>'''


async def _install_offline_transport(page, monkeypatch, document: str) -> None:
    async def deny(route):
        await route.abort(error_code="blockedbyclient")

    async def fulfill_svg(route):
        await route.fulfill(status=200, content_type="image/svg+xml", body=SYNTHETIC_SVG)

    async def fulfill_document(route):
        await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=document)

    async def fallback_document(route):
        await route.fallback()

    await page.route("**/*", deny)
    await page.route(f"{BASE}/assets/img/mangadetail_badge_free.svg", fulfill_svg)
    await page.route(f"{BASE}/synthetic-thumbnail.png", fulfill_svg)
    await page.route(f"{BASE}/title/**", fulfill_document)
    monkeypatch.setattr(
        mangapark_discovery,
        "_fetch_main_document_response_without_redirect",
        fallback_document,
    )
    monkeypatch.setattr(mangapark_discovery, "STABILITY_INTERVAL_MS", 0)


def _run_config(tmp_path: Path, *, max_pages: int = 10, entry_only: bool = False) -> RunConfig:
    return RunConfig(
        site="mangapark",
        source_url=SOURCE_URL,
        output_dir=tmp_path / "output",
        diagnostics_dir=tmp_path / "diagnostics",
        viewport_width=1280,
        viewport_height=850,
        max_pages=max_pages,
        navigation_timeout_ms=3_000,
        page_change_timeout_ms=3_000,
        adapter_timeout_grace_ms=1_000,
        page_turn_delay_ms=0,
        entry_only=entry_only,
    )


def _expected_pixels(color: str) -> bytes:
    rgb = tuple(int(color[index : index + 2], 16) for index in (1, 3, 5))
    pixels = [rgb] * 12
    pixels[0] = (255, 255, 255)
    pixels[-1] = (0, 0, 0)
    return bytes(channel for pixel in pixels for channel in pixel)


async def _run(tmp_path, page, monkeypatch, document: str, *, max_pages: int = 10):
    await _install_offline_transport(page, monkeypatch, document)
    adapter = MangaParkAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "user-defined-work-slug")
    result = await CrawlerRunner(_run_config(tmp_path, max_pages=max_pages)).run(page, adapter)
    return result


@pytest.mark.parametrize("corrupt_webp", [False, True])
async def test_reader_capture_saves_natural_size_pixels_and_verifies_terminal_end(
    browser_page, tmp_path, monkeypatch, corrupt_webp
) -> None:
    if corrupt_webp:
        save = Image.Image.save
        encoded_count = 0

        def save_with_one_corrupt_panel(image, fp, format=None, **params):
            nonlocal encoded_count
            if format == "WEBP":
                encoded_count += 1
                if encoded_count == 2:
                    with image.copy() as changed:
                        changed.putpixel((0, 0), (0, 0, 0, 255))
                        return save(changed, fp, format, **params)
            return save(image, fp, format, **params)

        monkeypatch.setattr(Image.Image, "save", save_with_one_corrupt_panel)
    document = _work_document(
        page_sets=[["#e11c23", "#2563eb"], ["#16a34a"]],
        total_slots=3,
        delayed_counter_ms=120,
        delayed_replacement_ms=350,
    )

    result = await _run(tmp_path, browser_page, monkeypatch, document, max_pages=3)

    assert result.stop_state is PageState.END
    assert len(result.pages) == 3
    manifest = json.loads((tmp_path / "output" / "manifest.json").read_text(encoding="utf-8"))
    expected = ["#e11c23", "#2563eb", "#16a34a"]
    formats = ["png", "png", "webp"] if corrupt_webp else ["webp"] * 3
    for page_record, color, format in zip(manifest["pages"], expected, formats, strict=True):
        assert page_record["mime_type"] == f"image/{format}"
        assert page_record["file_extension"] == f".{format}"
        assert page_record["file"].endswith(f".{format}")
        assert (page_record["width"], page_record["height"]) == (4, 3)
        with Image.open(tmp_path / "output" / page_record["file"]) as image:
            assert image.format == format.upper()
            assert image.size == (4, 3)
            assert image.convert("RGB").tobytes() == _expected_pixels(color)


async def test_optional_slot_one_intro_is_skipped_then_body_is_saved(
    browser_page, tmp_path, monkeypatch
) -> None:
    document = _work_document(
        page_sets=[["#2563eb", "#e11c23"], ["#16a34a"]],
        total_slots=4,
        intro=True,
    )

    result = await _run(tmp_path, browser_page, monkeypatch, document, max_pages=3)

    assert result.stop_state is PageState.END
    assert len(result.pages) == 3
    manifest = json.loads((tmp_path / "output" / "manifest.json").read_text(encoding="utf-8"))
    assert [page["identity"]["page_number"] for page in manifest["pages"]] == [2, 2, 4]


async def test_wide_intro_plus_image_and_even_final_spread_end_at_three_of_four(
    browser_page, tmp_path, monkeypatch
) -> None:
    document = _work_document(
        page_sets=[["intro", "#e11c23"], ["#2563eb", "#16a34a"]],
        total_slots=4,
    )

    result = await _run(tmp_path, browser_page, monkeypatch, document, max_pages=3)

    assert result.stop_state is PageState.END
    assert len(result.pages) == 3
    assert await browser_page.locator(".numerator").text_content() == "3"
    assert await browser_page.locator(".denominator").text_content() == "4"


async def test_restored_viewer_is_rewound_to_first_spread_before_capture(
    browser_page, tmp_path, monkeypatch
) -> None:
    document = _work_document(
        page_sets=[["#e11c23", "#2563eb"], ["#16a34a"]],
        total_slots=3,
        start_slot=3,
    )

    result = await _run(tmp_path, browser_page, monkeypatch, document, max_pages=3)

    assert result.stop_state is PageState.END
    manifest = json.loads((tmp_path / "output" / "manifest.json").read_text(encoding="utf-8"))
    assert [page["identity"]["page_number"] for page in manifest["pages"]] == [1, 1, 3]


async def test_single_body_slot_can_reach_the_verified_end(browser_page, tmp_path, monkeypatch) -> None:
    document = _work_document(page_sets=[["#16a34a"]], total_slots=1)

    result = await _run(tmp_path, browser_page, monkeypatch, document, max_pages=1)

    assert result.stop_state is PageState.END
    assert len(result.pages) == 1


async def test_readable_current_episode_is_read_only_and_source_bound(
    browser_page, monkeypatch
) -> None:
    document = _work_document(page_sets=[["#16a34a"]], total_slots=1)
    await _install_offline_transport(browser_page, monkeypatch, document)
    adapter = MangaParkAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "mangapark-audit")
    await adapter.prepare_page(browser_page)
    navigation_url = adapter.resolve_initial_navigation_url(SOURCE_URL)
    response = await browser_page.goto(navigation_url, wait_until="commit")
    assert response is not None and response.status == 200
    await adapter.initialize(browser_page)

    assert await adapter.has_readable_current_episode(
        browser_page, source_url=SOURCE_URL
    ) is True
    assert await adapter.has_readable_current_episode(
        browser_page,
        source_url=f"{BASE}/title/{WORK_ID}#chapter-383002",
    ) is False
    assert adapter._expected_numerator == 1
    assert adapter._captured_body_slots == []

    await browser_page.evaluate(
        "document.querySelector('.popup-container').insertAdjacentHTML('beforeend', "
        "'<div class=popupVerification>Verification</div>')"
    )
    assert await adapter.has_readable_current_episode(
        browser_page, source_url=SOURCE_URL
    ) is False
    assert adapter._expected_numerator == 1
    assert adapter._captured_body_slots == []


async def test_nonconsecutive_reused_rendered_image_fails_before_saving_it(
    browser_page, tmp_path, monkeypatch
) -> None:
    document = _work_document(
        page_sets=[
            ["#e11c23", "#2563eb"],
            ["#16a34a", "#a855f7"],
            ["#e11c23"],
        ],
        total_slots=5,
    )

    with pytest.raises(UnknownPageStateError, match="stale displayed image"):
        await _run(tmp_path, browser_page, monkeypatch, document, max_pages=5)

    assert len(list((tmp_path / "output").glob("page-*.webp"))) == 4


async def test_permanently_stale_spread_fails_after_bounded_wait(
    browser_page, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(mangapark_adapter, "VIEWER_TIMEOUT_MS", 400)
    monkeypatch.setattr(mangapark_adapter, "VIEWER_POLL_MS", 30)
    document = _work_document(
        page_sets=[["#e11c23", "#2563eb"], ["#16a34a"]],
        total_slots=3,
        permanent_stale_spread=True,
    )

    with pytest.raises(UnknownPageStateError, match="did not settle after ArrowLeft"):
        await _run(tmp_path, browser_page, monkeypatch, document, max_pages=3)

    assert len(list((tmp_path / "output").glob("page-*.webp"))) == 2


@pytest.mark.parametrize("badge_race", ["remove", "hide", "compete", "opacity"])
async def test_free_badge_removed_or_hidden_during_click_wait_never_opens_reader(
    browser_page, tmp_path, monkeypatch, badge_race
) -> None:
    monkeypatch.setattr(mangapark_adapter, "VIEWER_TIMEOUT_MS", 600)
    document = _work_document(
        page_sets=[["#e11c23", "#2563eb"], ["#16a34a"]],
        total_slots=3,
    )
    await _install_offline_transport(browser_page, monkeypatch, document)
    original_read = mangapark_adapter.read_mangapark_listing
    read_count = 0

    async def remove_badge_during_click_wait(page, *, work_id):
        nonlocal read_count
        result = await original_read(page, work_id=work_id)
        read_count += 1
        if read_count == 2:
            covered = await page.evaluate(
                """mode => {
                  const card = document.querySelector('.chapter-container');
                  const overlay = document.createElement('div');
                  overlay.id = 'race-overlay';
                  const rect = card.getBoundingClientRect();
                  Object.assign(overlay.style, {
                    position:'fixed',left:`${rect.left}px`,top:`${rect.top}px`,
                    width:`${rect.width}px`,height:`${rect.height}px`,zIndex:'9999'
                  });
                  document.body.append(overlay);
                  const receivesCenter = document.elementFromPoint(
                    rect.left + rect.width / 2, rect.top + rect.height / 2
                  ) === overlay;
                  setTimeout(() => {
                    const badge = document.querySelector('.free-badge img');
                    if (mode === 'remove') badge?.remove();
                    else if (mode === 'hide' && badge) badge.style.display = 'none';
                    else if (mode === 'opacity' && badge) badge.style.opacity = '0';
                    if (mode === 'compete') {
                      badge.style.display = '';
                      badge.parentElement?.append(document.createElement('span'));
                    }
                  }, 160);
                  setTimeout(() => overlay.remove(), 800);
                  return receivesCenter;
                }""",
                badge_race,
            )
            assert covered is True
        return result

    monkeypatch.setattr(
        mangapark_adapter, "read_mangapark_listing", remove_badge_during_click_wait
    )
    adapter = MangaParkAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "arbitrary-manual-work-key")

    with pytest.raises(UnknownPageStateError, match="exact Free"):
        await CrawlerRunner(_run_config(tmp_path)).run(browser_page, adapter)

    assert await browser_page.locator(".viewer-base > .viewer").count() == 0
    assert await browser_page.evaluate("window.__readerOpened === true") is False


async def test_entry_only_is_rejected_before_work_navigation(
    browser_page, tmp_path, monkeypatch
) -> None:
    await _install_offline_transport(
        browser_page,
        monkeypatch,
        _work_document(page_sets=[["#e11c23"]], total_slots=1),
    )
    adapter = MangaParkAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "arbitrary-work-key")

    with pytest.raises(UnsupportedAccessStrategyError, match="entry-only"):
        await CrawlerRunner(_run_config(tmp_path, entry_only=True)).run(browser_page, adapter)

    assert browser_page.url == "about:blank"


def _mangapark_batch_fixture(tmp_path: Path, episode_ids: tuple[str, ...]):
    from datetime import datetime

    from screenshot_crawler.batch import BatchExecutor, BatchPlanner
    from screenshot_crawler.catalog import (
        CatalogService,
        ItemInput,
        SourceInput,
        SourceTargetInput,
        WorkInput,
    )
    from screenshot_crawler.catalog.service import JST
    from screenshot_crawler.cli import _batch_adapter_registry, _batch_policy_registry
    from screenshot_crawler.runtime_settings import load_runtime_settings
    from tests.helpers.acquisition_scope import synchronized_legacy_watchlist

    now = datetime(2026, 12, 6, 12, 0, tzinfo=JST)
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work = catalog.create_work(WorkInput(work_key="mangapark-audit", title="Synthetic Work"))
    records = []
    for position, episode_id in enumerate(episode_ids, start=1):
        item = catalog.create_item(
            ItemInput(
                item_title=f"Synthetic chapter {position}",
                kind="episode",
                order_key=f"{position:03d}",
                order_label=str(position),
            ),
            work_id=work.id,
        )
        source = catalog.create_source(
            SourceInput(
                site="mangapark",
                external_id=f"{WORK_ID}:{episode_id}",
                discovery_key="mangapark-audit",
                access_mode="free",
                available=True,
                display_position=position,
            ),
            item_id=item.id,
        )
        target = catalog.create_source_target(
            SourceTargetInput(
                backend="web",
                locator=f"{BASE}/title/{WORK_ID}#chapter-{episode_id}",
            ),
            source_id=source.id,
        )
        records.append((item, source, target))
    watchlist = synchronized_legacy_watchlist(catalog)
    policies = _batch_policy_registry()
    adapters = _batch_adapter_registry({})
    library_dir = tmp_path / "Books"
    planner = BatchPlanner(
        catalog, policies, watchlist=watchlist, library_dir=library_dir
    )
    executor = BatchExecutor(
        catalog,
        policies,
        adapters,
        watchlist=watchlist,
        library_dir=library_dir,
        runtime_settings=load_runtime_settings(
            Path(__file__).parents[2] / "crawler.yaml"
        ).for_site("mangapark"),
    )
    plan = planner.plan(site="mangapark", now=now)
    return catalog, planner, executor, plan, records, now, library_dir


async def test_standard_batch_packages_manifest_and_catalog_then_excludes_completed(
    browser_page, tmp_path, monkeypatch
) -> None:
    import io
    import zipfile

    from PIL import Image

    catalog, planner, executor, plan, records, now, library_dir = _mangapark_batch_fixture(
        tmp_path, (EPISODE_ID,)
    )
    assert [candidate.access_strategy for candidate in plan.candidates] == ["direct"]
    document = _work_document(
        page_sets=[["#e11c23", "#2563eb"], ["#16a34a"]], total_slots=3
    )
    await _install_offline_transport(browser_page, monkeypatch, document)
    manifests: list[dict] = []
    package_crawl_output = executor.package_function

    def capture_manifest_before_standard_package(output_dir, metadata, **kwargs):
        manifests.append(
            json.loads((Path(output_dir) / "manifest.json").read_text(encoding="utf-8"))
        )
        return package_crawl_output(output_dir, metadata, **kwargs)

    executor.package_function = capture_manifest_before_standard_package

    result = await executor.execute_candidate(
        browser_page,
        plan.candidates[0],
        output_root=tmp_path / "batch",
        library_dir=library_dir,
        max_pages=3,
        now=now,
    )

    assert result.page_count == 3
    assert catalog.get_item(records[0][0].id).status == "completed"
    assert catalog.list_crawl_runs(item_id=records[0][0].id)[0].status == "succeeded"
    assert len(catalog.list_artifacts(item_id=records[0][0].id)) == 1
    assert len(manifests) == 1
    assert len(manifests[0]["pages"]) == 3
    with zipfile.ZipFile(result.archive_path) as archive:
        expected = ["#e11c23", "#2563eb", "#16a34a"]
        assert set(archive.namelist()) == {record["file"] for record in manifests[0]["pages"]}
        for record, color in zip(manifests[0]["pages"], expected, strict=True):
            assert record["mime_type"] == "image/webp"
            assert record["file_extension"] == ".webp"
            assert record["file"].endswith(".webp")
            with Image.open(io.BytesIO(archive.read(record["file"]))) as image:
                assert image.format == "WEBP"
                assert image.size == (4, 3)
                assert image.convert("RGB").tobytes() == _expected_pixels(color)

    rerun = planner.plan(site="mangapark", now=now)
    assert rerun.candidates == []
    assert any(skipped.item_id == records[0][0].id and skipped.reason == "completed" for skipped in rerun.skipped)


async def test_standard_batch_refuses_chapter_after_current_free_marker_disappears(
    browser_page, tmp_path, monkeypatch
) -> None:
    from screenshot_crawler.core.errors import AccessResourceUnavailableError

    catalog, _planner, executor, plan, records, now, library_dir = _mangapark_batch_fixture(
        tmp_path, (EPISODE_ID,)
    )
    document = _work_document(
        page_sets=[["#e11c23"]], total_slots=1, free_badge=False
    )
    await _install_offline_transport(browser_page, monkeypatch, document)

    with pytest.raises(AccessResourceUnavailableError, match="no longer publicly Free"):
        await executor.execute_candidate(
            browser_page,
            plan.candidates[0],
            output_root=tmp_path / "batch",
            library_dir=library_dir,
            max_pages=1,
            now=now,
        )

    assert await browser_page.evaluate("window.__readerOpened === true") is False
    assert catalog.get_item(records[0][0].id).status == "pending"
    assert catalog.list_artifacts(item_id=records[0][0].id) == []
    assert catalog.list_crawl_runs(item_id=records[0][0].id)[0].status == "failed"


async def test_standard_batch_incomplete_terminal_keeps_item_pending(
    browser_page, tmp_path, monkeypatch
) -> None:
    from screenshot_crawler.batch import CandidateExecutionError

    catalog, _planner, executor, plan, records, now, library_dir = _mangapark_batch_fixture(
        tmp_path, (EPISODE_ID,)
    )
    document = _work_document(
        page_sets=[["#e11c23", "#2563eb"], ["#16a34a"]],
        total_slots=3,
        permanent_stale_spread=True,
    )
    await _install_offline_transport(browser_page, monkeypatch, document)

    with pytest.raises(CandidateExecutionError):
        await executor.execute_candidate(
            browser_page,
            plan.candidates[0],
            output_root=tmp_path / "batch",
            library_dir=library_dir,
            max_pages=3,
            now=now,
        )

    assert catalog.get_item(records[0][0].id).status == "pending"
    assert catalog.list_artifacts(item_id=records[0][0].id) == []
    assert catalog.list_crawl_runs(item_id=records[0][0].id)[0].status == "failed"


async def test_standard_batch_fatal_access_stop_does_not_start_later_candidate(
    browser_context, tmp_path, monkeypatch
) -> None:
    from types import SimpleNamespace

    from screenshot_crawler.batch.models import BatchExecutionError
    from screenshot_crawler.cli import _execute_batch_candidates

    catalog, _planner, executor, plan, records, _now, _library_dir = _mangapark_batch_fixture(
        tmp_path, (EPISODE_ID, "383002")
    )
    assert len(plan.candidates) == 2
    page_counter = 0
    document = _work_document(page_sets=[["#e11c23"]], total_slots=1)

    class OfflineBatchSession:
        async def new_page(self):
            nonlocal page_counter
            page_counter += 1
            page = await browser_context.new_page()
            await _install_offline_transport(page, monkeypatch, document)

            async def reject_work(route):
                await route.fulfill(
                    status=403, content_type="text/plain", body="synthetic access denied"
                )

            await page.route(f"{BASE}/title/{WORK_ID}", reject_work)
            return page

        async def close_page(self, page):
            await page.close()

    args = SimpleNamespace(
        output_root=tmp_path / "batch",
        library_dir=tmp_path / "Books",
        max_pages=1,
        max_same_content=2,
        keep_open=False,
        failed_item_ids=set(),
    )

    with pytest.raises(BatchExecutionError, match="Fatal access stop"):
        await _execute_batch_candidates(
            args,
            OfflineBatchSession(),  # type: ignore[arg-type]
            executor,
            plan.candidates,
            phase="synthetic",
            inter_candidate_delay_ms=0,
        )

    assert page_counter == 1
    assert catalog.get_item(records[1][0].id).status == "pending"
    assert catalog.list_crawl_runs(item_id=records[1][0].id) == []
