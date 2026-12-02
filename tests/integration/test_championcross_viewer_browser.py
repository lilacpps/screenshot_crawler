from __future__ import annotations

import json
import zipfile
from datetime import datetime

import pytest
from PIL import Image
from playwright.async_api import Error as PlaywrightError

from screenshot_crawler.batch import (
    BatchExecutor,
    BatchPlanner,
    CandidateExecutionError,
)
from screenshot_crawler.catalog import (
    CatalogService,
    ItemInput,
    SourceInput,
    SourceTargetInput,
    WorkInput,
)
from screenshot_crawler.catalog.service import JST
from screenshot_crawler.core.errors import UnknownPageStateError
from screenshot_crawler.core.models import RunConfig
from screenshot_crawler.core.packaging import package_crawl_output
from screenshot_crawler.core.runner import CrawlerRunner
from screenshot_crawler.core.state import PageState
from screenshot_crawler.runtime_settings import SiteRuntimeSettings
from screenshot_crawler.site_adapters.championcross import adapter as championcross_adapter
from screenshot_crawler.site_adapters.championcross.adapter import ChampioncrossAdapter
from screenshot_crawler.site_adapters.registry import AdapterRegistry
from screenshot_crawler.site_policies import SitePolicyRegistry
from screenshot_crawler.site_policies.championcross import ChampioncrossSitePolicy
from screenshot_crawler.watchlist.reconcile import ScopeReconciler
from screenshot_crawler.watchlist.service import WatchlistService

pytestmark = pytest.mark.asyncio(loop_scope="module")

BASE = "https://championcross.jp"
WORK_ID = "e1aa05ff39ede"
EPISODE_ID = "9be2fa7797f29"
EPISODE_URL = f"{BASE}/episodes/{EPISODE_ID}"
NOW = datetime(2026, 11, 22, 12, 0, tzinfo=JST)


