from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from screenshot_crawler.batch import BatchPlanner
from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.discovery import DiscoveryAdapterRegistry
from screenshot_crawler.management.inventory import InventoryService
from screenshot_crawler.site_adapters.piccoma import PiccomaDiscoveryAdapter
from screenshot_crawler.site_policies import PiccomaSitePolicy, SitePolicyRegistry
from screenshot_crawler.watchlist import DiscoveryScope, WatchlistTarget
from screenshot_crawler.watchlist.reconcile import ScopeReconciler
from screenshot_crawler.watchlist.service import WatchlistService
from tests.helpers.acquisition_scope import synthetic_discovery_service

pytestmark = pytest.mark.asyncio(loop_scope="module")


def _listing_html(
    *,
    list_class: str = "PCM-epList PCM-epList_published PCM-list_asc",
    declared_count: int = 4,
    product_id: str = "900",
    duplicate_last_id: bool = False,
    foreign_last_product_id: str | None = None,
    free_wrapper_marker: str | None = None,
    first_marker: str = "PCM-epList_status_free",
    first_label: str = "¥0",
    extra_known_rows: bool = False,
    quota_markers: str = "PCM-epList_status_waitfree PCM-epList_status_bingefree",
    point_status: str | None = None,
    logged_in: bool = False,
) -> str:
    rows = (
        ("101", "第1話 Alpha", first_marker, first_label),
        ("102", "第2話 Beta", quota_markers, ""),
        ("103", "第3話 Gamma", "PCM-epList_status_point js_point", "69"),
        (
            "103" if duplicate_last_id else "104",
            "第4話 Delta",
            "PCM-epList_status_other",
            "公開終了",
        ),
    )
    if extra_known_rows:
        rows += tuple((str(n), f"Chapter {n}", "PCM-epList_status_other", "公開終了")
                      for n in (105, 106))
    status_html = [f'<p class="{marker}"><span>{label}</span></p>'
                   for _, _, marker, label in rows]
    if point_status is not None:
        status_html[2] = point_status
    cards = "\n".join(
        f"""<a href="#" data-user_access="require" data-product_id="{foreign_last_product_id if index == 3 and foreign_last_product_id else product_id}" data-episode_id="{episode_id}">
          <div class="PCM-epList_ep">
            <div class="PCM-epList_title">{title}</div>
            <div class="PCM-epList_status{(' ' + free_wrapper_marker) if index == 0 and free_wrapper_marker else ''}">{status_html[index]}</div>
          </div>
        </a>"""
        for index, (episode_id, title, marker, label) in enumerate(rows)
    )
    return f"""<!doctype html>
    <html><head><title>Fixture</title>
    <script>window._init_ = {{login: {str(logged_in).lower()}}};</script></head><body>
      <main id="js_contentBody">
        <div class="PCM-headTitle_name">Fixture Work</div>
        <p>全{declared_count}話</p>
        <section class="PCM-productSaleList_episode">
          <ul id="js_episodeList" class="{list_class}">{cards}</ul>
        </section>
      </main>
    </body></html>"""


def _target(
    *,
    episode_id: str = "101",
    discovery_scope: DiscoveryScope | None = None,
) -> WatchlistTarget:
    return WatchlistTarget(
        key="piccoma-fixture",
        work_key="piccoma-fixture-work",
        site="piccoma",
        url=f"https://piccoma.com/web/viewer/900/{episode_id}",
        label="Fixture Work Label",
        discovery_scope=discovery_scope,
    )


async def _install_listing(browser_page, html: str | Callable[[], str]) -> None:
    async def fulfill(route) -> None:
        body = html() if callable(html) else html
        await route.fulfill(body=body, content_type="text/html; charset=utf-8")

    await browser_page.route("https://piccoma.com/**", fulfill)


def _registry() -> DiscoveryAdapterRegistry:
    registry = DiscoveryAdapterRegistry()
    registry.register("piccoma", PiccomaDiscoveryAdapter)
    return registry


