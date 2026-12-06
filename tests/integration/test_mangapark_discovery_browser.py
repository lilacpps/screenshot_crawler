from __future__ import annotations

import asyncio

import pytest
from playwright.async_api import Error as PlaywrightError

from screenshot_crawler.batch.planner import BatchPlanner
from screenshot_crawler.catalog import ArtifactInput, CatalogService, WorkInput
from screenshot_crawler.cli import _batch_policy_registry, _discovery_registry
from screenshot_crawler.discovery import DiscoveryAdapterRegistry
from screenshot_crawler.discovery.listing_service import ListingPreviewService
from screenshot_crawler.discovery.service import DiscoveryIncompleteError, DiscoveryService
from screenshot_crawler.management.catalog_reader import CatalogInventoryReader
from screenshot_crawler.registration.detail import accept_detail, detail_draft
from screenshot_crawler.registration.draft import PREVIEW_SITES, BatchRegistrationDraft
from screenshot_crawler.registration.resolver import UrlResolver
from screenshot_crawler.registration.service import RegistrationService
from screenshot_crawler.site_adapters.mangapark import MangaParkDiscoveryAdapter
from screenshot_crawler.site_adapters.mangapark import discovery as mangapark_discovery
from screenshot_crawler.watchlist import DiscoveryScope, WatchlistService, WatchlistTarget
from screenshot_crawler.watchlist.work_edit import DraftBlock, validate_work_snapshot

pytestmark = pytest.mark.asyncio(loop_scope="module")

BASE = "https://manga-park.com"
WORK_ID = "31705"
BADGE_PATH = "/assets/img/mangadetail_badge_free.svg"
SYNTHETIC_BADGE = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="60" height="20" '
    'viewBox="0 0 60 20"><rect width="60" height="20" fill="#0a0"/>'
    "</svg>"
)


def _row(
    position: int,
    *,
    episode_id: int | None = None,
    title: str | None = None,
    badge: str = "absent",
    date: str | None = "2026/1/2",
    extra_badge: str = "",
) -> str:
    native_id = episode_id if episode_id is not None else 383_000 + position
    badge_html = (
        f'<img src="{BADGE_PATH}">' if badge == "free"
        else '<span class="unrecognized-badge">Free</span>' if badge == "unknown"
        else ""
    )
    date_html = (
        f'<div class="date"><span>{date}</span></div>'
        if date is not None
        else ""
    )
    return f'''<li data-chapter-id="{native_id}" data-chapter-name="{position}"
       data-url="/chapter/{native_id}">
      <div class="chapter-container pointer">
        <div class="free-badge">{badge_html}{extra_badge}</div>
        <div class="thumbnail"><img class="chapterThumb" src="/synthetic-thumbnail.png"></div>
        <div class="info">
          <div class="info-body"><p class="chapterTitle">{title or f"第{position}話"}</p></div>
          <div class="info-footer">
            <div class="flex"><div class="left"></div><div class="right"></div></div>
            <div class="flex"><div class="left"></div><div class="right"></div></div>
            {date_html}
          </div>
        </div>
      </div>
    </li>'''


