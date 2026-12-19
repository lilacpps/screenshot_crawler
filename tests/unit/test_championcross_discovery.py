from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from screenshot_crawler.discovery.models import DiscoverySourceSnapshot
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.site_adapters.championcross.discovery import (
    ChampioncrossAccessObservation,
    ChampioncrossDiscoveryAdapter,
    ChampioncrossListingRow,
    ChampioncrossNativeGrantObservation,
    _championcross_native_grant,
    _championcross_native_query,
    _ChampioncrossNativeListingObserver,
    _grant_fields,
    _NativeRequestMetadata,
    _NativeResponseObservation,
    classify_championcross_access,
    is_known_championcross_missions_telemetry,
    parse_championcross_episode_url,
    parse_championcross_work_url,
    parse_range_map,
)

WORK_ID = "e1aa05ff39ede"
EPISODE_ID = "9be2fa7797f29"
NOW = datetime(2026, 12, 18, tzinfo=UTC)


def test_championcross_urls_are_strict_and_work_urls_normalize_trailing_slash() -> None:
    assert parse_championcross_work_url(f"https://championcross.jp/series/{WORK_ID}/") == WORK_ID
    assert parse_championcross_work_url(f"http://championcross.jp/series/{WORK_ID}") is None
    assert parse_championcross_work_url(f"https://www.championcross.jp/series/{WORK_ID}") is None
    assert parse_championcross_work_url(f"https://championcross.jp:444/series/{WORK_ID}") is None
    assert parse_championcross_work_url(f"https://championcross.jp/series/{WORK_ID}?x=1") is None
    assert parse_championcross_work_url(f"https://championcross.jp/series/{WORK_ID}?") is None
    assert parse_championcross_work_url(f"https://u@championcross.jp/series/{WORK_ID}") is None
    assert parse_championcross_work_url(f"https://championcross.jp./series/{WORK_ID}") is None
    assert parse_championcross_work_url(f"https://championcross.jp/series/{WORK_ID};x") is None
    assert parse_championcross_episode_url("https://championcross.jp/episodes/9be2fa7797f29") == "9be2fa7797f29"
    assert parse_championcross_episode_url("https://championcross.jp/episodes/9be2fa7797f29#page") is None


def test_only_exact_missions_post_is_recognized_as_abort_only_telemetry() -> None:
    assert is_known_championcross_missions_telemetry(
        "POST", "https://championcross.jp/api/missions"
    )
    for method, url in (
        ("GET", "https://championcross.jp/api/missions"),
        ("POST", "https://championcross.jp/api/missions?x=1"),
        ("POST", "http://championcross.jp/api/missions"),
        ("POST", "https://championcross.jp/api/missions/"),
        ("POST", "https://championcross.jp/api/other"),
    ):
        assert not is_known_championcross_missions_telemetry(method, url)


def test_range_map_uses_declared_intervals_without_a_hardcoded_work_total() -> None:
    entries = [
        {"label": "1-30", "href": f"https://championcross.jp/series/{WORK_ID}/1", "class": ""},
        {"label": "31-32", "href": f"https://championcross.jp/series/{WORK_ID}/2", "class": ""},
        {"label": "...", "href": "", "raw_href": None, "class": "series-sort-link"},
        {"label": "最新話から", "href": f"https://championcross.jp/series/{WORK_ID}/new", "class": ""},
    ]
    ranges = parse_range_map(entries, work_id=WORK_ID)
    assert [(value.start_position, value.end_position) for value in ranges] == [(1, 30), (31, 32)]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            {
                "labels": ["無料"],
                "access_text": "無料",
                "free_badges": [{"text": "無料", "marker": "eliFreeBadge", "mode_free": True, "tag": "SPAN"}],
                "access_wrapper_shape_valid": True,
                "outside_access_marker_count": 0,
                "unknown_access_marker_count": 0,
                "free_badges_shape_valid": True,
                "quota_icons": {"eliWfIcon": 0, "eliIfIcon": 0},
                "access_icon_count": 0,
                "paid": {"root_count": 0, "item_count": 0, "all_price_marker_count": 0, "all_coin_marker_count": 0},
            },
            "free",
        ),
        (
            {
                "labels": [],
                "access_text": "",
                "free_badges": [],
                "access_wrapper_shape_valid": True,
                "outside_access_marker_count": 0,
                "unknown_access_marker_count": 0,
                "free_badges_shape_valid": False,
                "quota_icons": {"eliWfIcon": 1, "eliIfIcon": 1},
                "access_icon_count": 2,
                "quota_icon_markers_valid": True,
                "paid": {"root_count": 0, "item_count": 0, "all_price_marker_count": 0, "all_coin_marker_count": 0},
            },
            "quota",
        ),
        (
            {
                "labels": [],
                "access_text": "80",
                "free_badges": [],
                "access_wrapper_shape_valid": True,
                "outside_access_marker_count": 0,
                "unknown_access_marker_count": 0,
                "free_badges_shape_valid": False,
                "quota_icons": {"eliWfIcon": 0, "eliIfIcon": 0},
                "access_icon_count": 0,
                "paid": {
                    "root_count": 1,
                    "item_count": 1,
                    "price_marker_count": 1,
                    "coin_marker_count": 1,
                    "all_price_marker_count": 1,
                    "all_coin_marker_count": 1,
                    "tree_shape_valid": True,
                    "price": "80",
                },
            },
            "paid",
        ),
        (
            {
                "labels": ["今なら無料"],
                "access_text": "今なら無料",
                "free_badges": [{"text": "今なら無料", "marker": "eliFreeBadge", "mode_free": True, "tag": "SPAN"}],
                "access_wrapper_shape_valid": True,
                "outside_access_marker_count": 0,
                "unknown_access_marker_count": 0,
                "free_badges_shape_valid": True,
                "quota_icons": {"eliWfIcon": 0, "eliIfIcon": 0},
                "access_icon_count": 0,
                "paid": {"root_count": 0, "item_count": 0, "all_price_marker_count": 0, "all_coin_marker_count": 0},
            },
            "free",
        ),
        (
            {
                "labels": [],
                "access_text": "",
                "free_badges": [],
                "access_wrapper_shape_valid": True,
                "outside_access_marker_count": 0,
                "unknown_access_marker_count": 0,
                "free_badges_shape_valid": False,
                "quota_icons": {"eliWfIcon": 0, "eliIfIcon": 1},
                "access_icon_count": 1,
                "paid": {"root_count": 0, "item_count": 0, "all_price_marker_count": 0, "all_coin_marker_count": 0},
            },
            "unknown",
        ),
    ],
)
def test_access_classification_requires_exact_observed_markers(raw, expected: str) -> None:
    assert classify_championcross_access(raw).access_mode == expected


