import json
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
import pytest_asyncio
from playwright.async_api import Browser, Page

from screenshot_crawler.core.errors import (
    MaxPagesExceededError,
    PageChangeTimeoutError,
    SameContentExceededError,
    UnknownPageStateError,
)
from screenshot_crawler.core.models import ContentContext, ContentIdentity, RunConfig
from screenshot_crawler.core.resume import CaptureSession
from screenshot_crawler.core.runner import CrawlerRunner
from screenshot_crawler.core.state import PageState
from screenshot_crawler.site_adapters.base import SiteAdapter
from screenshot_crawler.site_adapters.mangaone.adapter import MangaOneAdapter

pytestmark = pytest.mark.asyncio(loop_scope="module")

_IMAGE = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' "
    "width='200' height='300'%3E%3Crect width='200' height='300' fill='%23bada55'/%3E%3C/svg%3E"
)
_IMAGE_ALT = _IMAGE.replace("%23bada55", "%23255f9a")


@pytest_asyncio.fixture(loop_scope="module")
async def browser_page(integration_browser: Browser) -> Page:
    context = await integration_browser.new_context(viewport={"width": 800, "height": 600})
    page = await context.new_page()
    try:
        yield page
    finally:
        await page.close()
        await context.close()


class LocalViewerAdapter(SiteAdapter):
    def __init__(self, *, spread: bool = False) -> None:
        self.spread = spread

    async def initialize(self, page: Page) -> None:
        await page.wait_for_function("document.body.dataset.state !== undefined")
        await page.wait_for_function(
            "Array.from(document.images).every(image => image.complete && image.naturalWidth > 0)"
        )

    async def detect_state(self, page: Page) -> PageState:
        value = await page.locator("body").get_attribute("data-state")
        return PageState(value or PageState.UNKNOWN.value)

    async def get_capture_target(self, page: Page):
        return page.locator("#single")

    async def get_capture_targets(self, page: Page):
        if self.spread:
            return page.locator("#right"), page.locator("#left")
        return (await self.get_capture_target(page),)

    async def get_content_identity(self, page: Page) -> ContentIdentity:
        body = page.locator("body")
        page_id = await body.get_attribute("data-identity")
        return ContentIdentity(page_id=page_id or None, source_id="fixture")

    async def get_content_context(self, page: Page) -> ContentContext:
        return ContentContext(content_id="fixture")

    async def go_next(self, page: Page) -> None:
        await page.locator("#next").click()

    async def wait_for_change(
        self, page: Page, previous_identity: ContentIdentity | None
    ) -> None:
        for _ in range(20):
            state = await self.detect_state(page)
            if state is not PageState.LOADING:
                return
            await page.wait_for_timeout(10)
        raise PageChangeTimeoutError("local fixture remained loading")


def local_viewer_html(steps: list[dict[str, object]]) -> str:
    serialized = json.dumps(steps)
    default_image = json.dumps(_IMAGE)
    return f"""
    <style>
      body {{ margin: 0; }}
      img {{ width: 200px; height: 300px; object-fit: fill; }}
      #right, #left {{ position: fixed; left: 0; top: 0; }}
      #next {{ position: fixed; left: 400px; top: 0; z-index: 5; }}
    </style>
    <img id="single" src="{_IMAGE}">
    <img id="right" src="{_IMAGE}" hidden>
    <img id="left" src="{_IMAGE}" hidden>
    <button id="next" type="button">next</button>
    <script>
      const steps = {serialized};
      let index = 0;
      function render() {{
        const step = steps[index];
        document.body.dataset.state = step.state;
        document.body.dataset.identity = step.identity || '';
        for (const image of document.querySelectorAll('img')) {{
          image.src = step.image || {default_image};
        }}
        document.querySelector('#single').hidden = step.state !== 'content' || !!step.spread;
        document.querySelector('#right').hidden = step.state !== 'content' || !step.spread;
        document.querySelector('#left').hidden = step.state !== 'content' || !step.spread;
        if (step.auto_to !== undefined) {{
          setTimeout(() => {{ index = step.auto_to; render(); }}, step.delay || 20);
        }}
      }}
      document.querySelector('#next').addEventListener('click', () => {{
        if (index + 1 < steps.length) {{ index += 1; render(); }}
      }});
      render();
    </script>
    """


