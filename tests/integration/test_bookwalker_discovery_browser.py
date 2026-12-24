from __future__ import annotations

from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import pytest

from screenshot_crawler.batch import BatchPlanner
from screenshot_crawler.catalog import CatalogService, ItemInput, SourceInput, WorkInput
from screenshot_crawler.catalog.service import JST
from screenshot_crawler.discovery import (
    DiscoveryAdapterRegistry,
)
from screenshot_crawler.site_adapters.bookwalker import discovery as bookwalker_discovery
from screenshot_crawler.site_adapters.bookwalker.discovery import (
    BookWalkerDiscoveryAdapter,
    BookWalkerListedProduct,
    parse_bookwalker_order,
    parse_bookwalker_product_url,
)
from screenshot_crawler.site_policies import BookWalkerSitePolicy, SitePolicyRegistry
from screenshot_crawler.watchlist import DiscoveryScope, WatchlistTarget
from screenshot_crawler.watchlist.service import WatchlistService
from tests.helpers.acquisition_scope import synthetic_discovery_service

pytestmark = pytest.mark.asyncio(loop_scope="module")


def _listed_product(
    number: int,
    title: str,
    *,
    special: bool = False,
) -> BookWalkerListedProduct:
    external_id = f"00000000-0000-0000-0000-{number:012d}"
    return BookWalkerListedProduct(
        external_id=external_id,
        url=f"https://bookwalker.jp/de{external_id}/",
        title=title,
        special=special,
    )


def _series_listing_html() -> str:
    first_page = """
      <article><a href="/de00000000-0000-0000-0000-000000000003/">作品名3</a></article>
      <article><a href="/de00000000-0000-0000-0000-000000000002/">作品名2</a></article>
      <article><a href="/de00000000-0000-0000-0000-000000000003/">重複作品名3</a></article>
      <button id="next">次へ</button>
    """
    second_page = """
      <article><a href="/de00000000-0000-0000-0000-000000000001/">作品名1</a></article>
      <button id="next" disabled>次へ</button>
    """
    return f"""
      <div id="js-series-list">
        <h1>シリーズ公式タイトル</h1>
        {first_page}
      </div>
      <script>
        document.querySelector('#next').addEventListener('click', () => {{
          document.querySelector('#js-series-list').innerHTML = `{second_page}`;
        }});
      </script>
    """


def _product_html(external_id: str) -> str:
    controls = {
        "00000000-0000-0000-0000-000000000003": '<div id="js-read-check-book-cover-main-button"><a data-action-label="read_purchased" href="/viewer/3">読む</a></div>',
        "00000000-0000-0000-0000-000000000002": '<button data-action-label="subscription_reading">10分まる読み</button>',
        "00000000-0000-0000-0000-000000000001": '<a data-action-label="trial_reading" href="?sample=1">試し読み</a>',
    }
    return f"""
      <h1 class="t-c-product-main-data__title">作品名{int(external_id[-1])}</h1>
      <div class="t-c-product-main-data__authors">作者A</div>
      <div id="js-read-check">{controls[external_id]}</div>
    """


def _uuid(number: int) -> str:
    return f"00000000-0000-0000-0000-{number:012d}"


def _product_url(external_id: str) -> str:
    return f"https://bookwalker.jp/de{external_id}/"


def _listing_html(
    products: list[tuple[str, str, bool]],
    *,
    header: str = "",
    next_button: str = "",
) -> str:
    cards = []
    for external_id, title, special in products:
        marker = '<span data-badge="special">購入特典</span>' if special else ""
        cards.append(
            f'<article><h3>{title}</h3>{marker}'
            f'<a href="/de{external_id}/">{title}</a></article>'
        )
    return (
        f"{header}<div id=\"js-series-list\"><h1>シリーズ公式タイトル</h1>"
        f"{''.join(cards)}{next_button}</div>"
    )


def _current_tile_listing_html(
    products: list[tuple[str, str, bool]],
) -> str:
    cards = []
    for external_id, title, _special in products:
        cards.append(
            f'<li class="m-tile"><div class="m-book-item">'
            f'<a class="m-thumb__image" href="/de{external_id}/"></a>'
            f'<p class="m-book-item__title"><a href="/de{external_id}/">'
            f"{title}</a></p></div></li>"
        )
    return f'<h1>シリーズ公式タイトル</h1><ul class="m-tile-list">{"".join(cards)}</ul>'


def _access_control(
    access_mode: str, *, external_id: str, click_endpoint: bool = False,
) -> str:
    onclick = " onclick=\"fetch('/__reader-click')\"" if click_endpoint else ""
    if access_mode == "owned":
        return f'<div id="js-read-check-book-cover-main-button"><a data-action-label="read_purchased" href="/viewer"{onclick}>読む</a></div>'
    if access_mode == "quota":
        return f'<button data-action-label="read_maruyomi"{onclick}>10分まる読み</button>'
    if access_mode == "free":
        return (f'<a data-action-label="read_free" data-uuid="{external_id}" '
                f'href="{_product_url(external_id)}?sample=2"{onclick}>無料で読む</a>')
    if access_mode == "paid":
        return f'<a data-action-label="trial_reading" href="?sample=1"{onclick}>試し読み</a>'
    if access_mode == "code":
        return (
            f'<a data-action-label="enter_code" '
            f'href="https://member.bookwalker.jp/app/03/products/{external_id}/purchase/confirm"'
            f'{onclick}>コードを入力</a>'
        )
    if access_mode == "reservation":
        return f'<button data-action-label="reserve" data-uuid="{external_id}"{onclick}>予約する</button>'
    if access_mode == "subscription":
        return '<button data-action-label="subscription_reading">読み放題で読む</button>'
    return ""


