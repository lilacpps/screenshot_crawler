"""Artificial trial entry and post-commit prefix boundaries; no live content."""

import asyncio
import io
import json

import pytest
from PIL import Image

from screenshot_crawler.core.capture import CaptureResult
from screenshot_crawler.core.errors import (
    AccessStopError,
    CaptureUnavailableError,
    SameContentExceededError,
    UnknownPageStateError,
)
from screenshot_crawler.core.models import ContentContext, ContentIdentity, RunConfig
from screenshot_crawler.core.state import PageState
from screenshot_crawler.maintenance.volume_builder.frontmatter_bookwalker import (
    _capture,
    _PrefixComplete,
    _PrefixRunner,
)
from screenshot_crawler.maintenance.volume_builder.inventory import FinalizationCancelled
from screenshot_crawler.site_adapters.base import SiteAdapter
from screenshot_crawler.site_adapters.bookwalker.access import bookwalker_access_profile
from screenshot_crawler.site_adapters.bookwalker.adapter import BookWalkerStrictEntryError
from screenshot_crawler.site_adapters.bookwalker.frontmatter import BookWalkerFrontmatterAdapter

pytestmark = pytest.mark.asyncio(loop_scope="module")
PRODUCT_ID = "6de7534d-7022-481d-b2d3-05f03f384454"
PRODUCT_URL = f"https://bookwalker.jp/de{PRODUCT_ID}/"
VIEWER_URL = f"https://viewer.bookwalker.jp/viewer.html?cid={PRODUCT_ID}"


@pytest.mark.parametrize("trial", [True, False])
async def test_frontmatter_entry_selects_only_trial(browser_page, trial):
    controls = '<a data-action-label="read_maruyomi" href="/spend">10分まる読み</a>'
    controls += '<a data-action-label="reading" href="/owned">読む</a>'
    if trial:
        controls += f'<a data-action-label="trial_reading" href="{VIEWER_URL}">試し読み</a>'
    calls = []

    async def route(request):
        calls.append(request.request.url)
        await request.fulfill(body=f'<div id="js-read-check">{controls}</div>')

    await browser_page.route("**/*", route)
    await browser_page.goto(PRODUCT_URL)
    adapter = BookWalkerFrontmatterAdapter()
    adapter._initial_content_id = PRODUCT_ID
    adapter.strict_entry_initial_settle_ms = 0
    adapter.strict_candidate_poll_interval_ms = 1
    adapter.read_link_wait_timeout_ms = 60
    if trial:
        await adapter._open_reader_from_product(browser_page)
        assert browser_page.url == VIEWER_URL
    else:
        with pytest.raises(BookWalkerStrictEntryError):
            await adapter._open_reader_from_product(browser_page)
    assert not any(url.endswith(("/spend", "/owned")) for url in calls)


@pytest.mark.parametrize("destination", [VIEWER_URL, "https://bookwalker.jp/de00000000-0000-4000-8000-000000000001/"])
async def test_frontmatter_rejects_product_redirect_before_reader_entry(browser_page, destination):
    await browser_page.route("**/*", lambda route: route.fulfill(body="Synthetic redirect destination"))
    adapter = BookWalkerFrontmatterAdapter()
    assert adapter.resolve_initial_navigation_url(PRODUCT_URL) == PRODUCT_URL
    await browser_page.goto(destination)
    with pytest.raises(UnknownPageStateError):
        await adapter.initialize(browser_page)


@pytest.mark.parametrize('mime,extension', [('image/jpeg', '.jpg'), ('image/webp', '.webp'), (None, None)])
async def test_frontmatter_keeps_native_formats_and_rejects_rendered_fallback(browser_page, monkeypatch, mime, extension):
    from screenshot_crawler.site_adapters.bookwalker.adapter import BookWalkerAdapter

    monkeypatch.setenv('BOOKWALKER_CAPTURE_MODE', 'canvas')
    capture = (CaptureResult(b'synthetic image bytes', 1, 1, mime, extension),) if mime else None
    async def native(_self, _page):
        return capture
    monkeypatch.setattr(BookWalkerAdapter, 'capture_page', native)
    adapter = BookWalkerFrontmatterAdapter()
    assert adapter.capture_mode == 'native'
    if capture:
        assert await adapter.capture_page(browser_page) == capture
    else:
        with pytest.raises(UnknownPageStateError):
            await adapter.capture_page(browser_page)
    with pytest.raises(UnknownPageStateError):
        await adapter.get_capture_targets(browser_page)


class PrefixFixture(SiteAdapter):
    def __init__(self, *, parts=1, total=10, fault=None):
        self.parts, self.total, self.fault = parts, total, fault
        self.current = self.turns = 0

    def get_access_profile(self):
        return bookwalker_access_profile()

    async def initialize(self, page):
        pass

    async def detect_state(self, page):
        if self.fault == "unknown":
            return PageState.UNKNOWN
        return PageState.END if self.current >= self.total else PageState.CONTENT

    async def get_content_context(self, page):
        return ContentContext(content_id="artificial-book")

    async def get_content_identity(self, page):
        return ContentIdentity(page_number=1 if self.fault == "same" else self.current + 1)

    async def capture_page(self, page):
        captures = []
        for part in range(self.parts):
            image = Image.new("RGB", (8, 8), (self.current + part, 20, 30))
            buffer = io.BytesIO()
            image.save(buffer, "PNG")
            captures.append(CaptureResult(buffer.getvalue(), 8, 8))
        return tuple(captures)

    async def get_capture_target(self, page):
        raise AssertionError("Direct captures must be used")

    async def go_next(self, page):
        self.turns += 1
        if self.fault != "same":
            self.current += self.parts

    async def wait_for_change(self, page, previous_identity):
        pass


