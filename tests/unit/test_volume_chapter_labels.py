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
    ("第壱話", Chapter(1, None, "")),
    ("第弐話 (3)", Chapter(2, 3, "")),
    ("第参話②", Chapter(3, 2, "")),
    ("【第七話(1)】", Chapter(7, 1, "")),
    ("第 十七 話 前編", Chapter(17, "前編", "")),
    ("第百二十七話", Chapter(127, None, "")),
    ("第壹佰貳拾參回 後編", Chapter(123, "後編", "")),
    ("二〇二話 副題", Chapter(202, None, "副題")),
    ("第壱阡弐佰参拾肆話", Chapter(1234, None, "")),
    ("第伍仟陸佰漆拾捌話", Chapter(5678, None, "")),
    ("第玖拾話", Chapter(90, None, "")),
    ("第千百十話", Chapter(1110, None, "")),
    ("第九千九百九十九話", Chapter(9999, None, "")),
    ("第零九話", Chapter(9, None, "")),
    ("第九話 第四の謎", Chapter(9, None, "第四の謎")),
    ("第九話 二〇二六年の約束", Chapter(9, None, "二〇二六年の約束")),
    ("第九話 四回戦突入", Chapter(9, None, "四回戦突入")),
    ("第九話 もう一回", Chapter(9, None, "もう一回")),
    ("第九話 第一回会議", Chapter(9, None, "第一回会議")),
    ("第九話 二回目の約束", Chapter(9, None, "二回目の約束")),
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
    ["第万話 (1)", "第万話 (2)", "第万話 (3)"],
    ["第十十話 (1)", "第十十話 (2)", "第十十話 (3)"],
    ["第一2話 (1)", "第一2話 (2)", "第一2話 (3)"],
    ["第零話 (1)", "第〇話 (2)", "第零話 (3)"],
    ["第一百零一話 (1)", "第一百零一話 (2)", "第一百零一話 (3)"],
    ["第廿話 (1)", "第卅話 (2)", "第萬話 (3)"],
    ["第七話 / 第八話", "第八話 / 第九話", "第九話 / 第十話"],
    ["第7話 / 第八話", "第8話 / 第九話", "第9話 / 第十話"],
    ["第七話〜第八話", "第八話〜第九話", "第九話〜第十話"],
    ["第七巻", "第八巻", "第九巻"],
])
def test_dates_extras_ranges_and_inconsistent_templates_remain_unknown(labels):
    assert chapter_labels(labels) == [None] * len(labels)


def test_custom_counter_keeps_split_parts_and_unrelated_extra_rows():
    labels = chapter_labels(["7品目 (1)", "7品目 (2)", "番外編1", "8品目", "9品目"])
    assert [(value.number, value.part) if value else None for value in labels] == [
        (7, 1), (7, 2), None, (8, None), (9, None),
    ]


def test_kanji_chapter_header_never_promotes_split_numbers_to_chapter_numbers():
    labels = chapter_labels(["第壱話 (1)", "第壱話 (2)", "第壱話 (3)", "第弐話", "第参話"])
    assert [(value.number, value.part) for value in labels] == [
        (1, 1), (1, 2), (1, 3), (2, None), (3, None),
    ]
