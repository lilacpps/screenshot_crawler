import pytest

from screenshot_crawler.maintenance.volume_builder.matching import Chapter, chapter, chapter_labels


@pytest.mark.parametrize(("label", "expected"), [
    ("第００９話", Chapter(9, None, "")),
    ("第 009 話", Chapter(9, None, "")),
    ("9話 副題", Chapter(9, None, "副題")),
    ("【第9話(2)】", Chapter(9, 2, "")),
    ("【第9話②】", Chapter(9, 2, "")),
    ("≪#009≫ 副題", Chapter(9, None, "副題")),
    ("MISSION:9", Chapter(9, None, "")),
    ("Episode 9", Chapter(9, None, "")),
    ("Scene(9) 副題", Chapter(9, None, "副題")),
    ("♭００９③", Chapter(9, 3, "")),
    ("第9話-前編", Chapter(9, "前編", "")),
    ("第9話前編", Chapter(9, "前編", "")),
    ("第9話 (2) 副題", Chapter(9, 2, "副題")),
    ("第9話 2.5次元の教室", Chapter(9, None, "2.5次元の教室")),
    ("第9話 2回戦突入", Chapter(9, None, "2回戦突入")),
    ("第9話 1+1=1", Chapter(9, None, "1+1=1")),
    ("第9話 逃走&闘争②", Chapter(9, 2, "逃走&闘争")),
    ("第9話 鎮魂(東京2015/大阪2017)②", Chapter(9, 2, "鎮魂(東京2015/大阪2017)")),
    ("第9話 第4の謎", Chapter(9, None, "第4の謎")),
    ("第9話 第1回会議", Chapter(9, None, "第1回会議")),
])
def test_common_numbered_headers_preserve_number_part_and_subtitle(label, expected):
    assert chapter(label) == expected


@pytest.mark.parametrize("labels", [
    ["作戦7. 副題", "作戦8. 副題", "作戦9. 副題"],
    ["第7曲", "第8曲", "第9曲"],
    ["7冊目", "8冊目", "9冊目"],
    ["7ページ", "8ページ", "9ページ"],
    ["第7診", "第8診", "第9診"],
    ["未登録カウンタ7", "未登録カウンタ8", "未登録カウンタ9"],
    ["【7th day】副題", "【8th day】副題", "【9th day】副題"],
    ["7", "8", "9"],
    ["7.副題", "8.副題", "9.副題"],
])
def test_custom_counters_require_a_work_local_monotonic_consecutive_run(labels):
    for ordered in (labels, list(reversed(labels))):
        expected = [7, 8, 9] if ordered == labels else [9, 8, 7]
        assert [label.number for label in chapter_labels(ordered)] == expected
    assert chapter(labels[0]) is None
    assert chapter_labels(labels[:2]) == [None, None]


@pytest.mark.parametrize("labels", [
    ["作戦7", "作戦9", "作戦11"],
    ["作戦7", "作戦8", "作戦9", "作戦1"],
    ["作戦7", "別の8", "作戦9"],
    ["作戦7", "作戦9", "作戦8"],
    ["7巻", "8巻", "9巻"],
    ["第7期", "第8期", "第9期"],
    ["2025年", "2026年", "2027年"],
    ["7月", "8月", "9月"],
    ["オフショット7", "オフショット8", "オフショット9"],
    ["イラスト7", "イラスト8", "イラスト9"],
    ["番外編7", "番外編8", "番外編9"],
    ["第7話+第8話", "第8話+第9話", "第9話+第10話"],
    ["作戦7 / 作戦8", "作戦8 / 作戦9", "作戦9 / 作戦10"],
    ["作戦7 / 課題8", "作戦8 / 課題9", "作戦9 / 課題10"],
    ["最終話1", "最終話2", "最終話3"],
    ["7th day", "8st day", "9th day"],
    ["作戦7.5", "作戦8.5", "作戦9.5"],
    ["2026/12/7", "2026/12/8", "2026/12/9"],
])
def test_dates_extras_ranges_and_inconsistent_templates_remain_unknown(labels):
    assert chapter_labels(labels) == [None] * len(labels)


def test_custom_counter_keeps_split_parts_and_unrelated_extra_rows():
    labels = chapter_labels(["7品目 (1)", "7品目 (2)", "番外編1", "8品目", "9品目"])
    assert [(value.number, value.part) if value else None for value in labels] == [
        (7, 1), (7, 2), None, (8, None), (9, None),
    ]
