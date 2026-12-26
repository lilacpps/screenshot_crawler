from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
from playwright.async_api import async_playwright
from pytest import MonkeyPatch

from screenshot_crawler.core.errors import (
    AccessConsumptionUnconfirmedError,
    AccessResourceUnavailableError,
    UnknownPageStateError,
)
from screenshot_crawler.core.models import RunConfig
from screenshot_crawler.core.runner import CrawlerRunner
from screenshot_crawler.site_adapters.championcross.adapter import ChampioncrossAdapter
from screenshot_crawler.site_adapters.championcross.premium_access import ChampioncrossPremiumEntry

pytestmark = pytest.mark.asyncio(loop_scope="module")

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "championcross_viewer_fixture",
    ROOT / "tests/integration/test_championcross_viewer_browser.py",
)
fixture = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(fixture)

BASE = "https://championcross.jp"
TICKET_BODY = (
    '{"articleIds":["9be2fa7797f29"],"amount":0,"ticketCount":1}'
)


def _episode(
    *,
    granted: bool,
    remaining: int = 1_296_000,
    series_episode_number: int | None = None,
    recovery_time: object = 3_600,
    omit_recovery: bool = False,
) -> dict[str, object]:
    access: dict[str, object] = {
        "episodeId": fixture.EPISODE_ID,
        "hasAccess": granted,
        "accessType": "purchased" if granted else "waitAndFree",
        "isDisableBonus": False,
    }
    if granted:
        access["timeRemainingInSeconds"] = remaining
    series: dict[str, object] = {"id": fixture.WORK_ID}
    if not omit_recovery:
        series["waitAndFreeRecoveryTime"] = recovery_time
    episode = {
        "id": fixture.EPISODE_ID,
        "series": series,
        "access": access,
    }
    if series_episode_number is not None:
        episode["seriesEpisodeNumber"] = series_episode_number
    return {"episode": episode}