def _document(
    *,
    row_count: int = 4,
    malformed_position: int | None = None,
    duplicate_id_position: int | None = None,
    unknown_badge_position: int | None = None,
    hidden_badge_position: int | None = None,
    mismatched_srcset_position: int | None = None,
    blank_date_position: int | None = None,
    malformed_date_position: int | None = None,
    age_gate: bool = False,
    challenge: bool = False,
    duplicate_work_title: bool = False,
    delayed_rows: bool = False,
    same_origin_post: bool = False,
    reload_after_load: bool = False,
    free_positions: tuple[int, ...] = (1,),
) -> str:
    rows = []
    for position in range(1, row_count + 1):
        native_id = None if position != duplicate_id_position else 383_001
        badge = "free" if position in free_positions else "absent"
        if position == unknown_badge_position:
            badge = "unknown"
        date = None if position == blank_date_position else "2026/1/2"
        if position == malformed_date_position:
            date = "2026-01-02"
        html = _row(position, episode_id=native_id, badge=badge, date=date)
        if position == hidden_badge_position:
            html = html.replace(
                f'<img src="{BADGE_PATH}">',
                f'<img src="{BADGE_PATH}" style="display:none">',
            )
        if position == mismatched_srcset_position:
            html = html.replace(
                f'<img src="{BADGE_PATH}">',
                f'<img src="{BADGE_PATH}" srcset="/assets/img/other.svg 1x">',
            )
        if position == malformed_position:
            html = html.replace(
                f'data-chapter-name="{position}"',
                f'data-chapter-name="{position + 1}"',
            )
        rows.append(html)
    title = (
        '<div class="row title header-sp"><div class="titleMain"><div class="titleInfo">'
        '<div><h1 class="txtColorSubject">Synthetic Work</h1>'
    )
    if duplicate_work_title:
        title += '<h1 class="txtColorSubject">Another Work</h1>'
    title += '</div></div></div></div>'
    scripts = ""
    if delayed_rows:
        first, *rest = rows
        scripts = (
            "<script>setTimeout(() => { document.querySelector('.chapter ul').insertAdjacentHTML('beforeend', "
            f"{__import__('json').dumps(''.join(rest))}); }}, 40);</script>"
        )
        rows = [first]
    popup = (
        '<div class="popup-container"><div class="popup popupVerification" '
        'style="width:100px;height:100px">本人確認</div></div>'
        if age_gate
        else '<div class="popup-container"><div class="popup popupLoginRequired hidden">ログイン</div></div>'
    )
    age_heading = '<h1>あなたは18歳以上ですか？</h1>' if age_gate else ""
    challenge_html = '<div id="challenge-stage">Challenge</div>' if challenge else ""
    write_script = (
        "<script>fetch('/api/read-marker',{method:'POST'}).catch(()=>{}).finally(()=>"
        "window.__writeAttemptFinished=true)</script>"
        if same_origin_post
        else ""
    )
    reload_script = (
        "<script>setTimeout(()=>location.reload(),50)</script>" if reload_after_load else ""
    )
    return f'''<!doctype html><html><head><style>.hidden {{ display:none }}</style><title>Fixture</title></head>
      <body id="title_page">{age_heading}<div class="main-container">
        {title}
        <div class="row title"><div class="chapter"><ul>{''.join(rows)}</ul></div></div>
        <div class="viewer-base"></div><div class="viewer-end-page hidden"></div>
        {popup}<footer id="footer"></footer>
      </div>{challenge_html}{scripts}{write_script}{reload_script}</body></html>'''


def _target(*, scope: DiscoveryScope | None = None) -> WatchlistTarget:
    return WatchlistTarget(
        key="mangapark-fixture",
        work_key=f"mangapark:{WORK_ID}",
        site="mangapark",
        url=f"{BASE}/title/{WORK_ID}",
        label="Synthetic Work",
        discovery_scope=scope,
    )


async def _install_offline_routes(page) -> None:
    async def deny_unmatched(route):
        await route.abort(error_code="blockedbyclient")

    async def fulfill_synthetic_thumbnail(route):
        await route.fulfill(
            status=200,
            content_type="image/svg+xml",
            body=SYNTHETIC_BADGE,
        )

    # Known resources are fulfilled by explicit local handlers; any accidental
    # request is denied so browser fixtures cannot access the public site.
    await page.route("**/*", deny_unmatched)
    await page.route(f"{BASE}/synthetic-thumbnail.png", fulfill_synthetic_thumbnail)


async def _install_routes(
    page,
    *,
    document: str | None = None,
    status_code: int = 200,
    redirect: bool = False,
) -> list[str]:
    requested: list[str] = []
    await _install_offline_routes(page)

    async def fulfill_badge(route):
        await route.fulfill(
            status=200,
            content_type="image/svg+xml",
            body=SYNTHETIC_BADGE,
        )

    async def fulfill_other_asset(route):
        await route.fulfill(
            status=200,
            content_type="image/svg+xml",
            body=SYNTHETIC_BADGE,
        )

    async def fulfill_document(route):
        requested.append(route.request.url)
        if redirect:
            await route.fulfill(
                status=302,
                headers={"location": f"{BASE}/title/99999"},
            )
            return
        await route.fulfill(
            status=status_code,
            content_type="text/html; charset=utf-8",
            body=document if document is not None else _document(),
        )

    await page.route(f"{BASE}/assets/img/mangadetail_badge_free.svg", fulfill_badge)
    await page.route(f"{BASE}/assets/img/other.svg", fulfill_other_asset)
    await page.route(f"{BASE}/title/**", fulfill_document)
    return requested