@pytest.mark.parametrize("quota_markers", [
    "PCM-epList_status_waitfree",
    "PCM-epList_status_waitfree PCM-epList_status_zeroPlus",
    "PCM-epList_status_waitfree PCM-epList_status_bingefree",
])
async def test_piccoma_full_discovery_validates_and_syncs_complete_latest_first_listing(
    browser_page, tmp_path: Path, quota_markers: str
) -> None:
    await _install_listing(browser_page, _listing_html(quota_markers=quota_markers))
    catalog = CatalogService(tmp_path / "catalog.sqlite")

    result = await synthetic_discovery_service(catalog, _registry()).discover(
        browser_page, _target(), "full"
    )

    sources = catalog.list_sources(site="piccoma")
    assert result.complete is True
    assert result.observed_count == 4
    assert [source.external_id for source in sources] == [
        "900:104",
        "900:103",
        "900:102",
        "900:101",
    ]
    assert {source.external_id: source.access_mode for source in sources} == {
        "900:101": "free",
        "900:102": "quota",
        "900:103": "paid",
        "900:104": "unknown",
    }
    assert {source.external_id: source.display_position for source in sources} == {
        "900:101": 1,
        "900:102": 2,
        "900:103": 3,
        "900:104": 4,
    }
    assert {target.locator for target in catalog.list_source_targets()} == {
        f"https://piccoma.com/web/viewer/900/{episode_id}"
        for episode_id in ("101", "102", "103", "104")
    }
    assert all(source.discovery_key == "piccoma-fixture" for source in sources)
    quota_source = next(source for source in sources if source.external_id == "900:102")
    assert quota_source.access_granted_until is None
    assert quota_source.quota_started_at is None
    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    target = _target()
    watchlist.add(key=target.key, work_key=target.work_key, site=target.site,
                  url=target.url, label=target.label)
    snapshot = InventoryService().load(
        tmp_path / "catalog.sqlite", tmp_path / "watchlist.yaml",
        now=datetime.fromisoformat(quota_source.access_checked_at), runtime_path="missing-runtime",
    )
    summary = snapshot.keys[0].summary
    assert (summary.counts.direct, summary.counts.quota,
            summary.counts.paid, summary.counts.unknown) == (1, 1, 1, 1)
    assert snapshot.resources["piccoma"].supported_resources == (
        "piccoma_ticket_auto", "work_ticket", "binge_ticket"
    )
    assert snapshot.resources["piccoma"].grant_resources == ("work_ticket", "binge_ticket")
    policies = SitePolicyRegistry()
    policies.register("piccoma", PiccomaSitePolicy)
    plan = BatchPlanner(catalog, policies, watchlist=watchlist).plan(
        site="piccoma", now=datetime.fromisoformat(quota_source.access_checked_at)
    )
    assert [candidate.external_id for candidate in plan.candidates] == [
        "900:102", "900:101"
    ]
    assert [candidate.access_strategy for candidate in plan.candidates] == [
        "quota", "direct"
    ]


@pytest.mark.parametrize("mode", ["full", "incremental"])
async def test_piccoma_campaign_point_price_refreshes_unknown_and_counts_paid(
    browser_page, tmp_path: Path, mode: str
) -> None:
    current = {"body": _listing_html(point_status='''
      <div class="PCM-epList_status_point">エントリーしたら還元! 18 60</div>''')}
    await _install_listing(browser_page, lambda: current["body"])
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    service = synthetic_discovery_service(catalog, _registry())
    await service.discover(browser_page, _target(), "full")
    source = catalog.find_source("piccoma", "900:103")
    assert source.access_mode == "unknown"
    current["body"] = _listing_html(point_status='''
      <div class="PCM-reductionBalloon">エントリーしたら還元!</div>
      <div class="PCM-epList_status_point">
        <p class="js_point">18</p><p class="PCM-prdEp_point_off">60</p>
      </div>''')
    result = await service.discover(browser_page, _target(), mode)
    assert result.observed_count == 4
    refreshed = catalog.get_source(source.id)
    assert refreshed.access_mode == "paid"
    assert refreshed.access_granted_until is None
    assert catalog.get_item(source.item_id).status == "pending"
    policy = PiccomaSitePolicy()
    decision = policy.evaluate(refreshed, now=datetime.fromisoformat(refreshed.access_checked_at),
                               quota_available=None)
    assert not decision.eligible and decision.reason == "paid"
    assert not decision.consumes_quota and decision.quota_resource is None


@pytest.mark.parametrize(("mode", "before"), [("full", "unknown"), ("incremental", "paid")])
async def test_piccoma_discovery_refreshes_purchased_episode_as_owned(
    browser_page, tmp_path: Path, mode: str, before: str,
) -> None:
    initial_label = "69" if before == "paid" else "キャンペーン 18 60"
    current = {"body": _listing_html(
        point_status=f'<div class="PCM-epList_status_point">{initial_label}</div>',
        logged_in=True,
    )}
    await _install_listing(browser_page, lambda: current["body"])
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    service = synthetic_discovery_service(catalog, _registry())
    await service.discover(browser_page, _target(), "full")
    source = catalog.find_source("piccoma", "900:103")
    assert source.access_mode == before

    current["body"] = _listing_html(
        point_status='<div class="PCM-epList_status_buy"><span>購入済み</span></div>',
        logged_in=True,
    )
    await service.discover(browser_page, _target(), mode)
    refreshed = catalog.get_source(source.id)
    assert refreshed.access_mode == "owned"
    assert refreshed.access_granted_until is None
    assert catalog.get_item(source.item_id).status == "pending"
    decision = PiccomaSitePolicy().evaluate(
        refreshed, now=datetime.fromisoformat(refreshed.access_checked_at), quota_available=0,
    )
    assert (decision.eligible, decision.access_strategy, decision.reason) == (True, "direct", "owned")
    assert not decision.consumes_quota and decision.quota_resource is None


