from __future__ import annotations

import json
from pathlib import Path

import pytest

from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.discovery import (
    DiscoveryAdapterRegistry,
)
from screenshot_crawler.site_adapters.magapoke.discovery import (
    MagapokeDiscoveryAdapter,
)
from screenshot_crawler.watchlist import DiscoveryScope, WatchlistTarget
from tests.helpers.acquisition_scope import synthetic_discovery_service

pytestmark = pytest.mark.asyncio(loop_scope="module")

TARGET_URL = "https://pocket.shonenmagazine.com/title/00695/episode/244815"


def _row(
    episode_id: str,
    title: str,
    icon_class: str | None = None,
    icon_text: str = "",
    published_date: str | None = None,
) -> str:
    icon = ""
    if icon_class:
        icon = f'<div class="c-episode-item__ico {icon_class}"></div>'
        if icon_class.endswith("--renting"):
            icon += (
                '<div class="c-episode-item__label02-txt">'
                f'<div class="c-episode-item__txt c-episode-item__txt--renting">{icon_text}</div>'
                '</div>'
            )
        elif icon_text:
            icon += icon_text
    return f"""
      <li class="c-episode-items__item">
        <a class="c-episode-item" href="/title/00695/episode/{episode_id}">
          <div class="c-episode-item__detail">
            <h2 class="c-episode-item__ttl">{title}</h2>
            {f'<p class="c-episode-item__date">{published_date}</p>' if published_date else ''}
            <div class="c-episode-item__label02">{icon}</div>
          </div>
        </a>
      </li>
    """


def _listing_html(
    *,
    duplicate: bool = False,
    wrong_work: bool = False,
    no_progress: bool = False,
    split_list_containers: bool = False,
    special_title: str | None = None,
    tail_icon_class: str | None = None,
) -> str:
    first = _row(
        "244819",
        "【第５話】「最新」(1)",
        "c-episode-item__ico--point",
        "90",
        "2026/09/22",
    )
    tail_id = "999001" if wrong_work else "244815"
    tail_href = f"/title/{'99999' if wrong_work else '00695'}/episode/{tail_id}"
    tail = f"""
      <li class="c-episode-items__item">
        <a class="c-episode-item" href="{tail_href}">
          <div class="c-episode-item__detail">
            <h2 class="c-episode-item__ttl">【第１話】「起点」(1)</h2>
            {f'<div class="c-episode-item__ico {tail_icon_class}">5p</div>' if tail_icon_class else ''}
          </div>
        </a>
      </li>
    """
    duplicate_tail = tail if duplicate else ""
    middle_title_literal = json.dumps(special_title or "【第３話】「三」(1)")
    second_list = ""
    if split_list_containers:
        second_list = f'''
        <div class="p-episode__list">
          <ul class="c-episode-items">{_row("244814", "前編")}</ul>
        </div>
        '''
    no_progress_script = "" if no_progress else """
        const makeRow = (id, title, iconClass, text = '') => `
          <li class="c-episode-items__item">
            <a class="c-episode-item" href="/title/00695/episode/${id}">
              <div class="c-episode-item__detail">
                <h2 class="c-episode-item__ttl">${title}</h2>
                <div class="c-episode-item__label02">
                  ${iconClass ? `<div class="c-episode-item__ico ${iconClass}"></div>${iconClass.endsWith('--renting') ? `<div class="c-episode-item__label02-txt"><div class="c-episode-item__txt c-episode-item__txt--renting">${text}</div></div>` : text}` : ''}
                </div>
              </div>
            </a>
          </li>`;
        let expansion = 0;
        document.querySelector('#more').addEventListener('click', () => {
          if (expansion === 0) {
            tail.insertAdjacentHTML('beforebegin', makeRow('244818', '【第４話】「四」(1)', 'c-episode-item__ico--ticket-free'));
            tail.insertAdjacentHTML('beforebegin', makeRow('244817', __MAGAPOKE_SPECIAL_TITLE__, 'c-episode-item__ico--renting', 'あと71時間'));
            expansion += 1;
          } else if (expansion === 1) {
            tail.insertAdjacentHTML('beforebegin', makeRow('244816', '【第２話】「二」(1)', 'c-episode-item__ico--free'));
            document.querySelector('#more').remove();
            expansion += 1;
          }
        });
    """
    no_progress_script = no_progress_script.replace(
        "__MAGAPOKE_SPECIAL_TITLE__", middle_title_literal
    )
    return f"""
    <html><head><title>fixture</title></head><body>
      <h1 class="p-episode__comic-ttl">Fixture Work</h1>
      <div class="p-episode__sec">
        <div class="p-episode__list">
          <ul class="c-episode-items">{first}{tail}{duplicate_tail}</ul>
          <button id="more" class="p-episode__more-btn">もっと見る</button>
        </div>
        {second_list}
      </div>
      <div class="p-episode__sec" style="display:none">
        <button class="p-episode__more-btn">もっと見る</button>
      </div>
      <script>
        const tail = document.querySelector('.c-episode-items > li:last-child');
        {no_progress_script}
      </script>
    </body></html>
    """