async def _run_premium(
    tmp_path: Path,
    *,
    entry_only: bool = False,
    transition_viewer: bool = True,
    cancel_at: str | None = None,
    expected_error: type[Exception] | None = None,
    initial_stock: int = 10,
    modal_price: str = "1\u679a",
    modal_term: str = "15\u65e5\u9593",
    confirm_shape: str = "observed",
    checkout_payload: dict[str, object] | None = None,
    checkout_content_type: str | None = None,
    checkout_status: int = 200,
    unexpected_reload_after_checkout: bool = False,
    viewer_like: bool = False,
    preconfirm_drift: str | None = None,
    dialog_drift_after_recheck: str | None = None,
    native_conflict_after_debit: bool = False,
    series_episode_number: int | None = 7,
    series_windows: tuple[tuple[int, int], ...] = ((1, 10),),
    omit_target_from_natural_series: bool = False,
    initial_series_conflict: bool = False,
    postcheckout_refresh_failure: str | None = None,
    viewer_lead_in: str | None = None,
) -> dict[str, object]:
    state: dict[str, object] = {
        "dispatches": [],
        "checkout_content_types": [],
        "stock": initial_stock,
        "coins": 25,
        "user": 123,
        "granted": False,
        "documents": [],
        "reload_count": 0,
        "postcheckout_native_reads": [],
        "modal_document_token": None,
        "postcheckout_document_token": None,
        "document_token_after": None,
        "series_queries": [],
        "modal_open": False,
        "same_episode_like_attempts": 0,
        "same_episode_like_failures": 0,
        "same_episode_like_reached_fixture": 0,
    }
    held = asyncio.Event()
    release = asyncio.Event()
    checkout_payload = checkout_payload or {
        "articleIds": [fixture.EPISODE_ID],
        "amount": 0,
        "ticketCount": 1,
    }
    checkout_headers = (
        f"headers:{{'content-type':{json.dumps(checkout_content_type)}}},"
        if checkout_content_type is not None
        else ""
    )
    series_urls = [
        f"/api/series/access?seriesHash={fixture.WORK_ID}&episodeFrom={first}&episodeTo={last}"
        for first, last in series_windows
    ]
    initial_series_urls = list(series_urls)
    if initial_series_conflict:
        initial_series_urls.append(
            f"/api/series/access?seriesHash={fixture.WORK_ID}&episodeFrom=1&episodeTo=30"
        )
    confirm_button = (
        '<button type="button" class="dialog-btn mode-buy" data-e2e="rentConf">'
        '\u30ec\u30f3\u30bf\u30eb\u3059\u308b</button>'
    )
    observed_confirm = (
        '<div class="dialog-content-wrap"><div class="dialog-content">'
        '<div class="dialog-btns">' + confirm_button + "</div></div></div>"
    )
    if confirm_shape == "observed":
        confirm_markup = observed_confirm
    elif confirm_shape == "direct-child":
        confirm_markup = confirm_button
    elif confirm_shape == "unexpected-wrapper":
        confirm_markup = (
            '<div class="dialog-content-wrap"><div class="other-content">'
            '<div class="dialog-btns">' + confirm_button + "</div></div></div>"
        )
    elif confirm_shape == "duplicate-owned":
        confirm_markup = (
            observed_confirm
            + '<div class="dialog-extra"><button type="button" '
            'class="dialog-btn mode-buy" data-e2e="rentConf">duplicate</button></div>'
        )
    else:
        raise ValueError(f"unsupported confirm fixture shape: {confirm_shape}")
    viewer_options = {"initial_value": 5}
    if viewer_lead_in is not None:
        viewer_options = {
            "initial_value": 9,
            "page_roles": ["top-pr", "top-empty", "body", "body", "body", "ci", "pr", "good", "last"],
        }
    body = fixture._fixture_html(**viewer_options).replace(
        '<div class="ep-main-content mode-viewer"></div>',
        '''<div class="ep-main-content mode-charge"><div class="ep-charge"><div class="ep-charge-act">
          <button type="button" class="ep-charge-act-btn" data-e2e="ifRead">\u3059\u3050\u7121\u6599\u3067\u8aad\u3080\u0031\u679a</button>
        </div><dialog class="dialog" data-e2e="pop">
          <div class="dialog-h-price"><span>__MODAL_PRICE__</span></div>
          <div class="dialog-term-term">__MODAL_TERM__</div>
          __CONFIRM_MARKUP__
        </dialog></div></div>''',
    ).replace("__MODAL_PRICE__", modal_price).replace("__MODAL_TERM__", modal_term).replace(
        "__CONFIRM_MARKUP__", confirm_markup
    )
    body = body.replace(
        "</style>",
        ".ep-main-content.mode-charge{width:800px;height:60px;position:relative;z-index:10}"
        ".ep-charge-act{width:800px;height:60px}</style>",
    )
    body = body.replace(
        "</body>",
        '''<script>
          window.__premiumFixtureDocumentToken=Math.random().toString(36).slice(2);
          const premiumButton=document.querySelector('button[data-e2e="ifRead"]');
          const modal=document.querySelector('dialog[data-e2e="pop"]');
          const confirm=document.querySelector('button[data-e2e="rentConf"]');
          premiumButton.addEventListener('click',async()=>{
            modal.showModal();await fetch('/__synthetic/modal-open?token='+window.__premiumFixtureDocumentToken);
          });
          confirm.addEventListener('click',async()=>{
            const response=await fetch('/api/checkout/rental',{method:'POST',
              __CHECKOUT_HEADERS__
              body:JSON.stringify(__CHECKOUT_PAYLOAD__)});
            if(!response.ok)return;
            await response.json();
            if(__UNEXPECTED_RELOAD_AFTER_CHECKOUT__){location.reload();return;}
            // Model the served success callback: same-document episode read and
            // a non-covering partial series window only. The adapter must obtain
            // its own one-shot auth/stock/episode/pinned-series proof.
            await Promise.all([fetch('/api/episodes/9be2fa7797f29'),
              fetch(__PARTIAL_SERIES_URL__)]);
            if(__TRANSITION_VIEWER__){
              modal.close();document.querySelector('.ep-main-content').className='ep-main-content mode-viewer';
              document.querySelector('.ep-charge')?.remove();
            }
            if(__VIEWER_LIKE__) await fetch('/api/episodes/9be2fa7797f29/like?source=viewer');
            await fetch('/__synthetic/postcheckout-document?token='+window.__premiumFixtureDocumentToken);
          });
          Promise.all([fetch('/api/auth/session'),fetch('/api/userPoint'),
            fetch('/api/episodes/9be2fa7797f29'),
            ...__INITIAL_SERIES_URLS__.map(url=>fetch(url))]);
        </script></body>''',
    ).replace("__CHECKOUT_HEADERS__", checkout_headers).replace(
        "__TRANSITION_VIEWER__", str(transition_viewer).lower()
    ).replace(
        "__VIEWER_LIKE__", str(viewer_like).lower()
    ).replace(
        "__SERIES_URLS__", json.dumps(series_urls, ensure_ascii=True)
    ).replace(
        "__INITIAL_SERIES_URLS__", json.dumps(initial_series_urls, ensure_ascii=True)
    ).replace(
        "__PARTIAL_SERIES_URL__",
        json.dumps(f"/api/series/access?seriesHash={fixture.WORK_ID}&episodeFrom=1&episodeTo=5"),
    ).replace(
        "__UNEXPECTED_RELOAD_AFTER_CHECKOUT__", str(unexpected_reload_after_checkout).lower()
    ).replace(
        "__CHECKOUT_PAYLOAD__",
        json.dumps(checkout_payload, ensure_ascii=True, separators=(",", ":")),
    )

    if viewer_lead_in == "missing-root-flag":
        body = body.replace(" mode-has-top-emptypage", "")
    if viewer_lead_in == "stalled-seek":
        body = body.replace("const update = () => {", "const update = () => { seek.value = seek.max;")
    body = body.replace(
        "</body>",
        "<script>window.__entrySeekValues=[];document.querySelector('.-cv-input-seek')"
        ".addEventListener('change',e=>window.__entrySeekValues.push(e.target.value));</script></body>",
    )

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page = await context.new_page()
        page.on(
            "request",
            lambda request: state.__setitem__(
                "same_episode_like_attempts",
                state["same_episode_like_attempts"] + 1,
            )
            if urlsplit(request.url).path
            == f"/api/episodes/{fixture.EPISODE_ID}/like"
            else None,
        )
        page.on(
            "requestfailed",
            lambda request: state.__setitem__(
                "same_episode_like_failures",
                state["same_episode_like_failures"] + 1,
            )
            if urlsplit(request.url).path
            == f"/api/episodes/{fixture.EPISODE_ID}/like"
            else None,
        )
        patch = MonkeyPatch()
        if dialog_drift_after_recheck is not None:
            original_recheck = ChampioncrossPremiumEntry._recheck_before_confirmation

            async def recheck_then_drift(self, target_page, **kwargs):
                await original_recheck(self, target_page, **kwargs)
                selector, value = (
                    (".dialog-h-price", "2\u679a")
                    if dialog_drift_after_recheck == "price"
                    else (".dialog-term-term", "14\u65e5\u9593")
                )
                await target_page.locator(selector).evaluate(
                    "(node, text) => { node.textContent = text; }", value
                )

            patch.setattr(
                ChampioncrossPremiumEntry,
                "_recheck_before_confirmation",
                recheck_then_drift,
            )
        if not transition_viewer:
            from screenshot_crawler.site_adapters.championcross import adapter as adapter_module

            patch.setattr(adapter_module, "VIEWER_TIMEOUT_MS", 1_000)

        async def serve(route) -> None:
            request = route.request
            path = urlsplit(request.url).path
            if request.method == "GET" and request.url == fixture.EPISODE_URL:
                state["documents"].append(request.url)
                if len(state["documents"]) > 1:
                    state["reload_count"] += 1
                await route.fulfill(
                    status=200,
                    content_type="text/html; charset=utf-8",
                    body=body,
                )
            elif request.method == "GET" and path == "/api/auth/session":
                if state["granted"]:
                    state["postcheckout_native_reads"].append("auth")
                    if postcheckout_refresh_failure == "auth":
                        await route.abort()
                        return
                if cancel_at == "modal" and state["modal_open"]:
                    held.set()
                    await release.wait()
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({
                        "user": 124
                        if state["modal_open"] and preconfirm_drift == "account"
                        else state["user"]
                    }),
                )
            elif request.method == "GET" and path == "/api/userPoint":
                if state["granted"]:
                    state["postcheckout_native_reads"].append("stock")
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({
                        "bonusValue": state["stock"]
                        + (1 if state["modal_open"] and preconfirm_drift == "stock" else 0),
                        "paidCoin": state["coins"]
                        + (1 if state["modal_open"] and preconfirm_drift == "coins" else 0),
                    }),
                )
            elif request.method == "GET" and path == f"/api/episodes/{fixture.EPISODE_ID}/like":
                state["same_episode_like_reached_fixture"] += 1
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body='{"liked":false}',
                )
            elif request.method == "GET" and path == f"/api/episodes/{fixture.EPISODE_ID}":
                if state["granted"]:
                    state["postcheckout_native_reads"].append("episode")
                if cancel_at == "reconciliation" and state["granted"]:
                    held.set()
                    await release.wait()
                recovery_time: object = 3_600
                omit_recovery = False
                if state["modal_open"] and not state["granted"]:
                    if preconfirm_drift == "recovery-decrease":
                        recovery_time = 3_597
                    elif preconfirm_drift == "recovery-zero":
                        recovery_time = 0
                    elif preconfirm_drift == "recovery-missing":
                        omit_recovery = True
                    elif preconfirm_drift == "recovery-null":
                        recovery_time = None
                    elif preconfirm_drift == "recovery-bool":
                        recovery_time = True
                    elif preconfirm_drift == "recovery-increase":
                        recovery_time = 3_601
                    elif preconfirm_drift == "recovery-malformed":
                        recovery_time = "3600"
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(
                        {"episode": {"id": "wrong-target"}}
                        if state["granted"] and native_conflict_after_debit
                        else _episode(
                            granted=bool(state["granted"]),
                            series_episode_number=series_episode_number,
                            recovery_time=recovery_time,
                            omit_recovery=omit_recovery,
                        )
                    ),
                )
            elif request.method == "GET" and path == "/api/series/access":
                if state["granted"]:
                    state["postcheckout_native_reads"].append("series")
                query = dict(parse_qsl(urlsplit(request.url).query, keep_blank_values=True))
                state["series_queries"].append(
                    (query.get("episodeFrom"), query.get("episodeTo"), state["granted"])
                )
                if (
                    state["granted"]
                    and (query.get("episodeFrom"), query.get("episodeTo")) == ("1", "5")
                ):
                    await route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({
                            "seriesAccess": {
                                "seriesHash": fixture.WORK_ID,
                                "episodeAccesses": [],
                            }
                        }),
                    )
                    return
                is_point = (
                    series_episode_number is not None
                    and query.get("episodeFrom") == str(series_episode_number)
                    and query.get("episodeTo") == str(series_episode_number)
                )
                if omit_target_from_natural_series and not is_point:
                    await route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({
                            "seriesAccess": {
                                "seriesHash": fixture.WORK_ID,
                                "episodeAccesses": [],
                            }
                        }),
                    )
                    return
                conflicting_access = (
                    initial_series_conflict
                    and not state["granted"]
                    and query.get("episodeFrom") == "1"
                    and query.get("episodeTo") == "30"
                )
                current_access = bool(state["granted"]) or conflicting_access
                current_type = "purchased" if current_access else "waitAndFree"
                current_row: dict[str, object] = {
                    "episodeId": fixture.EPISODE_ID,
                    "hasAccess": current_access,
                    "accessType": current_type,
                }
                if current_access:
                    current_row["timeRemainingInSeconds"] = 1_296_000
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({
                        "seriesAccess": {
                            "seriesHash": fixture.WORK_ID,
                            "seriesId": fixture.WORK_ID,
                            "episodeAccesses": [current_row],
                        }
                    }),
                )
            elif request.method == "POST" and path == "/api/checkout/rental":
                state["dispatches"].append(request.post_data)
                state["checkout_content_types"].append(
                    request.headers.get("content-type")
                )
                if checkout_status == 200:
                    state["granted"] = True
                    state["stock"] = initial_stock - 1
                await route.fulfill(
                    status=checkout_status,
                    content_type="application/json",
                    body='{"ok":true}' if checkout_status == 200 else '{"error":"rejected"}',
                )
            elif request.method == "GET" and path == "/__synthetic/modal-open":
                state["modal_open"] = True
                state["modal_document_token"] = dict(
                    parse_qsl(urlsplit(request.url).query, keep_blank_values=True)
                ).get("token")
                await route.fulfill(status=200, body="ok")
            elif request.method == "GET" and path == "/__synthetic/postcheckout-document":
                state["postcheckout_document_token"] = dict(
                    parse_qsl(urlsplit(request.url).query, keep_blank_values=True)
                ).get("token")
                await route.fulfill(status=200, body="ok")
            else:
                await route.abort()

        await context.route(f"{BASE}/**", serve)

        async def document(route) -> None:
            await route.fallback()

        patch.setattr(fixture.championcross_adapter, "_fetch_main_document_response_without_redirect", document)
        adapter = ChampioncrossAdapter()
        await adapter.configure_target_identity(
            f"{fixture.WORK_ID}:{fixture.EPISODE_ID}", "championcross-premium-fixture"
        )
        attempts = []
        grants = []
        adapter.set_access_attempt_observer(attempts.append)
        adapter.set_confirmed_access_grant_observer(grants.append)
        config = RunConfig(
            site="championcross",
            source_url=fixture.EPISODE_URL,
            output_dir=tmp_path / ("grant-only" if entry_only else "normal"),
            diagnostics_dir=tmp_path / ("grant-only-diag" if entry_only else "normal-diag"),
            access_strategy="quota",
            quota_resource="premium_ticket",
            entry_only=entry_only,
            max_pages=3,
            page_turn_delay_ms=0,
            page_change_timeout_ms=3_000,
            navigation_timeout_ms=3_000,
        )
        runner_task = asyncio.create_task(CrawlerRunner(config).run(page, adapter))
        try:
            if cancel_at is None:
                try:
                    result: object | None = await asyncio.wait_for(runner_task, timeout=30)
                    if expected_error is not None:
                        raise AssertionError(f"expected {expected_error.__name__}, runner succeeded")
                except Exception as exc:
                    if expected_error is None or not isinstance(exc, expected_error):
                        raise
                    state["error_type"] = type(exc).__name__
                    result = None
            else:
                await asyncio.wait_for(held.wait(), timeout=10)
                runner_task.cancel()
                release.set()
                with pytest.raises(asyncio.CancelledError):
                    await asyncio.wait_for(runner_task, timeout=15)
                result = None
            state["result"] = result
            state["guard"] = adapter._guard
            state["consumed"] = adapter.get_access_consumption().consumed
            state["stop_resource_pass"] = adapter.get_access_consumption().stop_resource_pass
            state["attempts"] = [attempt.status for attempt in attempts]
            state["grants"] = grants
            state["dialog_open_count"] = await page.locator("dialog[open]").count()
            state["controls"] = {
                "ifRead": await page.locator('button[data-e2e="ifRead"]').count(),
                "rentConf": await page.locator('button[data-e2e="rentConf"]').count(),
            }
            state["document_token_after"] = await page.evaluate(
                "() => window.__premiumFixtureDocumentToken"
            )
            state["capture_files"] = list(config.output_dir.glob("*.png"))
            state["manifest_exists"] = (config.output_dir / "manifest.json").exists()
            state["seek_values"] = await page.evaluate("() => window.__entrySeekValues")
            return state
        finally:
            release.set()
            patch.undo()
            await context.close()
            await browser.close()