@pytest.mark.parametrize("parts,total,fault", [(1, 10, None), (2, 10, None), (1, 2, None),
                                              (1, 10, "same"), (1, 10, "unknown")])
async def test_prefix_boundary_keeps_runner_guards(browser_page, tmp_path, parts, total, fault):
    await browser_page.route("**/*", lambda route: route.fulfill(body="<p>Artificial viewer</p>"))
    directory = tmp_path / "prefix"
    config = RunConfig(site="synthetic", source_url="https://synthetic.test/", output_dir=directory,
                       diagnostics_dir=tmp_path / "diagnostics", max_pages=4, page_turn_delay_ms=0)
    runner = _PrefixRunner(config, 3, lambda: None, lambda _text: None)
    adapter = PrefixFixture(parts=parts, total=total, fault=fault)
    if fault:
        error = SameContentExceededError if fault == "same" else UnknownPageStateError
        with pytest.raises(error):
            await runner.run(browser_page, adapter)
    elif total < 3:
        result = await runner.run(browser_page, adapter)
        assert result.stop_state is PageState.END and len(result.pages) == 2
    else:
        with pytest.raises(_PrefixComplete):
            await runner.run(browser_page, adapter)
        pages = json.loads((directory / "manifest.json").read_text())["pages"]
        assert len(pages) == (4 if parts == 2 else 3)
        assert adapter.turns == (1 if parts == 2 else 2)
        assert not (tmp_path / "diagnostics").exists()


async def test_frontmatter_capture_error_cannot_enter_core_screenshot_fallback(browser_page, tmp_path, monkeypatch):
    from screenshot_crawler.core import runner as runner_module

    adapter = PrefixFixture()
    await browser_page.route('**/*', lambda route: route.fulfill(body='Synthetic viewer'))
    async def unavailable(_page):
        raise CaptureUnavailableError('Synthetic missing native source')
    async def forbidden_screenshot(_target):
        raise AssertionError('Screenshot fallback must not be used')
    monkeypatch.setattr(adapter, 'capture_page', unavailable)
    monkeypatch.setattr(adapter, 'get_capture_targets',
                        lambda page: BookWalkerFrontmatterAdapter().get_capture_targets(page))
    monkeypatch.setattr(runner_module, 'capture_locator', forbidden_screenshot)
    runner = _PrefixRunner(RunConfig(site='bookwalker', source_url=PRODUCT_URL,
                                    output_dir=tmp_path / 'capture', diagnostics_dir=tmp_path / 'diagnostics'),
                           1, lambda: None, lambda _text: None)
    with pytest.raises(UnknownPageStateError):
        await runner.run(browser_page, adapter)
    assert runner._pages() == []


@pytest.mark.parametrize("parts,total,fault", [(2, 10, None), (1, 2, None),
                                             (1, 10, "cancel"), (1, 10, "http")])
async def test_capture_selects_requested_prefix_and_closes_owned_page(
    browser_page, browser_context, tmp_path, monkeypatch, parts, total, fault,
):
    from screenshot_crawler.maintenance.volume_builder import frontmatter_bookwalker as service

    class Session:
        closed = False
        page = None

        async def new_page(self):
            self.page = await browser_context.new_page()
            await self.page.route("**/*", lambda route: route.fulfill(
                status=429 if fault == "http" else 200, body="Synthetic",
            ))
            return self.page

        async def close_page(self, page):
            await page.close()

        async def close(self):
            self.closed = True

    session = Session()

    async def connect(_endpoint):
        return session

    monkeypatch.setattr(service.BrowserSession, "connect", connect)
    adapter = PrefixFixture(parts=parts, total=total)
    entered = False

    async def slow_capture(_page):
        nonlocal entered
        entered = True
        await asyncio.sleep(60)  # canceled by the cooperative checker, never awaited in full

    def check():
        if fault == "cancel" and entered:
            raise FinalizationCancelled("Synthetic cancel")

    if fault == "cancel":
        monkeypatch.setattr(adapter, "capture_page", slow_capture)
    monkeypatch.setattr(service, "BookWalkerFrontmatterAdapter", lambda: adapter)
    runtime = tmp_path / "runtime.yaml"
    runtime.write_text("sites:\n  bookwalker:\n    page_turn_delay_ms: 0\n")
    if fault:
        with pytest.raises(FinalizationCancelled if fault == "cancel" else AccessStopError):
            await _capture(PRODUCT_URL, tmp_path / "capture", 3, runtime, check, lambda _text: None)
    else:
        files, reason = await _capture(PRODUCT_URL, tmp_path / "capture", 3, runtime, check, lambda _text: None)
        assert len(files) == (3 if total == 10 else 2)
        assert reason == ("limit_reached" if total == 10 else "source_exhausted")
    assert session.closed and session.page.is_closed()
    assert not browser_page.is_closed()
