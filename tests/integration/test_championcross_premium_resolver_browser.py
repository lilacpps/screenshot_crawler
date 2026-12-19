from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit

import pytest
from playwright.async_api import async_playwright
from pytest import LogCaptureFixture, MonkeyPatch

from screenshot_crawler.core.errors import (
    AccessConsumptionUnconfirmedError,
    AccessStopError,
    UnknownPageStateError,
)
from screenshot_crawler.site_adapters.championcross import premium_access
from screenshot_crawler.site_adapters.championcross.adapter import ChampioncrossAdapter

pytestmark = pytest.mark.asyncio(loop_scope="module")

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "championcross_resolver_viewer_fixture",
    ROOT / "tests/integration/test_championcross_viewer_browser.py",
)
viewer_fixture = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(viewer_fixture)

BASE = "https://championcross.jp"
WORK_HASH = viewer_fixture.WORK_ID
EPISODE_IDS = (viewer_fixture.EPISODE_ID, "9be2fa7797f30", "9be2fa7797f31")
GACHA_LABEL = "\u30ac\u30c1\u30e3\u3092\u307e\u308f\u3057\u3066 \u30c1\u30b1\u30c3\u30c8\u3092GET! \u3059\u3050\u7121\u6599\u30ac\u30c1\u30e3\u3092\u307e\u308f\u3059"


def _candidates(work_hash: str = WORK_HASH, episode_ids: tuple[str, ...] = EPISODE_IDS):
    return tuple(
        SimpleNamespace(
            locator=f"{BASE}/episodes/{episode_id}",
            external_id=f"{work_hash}:{episode_id}",
            work_id=17,
            source_id=index,
            site="championcross",
            quota_resource="premium_ticket",
            access_strategy="quota",
            consumes_quota=True,
        )
        for index, episode_id in enumerate(episode_ids, start=1)
    )


def _native_episode(
    episode_id: str, work_hash: str, state: dict[str, object]
) -> dict[str, object]:
    series: dict[str, object] = {"id": work_hash}
    if state.get("recovery_present", True):
        series["waitAndFreeRecoveryTime"] = state.get("recovery", 3600)
    episode = {
        "id": episode_id,
        "series": series,
        "access": {
            "episodeId": episode_id,
            "hasAccess": False,
            "accessType": "waitAndFree",
            "isDisableBonus": False,
        },
    }
    if state.get("series_episode_number") is not None:
        episode["seriesEpisodeNumber"] = state["series_episode_number"]
    return {"episode": episode}