@pytest.mark.parametrize(
    ("entry_only", "checkout_content_type"),
    [(False, None), (True, None), (False, "application/json")],
    ids=["normal-default-fetch", "grant-only-default-fetch", "json-header-regression"],
)
@pytest.mark.parametrize("viewer_lead_in", [None, "top-empty"], ids=["body-visible", "top-pr-blank"])
async def test_premium_ticket_runner_entry_persists_and_finishes(
    tmp_path: Path, entry_only: bool, checkout_content_type: str | None, viewer_lead_in: str | None,
) -> None:
    state = await _run_premium(
        tmp_path, entry_only=entry_only, checkout_content_type=checkout_content_type,
        viewer_lead_in=viewer_lead_in,
    )
    result = state["result"]
    assert result is not None
    assert state["dispatches"] == [TICKET_BODY]
    assert state["checkout_content_types"] == [
        checkout_content_type or "text/plain;charset=UTF-8"
    ]
    assert state["stock"] == 9 and state["coins"] == 25
    assert state["consumed"] is True
    assert state["attempts"] == ["attempting", "confirmed"]
    assert len(state["grants"]) == 1
    assert state["grants"][0].external_id == f"{fixture.WORK_ID}:{fixture.EPISODE_ID}"
    assert state["documents"] == [fixture.EPISODE_URL]
    assert state["reload_count"] == 0
    assert set(state["postcheckout_native_reads"]) >= {"auth", "stock", "episode", "series"}
    assert {
        kind: state["postcheckout_native_reads"].count(kind)
        for kind in ("auth", "stock", "episode", "series")
    } == {"auth": 1, "stock": 1, "episode": 2, "series": 2}
    assert state["modal_document_token"] == state["postcheckout_document_token"]
    assert state["document_token_after"] == state["modal_document_token"]
    guard = state["guard"]
    assert guard.premium_ticket_dispatched is True
    assert guard.premium_ticket_checkout_window_active is False
    assert guard.premium_ticket_checkout_deadline is None
    assert guard.violation is False
    observer = guard.premium_ticket_observer
    assert observer is not None
    for kind in ("auth", "stock", "episode"):
        assert observer.latest(kind, after=guard.premium_ticket_started_at) is not None
    assert observer.latest_pinned_series(after=guard.premium_ticket_started_at) is not None
    assert state["dialog_open_count"] == 0
    assert state["controls"] == {"ifRead": 0, "rentConf": 0}
    assert result.entry_confirmed is entry_only
    assert result.stop_state.value == "end"
    assert len(result.pages) == (0 if entry_only else 3)
    assert state["manifest_exists"] is (not entry_only)
    if viewer_lead_in:
        assert state["seek_values"][0] == "7"
    if entry_only:
        assert state["capture_files"] == []


