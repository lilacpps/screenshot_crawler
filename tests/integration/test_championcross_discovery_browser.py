from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from screenshot_crawler.catalog import (
    CatalogService,
    ItemInput,
    SourceInput,
    SourceTargetInput,
    WorkInput,
)
from screenshot_crawler.discovery.models import DiscoverySourceSnapshot
from screenshot_crawler.discovery.registry import DiscoveryAdapterRegistry
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.site_adapters.championcross import ChampioncrossDiscoveryAdapter
from screenshot_crawler.site_adapters.championcross import discovery as championcross_discovery
from screenshot_crawler.watchlist import DiscoveryScope, WatchlistTarget
from tests.helpers.acquisition_scope import synthetic_discovery_service

pytestmark = pytest.mark.asyncio(loop_scope="module")

BASE = "https://championcross.jp"
WORK_ID = "e1aa05ff39ede"
TOTAL = 32
STORE_CELL = '''<div class="series-eplist-store-item">
  <a class="series-eplist-store-item-link" href="/store_items/123">
    <div class="series-eplist-store-item-img-wrap"><img alt="Synthetic volume"></div>
    <p class="series-eplist-store-item-text" data-e2e="eliVolTitle">1巻</p>
  </a></div>'''


def _episode_id(position: int) -> str:
    return f"{position:013x}"


def _row(
    position: int, *, label: str | None = None, access_drift: str | None = None
) -> str:
    default = {1: "無料", 2: "今なら無料", 3: "quota", 4: "paid", 5: "member"}.get(position, "無料")
    observed = default if label is None else label
    if observed == "無料":
        access = '<span class="series-eplist-item-access-text mode-free" data-e2e="eliFreeBadge">無料</span>'
    elif observed in {"今なら無料", "member"}:
        marker = "eliMemFreeBadge" if observed == "member" else "eliFreeBadge"
        access = f'<span class="series-eplist-item-access-text mode-free" data-e2e="{marker}">今なら無料</span>'
    elif observed == "quota":
        access = '<svg class="series-eplist-item-access-icon" data-e2e="eliWfIcon"></svg><svg class="series-eplist-item-access-icon" data-e2e="eliIfIcon"></svg>'
    elif observed.startswith("rent:"):
        countdown = observed.removeprefix("rent:")
        access = f'<span class="series-eplist-item-access-text" data-e2e="eliRentStat">レンタル中<br>閲覧期限<br>{countdown}</span>'
    elif observed == "paid":
        access = '<div class="series-eplist-item-access-paid"><span class="series-eplist-item-access-paid-item" data-e2e="eliPrice">80<img data-e2e="eliCoinIcon" alt="コイン"></span></div>'
    else:
        access = ""
    if access_drift == "extra_text":
        access += "補足"
    elif access_drift == "extra_access":
        access += '<span data-e2e="eliUnexpectedAccess">不明</span>'
    outside = (
        '<span class="series-eplist-item-access-text mode-free" data-e2e="eliFreeBadge">無料</span>'
        if access_drift == "outside_free"
        else ""
    )
    row_class = "series-eplist-item mode-read" if observed.startswith("rent:") else "series-eplist-item"
    return f'''<div class="{row_class}" data-e2e="eli">
      <a class="series-eplist-item-link" data-e2e="eliLnk" href="/episodes/{_episode_id(position)}">
        <span class="series-eplist-item-h-text" data-e2e="eliTitle">第{position}話</span>
        <div class="series-eplist-item-access"><div>{access}</div></div>{outside}
      </a>
    </div>'''


def _mirror_row(
    position: int, *, identity_position: int | None = None, rental_countdown: str | None = None
) -> str:
    if position == 5 and identity_position is None:
        return _row(position)
    if position == 3 and identity_position is None and rental_countdown is not None:
        return _row(position, label=f"rent:{rental_countdown}")
    episode_position = position if identity_position is None else identity_position
    return f'''<div class="series-eplist-item" data-e2e="eli">
      <a class="series-eplist-item-link" data-e2e="eliLnk" href="/episodes/{_episode_id(episode_position)}">
        <span class="series-eplist-item-h-text" data-e2e="eliTitle">第{position}話</span>
      </a>
    </div>'''


