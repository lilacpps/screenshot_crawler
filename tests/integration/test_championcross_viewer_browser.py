from __future__ import annotations

import asyncio
import json
import zipfile
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlsplit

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
from screenshot_crawler.core.errors import (
    AccessConsumptionUnconfirmedError,
    AccessResourceUnavailableError,
    AccessStopError,
    UnknownPageStateError,
)
from screenshot_crawler.core.models import RunConfig
from screenshot_crawler.core.packaging import package_crawl_output
from screenshot_crawler.core.runner import CrawlerRunner
from screenshot_crawler.core.state import PageState
from screenshot_crawler.runtime_settings import SiteRuntimeSettings
from screenshot_crawler.site_adapters.championcross import access as championcross_access
from screenshot_crawler.site_adapters.championcross import adapter as championcross_adapter
from screenshot_crawler.site_adapters.championcross import discovery as championcross_discovery
from screenshot_crawler.site_adapters.championcross.access import (
    ChampioncrossWorkTicketObserver,
    wait_for_episode_access,
)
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
WORK_URL = f"{BASE}/series/{WORK_ID}"
EPISODE_TITLE = "Synthetic episode"
RENTAL_GRANT = "2099-11-22T12:00:00+09:00"


def _episode_row(marker: str, label: str, *, current: bool = False) -> str:
    classes = "series-eplist-item mode-current" if current else "series-eplist-item"
    return f"""<div class="{classes}" data-e2e="eli">
      <a class="series-eplist-item-link" data-e2e="eliLnk" href="{EPISODE_URL}">
        <span class="series-eplist-item-h-text" data-e2e="eliTitle">{EPISODE_TITLE}</span>
        <div class="series-eplist-item-access"><div>
          <span class="series-eplist-item-access-text mode-free" data-e2e="{marker}">{label}</span>
        </div></div>
      </a>
    </div>"""


def _rental_rows(*, current: bool = False) -> tuple[str, str]:
    tag = '<span class="series-eplist-item-access-text mode-free" data-e2e="eliFreeBadge">無料</span>'
    row = _episode_row("eliFreeBadge", "無料", current=current)
    public = row.replace(tag, "".join(
        f'<svg class="series-eplist-item-access-icon" data-e2e="{marker}"></svg>'
        for marker in ("eliWfIcon", "eliIfIcon")
    ))
    user = row.replace('class="series-eplist-item', 'class="series-eplist-item mode-read', 1)
    user = user.replace(tag, '<span class="series-eplist-item-access-text" data-e2e="eliRentStat">レンタル中<br>閲覧期限<br>2日+23時間</span>')
    return public, user


def _fixture_html(
    *, presentation: str = "spread", initial_value: int | None = None,
    page_roles: list[str] | None = None, terminal: bool = True,
    native_source: bool = False, overlay_slot: int | None = None,
    access_variant: str = "ordinary", body_render_delay_ms: int = 0,
) -> str:
    page_roles = page_roles or ["top-pr", "body", "body", "body", "ci", "pr", "good", "last"]
    max_value = 2 * ((len(page_roles) - 1) // 2) + 1 if presentation == "spread" else len(page_roles)
    initial = 1 if initial_value is None else initial_value
    mode = (
        "mode-h mode-dir-rtl mode-nav-dir-rtl mode-spread mode-pc"
        if presentation == "spread"
        else "mode-single mode-sp mode-dir-rtl mode-nav-dir-rtl mode-h"
    )
    if "top-empty" in page_roles:
        mode += " mode-has-top-emptypage"
    slots = []
    for index, role in enumerate(page_roles):
        extra = {
            "top-pr": "mode-empty mode-pr mode-top-pr",
            "top-empty": "mode-empty",
            "ci": "mode-ci",
            "pr": "mode-empty mode-pr",
            "prelast-ad": "mode-empty mode-prelast-ad",
            "good": "mode-good",
            "last": "mode-last",
        }.get(role, "")
        slots.append(f'<div class="-cv-page {extra}" data-slot="{index}"></div>')
    badge_marker = "eliMemFreeBadge" if access_variant == "member" else "eliFreeBadge"
    badge_label = "無料" if access_variant == "ordinary" else "今なら無料"
    row = _episode_row(badge_marker, badge_label, current=True)
    current_preview = f'<div class="series-eplist-default mode-last">{row}</div>'
    other = '<a class="series-eplist-item-link" data-e2e="eliLnk" href="/episodes/0000000000001">Other</a>'
    empty_tail = '<div class="series-eplist-loader"></div>'
    public_preview = current_preview
    user_preview = '<div class="series-eplist mode-user mode-no-user" style="height:0"></div>'
    public_style = ""
    if access_variant == "member":
        public_style = ' style="display:none"'
        public_preview = (
            f'<div class="series-eplist-default">{row}</div>{empty_tail}'
            f'<div class="series-eplist-default mode-last">{other}</div>'
        )
        user_preview = f'<div class="series-eplist mode-user mode-has-eps">{public_preview}</div>'
    if access_variant in {"omitted", "rental-omitted"}:
        public_preview = (
            f'<div class="series-eplist-default">{other}</div>{empty_tail}'
            f'<div class="series-eplist-default mode-last">{other.replace("0000000000001", "0000000000002")}</div>'
        )
    if access_variant == "rental":
        public_row, user_row = _rental_rows(current=True)
        public_preview = f'<div class="series-eplist-default mode-last">{public_row}</div>'
        user_preview = f'<div class="series-eplist mode-user mode-has-eps"><div class="series-eplist-default mode-last">{user_row}</div></div>'
        public_style = ' style="display:none"'
    if access_variant == "rental-omitted":
        user_preview = f'<div class="series-eplist mode-user mode-has-eps">{public_preview}</div>'
        public_style = ' style="display:none"'
    return f'''<!doctype html>
<html><head><link rel="canonical" href="{EPISODE_URL}"></head><body>
  <header id="xHeader" data-series-hash="{WORK_ID}">
    <h1 class="ep-h-main-h" data-e2e="ehTitle">
      <a class="ep-h-main-h-series" data-e2e="ehSeriesLnk" href="{WORK_URL}">Synthetic work</a>
      <span data-e2e="ehEpisodeTtl">{EPISODE_TITLE}</span>
    </h1>
  </header>
  <div class="ep-main-content mode-viewer"></div>
  <main class="ep-main">
    <div class="series mode-ep"><div class="series-eplist-wrap"><div class="series-eplist-main">
      <div class="series-eplist"{public_style}>{public_preview}</div>
      {user_preview}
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
        if (active && roles[index] === 'body') {{
          if ({body_render_delay_ms} > 0) setTimeout(() => paint(index), {body_render_delay_ms});
          else paint(index);
        }}
      }}
      current.textContent = String(first + 1);
      root.classList.toggle('mode-last-page', {str(terminal).lower()} && Number(seek.value) === Number(seek.min));
    }};
    window.__ticketClearBodies = () => pages.forEach(page => {{
      page.querySelectorAll('canvas').forEach(canvas => canvas.remove());
      page.classList.remove('mode-loaded','mode-rendered');
    }});
    window.__ticketPaintActiveBodies = () => {{
      const first = Number(seek.max) - Number(seek.value);
      for (let index = 0; index < pages.length; index++) {{
        const active = index >= first && index < Math.min(first + width, pages.length);
        if (active && roles[index] === 'body') paint(index);
      }}
    }};
    seek.addEventListener('input', update);
    seek.addEventListener('change', update);
    update();
  </script>
</body></html>'''


async def _install_document_route(
    browser_context, monkeypatch, *, presentation="spread", initial_value=None, page_roles=None,
    terminal=True, native_source=False, overlay_slot=None, access_variant="ordinary",
    listing_label="今なら無料", entry_html=None,
):
    body = _fixture_html(
        presentation=presentation, initial_value=initial_value, page_roles=page_roles,
        terminal=terminal, native_source=native_source, overlay_slot=overlay_slot,
        access_variant=access_variant,
    )
    native_rental_fixture = access_variant in {"rental", "rental-omitted"}
    if native_rental_fixture:
        body = body.replace(
            "</body>",
            f'''<script>
              const episodeId = {json.dumps(EPISODE_ID)};
              const seriesUrl = `/api/series/access?seriesHash={WORK_ID}&episodeFrom=1&episodeTo=10`;
              fetch('/api/auth/session');
              fetch(`/api/episodes/${{episodeId}}`);
              fetch(seriesUrl);
            </script></body>''',
        )
    if entry_html is not None:
        body = entry_html(body)
    document_urls: list[str] = []

    async def serve(route):
        request = route.request
        if request.is_navigation_request():
            document_urls.append(request.url)
        if request.url == EPISODE_URL and request.method == "GET":
            await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)
        elif (
            native_rental_fixture
            and request.url == f"{BASE}/api/auth/session"
            and request.method == "GET"
        ):
            await route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"user": 123}),
            )
        elif (
            native_rental_fixture
            and request.url == f"{BASE}/api/episodes/{EPISODE_ID}"
            and request.method == "GET"
        ):
            await route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({
                    "episode": {
                        "id": EPISODE_ID,
                        "series": {"id": WORK_ID},
                        "access": {
                            "episodeId": EPISODE_ID,
                            "hasAccess": True,
                            "accessType": "purchased",
                            "isDisableBonus": False,
                            "timeRemainingInSeconds": 250_000,
                        },
                    },
                }),
            )
        elif (
            native_rental_fixture
            and urlsplit(request.url).path == "/api/series/access"
            and request.method == "GET"
        ):
            await route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"items": [{
                    "episodeId": EPISODE_ID,
                    "hasAccess": True,
                    "accessType": "purchased",
                    "timeRemainingInSeconds": 250_000,
                }]}),
            )
        elif access_variant in {"omitted", "rental-omitted"} and request.url in {WORK_URL, f"{WORK_URL}/1"}:
            selected = " mode-current" if request.url.endswith("/1") else ""
            row = _episode_row("eliFreeBadge", listing_label)
            public_style = ""
            user_root = ""
            if access_variant == "rental-omitted":
                row, user_row = _rental_rows()
                public_style = ' style="display:none"'
                user_root = f'<div class="series-eplist mode-user mode-has-eps"><div class="series-eplist-default mode-last">{user_row}</div></div>'
            await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=f"""
                <link rel="canonical" href="{request.url}">
                <h1 class="series-h-title">Synthetic work</h1>
                <div class="series-eplist-wrap"><div class="series-eplist-main">
                  <div class="series-eplist"{public_style}><div class="series-eplist-default mode-last">{row}</div></div>
                  {user_root}
                  <a class="series-sort-link{selected}" href="{WORK_URL}/1">1-1</a>
                  <a class="series-sort-link" href="{WORK_URL}/new">最新話から</a>
                </div></div>""")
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
    if access_variant in {"omitted", "rental-omitted"}:
        monkeypatch.setattr(
            championcross_discovery, "_fetch_main_document_response_without_redirect", continue_to_fixture
        )
        monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    return document_urls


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