async def _use_fixture_transport(monkeypatch) -> None:
    async def fallback_to_fixture(route):
        await route.fallback()

    monkeypatch.setattr(
        mangapark_discovery,
        "_fetch_main_document_response_without_redirect",
        fallback_to_fixture,
    )


async def _records(page, target=None):
    return [
        record
        async for record in MangaParkDiscoveryAdapter().iter_records(
            page,
            target or _target(),
            "full",
        )
    ]


async def test_complete_listing_yields_all_rows_with_access_and_native_positions(
    browser_page, monkeypatch
) -> None:
    monkeypatch.setattr(mangapark_discovery, "STABILITY_INTERVAL_MS", 0)
    requested = await _install_routes(browser_page, document=_document(row_count=4))
    await _use_fixture_transport(monkeypatch)

    adapter = MangaParkDiscoveryAdapter()
    records = [
        record
        async for record in adapter.iter_records(browser_page, _target(), "full")
    ]

    assert requested == [f"{BASE}/title/{WORK_ID}"]
    assert [record.source.global_display_position for record in records] == [4, 3, 2, 1]
    assert [record.source.access_mode for record in records] == ["quota", "quota", "quota", "free"]
    assert [record.source.external_id for record in records] == [
        f"{WORK_ID}:383004",
        f"{WORK_ID}:383003",
        f"{WORK_ID}:383002",
        f"{WORK_ID}:383001",
    ]
    assert [record.source.url for record in records] == [
        f"{BASE}/title/{WORK_ID}#chapter-383004",
        f"{BASE}/title/{WORK_ID}#chapter-383003",
        f"{BASE}/title/{WORK_ID}#chapter-383002",
        f"{BASE}/title/{WORK_ID}#chapter-383001",
    ]
    inventory = adapter.complete_listing_inventory
    assert inventory is not None
    assert [entry.display_position for entry in inventory.positions] == [4, 3, 2, 1]


async def test_free_precedes_date_and_nonfree_missing_or_invalid_date_is_fail_closed(
    browser_page, monkeypatch
) -> None:
    document = _document(row_count=4, blank_date_position=2, malformed_date_position=3)
    await _install_routes(browser_page, document=document)
    await _use_fixture_transport(monkeypatch)

    records = await _records(browser_page)

    assert [record.source.access_mode for record in records] == [
        "quota",
        "unknown",
        "paid",
        "free",
    ]


@pytest.mark.parametrize(
    "document",
    [
        _document(row_count=4, malformed_position=3),
        _document(row_count=4, duplicate_id_position=2),
        _document(row_count=4, duplicate_work_title=True),
        _document(row_count=4, age_gate=True),
    ],
    ids=["position-gap", "duplicate-native-id", "duplicate-work-title", "age-gate"],
)
async def test_ambiguous_identity_or_untrusted_badge_never_yields_partial_records(
    browser_page, monkeypatch, document
) -> None:
    await _install_routes(browser_page, document=document)
    await _use_fixture_transport(monkeypatch)
    yielded = []
    adapter = MangaParkDiscoveryAdapter()

    with pytest.raises(DiscoveryIncompleteError):
        async for record in adapter.iter_records(browser_page, _target(), "incremental"):
            yielded.append(record)

    assert yielded == []
    assert adapter.complete_listing_inventory is None


@pytest.mark.parametrize(
    ("unknown_badge_position", "hidden_badge_position", "mismatched_srcset_position"),
    [
        (2, None, None),
        (None, 1, None),
        (None, None, 1),
    ],
    ids=["unknown-marker", "hidden-free-image", "mismatched-image-source"],
)
async def test_uncertain_free_badge_is_unknown_without_discarding_complete_listing(
    browser_page,
    monkeypatch,
    unknown_badge_position,
    hidden_badge_position,
    mismatched_srcset_position,
) -> None:
    monkeypatch.setattr(mangapark_discovery, "STABILITY_INTERVAL_MS", 0)
    await _install_routes(
        browser_page,
        document=_document(
            row_count=4,
            unknown_badge_position=unknown_badge_position,
            hidden_badge_position=hidden_badge_position,
            mismatched_srcset_position=mismatched_srcset_position,
        ),
    )
    await _use_fixture_transport(monkeypatch)

    records = await _records(browser_page)

    uncertain_position = (
        unknown_badge_position
        or hidden_badge_position
        or mismatched_srcset_position
    )
    uncertain = next(
        record
        for record in records
        if record.source.global_display_position == uncertain_position
    )
    assert uncertain.source.access_mode == "unknown"
    assert len(records) == 4