def _range_links(*, selected_page: int | None) -> str:
    links = []
    for page_number, start in enumerate(range(1, TOTAL + 1, 30), start=1):
        end = min(start + 29, TOTAL)
        selected = selected_page == page_number
        href = f"/series/{WORK_ID}" if selected and page_number > 1 else f"/series/{WORK_ID}/{page_number}"
        classes = ' class="series-sort-link mode-current"' if selected else ' class="series-sort-link"'
        links.append(f'<a{classes} href="{href}">{start}-{end}</a>')
        if page_number == 1:
            links.append('<a class="series-sort-link">...</a>')
    links.append(f'<a class="series-sort-link" href="/series/{WORK_ID}/new">最新話から</a>')
    return "".join(links)


def _document(
    path: str,
    *,
    selected_page: int | None,
    omit_last: bool = False,
    authenticated: bool = True,
    mirror_mismatch: bool = False,
    post_missions: bool = False,
    post_missions_main: bool = False,
    access_drift: str | None = None,
    loading_user_rows: bool = False,
    delayed_user_hydration: bool = False,
    challenge_marker: bool = False,
    rental_countdown: str | None = None,
    native_enabled: bool = False,
) -> str:
    if path == f"/series/{WORK_ID}":
        positions = [TOTAL]
    else:
        page_number = int(path.rsplit("/", 1)[1])
        start = (page_number - 1) * 30 + 1
        end = min(start + 29, TOTAL)
        positions = list(range(start, end + 1))
        if omit_last and page_number == 2:
            positions.pop()
    rows = "".join(
        _row(position, access_drift=access_drift if position == positions[0] else None)
        for position in positions
    )
    public_style = ' style="display:none"' if authenticated else ""
    if authenticated:
        mirror_rows = "".join(
            _mirror_row(
                position,
                identity_position=(position + 1 if mirror_mismatch and position == positions[0] else None),
                rental_countdown=rental_countdown,
            )
            for position in positions
        )
        if delayed_user_hydration or loading_user_rows:
            user_root = '<div class="series-eplist mode-user mode-loading"></div>'
            if loading_user_rows:
                user_root = f'''<div class="series-eplist mode-user mode-loading">
                  <div class="series-eplist-default mode-last">{mirror_rows}</div>
                </div>'''
            else:
                hydrated_content = f'<div class="series-eplist-default mode-last">{mirror_rows}</div>'
                hydration = (
                    "<script>setTimeout(()=>{const root=document.querySelector('.mode-user');"
                    "root.className='series-eplist mode-user mode-has-eps';"
                    f"root.innerHTML={json.dumps(hydrated_content)};}},50);</script>"
                )
        else:
            user_root = f'''<div class="series-eplist mode-user mode-has-eps">
              <div class="series-eplist-default mode-last">{mirror_rows}</div>
            </div>'''
            hydration = ""
    else:
        user_root = '<div class="series-eplist mode-user mode-no-user" style="height:0"></div>'
    telemetry = (
        "<script>fetch('/api/missions',{method:'POST'}).catch(()=>{});</script>"
        if post_missions
        else ""
    )
    challenge = '<div id="challenge-stage" style="width:20px;height:20px"></div>' if challenge_marker else ""
    main_post = (
        "<script>const f=document.createElement('form');f.method='POST';f.action='/api/missions';document.body.appendChild(f);f.submit();</script>"
        if post_missions_main
        else ""
    )
    native = """<script>
      fetch('/api/auth/session').catch(()=>{});
      const range=location.pathname.endsWith('/2') ? [31,32] : [1,30];
      fetch(`/api/series/access?seriesHash=e1aa05ff39ede&episodeFrom=${range[0]}&episodeTo=${range[1]}`).catch(()=>{});
    </script>""" if native_enabled else ""
    return f'''<!doctype html><html><head><link rel="canonical" href="{BASE}{path}"></head><body>
      <h1 class="series-h-title">Synthetic Fixture Work</h1>
      <div class="series-eplist-wrap"><div class="series-eplist-main">
        <div class="series-eplist"{public_style}><div class="series-eplist-default mode-last">{rows}</div></div>
        {user_root}
        <div class="series-sort">{_range_links(selected_page=selected_page)}</div>
      </div></div>{challenge}{telemetry}{main_post}{native}{hydration if authenticated and (delayed_user_hydration or not loading_user_rows) else ""}</body></html>'''