def _make_batch(
    tmp_path, *, rented: bool = False, first_quota: bool = False, access_attempt_sink=None,
):
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work = catalog.create_work(
        WorkInput(work_key="championcross-work-fixture", title="Catalog Work")
    )
    sources = []
    rows = [
        (
            EPISODE_ID,
            "quota" if rented or first_quota else "free",
            True,
            RENTAL_GRANT if rented else None,
        ),
        ("4c540e7f913c1", "quota", True, None),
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
        access_attempt_sink=access_attempt_sink,
    )
    return catalog, executor, plan, sources


async def _install_work_ticket_fixture(
    browser_context,
    monkeypatch,
    *,
    recovery="missing",
    duplicate_control=False,
    covered_control=False,
    checkout_status=200,
    checkout_content_type=None,
    reload_after_checkout=False,
    pre_reload_native_proof=False,
    hold_reload_until_released=False,
    reload_delay_ms=0,
    series_delay_ms=0,
    natural_partial_windows=False,
    pre_reload_remaining_seconds=None,
    reload_target=None,
    reload_again_after_hydration=False,
    omit_reload_auth=False,
    reload_auth_delay=0.0,
    transition_viewer=True,
    checkout_dispatch_delay=0.0,
    delayed_contradiction=False,
    post_confirmation_denial=False,
    late_post_episode_started: asyncio.Event | None = None,
    held_post_episode: tuple[asyncio.Event, asyncio.Event] | None = None,
    auth_user=123,
    post_auth_user=None,
    reload_auth_user=None,
    response_episode_id=EPISODE_ID,
    post_series_granted=None,
    checkout_may_have_granted=False,
    post_remaining_seconds=250_000,
    viewer_body_delay_ms=0,
    viewer_top_empty=False,
    series_hash=WORK_ID,
    initial_granted=False,
    series_episode_number=None,
    omit_target_from_natural_series=False,
    series_windows=None,
    initial_series_conflict=False,
    reload_episode_api_id: str | None = None,
    reload_episode_api_method: str = "GET",
):
    state = {
        "granted": initial_granted,
        "reload_count": 0,
        "checkout": [],
        "checkout_content_types": [],
        "post_episode_reads": 0,
        "post_series_reads": 0,
        "series_queries": [],
        "confirmation_callback_seen": False,
        "checkout_received": asyncio.Event(),
        "reload_auth_requested": asyncio.Event(),
        "reload_native_reads_completed": asyncio.Event(),
        "episode_like_requests_served": [],
        "refreshes_before_reload": 0,
        "reload_release": asyncio.Event(),
    }
    if series_windows is None:
        series_windows = (
            ((1, 5), (63, 67))
            if omit_target_from_natural_series
            else ((1, 10),)
        )
    if initial_series_conflict:
        series_windows = (*series_windows, (1, 30))
    document_urls: list[str] = []
    checkout_options = "method: 'POST',"
    reload_target_js = json.dumps(reload_target)
    reload_after_checkout_js = str(reload_after_checkout).lower()
    reload_again_after_hydration_js = str(reload_again_after_hydration).lower()
    reload_episode_api_id_js = json.dumps(reload_episode_api_id)
    reload_episode_api_method_js = json.dumps(reload_episode_api_method.upper())
    reload_auth_js = (
        ""
        if omit_reload_auth
        else (
            f"setTimeout(() => fetch('/api/auth/session'), {int(reload_auth_delay * 1000)});"
            if reload_auth_delay > 0
            else "fetch('/api/auth/session');"
        )
    )
    if checkout_content_type is not None:
        checkout_options += f" headers: {{'content-type': {json.dumps(checkout_content_type)}}},"
    body = _fixture_html(initial_value=7).replace(
        '<div class="ep-main-content mode-viewer"></div>',
        '''<div class="ep-main-content mode-charge">
          <div class="ep-charge"><div class="ep-charge-act">
            <button type="button" class="ep-charge-act-btn mode-waitfree" data-e2e="wfRead">待つと無料で読む</button>
            <button type="button" data-e2e="ifRead">Premium option</button>
          </div></div>
        </div>
        <dialog><button type="button" data-e2e="rentConf">Confirm</button></dialog>''',
    )
    body = body.replace(
        "</style>",
        ".ep-main-content.mode-charge {position:relative; z-index:10; width:800px; height:60px;}"
        "</style>",
    )
    viewer_body = _fixture_html(
        initial_value=9 if viewer_top_empty else 7,
        page_roles=["top-pr", "top-empty", "body", "body", "body", "ci", "pr", "good", "last"]
        if viewer_top_empty else None,
        body_render_delay_ms=viewer_body_delay_ms,
    )
    viewer_body = viewer_body.replace(
        "</body>",
        f'''<script>
          const episodeId = {json.dumps(EPISODE_ID)};
          const reloadEpisodeApiId = {reload_episode_api_id_js};
          const reloadEpisodeApiMethod = {reload_episode_api_method_js};
          const seriesUrls = {json.dumps([
              f"/api/series/access?seriesHash={series_hash}&episodeFrom={first}&episodeTo={last}"
              for first, last in series_windows
          ])};
          const seriesDelayMs = {int(series_delay_ms)};
          {reload_auth_js}
          fetch(`/api/episodes/${{episodeId}}`);
          for (const seriesUrl of seriesUrls) {{
            if ((seriesUrl.includes('episodeFrom=47&episodeTo=51') ||
                 seriesUrl.includes('episodeFrom=71&episodeTo=75')) && seriesDelayMs > 0)
              setTimeout(() => fetch(seriesUrl), seriesDelayMs);
            else fetch(seriesUrl);
          }}
          if (reloadEpisodeApiId) fetch(
            `/api/episodes/${{reloadEpisodeApiId}}/like?source=viewer`,
            reloadEpisodeApiMethod === 'POST'
              ? {{method: 'POST', body: '{{}}'}} : {{method: 'GET'}});
          if ({reload_again_after_hydration_js}) setTimeout(() => window.location.reload(), 150);
        </script></body>''',
    )
    if duplicate_control:
        body = body.replace(
            '<button type="button" data-e2e="ifRead">Premium option</button>',
            '<button type="button" data-e2e="ifRead">Premium option</button>'
            '<button type="button" class="ep-charge-act-btn mode-waitfree" data-e2e="wfRead">待つと無料で読む</button>',
        )
    body = body.replace(
        "</body>",
        f'''<script>
          const workId = {json.dumps(WORK_ID)};
          const episodeId = {json.dumps(EPISODE_ID)};
          const seriesUrls = {json.dumps([
              f"/api/series/access?seriesHash={series_hash}&episodeFrom={first}&episodeTo={last}"
              for first, last in series_windows
          ])};
          const reloadAfterCheckout = {reload_after_checkout_js};
          const holdReloadUntilReleased = {str(hold_reload_until_released).lower()};
          const preReloadNativeProof = {str(pre_reload_native_proof).lower()};
          const reloadDelayMs = {int(reload_delay_ms)};
          const seriesDelayMs = {int(series_delay_ms)};
          const reloadTarget = {reload_target_js};
          const viewerBodyDelayMs = {int(viewer_body_delay_ms)};
          const readJson = async url => (await fetch(url)).json();
          readJson('/api/auth/session');
          readJson(`/api/episodes/${{episodeId}}`);
          for (const seriesUrl of seriesUrls) readJson(seriesUrl);
          document.addEventListener('click', async event => {{
            const button = event.target.closest('button[data-e2e="wfRead"]');
            if (!button) return;
            window.__ticketClicks = (window.__ticketClicks || 0) + 1;
            const response = await fetch('/api/checkout/rental', {{
              {checkout_options}
              body: JSON.stringify({{articleIds: [episodeId]}}),
            }});
            if (!response.ok) return;
            await response.json();
            if (reloadAfterCheckout) {{
              if (preReloadNativeProof) {{
                await readJson('/api/auth/session');
                await readJson(`/api/episodes/${{episodeId}}`);
                await Promise.all(seriesUrls.map(async url => {{
                  if ((url.includes('episodeFrom=47&episodeTo=51') ||
                       url.includes('episodeFrom=71&episodeTo=75')) && seriesDelayMs > 0)
                    await new Promise(resolve => setTimeout(resolve, seriesDelayMs));
                  return readJson(url);
                }}));
              }}
              if (holdReloadUntilReleased) await fetch('/__synthetic/reload-gate');
              setTimeout(() => {{
                if (reloadTarget) window.location.assign(reloadTarget);
                else window.location.reload();
              }}, reloadDelayMs);
              return;
            }}
            await readJson('/api/auth/session');
            await readJson(`/api/episodes/${{episodeId}}`);
            const delayedConflict = {str(delayed_contradiction).lower()}
              ? readJson(`/api/episodes/${{episodeId}}`) : null;
            await Promise.all(seriesUrls.map(readJson));
            if (delayedConflict) await delayedConflict;
            if ({str(transition_viewer).lower()}) {{
              document.querySelector('.ep-main-content').className = 'ep-main-content mode-viewer';
              document.querySelector('.ep-charge')?.remove();
              document.querySelector('dialog')?.remove();
              if (viewerBodyDelayMs > 0) {{
                window.__ticketClearBodies();
                setTimeout(() => window.__ticketPaintActiveBodies(), viewerBodyDelayMs);
              }}
            }}
          }});
        </script></body>''',
    )
    if covered_control:
        body = body.replace(
            "</body>",
            '''<style>
              .ticket-fixture-cover {position:fixed; inset:0; z-index:100000; background:transparent;}
            </style><div class="ticket-fixture-cover"></div></body>''',
        )

    def episode_payload(*, granted: bool, episode_id: str = EPISODE_ID) -> dict[str, object]:
        access: dict[str, object] = {
            "episodeId": episode_id,
            "hasAccess": granted,
            "accessType": "waitAndFree",
            "isDisableBonus": False,
        }
        if granted:
            access["timeRemainingInSeconds"] = (
                pre_reload_remaining_seconds
                if state["reload_count"] == 0 and pre_reload_remaining_seconds is not None
                else post_remaining_seconds
            )
        series: dict[str, object] = {"id": WORK_ID}
        if recovery != "missing":
            series["waitAndFreeRecoveryTime"] = None if recovery == "null" else recovery
        episode = {"id": episode_id, "series": series, "access": access}
        if series_episode_number is not None:
            episode["seriesEpisodeNumber"] = series_episode_number
        return {"episode": episode}

    async def serve(route):
        request = route.request
        url = request.url
        if url == EPISODE_URL and request.method == "GET":
            document_urls.append(url)
            state["reload_count"] = len(document_urls) - 1
            document_body = (
                viewer_body
                if reload_after_checkout and state["granted"] and transition_viewer
                else body
            )
            await route.fulfill(
                status=200,
                content_type="text/html; charset=utf-8",
                body=document_body,
            )
        elif url == f"{BASE}/api/auth/session" and request.method == "GET":
            if state["granted"]:
                state["reload_auth_requested"].set()
            if state["reload_count"] > 0 and omit_reload_auth:
                await route.abort()
                return
            await route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({
                    "user": reload_auth_user
                    if state["reload_count"] > 0 and reload_auth_user is not None
                    else post_auth_user
                    if state["granted"] and post_auth_user is not None
                    else auth_user
                }),
            )
        elif url == f"{BASE}/__synthetic/reload-gate" and request.method == "GET":
            await state["reload_release"].wait()
            await route.fulfill(status=200, body="ok")
        elif urlsplit(url).path.endswith("/like"):
            path_parts = urlsplit(url).path.split("/")
            state["episode_like_requests_served"].append(
                {
                    "episode_matches": len(path_parts) >= 4
                    and path_parts[3] == EPISODE_ID,
                    "method": request.method,
                    "query_present": bool(urlsplit(url).query),
                }
            )
            await route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"liked": False}),
            )
        elif url == f"{BASE}/api/episodes/{EPISODE_ID}" and request.method == "GET":
            granted = state["granted"]
            denied = False
            if granted:
                state["post_episode_reads"] += 1
                if state["post_series_reads"] > 0:
                    state["reload_native_reads_completed"].set()
                denied = (
                    delayed_contradiction and state["post_episode_reads"] > 1
                    or post_confirmation_denial
                    and state["confirmation_callback_seen"]
                    and state["post_episode_reads"] > 1
                )
                if denied and late_post_episode_started is not None:
                    late_post_episode_started.set()
                if held_post_episode is not None:
                    started, release = held_post_episode
                    started.set()
                    await release.wait()
            if denied:
                await asyncio.sleep(0.15)
            await route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(episode_payload(
                    granted=granted and not denied,
                    episode_id=response_episode_id,
                )),
            )
        elif urlsplit(url).path == "/api/series/access" and request.method == "GET":
            query = dict(parse_qsl(urlsplit(url).query, keep_blank_values=True))
            state["series_queries"].append((query.get("episodeFrom"), query.get("episodeTo")))
            if series_delay_ms > 0 and (
                (query.get("episodeFrom"), query.get("episodeTo")) in {
                    ("47", "51"), ("71", "75")
                }
            ):
                await asyncio.sleep(series_delay_ms / 1000)
            if state["granted"]:
                state["post_series_reads"] += 1
                if state["post_episode_reads"] > 0:
                    state["reload_native_reads_completed"].set()
            if (
                omit_target_from_natural_series
                and (query.get("episodeFrom"), query.get("episodeTo")) != ("10", "10")
                or natural_partial_windows
                and series_episode_number is not None
                and not int(query.get("episodeFrom", "0"))
                <= series_episode_number
                <= int(query.get("episodeTo", "0"))
            ):
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({
                        "seriesAccess": {
                            "seriesHash": WORK_ID,
                            "episodeAccesses": [],
                        }
                    }),
                )
                return
            series_granted = state["granted"]
            if (
                initial_series_conflict
                and not state["granted"]
                and (query.get("episodeFrom"), query.get("episodeTo")) == ("1", "30")
            ):
                series_granted = True
            if state["granted"] and post_series_granted is not None:
                series_granted = post_series_granted
            if omit_target_from_natural_series:
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({
                        "seriesAccess": {
                            "seriesHash": WORK_ID,
                            "seriesId": WORK_ID,
                            "episodeAccesses": [{
                                "episodeId": EPISODE_ID,
                                "hasAccess": series_granted,
                                "accessType": "waitAndFree",
                                **({"timeRemainingInSeconds": post_remaining_seconds} if series_granted else {}),
                            }],
                        }
                    }),
                )
                return
            remaining = (
                pre_reload_remaining_seconds
                if state["reload_count"] == 0 and pre_reload_remaining_seconds is not None
                else post_remaining_seconds
            )
            await route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"items": [{
                    "episodeId": EPISODE_ID,
                    "hasAccess": series_granted,
                    "accessType": "waitAndFree",
                    **({"timeRemainingInSeconds": remaining} if series_granted else {}),
                }]}),
            )
        elif url == f"{BASE}/api/checkout/rental" and request.method == "POST":
            state["checkout"].append(request.post_data)
            state["checkout_received"].set()
            state["checkout_content_types"].append(
                request.headers.get("content-type")
            )
            if checkout_status == 200 or checkout_may_have_granted:
                state["granted"] = True
            await route.fulfill(
                status=checkout_status,
                content_type="application/json",
                body=json.dumps({"ok": checkout_status == 200}),
            )
        else:
            await route.abort()

    from urllib.parse import urlsplit

    await browser_context.route(f"{BASE}/**", serve)

    async def continue_to_fixture(route):
        await route.fallback()

    monkeypatch.setattr(championcross_adapter, "_fetch_main_document_response_without_redirect", continue_to_fixture)
    if checkout_dispatch_delay > 0:
        guard_type = championcross_adapter._ChampioncrossNavigationGuard
        original_guard_call = guard_type.__call__

        async def delayed_guard_call(guard, route):
            if route.request.url == f"{BASE}/api/checkout/rental":
                await asyncio.sleep(checkout_dispatch_delay)
            await original_guard_call(guard, route)

        monkeypatch.setattr(guard_type, "__call__", delayed_guard_call)
    return state, document_urls