def _target(*, discovery_scope: DiscoveryScope | None = None) -> WatchlistTarget:
    return WatchlistTarget(
        key="magapoke-fixture",
        work_key="magapoke-work",
        site="magapoke",
        url=TARGET_URL,
        label="Fixture Work",
        discovery_scope=discovery_scope,
    )


def _incremental_listing_html(
    newest: list[str], later: list[list[str]], oldest: list[str],
    *, stalled: bool = False,
) -> str:
    def rows(ids: list[str]) -> str:
        return "".join(_row(episode_id, f"Episode {episode_id}") for episode_id in ids)

    batches = json.dumps([rows(ids) for ids in later]).replace("</", "<\\/")
    return f"""
    <h1 class="p-episode__comic-ttl">Fixture Work</h1>
    <div class="p-episode__sec">
      <div class="p-episode__list">
        <ul id="newest" class="c-episode-items">{rows(newest)}</ul>
      </div>
      <div class="p-episode__more">
        <button id="expand" class="p-episode__more-btn">もっと見る</button>
      </div>
      <div id="oldest" class="p-episode__list">
        <ul class="c-episode-items">{rows(oldest)}</ul>
      </div>
    </div>
    <script>
      const batches = {batches};
      const button = document.querySelector('#expand');
      const newest = document.querySelector('#newest');
      const oldest = document.querySelector('#oldest');
      window.expansions = [];
      button.addEventListener('click', event => {{
        window.expansions.push({{trusted: event.isTrusted, detail: event.detail}});
        if ({json.dumps(stalled)}) return;
        newest.insertAdjacentHTML('beforeend', batches.shift());
        if (batches.length === 0) {{
          newest.append(...oldest.querySelector('ul').children);
          oldest.remove();
          button.parentElement.remove();
        }}
      }});
    </script>
    """


async def _install_route(page, html: str) -> None:
    async def fulfill(route) -> None:
        await route.fulfill(body=html, content_type="text/html; charset=utf-8")

    await page.route("https://pocket.shonenmagazine.com/**", fulfill)


@pytest.mark.parametrize("tail_icon_class,tail_access", [
    (None, "unknown"),
    ("c-episode-item__ico--get-point", "free"),
    ("c-episode-item__ico--get-point c-episode-item__ico--free", "free"),
    ("c-episode-item__ico--purchased", "owned"),
])
async def test_magapoke_full_discovery_expands_validates_and_syncs_catalog(
    browser_page,
    tmp_path: Path,
    tail_icon_class: str | None,
    tail_access: str,
) -> None:
    await _install_route(browser_page, _listing_html(tail_icon_class=tail_icon_class))
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, _target(), "full"
    )

    assert result.complete is True
    assert result.observed_count == 5
    assert result.stopped_reason == "exhausted"
    assert [source.external_id for source in catalog.list_sources()] == [
        "244819",
        "244818",
        "244817",
        "244816",
        "244815",
    ]
    assert [source.access_mode for source in catalog.list_sources()] == [
        "paid",
        "quota",
        "quota",
        "free",
        tail_access,
    ]
    sources = catalog.list_sources()
    assert sources[1].access_granted_until is None
    assert sources[-1].access_granted_until is None
    assert sources[2].access_granted_until is not None
    assert sources[2].access_granted_until.endswith("+09:00")
    assert sources[0].published_at == "2026-09-22T00:00:00+09:00"
    assert all(item.order_key is None for item in catalog.list_items())
    assert [item.order_label for item in catalog.list_items()] == [
        "【第５話】「最新」(1)",
        "【第４話】「四」(1)",
        "【第３話】「三」(1)",
        "【第２話】「二」(1)",
        "【第１話】「起点」(1)",
    ]


async def test_magapoke_complete_listing_preview_is_read_only(
    browser_page,
    tmp_path: Path,
) -> None:
    await _install_route(browser_page, _listing_html())
    adapter = MagapokeDiscoveryAdapter()
    preview = await adapter.preview_complete_listing(browser_page, _target())

    assert preview.ready is True
    assert preview.site == "magapoke"
    assert preview.listing_identity == "magapoke-title:00695"
    assert [row.external_id for row in preview.rows] == [
        "244819",
        "244818",
        "244817",
        "244816",
        "244815",
    ]
    assert [row.site_position for row in preview.rows] == [5, 4, 3, 2, 1]
    assert len(preview.digest or "") == 64
    assert not (tmp_path / "catalog.sqlite").exists()
    assert not (tmp_path / "watchlist.yaml").exists()


