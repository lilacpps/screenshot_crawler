from dataclasses import replace

import pytest

from screenshot_crawler.site_adapters.piccoma import volume_mapping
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


@pytest.mark.parametrize("pending_book", [False, True])
@pytest.mark.parametrize("fault", [
    "missing", "duplicate", "contradictory", "unmarked", "gap", "no_markers", "open_end", "tail",
])
def test_ambiguous_ranges_remain_unresolved(fault, pending_book):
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
    if fault == "no_markers":
        episodes = tuple(replace(episode, first=False, last=False) for episode in episodes)
    if fault == "open_end":
        episodes = (episodes[0], replace(episodes[1], last=False))
    if fault == "tail":
        episodes = (*episodes, ReferenceEpisode("9:12", "第3話", 3, False, False))
    if pending_book:
        books = (*books, ReferenceBook("9:32", "第3巻", 3, "cover-c"))
    ranges, issues = resolve_ranges(episodes, books)
    # The existing complete-book/unmarked-tail result remains an unusable reference.
    assert issues
    assert bool(ranges) == (fault == "tail" and not pending_book)


def test_complete_episode_listing_maps_only_the_available_volume_prefix():
    from screenshot_crawler.maintenance.volume_builder.matching import reference_from_data
    from screenshot_crawler.maintenance.volume_builder.piccoma_reference import has_numbered_ranges

    books = tuple(ReferenceBook(f"9:b{number}", f"第{number}巻", number, f"cover-{number}")
                  for number in range(1, 4))
    episodes = (
        ReferenceEpisode("9:10", "第1話", 1, True, True, "episode-a"),
        ReferenceEpisode("9:11", "第2話", 2, True, False, "episode-b"),
        ReferenceEpisode("9:12", "第3話", 3, False, True, "episode-c"),
    )
    reference = volume_mapping.make_reference("9", ("合成作品", None, episodes), ("合成作品", books))
    assert not reference.issues and has_numbered_ranges(reference)
    assert [(area.volume, area.start.position, area.end.position) for area in reference.ranges] == [
        (1, 1, 1), (2, 2, 3),
    ]
    assert reference.unmapped_books == (books[-1],)
    assert "第3巻" in reference.notices[0] and "自動照合の対象外" in reference.notices[0]
    saved = reference.to_dict()
    assert saved["notices"] == list(reference.notices)
    assert reference_from_data(saved) == reference
    # Existing saved observations are revalidated from their evidence, not old derived results.
    saved.pop("notices")
    saved.update(ranges=[], issues=["全巻に対応する話一覧の開始・終了標識がそろっていません。"])
    assert reference_from_data(saved) == reference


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


@pytest.mark.parametrize(("product", "title", "label", "expected"), [
    ("4922", "NOT LIVES", "NOT LIVES -ノットライヴス-(10)", 10),
    ("5449", "タブー・タトゥー", "タブー・タトゥー TABOO TATTOO ０１", 1),
    ("50653", "DearS", "DearS 08", 8),
    ("132445", "偽聖女クソオブザイヤー",
     "偽聖女クソオブザイヤー 5　理想の聖女？　残念、偽聖女でした！", 5),
    ("9", "NOT LIVES", "NOT LIVES -ノットライヴス-(10)", None),
    ("5449", "タブー・タトゥー 完全版", "タブー・タトゥー 完全版 TABOO TATTOO 01", None),
    ("50653", "DearS", "DearS 00", None),
    ("132445", "偽聖女クソオブザイヤー", "偽聖女クソオブザイヤー 5 限定版", None),
])
def test_numbered_label_affixes_match_the_observed_edition(product, title, label, expected):
    assert _volume_number(label, title, product=product) == expected


@pytest.mark.parametrize("fault", [
    None, "different_product", "absent", "wrong_label", "invented_number", "in_middle",
])
def test_named_supplement_is_a_separate_reference(fault):
    product = "15876"
    episodes = tuple(
        ReferenceEpisode(f"{product}:{number}", "合成話", number, True, True, f"episode-{number}")
        for number in range(1, 14)
    )
    numbered = tuple(
        ReferenceBook(f"{product}:b{number}", f"第{number}巻", number, f"cover-{number}")
        for number in range(1, 13)
    )
    supplement = ReferenceBook(f"{product}:sp", "がっこうぐらし！～おたより～", None, "special")
    books = (*numbered, supplement)
    if fault == "different_product":
        product = "15877"
    elif fault == "absent":
        books = numbered
    elif fault == "wrong_label":
        books = (*numbered, replace(supplement, label="未確認の特別巻"))
    elif fault == "invented_number":
        books = (*numbered, replace(supplement, number=13))
    elif fault == "in_middle":
        books = (*numbered[:6], supplement, *numbered[6:])
    ranges, issues = resolve_ranges(episodes, books, product=product)
    if fault:
        assert not ranges and issues
    else:
        assert not issues
        assert [entry.volume for entry in ranges] == [*range(1, 13), None]
        assert ranges[11].end.position == 12
        assert ranges[-1].label == supplement.label
        assert ranges[-1].start.position == 13


@pytest.mark.parametrize("fault", [
    None, "wrong_product", "wrong_title", "short", "wrong_count", "repeated_turn",
    "premature_final", "extra", "anchor_cover_changed", "book_cover_changed", "partial_markers",
])
def test_monkey_turn_requires_the_full_verified_turn_and_cover_layout(monkeypatch, fault):
    lengths = (9, 13, 12) + (13,) * 27
    groups = []
    episodes = []
    for length in lengths:
        start = len(episodes)
        for turn in range(1, length + 1):
            position = len(episodes) + 1
            token = "FINAL TURN" if position == 385 else f"TURN{turn}"
            episodes.append(ReferenceEpisode(
                f"6913:{position}", f"{token} 合成話", position, False, False, f"image-{position}",
            ))
        groups.append((episodes[start], episodes[-1]))
    books = tuple(
        ReferenceBook(f"6913:b{i}", f"第{i}巻", i, f"cover-{i}") for i in range(1, 31)
    )
    monkeypatch.setattr(
        volume_mapping, "_MONKEY_TURN_EVIDENCE", volume_mapping._monkey_turn_evidence(groups, books),
    )
    product, title = "6913", "モンキーターン"
    if fault == "wrong_product":
        product = "6914"
    elif fault == "wrong_title":
        title += " 完全版"
    elif fault == "short":
        episodes.pop(8)
    elif fault == "wrong_count":
        books = books[:-1]
    elif fault == "repeated_turn":
        episodes[10] = replace(episodes[10], title="TURN1 合成話")
    elif fault == "premature_final":
        episodes[-2] = replace(episodes[-2], title="FINAL TURN 合成話")
    elif fault == "extra":
        episodes.append(replace(episodes[-1], position=386, external_id="6913:386"))
    elif fault == "anchor_cover_changed":
        episodes[9] = replace(episodes[9], cover="changed")
    elif fault == "book_cover_changed":
        books = (replace(books[0], cover="changed"), *books[1:])
    elif fault == "partial_markers":
        episodes[0] = replace(episodes[0], first=True)
    ranges, issues = resolve_ranges(tuple(episodes), books, product=product, title=title)
    if fault:
        assert not ranges and issues
    else:
        assert not issues
        assert [entry.start.position for entry in ranges[:3]] == [1, 10, 23]
        assert ranges[-1].volume == 30 and ranges[-1].start.position == 373
        assert ranges[-1].end.position == 385