async def install_route(page: Page, url: str, body: str) -> None:
    async def fulfill(route) -> None:
        await route.fulfill(body=body, content_type="text/html")

    await page.route(url, fulfill)


@pytest.mark.parametrize("persistent", [False, True])
async def test_batch_retries_one_real_click_timeout_with_a_fresh_page(
    integration_browser: Browser, tmp_path: Path, persistent: bool,
) -> None:
    from screenshot_crawler import cli
    from screenshot_crawler.batch import BatchExecutor, BatchPlanner
    from screenshot_crawler.batch.metrics import BatchMetricsWriter
    from screenshot_crawler.catalog import (
        CatalogService,
        ItemInput,
        SourceInput,
        SourceTargetInput,
        WorkInput,
    )
    from screenshot_crawler.runtime_settings import SiteRuntimeSettings
    from screenshot_crawler.site_adapters.registry import AdapterRegistry
    from screenshot_crawler.site_policies import MangaOneSitePolicy, SitePolicyRegistry
    from tests.helpers.acquisition_scope import synchronized_legacy_watchlist

    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work = catalog.create_work(WorkInput(work_key="retry-fixture", title="Retry fixture", genre="manga"))
    item = catalog.create_item(ItemInput(order_key="01", order_label="1"), work_id=work.id)
    source = catalog.create_source(SourceInput(site="mangaone", external_id="1", access_mode="free"), item_id=item.id)
    url = "https://local-viewer.test/episode"
    catalog.create_source_target(SourceTargetInput(backend="web", locator=url), source_id=source.id)
    next_item = catalog.create_item(ItemInput(order_key="02", order_label="2"), work_id=work.id)
    next_source = catalog.create_source(
        SourceInput(site="mangaone", external_id="2", access_mode="free"), item_id=next_item.id,
    )
    next_url = "https://local-viewer.test/episode-2"
    catalog.create_source_target(SourceTargetInput(backend="web", locator=next_url), source_id=next_source.id)
    watchlist = synchronized_legacy_watchlist(catalog)
    policies = SitePolicyRegistry()
    policies.register("mangaone", MangaOneSitePolicy)
    adapters = AdapterRegistry()
    pages = []

    class Adapter(LocalViewerAdapter):
        async def configure_run(self, page, access_strategy):
            assert access_strategy == "direct"

        async def go_next(self, page):
            await page.locator("#next").click(timeout=80)

    adapters.register("mangaone", Adapter)
    executor = BatchExecutor(
        catalog, policies, adapters, watchlist=watchlist,
        library_dir=tmp_path / "Books",
        runtime_settings=SiteRuntimeSettings(page_turn_delay_ms=0),
    )
    plan = BatchPlanner(catalog, policies, watchlist=watchlist, library_dir=tmp_path / "Books").plan(site="mangaone")
    assert [candidate.item_id for candidate in plan.candidates] == [item.id, next_item.id]
    context = await integration_browser.new_context()

    async def route(route):
        html = local_viewer_html([
            {"state": "content", "identity": "p1"},
            {"state": "content", "identity": "p2", "image": _IMAGE_ALT},
            {"state": "end"},
        ])
        if route.request.url == url and (persistent or len(pages) == 1):
            html += '<div style="position:fixed;inset:0;z-index:99999;background:transparent"></div>'
        await route.fulfill(body=html, content_type="text/html")

    await context.route(url, route)
    await context.route(next_url, route)

    class Session:
        async def new_page(self):
            page = await context.new_page()
            pages.append(page)
            return page

        async def close_page(self, page):
            await page.close()

    args = SimpleNamespace(
        output_root=tmp_path / "batch", library_dir=tmp_path / "Books",
        max_pages=5, max_same_content=2, keep_open=False,
    )
    metrics = BatchMetricsWriter(tmp_path / "metrics", site="mangaone")
    try:
        assert await cli._execute_batch_candidates(
            args, Session(), executor, plan.candidates, phase="fixture",
            metrics=metrics, inter_candidate_delay_ms=0,
        ) == (2, True)
        metrics.finish()
    finally:
        metrics.close()
        await context.close()
    assert len(pages) == 3 and all(page.is_closed() for page in pages)
    runs = catalog.list_crawl_runs(source_id=source.id)
    assert [run.status for run in runs] == ["failed", "failed" if persistent else "succeeded"]
    assert len(catalog.list_artifacts(item_id=item.id)) == (0 if persistent else 1)
    assert catalog.get_item(item.id).status == ("pending" if persistent else "completed")
    assert [run.status for run in catalog.list_crawl_runs(source_id=next_source.id)] == ["succeeded"]
    assert catalog.get_item(next_item.id).status == "completed"
    with ZipFile(catalog.list_artifacts(item_id=next_item.id)[0].locator) as archive:
        assert len([name for name in archive.namelist() if name.endswith(".png")]) == 2
    outputs = list((tmp_path / "batch" / "mangaone").iterdir())
    # Successful packaging removes only its own run directory; failed attempts remain.
    assert len(outputs) == (2 if persistent else 1)
    assert all((output / "manifest.json").is_file() for output in outputs)
    assert sum((output / "diagnostics" / "error.txt").is_file() for output in outputs) == (2 if persistent else 1)
    if not persistent:
        with ZipFile(catalog.list_artifacts(item_id=item.id)[0].locator) as archive:
            assert len([name for name in archive.namelist() if name.endswith(".png")]) == 2