async def _capture_one(adapter: ChampioncrossAdapter, page) -> tuple[int, ...]:
    assert await adapter.detect_state(page) is PageState.CONTENT
    identity = await adapter.get_content_identity(page)
    captures = await adapter.capture_page(page)
    assert captures
    assert all(item.data.startswith(b"\x89PNG\r\n\x1a\n") for item in captures)
    assert all(item.mime_type == "image/png" and item.file_extension == ".png" for item in captures)
    assert identity.page_number is not None
    return tuple(identity.page_id.split(","))


async def _run_ticket_runner(
    page, tmp_path, *, entry_only: bool = False, max_pages: int = 3,
    adapter: ChampioncrossAdapter | None = None, attempts=None, grants=None,
    on_grant=None,
):
    adapter = adapter or ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "ticket-work-fixture")
    attempts = [] if attempts is None else attempts
    grants = [] if grants is None else grants
    adapter.set_access_attempt_observer(attempts.append)
    def confirmed_grant(grant):
        grants.append(grant)
        if on_grant is not None:
            on_grant(grant)

    adapter.set_confirmed_access_grant_observer(confirmed_grant)
    output_dir = tmp_path / ("grant-only" if entry_only else "capture")
    result = await CrawlerRunner(
        RunConfig(
            site="championcross",
            source_url=EPISODE_URL,
            output_dir=output_dir,
            diagnostics_dir=tmp_path / "diagnostics",
            access_strategy="quota",
            quota_resource="work_ticket",
            entry_only=entry_only,
            max_pages=max_pages,
            page_turn_delay_ms=0,
            page_change_timeout_ms=3_000,
            navigation_timeout_ms=3_000,
        )
    ).run(page, adapter)
    return result, adapter, attempts, grants, output_dir