def _fixture_html(
    *, presentation: str = "spread", initial_value: int | None = None,
    page_roles: list[str] | None = None, terminal: bool = True,
    native_source: bool = False, overlay_slot: int | None = None,
) -> str:
    page_roles = page_roles or ["top-pr", "body", "body", "body", "ci", "pr", "good", "last"]
    max_value = 2 * ((len(page_roles) - 1) // 2) + 1 if presentation == "spread" else len(page_roles)
    initial = 1 if initial_value is None else initial_value
    mode = (
        "mode-h mode-dir-rtl mode-nav-dir-rtl mode-spread mode-pc"
        if presentation == "spread"
        else "mode-single mode-sp mode-dir-rtl mode-nav-dir-rtl mode-h"
    )
    slots = []
    for index, role in enumerate(page_roles):
        extra = {
            "top-pr": "mode-empty mode-pr mode-top-pr",
            "ci": "mode-ci",
            "pr": "mode-empty mode-pr",
            "prelast-ad": "mode-empty mode-prelast-ad",
            "good": "mode-good",
            "last": "mode-last",
        }.get(role, "")
        slots.append(f'<div class="-cv-page {extra}" data-slot="{index}"></div>')
    return f'''<!doctype html>
<html><head><link rel="canonical" href="{EPISODE_URL}"></head><body>
  <header id="xHeader" data-series-hash="{WORK_ID}">
    <a class="ep-h-main-h-series" href="{BASE}/series/{WORK_ID}">Synthetic work</a>
  </header>
  <div class="ep-main-content mode-viewer"></div>
  <main class="ep-main">
    <div class="series mode-ep"><div class="series-eplist-wrap"><div class="series-eplist-main">
      <div class="series-eplist"><div class="series-eplist-default mode-last">
        <div class="series-eplist-item mode-current" data-e2e="eli">
          <a class="series-eplist-item-link" data-e2e="eliLnk" href="{EPISODE_URL}">
            <span class="series-eplist-item-h-text" data-e2e="eliTitle">無料サンプル</span>
            <div class="series-eplist-item-access"><div>
              <span class="series-eplist-item-access-text mode-free" data-e2e="eliFreeBadge">無料</span>
            </div></div>
          </a>
        </div>
      </div></div>
      <div class="series-eplist mode-user mode-no-user" style="height:0"></div>
    </div></div></div>
  </main>
  <div class="-cv {mode}" data-series-id="{WORK_ID}">
    <div class="-cv-pages-wrap"><div class="-cv-pages">{''.join(slots)}</div></div>
    <input class="-cv-input-seek" type="range" min="1" max="{max_value}" step="{2 if presentation == 'spread' else 1}" value="{initial}">
    <span class="-cv-f-page-current"></span><span class="-cv-f-page-total">{max_value}</span>
  </div>
  <style>
    html,body {{ margin:0; padding:0; width:800px; height:600px; }}
    .ep-main-content {{ width:10px; height:10px; }}
    .series-eplist {{ width:100px; height:20px; }}
    .-cv {{ position:relative; width:800px; height:400px; }}
    .-cv-pages-wrap {{ position:relative; width:800px; height:400px; overflow:hidden; }}
    .-cv-pages {{ position:relative; width:100%; height:100%; }}
    .-cv-page {{ position:absolute; top:0; width:{400 if presentation == 'spread' else 800}px; height:400px; overflow:hidden; }}
    canvas {{ width:100%; height:100%; }}
  </style>
  <script>
    const root = document.querySelector('.-cv');
    const pages = [...document.querySelectorAll('.-cv-page')];
    const seek = document.querySelector('.-cv-input-seek');
    const current = document.querySelector('.-cv-f-page-current');
    const spread = {str(presentation == 'spread').lower()};
    const width = spread ? 2 : 1;
    const roles = {json.dumps(page_roles)};
    const paint = (index) => {{
      const page = pages[index];
      if (!page || page.querySelector('canvas')) return;
      const canvas = document.createElement('canvas');
      canvas.width = 32; canvas.height = 48;
      const context = canvas.getContext('2d');
      page.appendChild(canvas);
      const color = ['#e14a51','#4389ce','#32a271'][Math.max(0,index-1)%3];
      if ({str(native_source).lower()}) {{
        const source = document.createElement('canvas');
        source.width = 16; source.height = 24;
        const pixels = source.getContext('2d');
        pixels.fillStyle = color;
        pixels.fillRect(0,0,16,24);
        pixels.fillStyle = '#151e2b';
        pixels.fillRect(0,0,2,2);
        context.drawImage(source,0,0,16,24,0,0,32,48.5);
        // The renderer can change its work Canvas immediately after drawing.
        pixels.fillStyle = 'white';
        pixels.fillRect(0,0,16,24);
        if (index === {json.dumps(overlay_slot)}) {{
          context.fillStyle = 'black';
          context.fillRect(0,0,4,4);
        }}
      }} else {{
        context.fillStyle = color;
        context.fillRect(0,0,32,48);
      }}
      page.classList.add('mode-loaded','mode-rendered');
    }};
    const update = () => {{
      const first = Number(seek.max) - Number(seek.value);
      for (let index = 0; index < pages.length; index++) {{
        const active = index >= first && index < Math.min(first + width, pages.length);
        const left = active ? (spread ? (index === first ? 400 : 0) : 0) : 3000 + index * 450;
        pages[index].style.left = left + 'px';
        if (active && roles[index] === 'body') paint(index);
      }}
      current.textContent = String(first + 1);
      root.classList.toggle('mode-last-page', {str(terminal).lower()} && Number(seek.value) === Number(seek.min));
    }};
    seek.addEventListener('input', update);
    seek.addEventListener('change', update);
    update();
  </script>
</body></html>'''


async def _install_document_route(
    browser_context, monkeypatch, *, presentation="spread", initial_value=None, page_roles=None,
    terminal=True, native_source=False, overlay_slot=None,
):
    body = _fixture_html(
        presentation=presentation, initial_value=initial_value, page_roles=page_roles,
        terminal=terminal, native_source=native_source, overlay_slot=overlay_slot,
    )

    async def serve(route):
        request = route.request
        if request.url == EPISODE_URL and request.method == "GET":
            await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)
        else:
            await route.abort()

    await browser_context.route(f"{BASE}/**", serve)

    async def continue_to_fixture(route):
        await route.fallback()

    monkeypatch.setattr(
        championcross_adapter,
        "_fetch_main_document_response_without_redirect",
        continue_to_fixture,
    )