@pytest.mark.parametrize(
    ("steps", "expected_pages", "expected_stop"),
    [
        (
            [
                {"state": "content", "identity": "p1"},
                {"state": "content", "identity": "p2", "image": _IMAGE_ALT},
                {"state": "end"},
            ],
            2,
            PageState.END,
        ),
        (
            [
                {"state": "content", "identity": "p1"},
                {"state": "ad"},
                {"state": "content", "identity": "p2", "image": _IMAGE_ALT},
                {"state": "end"},
            ],
            2,
            PageState.END,
        ),
        (
            [
                {"state": "content", "identity": "p1"},
                {"state": "content", "identity": "p2", "image": _IMAGE_ALT},
                {"state": "next_content"},
            ],
            2,
            PageState.NEXT_CONTENT,
        ),
        (
            [
                {"state": "content", "identity": "p1"},
                {"state": "loading", "auto_to": 2},
                {"state": "content", "identity": "p2", "image": _IMAGE_ALT},
                {"state": "end"},
            ],
            2,
            PageState.END,
        ),
    ],
)
async def test_runner_local_dom_state_flows(
    browser_page: Page,
    tmp_path: Path,
    steps: list[dict[str, object]],
    expected_pages: int,
    expected_stop: PageState,
) -> None:
    url = "http://fixture.test/viewer"
    await install_route(browser_page, url, local_viewer_html(steps))
    result = await CrawlerRunner(
        RunConfig(
            site="fixture",
            source_url=url,
            output_dir=tmp_path / "run",
            diagnostics_dir=tmp_path / "diagnostics",
            page_turn_delay_ms=0,
        )
    ).run(browser_page, LocalViewerAdapter())

    assert result.stop_state is expected_stop
    assert len(result.pages) == expected_pages
    assert len(list((tmp_path / "run").glob("page-*.png"))) == expected_pages


