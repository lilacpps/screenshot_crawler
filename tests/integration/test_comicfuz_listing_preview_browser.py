"""ComicFUZ Work preview reads the inert public chapter groups."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from playwright.async_api import Route

from screenshot_crawler.cli import _discovery_registry
from screenshot_crawler.discovery.listing import listing_digest
from screenshot_crawler.discovery.listing_service import ListingPreviewService
from screenshot_crawler.registration.draft import PREVIEW_SITES
from screenshot_crawler.watchlist.models import DiscoveryScope
from screenshot_crawler.watchlist.selection import SelectionPlanner
from screenshot_crawler.watchlist.work_edit import WorkDraft
from tests.integration.test_comicfuz_discovery_browser import BASE, WORK_ID, _target

pytestmark = pytest.mark.asyncio(loop_scope="module")

CANONICAL_URL = f"{BASE}/manga/{WORK_ID}"


@pytest.fixture
def upstream(monkeypatch):
    state = {"fault": None, "calls": []}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            fault = state["fault"]
            chapter = {"chapterId": 18, "chapterMainName": "Fixture B"}
            props = {
                "manga": {"mangaId": 999 if fault == "foreign-work" else int(WORK_ID)},
                "chapters": [
                    {"bookIssueHeader": {"text": "最新エピソードはこちら！"}, "chapters": [
                        {"chapterId": 40, "chapterMainName": "Fixture C"},
                    ]},
                    {"bookIssueHeader": {"bookIssueId": 1}, "chapters": [chapter,
                        chapter if fault == "duplicate" else {"chapterId": 22, "chapterMainName": "Fixture A"},
                    ]},
                ],
            }
            if fault == "more-pages":
                props["nextPage"] = 2
            if fault == "empty-group":
                props["chapters"][1]["chapters"] = []
            data = json.dumps({
                "page": "/manga/[mangaId]",
                "query": {"mangaId": "999" if fault == "foreign-route" else WORK_ID},
                "props": {"pageProps": props},
            })
            canonical = CANONICAL_URL + "9" if fault == "canonical" else CANONICAL_URL
            body = f'''<!doctype html><meta charset="utf-8">
                <link rel="canonical" href="{canonical}">
                <script id="__NEXT_DATA__" type="application/json">{data}</script>
                <script>window.viewerStarted = true; fetch('/resource', {{method: 'POST'}})</script>'''
            self.send_response(302 if fault == "redirect" else 200)
            if fault == "redirect":
                self.send_header("Location", f"{BASE}/manga/viewer/40")
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    fetch = Route.fetch

    async def supply(route, **kwargs):
        state["calls"].append((route.request.method, route.request.url))
        return await fetch(route, url=f"http://127.0.0.1:{server.server_port}/work", **kwargs)

    monkeypatch.setattr(Route, "fetch", supply)
    yield state
    server.shutdown()
    server.server_close()
    thread.join()


async def test_complete_work_preview_stays_read_only_and_supports_continuous_scope(browser_page, upstream, tmp_path):
    target = _target(DiscoveryScope(through_url=f"{BASE}/manga/viewer/18"))
    listing = await ListingPreviewService(_discovery_registry()).preview_complete_listing(browser_page, target)

    assert target.site in PREVIEW_SITES
    assert listing.ready and not listing.supports_exclusions
    assert (listing.site, listing.target_key, listing.target_url) == (target.site, target.key, target.url)
    assert listing.listing_identity == f"comicfuz-work:{WORK_ID}"
    assert listing.digest == listing_digest(listing.listing_identity, listing.rows, supports_exclusions=False)
    assert [(row.external_id, row.url, row.site_position, row.display_title, row.access_observation)
            for row in listing.rows] == [
        (f"{WORK_ID}:40", f"{BASE}/manga/viewer/40", 3, "Fixture C", "unknown"),
        (f"{WORK_ID}:18", f"{BASE}/manga/viewer/18", 2, "Fixture B", "unknown"),
        (f"{WORK_ID}:22", f"{BASE}/manga/viewer/22", 1, "Fixture A", "unknown"),
    ]
    assert await browser_page.evaluate("typeof window.viewerStarted") == "undefined"
    assert upstream["calls"] == [("GET", CANONICAL_URL)]
    assert not tuple(tmp_path.iterdir())

    draft = WorkDraft((target,), target.work_key)
    draft.set_listing(listing)
    draft.set_range(target.key, listing.rows[1].external_id, None)
    draft.validate()
    assert draft.target(target.key).discovery_scope == target.discovery_scope
    assert not SelectionPlanner().plan(listing, [listing.rows[i].external_id for i in (0, 2)]).ready


@pytest.mark.parametrize("fault", [
    "foreign-route", "foreign-work", "canonical", "redirect", "duplicate", "more-pages", "empty-group",
])
async def test_unverified_work_listing_stays_blocked(browser_page, upstream, fault):
    upstream["fault"] = fault
    listing = await ListingPreviewService(_discovery_registry()).preview_complete_listing(browser_page, _target())
    assert not listing.ready and not listing.rows and listing.blockers
    assert upstream["calls"] == [("GET", CANONICAL_URL)]