async def _resolver_page(
    context,
    *,
    state: dict[str, object] | None = None,
    requests: list[tuple[str, str, str | None]] | None = None,
    work_hash: str = WORK_HASH,
    episode_ids: tuple[str, ...] = EPISODE_IDS,
):
    page = await context.new_page()
    requests = requests if requests is not None else []
    state = state if state is not None else {
        "stock": 0,
        "stock_payload_valid": True,
        "recovery_present": True,
        "recovery": 3600,
        "work_ready": False,
        "coins": 25,
        "gacha_enabled": True,
        "gacha_times": 0,
        "gacha_opacity": 1,
        "gacha_dialog": False,
        "ifread_opacity": 1,
        "ifread_sibling": None,
        "ifread_cost_attribute": False,
        "gacha_posts": 0,
        "gacha_gets": 0,
        "episode_documents": [],
        "blocked_retry_posts": 0,
        "series_queries": [],
    }

    home = '''<!doctype html><html><body><div>home</div><script>
      Promise.all([fetch('/api/auth/session'),fetch('/api/userPoint'),fetch('/api/gacha')]);
    </script></body></html>'''
    gacha = f'''<!doctype html><html><body><a data-e2e="gachaExecBtn" class="gacha-btn mode-user"
      href="#" style="display:block;width:420px;height:60px;opacity:__GACHA_OPACITY__">{GACHA_LABEL}</a><script>
      const button=document.querySelector('a[data-e2e="gachaExecBtn"]');
      button.addEventListener('click',async event=>{{event.preventDefault();
        const first=await fetch('/api/gacha',{{method:'POST'}});
        if(first.status===429) await fetch('/api/gacha',{{method:'POST'}});
      }});
      Promise.all([fetch('/api/auth/session'),fetch('/api/gacha')]);
    </script></body></html>'''

    async def serve(route) -> None:
        request = route.request
        parsed = urlsplit(request.url)
        path = parsed.path
        requests.append((request.method, path, request.post_data))
        if request.method == "GET" and request.url == f"{BASE}/":
            await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=home)
        elif request.method == "GET" and request.url == f"{BASE}/gacha":
            unknown_dialog = '<dialog open>unknown popup</dialog>' if state["gacha_dialog"] else ""
            current_gacha = gacha.replace("__GACHA_OPACITY__", str(state["gacha_opacity"]))
            current_gacha = current_gacha.replace("<body>", f"<body>{unknown_dialog}")
            await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=current_gacha)
        elif request.method == "GET" and request.url in {
            f"{BASE}/episodes/{episode_id}" for episode_id in episode_ids
        }:
            episode_id = parsed.path.rsplit("/", 1)[-1]
            state["episode_documents"].append(request.url)
            sibling_markup = {
                "bulk": '<button type="button" data-e2e="epBulkRentTrig">bulk control</button>',
                "unknown": '<button type="button" data-e2e="unknownSibling">other control</button>',
            }.get(state.get("ifread_sibling"), "")
            cost_attribute = 'data-cost="1"' if state.get("ifread_cost_attribute") else ""
            series_urls = json.dumps([
                f"/api/series/access?seriesHash={work_hash}&episodeFrom={first}&episodeTo={last}"
                for first, last in state.get("series_windows", ((1, 10),))
            ])
            wf_read = '''<button type="button" class="ep-charge-act-btn mode-waitfree"
              data-e2e="wfRead">待つと無料で読む</button>''' if state["work_ready"] else ""
            document = f'''<!doctype html><html><head><link rel="canonical" href="{request.url}">
              <style>body{{margin:0}}.ep-main-content{{width:800px;height:100px}}
              .ep-charge-act{{width:800px;height:60px}}</style></head>
              <body><header id="xHeader" data-series-hash="{work_hash}">
                <a class="ep-h-main-h-series" href="{BASE}/series/{work_hash}">series</a></header>
              <div class="ep-main-content mode-charge"><div class="ep-charge"><div class="ep-charge-act">
                <button type="button" class="ep-charge-act-btn" data-e2e="ifRead"
                  {cost_attribute} style="width:400px;height:50px;opacity:{state['ifread_opacity']}">すぐ無料で読む1枚</button>{sibling_markup}{wf_read}
              </div></div></div><script>
                Promise.all([fetch('/api/auth/session'),fetch('/api/userPoint'),
                  fetch('/api/episodes/{episode_id}'),
                  ...{series_urls}.map(url=>fetch(url))]);
              </script></body></html>'''
            await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=document)
        elif request.method == "GET" and path == "/api/auth/session":
            await route.fulfill(
                status=200,
                content_type="application/json",
                body='{"user":123}',
            )
        elif request.method == "GET" and path == "/api/userPoint":
            stock = (
                state["stock"]
                if state["stock_payload_valid"]
                else "unknown"
            )
            await route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"bonusValue": stock, "paidCoin": state["coins"]}),
            )
        elif request.method == "GET" and path == "/api/gacha":
            state["gacha_gets"] = int(state["gacha_gets"]) + 1
            payload = {
                "gacha": {
                    "canRollGacha": state["gacha_enabled"],
                    "gachaTimes": state["gacha_times"],
                }
            }
            await route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))
        elif request.method == "POST" and path == "/api/gacha":
            state["gacha_posts"] = int(state["gacha_posts"]) + 1
            if int(state["gacha_posts"]) == 1:
                if state.get("gacha_429"):
                    await route.fulfill(status=429, headers={"retry-after": "0"}, body="retry")
                else:
                    state["stock"] = 1
                    await route.fulfill(
                        status=200,
                        content_type="application/json",
                        body='{"ok":true}',
                    )
            else:
                await route.fulfill(status=200, content_type="application/json", body='{"ok":true}')
        elif request.method == "GET" and path.startswith("/api/episodes/"):
            episode_id = path.rsplit("/", 1)[-1]
            await route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(_native_episode(episode_id, work_hash, state)),
            )
        elif request.method == "GET" and path == "/api/series/access":
            episode_id = state["episode_documents"][-1].rsplit("/", 1)[-1]
            query = dict(parse_qsl(parsed.query, keep_blank_values=True))
            state["series_queries"].append(
                (query.get("episodeFrom"), query.get("episodeTo"))
            )
            number = state.get("series_episode_number")
            if state.get("omit_target_from_natural_series") and (
                query.get("episodeFrom"), query.get("episodeTo")
            ) != (str(number), str(number)):
                payload = {
                    "seriesAccess": {
                        "seriesHash": work_hash,
                        "episodeAccesses": [],
                    }
                }
            elif number is not None:
                payload = {
                    "seriesAccess": {
                        "seriesHash": work_hash,
                        "seriesId": work_hash,
                        "episodeAccesses": [{
                            "episodeId": episode_id,
                            "hasAccess": False,
                            "accessType": "waitAndFree",
                        }],
                    }
                }
            else:
                payload = {
                    "items": [{
                        "episodeId": episode_id,
                        "hasAccess": False,
                        "accessType": "waitAndFree",
                    }]
                }
            await route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(payload),
            )
        else:
            await route.abort()

    await context.route(f"{BASE}/**", serve)

    async def fallback_document(route):
        await route.fallback()

    patch = MonkeyPatch()
    patch.setattr(
        premium_access,
        "_fetch_resolver_document_response_without_redirect",
        fallback_document,
    )
    return page, state, requests, patch