async def _install_routes(
    page,
    *,
    omit_last: bool = False,
    redirect_path: str | None = None,
    authenticated: bool = True,
    mirror_mismatch: bool = False,
    post_missions: bool = False,
    post_missions_main: bool = False,
    access_drift: str | None = None,
    loading_user_rows: bool = False,
    delayed_user_hydration: bool = False,
    status_path: str | None = None,
    status_code: int = 200,
    challenge_marker: bool = False,
    rental_countdown: str | None = None,
    native_states: dict[int, dict[str, object]] | None = None,
    store_cells: bool = False,
) -> list[str]:
    requested: list[str] = []

    async def fulfill(route):
        path = route.request.url.removeprefix(BASE)
        requested.append(path)
        if status_path == path:
            await route.fulfill(status=status_code, body="synthetic status fixture")
            return
        if redirect_path == path:
            await route.fulfill(
                status=302,
                headers={"location": f"{BASE}/series/{WORK_ID}/2"},
            )
            return
        last_segment = path.rsplit("/", 1)[-1]
        selected = int(last_segment) if last_segment.isdigit() else None
        body = _document(
            path,
            selected_page=selected,
            omit_last=omit_last,
            authenticated=authenticated,
            mirror_mismatch=mirror_mismatch,
            post_missions=post_missions,
            post_missions_main=post_missions_main,
            access_drift=access_drift,
            loading_user_rows=loading_user_rows,
            delayed_user_hydration=delayed_user_hydration,
            challenge_marker=challenge_marker,
            rental_countdown=rental_countdown,
            native_enabled=native_states is not None,
        )
        if store_cells:
            body = body.replace('<a class="series-eplist-item-link',
                                STORE_CELL + '<a class="series-eplist-item-link')
        await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)

    if native_states is not None:
        async def native_api(route):
            from urllib.parse import parse_qs, urlsplit

            parsed = urlsplit(route.request.url)
            if parsed.path == "/api/auth/session":
                await route.fulfill(status=200, json={"user": 123})
                return
            if parsed.path != "/api/series/access":
                await route.abort()
                return
            query = parse_qs(parsed.query)
            first = int(query["episodeFrom"][0])
            last = int(query["episodeTo"][0])
            rows = []
            for position in range(first, last + 1):
                state = native_states.get(position)
                if state is not None:
                    rows.append({"episodeId": _episode_id(position), **state})
            await route.fulfill(status=200, json={"data": rows})

        await page.route(f"{BASE}/api/**", native_api)
    await page.route(f"{BASE}/series/**", fulfill)
    return requested


async def _use_fixture_transport(monkeypatch) -> None:
    async def fallback_to_fixture(route):
        await route.fallback()

    monkeypatch.setattr(
        championcross_discovery,
        "_fetch_main_document_response_without_redirect",
        fallback_to_fixture,
    )


def _target(*, scope: DiscoveryScope | None = None) -> WatchlistTarget:
    return WatchlistTarget(
        key="championcross-fixture",
        work_key=f"championcross:{WORK_ID}",
        site="championcross",
        url=f"{BASE}/series/{WORK_ID}",
        label="Synthetic Fixture Work",
        discovery_scope=scope,
    )


@pytest.mark.parametrize(
    ("countdown", "grant_offset", "store_cells"),
    [(None, None, False), ("2日+23時間", timedelta(days=2, hours=22), False),
     ("45分", None, False), ("2日+24時間", None, False),
     ("2日+23時間", timedelta(days=2, hours=22), True)],
)
async def test_discovery_buffers_ranges_and_preserves_global_positions(
    browser_page, monkeypatch, countdown, grant_offset, store_cells
) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    requested = await _install_routes(
        browser_page, rental_countdown=countdown, store_cells=store_cells
    )
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()

    records = [record async for record in adapter.iter_records(browser_page, _target(), "full")]

    assert requested == [f"/series/{WORK_ID}", f"/series/{WORK_ID}/1", f"/series/{WORK_ID}/2"]
    assert len(records) == TOTAL
    assert [record.source.global_display_position for record in records] == list(range(TOTAL, 0, -1))
    modes_by_position = {
        record.source.global_display_position: record.source.access_mode for record in records
    }
    assert [modes_by_position[position] for position in range(1, 6)] == [
        "free",
        "free",
        "quota",
        "paid",
        "free",
    ]
    assert records[-1].source.external_id == f"{WORK_ID}:{_episode_id(1)}"
    quota = records[-3].source
    assert quota.access_granted_until_observed is (grant_offset is not None)
    assert quota.access_granted_until == (quota.access_checked_at + grant_offset if grant_offset else None)
    assert adapter.complete_listing_inventory is not None