async def _prepare_fixture(
    browser_context, page, monkeypatch, *, presentation="spread", initial_value=None, page_roles=None,
    terminal=True,
):
    await _install_document_route(
        browser_context, monkeypatch, presentation=presentation, initial_value=initial_value,
        page_roles=page_roles, terminal=terminal,
    )
    adapter = ChampioncrossAdapter()
    await adapter.prepare_page(page)
    target = adapter.resolve_initial_navigation_url(EPISODE_URL)
    response = await page.goto(target, wait_until="commit")
    assert response is not None and response.status == 200
    return adapter


def _make_batch(tmp_path):
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work = catalog.create_work(
        WorkInput(work_key="championcross-work-fixture", title="Catalog Work")
    )
    sources = []
    rows = [
        (EPISODE_ID, "free", True, None),
        ("4c540e7f913c1", "quota", True, "2099-11-22T12:00:00+09:00"),
        ("1111111111111", "paid", True, "2099-11-22T12:00:00+09:00"),
        ("2222222222222", "quota", True, "2026-11-21T12:00:00+09:00"),
        ("3333333333333", "unknown", True, None),
        ("4444444444444", "free", False, None),
    ]
    for position, (episode_id, access_mode, available, grant) in enumerate(rows, start=1):
        item = catalog.create_item(
            ItemInput(item_title=f"Fixture episode {position}", kind="episode", order_label=str(position)),
            work_id=work.id,
        )
        source = catalog.create_source(
            SourceInput(
                site="championcross",
                external_id=f"{WORK_ID}:{episode_id}",
                discovery_key="championcross-fixture",
                access_mode=access_mode,
                access_granted_until=grant,
                available=available,
                display_position=position,
            ),
            item_id=item.id,
        )
        target = catalog.create_source_target(
            SourceTargetInput(
                backend="web",
                locator=f"{BASE}/episodes/{episode_id}",
            ),
            source_id=source.id,
        )
        sources.append((item, source, target))

    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    watchlist.add(
        key="championcross-fixture",
        work_key=work.work_key,
        site="championcross",
        url=f"{BASE}/series/{WORK_ID}",
        label="Catalog Work",
    )
    reconciler = ScopeReconciler(watchlist, catalog)
    preview = reconciler.preview(work.work_key)
    assert preview.ready, preview.blockers
    reconciler.apply(preview)

    policies = SitePolicyRegistry()
    policies.register("championcross", ChampioncrossSitePolicy)
    adapters = AdapterRegistry()
    adapters.register("championcross", ChampioncrossAdapter)
    plan = BatchPlanner(catalog, policies, watchlist=watchlist).plan(
        site="championcross", now=NOW
    )
    executor = BatchExecutor(
        catalog,
        policies,
        adapters,
        package_function=package_crawl_output,
        watchlist=watchlist,
        library_dir=tmp_path / "Books",
        runtime_settings=SiteRuntimeSettings(
            page_turn_delay_ms=0,
            inter_candidate_delay_ms=0,
        ),
    )
    return catalog, executor, plan, sources


async def _capture_one(adapter: ChampioncrossAdapter, page) -> tuple[int, ...]:
    assert await adapter.detect_state(page) is PageState.CONTENT
    identity = await adapter.get_content_identity(page)
    captures = await adapter.capture_page(page)
    assert captures
    assert all(item.data.startswith(b"\x89PNG\r\n\x1a\n") for item in captures)
    assert all(item.mime_type == "image/png" and item.file_extension == ".png" for item in captures)
    assert identity.page_number is not None
    return tuple(identity.page_id.split(","))


