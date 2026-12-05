from __future__ import annotations

import asyncio

import pytest

from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.site_adapters.mangapark.discovery import (
    MangaParkDiscoveryAdapter,
    _apply_discovery_scope,
    _parse_row_snapshots,
    _records_from_rows,
    _snapshot_listing,
    canonical_mangapark_work_url,
    classify_mangapark_access,
    mangapark_source_url,
    parse_mangapark_episode_url,
    parse_mangapark_source_url,
    parse_mangapark_work_url,
)
from screenshot_crawler.watchlist import DiscoveryScope, WatchlistTarget


def _raw_row(
    episode_id: str,
    position: int,
    *,
    badge_state: str = "absent",
    date_state: str = "present",
    title: str | None = None,
) -> dict[str, object]:
    return {
        "episode_id": episode_id,
        "episode_url": f"/chapter/{episode_id}",
        "native_position": str(position),
        "title": title or f"第{position}話",
        "date_state": date_state,
        "date_value": "2026/1/2" if date_state == "present" else None,
        "badge_state": badge_state,
    }


def _records(*rows):
    parsed_rows = _parse_row_snapshots(list(rows), work_id="31705")
    return _records_from_rows(
        rows_oldest_first=parsed_rows,
        work_id="31705",
        work_title="Synthetic Work",
    )


def test_mangapark_work_and_source_urls_are_strict() -> None:
    assert parse_mangapark_work_url("https://manga-park.com/title/31705/") == "31705"
    assert canonical_mangapark_work_url("https://manga-park.com/title/31705/") == (
        "https://manga-park.com/title/31705"
    )
    assert parse_mangapark_episode_url("https://manga-park.com/chapter/383632") == "383632"
    assert mangapark_source_url("31705", "383632") == (
        "https://manga-park.com/title/31705#chapter-383632"
    )
    assert parse_mangapark_source_url(
        "https://manga-park.com/title/31705#chapter-383632"
    ) == ("31705", "383632")
    for url in (
        "http://manga-park.com/title/31705",
        "https://www.manga-park.com/title/31705",
        "https://manga-park.com:444/title/31705",
        "https://user@manga-park.com/title/31705",
        "https://manga-park.com./title/31705",
        "https://manga-park.com/title/31705?",
        "https://manga-park.com/title/31705?from=home",
        "https://manga-park.com/title/031705",
        "https://manga-park.com/title/31705#section",
    ):
        assert parse_mangapark_work_url(url) is None
    for url in (
        "https://manga-park.com/chapter/383632?",
        "https://manga-park.com/chapter/383632#page=2",
        "https://manga-park.com/title/31705#chapter-0383632",
        "https://manga-park.com/title/31705?x=1#chapter-383632",
        "https://manga-park.com/title/31705#chapter-383632\n",
        "https://manga-park.com/title/31705\\#chapter-383632",
    ):
        assert parse_mangapark_source_url(url) is None


def test_registration_accepts_only_a_work_url() -> None:
    adapter = MangaParkDiscoveryAdapter()
    resolution = adapter.resolve_registration_url(
        "https://manga-park.com/title/31705/"
    )
    assert resolution.status == "converted"
    assert resolution.site_work_identity == "mangapark-title:31705"
    assert resolution.discovery_url == "https://manga-park.com/title/31705"
    chapter = adapter.resolve_registration_url("https://manga-park.com/chapter/383632")
    assert chapter.status == "blocked"
    assert chapter.blockers


@pytest.mark.parametrize(
    ("badge", "date", "expected"),
    [
        ("free", "present", "free"),
        ("free", "absent", "free"),
        ("free", "unknown", "free"),
        ("absent", "present", "quota"),
        ("absent", "absent", "paid"),
        ("absent", "unknown", "unknown"),
        ("unknown", "present", "unknown"),
        ("unknown", "absent", "unknown"),
    ],
)
def test_free_badge_has_precedence_over_only_the_episode_date_field(
    badge, date, expected
) -> None:
    assert classify_mangapark_access(badge_state=badge, date_state=date) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026/12/5", ("present", "2026-12-05")),
        ("2024/2/29", ("present", "2024-02-29")),
        ("", ("unknown", None)),
        ("2026/2/29", ("unknown", None)),
        ("2026-12-05", ("unknown", None)),
        (None, ("unknown", None)),
    ],
)
def test_row_date_parser_distinguishes_valid_calendar_dates(value, expected) -> None:
    from screenshot_crawler.site_adapters.mangapark.discovery import _date_state

    assert _date_state(value) == expected