def _product_page_html(
    external_id: str,
    access_mode: str,
    *,
    title: str | None = None,
    delayed: bool = False,
    click_endpoint: bool = False,
    header: str = "",
) -> str:
    control = _access_control(
        access_mode, external_id=external_id, click_endpoint=click_endpoint,
    )
    initial = "" if delayed else control
    delayed_script = (
        f"<script>setTimeout(() => document.querySelector('#js-read-check').innerHTML = "
        f"{control!r}, 300);</script>"
        if delayed
        else ""
    )
    return f"""{header}
      <h1 class="t-c-product-main-data__title">{title or f"作品名 {external_id[-2:]}"}</h1>
      <div class="t-c-product-main-data__authors">作者A</div>
      <div id="js-read-check">{initial}</div>
      {delayed_script}
    """


def _trial_to_maruyomi_product_html(external_id: str) -> str:
    return f"""
      <h1 class="t-c-product-main-data__title">作品名 {external_id[-2:]}</h1>
      <div class="t-c-product-main-data__authors">作者A</div>
      <div id="js-read-check">
        <a data-action-label="trial_reading" data-uuid="{external_id}">
          試し読み
        </a>
      </div>
      <script>
        setTimeout(() => document.querySelector('#js-read-check').innerHTML =
          '<button data-action-label="read_maruyomi">まる読み10分</button>', 50);
      </script>
    """


async def _install_route(
    page,
    products: list[tuple[str, str, bool]],
    access_modes: dict[str, str],
    *,
    listing_header: str = "",
    listing_next: str = "",
    product_titles: dict[str, str] | None = None,
    delayed_ids: set[str] | None = None,
    click_endpoint_counter: list[int] | None = None,
    product_observed_ids: list[str] | None = None,
    redirect: dict[str, str] | None = None,
    product_header: str = "",
) -> None:
    product_titles = product_titles or {}
    delayed_ids = delayed_ids or set()
    redirect = redirect or {}

    async def fulfill(route) -> None:
        path = urlparse(route.request.url).path
        if path.startswith("/series/"):
            body = _listing_html(
                products,
                header=listing_header,
                next_button=listing_next,
            )
            await route.fulfill(body=body, content_type="text/html; charset=utf-8")
            return
        if path == "/__reader-click":
            if click_endpoint_counter is not None:
                click_endpoint_counter[0] += 1
            await route.fulfill(body="ok")
            return
        product = parse_bookwalker_product_url(route.request.url)
        if product is None:
            await route.fulfill(status=404, body="not found")
            return
        if product_observed_ids is not None:
            product_observed_ids.append(product.external_id)
        if product.external_id in redirect:
            await route.fulfill(
                status=302,
                headers={"location": _product_url(redirect[product.external_id])},
            )
            return
        body = _product_page_html(
            product.external_id,
            access_modes[product.external_id],
            title=product_titles.get(product.external_id),
            delayed=product.external_id in delayed_ids,
            click_endpoint=click_endpoint_counter is not None,
            header=product_header,
        )
        await route.fulfill(body=body, content_type="text/html; charset=utf-8")

    await page.route("https://bookwalker.jp/**", fulfill)


async def _run_service(page, tmp_path: Path, target: WatchlistTarget, mode: str):
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("bookwalker", BookWalkerDiscoveryAdapter)
    result = await synthetic_discovery_service(catalog, registry).discover(page, target, mode)
    return result, catalog


@pytest.mark.parametrize("access_mode", ["owned", "free"])
async def test_bookwalker_full_discovery_reaches_nonconsuming_direct_batch_candidate(
    browser_page,
    tmp_path: Path,
    access_mode: str,
) -> None:
    product = _uuid(16)
    target = _series_target()
    await _install_route(
        browser_page,
        [(product, "菴懷刀蜷・#16", False)],
        {product: access_mode},
    )

    result, catalog = await _run_service(browser_page, tmp_path, target, "full")

    assert result.complete is True
    source = catalog.get_source_by_external_id("bookwalker", product)
    assert source.access_mode == access_mode
    source_target = catalog.find_source_target(source.id, "web", "default")
    assert source_target is not None
    assert source_target.locator == _product_url(product)

    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    watchlist.add(
        key=target.key,
        work_key=target.work_key,
        site=target.site,
        url=target.url,
        label=target.label,
    )
    policies = SitePolicyRegistry()
    policies.register("bookwalker", BookWalkerSitePolicy)
    planner = BatchPlanner(catalog, policies, watchlist=watchlist)
    plan = planner.plan(
        site="bookwalker",
        now=datetime(2026, 9, 20, 12, 0, tzinfo=JST),
    )

    assert len(plan.candidates) == 1
    candidate = plan.candidates[0]
    assert candidate.access_mode == access_mode
    assert candidate.access_strategy == "direct"
    assert candidate.consumes_quota is False
    assert candidate.locator == _product_url(product)