async def _resolve(page, candidates):
    adapter = ChampioncrossAdapter()
    resolution = await adapter.resolve_access_resource_candidates(
        page, candidates, "premium_ticket", timeout_ms=3_000
    )
    return adapter, resolution


async def test_premium_resolver_uses_fresh_post_gacha_stock_count() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, requests, patch = await _resolver_page(context)
        state["stock"] = 9000
        try:
            _adapter, resolution = await _resolve(page, _candidates())
            assert state["gacha_posts"] == 1
            assert state["stock"] == 1
            assert state["coins"] == 25
            assert resolution.selected_source_ids == (1,)
            assert resolution.skipped_source_reasons == (
                (2, "premium_ticket_stock_limit"),
                (3, "premium_ticket_stock_limit"),
            )
            assert state["episode_documents"] == [f"{BASE}/episodes/{EPISODE_IDS[0]}"]
            assert sum(method == "POST" and path == "/api/gacha" for method, path, _ in requests) == 1
        finally:
            patch.undo()
            await context.close()
            await browser.close()


async def test_premium_gacha_is_latched_across_pages_and_adapter_instances() -> None:
    second_work = "f67370b40ec1a"
    second_episode = "9be2fa7797f32"
    candidates_two = _candidates(second_work, (second_episode,))
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        first, state, requests, patch = await _resolver_page(context)
        second = None
        second_patch = None
        try:
            _first_adapter, first_result = await _resolve(first, _candidates())
            assert first_result.selected_source_ids == (1,)
            state["stock"] = 1
            second, _second_state, _second_requests, second_patch = await _resolver_page(
                context,
                state=state,
                requests=requests,
                work_hash=second_work,
                episode_ids=(second_episode,),
            )
            _second_adapter, second_result = await _resolve(second, candidates_two)
            assert second_result.selected_source_ids == (1,)
            assert state["gacha_posts"] == 1
            assert state["gacha_gets"] >= 2
            assert len(state["episode_documents"]) == 2
        finally:
            if second_patch is not None:
                second_patch.undo()
            patch.undo()
            await context.close()
            await browser.close()