def test_range_map_rejects_gaps_duplicate_routes_and_ellipsis() -> None:
    good = [
        {"label": "1-30", "href": f"https://championcross.jp/series/{WORK_ID}/1", "class": ""},
        {"label": "31-32", "href": f"https://championcross.jp/series/{WORK_ID}/2", "class": ""},
        {"label": "...", "href": "", "raw_href": None, "class": "series-sort-link"},
        {"label": "最新話から", "href": f"https://championcross.jp/series/{WORK_ID}/new", "class": ""},
    ]
    for bad in (
        [good[0], {**good[1], "label": "32-33"}, good[2], good[3]],
        [good[0], {**good[1], "href": good[0]["href"]}, good[2], good[3]],
        [
            good[0],
            {"label": "...", "href": f"https://championcross.jp/series/{WORK_ID}/3", "raw_href": "/series/x", "class": "series-sort-link"},
            good[1],
            good[3],
        ],
        [good[0], good[2], {**good[2]}, good[1], good[3]],
    ):
        with pytest.raises(DiscoveryIncompleteError):
            parse_range_map(bad, work_id=WORK_ID)


def test_native_series_query_requires_exact_bounded_unique_keys() -> None:
    assert _championcross_native_query(
        f"https://championcross.jp/api/series/access?seriesHash={WORK_ID}&episodeFrom=63&episodeTo=67",
        work_id=WORK_ID,
    ) == (True, (63, 67))
    for query in (
        f"seriesHash={WORK_ID}&episodeFrom=1&episodeFrom=2&episodeTo=5",
        f"seriesHash={WORK_ID}&episodeFrom=0&episodeTo=5",
        f"seriesHash={WORK_ID}&episodeFrom=1&episodeTo=31",
        f"seriesHash={WORK_ID}&episodeFrom=1&episodeTo=5&extra=x",
        "seriesHash=wrong&episodeFrom=1&episodeTo=5",
    ):
        same_work, selected = _championcross_native_query(
            f"https://championcross.jp/api/series/access?{query}", work_id=WORK_ID
        )
        if "seriesHash=wrong" in query:
            assert not same_work
        else:
            assert same_work and selected is None


@pytest.mark.parametrize(
    ("access_type", "has_access", "timer", "expected"),
    [
        ("waitAndFree", True, 3600, "positive"),
        ("purchased", True, 1_296_000, "positive"),
        ("waitAndFree", True, 259_201, "unknown"),
        ("purchased", True, 1_296_001, "unknown"),
        ("waitAndFree", False, None, "negative"),
        ("paidContent", False, 0, "negative"),
        ("purchased", False, None, "unknown"),
        ("trial", True, None, "unknown"),
        ("waitAndFree", False, 5, "unknown"),
    ],
)
def test_native_grant_parser_keeps_only_bounded_positive_and_observed_negative(
    access_type, has_access, timer, expected
) -> None:
    row = {"episodeId": EPISODE_ID, "hasAccess": has_access, "accessType": access_type}
    if timer is not None:
        row["timeRemainingInSeconds"] = timer
    result = _championcross_native_grant(
        row, work_id=WORK_ID, started_at=NOW, now=NOW
    )
    assert result.state == expected
    if expected == "positive":
        assert result.expiry == NOW + timedelta(seconds=timer - 1)


