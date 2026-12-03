from __future__ import annotations

from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from playwright.async_api import Route

from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.cli import _discovery_registry
from screenshot_crawler.management.catalog_reader import CatalogInventoryReader
from screenshot_crawler.registration.draft import BatchRegistrationDraft
from screenshot_crawler.registration.resolver import UrlResolver
from screenshot_crawler.registration.service import RegistrationService
from screenshot_crawler.watchlist.service import WatchlistService

pytestmark = pytest.mark.asyncio(loop_scope="module")

BASE = "https://championcross.jp"
WORK_ID = "e1aa05ff39ede"
EPISODE_ID = "9be2fa7797f29"
EPISODE_URL = f"{BASE}/episodes/{EPISODE_ID}"
WORK_URL = f"{BASE}/series/{WORK_ID}"
TITLE = "Synthetic Work"


@pytest.fixture
def upstream(monkeypatch):
    state = {"fault": None, "calls": []}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            fault = state["fault"]
            if self.path == "/work":
                canonical = f"{BASE}/series/1111111111111" if fault == "wrong-canonical" else WORK_URL
                heading = "別作品" if fault == "title-mismatch" else TITLE
                title = "" if fault == "missing-title" else f'<meta property="og:title" content="{TITLE}">'
                if fault == "duplicate-title":
                    title += title
                body = f'''<!doctype html><meta charset="utf-8">
                    <link rel="canonical" href="{canonical}">{title}
                    <h1 class="series-h-title"><span class="g-hidden">サイト名の</span>{heading}</h1>
                    <script>window.__listingStarted = true; fetch("/listing");</script>
                    <script src="{BASE}/listing.js"></script>'''
                self.respond(body, canonical)
                return

            canonical = f"{BASE}/episodes/{'1111111111111' if fault == 'wrong-canonical' else EPISODE_ID}"
            work_id = "2222222222222" if fault == "mismatched-work" else WORK_ID
            if fault == "mismatched-work":
                work_href_id = WORK_ID
            elif fault == "mismatched-link":
                work_href_id = "3333333333333"
            else:
                work_href_id = work_id
            link_text = "" if fault == "missing-link-title" else "Synthetic work link"
            duplicate_link = (
                f'<a class="ep-h-main-h-series" href="{BASE}/series/{work_href_id}">Duplicate</a>'
                if fault == "duplicate-link"
                else ""
            )
            headers = "" if fault == "missing-header" else (
                f'<header id="xHeader" data-series-hash="{work_id}">'
                f'<a class="ep-h-main-h-series" href="{BASE}/series/{work_href_id}">{link_text}</a>'
                f'{duplicate_link}'
                '</header>'
            )
            body = f'''<!doctype html><meta charset="utf-8">
                <link rel="canonical" href="{canonical}">
                {headers}
                <div class="ep-main-content mode-viewer">This must not hydrate</div>
                <script>window.__viewerStarted = true; fetch("/viewer");</script>
                <script src="https://championcross.jp/viewer.js"></script>'''
            self.respond(body, f"{BASE}/episodes/1111111111111")

        def respond(self, body, redirect_url):
            redirect = state["fault"] == "redirect"
            self.send_response(302 if redirect else 200)
            if redirect:
                self.send_header("Location", redirect_url)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    fetch = Route.fetch

    async def supply(route, **kwargs):
        state["calls"].append((route.request.method, route.request.url))
        assert kwargs["max_redirects"] == 0
        document = "work" if route.request.url == WORK_URL else "episode"
        return await fetch(route, url=f"http://127.0.0.1:{server.server_port}/{document}", **kwargs)

    monkeypatch.setattr(Route, "fetch", supply)
    yield state
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.mark.parametrize(("fault", "status"), [
    (None, "converted"),
    ("missing-title", "converted"),
    ("duplicate-title", "converted"),
    ("title-mismatch", "converted"),
    ("wrong-canonical", "blocked"),
    ("redirect", "blocked"),
])
async def test_series_title_requires_matching_static_heading_and_metadata(browser_page, upstream, fault, status):
    upstream["fault"] = fault
    resolver = UrlResolver(_discovery_registry())
    candidate = resolver.resolve(WORK_URL + "/")
    assert candidate.title is None

    observed = await resolver.observe(browser_page, candidate)

    assert observed.status == status
    assert observed.title == (TITLE if fault is None else None)
    if status == "converted":
        assert observed.discovery_url == WORK_URL
        assert observed.site_work_identity == f"championcross-series:{WORK_ID}"
        assert resolver.resolution_error(observed) is None
        assert len(observed.warnings) == len(candidate.warnings) + (fault is not None)
        assert await browser_page.evaluate("typeof window.__listingStarted") == "undefined"
    assert upstream["calls"] == [("GET", WORK_URL)]