@pytest.mark.parametrize(
    "wrapper_marker",
    ["PCM-epList_status_waitfree", "PCM-epList_status_unrecognized"],
)
async def test_piccoma_status_markers_on_wrapper_conflict_with_nested_free(
    browser_page, tmp_path: Path, wrapper_marker: str
) -> None:
    await _install_listing(
        browser_page,
        _listing_html(free_wrapper_marker=wrapper_marker),
    )
    catalog = CatalogService(tmp_path / "catalog.sqlite")

    result = await synthetic_discovery_service(catalog, _registry()).discover(
        browser_page, _target(), "full"
    )

    assert result.complete is True
    assert next(
        source for source in catalog.list_sources(site="piccoma")
        if source.external_id == "900:101"
    ).access_mode == "unknown"


async def test_piccoma_full_rediscovery_updates_access_state_and_preserves_completed_item(
    browser_page, tmp_path: Path
) -> None:
    current_html = {"body": _listing_html()}
    await _install_listing(browser_page, lambda: current_html["body"])
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    service = synthetic_discovery_service(catalog, _registry())

    initial = await service.discover(browser_page, _target(), "full")
    assert initial.complete is True
    source = next(
        source for source in catalog.list_sources(site="piccoma")
        if source.external_id == "900:101"
    )
    item_id = source.item_id
    catalog.mark_item_completed(item_id)

    for marker, label, expected_access in (
        ("PCM-epList_status_point js_point", "69", "paid"),
        (
            "PCM-epList_status_waitfree PCM-epList_status_bingefree",
            "",
            "quota",
        ),
        ("PCM-epList_status_waitfree PCM-epList_status_zeroPlus", "", "quota"),
        ("PCM-epList_status_waitfree", "", "quota"),
        ("PCM-epList_status_unknown", "公開終了", "unknown"),
    ):
        current_html["body"] = _listing_html(
            first_marker=marker,
            first_label=label,
        )
        refreshed = await service.discover(browser_page, _target(), "full")

        assert refreshed.complete is True
        refreshed_source = next(
            source for source in catalog.list_sources(site="piccoma")
            if source.external_id == "900:101"
        )
        assert refreshed_source.id == source.id
        assert refreshed_source.access_mode == expected_access
        assert catalog.get_item(item_id).status == "completed"


async def test_piccoma_incremental_refreshes_old_manual_grants_and_clears_stale_grants(
    browser_page, tmp_path: Path
) -> None:
    current_html = {"body": _listing_html(declared_count=6, extra_known_rows=True)}
    await _install_listing(browser_page, lambda: current_html["body"])
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    service = synthetic_discovery_service(catalog, _registry())

    target = _target()
    full_result = await service.discover(browser_page, target, "full")
    assert full_result.complete is True
    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    watchlist.add(
        key=target.key,
        work_key=target.work_key,
        site=target.site,
        url=target.url,
        label=target.label,
    )
    reconciler = ScopeReconciler(watchlist, catalog)
    preview = reconciler.preview(target.work_key)
    assert preview.ready, preview.blockers
    reconciler.apply(preview)
    policies = SitePolicyRegistry()
    policies.register("piccoma", PiccomaSitePolicy)
    # The old row lies beyond the generic five-known-record boundary.
    current_html["body"] = _listing_html(
        first_marker="PCM-epList_status_waitfreeRead",
        first_label="閲覧期限\n残り71時間",
        declared_count=6, extra_known_rows=True,
    )
    result = await service.discover(browser_page, target, "incremental")

    assert result.complete is None
    assert result.stopped_reason == "exhausted"
    assert result.observed_count == 6
    assert [source.external_id for source in catalog.list_sources(site="piccoma")] == [
        "900:106",
        "900:105",
        "900:104",
        "900:103",
        "900:102",
        "900:101",
    ]
    source = catalog.list_sources(site="piccoma")[-1]
    assert source.access_mode == "quota"
    assert source.access_granted_until is not None
    assert datetime.fromisoformat(source.access_granted_until) == (
        datetime.fromisoformat(source.access_checked_at) + timedelta(hours=70)
    )
    plan = BatchPlanner(catalog, policies, watchlist=watchlist).plan(
        site="piccoma", now=datetime.fromisoformat(source.access_checked_at)
    )
    assert [candidate.external_id for candidate in plan.candidates] == [
        "900:102", "900:101"
    ]
    assert [candidate.access_strategy for candidate in plan.candidates] == [
        "quota", "direct"
    ]
    assert plan.candidates[0].consumes_quota is True
    assert plan.candidates[1].consumes_quota is False
    assert catalog.get_item(source.item_id).status == "pending"
    catalog.mark_item_completed(source.item_id)
    current_html["body"] = _listing_html(
        first_marker="PCM-epList_status_waitfree", first_label="",
        declared_count=6, extra_known_rows=True,
    )
    refreshed = await service.discover(browser_page, _target(), "incremental")
    assert refreshed.observed_count == 6
    assert catalog.get_source(source.id).access_granted_until is None
    assert catalog.get_item(source.item_id).status == "completed"


