from __future__ import annotations

import pytest

from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.site_adapters.championcross.discovery import (
    classify_championcross_access,
    is_known_championcross_missions_telemetry,
    parse_championcross_episode_url,
    parse_championcross_work_url,
    parse_range_map,
)

WORK_ID = "e1aa05ff39ede"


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
            "unknown",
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