async def test_capture_session_records_reader_time_through_browser_close(
    browser_page: Page, tmp_path: Path,
) -> None:
    url = "http://fixture.test/viewer"
    await install_route(browser_page, url, local_viewer_html([
        {"state": "content", "identity": "p1"}, {"state": "end"},
    ]))
    clock = 10.0
    output_dir = tmp_path / "run"
    session = CaptureSession(
        output_dir, "fixture", {}, source_url=url, site="fixture", seconds=590,
        clock=lambda: clock,
    )

    class TimedViewer(LocalViewerAdapter):
        async def configure_capture_session(self, page: Page, capture_session: CaptureSession) -> None:
            assert capture_session is session

        async def initialize(self, page: Page) -> None:
            session.start()
            await super().initialize(page)

        async def get_resume_checkpoint(self, page: Page) -> dict[str, str]:
            position = (await self.get_content_identity(page)).page_id
            assert position is not None
            return {"position": position}

    def reader_closed(_page: Page) -> None:
        nonlocal clock
        clock = 15.0

    browser_page.on("close", reader_closed)
    result = await CrawlerRunner(RunConfig(
        "fixture", url, output_dir, tmp_path / "diagnostics",
        page_turn_delay_ms=0, capture_session=session,
    )).run(browser_page, TimedViewer())

    assert result.stop_state is PageState.END
    assert browser_page.is_closed()
    assert session.reader_elapsed_seconds == 5


async def test_runner_local_dom_saves_spread_parts_with_same_pixels(
    browser_page: Page,
    tmp_path: Path,
) -> None:
    url = "http://fixture.test/spread"
    await install_route(
        browser_page,
        url,
        local_viewer_html(
            [
                {"state": "content", "identity": "spread-1", "spread": True},
                {"state": "end"},
            ]
        ),
    )

    result = await CrawlerRunner(
        RunConfig(
            site="fixture",
            source_url=url,
            output_dir=tmp_path / "run",
            diagnostics_dir=tmp_path / "diagnostics",
            page_turn_delay_ms=0,
        )
    ).run(browser_page, LocalViewerAdapter(spread=True))

    assert result.stop_state is PageState.END
    assert len(result.pages) == 2
    assert [page.metadata["part"] for page in result.pages] == [1, 2]


async def test_runner_local_dom_same_identity_hits_same_content_guard(
    browser_page: Page,
    tmp_path: Path,
) -> None:
    url = "http://fixture.test/same"
    await install_route(
        browser_page,
        url,
        local_viewer_html(
            [
                {"state": "content", "identity": "same"},
                {"state": "content", "identity": "same"},
            ]
        ),
    )

    with pytest.raises(SameContentExceededError, match="same content"):
        await CrawlerRunner(
            RunConfig(
                site="fixture",
                source_url=url,
                output_dir=tmp_path / "run",
                diagnostics_dir=tmp_path / "diagnostics",
                page_turn_delay_ms=0,
                max_same_content=2,
            )
        ).run(browser_page, LocalViewerAdapter())


async def test_runner_local_dom_unknown_state_stops_without_capture(
    browser_page: Page,
    tmp_path: Path,
) -> None:
    url = "http://fixture.test/unknown"
    await install_route(
        browser_page,
        url,
        local_viewer_html([{"state": "unknown"}]),
    )

    with pytest.raises(UnknownPageStateError):
        await CrawlerRunner(
            RunConfig(
                site="fixture",
                source_url=url,
                output_dir=tmp_path / "run",
                diagnostics_dir=tmp_path / "diagnostics",
                page_turn_delay_ms=0,
            )
        ).run(browser_page, LocalViewerAdapter())

    assert not list((tmp_path / "run").glob("page-*.png"))


async def test_runner_local_dom_unresolved_loading_times_out(
    browser_page: Page,
    tmp_path: Path,
) -> None:
    url = "http://fixture.test/loading"
    await install_route(
        browser_page,
        url,
        local_viewer_html([{"state": "loading"}]),
    )

    with pytest.raises(PageChangeTimeoutError, match="Loading state"):
        await CrawlerRunner(
            RunConfig(
                site="fixture",
                source_url=url,
                output_dir=tmp_path / "run",
                diagnostics_dir=tmp_path / "diagnostics",
                page_turn_delay_ms=0,
                retry_count=1,
            )
        ).run(browser_page, LocalViewerAdapter())