async def test_free_edition_scope_and_expiry_keep_regular_item_separate(browser_page, tmp_path):
    free, regular = _uuid(2), _uuid(1)
    clicks = [0]
    modes = {free: "free", regular: "quota"}
    await _install_route(
        browser_page, [(free, "【期間限定 無料お試し版】作品名 1", False),
                       (regular, "作品名 1", False)], modes,
        click_endpoint_counter=clicks,
    )
    # Discover both first to prove identical volume numbers do not merge Items.
    target = _series_target()
    result, catalog = await _run_service(browser_page, tmp_path, target, "full")
    assert result.complete
    free_source = catalog.get_source_by_external_id("bookwalker", free)
    regular_source = catalog.get_source_by_external_id("bookwalker", regular)
    assert free_source.item_id != regular_source.item_id
    bounded = _series_target(discovery_scope=DiscoveryScope(
        from_url=_product_url(free), through_url=_product_url(free),
    ))
    registry = DiscoveryAdapterRegistry()
    registry.register("bookwalker", BookWalkerDiscoveryAdapter)
    service = synthetic_discovery_service(catalog, registry)
    assert (await service.discover(browser_page, bounded, "full")).complete
    assert catalog.get_source(free_source.id).acquisition_enabled
    assert not catalog.get_source(regular_source.id).acquisition_enabled
    # A free source is reobserved rather than used as an incremental stable boundary.
    modes[free] = "paid"
    refreshed = await service.discover(browser_page, bounded, "incremental")
    assert refreshed.stopped_reason == "exhausted"
    assert refreshed.observed_count == 1
    assert catalog.get_source(free_source.id).access_mode == "paid"
    assert catalog.get_item(regular_source.item_id).status == "pending"
    assert clicks == [0]


def _seed_source(
    catalog: CatalogService,
    target: WatchlistTarget,
    external_id: str,
    access_mode: str,
    *,
    title: str | None = None,
) -> None:
    work = catalog.find_work(target.work_key)
    if work is None:
        work = catalog.create_work(WorkInput(work_key=target.work_key, title=target.label))
    item = catalog.create_item(
        ItemInput(item_title=title or external_id),
        work_id=work.id,
    )
    catalog.create_source(
        SourceInput(
            site=target.site,
            external_id=external_id,
            discovery_key=target.key,
            access_mode=access_mode,
        ),
        item_id=item.id,
    )


async def test_bookwalker_full_reconciles_first_volume_after_later_release(
    browser_page,
    tmp_path: Path,
) -> None:
    first = _uuid(1)
    second = _uuid(2)
    products = [(first, "作品名", False)]
    access_modes = {first: "paid", second: "paid"}

    async def fulfill(route) -> None:
        if "/series/123/list/" in route.request.url:
            cards = "".join(
                f'<article><h3>{title}</h3><a href="/de{external_id}/">{title}</a></article>'
                for external_id, title, _special in products
            )
            body = f'<div id="js-series-list"><h1>作品名</h1>{cards}</div>'
        else:
            product = parse_bookwalker_product_url(route.request.url)
            assert product is not None
            title = next(
                title
                for external_id, title, _special in products
                if external_id == product.external_id
            )
            body = _product_page_html(
                product.external_id,
                access_modes[product.external_id],
                title=title,
            )
        await route.fulfill(body=body, content_type="text/html; charset=utf-8")

    await browser_page.route("https://bookwalker.jp/**", fulfill)
    target = WatchlistTarget(
        key="series-one",
        work_key="series-work",
        site="bookwalker",
        url="https://bookwalker.jp/series/123/list/",
        label="独自label",
    )

    first_result, first_catalog = await _run_service(
        browser_page, tmp_path, target, "full"
    )
    first_source = first_catalog.get_source_by_external_id("bookwalker", first)
    first_item = first_catalog.get_item(first_source.item_id)
    assert first_result.complete is True
    assert first_item.order_key is None
    assert first_catalog.get_work(first_item.work_id).title == "独自label"

    products[:] = [
        (second, "作品名2", False),
        (first, "作品名", False),
    ]
    second_result, second_catalog = await _run_service(
        browser_page, tmp_path, target, "full"
    )

    first_source_after = second_catalog.get_source_by_external_id("bookwalker", first)
    second_source = second_catalog.get_source_by_external_id("bookwalker", second)
    first_item_after = second_catalog.get_item(first_source_after.item_id)
    second_item = second_catalog.get_item(second_source.item_id)
    assert second_result.complete is True
    assert first_source_after.item_id == first_source.item_id
    assert first_item_after.order_key == "1"
    assert first_item_after.order_label == parse_bookwalker_order("作品名1")[1]
    assert second_item.order_key == "2"