async def test_premium_zero_stock_without_eligible_gacha_stops_before_episode() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, _requests, patch = await _resolver_page(context)
        state["gacha_enabled"] = False
        try:
            _adapter, resolution = await _resolve(page, _candidates())
            assert resolution.selected_source_ids == ()
            assert resolution.stop_resource_pass is True
            assert resolution.skipped_source_reasons == tuple(
                (candidate.source_id, "premium_ticket_exhausted") for candidate in _candidates()
            )
            assert state["gacha_posts"] == 0
            assert state["episode_documents"] == []
        finally:
            patch.undo()
            await context.close()
            await browser.close()


async def test_premium_client_429_retry_is_aborted_before_second_dispatch() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, requests, patch = await _resolver_page(context)
        state["gacha_429"] = True
        failed: list[str] = []
        page.on("requestfailed", lambda request: failed.append(urlsplit(request.url).path))
        try:
            with pytest.raises(AccessConsumptionUnconfirmedError, match="retry was blocked"):
                await _resolve(page, _candidates())
            assert state["gacha_posts"] == 1
            assert sum(method == "POST" and path == "/api/gacha" for method, path, _ in requests) == 1
            assert "/api/gacha" in failed
            assert state["episode_documents"] == []
        finally:
            patch.undo()
            await context.close()
            await browser.close()