@pytest.mark.parametrize("terminal_state", [PageState.END, PageState.NEXT_CONTENT])
async def test_runner_local_dom_exact_max_pages_can_stop(
    browser_page: Page,
    tmp_path: Path,
    terminal_state: PageState,
) -> None:
    url = f"http://fixture.test/max-{terminal_state.value}"
    await install_route(
        browser_page,
        url,
        local_viewer_html(
            [
                {"state": "content", "identity": "p1"},
                {"state": "content", "identity": "p2", "image": _IMAGE_ALT},
                {"state": terminal_state.value},
            ]
        ),
    )
    result = await CrawlerRunner(
        RunConfig(
            site="fixture",
            source_url=url,
            output_dir=tmp_path / "run",
            diagnostics_dir=tmp_path / "diagnostics",
            page_turn_delay_ms=0,
            max_pages=2,
        )
    ).run(browser_page, LocalViewerAdapter())

    assert len(result.pages) == 2
    assert result.stop_state is terminal_state


async def test_runner_local_dom_content_after_max_pages_fails(
    browser_page: Page,
    tmp_path: Path,
) -> None:
    url = "http://fixture.test/max-exceeded"
    await install_route(
        browser_page,
        url,
        local_viewer_html(
            [
                {"state": "content", "identity": "p1"},
                {"state": "content", "identity": "p2", "image": _IMAGE_ALT},
            ]
        ),
    )

    with pytest.raises(MaxPagesExceededError):
        await CrawlerRunner(
            RunConfig(
                site="fixture",
                source_url=url,
                output_dir=tmp_path / "run",
                diagnostics_dir=tmp_path / "diagnostics",
                page_turn_delay_ms=0,
                max_pages=1,
            )
        ).run(browser_page, LocalViewerAdapter())


def mangaone_html() -> str:
    return f"""
    <title>Fixture 第1話</title>
    <div class="viewer-container" style="width: 600px; height: 500px;">
      <img alt="page_0" src="{_IMAGE}" style="width: 200px; height: 300px;">
    </div>
    """


def mangaone_terminal_html(marker: str) -> str:
    return f"""
    <title>Fixture</title>
    <div class="viewer-container" style="width: 600px; height: 500px; position: relative;">
      <img alt="page_0" src="{_IMAGE}" style="width: 200px; height: 300px;">
      {marker}
    </div>
    """


def mangaone_terminal_transition_html() -> str:
    return f"""
    <style>
      body {{ margin: 0; }}
      .viewer-container {{ width: 600px; height: 500px; position: relative; }}
      .viewer-container img {{ width: 200px; height: 300px; }}
      #page-1, #terminal {{ display: none; }}
    </style>
    <div class="viewer-container">
      <img id="page-0" alt="page_0" src="{_IMAGE}">
      <img id="page-1" alt="page_1" src="{_IMAGE_ALT}">
      <div id="terminal" class="bg-viewer-last-page" style="width: 100px; height: 100px;"></div>
    </div>
    <script>
      document.querySelector('.viewer-container').addEventListener('click', () => {{
        document.querySelector('#page-0').style.display = 'none';
        document.querySelector('#page-1').style.display = 'block';
        document.querySelector('#terminal').style.display = 'block';
        setTimeout(() => {{
          document.querySelector('#page-1').style.display = 'none';
        }}, 150);
      }}, {{ once: true }});
    </script>
    """


@pytest.mark.parametrize(
    "marker",
    [
        '<div class="bg-viewer-last-page" style="width: 100px; height: 100px;"></div>',
        '<img src="/assets/viewer/dialog/app-guidance-pc.png" style="width: 100px; height: 100px;">',
    ],
)
async def test_mangaone_visible_terminal_marker_becomes_end(
    browser_page: Page,
    marker: str,
) -> None:
    url = "http://manga-one.test/manga/work/chapter/terminal"
    await install_route(browser_page, url, mangaone_terminal_html(marker))
    await browser_page.goto(url)
    adapter = MangaOneAdapter()
    adapter.page_change_timeout_ms = 1_000
    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)

    await adapter.wait_for_change(browser_page, identity)

    assert await adapter.detect_state(browser_page) is PageState.END


async def test_mangaone_terminal_marker_wins_over_transient_page_identity(
    browser_page: Page,
) -> None:
    url = "http://manga-one.test/manga/work/chapter/transient-terminal"
    await install_route(browser_page, url, mangaone_terminal_transition_html())
    await browser_page.goto(url)
    adapter = MangaOneAdapter()
    adapter.page_change_timeout_ms = 1_000
    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)

    await adapter.wait_for_change(browser_page, identity)

    assert await adapter.detect_state(browser_page) is PageState.END