async def test_piccoma_bounded_full_preserves_complete_list_positions(
    browser_page, tmp_path: Path
) -> None:
    await _install_listing(browser_page, _listing_html())
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    target = _target(
        discovery_scope=DiscoveryScope(
            from_url="https://piccoma.com/web/viewer/900/103",
            through_url="https://piccoma.com/web/viewer/900/102",
        )
    )

    result = await synthetic_discovery_service(catalog, _registry()).discover(
        browser_page, target, "full"
    )

    assert result.complete is True
    sources = catalog.list_sources(site="piccoma")
    assert [source.external_id for source in sources] == ["900:103", "900:102"]
    assert [source.display_position for source in sources] == [3, 2]


@pytest.mark.parametrize(
    "html",
    [
        _listing_html(declared_count=5),
        _listing_html(duplicate_last_id=True),
        _listing_html(foreign_last_product_id="901"),
        _listing_html(list_class="PCM-epList PCM-epList_published PCM-list_desc"),
    ],
)
async def test_piccoma_incomplete_listing_never_writes_partial_sources(
    browser_page, tmp_path: Path, html: str
) -> None:
    await _install_listing(browser_page, html)
    catalog = CatalogService(tmp_path / "catalog.sqlite")

    result = await synthetic_discovery_service(catalog, _registry()).discover(
        browser_page, _target(), "full"
    )

    assert result.complete is False
    assert result.observed_count == 0
    assert catalog.list_items() == []
    assert catalog.list_sources() == []
    assert catalog.list_source_targets() == []


async def test_piccoma_cross_product_redirect_fails_before_catalog_writes(
    browser_page, tmp_path: Path
) -> None:
    async def redirect(route) -> None:
        # Expose the foreign final URL without following a 302 outside routing.
        html = _listing_html(product_id="901").replace(
            "<head>",
            "<head><script>history.replaceState(null,'','/web/product/901/episodes');</script>",
            1,
        )
        await route.fulfill(
            body=html,
            content_type="text/html; charset=utf-8",
        )

    await browser_page.route("https://piccoma.com/**", redirect)
    catalog = CatalogService(tmp_path / "catalog.sqlite")

    result = await synthetic_discovery_service(catalog, _registry()).discover(
        browser_page, _target(), "full"
    )

    assert result.complete is False
    assert result.observed_count == 0
    assert catalog.list_items() == []
    assert catalog.list_sources() == []
    assert catalog.list_source_targets() == []


async def test_piccoma_target_must_belong_to_complete_product_listing(
    browser_page, tmp_path: Path
) -> None:
    await _install_listing(browser_page, _listing_html())
    catalog = CatalogService(tmp_path / "catalog.sqlite")

    result = await synthetic_discovery_service(catalog, _registry()).discover(
        browser_page, _target(episode_id="999"), "full"
    )

    assert result.complete is False
    assert result.observed_count == 0
    assert catalog.list_items() == []
    assert catalog.list_sources() == []


@pytest.mark.parametrize(
    "scope",
    [
        DiscoveryScope(from_url="https://example.test/web/viewer/900/103"),
        DiscoveryScope(from_url="https://piccoma.com/web/viewer/901/103"),
        DiscoveryScope(from_url="https://piccoma.com/web/viewer/900/999"),
        DiscoveryScope(
            from_url="https://piccoma.com/web/viewer/900/102",
            through_url="https://piccoma.com/web/viewer/900/103",
        ),
    ],
)
async def test_piccoma_invalid_boundaries_fail_before_catalog_writes(
    browser_page, tmp_path: Path, scope: DiscoveryScope
) -> None:
    await _install_listing(browser_page, _listing_html())
    catalog = CatalogService(tmp_path / "catalog.sqlite")

    result = await synthetic_discovery_service(catalog, _registry()).discover(
        browser_page, _target(discovery_scope=scope), "full"
    )

    assert result.complete is False
    assert result.observed_count == 0
    assert catalog.list_items() == []
    assert catalog.list_sources() == []
    assert catalog.list_source_targets() == []