@pytest.mark.parametrize(
    ("entry_only", "checkout_dispatch_delay", "checkout_content_type"),
    [(False, 0.0, None), (True, 0.0, None), (False, 0.1, None),
     (False, 0.0, "application/json")],
    ids=["capture", "grant-only", "delayed-dispatch", "json-header-regression"],
)
@pytest.mark.parametrize("viewer_top_empty", [False, True], ids=["body-visible", "top-pr-blank"])
async def test_work_ticket_exact_checkout_persists_and_reaches_bound_target(
    browser_context, browser_page, monkeypatch, tmp_path, entry_only, checkout_dispatch_delay,
    checkout_content_type, viewer_top_empty,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context, monkeypatch,
        reload_after_checkout=True,
        checkout_dispatch_delay=checkout_dispatch_delay,
        checkout_content_type=checkout_content_type,
        viewer_top_empty=viewer_top_empty,
    )
    result, _adapter, attempts, grants, output_dir = await _run_ticket_runner(
        browser_page, tmp_path, entry_only=entry_only
    )

    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    expected_content_type = checkout_content_type or "text/plain;charset=UTF-8"
    assert state["checkout_content_types"] == [expected_content_type]
    assert state["post_episode_reads"] >= 1
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert result.entry_confirmed is entry_only
    assert result.stop_state is PageState.END
    assert len(result.pages) == (0 if entry_only else 3)
    assert [item.status for item in attempts] == ["attempting", "confirmed"]
    assert len(grants) == 1
    assert grants[0].external_id == f"{WORK_ID}:{EPISODE_ID}"
    if entry_only:
        assert not list(output_dir.glob("page-*.png"))
        assert not list(output_dir.glob("manifest.json"))
    else:
        assert (output_dir / "manifest.json").is_file()


@pytest.mark.parametrize("entry_only", [False, True], ids=["normal", "grant-only"])
async def test_work_ticket_waits_within_deadline_for_delayed_reader_body(
    browser_context, browser_page, monkeypatch, tmp_path, entry_only,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        viewer_body_delay_ms=400,
    )
    result, _adapter, attempts, grants, output_dir = await _run_ticket_runner(
        browser_page, tmp_path, entry_only=entry_only
    )

    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert result.stop_state is PageState.END
    assert len(result.pages) == (0 if entry_only else 3)
    assert [item.status for item in attempts] == ["attempting", "confirmed"]
    assert len(grants) == 1
    if entry_only:
        assert not list(output_dir.glob("manifest.json"))
    else:
        assert (output_dir / "manifest.json").is_file()


@pytest.mark.parametrize("entry_only", [False, True], ids=["normal", "grant-only"])
async def test_work_ticket_http200_allows_one_exact_target_reload(
    browser_context, browser_page, monkeypatch, tmp_path, entry_only,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
    )
    result, adapter, attempts, grants, output_dir = await _run_ticket_runner(
        browser_page,
        tmp_path,
        entry_only=entry_only,
    )

    guard = adapter._guard
    assert guard is not None
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert guard.work_ticket_checkout_response_status == 200
    assert guard.work_ticket_reload_consumed is True
    assert guard.work_ticket_reload_permit_armed is False
    assert guard.work_ticket_reload_window_active is False
    assert guard.work_ticket_reload_deadline is None
    assert guard.work_ticket_reload_started_at is not None
    reload_auth = [
        item for item in guard.work_ticket_observer._observations
        if item.kind == "auth" and item.started_at > guard.work_ticket_reload_started_at
    ]
    assert len(reload_auth) == 1
    assert reload_auth[0].auth_positive is True
    assert reload_auth[0].account_id == 123
    assert guard.violation is False
    assert adapter.get_access_consumption().consumed is True
    assert result.stop_state is PageState.END
    assert result.entry_confirmed is entry_only
    assert len(result.pages) == (0 if entry_only else 3)
    assert [item.status for item in attempts] == ["attempting", "confirmed"]
    assert len(grants) == 1
    if entry_only:
        assert not list(output_dir.glob("page-*.png"))
        assert not list(output_dir.glob("manifest.json"))
    else:
        assert (output_dir / "manifest.json").is_file()


@pytest.mark.parametrize("entry_only", [False, True], ids=["capture", "grant-only"])
async def test_work_ticket_aborts_same_episode_like_query_without_violating_guard(
    browser_context, browser_page, monkeypatch, tmp_path, entry_only,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        reload_episode_api_id=EPISODE_ID,
    )
    failed_like_requests = []
    browser_page.on(
        "requestfailed",
        lambda request: failed_like_requests.append(request.url)
        if urlsplit(request.url).path == f"/api/episodes/{EPISODE_ID}/like"
        else None,
    )

    result, adapter, attempts, grants, output_dir = await _run_ticket_runner(
        browser_page, tmp_path, entry_only=entry_only
    )

    guard = adapter._guard
    assert guard is not None
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert failed_like_requests == [
        f"{BASE}/api/episodes/{EPISODE_ID}/like?source=viewer"
    ]
    assert state["episode_like_requests_served"] == []
    assert guard.violation is False
    assert guard.reason is None
    assert result.stop_state is PageState.END
    assert len(result.pages) == (0 if entry_only else 3)
    assert [attempt.status for attempt in attempts] == ["attempting", "confirmed"]
    assert len(grants) == 1
    if entry_only:
        assert not list(output_dir.glob("page-*.png"))
        assert not list(output_dir.glob("manifest.json"))
    else:
        assert (output_dir / "manifest.json").is_file()


@pytest.mark.parametrize(
    ("episode_id", "method", "expected_reason"),
    [
        ("1111111111111", "GET", "off_target_episode_api"),
        (EPISODE_ID, "POST", "unexpected_write"),
    ],
    ids=["wrong-episode-like", "like-post"],
)
async def test_work_ticket_like_exception_shapes_remain_denied(
    browser_context, browser_page, monkeypatch, tmp_path,
    episode_id, method, expected_reason,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        reload_episode_api_id=episode_id,
        reload_episode_api_method=method,
    )
    adapter = ChampioncrossAdapter()
    attempts = []
    grants = []
    with pytest.raises(AccessConsumptionUnconfirmedError):
        await _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
        )

    guard = adapter._guard
    assert guard is not None
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert state["episode_like_requests_served"] == []
    assert guard.violation is True
    assert guard.reason == expected_reason
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert [attempt.status for attempt in attempts] in (
        ["attempting", "unknown"],
        ["attempting", "confirmed"],
    )
    assert len(grants) in {0, 1}


async def test_work_ticket_reload_waits_for_fresh_auth_request_start(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        reload_auth_delay=0.25,
    )
    adapter = ChampioncrossAdapter()
    attempts = []
    grants = []
    runner_task = asyncio.create_task(
        _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
        )
    )

    await asyncio.wait_for(state["reload_native_reads_completed"].wait(), timeout=2)
    assert runner_task.done() is False
    assert state["reload_auth_requested"].is_set() is False
    assert len(attempts) == 1
    assert attempts[0].status == "attempting"
    assert grants == []
    assert adapter._access_consumption.consumed is False

    await asyncio.wait_for(state["reload_auth_requested"].wait(), timeout=1)
    result, adapter, attempts, grants, _output_dir = await runner_task

    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert result.stop_state is PageState.END
    assert [item.status for item in attempts] == ["attempting", "confirmed"]
    assert len(grants) == 1
    guard = adapter._guard
    assert guard is not None and guard.work_ticket_reload_started_at is not None
    reload_auth = [
        item for item in guard.work_ticket_observer._observations
        if item.kind == "auth" and item.started_at > guard.work_ticket_reload_started_at
    ]
    assert len(reload_auth) == 1
    assert reload_auth[0].auth_positive is True
    assert reload_auth[0].account_id == 123


async def test_work_ticket_reload_without_fresh_auth_remains_unconfirmed(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    monkeypatch.setattr(
        championcross_adapter, "TICKET_RECONCILIATION_TIMEOUT_SECONDS", 0.2
    )
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        omit_reload_auth=True,
    )
    adapter = ChampioncrossAdapter()
    attempts = []
    grants = []

    with pytest.raises(AccessConsumptionUnconfirmedError):
        await _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
        )

    guard = adapter._guard
    assert guard is not None
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert state["reload_auth_requested"].is_set() is False
    assert guard.work_ticket_reload_consumed is True
    assert adapter.get_access_consumption().consumed is False
    assert [item.status for item in attempts] == ["attempting", "unknown"]
    assert grants == []