async def test_magapoke_exclusion_only_scope_preflights_and_skips_catalog_upsert(
    browser_page,
    tmp_path: Path,
) -> None:
    await _install_route(browser_page, _listing_html())
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)
    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page,
        _target(discovery_scope=DiscoveryScope(excluded_external_ids=("244817",))),
        "full",
    )

    assert result.complete is True
    assert [source.external_id for source in catalog.list_sources()] == [
        "244819",
        "244818",
        "244816",
        "244815",
    ]


async def test_magapoke_unknown_exclusion_fails_before_catalog_creation(
    browser_page,
    tmp_path: Path,
) -> None:
    await _install_route(browser_page, _listing_html())
    catalog_path = tmp_path / "catalog.sqlite"
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)
    result = await synthetic_discovery_service(CatalogService(catalog_path), registry).discover(
        browser_page,
        _target(discovery_scope=DiscoveryScope(excluded_external_ids=("missing",))),
        "full",
    )

    assert result.complete is False
    assert result.error is not None and "absent" in result.error
    assert not catalog_path.exists()


@pytest.mark.parametrize(("sizes", "expected_expansions"), [
    ((5, 2, 2), 0),
    ((2, 3, 2, 2), 1),
    ((1, 2, 2, 4), 2),
])
async def test_magapoke_incremental_expands_only_until_generic_known_streak(
    browser_page,
    tmp_path: Path,
    sizes: tuple[int, ...],
    expected_expansions: int,
) -> None:
    newest_first = [
        "244829", "244826", "244825", "244827", "244822",
        "244821", "244820", "244819", "244818", "244815",
    ]
    batches = []
    start = 0
    for size in sizes:
        batches.append(newest_first[start:start + size])
        start += size
    oldest = newest_first[start:]
    await _install_route(browser_page, _incremental_listing_html(batches[0], batches[1:], oldest))
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)
    service = synthetic_discovery_service(catalog, registry)

    full = await service.discover(browser_page, _target(), "full")
    assert full.complete is True
    assert [source.external_id for source in catalog.list_sources()] == newest_first
    assert await browser_page.evaluate("window.expansions") == [
        {"trusted": True, "detail": 0}
    ] * (len(sizes) - 1)
    before = {source.external_id: source.last_seen_at for source in catalog.list_sources()}
    result = await service.discover(browser_page, _target(), "incremental")

    assert result.complete is None
    assert result.observed_count == 5
    assert result.known_count == 5
    assert result.stopped_reason == "known_streak"
    assert await browser_page.evaluate("window.expansions") == [
        {"trusted": True, "detail": 0}
    ] * expected_expansions
    assert await browser_page.locator("#expand").is_visible()
    refreshed = [
        source.external_id for source in catalog.list_sources()
        if source.last_seen_at != before[source.external_id]
    ]
    assert refreshed == newest_first[:5]


async def test_magapoke_incremental_reports_stalled_expansion_after_latest_prefix(
    browser_page, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _install_route(
        browser_page,
        _incremental_listing_html(["244819"], [["244818"]], ["244815"], stalled=True),
    )
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)
    monkeypatch.setattr(
        "screenshot_crawler.site_adapters.magapoke.discovery.WAIT_TIMEOUT_MS", 250,
    )

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, _target(), "incremental"
    )

    assert result.stopped_reason == "incomplete"
    assert result.error == "Magapoke episode-list expansion did not add new episode identities"
    assert result.observed_count == result.new_count == 1
    assert [source.external_id for source in catalog.list_sources()] == ["244819"]
    assert await browser_page.evaluate("window.expansions") == [{"trusted": True, "detail": 0}]


@pytest.mark.parametrize(
    ("scope", "expected_ids"),
    [
        (
            DiscoveryScope(
                from_url="https://pocket.shonenmagazine.com/title/00695/episode/244818",
                through_url="https://pocket.shonenmagazine.com/title/00695/episode/244816",
            ),
            ["244818", "244817", "244816"],
        ),
        (
            DiscoveryScope(
                from_url="https://pocket.shonenmagazine.com/title/00695/episode/244817"
            ),
            ["244817", "244816", "244815"],
        ),
        (
            DiscoveryScope(
                through_url="https://pocket.shonenmagazine.com/title/00695/episode/244817"
            ),
            ["244819", "244818", "244817"],
        ),
        (
            DiscoveryScope(
                from_url="https://pocket.shonenmagazine.com/title/00695/episode/244817",
                through_url="https://pocket.shonenmagazine.com/title/00695/episode/244817",
            ),
            ["244817"],
        ),
    ],
)
async def test_magapoke_bounded_scope_selects_inclusive_latest_first_range(
    browser_page,
    tmp_path: Path,
    scope: DiscoveryScope,
    expected_ids: list[str],
) -> None:
    await _install_route(browser_page, _listing_html())
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, _target(discovery_scope=scope), "full"
    )

    assert result.complete is True
    assert result.stopped_reason == "exhausted"
    assert [source.external_id for source in catalog.list_sources()] == expected_ids