@pytest.mark.parametrize("viewer_lead_in", ["missing-root-flag", "stalled-seek"])
async def test_premium_lead_in_does_not_accept_unknown_layout_or_unconfirmed_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, viewer_lead_in: str,
) -> None:
    monkeypatch.setattr(fixture.championcross_adapter, "VIEWER_TIMEOUT_MS", 800)
    state = await _run_premium(
        tmp_path, entry_only=True, viewer_lead_in=viewer_lead_in,
        expected_error=AccessConsumptionUnconfirmedError,
    )
    assert state["consumed"] is True
    assert state["attempts"] == ["attempting", "confirmed"]
    assert len(state["dispatches"]) == len(state["grants"]) == 1
    assert state["capture_files"] == [] and state["manifest_exists"] is False
    assert len(state["seek_values"]) == (1 if viewer_lead_in == "stalled-seek" else 0)


async def test_premium_missing_fresh_auth_does_not_reuse_precheckout_state(
    tmp_path: Path,
) -> None:
    state = await _run_premium(
        tmp_path,
        expected_error=AccessConsumptionUnconfirmedError,
        postcheckout_refresh_failure="auth",
    )
    assert state["dispatches"] == [TICKET_BODY]
    assert state["consumed"] is False
    assert state["attempts"] == ["attempting", "unknown"]
    assert state["grants"] == []
    assert state["result"] is None
    assert state["capture_files"] == []
    assert state["manifest_exists"] is False
    assert state["reload_count"] == 0
    assert state["stock"] == 9 and state["coins"] == 25
    assert state["guard"].premium_ticket_dispatched is True
    assert state["guard"].violation is False