async def test_premium_gacha_late_first_post_is_blocked_after_dispatch_timeout(
    caplog: LogCaptureFixture,
) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, requests, patch = await _resolver_page(context)
        guards: list[premium_access.ChampioncrossPremiumResolverGuard] = []
        guard_patch = MonkeyPatch()
        guard_type = premium_access.ChampioncrossPremiumResolverGuard
        original_init = guard_type.__init__

        def capture_guard(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            guards.append(self)

        guard_patch.setattr(guard_type, "__init__", capture_guard)
        await context.add_init_script(r'''(() => {
          const send=window.fetch.bind(window);
          window.__sendLateGacha=()=>send('/api/gacha',{method:'POST'});
          window.fetch=(input,init={})=>{
            const raw=typeof input==='string'?input:input.url;
            if(new URL(raw,location.href).pathname==='/api/gacha' && init.method==='POST'){
              localStorage.setItem('__queuedGacha','true');
              return new Promise(()=>{});
            }
            return send(input,init);
          };
        })();''')
        failed: list[str] = []
        page.on("requestfailed", lambda request: failed.append(urlsplit(request.url).path))
        second_patch = None
        try:
            _adapter, first_resolution = await _resolve(page, _candidates())
            assert first_resolution.stop_resource_pass is True
            assert first_resolution.selected_source_ids == ()
            assert await page.evaluate("localStorage.getItem('__queuedGacha')==='true'")
            run_state = premium_access._GACHA_RUNS.get(context)
            assert run_state is not None and run_state.considered and run_state.possible_dispatch
            assert len(guards) == 1
            assert guards[0].gacha_armed is False
            assert guards[0].gacha_dispatched is False
            assert guards[0].gacha_permit_revoked is True
            assert caplog.records[-1].args == ("optional_preparation_failed",)

            result = await page.evaluate(r'''async()=>{
              try { await window.__sendLateGacha(); return 'unexpected-response'; }
              catch (_) { return 'aborted'; }
            }''')
            assert result == "aborted"
            assert state["gacha_posts"] == 0
            assert state["episode_documents"] == []
            assert "/api/gacha" in failed

            second, _second_state, _second_requests, second_patch = await _resolver_page(
                context,
                state=state,
                requests=requests,
                work_hash="f67370b40ec1a",
                episode_ids=("9be2fa7797f32",),
            )
            second_resolution = await _resolve(second, _candidates("f67370b40ec1a", ("9be2fa7797f32",)))
            assert second_resolution[1].stop_resource_pass is True
            assert second_resolution[1].selected_source_ids == ()
            assert len(guards) == 2
            assert guards[1].gacha_armed is False and guards[1].gacha_dispatched is False
            assert run_state.possible_dispatch is True
            assert state["gacha_posts"] == 0
            assert state["episode_documents"] == []
        finally:
            if second_patch is not None:
                second_patch.undo()
            guard_patch.undo()
            patch.undo()
            await context.close()
            await browser.close()


async def test_premium_invalid_stock_stops_before_gacha_or_episode() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, _requests, patch = await _resolver_page(context)
        state["stock_payload_valid"] = False
        try:
            with pytest.raises(UnknownPageStateError):
                await _resolve(page, _candidates())
            assert state["gacha_posts"] == 0
            assert state["episode_documents"] == []
        finally:
            patch.undo()
            await context.close()
            await browser.close()


async def test_premium_work_ready_missing_recovery_requires_exact_same_document_wfread() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, _requests, patch = await _resolver_page(context)
        state.update(stock=1, gacha_enabled=False, recovery_present=False, work_ready=True)
        try:
            _adapter, resolution = await _resolve(page, _candidates())
            assert resolution.selected_source_ids == ()
            assert resolution.skipped_source_reasons == tuple(
                (candidate.source_id, "work_ticket_priority") for candidate in _candidates()
            )
            assert state["gacha_posts"] == 0
            assert state["episode_documents"] == [f"{BASE}/episodes/{EPISODE_IDS[0]}"]
        finally:
            patch.undo()
            await context.close()
            await browser.close()


async def test_premium_missing_recovery_without_wfread_is_unknown() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, _requests, patch = await _resolver_page(context)
        state.update(stock=1, gacha_enabled=False, recovery_present=False, work_ready=False)
        try:
            with pytest.raises(UnknownPageStateError, match="exact wfRead proof"):
                await _resolve(page, _candidates())
            assert state["episode_documents"] == [f"{BASE}/episodes/{EPISODE_IDS[0]}"]
        finally:
            patch.undo()
            await context.close()
            await browser.close()


async def test_premium_ifread_with_zero_opacity_is_unknown() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, _requests, patch = await _resolver_page(context)
        state.update(stock=1, gacha_enabled=False, ifread_opacity=0)
        try:
            with pytest.raises(UnknownPageStateError, match="same-document ifRead"):
                await _resolve(page, _candidates())
            assert state["episode_documents"] == [f"{BASE}/episodes/{EPISODE_IDS[0]}"]
        finally:
            patch.undo()
            await context.close()
            await browser.close()


@pytest.mark.parametrize("bad_ui", ["opacity", "unknown_dialog"])
async def test_premium_optional_gacha_ui_failure_recovers_read_only_with_sanitized_log(
    caplog: LogCaptureFixture, bad_ui: str
) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, _requests, patch = await _resolver_page(context)
        state["stock"] = 1
        if bad_ui == "opacity":
            state["gacha_opacity"] = 0
        else:
            state["gacha_dialog"] = True
        try:
            _adapter, resolution = await _resolve(page, _candidates())
            assert resolution.selected_source_ids == (1,)
            assert state["gacha_posts"] == 0
            assert state["episode_documents"] == [f"{BASE}/episodes/{EPISODE_IDS[0]}"]
            warning = next(
                record for record in caplog.records
                if "optional free gacha preparation failed" in record.getMessage()
            )
            assert warning.args == ("optional_preparation_failed",)
            assert "123" not in warning.getMessage()
            assert "9000" not in warning.getMessage()
        finally:
            patch.undo()
            await context.close()
            await browser.close()


@pytest.mark.parametrize(
    ("gacha_auth_payload", "reason"),
    [
        ({"user": 456}, "authentication_account_changed"),
        ({"user": None}, "authentication_state_unknown"),
        ({"user": "malformed"}, "authentication_state_unknown"),
    ],
)
async def test_premium_gacha_auth_contradiction_stops_without_recovery_or_entry(
    gacha_auth_payload: dict[str, object], reason: str
) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, _requests, patch = await _resolver_page(context)
        navigations: list[str] = []
        page.on(
            "framenavigated",
            lambda frame: navigations.append(urlsplit(frame.url).path)
            if frame == page.main_frame
            else None,
        )

        async def gacha_auth_override(route) -> None:
            if urlsplit(route.request.frame.url).path == "/gacha":
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(gacha_auth_payload),
                )
            else:
                await route.fallback()

        await context.route(f"{BASE}/api/auth/session", gacha_auth_override)
        try:
            with pytest.raises(AccessStopError) as raised:
                await _resolve(page, _candidates())
            assert raised.value.reason == reason
            assert navigations == ["/", "/gacha"]
            assert page.url == f"{BASE}/gacha"
            assert state["gacha_posts"] == 0
            assert state["episode_documents"] == []
        finally:
            patch.undo()
            await context.close()
            await browser.close()