async def test_magapoke_bounded_scope_includes_special_title_by_episode_identity(
    browser_page,
    tmp_path: Path,
) -> None:
    await _install_route(browser_page, _listing_html(special_title="番外編"))
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)
    scope = DiscoveryScope(
        from_url="https://pocket.shonenmagazine.com/title/00695/episode/244818",
        through_url="https://pocket.shonenmagazine.com/title/00695/episode/244816",
    )

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, _target(discovery_scope=scope), "full"
    )

    assert result.complete is True
    assert [source.external_id for source in catalog.list_sources()] == [
        "244818",
        "244817",
        "244816",
    ]
    assert [item.order_label for item in catalog.list_items()] == [
        "【第４話】「四」(1)",
        "番外編",
        "【第２話】「二」(1)",
    ]


@pytest.mark.parametrize(
    "scope",
    [
        DiscoveryScope(
            from_url="https://example.test/title/00695/episode/244817"
        ),
        DiscoveryScope(
            from_url="https://pocket.shonenmagazine.com/title/99999/episode/244817"
        ),
        DiscoveryScope(
            from_url="https://pocket.shonenmagazine.com/title/00695/episode/999999"
        ),
        DiscoveryScope(
            through_url="https://pocket.shonenmagazine.com/title/00695/episode/999999"
        ),
        DiscoveryScope(
            from_url="https://pocket.shonenmagazine.com/title/00695/episode/244816",
            through_url="https://pocket.shonenmagazine.com/title/00695/episode/244818",
        ),
    ],
)
async def test_magapoke_bounded_invalid_scope_fails_closed_without_partial_catalog_write(
    browser_page,
    tmp_path: Path,
    scope: DiscoveryScope,
) -> None:
    await _install_route(browser_page, _listing_html())
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, _target(discovery_scope=scope), "full"
    )

    assert result.complete is False
    assert result.stopped_reason == "incomplete"
    assert catalog.list_items() == []
    assert catalog.list_sources() == []
    assert catalog.list_source_targets() == []


async def test_magapoke_bounded_incremental_yields_only_scope_before_generic_streak(
    browser_page,
    tmp_path: Path,
) -> None:
    await _install_route(browser_page, _listing_html())
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)
    service = synthetic_discovery_service(catalog, registry)

    await service.discover(browser_page, _target(), "full")
    scope = DiscoveryScope(
        through_url="https://pocket.shonenmagazine.com/title/00695/episode/244817"
    )
    result = await service.discover(
        browser_page, _target(discovery_scope=scope), "incremental"
    )

    assert result.complete is None
    assert result.observed_count == 3
    assert result.known_count == 3
    assert result.stopped_reason == "exhausted"


async def test_magapoke_handles_multiple_list_containers_in_one_section(
    browser_page,
    tmp_path: Path,
) -> None:
    await _install_route(browser_page, _listing_html(split_list_containers=True))
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, _target(), "full"
    )

    assert result.complete is True
    assert [source.external_id for source in catalog.list_sources()] == [
        "244819",
        "244818",
        "244817",
        "244816",
        "244815",
        "244814",
    ]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"duplicate": True}, "duplicate"),
        ({"wrong_work": True}, "different title_id"),
    ],
)
async def test_magapoke_invalid_identity_is_incomplete_without_partial_catalog_write(
    browser_page,
    tmp_path: Path,
    kwargs: dict[str, bool],
    message: str,
) -> None:
    await _install_route(browser_page, _listing_html(**kwargs))
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, _target(), "full"
    )

    assert result.complete is False
    assert result.stopped_reason == "incomplete"
    assert catalog.list_sources() == []
    assert message in " ".join(result.warnings) or result.observed_count == 0


async def test_magapoke_no_progress_is_incomplete(
    browser_page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "screenshot_crawler.site_adapters.magapoke.discovery.WAIT_TIMEOUT_MS",
        200,
    )
    monkeypatch.setattr(
        "screenshot_crawler.site_adapters.magapoke.discovery.POLL_INTERVAL_MS",
        20,
    )
    await _install_route(browser_page, _listing_html(no_progress=True))
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("magapoke", MagapokeDiscoveryAdapter)

    result = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, _target(), "full"
    )

    assert result.complete is False
    assert result.stopped_reason == "incomplete"
    assert catalog.list_sources() == []