async def test_premium_postcheckout_document_navigation_is_fatal(tmp_path: Path) -> None:
    state = await _run_premium(
        tmp_path,
        unexpected_reload_after_checkout=True,
        expected_error=AccessConsumptionUnconfirmedError,
    )
    assert state["error_type"] == "AccessConsumptionUnconfirmedError"
    assert state["dispatches"] == [TICKET_BODY]
    assert state["documents"] == [fixture.EPISODE_URL]
    assert state["reload_count"] == 0
    assert state["consumed"] is False
    assert state["attempts"] == ["attempting", "unknown"]
    assert state["grants"] == []
    assert state["guard"].violation is True
    assert state["guard"].reason == "unexpected_navigation"
    assert state["result"] is None
    assert state["capture_files"] == []
    assert state["manifest_exists"] is False


@pytest.mark.parametrize("entry_only", [False, True], ids=["normal", "grant-only"])
async def test_premium_ticket_aborts_same_episode_like_without_violating_guard(
    tmp_path: Path, entry_only: bool
) -> None:
    state = await _run_premium(tmp_path, entry_only=entry_only, viewer_like=True)
    result = state["result"]
    assert result is not None
    assert result.stop_state.value == "end"
    assert len(result.pages) == (0 if entry_only else 3)
    assert state["dispatches"] == [TICKET_BODY]
    assert state["same_episode_like_attempts"] == 1
    assert state["same_episode_like_failures"] == 1
    assert state["same_episode_like_reached_fixture"] == 0
    assert state["guard"].violation is False
    assert state["guard"].reason is None
    assert state["attempts"] == ["attempting", "confirmed"]
    assert state["consumed"] is True
    if entry_only:
        assert state["capture_files"] == []
        assert state["manifest_exists"] is False
    else:
        assert state["manifest_exists"] is True


