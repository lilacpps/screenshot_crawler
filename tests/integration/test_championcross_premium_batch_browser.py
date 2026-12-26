from __future__ import annotations

import importlib.util
import json
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import ClassVar
from urllib.parse import parse_qsl, urlsplit

import pytest
from playwright.async_api import async_playwright
from pytest import MonkeyPatch

from screenshot_crawler.batch import BatchPlanner, CandidateExecutionError
from screenshot_crawler.core.errors import AccessResourceUnavailableError
from screenshot_crawler.core.runner import CrawlerRunner
from screenshot_crawler.site_adapters.championcross import adapter as adapter_module
from screenshot_crawler.site_policies import SitePolicyRegistry
from screenshot_crawler.site_policies.championcross import ChampioncrossSitePolicy

pytestmark = pytest.mark.asyncio(loop_scope="module")

ROOT = Path(__file__).resolve().parents[2]
VIEWER_SPEC = importlib.util.spec_from_file_location(
    "championcross_batch_viewer_fixture",
    ROOT / "tests/integration/test_championcross_viewer_browser.py",
)
PREMIUM_SPEC = importlib.util.spec_from_file_location(
    "championcross_batch_premium_fixture",
    ROOT / "tests/integration/test_championcross_premium_browser.py",
)
assert VIEWER_SPEC is not None and VIEWER_SPEC.loader is not None
assert PREMIUM_SPEC is not None and PREMIUM_SPEC.loader is not None
viewer_fixture = importlib.util.module_from_spec(VIEWER_SPEC)
premium_fixture = importlib.util.module_from_spec(PREMIUM_SPEC)
VIEWER_SPEC.loader.exec_module(viewer_fixture)
PREMIUM_SPEC.loader.exec_module(premium_fixture)

BASE = "https://championcross.jp"
CHECKOUT_BODY = '{"articleIds":["9be2fa7797f29"],"amount":0,"ticketCount":1}'