async def test_work_ticket_keeps_early_receipt_but_requires_complete_reloaded_proof(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    monkeypatch.setattr(
        championcross_adapter, "TICKET_RECONCILIATION_TIMEOUT_SECONDS", 2.5
    )
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        pre_reload_native_proof=True,
        hold_reload_until_released=True,
        omit_reload_auth=True,
    )
    adapter = ChampioncrossAdapter()
    attempts = []
    grants = []
    callback_reload_state: list[bool] = []
    receipt_committed = asyncio.Event()

    def record_grant(grant) -> None:
        guard = adapter._guard
        callback_reload_state.append(
            guard.work_ticket_reload_consumed if guard is not None else False
        )
        receipt_committed.set()

    adapter.set_access_attempt_observer(attempts.append)
    adapter.set_confirmed_access_grant_observer(record_grant)
    runner_task = asyncio.create_task(
        _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
            on_grant=record_grant,
        )
    )
    try:
        await asyncio.wait_for(state["checkout_received"].wait(), timeout=2.0)
        await asyncio.wait_for(receipt_committed.wait(), timeout=2.0)
        guard = adapter._guard
        assert guard is not None
        assert guard.work_ticket_reload_consumed is False
        assert adapter._access_consumption.consumed is True
        state["reload_release"].set()
        with pytest.raises(AccessConsumptionUnconfirmedError):
            await runner_task
    finally:
        state["reload_release"].set()
        if not runner_task.done():
            runner_task.cancel()
        await asyncio.gather(runner_task, return_exceptions=True)

    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert adapter.get_access_consumption().consumed is True
    assert [item.status for item in attempts] == ["attempting", "confirmed"]
    assert len(grants) == 1
    assert callback_reload_state == [False]
    assert adapter._guard is not None
    assert adapter._guard.work_ticket_reload_consumed is True
    assert adapter._guard.work_ticket_observer._latest_observation(
        "auth", after=adapter._guard.work_ticket_reload_started_at
    ) is None
    assert not list((tmp_path / "capture").glob("page-*.png"))
    assert not (tmp_path / "capture" / "manifest.json").exists()


async def test_work_ticket_natural_partial_pin_keeps_early_expiry_cap(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        pre_reload_native_proof=True,
        reload_delay_ms=150,
        series_delay_ms=100,
        natural_partial_windows=True,
        series_episode_number=3,
        series_windows=((1, 5), (47, 51)),
        pre_reload_remaining_seconds=30,
        post_remaining_seconds=250_000,
    )
    original_refresh = ChampioncrossWorkTicketObserver.refresh_pinned_target_series

    async def observe_refresh(observer, target_page, **kwargs):
        if state["reload_count"] == 0:
            state["refreshes_before_reload"] += 1
        return await original_refresh(observer, target_page, **kwargs)

    monkeypatch.setattr(
        ChampioncrossWorkTicketObserver,
        "refresh_pinned_target_series",
        observe_refresh,
    )
    adapter = ChampioncrossAdapter()
    result, adapter, _attempts, grants, _output_dir = await _run_ticket_runner(
        browser_page, tmp_path, adapter=adapter
    )

    assert result.stop_state is PageState.END
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert ("1", "5") in state["series_queries"]
    assert ("47", "51") in state["series_queries"]
    assert not any(
        query == ("3", "3") for query in state["series_queries"]
    )
    assert state["refreshes_before_reload"] == 0
    assert len(grants) == 1
    assert adapter._work_ticket_expiry == grants[0].access_granted_until
    assert grants[0].access_granted_until < datetime.now(UTC) + timedelta(minutes=2)


async def test_work_ticket_reload_wrong_fresh_account_remains_unconfirmed(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        reload_auth_delay=0.15,
        post_auth_user=456,
    )
    adapter = ChampioncrossAdapter()
    attempts = []
    grants = []

    with pytest.raises(AccessConsumptionUnconfirmedError):
        await _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
        )

    guard = adapter._guard
    assert guard is not None
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert state["reload_auth_requested"].is_set() is True
    assert guard.work_ticket_reload_consumed is True
    assert adapter.get_access_consumption().consumed is False
    assert [item.status for item in attempts] == ["attempting", "unknown"]
    assert grants == []


async def test_work_ticket_rejects_reload_to_another_episode(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        reload_target=f"{BASE}/episodes/0000000000001",
    )
    adapter = ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "ticket-work-reload-target")
    attempts = []
    adapter.set_access_attempt_observer(attempts.append)

    with pytest.raises(AccessConsumptionUnconfirmedError):
        await _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
        )

    guard = adapter._guard
    assert guard is not None
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert document_urls == [EPISODE_URL]
    assert guard.work_ticket_checkout_response_status == 200
    assert guard.work_ticket_reload_consumed is False
    assert guard.work_ticket_reload_permit_armed is False
    assert guard.work_ticket_reload_window_active is False
    assert guard.reason == "unexpected_navigation"
    assert adapter.get_access_consumption().consumed is False
    assert [item.status for item in attempts] == ["attempting", "unknown"]


async def test_work_ticket_reload_permit_is_not_reusable_after_entry(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
    )
    result, adapter, _attempts, _grants, _output_dir = await _run_ticket_runner(
        browser_page,
        tmp_path,
    )
    guard = adapter._guard
    assert guard is not None
    assert result.stop_state is PageState.END
    assert guard.work_ticket_reload_consumed is True
    assert guard.work_ticket_reload_permit_armed is False
    assert guard.work_ticket_reload_window_active is False

    with pytest.raises(PlaywrightError):
        await browser_page.goto(EPISODE_URL)

    assert guard.reason == "unexpected_navigation"
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert document_urls == [EPISODE_URL, EPISODE_URL]


@pytest.mark.parametrize(
    "checkout_content_type",
    [
        "text/plain",
        "text/plain;charset=iso-8859-1",
        "text/plain;charset=utf-8;foo=bar",
        "application/octet-stream",
    ],
    ids=["bare-plain", "wrong-charset", "extra-parameter", "other-media"],
)
async def test_work_ticket_rejects_unsupported_checkout_mime_without_dispatch(
    browser_context, browser_page, monkeypatch, tmp_path, checkout_content_type,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        checkout_content_type=checkout_content_type,
    )
    adapter = ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "ticket-work-mime")
    attempts = []
    adapter.set_access_attempt_observer(attempts.append)

    with pytest.raises(AccessConsumptionUnconfirmedError):
        await _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
        )

    assert state["checkout"] == []
    assert state["checkout_content_types"] == []
    assert await browser_page.evaluate("window.__ticketClicks || 0") == 1
    assert document_urls == [EPISODE_URL]
    assert adapter.get_access_consumption().consumed is False
    assert [item.status for item in attempts] == ["attempting", "unknown"]


async def test_work_ticket_uses_target_point_query_when_natural_window_omits_target(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        series_episode_number=10,
        omit_target_from_natural_series=True,
    )
    result, _adapter, attempts, grants, _output_dir = await _run_ticket_runner(
        browser_page, tmp_path
    )

    assert state["series_queries"].count(("1", "5")) == 2
    assert state["series_queries"].count(("63", "67")) == 2
    assert state["series_queries"].count(("10", "10")) == 2
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert result.stop_state is PageState.END
    assert [item.status for item in attempts] == ["attempting", "confirmed"]
    assert len(grants) == 1


async def test_work_ticket_target_covering_native_window_without_row_fails_closed(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        series_episode_number=10,
        omit_target_from_natural_series=True,
        series_windows=((1, 10),),
    )
    with pytest.raises(UnknownPageStateError):
        await _run_ticket_runner(browser_page, tmp_path)

    assert state["checkout"] == []
    assert state["series_queries"] == [("1", "10")]
    assert document_urls == [EPISODE_URL]


async def test_work_ticket_prestate_rejects_newer_covering_grant_conflict(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        initial_series_conflict=True,
    )
    try:
        await _run_ticket_runner(browser_page, tmp_path)
    except UnknownPageStateError:
        pass
    else:
        pytest.fail(f"expected contradictory prestate stop: {state!r}")

    assert state["checkout"] == []
    assert ("1", "10") in state["series_queries"]
    assert ("1", "30") in state["series_queries"]
    assert document_urls == [EPISODE_URL]


async def test_existing_work_grant_only_is_skip_without_discovery_refresh(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context, monkeypatch, initial_granted=True
    )
    attempts = []
    grants = []
    adapter = ChampioncrossAdapter()

    with pytest.raises(AccessResourceUnavailableError) as raised:
        await _run_ticket_runner(
            browser_page,
            tmp_path,
            entry_only=True,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
        )

    assert raised.value.reason == "work_ticket_already_granted"
    assert raised.value.refresh_discovery is False
    assert state["checkout"] == []
    assert state["post_episode_reads"] == 1
    assert document_urls == [EPISODE_URL]
    assert attempts == []
    assert len(grants) == 1
    assert grants[0].external_id == f"{WORK_ID}:{EPISODE_ID}"
    assert grants[0].access_granted_until is not None
    assert adapter.get_access_consumption().consumed is False


@pytest.mark.parametrize("resource", ["work_ticket", "premium_ticket"])
@pytest.mark.parametrize("access_variant", ["ordinary", "campaign", "member"])
async def test_public_free_target_refreshes_before_ticket_entry(
    browser_context, browser_page, monkeypatch, resource, access_variant,
):
    await _install_document_route(
        browser_context, monkeypatch, access_variant=access_variant
    )
    requests: list[tuple[str, str]] = []
    browser_page.on(
        "request", lambda request: requests.append((request.method, request.url))
    )
    adapter = ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "ticket-free-refresh")
    await adapter.prepare_page(browser_page)
    await adapter.configure_run(browser_page, "quota")
    await adapter.configure_quota_resource(browser_page, resource)
    await browser_page.goto(adapter.resolve_initial_navigation_url(EPISODE_URL))

    with pytest.raises(AccessResourceUnavailableError) as raised:
        await adapter.initialize(browser_page)

    assert raised.value.refresh_discovery is True
    assert raised.value.reason == "championcross_public_free_refresh"
    assert not any(
        method == "POST" and url.endswith("/api/checkout/rental")
        for method, url in requests
    )
    assert adapter.get_access_consumption().consumed is False