@pytest.mark.parametrize(
    ("target_auth_payload", "reason"),
    [
        ({"user": 456}, "authentication_account_changed"),
        ({"user": 0}, "authentication_state_unknown"),
        ({"user": "malformed"}, "authentication_state_unknown"),
        ({"user": None}, "authentication_state_unknown"),
    ],
)
async def test_premium_target_auth_contradiction_stops_before_selection(
    target_auth_payload: dict[str, object], reason: str
) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, _requests, patch = await _resolver_page(context)
        state.update(stock=3, gacha_enabled=False)
        navigations: list[str] = []
        page.on(
            "framenavigated",
            lambda frame: navigations.append(urlsplit(frame.url).path)
            if frame == page.main_frame
            else None,
        )

        async def target_auth_override(route) -> None:
            if urlsplit(route.request.frame.url).path.startswith("/episodes/"):
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(target_auth_payload),
                )
            else:
                await route.fallback()

        await context.route(f"{BASE}/api/auth/session", target_auth_override)
        try:
            with pytest.raises(AccessStopError) as raised:
                await _resolve(page, _candidates())
            assert raised.value.reason == reason
            assert navigations == ["/", "/gacha", f"/episodes/{EPISODE_IDS[0]}"]
            assert state["gacha_posts"] == 0
            assert state["episode_documents"] == [f"{BASE}/episodes/{EPISODE_IDS[0]}"]
        finally:
            patch.undo()
            await context.close()
            await browser.close()


async def test_premium_target_stock_change_stops_before_selection() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, _requests, patch = await _resolver_page(context)
        state.update(stock=3, gacha_enabled=False)

        async def target_stock_override(route) -> None:
            if urlsplit(route.request.frame.url).path.startswith("/episodes/"):
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"bonusValue": 2, "paidCoin": 25}),
                )
            else:
                await route.fallback()

        await context.route(f"{BASE}/api/userPoint", target_stock_override)
        try:
            with pytest.raises(UnknownPageStateError, match="stock changed between resolution"):
                await _resolve(page, _candidates())
            assert state["gacha_posts"] == 0
            assert state["episode_documents"] == [f"{BASE}/episodes/{EPISODE_IDS[0]}"]
        finally:
            patch.undo()
            await context.close()
            await browser.close()


async def test_premium_resolver_allows_only_observed_bulk_sibling() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, requests, patch = await _resolver_page(context)
        state.update(stock=4, gacha_enabled=False, ifread_sibling="bulk")
        try:
            _adapter, resolution = await _resolve(page, _candidates())
            assert resolution.selected_source_ids == (1, 2, 3)
            assert state["episode_documents"] == [f"{BASE}/episodes/{EPISODE_IDS[0]}"]
            assert state["gacha_posts"] == 0
            assert not any(method == "POST" for method, _path, _body in requests)
        finally:
            patch.undo()
            await context.close()
            await browser.close()


@pytest.mark.parametrize("unsafe_control", ["unknown_sibling", "bulk_payload"])
async def test_premium_resolver_rejects_unknown_sibling_or_ifread_price_attribute(
    unsafe_control: str,
) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page, state, requests, patch = await _resolver_page(context)
        state.update(stock=4, gacha_enabled=False)
        if unsafe_control == "unknown_sibling":
            state["ifread_sibling"] = "unknown"
        else:
            state["ifread_cost_attribute"] = True
        try:
            with pytest.raises(UnknownPageStateError, match="exact same-document ifRead"):
                await _resolve(page, _candidates())
            assert state["gacha_posts"] == 0
            assert not any(method == "POST" for method, _path, _body in requests)
        finally:
            patch.undo()
            await context.close()
            await browser.close()
