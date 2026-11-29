from __future__ import annotations

import pytest

from screenshot_crawler.discovery import (
    DiscoveredItem,
    DiscoveredRecord,
    DiscoveredSource,
    DiscoveryIncompleteError,
)
from screenshot_crawler.site_adapters.jumpplus.discovery import JumpPlusDiscoveryAdapter
from screenshot_crawler.site_adapters.zeblack.discovery import (
    ZEBLACK_API_HOST,
    ZEBLACK_CHAPTER_LIST_PATH,
    ZeblackDiscoveryAdapter,
)
from screenshot_crawler.watchlist import DiscoveryScope, WatchlistTarget
from screenshot_crawler.watchlist.work_edit import WorkDraft

pytestmark = pytest.mark.asyncio(loop_scope="module")


def _jumpplus_records(ids: list[str]) -> list[DiscoveredRecord]:
    return [
        DiscoveredRecord(
            item=DiscoveredItem(canonical_title="fixture", kind="episode", order_label=f"#{index + 1}"),
            source=DiscoveredSource(
                external_id=external_id,
                url=f"https://shonenjumpplus.com/episode/{external_id}",
                access_mode="free",
                available=True,
                global_display_position=len(ids) - index,
            ),
        )
        for index, external_id in enumerate(ids)
    ]


def _target(site: str, scope: DiscoveryScope | None = None) -> WatchlistTarget:
    return WatchlistTarget(
        key=f"{site}-fixture",
        work_key="fixture-work",
        site=site,
        url=(
            "https://shonenjumpplus.com/episode/123"
            if site == "jumpplus"
            else "https://zebrack-comic.shueisha.co.jp/title/5123/chapter/list"
        ),
        label="fixture",
        discovery_scope=scope,
    )


async def test_jumpplus_preview_prepare_replay_and_expiry_are_browser_backed(
    browser_page, monkeypatch
) -> None:
    await browser_page.set_content(
        '<main data-fixture-site="jumpplus"><ul><li>synthetic episode</li></ul></main>'
    )
    assert await browser_page.locator("main[data-fixture-site='jumpplus']").count() == 1
    adapter = JumpPlusDiscoveryAdapter()
    records = _jumpplus_records(["300", "200", "100"])
    calls = 0

    async def load_complete(*_args):
        nonlocal calls
        calls += 1
        return "series-fixture", records

    monkeypatch.setattr(adapter, "_load_complete_records", load_complete)
    target = _target("jumpplus", DiscoveryScope(excluded_external_ids=("200",)))
    preview = await adapter.preview_complete_listing(browser_page, _target("jumpplus"))
    assert preview.ready
    assert [row.site_position for row in preview.rows] == [3, 2, 1]

    malformed = _target("jumpplus", DiscoveryScope(excluded_external_ids=("999",)))
    await adapter.prepare_exclusion_preview(browser_page, malformed)
    with pytest.raises(DiscoveryIncompleteError, match="excluded episode"):
        _ = [record async for record in adapter.iter_records(browser_page, malformed, "full")]

    await adapter.prepare_exclusion_preview(browser_page, target)
    observed = [record async for record in adapter.iter_records(browser_page, target, "full")]
    assert [record.source.external_id for record in observed] == ["300", "100"]
    assert calls == 3  # standalone + malformed/normal preparations; replay rereads zero times

    await adapter.prepare_exclusion_preview(browser_page, target)
    adapter._exclusion_preview_cache["expires_at"] = 0
    with pytest.raises(DiscoveryIncompleteError, match="fresh prepared"):
        _ = [record async for record in adapter.iter_records(browser_page, target, "full")]


async def test_zeblack_preview_prepare_replay_and_target_mismatch_fail_closed(
    browser_page,
) -> None:
    adapter = ZeblackDiscoveryAdapter()
    target = _target("zeblack", DiscoveryScope(excluded_external_ids=("11",)))
    api_url = f"https://{ZEBLACK_API_HOST}{ZEBLACK_CHAPTER_LIST_PATH}"
    chapters = [(33, b"#7"), (11, b"Interlude"), (22, b"#1")]
    payload = bytearray()
    for chapter_id, label in chapters:
        # ChapterV3 fields 1 (ID), 2 (title ID 5123), 3 (name), 7 (canComment).
        record = bytes((0x08, chapter_id)) + b"\x10\x83\x28"
        record += bytes((0x1A, len(label))) + label + b"\x38\x01"
        payload.extend(bytes((0x0A, len(record))) + record)
    rows = "".join(f'<li id="chapter{chapter_id}">{label.decode()}</li>'
                   for chapter_id, label in chapters)
    calls = 0

    async def serve_list(route):
        nonlocal calls
        calls += 1
        await route.fulfill(
            body=f"<ul>{rows}</ul><script>fetch('{api_url}')</script>",
            content_type="text/html",
        )

    async def serve_api(route):
        await route.fulfill(
            body=bytes(payload),
            headers={"content-type": "application/protobuf", "access-control-allow-origin": "*"},
        )

    await browser_page.route(target.url, serve_list)
    await browser_page.route(api_url, serve_api)
    preview = await adapter.preview_complete_listing(browser_page, target)
    draft = WorkDraft((target,), target.work_key)
    draft.set_listing(preview)
    assert [row.external_id for row in preview.rows] == ["22", "11", "33"]
    assert [row.display_title for row in preview.rows] == ["#1", "Interlude", "#7"]
    assert [row.site_position for row in preview.rows] == [3, 2, 1]

    malformed = _target("zeblack", DiscoveryScope(excluded_external_ids=("999",)))
    await adapter.prepare_exclusion_preview(browser_page, malformed)
    with pytest.raises(DiscoveryIncompleteError, match="excluded chapter"):
        _ = [record async for record in adapter.iter_records(browser_page, malformed, "full")]

    await adapter.prepare_exclusion_preview(browser_page, target)
    observed = [record async for record in adapter.iter_records(browser_page, target, "full")]
    assert [record.source.external_id for record in observed] == ["22", "33"]
    assert [record.source.global_display_position for record in observed] == [3, 1]
    assert calls == 3

    await adapter.prepare_exclusion_preview(browser_page, target)
    mismatch = _target("zeblack", DiscoveryScope(excluded_external_ids=("33",)))
    with pytest.raises(DiscoveryIncompleteError, match="fresh prepared"):
        _ = [record async for record in adapter.iter_records(browser_page, mismatch, "full")]
    assert calls == 4