async def test_bookwalker_discovery_scans_series_pages_and_product_controls(
    browser_page,
    tmp_path: Path,
) -> None:
    async def fulfill(route) -> None:
        url = route.request.url
        if "/series/123/list/" in url:
            body = _series_listing_html()
        else:
            external_id = url.split("/de", 1)[1].split("/", 1)[0]
            body = _product_html(external_id)
        await route.fulfill(body=body, content_type="text/html; charset=utf-8")

    await browser_page.route("https://bookwalker.jp/**", fulfill)
    target = WatchlistTarget(
        key="series-one",
        work_key="series-work",
        site="bookwalker",
        url="https://bookwalker.jp/series/123/list/",
        label="表示用シリーズ名",
    )
    adapter = BookWalkerDiscoveryAdapter()
    records = [record async for record in adapter.iter_records(browser_page, target, "full")]

    assert [item.source.external_id for item in records] == [
        "00000000-0000-0000-0000-000000000003",
        "00000000-0000-0000-0000-000000000002",
        "00000000-0000-0000-0000-000000000001",
    ]
    assert [item.source.access_mode for item in records] == ["owned", "quota", "paid"]
    assert all(item.item.canonical_title == "表示用シリーズ名" for item in records)
    assert all(item.item.author == "作者A" for item in records)

    catalog = CatalogService(tmp_path / "catalog.sqlite")
    assert catalog.list_sources() == []


@pytest.mark.parametrize('layout', ['tile', 'current'])
async def test_bookwalker_discovery_supports_current_tile_listing_dom(
    browser_page, layout,
) -> None:
    products = [
        (_uuid(3), "作品名 #3", False),
        (_uuid(2), "【購入特典】作品名 #2", True),
        (_uuid(1), "作品名 #1", False),
    ]

    async def fulfill(route) -> None:
        if "/series/123/list/" in route.request.url:
            body = _current_tile_listing_html(products)
            if layout == 'current':
                cards = ''.join(
                    f'<div class="t-c-grid-shelf__item"><article class="t-c-tile-card">'
                    f'<h3><a href="/de{identity}/">{title}</a></h3></article></div>'
                    for identity, title, _ in products
                )
                body = f'<section class="t-c-list-main"><h1>シリーズ公式タイトル</h1>' \
                    f'<div id="js-list-main-content"><div class="t-c-list-main-content">' \
                    f'<div class="t-c-grid-shelf">{cards}</div></div></div></section>'
        else:
            external_id = route.request.url.split("/de", 1)[1].split("/", 1)[0]
            body = _product_html(external_id)
        await route.fulfill(body=body, content_type="text/html; charset=utf-8")

    await browser_page.route("https://bookwalker.jp/**", fulfill)
    records = [
        record async for record in BookWalkerDiscoveryAdapter().iter_records(
            browser_page, _series_target(), "full"
        )
    ]

    assert [item.source.external_id for item in records] == [
        _uuid(3),
        _uuid(2),
        _uuid(1),
    ]
    assert records[0].item.order_key == "3"
    assert records[1].item.order_key is None
    assert records[2].item.order_key == "1"


def _series_target(
    key: str = "series-one",
    *,
    discovery_scope: DiscoveryScope | None = None,
) -> WatchlistTarget:
    return WatchlistTarget(
        key=key,
        work_key="series-work",
        site="bookwalker",
        url="https://bookwalker.jp/series/123/list/",
        label="表示用シリーズ名",
        discovery_scope=discovery_scope,
    )


async def test_bookwalker_logged_out_series_stops_before_first_record(
    browser_page,
    tmp_path: Path,
) -> None:
    product = _uuid(16)
    await _install_route(
        browser_page,
        [(product, "作品名 #16", False)],
        {product: "paid"},
        listing_header='<header><a href="/login">ログイン</a></header>',
    )

    result, catalog = await _run_service(
        browser_page, tmp_path, _series_target(), "full"
    )

    assert result.stopped_reason == "incomplete"
    assert result.observed_count == 0
    assert catalog.list_sources() == []


async def test_bookwalker_logged_out_product_stops_before_upsert(
    browser_page,
    tmp_path: Path,
) -> None:
    product = _uuid(16)
    await _install_route(
        browser_page,
        [(product, "作品名 #16", False)],
        {product: "paid"},
        product_header='<header><a href="/login">ログイン</a></header>',
    )

    result, catalog = await _run_service(
        browser_page, tmp_path, _series_target(), "full"
    )

    assert result.stopped_reason == "incomplete"
    assert result.observed_count == 0
    assert catalog.list_sources() == []


async def test_bookwalker_delayed_control_is_observed_before_classification(
    browser_page,
    tmp_path: Path,
) -> None:
    product = _uuid(16)
    await _install_route(
        browser_page,
        [(product, "作品名 #16", False)],
        {product: "quota"},
        delayed_ids={product},
    )

    result, catalog = await _run_service(
        browser_page, tmp_path, _series_target(), "full"
    )

    assert result.complete is True
    assert catalog.get_source_by_external_id("bookwalker", product).access_mode == "quota"


async def test_bookwalker_trial_waits_for_later_maruyomi_control(
    browser_page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bookwalker_discovery, "PRODUCT_CONTROL_WAIT_TIMEOUT_MS", 1_000)
    product = _uuid(16)

    async def fulfill(route) -> None:
        if "/series/123/list/" in route.request.url:
            body = _listing_html([(product, "作品名 #16", False)])
        else:
            body = _trial_to_maruyomi_product_html(product)
        await route.fulfill(body=body, content_type="text/html; charset=utf-8")

    await browser_page.route("https://bookwalker.jp/**", fulfill)
    result, catalog = await _run_service(
        browser_page, tmp_path, _series_target(), "full"
    )

    assert result.complete is True
    assert catalog.get_source_by_external_id("bookwalker", product).access_mode == "quota"