async def test_premium_postproof_uses_exact_point_query_when_partial_ranges_omit_target(
    tmp_path: Path,
) -> None:
    state = await _run_premium(
        tmp_path,
        series_episode_number=10,
        series_windows=((1, 5), (63, 67)),
        omit_target_from_natural_series=True,
    )
    result = state["result"]
    assert result is not None and result.stop_state.value == "end"
    assert state["dispatches"] == [TICKET_BODY]
    assert any(query[:2] == ("1", "5") for query in state["series_queries"])
    assert any(query[:2] == ("63", "67") for query in state["series_queries"])
    assert any(
        query == ("10", "10", True) for query in state["series_queries"]
    )


async def test_premium_covering_range_missing_target_stops_without_point_lookup_or_checkout(
    tmp_path: Path,
) -> None:
    state = await _run_premium(
        tmp_path,
        series_episode_number=10,
        series_windows=((1, 10),),
        omit_target_from_natural_series=True,
        expected_error=UnknownPageStateError,
    )
    assert state["error_type"] == "UnknownPageStateError"
    assert state["dispatches"] == []
    assert state["series_queries"] == [("1", "10", False)]
    assert state["consumed"] is False
    assert state["grants"] == []


async def test_premium_newer_covering_grant_conflict_stops_before_checkout(
    tmp_path: Path,
) -> None:
    state = await _run_premium(
        tmp_path,
        initial_series_conflict=True,
        expected_error=UnknownPageStateError,
    )
    assert state["error_type"] == "UnknownPageStateError"
    assert state["dispatches"] == []
    assert state["attempts"] == []
    assert state["consumed"] is False
    assert state["grants"] == []