@pytest.mark.parametrize(
    ("status_code", "redirect", "challenge"),
    [(403, False, False), (429, False, False), (200, True, False), (200, False, True)],
)
async def test_http_rejection_redirect_or_challenge_stops_before_listing(
    browser_page, monkeypatch, status_code, redirect, challenge
) -> None:
    await _install_routes(
        browser_page,
        document=_document(row_count=4, challenge=challenge),
        status_code=status_code,
        redirect=redirect,
    )
    await _use_fixture_transport(monkeypatch)
    yielded = []

    with pytest.raises(DiscoveryIncompleteError):
        async for record in MangaParkDiscoveryAdapter().iter_records(
            browser_page, _target(), "full"
        ):
            yielded.append(record)

    assert yielded == []


async def test_exclusion_preview_replays_same_full_listing_and_inventory(
    browser_page, monkeypatch
) -> None:
    monkeypatch.setattr(mangapark_discovery, "STABILITY_INTERVAL_MS", 0)
    requested = await _install_routes(browser_page, document=_document(row_count=4))
    await _use_fixture_transport(monkeypatch)
    excluded = f"{WORK_ID}:383002"
    target = _target(scope=DiscoveryScope(excluded_external_ids=(excluded,)))
    adapter = MangaParkDiscoveryAdapter()

    preview = await adapter.prepare_exclusion_preview(browser_page, target)
    records = [
        record
        async for record in adapter.iter_records(browser_page, target, "full")
    ]

    assert preview.ready
    assert len(preview.rows) == 4
    assert len(records) == 3
    assert excluded not in {record.source.external_id for record in records}
    assert requested == [f"{BASE}/title/{WORK_ID}"]
    inventory = adapter.complete_listing_inventory
    assert inventory is not None
    excluded_row = next(row for row in inventory.positions if row.external_id == excluded)
    assert excluded_row.in_scope is False


async def test_full_and_incremental_refresh_every_public_row(browser_page, monkeypatch) -> None:
    monkeypatch.setattr(mangapark_discovery, "STABILITY_INTERVAL_MS", 0)
    requested = await _install_routes(browser_page, document=_document(row_count=6))
    await _use_fixture_transport(monkeypatch)
    adapter = MangaParkDiscoveryAdapter()
    target = _target()

    full = [record async for record in adapter.iter_records(browser_page, target, "full")]
    incremental = [
        record
        async for record in adapter.iter_records(browser_page, target, "incremental")
    ]

    assert len(full) == len(incremental) == 6
    assert requested == [f"{BASE}/title/{WORK_ID}", f"{BASE}/title/{WORK_ID}"]
    assert adapter.incremental_stop_decision(incremental[0], None, target) == "continue"


async def test_delayed_append_during_load_is_seen_after_full_list_settles(
    browser_page, monkeypatch
) -> None:
    monkeypatch.setattr(mangapark_discovery, "STABILITY_INTERVAL_MS", 80)
    await _install_routes(
        browser_page,
        document=_document(row_count=4, delayed_rows=True),
    )
    await _use_fixture_transport(monkeypatch)

    records = await _records(browser_page)

    assert len(records) == 4


@pytest.mark.parametrize(
    ("same_origin_post", "reload_after_load"),
    [(True, False), (False, True)],
    ids=["write-request", "same-url-document-reload"],
)
async def test_unplanned_write_or_second_document_request_is_blocked(
    browser_page, monkeypatch, same_origin_post, reload_after_load
) -> None:
    await _install_routes(
        browser_page,
        document=_document(
            row_count=4,
            same_origin_post=same_origin_post,
            reload_after_load=reload_after_load,
        ),
    )
    await _use_fixture_transport(monkeypatch)
    yielded = []

    with pytest.raises(DiscoveryIncompleteError):
        async for record in MangaParkDiscoveryAdapter().iter_records(
            browser_page, _target(), "full"
        ):
            yielded.append(record)

    assert yielded == []