async def test_bookwalker_no_control_product_is_unknown_not_incomplete(
    browser_page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bookwalker_discovery, "PRODUCT_CONTROL_WAIT_TIMEOUT_MS", 200)
    product = _uuid(16)
    await _install_route(
        browser_page,
        [(product, "購入特典", True)],
        {product: "unknown"},
    )

    result, catalog = await _run_service(
        browser_page, tmp_path, _series_target(), "full"
    )

    assert result.complete is True
    assert catalog.get_source_by_external_id("bookwalker", product).access_mode == "unknown"


async def test_bookwalker_related_trial_is_not_product_access_control(
    browser_page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bookwalker_discovery, "PRODUCT_CONTROL_WAIT_TIMEOUT_MS", 200)
    product = _uuid(16)
    related = _uuid(17)

    async def fulfill(route) -> None:
        if "/series/123/list/" in route.request.url:
            body = _listing_html([(product, "作品名 #16", False)])
        else:
            body = f"""
              <h1 class="t-c-product-main-data__title">作品名16</h1>
              <div class="t-c-product-main-data__authors">作者A</div>
              <div id="js-read-check"></div>
              <div id="js-series-list">
                <a data-action-label="trial_reading" data-uuid="{related}">試し読み</a>
              </div>
            """
        await route.fulfill(body=body, content_type="text/html; charset=utf-8")

    await browser_page.route("https://bookwalker.jp/**", fulfill)
    result, catalog = await _run_service(
        browser_page, tmp_path, _series_target(), "full"
    )

    assert result.complete is True
    assert catalog.get_source_by_external_id("bookwalker", product).access_mode == "unknown"


async def test_bookwalker_product_uuid_redirect_mismatch_is_incomplete(
    browser_page,
    tmp_path: Path,
) -> None:
    requested = _uuid(16)
    redirected = _uuid(17)
    await _install_route(
        browser_page,
        [(requested, "作品名 #16", False)],
        {requested: "paid", redirected: "paid"},
        redirect={requested: redirected},
    )

    result, catalog = await _run_service(
        browser_page, tmp_path, _series_target(), "full"
    )

    assert result.stopped_reason == "incomplete"
    assert catalog.list_sources() == []


@pytest.mark.parametrize(("access_mode", "expected"), [("paid", "unknown"), ("code", "paid"), ("owned", "owned")])
async def test_bookwalker_special_card_does_not_use_hash_number_as_order_and_never_clicks(
    browser_page,
    access_mode: str,
    expected: str,
) -> None:
    normal = _uuid(16)
    special = _uuid(99)
    clicks = [0]
    await _install_route(
        browser_page,
        [
            (normal, "作品名 #16 サブタイトル", False),
            (special, "〖購入特典〗『作品名 #16 サブタイトル』BOOK☆WALKER限定", False),
        ],
        {normal: "paid", special: access_mode},
        click_endpoint_counter=clicks,
    )

    records = [
        record
        async for record in BookWalkerDiscoveryAdapter().iter_records(
            browser_page, _series_target(), "full"
        )
    ]

    assert records[0].item.order_key == "16"
    assert records[0].item.order_label == "第16巻"
    assert records[1].item.order_key is None
    assert "#16" in (records[1].item.order_label or "")
    assert records[1].source.access_mode == expected
    assert clicks[0] == 0


@pytest.mark.parametrize(
    ("control_kind", "placement", "expected", "order_key"),
    [
        ("code", "main", "paid", None),
        ("code", "related", "unknown", "16"),
        ("code", "different_product", "unknown", "16"),
        ("code", "hidden", "unknown", "16"),
        ("code", "different_host", "unknown", "16"),
        ("reservation", "main", "paid", "16"),
        ("reservation", "related", "unknown", "16"),
        ("reservation", "different_product", "unknown", "16"),
        ("reservation", "hidden", "unknown", "16"),
        ("reservation", "series_reserve", "unknown", "16"),
    ],
)
async def test_bookwalker_paid_action_scope_and_product_identity(
    browser_page, monkeypatch: pytest.MonkeyPatch,
    control_kind: str, placement: str, expected: str, order_key: str | None,
) -> None:
    monkeypatch.setattr(bookwalker_discovery, "PRODUCT_CONTROL_WAIT_TIMEOUT_MS", 200)
    monkeypatch.setattr(bookwalker_discovery, "PRODUCT_CONTROL_SETTLE_TIMEOUT_MS", 50)
    product = _uuid(16)
    code = _access_control(
        control_kind, external_id=_uuid(15) if placement == "different_product" else product,
    )
    if placement == "different_host":
        code = code.replace("member.bookwalker.jp", "example.test")
    if placement == "hidden":
        code = f'<div style="display:none">{code}</div>'
    if placement == "series_reserve":
        code = code.replace('data-action-label="reserve"', 'data-action-label="series_reserve"')

    async def fulfill(route) -> None:
        if "/series/" in route.request.url:
            body = _listing_html([(product, "作品名 #16", False)])
        else:
            body = _product_page_html(product, "unknown")
            if placement == "related":
                body += f'<article class="related">{code}</article>'
            else:
                body = body.replace('<div id="js-read-check"></div>', f'<div id="js-read-check">{code}</div>')
        await route.fulfill(body=body, content_type="text/html; charset=utf-8")

    await browser_page.route("https://bookwalker.jp/**", fulfill)
    records = [record async for record in BookWalkerDiscoveryAdapter().iter_records(
        browser_page, _series_target(), "full",
    )]
    assert records[0].source.access_mode == expected
    assert records[0].item.order_key == order_key