def test_snapshot_requires_complete_contiguous_unique_native_rows() -> None:
    rows = (
        _raw_row("383632", 1, badge_state="free", title="Chapter I Part A"),
        _raw_row("383641", 2, title="Same title"),
        _raw_row("384319", 3, date_state="absent", title="Same title"),
    )
    parsed = _parse_row_snapshots(list(rows), work_id="31705")
    assert [row.global_position for row in parsed] == [1, 2, 3]
    assert [row.title for row in parsed] == ["Chapter I Part A", "Same title", "Same title"]
    assert [row.access_mode for row in parsed] == ["free", "quota", "paid"]
    for invalid in (
        [rows[0], rows[0]],
        [rows[0], _raw_row("383641", 3)],
        [rows[0], {**rows[1], "episode_url": "/chapter/384319"}],
        [rows[0], {**rows[1], "title": "  "}],
        [rows[0], {**rows[1], "badge_state": "unrecognized"}],
        [],
    ):
        with pytest.raises(DiscoveryIncompleteError):
            _parse_row_snapshots(invalid, work_id="31705")


def test_records_keep_native_identity_and_oldest_first_global_positions() -> None:
    records = _records(
        _raw_row("383632", 1, badge_state="free", title="Chapter I Part A"),
        _raw_row("383641", 2, title="Same title"),
    )
    assert [record.source.external_id for record in records] == [
        "31705:383641",
        "31705:383632",
    ]
    assert [record.source.global_display_position for record in records] == [2, 1]
    assert [record.source.access_mode for record in records] == ["quota", "free"]
    assert [record.item.canonical_title for record in records] == [
        "Synthetic Work",
        "Synthetic Work",
    ]
    assert records[1].source.url.endswith("#chapter-383632")
    assert all(record.source.available is True for record in records)
    assert all(record.source.free_until is None for record in records)
    assert all(record.source.access_granted_until is None for record in records)


def test_bounded_discovery_uses_work_scoped_source_locators() -> None:
    records = _records(
        _raw_row("383632", 1),
        _raw_row("383641", 2),
        _raw_row("384319", 3),
    )
    target = WatchlistTarget(
        key="sample",
        work_key="mangapark:31705",
        site="mangapark",
        url="https://manga-park.com/title/31705",
        label="Sample",
        discovery_scope=DiscoveryScope(
            from_url=mangapark_source_url("31705", "384319"),
            through_url=mangapark_source_url("31705", "383641"),
        ),
    )
    selected = _apply_discovery_scope(
        records,
        scope=target.discovery_scope,
        work_id="31705",
    )
    assert [record.source.external_id for record in selected] == [
        "31705:384319",
        "31705:383641",
    ]
    with pytest.raises(DiscoveryIncompleteError):
        _apply_discovery_scope(
            records,
            scope=DiscoveryScope(
                from_url=mangapark_source_url("99999", "383641")
            ),
            work_id="31705",
        )


def test_empty_free_set_does_not_remove_nonfree_discovery_records() -> None:
    records = _records(
        _raw_row("383632", 1),
        _raw_row("383641", 2, date_state="absent"),
    )
    assert len(records) == 2
    assert {record.source.access_mode for record in records} == {"quota", "paid"}


@pytest.mark.asyncio
async def test_listing_snapshot_evaluation_has_a_bounded_timeout(monkeypatch) -> None:
    class SlowPage:
        async def evaluate(self, *_args):
            await asyncio.sleep(0.05)

    monkeypatch.setattr(
        "screenshot_crawler.site_adapters.mangapark.discovery.OBSERVATION_TIMEOUT_SECONDS",
        0.001,
    )
    with pytest.raises(DiscoveryIncompleteError, match="snapshot timed out"):
        await _snapshot_listing(SlowPage())
