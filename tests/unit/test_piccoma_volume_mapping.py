from dataclasses import replace

import pytest

from screenshot_crawler.site_adapters.piccoma.volume_mapping import (
    ReferenceBook,
    ReferenceEpisode,
    _volume_number,
    product_id,
    resolve_ranges,
)


def test_explicit_groups_map_to_real_numbers_with_uncollected_tail():
    books = (ReferenceBook("9:30", "第1巻", 1, "cover-a"),
             ReferenceBook("9:31", "第2巻", 2, "cover-b"))
    episodes = (
        ReferenceEpisode("9:10", "第1話 (1)", 1, True, False, "episode-a"),
        ReferenceEpisode("9:11", "第1話 (2)", 2, False, True, "episode-b"),
        ReferenceEpisode("9:12", "第2話", 3, True, True, "episode-c"),
        ReferenceEpisode("9:13", "第3話", 4, False, False),
    )
    ranges, issues = resolve_ranges(episodes, books)
    assert [(item.volume, item.start.external_id, item.end.external_id) for item in ranges] == [
        (1, "9:10", "9:11"), (2, "9:12", "9:12"),
    ]
    assert issues


@pytest.mark.parametrize("fault", ["missing", "duplicate", "contradictory", "unmarked", "gap"])
def test_ambiguous_ranges_remain_unresolved(fault):
    books = (ReferenceBook("9:30", "第1巻", 1, "cover-a"),
             ReferenceBook("9:31", "第2巻", 2, "cover-b"))
    episodes = (ReferenceEpisode("9:10", "第1話", 1, True, True, "episode-a"),
                ReferenceEpisode("9:11", "第2話", 2, True, True, "episode-b"))
    if fault == "missing":
        books = (books[0], replace(books[1], number=3))
    if fault == "duplicate":
        books = (books[0], replace(books[1], cover=books[0].cover))
    if fault == "contradictory":
        episodes = (replace(episodes[0], cover=books[1].cover), episodes[1])
    if fault == "unmarked":
        episodes = (replace(episodes[0], last=False), episodes[1])
    if fault == "gap":
        episodes = (episodes[0], replace(episodes[1], position=3))
    ranges, issues = resolve_ranges(episodes, books)
    assert not ranges and issues


@pytest.mark.parametrize(("value", "expected"), [
    ("6633", "6633"), ("https://piccoma.com/web/product/6633/episodes?etype=E", "6633"),
    ("https://piccoma.com/web/product/6633?etype=episode", "6633"),
    ("https://piccoma.com/web/viewer/6633/367274", "6633"),
    ("https://piccoma.com.evil.test/web/product/6633", None),
    ("https://user@piccoma.com/web/product/6633", None),
    ("https://piccoma.com/web/product/6633/buy_bulk/episodes", None),
    ("https://piccoma.com/web/product/6633/episodes?next=viewer", None),
])
def test_strict_product_identity(value, expected):
    assert product_id(value) == expected


@pytest.mark.parametrize(("label", "expected"), [
    ("テスト １巻", 1), ("第２巻", 2), ("テスト（３）", 3), ("テスト 4", 4),
    ("テスト【通常版】 5巻", 5), ("テスト【フルカラー】5巻", None),
    ("特装版テスト 6巻", None), ("テスト～外伝～", None),
])
def test_volume_labels_prove_edition_and_number(label, expected):
    assert _volume_number(label, "テスト") == expected
