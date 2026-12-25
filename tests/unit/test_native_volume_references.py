from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.maintenance.volume_builder import reference_service as service
from screenshot_crawler.maintenance.volume_builder.piccoma_reference import (
    ReferenceSearch,
    find_reference,
    matches_work,
)
from screenshot_crawler.maintenance.volume_builder.reference_sources import acquisition_listing
from screenshot_crawler.registration.observation import ObservationUnavailable
from screenshot_crawler.site_adapters.comicfuz.volume_mapping import read_issue_groups
from screenshot_crawler.site_adapters.hakusensha_volume import read_groups
from screenshot_crawler.site_adapters.piccoma.work_search import SearchPage, WorkCandidate
from screenshot_crawler.site_adapters.zeblack.volume_mapping import (
    read_search,
    read_volume_reference,
)
from screenshot_crawler.volume_reference import (
    NativeVolumeReference,
    ReferenceBook,
    native_reference,
    work_title_key,
)


@pytest.mark.parametrize(("local", "public", "matched"), [
    ("〖合成作品〗", "【合成作品】", True),
    ("【合成作品】", "〖合成作品〗", True),
    ("〖合成作品〗　１", "【合成作品】 1", True),
    ("〖合成作品〗", "合成作品", False),
    ("〖合成作品〗", "【別作品】", False),
    ("〖合成作品〗", "【合成作品】 完全版", False),
    ("〖合成作品〗", "【合成作品 完全版】", False),
    ("[合成作品]", "【合成作品】", False),
])
def test_reference_title_comparison_keeps_title_text_and_edition(local, public, matched):
    assert (work_title_key(local) == work_title_key(public)) == matched
    assert matches_work(SimpleNamespace(title=public, author="作者"),
                        SimpleNamespace(title=local, author="作者"), require_author=True) == matched