async def test_spread_rewinds_captures_body_png_in_order_and_requires_end(
    browser_context, browser_page, monkeypatch
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    adapter = await _prepare_fixture(
        browser_context, browser_page, monkeypatch, presentation="spread", initial_value=1
    )

    await adapter.initialize(browser_page)
    assert (await browser_page.locator(".-cv-input-seek").input_value()) == "7"
    assert await browser_page.locator('.-cv-page[data-slot="2"] canvas').count() == 0
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    assert await adapter.get_content_context(browser_page) == await adapter.get_content_context(browser_page)
    first_identity = await adapter.get_content_identity(browser_page)
    first = await adapter.capture_page(browser_page)
    assert first is not None and len(first) == 1
    assert first_identity.page_id == "1"

    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, first_identity)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    assert await browser_page.locator('.-cv-page[data-slot="2"] canvas').count() == 1
    second_identity = await adapter.get_content_identity(browser_page)
    second = await adapter.capture_page(browser_page)
    assert second is not None and len(second) == 2
    assert second_identity.page_id == "2,3"
    assert first[0].data != second[0].data

    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, second_identity)
    assert await browser_page.locator(".-cv-input-seek").input_value() == "1"
    assert await adapter.detect_state(browser_page) is PageState.END
    debug = await adapter.collect_debug_metadata(browser_page)
    assert debug["capture_mode"] == "rendered_canvas_png"
    assert debug["captured_body_slots"] == [2, 3]
    assert debug["end_verified"] is True


async def test_observed_viewer_feature_modes_do_not_change_rtl_layout_proof(
    browser_context, browser_page, monkeypatch
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    adapter = await _prepare_fixture(browser_context, browser_page, monkeypatch)
    witnessed_modes = [
        "mode-app-link-comimaga",
        "mode-disable-toc",
        "mode-glimpse-bottom",
        "mode-has-first-ep",
        "mode-has-good-page",
        "mode-has-next-ep",
        "mode-has-pr",
        "mode-has-prev-ep",
        "mode-lang-ja",
        "mode-lastad-page",
        "mode-nav-open",
        "mode-no-toc",
        "mode-prelast-ad",
        "mode-skip-next-confirm",
        "mode-top-pr-page",
        "mode-use-glimpse-bottom",
        "mode-vh-change",
    ]
    await browser_page.locator(".-cv").evaluate(
        "(root, modes) => root.classList.add(...modes)", witnessed_modes
    )

    await adapter.initialize(browser_page)
    await browser_page.locator(".-cv").evaluate(
        "root => root.classList.add('mode-has-comic-info')"
    )

    assert await adapter.detect_state(browser_page) is PageState.CONTENT


async def test_body_and_comic_info_spread_accepts_observed_late_modes(
    browser_context, browser_page, monkeypatch
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    adapter = await _prepare_fixture(
        browser_context,
        browser_page,
        monkeypatch,
        page_roles=["top-pr", "body", "body", "body", "body", "ci", "pr", "good", "last"],
    )
    await adapter.initialize(browser_page)
    first = await adapter.get_content_identity(browser_page)
    await adapter.capture_page(browser_page)
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, first)
    second = await adapter.get_content_identity(browser_page)
    await adapter.capture_page(browser_page)
    await browser_page.locator(".-cv").evaluate(
        "root => root.classList.add('mode-ci-page', 'mode-pr-page')"
    )

    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, second)

    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    assert (await adapter.get_content_identity(browser_page)).page_id == "4"