async def test_real_route_fetch_does_not_follow_a_redirect(browser_page) -> None:
    requested_paths: list[str] = []

    async def respond(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        request_line = await reader.readline()
        if request_line:
            requested_paths.append(request_line.decode("ascii").split()[1])
        while await reader.readline() != b"\r\n":
            pass
        writer.write(
            b"HTTP/1.1 302 Found\r\n"
            b"Location: /next\r\n"
            b"Content-Length: 0\r\n"
            b"Connection: close\r\n\r\n"
        )
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(respond, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    expected_url = f"http://127.0.0.1:{port}/start"
    guard = mangapark_discovery._MangaParkRequestGuard(browser_page)
    await browser_page.route("**/*", guard)
    try:
        with pytest.raises((DiscoveryIncompleteError, PlaywrightError)):
            await mangapark_discovery._navigate_document(
                browser_page, guard, expected_url
            )
        assert requested_paths == ["/start"]
        assert guard.navigation_violation
    finally:
        await browser_page.unroute("**/*", guard)
        server.close()
        await server.wait_closed()


async def test_catalog_refresh_preserves_manual_state_and_failed_full_keeps_source(
    browser_page, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(mangapark_discovery, "STABILITY_INTERVAL_MS", 0)
    target = _target()
    state = {"document": _document(row_count=4)}

    async def fulfill_document(route):
        await route.fulfill(
            status=200,
            content_type="text/html; charset=utf-8",
            body=state["document"],
        )

    await _install_offline_routes(browser_page)
    await browser_page.route(
        f"{BASE}/assets/img/mangadetail_badge_free.svg",
        lambda route: route.fulfill(
            status=200,
            content_type="image/svg+xml",
            body=SYNTHETIC_BADGE,
        ),
    )
    await browser_page.route(f"{BASE}/title/**", fulfill_document)
    await _use_fixture_transport(monkeypatch)

    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("mangapark", MangaParkDiscoveryAdapter)
    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    watchlist.add(
        key=target.key,
        work_key=target.work_key,
        site=target.site,
        url=target.url,
        label=target.label,
    )
    service = DiscoveryService(catalog, registry, watchlist=watchlist)

    first = await service.discover(browser_page, target, "full")
    assert first.complete is True and first.observed_count == 4
    source = catalog.find_source("mangapark", f"{WORK_ID}:383002")
    assert source is not None and source.access_mode == "quota"
    item = catalog.get_item(source.item_id)
    catalog.upsert_work(
        WorkInput(work_key=target.work_key, title="Manually corrected title")
    )
    catalog.update_item_metadata(item.id, item_title="Manual episode title")
    catalog.set_item_note(item.id, "Operator note")
    source_target = catalog.find_source_target(source.id, "web")
    assert source_target is not None
    run = catalog.create_crawl_run(
        item_id=item.id,
        source_id=source.id,
        target_id=source_target.id,
        access_strategy="direct",
    )
    _run, artifact, completed = catalog.finalize_successful_crawl(
        run.id,
        artifact=ArtifactInput(
            kind="archive",
            format="zip",
            sha256="a" * 64,
            byte_size=128,
            storage_backend="local",
            locator="discovery-service-fixture.zip",
            state="present",
        ),
        page_count=1,
    )

    state["document"] = _document(row_count=4, free_positions=(1, 2))
    refreshed = await service.discover(browser_page, target, "incremental")
    assert refreshed.complete is None and refreshed.observed_count == 4
    changed = catalog.find_source("mangapark", f"{WORK_ID}:383002")
    assert changed is not None
    assert changed.access_mode == "free" and changed.available is True
    assert catalog.get_work(catalog.get_item(item.id).work_id).title == (
        "Manually corrected title"
    )
    preserved = catalog.get_item(item.id)
    assert preserved.item_title == "Manual episode title"
    assert preserved.note == "Operator note"
    assert preserved.status == "completed"
    assert preserved.completed_at == completed.completed_at
    assert catalog.get_artifact(artifact.id) == artifact

    state["document"] = _document(row_count=4, malformed_position=3)
    failed = await service.discover(browser_page, target, "full")
    assert failed.complete is False and failed.stopped_reason == "incomplete"
    assert failed.observed_count == 0
    still_available = catalog.find_source("mangapark", f"{WORK_ID}:383002")
    assert still_available is not None
    assert still_available.available is True
    assert still_available.access_mode == "free"
    assert catalog.get_artifact(artifact.id) == artifact


async def test_oversized_dom_listing_is_rejected_before_row_serialization(
    browser_page, monkeypatch
) -> None:
    monkeypatch.setattr(mangapark_discovery, "STABILITY_INTERVAL_MS", 0)
    monkeypatch.setattr(mangapark_discovery, "MAX_LISTING_ROWS", 2)
    await _install_routes(browser_page, document=_document(row_count=3))
    await _use_fixture_transport(monkeypatch)

    with pytest.raises(DiscoveryIncompleteError, match="structure is incomplete"):
        await _records(browser_page)


async def test_registration_preview_scope_save_discovery_and_plan_are_isolated(
    browser_page, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(mangapark_discovery, "STABILITY_INTERVAL_MS", 0)
    await _install_routes(browser_page, document=_document(row_count=4))
    await _use_fixture_transport(monkeypatch)

    catalog_path = tmp_path / "catalog.sqlite"
    catalog = CatalogService(catalog_path)
    catalog.initialize()
    watchlist_path = tmp_path / "watchlist.yaml"
    watchlist_path.write_text("targets: []\n", encoding="utf-8")
    watchlist = WatchlistService(watchlist_path)
    base, revision = watchlist.read_snapshot()
    data = CatalogInventoryReader().read(catalog_path)
    resolver = UrlResolver(_discovery_registry())

    alias = f"{BASE}/title/{WORK_ID}/"
    resolution = resolver.resolve(alias)
    assert "mangapark" in PREVIEW_SITES
    assert resolution.status == "converted"
    assert resolution.discovery_url == f"{BASE}/title/{WORK_ID}"
    assert resolver.resolve(f"{BASE}/chapter/383001").status == "blocked"
    assert resolver.resolve("https://example.invalid/title/31705").status == "blocked"

    batch = BatchRegistrationDraft(base, revision, resolver, catalog_snapshot=data)
    row_id = batch.add_resolution(1, alias, resolution)
    batch.name_work(row_id, "mangapark-custom")
    batch.edit_candidate(
        row_id,
        label="Synthetic Manga Park Work",
        key="mangapark-registration",
    )
    batch.confirm(row_id)
    target, = batch.targets_for(row_id)

    listing = await ListingPreviewService(_discovery_registry()).preview_complete_listing(
        browser_page, target
    )
    assert listing.ready and len(listing.rows) == 4
    request, work_draft = detail_draft(batch, row_id)
    work_draft.set_listing(listing)
    ids_by_position = {row.site_position: row.external_id for row in listing.rows}
    excluded = ids_by_position[2]
    work_draft.apply_blocks(
        [
            DraftBlock(target.key, None, ids_by_position[1]),
            DraftBlock(target.key, ids_by_position[3], None),
        ]
    )
    work_preview = validate_work_snapshot(work_draft, data, revision)
    accept_detail(batch, request, work_preview, {target.key})
    scoped_target, = batch.works[row_id].detail.members
    assert scoped_target.work_key == "mangapark-custom"
    assert scoped_target.url == f"{BASE}/title/{WORK_ID}"
    assert scoped_target.discovery_scope is not None
    assert scoped_target.discovery_scope.excluded_external_ids == (excluded,)

    registration = RegistrationService(watchlist_path, catalog_path)
    before_watchlist = watchlist_path.read_bytes()
    before_catalog = catalog_path.read_bytes()
    cancelled_preview = registration.preview(batch, data=data)
    assert cancelled_preview.targets == (scoped_target,)
    assert watchlist_path.read_bytes() == before_watchlist
    assert catalog_path.read_bytes() == before_catalog
    # Discarding a preview has no persistence side effect; a second preview is
    # the explicit proposal passed to the atomic save operation.
    save_preview = registration.preview(batch, data=data)
    saved = registration.save(batch, save_preview)
    assert saved.verified
    registered_target, = watchlist.list_targets()
    assert registered_target == scoped_target
    assert catalog_path.read_bytes() == before_catalog

    discovery = DiscoveryService(catalog, _discovery_registry(), watchlist=watchlist)
    result = await discovery.discover(browser_page, registered_target, "full")
    assert result.complete is True and result.observed_count == 3
    assert catalog.find_source("mangapark", excluded) is None
    plan = BatchPlanner(
        catalog,
        _batch_policy_registry(),
        watchlist=watchlist,
        library_dir=tmp_path / "Books",
    ).plan(site="mangapark", selected_keys=(registered_target.key,))
    assert [candidate.external_id for candidate in plan.candidates] == [
        f"{WORK_ID}:383001"
    ]
    assert all(candidate.discovery_key == registered_target.key for candidate in plan.candidates)