def test_native_grant_unknown_or_display_proof_never_mutates_future_snapshot() -> None:
    future = NOW + timedelta(days=10)
    old = DiscoverySourceSnapshot(
        external_id=f"{WORK_ID}:{EPISODE_ID}",
        discovery_key="cc-test",
        access_mode="quota",
        available=True,
        access_granted_until=future,
    )
    unknown = ChampioncrossAccessObservation(
        "quota", native_grant=ChampioncrossNativeGrantObservation("unknown")
    )
    assert _grant_fields(unknown, previous=old, observed_at=NOW) == (None, False)
    display = ChampioncrossAccessObservation(
        "quota",
        rental_remaining=timedelta(days=2),
        rental_marker_present=True,
    )
    assert _grant_fields(display, previous=old, observed_at=NOW) == (future, True)


def test_fresh_native_grant_can_shorten_or_clear_snapshot_and_unknown_mode_stays_unknown() -> None:
    future = NOW + timedelta(days=10)
    old = DiscoverySourceSnapshot(
        external_id=f"{WORK_ID}:{EPISODE_ID}",
        discovery_key="cc-test",
        access_mode="unknown",
        available=True,
        access_granted_until=future,
    )
    positive = ChampioncrossAccessObservation(
        "unknown",
        native_grant=ChampioncrossNativeGrantObservation(
            "positive", NOW + timedelta(days=1)
        ),
    )
    assert _grant_fields(positive, previous=old, observed_at=NOW) == (
        NOW + timedelta(days=1), True
    )
    negative = ChampioncrossAccessObservation(
        "paid", native_grant=ChampioncrossNativeGrantObservation("negative")
    )
    assert _grant_fields(negative, previous=old, observed_at=NOW) == (None, True)


def test_snapshot_configuration_is_work_and_key_bound() -> None:
    adapter = ChampioncrossDiscoveryAdapter()
    from screenshot_crawler.watchlist import WatchlistTarget

    target = WatchlistTarget(
        key="cc-test", work_key=f"championcross:{WORK_ID}", site="championcross",
        url=f"https://championcross.jp/series/{WORK_ID}", label="Fixture",
    )
    snapshot = DiscoverySourceSnapshot(
        external_id=f"{WORK_ID}:{EPISODE_ID}", discovery_key=target.key,
        access_mode="quota", available=True, access_granted_until=NOW,
    )
    adapter.configure_source_snapshots(target, (snapshot,))
    assert adapter._source_snapshots == {snapshot.external_id: snapshot}
    with pytest.raises(DiscoveryIncompleteError):
        adapter.configure_source_snapshots(target, (snapshot, snapshot))


@pytest.mark.parametrize("pending_store", ["request", "incomplete_response"])
def test_unresolved_same_document_auth_invalidates_otherwise_positive_native_join(
    pending_store: str,
) -> None:
    class PageStub:
        def on(self, *_args) -> None:
            pass

        def remove_listener(self, *_args) -> None:
            pass

    document_url = f"https://championcross.jp/series/{WORK_ID}/1"
    observer = _ChampioncrossNativeListingObserver(
        PageStub(), work_id=WORK_ID, document_url=document_url
    )
    auth = _NativeRequestMetadata("auth", NOW - timedelta(seconds=2), document_url)
    series = _NativeRequestMetadata(
        "series", NOW - timedelta(seconds=1), document_url, (1, 1)
    )
    observer._responses.extend(
        [
            _NativeResponseObservation(auth, 200, account_id=123),
            _NativeResponseObservation(
                series,
                200,
                payload={
                    "data": [
                        {
                            "episodeId": EPISODE_ID,
                            "hasAccess": True,
                            "accessType": "purchased",
                            "timeRemainingInSeconds": 3600,
                        }
                    ]
                },
            ),
        ]
    )
    unresolved = _NativeRequestMetadata("auth", NOW, document_url)
    if pending_store == "request":
        observer._requests[42] = unresolved
    else:
        observer._incomplete_responses.append(unresolved)
    rows = [
        ChampioncrossListingRow(
            episode_id=EPISODE_ID,
            title="Fixture episode",
            access=ChampioncrossAccessObservation("quota"),
            global_position=1,
        )
    ]

    result = asyncio.run(observer.grants_for_rows(rows))
    assert result[EPISODE_ID].state == "unknown"