async def test_discovery_joins_exact_natural_native_grant_and_explicit_negative(
    browser_page, monkeypatch
) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(
        browser_page,
        native_states={
            3: {"accessType": "waitAndFree", "hasAccess": True, "timeRemainingInSeconds": 3600},
            4: {"accessType": "paidContent", "hasAccess": False},
            5: {"accessType": "trial", "hasAccess": True},
        },
    )
    await _use_fixture_transport(monkeypatch)
    records = [
        record async for record in ChampioncrossDiscoveryAdapter().iter_records(
            browser_page, _target(), "full"
        )
    ]
    by_position = {record.source.global_display_position: record.source for record in records}

    positive = by_position[3]
    assert positive.access_mode == "quota"
    assert positive.access_granted_until_observed
    assert positive.access_granted_until is not None
    assert timedelta(seconds=3_500) < positive.access_granted_until - positive.access_checked_at
    negative = by_position[4]
    assert negative.access_mode == "paid"
    assert negative.access_granted_until_observed
    assert negative.access_granted_until is None
    trial = by_position[5]
    assert trial.access_mode == "free"
    assert not trial.access_granted_until_observed


async def test_discovery_service_full_and_incremental_persist_native_expiry_updates(
    browser_page, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    native_states: dict[int, dict[str, object]] = {
        3: {
            "accessType": "purchased",
            "hasAccess": True,
            "timeRemainingInSeconds": 200_000,
        }
    }
    await _install_routes(browser_page, native_states=native_states)
    await _use_fixture_transport(monkeypatch)
    target = _target()
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work = catalog.create_work(WorkInput(work_key=target.work_key, title=target.label))
    old_expiry = datetime.now().astimezone() + timedelta(days=10)
    episode_url = f"{BASE}/episodes/{_episode_id(3)}"
    catalog.create_discovered_item_source_target(
        work_id=work.id,
        item_input=ItemInput(kind="episode", order_key="3", order_label="Episode 3"),
        source_input=SourceInput(
            site=target.site,
            external_id=f"{WORK_ID}:{_episode_id(3)}",
            discovery_key=target.key,
            access_mode="quota",
            access_granted_until=old_expiry,
        ),
        web_target_input=SourceTargetInput(backend="web", locator=episode_url),
    )
    registry = DiscoveryAdapterRegistry()
    registry.register("championcross", ChampioncrossDiscoveryAdapter)
    service = synthetic_discovery_service(catalog, registry)

    full = await service.discover(browser_page, target, "full")
    source = catalog.find_source(target.site, f"{WORK_ID}:{_episode_id(3)}")
    assert full.complete is True
    assert source is not None and source.access_granted_until is not None
    shortened_expiry = datetime.fromisoformat(source.access_granted_until)
    assert datetime.now().astimezone() < shortened_expiry < old_expiry

    native_states.clear()
    incremental = await service.discover(browser_page, target, "incremental")
    source = catalog.find_source(target.site, f"{WORK_ID}:{_episode_id(3)}")
    assert incremental.error is None
    assert incremental.observed_count == 5
    assert incremental.stopped_reason == "known_streak"
    assert source is not None and source.access_granted_until == shortened_expiry.isoformat()

    native_states[3] = {"accessType": "paidContent", "hasAccess": False}
    cleared = await service.discover(browser_page, target, "full")
    source = catalog.find_source(target.site, f"{WORK_ID}:{_episode_id(3)}")
    assert cleared.complete is True
    assert source is not None and source.access_granted_until is None


@pytest.mark.parametrize(
    ("total", "known_through", "new_positions", "oldest_observed", "range_pages"),
    [
        (95, 95, (), 91, [4]),
        (92, 92, (), 88, [4, 3]),
        (95, 92, (), 88, [4, 3]),
        (95, 95, (90, 94), 85, [4, 3]),
        (95, 0, (), 1, [4, 3, 2, 1]),
        (4, 4, (), 1, [1]),
    ],
    ids=["known", "cross-range", "new-prefix", "streak-reset", "initial", "short"],
)
async def test_incremental_stops_browser_reads_at_five_known_sources(
    browser_page, tmp_path, monkeypatch,
    total, known_through, new_positions, oldest_observed, range_pages,
):
    monkeypatch.setattr(f"{__name__}.TOTAL", total)
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    requested = await _install_routes(browser_page)
    await _use_fixture_transport(monkeypatch)
    target = _target()
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work = catalog.create_work(WorkInput(work_key=target.work_key, title=target.label))
    for position in range(1, known_through + 1):
        if position in new_positions:
            continue
        catalog.create_discovered_item_source_target(
            work_id=work.id,
            item_input=ItemInput(kind="episode", order_key=f"{position:06d}"),
            source_input=SourceInput(
                site=target.site,
                external_id=f"{WORK_ID}:{_episode_id(position)}",
                discovery_key=target.key,
                access_mode="unknown",
                display_position=position,
            ),
            web_target_input=SourceTargetInput(
                backend="web", locator=f"{BASE}/episodes/{_episode_id(position)}",
            ),
        )
    registry = DiscoveryAdapterRegistry()
    registry.register("championcross", ChampioncrossDiscoveryAdapter)
    service = synthetic_discovery_service(catalog, registry)

    result = await service.discover(browser_page, target, "incremental")

    assert result.error is None
    assert result.complete is None
    assert result.observed_count == total - oldest_observed + 1
    assert result.new_count == total - known_through + len(new_positions)
    assert result.stopped_reason == ("known_streak" if oldest_observed > 1 else "exhausted")
    assert requested == [f"/series/{WORK_ID}"] + [
        f"/series/{WORK_ID}/{number}" for number in range_pages
    ]
    for position in range(1, total + 1):
        source = catalog.find_source(target.site, f"{WORK_ID}:{_episode_id(position)}")
        assert source is not None
        assert source.display_position == position
        assert source.available
        if position < oldest_observed:
            assert source.access_mode == "unknown"
            assert source.access_checked_at is None
        else:
            assert source.access_mode != "unknown"
            assert source.access_checked_at is not None


@pytest.mark.parametrize(
    "store_cell", [STORE_CELL, '<div class="series-eplist-store-item"></div>'],
    ids=["populated", "empty"],
)
async def test_listing_store_cell_keeps_episode_identity_and_access(browser_page, store_cell):
    row = _row(1).replace('<a class="series-eplist-item-link',
                          store_cell + '<a class="series-eplist-item-link')
    document = _document(f"/series/{WORK_ID}/1", selected_page=1, authenticated=False)
    await browser_page.set_content(
        document.replace(_row(1), row).replace('href="/episodes/', f'href="{BASE}/episodes/')
    )
    rows, _ = await championcross_discovery._read_range_rows(browser_page, first_position=1)
    assert len(rows) == 30
    assert rows[0].episode_id == _episode_id(1)
    assert rows[0].title == "第1話"
    assert rows[0].access.access_mode == "free"
    assert [item.global_position for item in rows] == list(range(1, 31))


@pytest.mark.parametrize(
    "extra", [
        '<div class="unrecognized-cell"></div>',
        '<span class="series-eplist-store-item"></span>',
        '<div class="series-eplist-store-item unexpected"></div>',
        STORE_CELL + STORE_CELL,
        STORE_CELL.replace('series-eplist-store-item-link', 'series-eplist-item-link'),
    ],
    ids=["unknown-class", "wrong-tag", "extra-class", "duplicate-store", "competing-link"],
)
async def test_listing_rejects_unrecognized_siblings_or_competing_episode_links(browser_page, extra):
    row = _row(1).replace('<a class="series-eplist-item-link',
                          extra + '<a class="series-eplist-item-link')
    document = _document(f"/series/{WORK_ID}/1", selected_page=1, authenticated=False)
    await browser_page.set_content(
        document.replace(_row(1), row).replace('href="/episodes/', f'href="{BASE}/episodes/')
    )
    with pytest.raises(DiscoveryIncompleteError, match="public row is incomplete or ambiguous"):
        await championcross_discovery._read_range_rows(browser_page, first_position=1)


async def test_incomplete_range_yields_no_records(browser_page, monkeypatch) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(browser_page, omit_last=True)
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()
    yielded = []

    with pytest.raises(DiscoveryIncompleteError):
        async for record in adapter.iter_records(browser_page, _target(), "incremental"):
            yielded.append(record)

    assert yielded == []


async def test_redirected_main_document_is_blocked_before_following_route(browser_page, monkeypatch) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    requested = await _install_routes(
        browser_page, redirect_path=f"/series/{WORK_ID}/1"
    )
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()

    with pytest.raises(DiscoveryIncompleteError):
        [record async for record in adapter.iter_records(browser_page, _target(), "full")]

    assert requested == [f"/series/{WORK_ID}", f"/series/{WORK_ID}/1"]


async def test_anonymous_visible_public_listing_ignores_empty_user_mirror(browser_page, monkeypatch) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(browser_page, authenticated=False)
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()

    records = [record async for record in adapter.iter_records(browser_page, _target(), "full")]

    assert len(records) == TOTAL
    modes = {record.source.global_display_position: record.source.access_mode for record in records}
    assert modes[2] == "free"
    assert modes[5] == "unknown"


async def test_exact_missions_telemetry_post_is_aborted_without_stopping_listing(browser_page, monkeypatch) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(browser_page, post_missions=True)
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()

    records = [record async for record in adapter.iter_records(browser_page, _target(), "full")]

    assert len(records) == TOTAL


async def test_main_frame_post_to_missions_is_fatal_and_aborted(browser_page, monkeypatch) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(browser_page, post_missions_main=True)
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()
    yielded = []

    with pytest.raises(DiscoveryIncompleteError):
        async for record in adapter.iter_records(browser_page, _target(), "full"):
            yielded.append(record)

    assert yielded == []


@pytest.mark.parametrize("access_drift", ["outside_free", "extra_access", "extra_text"])
@pytest.mark.parametrize("store_cells", [False, True])
async def test_unscoped_or_unfamiliar_access_marker_stays_unknown(
    browser_page, monkeypatch, access_drift, store_cells
) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(browser_page, access_drift=access_drift, store_cells=store_cells)
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()

    records = [record async for record in adapter.iter_records(browser_page, _target(), "full")]

    position_one = next(record for record in records if record.source.global_display_position == 1)
    assert position_one.source.access_mode == "unknown"


async def test_loading_user_mirror_with_rows_never_becomes_an_inventory(browser_page, monkeypatch) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    monkeypatch.setattr(championcross_discovery, "DOM_TIMEOUT_MS", 50)
    await _install_routes(browser_page, loading_user_rows=True)
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()
    yielded = []

    with pytest.raises(DiscoveryIncompleteError):
        async for record in adapter.iter_records(browser_page, _target(), "full"):
            yielded.append(record)

    assert yielded == []


async def test_discovery_waits_for_settled_authenticated_mirror(browser_page, monkeypatch) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(browser_page, delayed_user_hydration=True)
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()

    records = [record async for record in adapter.iter_records(browser_page, _target(), "full")]

    assert len(records) == TOTAL


async def test_discovery_paces_each_in_work_range_navigation(browser_page, monkeypatch) -> None:
    await _install_routes(browser_page)
    await _use_fixture_transport(monkeypatch)

    events: list[tuple[str, str | int]] = []
    original_navigate = championcross_discovery._navigate_document

    async def record_wait(milliseconds: int) -> None:
        events.append(("wait", milliseconds))

    async def record_navigation(page, request_guard, url: str) -> None:
        events.append(("navigate", url))
        await original_navigate(page, request_guard, url)

    monkeypatch.setattr(browser_page, "wait_for_timeout", record_wait)
    monkeypatch.setattr(championcross_discovery, "_navigate_document", record_navigation)

    records = [
        record
        async for record in ChampioncrossDiscoveryAdapter().iter_records(
            browser_page, _target(), "full"
        )
    ]

    paced_navigation_events = [
        event
        for event in events
        if event[0] == "navigate"
        or event == ("wait", championcross_discovery.RANGE_PACING_MS)
    ]
    assert len(records) == TOTAL
    assert paced_navigation_events == [
        ("navigate", f"{BASE}/series/{WORK_ID}"),
        ("wait", 3_000),
        ("navigate", f"{BASE}/series/{WORK_ID}/1"),
        ("wait", 3_000),
        ("navigate", f"{BASE}/series/{WORK_ID}/2"),
    ]


@pytest.mark.parametrize(
    ("status_path", "status_code", "challenge_marker"),
    [
        (f"/series/{WORK_ID}/1", 429, False),
        (f"/series/{WORK_ID}/1", 200, True),
    ],
)
async def test_rejection_or_challenge_stops_before_yield(
    browser_page, monkeypatch, status_path, status_code, challenge_marker
) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(
        browser_page,
        status_path=status_path if status_code != 200 else None,
        status_code=status_code,
        challenge_marker=challenge_marker,
    )
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()
    yielded = []

    with pytest.raises(DiscoveryIncompleteError):
        async for record in adapter.iter_records(browser_page, _target(), "full"):
            yielded.append(record)

    assert yielded == []


async def test_authenticated_public_mirror_identity_drift_fails_before_yield(browser_page, monkeypatch) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(browser_page, mirror_mismatch=True)
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()
    yielded = []

    with pytest.raises(DiscoveryIncompleteError):
        async for record in adapter.iter_records(browser_page, _target(), "incremental"):
            yielded.append(record)

    assert yielded == []


async def test_exclusion_preview_replays_the_same_complete_records(browser_page, monkeypatch) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(browser_page)
    await _use_fixture_transport(monkeypatch)
    excluded = f"{WORK_ID}:{_episode_id(2)}"
    target = _target(scope=DiscoveryScope(excluded_external_ids=(excluded,)))
    adapter = ChampioncrossDiscoveryAdapter()

    preview = await adapter.prepare_exclusion_preview(browser_page, target)
    records = [record async for record in adapter.iter_records(browser_page, target, "full")]

    assert preview.ready
    assert len(records) == TOTAL - 1
    assert excluded not in {record.source.external_id for record in records}
    assert adapter.complete_listing_inventory is not None


async def test_exclusion_replay_merges_late_snapshot_without_extending_display_grant(
    browser_page, monkeypatch
) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(browser_page, rental_countdown="2日+23時間")
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()
    excluded = f"{WORK_ID}:{_episode_id(1)}"
    target = _target(scope=DiscoveryScope(excluded_external_ids=(excluded,)))
    await adapter.prepare_exclusion_preview(browser_page, target)
    display_access = adapter._prepared_access_observations[f"{WORK_ID}:{_episode_id(3)}"]
    assert display_access.rental_marker_present, display_access
    assert display_access.rental_remaining == timedelta(days=2, hours=23), display_access
    old_expiry = datetime.now().astimezone() + timedelta(days=10)
    snapshot = DiscoverySourceSnapshot(
        external_id=f"{WORK_ID}:{_episode_id(3)}",
        discovery_key=target.key,
        access_mode="quota",
        available=True,
        access_granted_until=old_expiry,
    )
    adapter.configure_source_snapshots(target, (snapshot,))

    replayed = [record async for record in adapter.iter_records(browser_page, target, "incremental")]
    source = next(record.source for record in replayed if record.source.external_id == snapshot.external_id)
    assert source.access_granted_until_observed
    assert source.access_granted_until == old_expiry


async def test_exclusion_replay_applies_explicit_native_negative_after_snapshot_binding(
    browser_page, monkeypatch
) -> None:
    monkeypatch.setattr(championcross_discovery, "RANGE_PACING_MS", 0)
    await _install_routes(
        browser_page,
        native_states={3: {"accessType": "waitAndFree", "hasAccess": False}},
    )
    await _use_fixture_transport(monkeypatch)
    adapter = ChampioncrossDiscoveryAdapter()
    excluded = f"{WORK_ID}:{_episode_id(1)}"
    target = _target(scope=DiscoveryScope(excluded_external_ids=(excluded,)))
    await adapter.prepare_exclusion_preview(browser_page, target)
    snapshot = DiscoverySourceSnapshot(
        external_id=f"{WORK_ID}:{_episode_id(3)}",
        discovery_key=target.key,
        access_mode="quota",
        available=True,
        access_granted_until=datetime.now().astimezone() + timedelta(days=10),
    )
    adapter.configure_source_snapshots(target, (snapshot,))

    replayed = [record async for record in adapter.iter_records(browser_page, target, "full")]
    source = next(record.source for record in replayed if record.source.external_id == snapshot.external_id)
    assert source.access_granted_until_observed
    assert source.access_granted_until is None