@pytest.mark.parametrize("entry_only", [False, True], ids=["normal", "grant-only"])
async def test_premium_grant_without_ready_viewer_fails_after_persisting_consumption(
    tmp_path: Path, entry_only: bool
) -> None:
    state = await _run_premium(
        tmp_path,
        entry_only=entry_only,
        transition_viewer=False,
        expected_error=AccessConsumptionUnconfirmedError,
    )
    assert state["error_type"] == "AccessConsumptionUnconfirmedError"
    assert state["result"] is None
    assert state["dispatches"] == [TICKET_BODY]
    assert state["consumed"] is True
    assert state["attempts"] == ["attempting", "confirmed"]
    assert len(state["grants"]) == 1
    assert state["capture_files"] == []
    assert state["manifest_exists"] is False


@pytest.mark.parametrize(
    ("modal_price", "modal_term"),
    [("2\u679a", "15\u65e5\u9593"), ("1\u679a", "14\u65e5\u9593")],
    ids=("wrong-cost", "wrong-term"),
)
async def test_premium_dialog_requires_exact_one_ticket_and_fifteen_day_term(
    tmp_path: Path, modal_price: str, modal_term: str
) -> None:
    state = await _run_premium(
        tmp_path,
        modal_price=modal_price,
        modal_term=modal_term,
        expected_error=AccessResourceUnavailableError,
    )
    assert state["error_type"] == "AccessResourceUnavailableError"
    assert state["dispatches"] == []
    assert state["attempts"] == []
    assert state["consumed"] is False
    assert state["grants"] == []
    assert state["result"] is None


@pytest.mark.parametrize(
    "confirm_shape",
    ["direct-child", "unexpected-wrapper", "duplicate-owned"],
    ids=("direct-child", "unexpected-wrapper", "duplicate-owned-control"),
)
async def test_premium_confirmation_requires_observed_owned_dialog_chain(
    tmp_path: Path, confirm_shape: str
) -> None:
    state = await _run_premium(
        tmp_path,
        confirm_shape=confirm_shape,
        expected_error=AccessResourceUnavailableError,
    )
    assert state["error_type"] == "AccessResourceUnavailableError"
    assert state["dispatches"] == []
    assert state["attempts"] == []
    assert state["consumed"] is False
    assert state["grants"] == []
    assert state["result"] is None


@pytest.mark.parametrize("drift", ["price", "term"])
async def test_premium_modal_cost_and_term_are_rechecked_before_rentconf(
    tmp_path: Path, drift: str
) -> None:
    state = await _run_premium(
        tmp_path,
        dialog_drift_after_recheck=drift,
        expected_error=AccessResourceUnavailableError,
    )
    assert state["error_type"] == "AccessResourceUnavailableError"
    assert state["dispatches"] == []
    assert state["attempts"] == []
    assert state["consumed"] is False
    assert state["grants"] == []
    assert state["result"] is None


@pytest.mark.parametrize(
    "drift",
    [
        "account",
        "stock",
        "coins",
        "recovery-zero",
        "recovery-missing",
        "recovery-null",
        "recovery-bool",
        "recovery-increase",
        "recovery-malformed",
    ],
)
async def test_premium_preconfirmation_drift_stops_without_post(
    tmp_path: Path, drift: str
) -> None:
    state = await _run_premium(
        tmp_path,
        preconfirm_drift=drift,
        expected_error=UnknownPageStateError,
    )
    assert state["error_type"] == "UnknownPageStateError"
    assert state["dispatches"] == []
    assert state["attempts"] == []
    assert state["consumed"] is False
    assert state["grants"] == []
    assert state["result"] is None


async def test_premium_preconfirmation_accepts_positive_decreasing_recovery(
    tmp_path: Path,
) -> None:
    state = await _run_premium(tmp_path, preconfirm_drift="recovery-decrease")
    assert state["dispatches"] == [TICKET_BODY]
    assert state["attempts"] == ["attempting", "confirmed"]
    assert state["consumed"] is True
    assert len(state["grants"]) == 1
    assert state["result"] is not None