async def test_mangaone_offscreen_terminal_marker_does_not_become_end(
    browser_page: Page,
) -> None:
    url = "http://manga-one.test/manga/work/chapter/offscreen-terminal"
    marker = (
        '<div class="bg-viewer-last-page" '
        'style="position: absolute; left: 900px; top: 0; width: 100px; height: 100px;"></div>'
    )
    await install_route(browser_page, url, mangaone_terminal_html(marker))
    await browser_page.goto(url)
    adapter = MangaOneAdapter()
    adapter.page_change_timeout_ms = 500
    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)

    with pytest.raises(PageChangeTimeoutError):
        await adapter.wait_for_change(browser_page, identity)


async def test_mangaone_terminal_marker_on_next_chapter_is_not_end(
    browser_page: Page,
) -> None:
    first_url = "http://manga-one.test/manga/work/chapter/first"
    second_url = "http://manga-one.test/manga/work/chapter/second"
    marker = '<div class="bg-viewer-last-page" style="width: 100px; height: 100px;"></div>'
    await install_route(browser_page, first_url, mangaone_html())
    await install_route(browser_page, second_url, mangaone_terminal_html(marker))
    await browser_page.goto(first_url)
    adapter = MangaOneAdapter()
    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)

    await browser_page.goto(second_url)
    await adapter.wait_for_change(browser_page, identity)

    assert await adapter.detect_state(browser_page) is PageState.NEXT_CONTENT


async def test_mangaone_image_gap_becomes_end_after_grace_period(
    browser_page: Page,
) -> None:
    url = "http://manga-one.test/manga/work/chapter/1"
    await install_route(browser_page, url, mangaone_html())
    await browser_page.goto(url)
    adapter = MangaOneAdapter()
    adapter.page_change_timeout_ms = 500
    adapter.end_grace_ms = 200
    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)
    await browser_page.locator("img[alt^='page_']").evaluate(
        "element => element.style.display = 'none'"
    )
    await adapter.go_next(browser_page)

    assert await adapter.detect_state(browser_page) is PageState.LOADING
    await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.END


async def test_mangaone_graceful_end_and_chapter_change_are_distinct(
    browser_page: Page,
) -> None:
    first_url = "http://manga-one.test/manga/work/chapter/1"
    second_url = "http://manga-one.test/manga/work/chapter/2"
    await install_route(browser_page, first_url, mangaone_html())
    await install_route(browser_page, second_url, mangaone_html())
    await browser_page.goto(first_url)
    adapter = MangaOneAdapter()
    adapter.page_change_timeout_ms = 500
    await adapter.initialize(browser_page)

    await browser_page.goto(second_url)
    assert await adapter.detect_state(browser_page) is PageState.NEXT_CONTENT

    await browser_page.goto(first_url)
    adapter = MangaOneAdapter()
    adapter.page_change_timeout_ms = 500
    adapter.end_grace_ms = 200
    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)
    await browser_page.locator("img[alt^='page_']").evaluate(
        "element => element.style.display = 'none'"
    )
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.END


async def test_mangaone_unknown_after_image_and_viewer_disappear_times_out(
    browser_page: Page,
) -> None:
    url = "http://manga-one.test/manga/work/chapter/unknown"
    await install_route(browser_page, url, mangaone_html())
    await browser_page.goto(url)
    adapter = MangaOneAdapter()
    adapter.page_change_timeout_ms = 500
    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)
    await browser_page.locator("img[alt^='page_']").evaluate("element => element.remove()")
    await browser_page.locator(".viewer-container").evaluate(
        "element => element.style.display = 'none'"
    )
    await adapter.go_next(browser_page)

    assert await adapter.detect_state(browser_page) is PageState.UNKNOWN
    with pytest.raises(PageChangeTimeoutError):
        await adapter.wait_for_change(browser_page, identity)