async def test_work_ticket_dispatch_after_deadline_is_disarmed(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context, monkeypatch, checkout_dispatch_delay=0.15
    )
    monkeypatch.setattr(championcross_adapter, "TICKET_RECONCILIATION_TIMEOUT_SECONDS", 0.05)
    adapter = ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "ticket-work-deadline")
    attempts = []
    grants = []
    adapter.set_access_attempt_observer(attempts.append)
    adapter.set_confirmed_access_grant_observer(grants.append)

    with pytest.raises(AccessConsumptionUnconfirmedError):
        await _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
        )

    # Let the already-created browser route callback resume after the timeout.
    await asyncio.sleep(0.2)
    assert state["checkout"] == []
    assert await browser_page.evaluate("window.__ticketClicks") == 1
    assert state["post_episode_reads"] == 0
    assert document_urls == [EPISODE_URL]
    assert adapter.get_access_consumption().consumed is False
    assert adapter._work_ticket_expiry is None
    assert grants == []
    assert [item.status for item in attempts] == ["attempting", "unknown"]


@pytest.mark.parametrize(
    ("fixture_options", "error_type", "checkout_count", "attempt_statuses"),
    [
        pytest.param(
            {"recovery": 600}, AccessResourceUnavailableError, 0, [], id="active-recovery"
        ),
        pytest.param(
            {"duplicate_control": True}, AccessResourceUnavailableError, 0, [], id="duplicate-cta"
        ),
        pytest.param(
            {"covered_control": True}, AccessResourceUnavailableError, 0, [], id="covered-cta"
        ),
        pytest.param(
            {"checkout_status": 402, "reload_after_checkout": True}, AccessConsumptionUnconfirmedError, 1,
            ["attempting", "unknown"], id="checkout-402-unknown-consumption"
        ),
        pytest.param(
            {"checkout_status": 500, "checkout_may_have_granted": True},
            AccessConsumptionUnconfirmedError, 1, ["attempting", "unknown"],
            id="checkout-500-possible-debit"
        ),
        pytest.param(
            {"checkout_status": 403}, AccessStopError, 1,
            ["attempting", "unknown"], id="checkout-403-fatal"
        ),
        pytest.param(
            {"checkout_status": 429}, AccessStopError, 1,
            ["attempting", "unknown"], id="checkout-429-fatal"
        ),
        pytest.param(
            {"reload_after_checkout": True, "reload_auth_user": 456},
            AccessConsumptionUnconfirmedError, 1,
            ["attempting", "unknown"], id="post-checkout-account-change"
        ),
        pytest.param(
            {"response_episode_id": "wrong-episode"}, UnknownPageStateError, 0, [],
            id="wrong-native-episode"
        ),
    ],
)
async def test_work_ticket_unsafe_fixture_state_stops_without_retry(
    browser_context, browser_page, monkeypatch, tmp_path,
    fixture_options, error_type, checkout_count, attempt_statuses,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context, monkeypatch, **fixture_options
    )
    adapter = ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "ticket-work-negative")
    attempts = []
    grants = []
    adapter.set_access_attempt_observer(attempts.append)
    adapter.set_confirmed_access_grant_observer(grants.append)

    with pytest.raises(error_type):
        await _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
        )

    assert len(state["checkout"]) == checkout_count
    expected_document_count = (
        2
        if fixture_options.get("reload_after_checkout")
        and fixture_options.get("checkout_status", 200) == 200
        and checkout_count == 1
        else 1
    )
    assert document_urls == [EPISODE_URL] * expected_document_count
    if expected_document_count == 1:
        assert await browser_page.evaluate("window.__ticketClicks || 0") == checkout_count
    assert adapter.get_access_consumption().consumed is False
    assert adapter._work_ticket_expiry is None
    assert grants == []
    assert [item.status for item in attempts] == attempt_statuses


async def test_work_ticket_observer_overflow_after_dispatch_is_unconfirmed(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    monkeypatch.setattr(championcross_access, "MAX_TICKET_EVENTS", 4)
    state, document_urls = await _install_work_ticket_fixture(
        browser_context, monkeypatch, reload_after_checkout=True
    )
    adapter = ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "ticket-work-overflow")
    attempts = []
    grants = []
    adapter.set_access_attempt_observer(attempts.append)
    adapter.set_confirmed_access_grant_observer(grants.append)

    with pytest.raises(AccessConsumptionUnconfirmedError):
        await _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
        )

    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert adapter.get_access_consumption().consumed is False
    assert grants == []
    assert [item.status for item in attempts] == ["attempting", "unknown"]


async def test_work_ticket_native_conflict_before_proof_is_unconfirmed(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    monkeypatch.setattr(championcross_adapter, "TICKET_RECONCILIATION_TIMEOUT_SECONDS", 0.05)
    state, document_urls = await _install_work_ticket_fixture(
        browser_context, monkeypatch, reload_after_checkout=True, post_series_granted=False
    )
    adapter = ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "ticket-work-native-conflict")
    attempts = []
    grants = []
    adapter.set_access_attempt_observer(attempts.append)
    adapter.set_confirmed_access_grant_observer(grants.append)

    with pytest.raises(AccessConsumptionUnconfirmedError):
        await _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
        )

    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert adapter.get_access_consumption().consumed is False
    assert grants == []
    assert [item.status for item in attempts] == ["attempting", "unknown"]


async def test_work_ticket_delayed_native_denial_blocks_capture_after_confirmation(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    late_denial_started = asyncio.Event()
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        post_confirmation_denial=True,
        late_post_episode_started=late_denial_started,
    )
    adapter = ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "ticket-work-conflict")
    attempts = []
    grants = []
    adapter.set_access_attempt_observer(attempts.append)
    late_native_task = None

    def after_confirmation(_grant):
        nonlocal late_native_task
        state["confirmation_callback_seen"] = True
        late_native_task = asyncio.create_task(
            browser_page.evaluate(
                "url => fetch(url).then(response => response.status)",
                f"/api/episodes/{EPISODE_ID}",
            )
        )

    with pytest.raises(UnknownPageStateError):
        await _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
            on_grant=after_confirmation,
        )

    await asyncio.wait_for(late_denial_started.wait(), timeout=2)
    assert late_native_task is not None
    assert await asyncio.wait_for(late_native_task, timeout=2) == 200

    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert state["post_episode_reads"] >= 2
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert adapter.get_access_consumption().consumed is True
    assert len(grants) == 1
    assert grants[0].external_id == f"{WORK_ID}:{EPISODE_ID}"
    assert [item.status for item in attempts] == ["attempting", "confirmed"]


async def test_work_ticket_cancellation_during_reconciliation_preserves_grant(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    post_episode_started = asyncio.Event()
    release_post_episode = asyncio.Event()
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        held_post_episode=(post_episode_started, release_post_episode),
    )
    adapter = ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "ticket-work-cancel")
    attempts = []
    grants = []
    adapter.set_access_attempt_observer(attempts.append)
    adapter.set_confirmed_access_grant_observer(grants.append)
    runner_task = asyncio.create_task(
        _run_ticket_runner(
            browser_page,
            tmp_path,
            adapter=adapter,
            attempts=attempts,
            grants=grants,
        )
    )
    await asyncio.wait_for(post_episode_started.wait(), timeout=3)
    runner_task.cancel()
    await asyncio.sleep(0)
    release_post_episode.set()

    with pytest.raises(asyncio.CancelledError):
        await runner_task

    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert state["post_episode_reads"] >= 1
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert adapter.get_access_consumption().consumed is True
    assert len(grants) == 1
    assert grants[0].external_id == f"{WORK_ID}:{EPISODE_ID}"
    assert [item.status for item in attempts] == ["attempting", "confirmed"]



@pytest.mark.parametrize("grant_only", [False, True], ids=["normal-zip", "grant-only-pending"])
async def test_work_ticket_batch_commits_only_confirmed_consumption(
    browser_context, browser_page, monkeypatch, tmp_path, grant_only,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context, monkeypatch, reload_after_checkout=True
    )
    access_attempts = []
    catalog, executor, plan, sources = _make_batch(
        tmp_path, first_quota=True, access_attempt_sink=access_attempts.append
    )
    candidates = [row for row in plan.candidates if row.access_strategy == "quota"]
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.source_id == sources[0][1].id
    assert candidate.locator == EPISODE_URL
    output_root = tmp_path / "batch-output"

    if grant_only:
        result = await executor.execute_grant_only_candidate(
            browser_page, candidate, output_root=output_root, max_pages=3, now=NOW,
        )
        assert result.resource == "work_ticket"
        assert result.resource_consumed is True
        assert catalog.get_item(candidate.item_id).status == "pending"
        assert catalog.list_artifacts(item_id=candidate.item_id) == []
        assert list(output_root.rglob("*.zip")) == []
        assert list(output_root.rglob("page-*.png")) == []
        runs = catalog.list_crawl_runs(item_id=candidate.item_id, status="succeeded")
        assert len(runs) == 1 and runs[0].page_count == 0
    else:
        result = await executor.execute_candidate(
            browser_page,
            candidate,
            output_root=output_root,
            library_dir=tmp_path / "Books",
            max_pages=3,
            now=NOW,
        )
        assert result.archive_path.is_file()
        assert result.page_count == 3
        assert catalog.get_item(candidate.item_id).status == "completed"
        assert len(catalog.list_artifacts(item_id=candidate.item_id, state="present")) == 1
        with zipfile.ZipFile(result.archive_path) as archive:
            assert len(archive.namelist()) == 3
            assert archive.testzip() is None

    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert [item.status for item in access_attempts] == ["attempting", "confirmed"]
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    work_id = catalog.get_item(candidate.item_id).work_id
    resource_state = catalog.get_quota_resource_state(
        work_id, site="championcross", resource="work_ticket"
    )
    assert resource_state is not None
    assert resource_state.last_consumed_at is not None
    assert catalog.get_source(candidate.source_id).access_granted_until is not None