async def _execute_premium_batch_case(
    tmp_path: Path, *, mode: str, transition_viewer: bool, viewer_top_empty: bool = False,
):
    attempts = []
    catalog, executor, _work_plan, sources = viewer_fixture._make_batch(
        tmp_path,
        first_quota=True,
        access_attempt_sink=attempts.append,
    )
    first_item, first_source, _target = sources[0]
    work_id = catalog.get_item(first_item.id).work_id
    prior_work_use = datetime.now(UTC) - timedelta(hours=2)
    catalog.record_quota_access_with_resource_state(
        sources[1][1].id,
        work_id=work_id,
        site="championcross",
        resource="work_ticket",
        consumed_at=prior_work_use,
        access_granted_until=None,
    )
    before_work_state = catalog.get_quota_resource_state(
        work_id, site="championcross", resource="work_ticket"
    )
    policies = SitePolicyRegistry()
    policies.register("championcross", ChampioncrossSitePolicy)
    planner = BatchPlanner(catalog, policies, watchlist=executor.watchlist)
    plan = planner.plan(
        site="championcross",
        now=viewer_fixture.NOW,
        quota_resource="premium_ticket",
        allow_quota_access=True,
    )
    candidate = next(row for row in plan.candidates if row.source_id == first_source.id)
    assert candidate.quota_limit is None
    executor.runner_factory = RecordingRunner
    run_results = []
    RecordingRunner.results = run_results

    state: dict[str, object] = {
        "stock": 10,
        "coins": 25,
        "granted": mode.startswith("preowned-"),
        "dispatches": [],
        "checkout_content_types": [],
        "documents": [],
        "reload_count": 0,
        "postcheckout_native_reads": [],
        "modal_document_token": None,
        "postcheckout_document_token": None,
        "document_token_after": None,
        "modal_open": False,
    }
    body = viewer_fixture._fixture_html(
        initial_value=9 if viewer_top_empty else 5,
        page_roles=["top-pr", "top-empty", "body", "body", "body", "ci", "pr", "good", "last"]
        if viewer_top_empty else None,
    ).replace(
        '<div class="ep-main-content mode-viewer"></div>',
        '''<div class="ep-main-content mode-charge"><div class="ep-charge"><div class="ep-charge-act">
          <button type="button" class="ep-charge-act-btn" data-e2e="ifRead">&#x3059;&#x3050;&#x7121;&#x6599;&#x3067;&#x8AAD;&#x3080;1&#x679A;</button>
        </div><dialog class="dialog" data-e2e="pop">
          <div class="dialog-content-wrap"><div class="dialog-content">
            <div class="dialog-h-price"><span>1&#x679A;</span></div>
            <div class="dialog-term-term">15&#x65E5;&#x9593;</div>
            <div class="dialog-btns"><button type="button" class="dialog-btn mode-buy" data-e2e="rentConf">&#x30EC;&#x30F3;&#x30BF;&#x30EB;&#x3059;&#x308B;</button></div>
          </div></div>
        </dialog></div></div>''',
    ).replace(
        "</style>",
        ".ep-main-content.mode-charge{width:800px;height:60px;position:relative;z-index:10}"
        ".ep-charge-act{width:800px;height:60px}</style>",
    )
    body = body.replace(
        "</body>",
        f'''<script>
          window.__premiumFixtureDocumentToken=Math.random().toString(36).slice(2);
          const modal=document.querySelector('dialog[data-e2e="pop"]');
          const button=document.querySelector('button[data-e2e="ifRead"]');
          const confirm=document.querySelector('button[data-e2e="rentConf"]');
          button.addEventListener('click',async()=>{{
            modal.showModal();await fetch('/__synthetic/modal-open?token='+window.__premiumFixtureDocumentToken);
          }});
          confirm.addEventListener('click',async()=>{{
            const response=await fetch('/api/checkout/rental',{{method:'POST',
              body:{json.dumps(CHECKOUT_BODY)}}});
            if(!response.ok)return;
            await response.json();
            // Model the served success callback: only the current episode and
            // a non-covering partial series window are refreshed by the UI.
            await Promise.all([fetch('/api/episodes/{viewer_fixture.EPISODE_ID}'),
              fetch('/api/series/access?seriesHash={viewer_fixture.WORK_ID}&episodeFrom=1&episodeTo=5')]);
            if(__TRANSITION_VIEWER__){{
              modal.close();document.querySelector('.ep-main-content').className='ep-main-content mode-viewer';
              document.querySelector('.ep-charge')?.remove();
            }}else{{modal.close();}}
            await fetch('/__synthetic/postcheckout-document?token='+window.__premiumFixtureDocumentToken);
          }});
          Promise.all([fetch('/api/auth/session'),fetch('/api/userPoint'),
            fetch('/api/episodes/{viewer_fixture.EPISODE_ID}'),
            fetch('/api/series/access?seriesHash={viewer_fixture.WORK_ID}&episodeFrom=1&episodeTo=10')]);
        </script></body>''',
    ).replace("__TRANSITION_VIEWER__", str(transition_viewer).lower())
    if mode.startswith("preowned-"):
        body = viewer_fixture._fixture_html(
            initial_value=5, access_variant="rental"
        ).replace(
            "</body>",
            f'''<script>
              Promise.all([fetch('/api/auth/session'), fetch('/api/userPoint'),
                fetch('/api/episodes/{viewer_fixture.EPISODE_ID}'),
                fetch('/api/series/access?seriesHash={viewer_fixture.WORK_ID}&episodeFrom=1&episodeTo=10')]);
            </script></body>''',
        )

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 800, "height": 600})
        page = await context.new_page()
        patch = MonkeyPatch()
        if not transition_viewer:
            patch.setattr(adapter_module, "VIEWER_TIMEOUT_MS", 1_000)

        def episode_payload() -> dict[str, object]:
            payload = premium_fixture._episode(granted=bool(state["granted"]))
            episode = payload.get("episode")
            if isinstance(episode, dict):
                episode["seriesEpisodeNumber"] = 7
            if (
                state["modal_open"]
                and not state["granted"]
                and isinstance(episode, dict)
            ):
                series = episode.get("series")
                if isinstance(series, dict):
                    series["waitAndFreeRecoveryTime"] = 3_597
            return payload

        def series_payload() -> dict[str, object]:
            access: dict[str, object] = {
                "episodeId": viewer_fixture.EPISODE_ID,
                "hasAccess": state["granted"],
                "accessType": "purchased" if state["granted"] else "waitAndFree",
            }
            if state["granted"]:
                access["timeRemainingInSeconds"] = 1_296_000
            return {"items": [access]}

        async def serve(route) -> None:
            request = route.request
            path = urlsplit(request.url).path
            if request.method == "GET" and request.url == viewer_fixture.EPISODE_URL:
                state["documents"].append(request.url)
                reloaded = len(state["documents"]) > 1
                if reloaded:
                    state["reload_count"] += 1
                document_body = (
                    viewer_fixture._fixture_html(initial_value=5)
                    if reloaded and transition_viewer
                    else body
                )
                await route.fulfill(
                    status=200,
                    content_type="text/html; charset=utf-8",
                    body=document_body,
                )
            elif request.method == "GET" and path == "/api/auth/session":
                if state["dispatches"] and state["granted"]:
                    state["postcheckout_native_reads"].append("auth")
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body='{"user":123}',
                )
            elif request.method == "GET" and path == "/api/userPoint":
                if state["dispatches"] and state["granted"]:
                    state["postcheckout_native_reads"].append("stock")
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"bonusValue": state["stock"], "paidCoin": state["coins"]}),
                )
            elif request.method == "GET" and path == f"/api/episodes/{viewer_fixture.EPISODE_ID}":
                if state["dispatches"] and state["granted"]:
                    state["postcheckout_native_reads"].append("episode")
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(episode_payload()),
                )
            elif request.method == "GET" and path == "/api/series/access":
                if state["dispatches"] and state["granted"]:
                    state["postcheckout_native_reads"].append("series")
                query = dict(parse_qsl(urlsplit(request.url).query, keep_blank_values=True))
                if (
                    state["dispatches"]
                    and state["granted"]
                    and (query.get("episodeFrom"), query.get("episodeTo")) == ("1", "5")
                ):
                    await route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({
                            "seriesAccess": {
                                "seriesHash": viewer_fixture.WORK_ID,
                                "episodeAccesses": [],
                            }
                        }),
                    )
                    return
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(series_payload()),
                )
            elif request.method == "POST" and path == "/api/checkout/rental":
                state["dispatches"].append(request.post_data)
                state["checkout_content_types"].append(
                    request.headers.get("content-type")
                )
                state["granted"] = True
                state["stock"] = 9
                await route.fulfill(
                    status=200,
                    content_type="application/json",
                    body='{"ok":true}',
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

        async def fixture_document(route) -> None:
            await route.fallback()

        patch.setattr(
            viewer_fixture.championcross_adapter,
            "_fetch_main_document_response_without_redirect",
            fixture_document,
        )
        try:
            try:
                if mode in {"grant-only", "preowned-grant-only"}:
                    batch_result = await executor.execute_grant_only_candidate(
                        page, candidate, now=viewer_fixture.NOW
                    )
                else:
                    batch_result = await executor.execute_candidate(
                        page,
                        candidate,
                        output_root=tmp_path / "batch-output",
                        library_dir=tmp_path / "Books",
                        max_pages=3,
                        now=viewer_fixture.NOW,
                    )
                state["batch_result"] = batch_result
            except AccessResourceUnavailableError as exc:
                if mode != "preowned-grant-only":
                    raise
                state["error_type"] = type(exc).__name__
                state["error_reason"] = exc.reason
            except CandidateExecutionError as exc:
                if mode != "viewer-failure":
                    raise
                state["error_type"] = type(exc).__name__

            item = catalog.get_item(candidate.item_id)
            source = catalog.get_source(candidate.source_id)
            artifacts = catalog.list_artifacts(item_id=candidate.item_id)
            after_work_state = catalog.get_quota_resource_state(
                work_id, site="championcross", resource="work_ticket"
            )
            expiry = datetime.fromisoformat(source.access_granted_until)
            now = datetime.now().astimezone()
            assert now + timedelta(hours=72) < expiry <= now + timedelta(days=15)
            preowned = mode.startswith("preowned-")
            assert state["dispatches"] == ([] if preowned else [CHECKOUT_BODY])
            assert state["checkout_content_types"] == (
                [] if preowned else ["text/plain;charset=UTF-8"]
            )
            assert state["stock"] == (10 if preowned else 9) and state["coins"] == 25
            assert state["documents"] == [viewer_fixture.EPISODE_URL]
            assert state["reload_count"] == 0
            if not preowned:
                assert set(state["postcheckout_native_reads"]) >= {
                    "auth", "stock", "episode", "series"
                }
                assert {
                    kind: state["postcheckout_native_reads"].count(kind)
                    for kind in ("auth", "stock", "episode", "series")
                } == {"auth": 1, "stock": 1, "episode": 2, "series": 2}
                assert state["modal_document_token"] == state["postcheckout_document_token"]
                state["document_token_after"] = await page.evaluate(
                    "() => window.__premiumFixtureDocumentToken"
                )
                assert state["document_token_after"] == state["modal_document_token"]
            assert before_work_state is not None and after_work_state == before_work_state
            assert len(run_results) == (0 if mode in {"viewer-failure", "preowned-grant-only"} else 1)

            if mode in {"normal", "preowned-normal"}:
                assert item.status == "completed" and len(artifacts) == 1
                assert run_results[0].stop_state.value == "end"
                assert len(run_results[0].pages) == 3
                archive = Path(state["batch_result"].archive_path)
                with zipfile.ZipFile(archive) as zipped:
                    assert zipped.testzip() is None
                    assert zipped.namelist() == [f"page-{index:04d}.png" for index in range(1, 4)]
            elif mode == "grant-only":
                assert item.status == "pending" and artifacts == []
                assert run_results[0].stop_state.value == "end"
                assert run_results[0].entry_confirmed is True
                assert run_results[0].pages == ()
                assert not list(tmp_path.rglob("*.zip"))
                assert not list(tmp_path.rglob("page-*.png"))
            elif mode == "preowned-grant-only":
                assert state["error_type"] == "AccessResourceUnavailableError"
                assert state["error_reason"] == "premium_ticket_already_granted"
                assert item.status == "pending" and artifacts == []
                assert not list(tmp_path.rglob("*.zip"))
                assert not list(tmp_path.rglob("page-*.png"))
            else:
                assert state["error_type"] == "CandidateExecutionError"
                assert item.status == "pending" and artifacts == []
                assert state["granted"] is True
                assert not list(tmp_path.rglob("*.zip"))
                assert not list(tmp_path.rglob("page-*.png"))

            return state
        finally:
            patch.undo()
            await context.close()
            await browser.close()


class RecordingRunner:
    results: ClassVar[list[object]] = []
    calls: ClassVar[int] = 0

    def __init__(self, config) -> None:
        self.runner = CrawlerRunner(config)

    async def run(self, page, adapter):
        type(self).calls += 1
        result = await self.runner.run(page, adapter)
        self.results.append(result)
        return result


@pytest.mark.parametrize(
    ("mode", "transition_viewer", "viewer_top_empty"),
    [
        ("normal", True, False),
        ("grant-only", True, False),
        ("viewer-failure", False, False),
        ("preowned-normal", True, False),
        ("preowned-grant-only", True, False),
        ("normal", True, True),
        ("grant-only", True, True),
    ],
    ids=(
        "normal-zip",
        "grant-only-artifact-zero",
        "post-debit-viewer-failure",
        "preowned-direct-zero-checkout",
        "preowned-grant-only-skip",
        "top-pr-blank-normal-zip",
        "top-pr-blank-grant-only-artifact-zero",
    ),
)
async def test_premium_batch_persists_ticket_without_work_state(
    tmp_path: Path, mode: str, transition_viewer: bool, viewer_top_empty: bool,
) -> None:
    RecordingRunner.results = []
    RecordingRunner.calls = 0
    await _execute_premium_batch_case(
        tmp_path,
        mode=mode,
        transition_viewer=transition_viewer,
        viewer_top_empty=viewer_top_empty,
    )