async def test_episode_conversion_uses_one_inert_same_document_identity_proof(
    browser_page, upstream
):
    resolver = UrlResolver(_discovery_registry())
    pending = resolver.resolve(EPISODE_URL)
    assert pending.status == "blocked" and pending.observation_url == EPISODE_URL

    observed = await resolver.observe_conversion(browser_page, pending)

    assert observed.status == "converted"
    assert observed.input_url == EPISODE_URL
    assert observed.observation_url == EPISODE_URL
    assert observed.discovery_url == WORK_URL
    assert observed.site_work_identity == f"championcross-series:{WORK_ID}"
    assert observed.title == "Synthetic work link"
    assert observed.conversion_proof.selected_external_id == f"{WORK_ID}:{EPISODE_ID}"
    assert resolver.resolution_error(observed) is None
    proof = observed.conversion_proof
    for changed in (
        replace(proof, dom_index=True),
        replace(proof, row_count=False),
        replace(proof, selected_external_id=f"{WORK_ID}:1111111111111"),
    ):
        assert resolver.resolution_error(replace(observed, conversion_proof=changed))
    assert upstream["calls"] == [("GET", EPISODE_URL)]
    assert await browser_page.evaluate("typeof window.__viewerStarted") == "undefined"
    assert await browser_page.evaluate("typeof window.__viewerRendered") == "undefined"


async def test_observed_episode_conversion_previews_then_saves_only_the_work_url(
    browser_page, upstream, tmp_path
):
    resolver = UrlResolver(_discovery_registry())
    observed = await resolver.observe_conversion(
        browser_page,
        resolver.resolve(EPISODE_URL),
    )
    assert observed.status == "converted"

    watchlist_path = tmp_path / "watchlist.yaml"
    watchlist_path.write_text("targets: []\n", encoding="utf-8")
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    catalog.initialize()
    watchlist = WatchlistService(watchlist_path)
    base, revision = watchlist.read_snapshot()
    batch = BatchRegistrationDraft(base, revision, resolver)
    row_id = batch.add_resolution(1, EPISODE_URL, observed)
    batch.edit_candidate(row_id, label=TITLE, key="synthetic_championcross")
    group_id = batch.candidates[row_id].group_id
    batch.name_work(group_id, "synthetic_championcross")
    batch.confirm(row_id)
    assert batch.readiness(group_id).status == "ready"

    before = watchlist_path.read_bytes(), catalog.path.read_bytes()
    service = RegistrationService(watchlist_path, catalog.path)
    preview = service.preview(batch, data=CatalogInventoryReader().read(catalog.path))
    assert f"入力URL: {EPISODE_URL}" in preview.summary
    assert f"保存URL: {WORK_URL}" in preview.summary
    assert before == (watchlist_path.read_bytes(), catalog.path.read_bytes())

    saved = service.save(batch, preview)

    assert saved.verified
    target, = watchlist.list_targets()
    assert (target.site, target.url, target.work_key) == (
        "championcross",
        WORK_URL,
        "synthetic_championcross",
    )
    assert catalog.path.read_bytes() == before[1]
    assert upstream["calls"] == [("GET", EPISODE_URL)]


@pytest.mark.parametrize(
    "fault",
    ["wrong-canonical", "mismatched-work", "mismatched-link", "missing-link-title", "duplicate-link", "missing-header", "redirect"],
)
async def test_mismatched_or_incomplete_episode_work_proof_stays_blocked(
    browser_page, upstream, fault
):
    upstream["fault"] = fault
    resolver = UrlResolver(_discovery_registry())
    pending = resolver.resolve(EPISODE_URL)

    observed = await resolver.observe_conversion(browser_page, pending)

    assert observed.status == "blocked"
    assert observed.discovery_url is None
    assert observed.site_work_identity is None
    assert observed.conversion_proof is None
    assert resolver.resolution_error(observed)
    assert upstream["calls"] == [("GET", EPISODE_URL)]
    if browser_page.url != "about:blank":
        assert await browser_page.evaluate("typeof window.__viewerStarted") == "undefined"