async def test_work_ticket_batch_keeps_confirmed_grant_when_viewer_fails(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        reload_after_checkout=True,
        transition_viewer=False,
    )
    monkeypatch.setattr(championcross_adapter, "VIEWER_TIMEOUT_MS", 250)
    access_attempts = []
    catalog, executor, plan, _sources = _make_batch(
        tmp_path, first_quota=True, access_attempt_sink=access_attempts.append
    )
    candidate = next(row for row in plan.candidates if row.access_strategy == "quota")

    with pytest.raises(CandidateExecutionError) as caught:
        await executor.execute_candidate(
            browser_page,
            candidate,
            output_root=tmp_path / "failed-batch-output",
            library_dir=tmp_path / "Books",
            max_pages=3,
            now=NOW,
        )

    assert caught.value.resource_consumed is True
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert state["post_episode_reads"] >= 1
    assert document_urls == [EPISODE_URL, EPISODE_URL]
    assert [item.status for item in access_attempts] == ["attempting", "confirmed"]
    work_id = catalog.get_item(candidate.item_id).work_id
    assert catalog.get_quota_resource_state(
        work_id, site="championcross", resource="work_ticket"
    ) is not None
    assert catalog.get_source(candidate.source_id).access_granted_until is not None
    assert catalog.get_item(candidate.item_id).status == "pending"
    assert catalog.list_artifacts(item_id=candidate.item_id) == []
    runs = catalog.list_crawl_runs(item_id=candidate.item_id, status="failed")
    assert len(runs) == 1