@pytest.mark.parametrize("initial_access", ["code", "reservation"])
async def test_bookwalker_paid_action_settles_before_delayed_owned_control(
    browser_page, initial_access: str,
) -> None:
    product = _uuid(16)

    async def fulfill(route) -> None:
        if "/series/" in route.request.url:
            body = _listing_html([(product, "【購入特典】作品名 #16", True)])
        else:
            body = _product_page_html(product, initial_access)
            owned = _access_control("owned", external_id=product)
            body += (
                "<script>setTimeout(() => document.querySelector('#js-read-check').innerHTML = "
                f"{owned!r}, 150);</script>"
            )
        await route.fulfill(body=body, content_type="text/html; charset=utf-8")

    await browser_page.route("https://bookwalker.jp/**", fulfill)
    records = [record async for record in BookWalkerDiscoveryAdapter().iter_records(
        browser_page, _series_target(), "full",
    )]
    assert records[0].source.access_mode == "owned"
    assert records[0].item.order_key is None


async def test_bookwalker_full_refreshes_existing_unknown_bonuses_without_resetting_items(
    browser_page, tmp_path: Path,
) -> None:
    target = _series_target()
    locked, owned = _uuid(18), _uuid(14)
    products = [(locked, "【購入特典】作品名 #8", True), (owned, "【購入特典】作品名 #4", True)]
    clicks = [0]
    await _install_route(
        browser_page, products, {locked: "code", owned: "owned"},
        product_titles={identity: title for identity, title, _ in products},
        click_endpoint_counter=clicks,
    )
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    for identity in (locked, owned):
        _seed_source(catalog, target, identity, "unknown")
    before = {s.external_id: s for s in catalog.list_sources()}
    completed = catalog.mark_item_completed(before[owned].item_id)
    registry = DiscoveryAdapterRegistry()
    registry.register("bookwalker", BookWalkerDiscoveryAdapter)
    result = await synthetic_discovery_service(catalog, registry).discover(browser_page, target, "full")

    assert result.complete is True
    after = {s.external_id: s for s in catalog.list_sources()}
    assert {identity: s.id for identity, s in after.items()} == {identity: s.id for identity, s in before.items()}
    assert {identity: s.access_mode for identity, s in after.items()} == {locked: "paid", owned: "owned"}
    assert catalog.get_item(after[locked].item_id).status == "pending"
    assert catalog.get_item(after[owned].item_id).status == "completed"
    assert catalog.get_item(after[owned].item_id).completed_at == completed.completed_at
    assert all(catalog.get_item(s.item_id).order_key is None for s in after.values())
    assert not any(s.access_mode == "unknown" for s in after.values())
    assert clicks[0] == 0


@pytest.mark.parametrize("final_access", ["quota", "owned"])
@pytest.mark.parametrize("mode", ["full", "incremental"])
async def test_bookwalker_preorder_refreshes_rights_only_after_new_discovery(
    browser_page, tmp_path: Path, final_access: str, mode: str,
) -> None:
    product = _uuid(10)
    target = _series_target()
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _seed_source(catalog, target, product, "unknown")
    original = catalog.get_source_by_external_id("bookwalker", product)
    registry = DiscoveryAdapterRegistry()
    registry.register("bookwalker", BookWalkerDiscoveryAdapter)
    service = synthetic_discovery_service(catalog, registry)
    clicks = [0]
    for observed, expected in (("reservation", "paid"), ("paid", "paid"), (final_access, final_access)):
        await _install_route(
            browser_page, [(product, "作品名 #10", False)], {product: observed},
            click_endpoint_counter=clicks,
        )
        result = await service.discover(browser_page, target, mode)
        source = catalog.get_source_by_external_id("bookwalker", product)
        item = catalog.get_item(source.item_id)
        assert result.error is None
        assert result.complete is (True if mode == "full" else None)
        assert source.id == original.id and source.item_id == original.item_id
        assert source.access_mode == expected
        assert source.quota_started_at is None
        assert item.status == "pending"
        assert item.order_key == "10"
    assert clicks[0] == 0