@pytest.mark.parametrize("unwitnessed_mode", ["mode-dir-ltr", "mode-unknown-layout"])
async def test_unwitnessed_or_opposite_viewer_mode_stops(
    browser_context, browser_page, monkeypatch, unwitnessed_mode
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    adapter = await _prepare_fixture(browser_context, browser_page, monkeypatch)
    await browser_page.locator(".-cv").evaluate(
        "(root, mode) => root.classList.add(mode)", unwitnessed_mode
    )

    with pytest.raises(UnknownPageStateError, match="witnessed RTL layout"):
        await adapter.initialize(browser_page)


@pytest.mark.parametrize(
    ("native_source", "overlay_slot", "encoder_unavailable", "expected_modes"),
    [
        (False, None, False, ("rendered_canvas_png",) * 3),
        (True, None, False, ("source_canvas_lossless_vp8l",) * 3),
        (True, 3, False, ("source_canvas_lossless_vp8l",) + ("rendered_canvas_png",) * 2),
        (True, None, True, ("source_canvas_png",) * 3),
    ],
    ids=("no-draw-proof", "native-webp", "whole-spread-fallback", "native-png"),
)
async def test_core_runner_records_capture_provenance_and_exact_pixels(
    browser_context, browser_page, monkeypatch, tmp_path,
    native_source, overlay_slot, encoder_unavailable, expected_modes,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    await _install_document_route(
        browser_context, monkeypatch, native_source=native_source, overlay_slot=overlay_slot
    )
    if encoder_unavailable:
        monkeypatch.setattr(championcross_adapter, "encode_native_webp", lambda *a, **k: None)
    adapter = ChampioncrossAdapter()
    output_dir = tmp_path / "championcross-run"
    result = await CrawlerRunner(
        RunConfig(
            site="championcross",
            source_url=EPISODE_URL,
            output_dir=output_dir,
            diagnostics_dir=tmp_path / "diagnostics",
            access_strategy="direct",
            max_pages=3,
            page_turn_delay_ms=0,
            page_change_timeout_ms=3_000,
            navigation_timeout_ms=3_000,
        )
    ).run(browser_page, adapter)

    assert result.stop_state is PageState.END
    assert len(result.pages) == 3
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_url"] == EPISODE_URL
    assert [page["sequence"] for page in manifest["pages"]] == [1, 2, 3]
    assert [page["identity"]["page_id"] for page in manifest["pages"]] == ["1", "2,3", "2,3"]
    colors = [(225, 74, 81), (67, 137, 206), (50, 162, 113)]
    for page, capture_mode, color in zip(manifest["pages"], expected_modes, colors, strict=True):
        assert page["metadata"]["capture_mode"] == capture_mode
        path = output_dir / page["file"]
        if capture_mode == "source_canvas_lossless_vp8l":
            assert (page["mime_type"], path.suffix) == ("image/webp", ".webp")
            assert path.read_bytes()[8:16] == b"WEBPVP8L"
        else:
            assert (page["mime_type"], path.suffix) == ("image/png", ".png")
        rendered = capture_mode == "rendered_canvas_png"
        dimensions = (32, 48) if rendered else (16, 24)
        assert (page["width"], page["height"]) == dimensions
        with Image.open(path) as image:
            assert image.size == dimensions
            rgb = image.convert("RGB")
            if rendered:
                assert rgb.getpixel((8, 12)) == color
            else:
                expected_pixels = Image.new("RGB", dimensions, color)
                expected_pixels.paste((21, 30, 43), (0, 0, 2, 2))
                assert rgb.tobytes() == expected_pixels.tobytes()


async def test_free_only_batch_plans_executes_packages_and_completes_catalog(
    browser_context, browser_page, monkeypatch, tmp_path
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    await _install_document_route(browser_context, monkeypatch, native_source=True)
    catalog, executor, plan, sources = _make_batch(tmp_path)

    assert len(plan.candidates) == 1
    candidate = plan.candidates[0]
    assert candidate.source_id == sources[0][1].id
    assert candidate.access_strategy == "direct"
    assert candidate.quota_resource is None
    assert catalog.get_work(catalog.get_item(candidate.item_id).work_id).genre is None
    assert candidate.metadata.get("genre") is None
    assert plan.quota_count == 0
    assert {source.access_mode for _, source, _ in sources[1:]} >= {
        "quota", "paid", "unknown"
    }

    result = await executor.execute_candidate(
        browser_page,
        candidate,
        output_root=tmp_path / "batch-output",
        library_dir=tmp_path / "Books",
        max_pages=3,
        now=NOW,
    )

    assert result.page_count == 3
    assert result.stop_reason == "end"
    assert result.archive_path.is_file()
    assert result.archive_path.parent.parent.name == "漫画"
    assert result.status_path.is_file()
    assert catalog.get_item(candidate.item_id).status == "completed"
    assert catalog.get_source(candidate.source_id).quota_started_at is None
    assert catalog.get_source(candidate.source_id).access_granted_until is None
    assert len(catalog.list_crawl_runs(item_id=candidate.item_id, status="succeeded")) == 1
    assert len(catalog.list_artifacts(item_id=candidate.item_id, state="present")) == 1
    assert all(catalog.get_item(item.id).status == "pending" for item, _, _ in sources[1:])
    with zipfile.ZipFile(result.archive_path) as archive:
        names = archive.namelist()
        assert len(names) == 3
        assert archive.testzip() is None
        assert all(name.endswith(".webp") for name in names)
        assert all(archive.read(name)[8:16] == b"WEBPVP8L" for name in names)


async def test_batch_without_verified_end_keeps_item_pending_and_unpackaged(
    browser_context, browser_page, monkeypatch, tmp_path
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    await _install_document_route(browser_context, monkeypatch, terminal=False)
    monkeypatch.setattr(championcross_adapter, "VIEWER_TIMEOUT_MS", 350)
    monkeypatch.setattr(championcross_adapter, "VIEWER_POLL_MS", 20)
    monkeypatch.setattr(championcross_adapter, "STABILITY_INTERVAL_MS", 10)
    catalog, executor, plan, _sources = _make_batch(tmp_path)
    candidate = plan.candidates[0]

    with pytest.raises(CandidateExecutionError):
        await executor.execute_candidate(
            browser_page,
            candidate,
            output_root=tmp_path / "batch-output",
            library_dir=tmp_path / "Books",
            max_pages=3,
            now=NOW,
        )

    assert catalog.get_item(candidate.item_id).status == "pending"
    assert catalog.list_artifacts(item_id=candidate.item_id, state="present") == []
    assert len(catalog.list_crawl_runs(item_id=candidate.item_id, status="failed")) == 1
    assert not list((tmp_path / "Books").rglob("*.zip"))
    assert catalog.get_source(candidate.source_id).quota_started_at is None
    assert catalog.get_source(candidate.source_id).access_granted_until is None


async def test_single_reader_skips_observed_top_blank_without_capturing_it(
    browser_context, browser_page, monkeypatch
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    adapter = await _prepare_fixture(
        browser_context, browser_page, monkeypatch, presentation="single", initial_value=8
    )
    await adapter.initialize(browser_page)
    assert await adapter.detect_state(browser_page) is PageState.AD
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, None)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    identity = await adapter.get_content_identity(browser_page)
    capture = await adapter.capture_page(browser_page)
    assert identity.page_id == "1"
    assert capture is not None and len(capture) == 1


async def test_odd_spread_uses_single_terminal_slot_and_excludes_ads(
    browser_context, browser_page, monkeypatch
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    roles = ["top-pr", "body", "body", "body", "ci", "pr", "prelast-ad", "good", "last"]
    adapter = await _prepare_fixture(
        browser_context, browser_page, monkeypatch, presentation="spread", page_roles=roles
    )
    await adapter.initialize(browser_page)
    assert await browser_page.locator(".-cv-input-seek").get_attribute("max") == "9"
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    first = await adapter.get_content_identity(browser_page)
    capture1 = await adapter.capture_page(browser_page)
    assert first.page_id == "1"
    assert capture1 is not None and len(capture1) == 1

    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, first)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    second = await adapter.get_content_identity(browser_page)
    capture2 = await adapter.capture_page(browser_page)
    assert second.page_id == "2,3"
    assert capture2 is not None and len(capture2) == 2

    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, second)
    assert await browser_page.locator(".-cv-input-seek").input_value() == "1"
    assert await adapter.detect_state(browser_page) is PageState.END


async def test_public_access_and_work_drift_fail_before_capture_or_end(
    browser_context, browser_page, monkeypatch
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    adapter = await _prepare_fixture(browser_context, browser_page, monkeypatch)
    await adapter.initialize(browser_page)
    await browser_page.locator("[data-e2e='eliFreeBadge']").evaluate(
        "node => { node.textContent = '今なら無料'; }"
    )
    with pytest.raises(UnknownPageStateError, match="direct public free access"):
        await adapter.capture_page(browser_page)

    await browser_page.locator("[data-e2e='eliFreeBadge']").evaluate(
        "node => { node.textContent = '無料'; }"
    )
    await browser_page.locator(".-cv").evaluate(
        "root => { root.dataset.seriesId = '0000000000000'; }"
    )
    with pytest.raises(UnknownPageStateError, match="changed work or episode"):
        await adapter.detect_state(browser_page)


@pytest.mark.parametrize("gate", ["charge", "login"])
async def test_visible_access_gate_blocks_a_stale_free_row(
    browser_context, browser_page, monkeypatch, gate
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    adapter = await _prepare_fixture(browser_context, browser_page, monkeypatch)
    await adapter.initialize(browser_page)
    if gate == "charge":
        await browser_page.locator("body").evaluate(
            "body => body.insertAdjacentHTML('beforeend', '<button class=\"ep-charge-act-btn mode-waitfree\">待つ</button>')"
        )
    else:
        await browser_page.locator("body").evaluate(
            "body => body.insertAdjacentHTML('beforeend', '<div role=\"dialog\"><button>ログインして読む</button></div>')"
        )
    with pytest.raises(UnknownPageStateError, match="direct public free access"):
        await adapter.capture_page(browser_page)


async def test_access_drift_before_terminal_prevents_successful_end(
    browser_context, browser_page, monkeypatch
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    adapter = await _prepare_fixture(browser_context, browser_page, monkeypatch)
    await adapter.initialize(browser_page)
    first = await adapter.get_content_identity(browser_page)
    assert await adapter.capture_page(browser_page)
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, first)
    second = await adapter.get_content_identity(browser_page)
    assert await adapter.capture_page(browser_page)
    await browser_page.locator("[data-e2e='eliFreeBadge']").evaluate(
        "node => { node.textContent = '今なら無料'; }"
    )
    await adapter.go_next(browser_page)
    with pytest.raises(UnknownPageStateError, match="direct public free access"):
        await adapter.wait_for_change(browser_page, second)


async def test_duplicate_active_canvas_is_rejected(browser_context, browser_page, monkeypatch):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    adapter = await _prepare_fixture(browser_context, browser_page, monkeypatch)
    await adapter.initialize(browser_page)
    await browser_page.locator('.-cv-page[data-slot="1"]').evaluate(
        "page => page.appendChild(page.querySelector('canvas').cloneNode(true))"
    )
    monkeypatch.setattr(championcross_adapter, "VIEWER_TIMEOUT_MS", 350)
    with pytest.raises(UnknownPageStateError):
        await adapter.capture_page(browser_page)


async def test_nonselected_episode_navigation_is_blocked(browser_context, browser_page, monkeypatch):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    adapter = await _prepare_fixture(browser_context, browser_page, monkeypatch)
    await adapter.initialize(browser_page)
    with pytest.raises(PlaywrightError):
        await browser_page.goto(f"{BASE}/episodes/4c540e7f913c1", wait_until="commit")
    with pytest.raises(UnknownPageStateError, match="unexpected request or navigation"):
        await adapter.detect_state(browser_page)


async def test_reader_telemetry_is_aborted_but_other_episode_writes_are_fatal(
    browser_context, browser_page, monkeypatch
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    adapter = await _prepare_fixture(browser_context, browser_page, monkeypatch)
    await adapter.initialize(browser_page)
    await browser_context.route(f"{BASE}/api/**", lambda route: route.fulfill(status=200))
    for path in (
        "/api/missions",
        f"/api/episodes/{EPISODE_ID}/read?reader=fixture",
        f"/api/episodes/{EPISODE_ID}/readCompleted",
    ):
        assert await browser_page.evaluate(
            """async (path) => {
              try { await fetch(path, {method:'POST'}); return 'sent'; }
              catch (_) { return 'aborted'; }
            }""",
            path,
        ) == "aborted"
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    await browser_page.evaluate(
        """async () => {
          try { await fetch('/api/episodes/4c540e7f913c1/readCompleted', {method:'POST'}); }
          catch (_) { /* all other first-party writes fail closed */ }
        }"""
    )
    with pytest.raises(UnknownPageStateError, match="unexpected request or navigation"):
        await adapter.detect_state(browser_page)
