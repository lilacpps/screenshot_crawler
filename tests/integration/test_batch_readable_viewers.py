"""Browser checks for the read-only continuation proof of Batch viewers."""

from __future__ import annotations

import pytest

from screenshot_crawler.cli import _batch_adapter_registry

pytestmark = pytest.mark.asyncio(loop_scope="module")

_CANVAS = '<canvas width="40" height="60"></canvas>'
_IMAGE = (
    'src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" '
    'width="40" height="60"'
)
_COMICI = f'<div id="comici-viewer"><div id="xCVPages"><div class="-cv-page">{_CANVAS}</div></div></div>'
_SPLIDE = (
    '<section class="viewer js-viewer"><div class="image-container js-viewer-content">'
    '<canvas class="page-image js-page-image" width="40" height="60"></canvas></div></section>'
)
_BOOK_ID = "01234567-89ab-4cde-8123-456789abcdef"
_COMICI_WORK = "123456789abcd"
_COMICI_EPISODE = "abcdef1234567"


def _comici_viewer(origin: str) -> str:
    return (
        f'<link rel="canonical" href="{origin}/episodes/{_COMICI_EPISODE}">'
        f'<div id="xHeader"><a class="ep-h-main-h-series" href="/series/{_COMICI_WORK}">Work</a></div>'
        f'{_COMICI}'
    )


@pytest.mark.parametrize(
    ("site", "source_url", "viewer_url", "body"),
    [
        ("bookwalker", f"https://bookwalker.jp/de{_BOOK_ID}/",
         f"https://viewer.bookwalker.jp/03/01/viewer.html?cid={_BOOK_ID}",
         f'<div id="renderer"><div class="currentScreen">{_CANVAS}</div></div>'),
        ("mangaone", "https://manga-one.com/manga/1/chapter/2", None,
         f'<div class="viewer-container"><img alt="page_1" {_IMAGE}></div>'),
        ("magapoke", "https://pocket.shonenmagazine.com/title/1/episode/2", None,
         f'<div class="c-viewer"><div class="c-viewer__comic">{_CANVAS}</div></div>'),
        ("jumpplus", "https://shonenjumpplus.com/episode/123456", None, _SPLIDE),
        ("zeblack", "https://zebrack-comic.shueisha.co.jp/title/1/chapter/2/viewer", None,
         f'<img alt="page_1" {_IMAGE}>'),
        (
            "comicdays", "https://comic-days.com/episode/123456", None,
            _SPLIDE.replace(
                'class="viewer js-viewer"',
                'class="viewer js-viewer" data-json-url="https://comic-days.com/episode/123456.json"',
            ),
        ),
        ("ebookjapan", "https://ebookjapan.yahoo.co.jp/books/123/A000001234/",
         "https://ebookjapan.yahoo.co.jp/viewer/purchased/B123/",
         f'<div class="comic-viewer__page-slot">{_CANVAS}</div>'),
        ("comicfuz", "https://comic-fuz.com/manga/viewer/12345", None,
         '<img class="G54Y0W_page" alt="page_2" ' + _IMAGE + '>'),
        ("piccoma", "https://piccoma.com/web/viewer/123/456", None,
         ('<div id="react_PageListApp"><div id="p2" class="PCM-viewer2_pageWrapper current">'
          f'<div class="PCM-viewer2_canvasWrapper loaded">{_CANVAS}</div></div></div>')),
        *[
            (site, f"{origin}/episodes/{_COMICI_EPISODE}", None, _comici_viewer(origin))
            for site, origin in (
                ("hanayume", "https://hanayume.com"),
                ("herosweb", "https://heros-web.com"),
                ("younganimal", "https://younganimal.com"),
            )
        ],
    ],
    ids=["bookwalker", "mangaone", "magapoke", "jumpplus", "zeblack", "comicdays",
         "ebookjapan", "comicfuz", "piccoma", "hanayume", "herosweb", "younganimal"],
)
async def test_batch_adapter_checks_current_episode_body_and_gate_without_navigation(
    integration_browser, site: str, source_url: str, viewer_url: str | None, body: str,
) -> None:
    adapter = _batch_adapter_registry({}).create(site)
    viewer_url = viewer_url or source_url
    context = await integration_browser.new_context()
    try:
        page = await context.new_page()
        # The full entry flows bind these fields before starting capture.
        # The fixture begins on the viewer to exercise only the failure check.
        if site in {"hanayume", "herosweb", "younganimal"}:
            await adapter.configure_target_identity(f"{_COMICI_WORK}:{_COMICI_EPISODE}", "fixture-work")
            assert adapter.resolve_initial_navigation_url(source_url) == source_url
        if site == "ebookjapan":
            adapter.resolve_initial_navigation_url(source_url)
            adapter._page = page
            adapter._reader_path = "/viewer/purchased/B123/"
        elif site == "comicfuz":
            await adapter.configure_target_identity("321:12345", "fixture-work")
            adapter._body_page_indices = (2,)
        elif site == "piccoma":
            adapter.resolve_initial_navigation_url(source_url)
            adapter._viewer_url = viewer_url

        requests = []

        async def route(request_route):
            requests.append(request_route.request.url)
            await request_route.fulfill(body=f"<!doctype html><meta charset=utf-8>{body}", content_type="text/html")

        await page.route("**/*", route)
        await page.goto(viewer_url)
        assert await adapter.has_readable_current_episode(page, source_url=source_url)
        assert not await adapter.has_readable_current_episode(page, source_url="https://example.invalid/wrong")

        await page.evaluate("history.replaceState(null, '', '/wrong-episode')")
        assert not await adapter.has_readable_current_episode(page, source_url=source_url)
        if site == "bookwalker":
            await page.evaluate("url => history.replaceState(null, '', url)", viewer_url + "&sample=1")
            assert not await adapter.has_readable_current_episode(page, source_url=source_url)
        await page.evaluate("url => history.replaceState(null, '', url)", viewer_url)

        await page.evaluate("""() => {
          const gate = document.createElement('div');
          gate.id = 'test-gate'; gate.setAttribute('role','dialog');
          gate.textContent = 'ログインして読む';
          document.body.append(gate);
        }""")
        assert not await adapter.has_readable_current_episode(page, source_url=source_url)
        await page.evaluate("document.querySelector('#test-gate').hidden = true")
        assert await adapter.has_readable_current_episode(page, source_url=source_url)
        if site == "comicdays":
            await page.locator("section.viewer").evaluate("""viewer => {
              const container = document.createElement('div');
              container.className = 'read-button-container';
              container.innerHTML = '<button data-test-id="use-series-ticket-button">Read</button>';
              viewer.append(container);
            }""")
            assert not await adapter.has_readable_current_episode(page, source_url=source_url)
            await page.locator(".read-button-container").evaluate("node => node.remove()")
        await page.evaluate("document.querySelectorAll('canvas,img').forEach(node => node.remove())")
        assert not await adapter.has_readable_current_episode(page, source_url=source_url)
        assert requests == [viewer_url]
    finally:
        await context.close()