@pytest.mark.parametrize(
    ("scope", "expected"),
    [
        (
            DiscoveryScope(
                from_url=_product_url(_uuid(15)),
                through_url=_product_url(_uuid(13)),
            ),
            [_uuid(15), _uuid(14), _uuid(13)],
        ),
        (
            DiscoveryScope(from_url=_product_url(_uuid(14))),
            [_uuid(14), _uuid(13)],
        ),
        (
            DiscoveryScope(through_url=_product_url(_uuid(14))),
            [_uuid(16), _uuid(15), _uuid(14)],
        ),
        (
            DiscoveryScope(
                from_url=_product_url(_uuid(15)),
                through_url=_product_url(_uuid(15)),
            ),
            [_uuid(15)],
        ),
    ],
)
async def test_bookwalker_bounded_scope_selects_inclusive_listing_range(
    browser_page,
    tmp_path: Path,
    scope: DiscoveryScope,
    expected: list[str],
) -> None:
    products = [
        (_uuid(number), f"作品名 #{number}", False)
        for number in (16, 15, 14, 13)
    ]
    observed_ids: list[str] = []
    await _install_route(
        browser_page,
        products,
        {external_id: "paid" for external_id, _title, _special in products},
        product_observed_ids=observed_ids,
    )

    result, catalog = await _run_service(
        browser_page,
        tmp_path,
        _series_target(discovery_scope=scope),
        "full",
    )

    assert result.complete is True
    assert observed_ids == expected
    assert [
        source.external_id for source in catalog.list_sources(site="bookwalker")
    ] == expected


@pytest.mark.parametrize(("bonus_access", "expected"), [("paid", "unknown"), ("code", "paid"), ("owned", "owned")])
async def test_bookwalker_bounded_scope_preserves_special_product_semantics(
    browser_page,
    tmp_path: Path,
    bonus_access: str,
    expected: str,
) -> None:
    products = [
        (_uuid(16), "作品名 #16", False),
        (_uuid(15), "【購入特典】作品名 #16", True),
        (_uuid(14), "作品名 #14", False),
    ]
    observed_ids: list[str] = []
    await _install_route(
        browser_page,
        products,
        {_uuid(16): "paid", _uuid(15): bonus_access, _uuid(14): "paid"},
        product_observed_ids=observed_ids,
    )

    result, catalog = await _run_service(
        browser_page,
        tmp_path,
        _series_target(
            discovery_scope=DiscoveryScope(
                from_url=_product_url(_uuid(16)),
                through_url=_product_url(_uuid(14)),
            )
        ),
        "full",
    )

    special_source = catalog.get_source_by_external_id("bookwalker", _uuid(15))
    special_item = catalog.get_item(special_source.item_id)
    assert result.complete is True
    assert observed_ids == [_uuid(16), _uuid(15), _uuid(14)]
    assert special_source.access_mode == expected
    assert special_item.order_key is None


@pytest.mark.parametrize(
    "scope",
    [
        DiscoveryScope(from_url="https://example.test/de00000000-0000-0000-0000-000000000015/"),
        DiscoveryScope(through_url="https://bookwalker.jp/series/999/list/"),
        DiscoveryScope(from_url=_product_url(_uuid(99))),
        DiscoveryScope(
            from_url=_product_url(_uuid(14)),
            through_url=_product_url(_uuid(16)),
        ),
    ],
)
async def test_bookwalker_invalid_bounded_scope_fails_before_product_observation(
    browser_page,
    tmp_path: Path,
    scope: DiscoveryScope,
) -> None:
    products = [
        (_uuid(number), f"作品名 #{number}", False)
        for number in (16, 15, 14)
    ]
    observed_ids: list[str] = []
    await _install_route(
        browser_page,
        products,
        {external_id: "paid" for external_id, _title, _special in products},
        product_observed_ids=observed_ids,
    )

    result, catalog = await _run_service(
        browser_page,
        tmp_path,
        _series_target(discovery_scope=scope),
        "full",
    )

    assert result.complete is False
    assert result.stopped_reason == "incomplete"
    assert result.observed_count == 0
    assert observed_ids == []
    assert catalog.list_sources() == []


async def test_bookwalker_bounded_scope_keeps_full_listing_first_volume_context(
    browser_page,
    tmp_path: Path,
) -> None:
    first = _uuid(1)
    second = _uuid(2)
    products = [
        (second, "Series #2", False),
        (first, "Series", False),
    ]

    async def fulfill(route) -> None:
        if "/series/123/list/" in route.request.url:
            cards = "".join(
                f'<article><h3>{title}</h3><a href="/de{external_id}/">{title}</a></article>'
                for external_id, title, _special in products
            )
            body = f'<div id="js-series-list"><h1>Series</h1>{cards}</div>'
        else:
            product = parse_bookwalker_product_url(route.request.url)
            assert product is not None
            body = _product_page_html(product.external_id, "paid")
        await route.fulfill(body=body, content_type="text/html; charset=utf-8")

    await browser_page.route("https://bookwalker.jp/**", fulfill)
    result, catalog = await _run_service(
        browser_page,
        tmp_path,
        _series_target(
            discovery_scope=DiscoveryScope(
                from_url=_product_url(first),
                through_url=_product_url(first),
            )
        ),
        "full",
    )

    source = catalog.get_source_by_external_id("bookwalker", first)
    item = catalog.get_item(source.item_id)
    assert result.complete is True
    assert item.order_key == "1"