@pytest.mark.parametrize(("local", "public", "matched"), [
    ("合成原作者/合成漫画家", "合成原作者 合成漫画家", True),
    ("合成原作者 ／ 合成漫画家", "合成原作者　合成漫画家", True),
    ("合成原作者 合成漫画家", "合成原作者/合成漫画家", True),
    ("Alice Smith/Bob Jones", "Alice Smith Bob Jones", True),
    ("合成原作者", "合成原作者", True),
    ("合成原作者/合成漫画家", "合成漫画家 合成原作者", False),
    ("合成原作者/合成漫画家", "合成原作者 別作者", False),
    ("合成原作者/合成漫画家", "合成原作者", False),
    ("合成原作者/合成漫画家", "合成原作者合成漫画家", False),
    ("合成原作者/", "合成原作者", False),
    ("/合成原作者", "合成原作者", False),
    ("合成原作者//合成漫画家", "合成原作者 合成漫画家", False),
])
def test_volume_reference_author_comparison_preserves_names_and_order(local, public, matched):
    reference = SimpleNamespace(title="合成作品", author=public)
    work = SimpleNamespace(title="合成作品", author=local)
    assert matches_work(reference, work, require_author=True) == matched
    work.title = "合成作品 特装版"
    assert not matches_work(reference, work, require_author=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("origin", ["saved", "registered", "search"])
async def test_piccoma_reference_accepts_author_separator_changes_in_each_lookup_path(origin):
    work = SimpleNamespace(title="合成作品", author="合成原作者/合成漫画家")
    reference = native_reference(
        "piccoma", "10", "https://piccoma.com/web/product/10/episodes",
        work.title, "合成原作者 合成漫画家",
        [(ReferenceBook("10:99", "第1巻", 1, None), [("10:1", "第1話")])],
    )
    calls = []

    class Session:
        async def reference(self, product):
            calls.append("reference")
            assert product == "10"
            return reference

        async def search(self, title):
            calls.append("search")
            return SearchPage((WorkCandidate("10", title),), True)

    saved = {**reference.to_dict(), "author": work.author} if origin == "saved" else None
    registered = (reference.url,) if origin == "registered" else ()
    result = await find_reference(Session(), work, registered, saved)
    assert result.reference is reference and not result.candidates
    assert calls == (["search", "reference"] if origin == "search" else ["reference"])


def test_fuz_group_headers_prove_book_ends_and_separate_newest_episodes():
    def row(key):
        return {"chapterId": key, "chapterMainName": f"第{key}話"}

    def group(label, issue, *keys):
        return {
            "bookIssueHeader": {"text": label, **({"bookIssueId": issue} if issue else {})},
            "chapters": [row(key) for key in keys],
        }

    props = {
        "manga": {"mangaId": "10", "mangaName": "合成作品"},
        "authorships": [{"author": {"authorName": "合成作者"}}],
        "chapters": [
            group("最新エピソードはこちら！", None, 5),
            group("合成作品　２巻", "92", 4, 3), group("合成作品　１巻", "91", 2, 1),
        ],
    }
    data = {"query": {"mangaId": "10"}, "props": {"pageProps": props}}
    url = "https://comic-fuz.com/manga/10"
    result = read_issue_groups(data, "10", url)
    assert result.author == "合成作者"
    assert [(r.volume, r.start.external_id, r.end.external_id) for r in result.ranges] == [
        (1, "10:1", "10:2"), (2, "10:3", "10:4"), (None, "10:5", "10:5"),
    ]
    assert NativeVolumeReference.from_dict(result.to_dict()) == result
    props["chapters"][1]["bookIssueHeader"]["text"] = "別の作品 2巻"
    with pytest.raises(ValueError):
        read_issue_groups(data, "10", url)


def test_store_marker_belongs_to_the_episode_before_it_and_repeats_on_page_boundary():
    def pair(key, *, volume=None):
        shared = {
            "book": f"/store_items/{volume + 50}" if volume else "",
            "volume": f"{volume}巻" if volume else "",
            "markerCount": int(bool(volume)),
        }
        return [
            {"kind": "episode", "episode": f"/episodes/{key:013x}", "start": bool(volume),
             "title": f"第{key}話", **shared},
            {"kind": "marker", **shared},
        ]

    pages = [[*pair(1, volume=1), *pair(2)], [*pair(3, volume=1), *pair(4, volume=2)]]
    groups = read_groups(pages, "abacabacabaca")
    assert [(book.number, [label for _, label in rows]) for book, rows in groups] == [
        (1, ["第1話", "第2話", "第3話"]), (2, ["第4話"]),
    ]
    unwritten = pair(5)
    unwritten[0]["start"] = True
    groups = read_groups([*pages, [*unwritten, *pair(6)]], "abacabacabaca")
    assert groups[-1] == (None, [("abacabacabaca:0000000000005", "第5話"),
                                 ("abacabacabaca:0000000000006", "第6話")])
    with pytest.raises(ValueError):
        native_reference(
            "hanayume", "abacabacabaca", "https://hanayume.com/series/abacabacabaca", "合成作品", None,
            read_groups([*pages, [*unwritten, *pair(6, volume=3)]], "abacabacabaca"),
        )
    pages[1][3]["book"] = "/store_items/1234"
    with pytest.raises(ValueError, match="マーカー"):
        read_groups(pages, "abacabacabaca")


def _varint(number):
    output = bytearray()
    while number >= 128:
        output.append((number & 127) | 128)
        number >>= 7
    output.append(number)
    return bytes(output)


def _field(number, value):
    if isinstance(value, int):
        return _varint(number << 3) + _varint(value)
    if isinstance(value, str):
        value = value.encode()
    return _varint(number << 3 | 2) + _varint(len(value)) + value


def _f(*values):
    return b"".join(_field(number, value) for number, value in values)


def test_zeblack_joins_book_ids_and_checks_work_for_every_episode():
    title = "合成作品"
    volume = _f((100, _f((1, title), (2, _f(
        (2, 10), (3, 92), (4, title), (5, f"{title} 1"), (15, "著者 合成作者"),
    )))))

    def chapters(*, book=92, other_work=10):
        return _f((1, 10), (4, _f(
            (2, book), (3, _f((1, 24), (2, 10), (3, "第1話"))),
            (3, _f((1, 25), (2, other_work), (3, "第2話"))),
        )))

    reference = read_volume_reference(chapters(), volume, "10")
    assert reference.author == "合成作者"
    assert reference.books[0].external_id == "92"
    assert reference.ranges[0].start.external_id == "24"
    assert reference.ranges[0].end.external_id == "25"
    tail = _f((4, _f((2, 99), (3, _f((1, 26), (2, 10), (3, "第3話"))))))
    extended = read_volume_reference(chapters() + tail, volume, "10")
    assert [(r.volume, r.end.external_id) for r in extended.ranges] == [(1, "25"), (None, "26")]
    for bad in (
        chapters(book=99), chapters(other_work=11),
        chapters() + tail + tail, chapters() + _f((4, _f((2, 98)))),
    ):
        with pytest.raises(ValueError):
            read_volume_reference(bad, volume, "10")


@pytest.mark.parametrize("novels", [False, True])
def test_zeblack_search_requires_result_envelope_and_preserves_edition_candidates(novels):
    results = _f(
        (1, _f((2, "garaku://title_detail?titleId=11"), (3, "合成作品"), (4, "著者 合成作者"))),
        (1, _f((2, "garaku://title_detail?titleId=12"), (3, "合成作品 合本版"))),
        (3, "検索結果"),
    )
    if novels:
        results += _f((2, _f((2, "garaku://title_detail?titleId=13"), (3, "合成作品 小説"))))
    results += _f((5, 0), (6, 1))
    expected = {"11": ("合成作品", "合成作者"), "12": ("合成作品 合本版", None)}
    assert read_search(results) == (expected, True)
    assert read_search(results + _f((7, 1))) == (expected, False)
    assert read_search(_f((3, "検索結果"))) == ({}, True)
    for bad in (results + _f((1000, 1)), results + _f((4, _f((1, 1))))):
        with pytest.raises(ObservationUnavailable):
            read_search(bad)
    with pytest.raises(ValueError):
        read_search(results + _f((2, 1)))


def test_hanayume_acquisition_uses_catalog_series_identity_without_opening_seed_episode():
    seed = "https://hanayume.com/episodes/0123456789abc"
    assert acquisition_listing("hanayume", seed, "123456789abcd:23456789abcde") == (
        "hanayume", "https://hanayume.com/series/123456789abcd",
    )
    assert acquisition_listing("hanayume", seed, "23456789abcde") is None
    assert acquisition_listing("hanayume", seed.replace("hanayume.com", "example.invalid"), "123456789abcd:23456789abcde") is None


@pytest.mark.asyncio
async def test_piccoma_title_hit_without_confirmed_volume_information_keeps_its_candidate():
    class Session:
        async def search(self, title):
            return SearchPage((WorkCandidate("10", title),), True)

        async def reference(self, _product):
            raise DiscoveryIncompleteError("missing volume list")

    work = SimpleNamespace(title="合成作品", author="合成作者")
    result = await find_reference(Session(), work, (), None)
    assert result.complete and result.reference is None
    assert [candidate.product for candidate in result.candidates] == ["10"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("source_status", "piccoma_status", "zeblack_author", "order", "chosen"),
    [
        ("valid", "empty", None, ["source"], "comicfuz"),
        ("brackets", "empty", None, ["source"], "comicfuz"),
        ("ambiguous", "empty", None, ["source", "source_other"], None),
        ("absent", "valid", None, ["source", "piccoma"], "piccoma"),
        ("absent", "empty", "合成作者", ["source", "piccoma", "zeblack", "volume"], "zeblack"),
        ("absent", "empty", None, ["source", "piccoma", "zeblack"], None),
        ("absent", "incomplete", None, ["source", "piccoma"], None),
        ("network", "empty", None, ["source"], None),
    ],
)
async def test_acquisition_then_piccoma_then_zeblack(
    monkeypatch, source_status, piccoma_status, zeblack_author, order, chosen,
):
    calls = []
    source_url = "https://comic-fuz.com/manga/10"
    work = SimpleNamespace(title="〖合成作品〗" if source_status == "brackets" else "合成作品", author="合成作者")
    row = SimpleNamespace(
        kind="episode", status="ready", source=SimpleNamespace(site="comicfuz", external_id="1"),
    )
    rows = [row]
    listings = {"comicfuz": source_url}
    if source_status == "ambiguous":
        listings["zeblack"] = "https://zebrack-comic.shueisha.co.jp/title/10/chapter/list"
        rows.append(SimpleNamespace(
            kind="episode", status="ready", source=SimpleNamespace(site="zeblack", external_id="1"),
        ))
    inventory = SimpleNamespace(work=work, rows=rows, source_reference_urls=listings.items())

    def reference(site):
        return native_reference(site, "10", listings.get(site, source_url), work_title_key(work.title), work.author, [
            (ReferenceBook("99", "第1巻", 1, None), [("1", "第1話")]),
        ])

    @asynccontextmanager
    async def session(*_):
        yield SimpleNamespace(observe=None)

    async def fetch(_session, site, _product, url):
        assert url == listings[site]
        calls.append("source" if site == "comicfuz" else "source_other")
        if source_status == "network":
            raise ObservationUnavailable("could not load the document")
        if source_status == "absent":
            raise ValueError("no numbered metadata")
        return reference(site)

    async def piccoma(_session, _work, _registered, _saved):
        calls.append("piccoma")
        return ReferenceSearch(
            reference("piccoma") if piccoma_status == "valid" else None,
            (), "合成メッセージ", piccoma_status != "incomplete",
        )

    async def zeblack(_, title):
        calls.append("zeblack")
        assert title == work.title
        return {"10": (title, zeblack_author), "11": (f"{title} 合本版", zeblack_author)}, True

    async def volumes(_, product):
        calls.append("volume")
        assert product == "10"
        return reference("zeblack")

    monkeypatch.setattr(service, "_read_site_reference", fetch)
    monkeypatch.setattr(service, "piccoma_session", session)
    monkeypatch.setattr(service, "public_reference_session", session)
    monkeypatch.setattr(service, "find_reference", piccoma)
    monkeypatch.setattr(service.zeblack, "search_works", zeblack)
    monkeypatch.setattr(service.zeblack, "observe_volume_reference", volumes)
    if source_status == "network":
        with pytest.raises(ObservationUnavailable):
            await service.discover_reference(inventory, None, Path("crawler.yaml"))
    else:
        result = await service.discover_reference(inventory, None, Path("crawler.yaml"))
        assert (result.reference.site if result.reference else None) == chosen
        if "zeblack" in calls and chosen is None:
            assert {candidate.product for candidate in result.candidates} == {"10", "11"}
        if source_status == "ambiguous":
            assert {candidate.url for candidate in result.candidates} == set(listings.values())
    assert calls == order


@pytest.mark.asyncio
@pytest.mark.parametrize("complete", [True, False])
async def test_zeblack_search_retries_public_title_after_empty_piccoma(monkeypatch, complete):
    work = SimpleNamespace(title="〖合成作品〗", author="合成作者")
    inventory = SimpleNamespace(work=work, rows=(), source_reference_urls=())
    calls = []
    reference = native_reference(
        "zeblack", "10", service.zeblack.chapter_list_url("10"), "【合成作品】", work.author,
        [(ReferenceBook("99", "第1巻", 1, None), [("1", "第1話")])],
    )

    async def piccoma(*_):
        calls.append("piccoma")
        return ReferenceSearch(None, (), "候補なし", True)

    async def search(_, title):
        calls.append(title)
        if title == work.title:
            return {}, True
        assert title == "【合成作品】"
        return {"10": (title, work.author)}, complete

    async def volumes(_, product):
        calls.append("volumes")
        assert product == "10"
        return reference

    async def session_for(_):
        return SimpleNamespace(observe=None)

    monkeypatch.setattr(service, "find_reference", piccoma)
    monkeypatch.setattr(service.zeblack, "search_works", search)
    monkeypatch.setattr(service.zeblack, "observe_volume_reference", volumes)
    result = await service._discover_reference(inventory, None, session_for)
    assert result.reference == (reference if complete else None)
    assert calls == ["piccoma", work.title, "【合成作品】", *(["volumes"] if complete else [])]
    if not complete:
        assert [candidate.url for candidate in result.candidates] == [reference.url]