async def test_work_ticket_batch_keeps_possible_debit_unconfirmed(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    state, document_urls = await _install_work_ticket_fixture(
        browser_context,
        monkeypatch,
        checkout_status=500,
        checkout_may_have_granted=True,
    )
    access_attempts = []
    catalog, executor, plan, _sources = _make_batch(
        tmp_path, first_quota=True, access_attempt_sink=access_attempts.append
    )
    candidate = next(row for row in plan.candidates if row.access_strategy == "quota")

    with pytest.raises(CandidateExecutionError) as caught:
        await executor.execute_candidate(
            browser_page,
            candidate,
            output_root=tmp_path / "unknown-debit-output",
            library_dir=tmp_path / "Books",
            max_pages=3,
            now=NOW,
        )

    assert caught.value.resource_consumed is None
    assert state["checkout"] == ['{"articleIds":["9be2fa7797f29"]}']
    assert state["granted"] is True  # synthetic possible-debit site state
    assert state["post_episode_reads"] == 0
    assert document_urls == [EPISODE_URL]
    assert [item.status for item in access_attempts] == ["attempting", "unknown"]
    assert catalog.get_item(candidate.item_id).status == "pending"
    assert catalog.list_artifacts(item_id=candidate.item_id) == []
    assert catalog.get_quota_resource_state(
        candidate.work_id, site="championcross", resource="work_ticket"
    ) is None
    assert catalog.get_source(candidate.source_id).access_granted_until is None
    assert len(catalog.list_crawl_runs(item_id=candidate.item_id, status="failed")) == 1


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


@pytest.mark.parametrize(
    ("access_variant", "top_empty", "store_cell"),
    [
        ("ordinary", False, ""),
        ("campaign", False, ""),
        ("member", False, ""),
        ("omitted", False, ""),
        ("rental", False, ""),
        ("rental-omitted", False, ""),
        ("campaign", True, ""),
        ("ordinary", False, '<div class="series-eplist-store-item"></div>'),
        ("member", False, '<div class="series-eplist-store-item"><a href="/store_items/123">Synthetic volume</a></div>'),
        ("rental", False, '<div class="series-eplist-store-item"></div>'),
    ],
    ids=["ordinary", "campaign", "member", "omitted", "rental", "rental-omitted", "campaign-top-empty",
         "ordinary-empty-store", "member-volume-store", "rental-empty-store"],
)
async def test_direct_batch_plans_executes_packages_and_completes_catalog(
    browser_context, browser_page, monkeypatch, tmp_path, access_variant, top_empty, store_cell
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    page_roles = None
    expected_count = 3
    if top_empty:
        page_roles = [
            "top-pr", "top-empty", *(["body"] * 15), "ci",
            "pr", "pr", "pr", "prelast-ad", "good", "last",
        ]
        expected_count = 15
    document_urls = await _install_document_route(
        browser_context, monkeypatch, native_source=True, access_variant=access_variant,
        page_roles=page_roles,
        entry_html=(
            lambda body: body.replace(
                '<a class="series-eplist-item-link"',
                store_cell + '<a class="series-eplist-item-link"',
            )
        ) if store_cell else None,
    )
    rented = access_variant.startswith("rental")
    catalog, executor, plan, sources = _make_batch(tmp_path, rented=rented)

    direct_candidates = [row for row in plan.candidates if row.access_strategy == "direct"]
    quota_candidates = [row for row in plan.candidates if row.access_strategy == "quota"]
    assert len(direct_candidates) == 2
    assert len(quota_candidates) == 1
    candidate = direct_candidates[0]
    quota_candidate = quota_candidates[0]
    assert candidate.source_id == sources[0][1].id
    paid_grant_candidate = next(row for row in direct_candidates if row.source_id == sources[2][1].id)
    assert paid_grant_candidate.access_strategy == "direct"
    assert paid_grant_candidate.quota_resource is None
    assert candidate.access_strategy == "direct"
    assert candidate.quota_resource is None
    assert quota_candidate.source_id == sources[1][1].id
    assert quota_candidate.quota_resource == "work_ticket"
    assert quota_candidate.quota_scope == "work"
    assert quota_candidate.quota_limit == 1
    assert quota_candidate.quota_commit_mode == "after_observed_consumption"
    assert catalog.get_work(catalog.get_item(candidate.item_id).work_id).genre is None
    assert candidate.metadata.get("genre") is None
    assert plan.quota_count == 1
    assert {source.access_mode for _, source, _ in sources[1:]} >= {
        "quota", "paid", "unknown"
    }

    result = await executor.execute_candidate(
        browser_page,
        candidate,
        output_root=tmp_path / "batch-output",
        library_dir=tmp_path / "Books",
        max_pages=expected_count,
        now=NOW,
    )

    assert result.page_count == expected_count
    assert document_urls == [EPISODE_URL]
    assert result.stop_reason == "end"
    assert result.archive_path.is_file()
    assert result.archive_path.parent.parent.name == "漫画"
    assert result.status_path.is_file()
    assert catalog.get_item(candidate.item_id).status == "completed"
    assert catalog.get_source(candidate.source_id).quota_started_at is None
    assert catalog.get_source(candidate.source_id).access_granted_until == (RENTAL_GRANT if rented else None)
    assert len(catalog.list_crawl_runs(item_id=candidate.item_id, status="succeeded")) == 1
    assert len(catalog.list_artifacts(item_id=candidate.item_id, state="present")) == 1
    assert all(catalog.get_item(item.id).status == "pending" for item, _, _ in sources[1:])
    with zipfile.ZipFile(result.archive_path) as archive:
        names = archive.namelist()
        assert len(names) == expected_count
        assert archive.testzip() is None
        assert all(name.endswith(".webp") for name in names)
        assert all(archive.read(name)[8:16] == b"WEBPVP8L" for name in names)
        if top_empty:
            expected_colors = [(225, 74, 81), (67, 137, 206), (50, 162, 113)]
            for slot, name in enumerate(names, start=2):
                with archive.open(name) as source, Image.open(source) as image:
                    assert image.convert("RGB").getpixel((8, 12)) == expected_colors[(slot - 1) % 3]


async def test_paid_public_wrapper_with_native_rental_runs_direct_without_checkout(
    browser_context, browser_page, monkeypatch, tmp_path,
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    paid_wrapper = (
        '<div class="series-eplist-item-access-paid">'
        '<span class="series-eplist-item-access-paid-item" data-e2e="eliPrice">'
        '50<img data-e2e="eliCoinIcon" alt="&#x30B3;&#x30A4;&#x30F3;">'
        '</span></div>'
    )
    quota_icons = (
        '<svg class="series-eplist-item-access-icon" data-e2e="eliWfIcon"></svg>'
        '<svg class="series-eplist-item-access-icon" data-e2e="eliIfIcon"></svg>'
    )
    document_urls = await _install_document_route(
        browser_context,
        monkeypatch,
        access_variant="rental",
        entry_html=lambda document: document.replace(quota_icons, paid_wrapper),
    )
    adapter = ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "paid-rental-direct")
    adapter.configure_existing_access_grant(
        datetime.now().astimezone() + timedelta(days=10)
    )
    requests: list[tuple[str, str]] = []
    browser_page.on(
        "request", lambda request: requests.append((request.method, request.url))
    )
    result = await CrawlerRunner(
        RunConfig(
            site="championcross",
            source_url=EPISODE_URL,
            output_dir=tmp_path / "paid-direct",
            diagnostics_dir=tmp_path / "paid-direct-diagnostics",
            access_strategy="direct",
            max_pages=3,
            page_turn_delay_ms=0,
            page_change_timeout_ms=3_000,
            navigation_timeout_ms=3_000,
        )
    ).run(browser_page, adapter)

    assert result.stop_state is PageState.END
    assert len(result.pages) == 3
    assert await browser_page.locator(
        '.series-eplist-item-access-paid span[data-e2e="eliPrice"] img[data-e2e="eliCoinIcon"]'
    ).evaluate_all(
        "nodes => nodes.filter(node => node.alt === String.fromCodePoint(0x30b3, 0x30a4, 0x30f3)).length"
    ) == 1
    assert document_urls == [EPISODE_URL]
    assert not any(
        method == "POST" and url.endswith("/api/checkout/rental")
        for method, url in requests
    )
    assert (tmp_path / "paid-direct" / "manifest.json").is_file()
@pytest.mark.parametrize("mutation", ["missing-root-flag", "missing-blank", "interior-blank", "canvas"])
async def test_top_empty_layout_requires_exact_canvas_free_lead_in(
    browser_context, browser_page, monkeypatch, mutation
):
    await browser_page.set_viewport_size({"width": 800, "height": 600})
    roles = ["top-pr", "top-empty", "body", "body", "ci", "pr", "good", "last"]
    await _prepare_fixture(browser_context, browser_page, monkeypatch, page_roles=roles)
    await browser_page.locator(".-cv-f-page-current").wait_for()
    script = {
        "missing-root-flag": """document.querySelector('.-cv').classList.remove('mode-has-top-emptypage')""",
        "missing-blank": """document.querySelector('[data-slot="1"]').classList.remove('mode-empty')""",
        "interior-blank": """document.querySelector('[data-slot="2"]').classList.add('mode-empty')""",
        "canvas": """document.querySelector('[data-slot="1"]').append(document.createElement('canvas'))""",
    }[mutation]
    await browser_page.evaluate(f"() => {{ {script} }}")
    raw = await browser_page.evaluate(championcross_adapter._VIEWER_SNAPSHOT_SCRIPT)
    with pytest.raises(UnknownPageStateError, match="top empty|non-body slot"):
        championcross_adapter._parse_snapshot(raw)


async def test_viewer_without_current_row_requires_matching_campaign_listing(
    browser_context, browser_page, monkeypatch,
):
    document_urls = await _install_document_route(
        browser_context, monkeypatch, access_variant="omitted", listing_label="待つと無料",
    )
    adapter = ChampioncrossAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.goto(adapter.resolve_initial_navigation_url(EPISODE_URL))

    with pytest.raises(UnknownPageStateError, match="does not prove a campaign or active rental"):
        await adapter.initialize(browser_page)
    assert document_urls == [EPISODE_URL, WORK_URL, f"{WORK_URL}/1"]
    assert len(browser_context.pages) == 1


async def test_manual_viewer_proves_rental_missing_from_preview(browser_context, browser_page, monkeypatch):
    document_urls = await _install_document_route(
        browser_context, monkeypatch, access_variant="rental-omitted",
    )
    adapter = ChampioncrossAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.goto(adapter.resolve_initial_navigation_url(EPISODE_URL))

    await adapter.initialize(browser_page)

    assert adapter._proof.rental
    assert document_urls == [EPISODE_URL, WORK_URL, f"{WORK_URL}/1"]
    assert len(browser_context.pages) == 1


@pytest.mark.parametrize("variant", ["rental", "rental-omitted"])
async def test_rental_access_drift_stops_capture(browser_context, browser_page, monkeypatch, variant):
    await _install_document_route(browser_context, monkeypatch, access_variant=variant)
    adapter = ChampioncrossAdapter()
    await adapter.configure_target_identity(f"{WORK_ID}:{EPISODE_ID}", "work")
    await adapter.configure_run(browser_page, "direct")
    adapter.configure_existing_access_grant(datetime.fromisoformat(RENTAL_GRANT))
    await adapter.prepare_page(browser_page)
    await browser_page.goto(adapter.resolve_initial_navigation_url(EPISODE_URL))
    await adapter.initialize(browser_page)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT

    await browser_page.locator(".series-eplist.mode-user").evaluate("node => node.remove()")

    with pytest.raises(UnknownPageStateError, match="no longer proves active rental access"):
        await adapter.capture_page(browser_page)


@pytest.mark.parametrize("entry_case", ["different_canonical", "different_work", "different_row", "charge_gate"])
async def test_batch_stops_before_capture_for_wrong_episode_or_gate(
    browser_context, browser_page, monkeypatch, tmp_path, entry_case,
):
    other_episode = f"{BASE}/episodes/4c540e7f913c1"
    substitutions = {
        "different_canonical": (
            f'rel="canonical" href="{EPISODE_URL}"',
            f'rel="canonical" href="{other_episode}"',
        ),
        "different_work": (f'data-series-hash="{WORK_ID}"', 'data-series-hash="0000000000000"'),
        "different_row": (
            f'data-e2e="eliLnk" href="{EPISODE_URL}"',
            f'data-e2e="eliLnk" href="{other_episode}"',
        ),
        "charge_gate": (
            '<div class="ep-main-content mode-viewer"></div>',
            '<div class="ep-main-content mode-charge"><button class="ep-charge-act-btn">会員登録</button></div>',
        ),
    }
    before, after = substitutions[entry_case]
    document_urls = await _install_document_route(
        browser_context, monkeypatch,
        access_variant="ordinary" if entry_case == "different_row" else "omitted",
        entry_html=lambda html: html.replace(before, after, 1),
    )
    catalog, executor, plan, _sources = _make_batch(tmp_path)
    candidate = plan.candidates[0]
    expected_error = AccessResourceUnavailableError if entry_case == "charge_gate" else CandidateExecutionError

    with pytest.raises(expected_error) as failure:
        await executor.execute_candidate(
            browser_page, candidate, output_root=tmp_path / "batch-output",
            library_dir=tmp_path / "Books", max_pages=3, now=NOW,
        )

    if isinstance(failure.value, CandidateExecutionError):
        assert failure.value.retryable is False
        assert failure.value.unknown_page_state is False
        assert "differs from the configured" in str(failure.value)
    else:
        assert str(failure.value) == "championcross_direct_entry_requires_login_or_resource"
    assert document_urls == [EPISODE_URL]
    assert catalog.get_item(candidate.item_id).status == "pending"
    assert catalog.list_artifacts(item_id=candidate.item_id, state="present") == []
    assert not list((tmp_path / "Books").rglob("*.zip"))


async def test_member_campaign_requires_matching_signed_in_viewer_row(
    browser_context, browser_page, monkeypatch,
):
    await _install_document_route(browser_context, monkeypatch, access_variant="member")
    adapter = ChampioncrossAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.goto(adapter.resolve_initial_navigation_url(EPISODE_URL))
    await browser_page.locator(".mode-user [data-e2e='eliMemFreeBadge']").evaluate(
        "node => { node.textContent = '待つと無料'; }"
    )

    with pytest.raises(UnknownPageStateError, match="no settled same-document public free or rental proof"):
        await wait_for_episode_access(
            browser_page, episode_url=EPISODE_URL, episode_id=EPISODE_ID, timeout_ms=500,
        )


@pytest.mark.parametrize("owner", ["public", "user"])
@pytest.mark.parametrize(
    "extra",
    [
        '<div class="unrecognized-cell"></div>',
        '<span class="series-eplist-store-item"></span>',
        '<div class="series-eplist-store-item extra"></div>',
        '<div class="series-eplist-store-item"></div>' * 2,
        '<a class="series-eplist-item-link" data-e2e="eliLnk" href="/episodes/0000000000001">Other</a>',
        '<div class="series-eplist-store-item"><span data-e2e="eliFreeBadge">無料</span></div>',
    ],
    ids=["unknown", "wrong-tag", "extra-class", "duplicate-store", "competing-link", "outside-badge"],
)
async def test_current_row_structure_does_not_accept_ambiguous_store_cells(
    browser_context, browser_page, monkeypatch, owner, extra,
):
    await _install_document_route(browser_context, monkeypatch, access_variant="member")
    adapter = ChampioncrossAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.goto(adapter.resolve_initial_navigation_url(EPISODE_URL))
    root = ".series-eplist:not(.mode-user)" if owner == "public" else ".series-eplist.mode-user"
    await browser_page.locator(f"{root} .series-eplist-item.mode-current").evaluate(
        "(row, extra) => row.insertAdjacentHTML('afterbegin', extra)", extra,
    )
    with pytest.raises(UnknownPageStateError):
        await wait_for_episode_access(
            browser_page, episode_url=EPISODE_URL, episode_id=EPISODE_ID,
            expected_work_id=WORK_ID, timeout_ms=500,
        )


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