@pytest.mark.parametrize(
    "checkout_payload",
    [
        {"articleIds": ["9be2fa7797f28"], "amount": 0, "ticketCount": 1},
        {"articleIds": ["9be2fa7797f29"], "amount": 1, "ticketCount": 1},
        {"articleIds": ["9be2fa7797f29"], "amount": 0, "ticketCount": 2},
        {"articleIds": ["9be2fa7797f29", "9be2fa7797f28"], "amount": 0, "ticketCount": 1},
    ],
    ids=("wrong-target", "coin-amount", "multiple-tickets", "multiple-articles"),
)
async def test_premium_checkout_rejects_any_nonexact_payload_without_retry(
    tmp_path: Path, checkout_payload: dict[str, object]
) -> None:
    state = await _run_premium(
        tmp_path,
        checkout_payload=checkout_payload,
        expected_error=AccessConsumptionUnconfirmedError,
    )
    assert state["error_type"] == "AccessConsumptionUnconfirmedError"
    assert state["dispatches"] == []
    assert state["attempts"] == ["attempting", "unknown"]
    assert state["consumed"] is False
    assert state["grants"] == []
    assert state["result"] is None


@pytest.mark.parametrize("status", [402, 500], ids=("rejected", "server-error"))
async def test_premium_checkout_non200_is_unconfirmed_and_never_replayed(
    tmp_path: Path, status: int
) -> None:
    state = await _run_premium(
        tmp_path,
        checkout_status=status,
        expected_error=AccessConsumptionUnconfirmedError,
    )
    assert state["error_type"] == "AccessConsumptionUnconfirmedError"
    assert state["dispatches"] == [TICKET_BODY]
    assert state["attempts"] == ["attempting", "unknown"]
    assert state["consumed"] is False
    assert state["grants"] == []
    assert state["result"] is None
    assert state["capture_files"] == []
    assert state["manifest_exists"] is False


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
async def test_premium_checkout_rejects_unsupported_mime_without_dispatch(
    tmp_path: Path, checkout_content_type: str
) -> None:
    state = await _run_premium(
        tmp_path,
        checkout_content_type=checkout_content_type,
        expected_error=AccessConsumptionUnconfirmedError,
    )
    assert state["error_type"] == "AccessConsumptionUnconfirmedError"
    assert state["dispatches"] == []
    assert state["checkout_content_types"] == []
    assert state["attempts"] == ["attempting", "unknown"]
    assert state["consumed"] is False
    assert state["grants"] == []
    assert state["result"] is None
    assert state["capture_files"] == []
    assert state["manifest_exists"] is False


async def test_premium_postdebit_native_conflict_is_unconfirmed_without_replay(
    tmp_path: Path,
) -> None:
    state = await _run_premium(
        tmp_path,
        native_conflict_after_debit=True,
        expected_error=AccessConsumptionUnconfirmedError,
    )
    assert state["error_type"] == "AccessConsumptionUnconfirmedError"
    assert state["dispatches"] == [TICKET_BODY]
    assert state["stock"] == 9
    assert state["attempts"] == ["attempting", "unknown"]
    assert state["consumed"] is False
    assert state["grants"] == []
    assert state["result"] is None
    assert state["capture_files"] == []
    assert state["manifest_exists"] is False


async def test_premium_last_ticket_stops_resource_pass_after_confirmed_debit(
    tmp_path: Path,
) -> None:
    state = await _run_premium(tmp_path, initial_stock=1)
    assert state["dispatches"] == [TICKET_BODY]
    assert state["stock"] == 0
    assert state["stop_resource_pass"] is True
    assert state["consumed"] is True
    assert state["attempts"] == ["attempting", "confirmed"]
    assert len(state["grants"]) == 1


@pytest.mark.parametrize("entry_only", [False, True], ids=["normal", "grant-only"])
async def test_premium_cancellation_during_native_reconciliation_preserves_proof(
    tmp_path: Path, entry_only: bool
) -> None:
    state = await _run_premium(tmp_path, entry_only=entry_only, cancel_at="reconciliation")
    assert state["result"] is None
    assert state["dispatches"] == [TICKET_BODY]
    assert state["consumed"] is True
    assert state["attempts"] == ["attempting", "confirmed"]
    assert len(state["grants"]) == 1
    assert state["coins"] == 25


async def test_premium_cancellation_before_confirmation_dispatches_nothing(tmp_path: Path) -> None:
    state = await _run_premium(tmp_path, cancel_at="modal")
    assert state["result"] is None
    assert state["dispatches"] == []
    assert state["consumed"] is False
    assert state["attempts"] == []
    assert state["grants"] == []
    assert state["documents"] == [fixture.EPISODE_URL]
    assert state["controls"] == {"ifRead": 1, "rentConf": 1}
    assert state["dialog_open_count"] == 1