@pytest.mark.parametrize(
    ("initial", "observed"),
    [
        ({"16": "paid", "15": "paid", "14": "quota"}, {"16": "paid", "15": "paid", "14": "quota"}),
        ({"16": "paid", "15": "paid", "14": "quota"}, {"16": "paid", "15": "quota", "14": "quota"}),
        ({"14": "quota"}, {"16": "quota", "15": "paid", "14": "quota"}),
        ({"16": "owned", "15": "paid"}, {"16": "owned", "15": "paid"}),
    ],
)
async def test_bookwalker_incremental_stable_boundary_via_service(
    browser_page,
    tmp_path: Path,
    initial: dict[str, str],
    observed: dict[str, str],
) -> None:
    products = [(_uuid(int(number)), f"作品名 #{number}", False) for number in ("16", "15", "14")]
    await _install_route(
        browser_page,
        products,
        {_uuid(int(number)): mode for number, mode in observed.items()},
    )
    target = _series_target()
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    for number, mode in initial.items():
        _seed_source(catalog, target, _uuid(int(number)), mode)
    registry = DiscoveryAdapterRegistry()
    registry.register("bookwalker", BookWalkerDiscoveryAdapter)

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, target, "incremental"
    )

    assert result.stopped_reason == "stable_boundary"
    assert result.observed_count == (3 if "14" in initial else 1)
    if "15" in initial and initial["15"] == "paid" and observed["15"] == "quota":
        assert catalog.get_source_by_external_id("bookwalker", _uuid(15)).access_mode == "quota"


async def test_bookwalker_bounded_incremental_keeps_existing_stable_boundary_hook(
    browser_page,
    tmp_path: Path,
) -> None:
    products = [
        (_uuid(number), f"作品名 #{number}", False)
        for number in (16, 15, 14)
    ]
    observed_ids: list[str] = []
    await _install_route(
        browser_page,
        products,
        {external_id: "paid" for external_id, _title, _special in products},
        product_observed_ids=observed_ids,
    )
    target = _series_target(
        discovery_scope=DiscoveryScope(
            from_url=_product_url(_uuid(16)),
            through_url=_product_url(_uuid(14)),
        )
    )
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _seed_source(catalog, target, _uuid(15), "quota")
    registry = DiscoveryAdapterRegistry()
    registry.register("bookwalker", BookWalkerDiscoveryAdapter)

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, target, "incremental"
    )

    assert result.stopped_reason == "stable_boundary"
    assert result.observed_count == 2
    assert observed_ids == [_uuid(16), _uuid(15)]
    assert catalog.find_source("bookwalker", _uuid(14)) is None


async def test_bookwalker_scope_conflict_is_incomplete_without_catalog_mutation(
    browser_page,
    tmp_path: Path,
) -> None:
    product = _uuid(16)
    await _install_route(
        browser_page,
        [(product, "作品名 #16", False)],
        {product: "paid"},
    )
    target = _series_target("new-series")
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work = catalog.create_work(WorkInput(work_key="series-work", title="旧タイトル"))
    old_item = catalog.create_item(ItemInput(item_title="旧タイトル"), work_id=work.id)
    old_source = catalog.create_source(
        SourceInput(
            site="bookwalker",
            external_id=product,
            discovery_key="old-series",
            access_mode="quota",
        ),
        item_id=old_item.id,
    )
    registry = DiscoveryAdapterRegistry()
    registry.register("bookwalker", BookWalkerDiscoveryAdapter)

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, target, "full"
    )

    source = catalog.get_source(old_source.id)
    item = catalog.get_item(old_item.id)
    assert result.stopped_reason == "incomplete"
    assert source.discovery_key == "old-series"
    assert source.access_mode == "quota"
    assert catalog.get_work(item.work_id).title == "旧タイトル"


async def test_bookwalker_full_clean_exhaustion_reconciles_missing_source(
    browser_page,
    tmp_path: Path,
) -> None:
    observed_ids = [_uuid(number) for number in (16, 15, 14)]
    await _install_route(
        browser_page,
        [(external_id, f"作品名 #{number}", False) for number, external_id in zip((16, 15, 14), observed_ids)],
        {external_id: "paid" for external_id in observed_ids},
    )
    target = _series_target()
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    for number in (16, 15, 14, 13):
        _seed_source(catalog, target, _uuid(number), "paid")
    registry = DiscoveryAdapterRegistry()
    registry.register("bookwalker", BookWalkerDiscoveryAdapter)

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, target, "full"
    )

    assert result.complete is True
    assert catalog.get_source_by_external_id("bookwalker", _uuid(13)).available is False


async def test_bookwalker_full_incomplete_keeps_missing_source_available(
    browser_page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bookwalker_discovery, "WAIT_TIMEOUT_MS", 200)
    observed = _uuid(16)
    await _install_route(
        browser_page,
        [(observed, "作品名 #16", False)],
        {observed: "paid"},
        listing_next='<button id="next">次へ</button>',
    )
    target = _series_target()
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    _seed_source(catalog, target, _uuid(13), "paid")
    registry = DiscoveryAdapterRegistry()
    registry.register("bookwalker", BookWalkerDiscoveryAdapter)

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, target, "full"
    )

    assert result.complete is False
    assert result.stopped_reason == "incomplete"
    assert catalog.get_source_by_external_id("bookwalker", _uuid(13)).available is True
