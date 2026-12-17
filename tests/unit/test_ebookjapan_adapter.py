from __future__ import annotations

import asyncio
import copy
import io
from collections.abc import Mapping

import pytest
from PIL import Image, PngImagePlugin

from screenshot_crawler.core.errors import UnknownPageStateError
from screenshot_crawler.site_adapters.ebookjapan.adapter import (
    EbookJapanAdapter,
    parse_ebookjapan_product_url,
)
from screenshot_crawler.site_adapters.ebookjapan.viewer import (
    normalize_title,
    parse_page_counter,
    reader_title_matches_owned_title,
    resolve_owned_card_title,
    resolve_owned_subtitled_title,
)


@pytest.mark.parametrize(
    ("default_ms", "expected_ms"),
    [(1_000, 60_000), (10_000, 60_000), (60_000, 60_000), (90_000, 90_000)],
)
def test_capture_budget_is_independent_of_page_change_wait(
    default_ms: int, expected_ms: int,
) -> None:
    adapter = EbookJapanAdapter()
    assert adapter.get_capture_timeout_ms(default_ms) == expected_ms
    assert adapter.get_page_change_timeout_ms(default_ms) == 15_000


@pytest.mark.parametrize(("dimensions", "accepted"), [((2000, 2000), True), ((2001, 2000), False)])
def test_compositor_png_processing_budget_is_checked_before_decoding(
    monkeypatch: pytest.MonkeyPatch, dimensions: tuple[int, int], accepted: bool,
) -> None:
    buffer = io.BytesIO()
    with Image.new("RGB", dimensions) as image:
        image.save(buffer, format="PNG")
    if accepted:
        assert EbookJapanAdapter._decode_png(buffer.getvalue())[1:] == dimensions
        return

    def unexpected_load(*args, **kwargs):
        pytest.fail("oversized compositor pixels must not be decoded")

    monkeypatch.setattr(PngImagePlugin.PngImageFile, "load", unexpected_load)
    with pytest.raises(UnknownPageStateError, match="PNG dimensions exceed the per-part bound"):
        EbookJapanAdapter._decode_png(buffer.getvalue())


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        ({"nodeType": 1, "nodeName": "DIV", "localName": "div", "nodeValue": ""}, False),
        (
            {
                "nodeType": 1,
                "nodeName": "DIV",
                "localName": "div",
                "nodeValue": "",
                "childNodeCount": 0,
            },
            True,
        ),
        (
            {
                "nodeType": 1,
                "nodeName": "DIV",
                "localName": "div",
                "nodeValue": "",
                "childNodeCount": 1,
            },
            False,
        ),
        (
            {
                "nodeType": 1,
                "nodeName": "DIV",
                "localName": "div",
                "nodeValue": "",
                "childNodeCount": 1,
                "children": [{"nodeType": 3, "nodeName": "#text", "nodeValue": "text"}],
            },
            True,
        ),
        (
            {
                "nodeType": 1,
                "nodeName": "DIV",
                "localName": "div",
                "nodeValue": "",
                "childNodeCount": 0,
                "children": [],
            },
            True,
        ),
        ({"nodeType": 3, "nodeName": "#text", "nodeValue": "text"}, True),
    ],
)
def test_cdp_tree_requires_explicit_element_child_count(
    node: dict[str, object], expected: bool
) -> None:
    assert EbookJapanAdapter._cdp_light_tree_is_complete_and_shadow_free(node) is expected


def _terminal_frame(profile: str = "dead-end") -> dict[str, object]:
    frame = {
        "status": "end", "routeStable": True, "slotCount": 287, "parts": [], "visibleSlots": [],
        "counterVisible": False, "counter": None,
        "deadEnd": [{"visible": True, "textExact": True, "controls": 0, "rect": {"viewport": True}}]
        if profile == "dead-end" else [],
        "terminal": {
            "contractRevision": "ebookjapan-terminal-v2", "profile": profile, "reason": "verified",
            "rootCount": 1, "innerCount": 1, "rootVisible": True, "innerVisible": True,
            "rootInViewport": True, "innerInViewport": True, "insidePinnedLayout": True,
            "shellChainValid": True, "viewerIdentityValid": True,
            "visibleSlotCount": 0, "visiblePageCanvasCount": 0, "modalCount": 0,
            "outsideActionCount": 0, "signatureValid": True, "signaturePending": False,
            "nativeCounterVisible": False, "nativeCounter": None,
            "markerCount": 1 if profile == "dead-end" else 0, "markerInsideInner": True,
            "markerVisible": True, "markerTextExact": True, "markerControls": 0,
            "nextItemCount": 1, "ctaCount": 1,
        },
    }
    return frame


@pytest.mark.parametrize("profile", ["dead-end", "book-last"])
def test_end_requires_reader_and_native_terminal_evidence(profile: str) -> None:
    frame = _terminal_frame(profile)
    assert EbookJapanAdapter._is_verified_end_frame(frame, total=287)
    # Neither ancillary inventory nor any URL is part of the END contract.
    frame["terminal"].update(ancillaryActionCount=1000, recommendationUrls=["https://example.org/?new=1"])
    assert EbookJapanAdapter._is_verified_end_frame(frame, total=287)
    for key, value in (
        ("contractRevision", "old"), ("profile", "unknown"), ("reason", "native-terminal-hydrating"),
        ("rootCount", 0), ("rootCount", True), ("innerCount", 2),
        ("rootVisible", False), ("innerVisible", False), ("rootInViewport", False),
        ("innerInViewport", False), ("insidePinnedLayout", False), ("shellChainValid", False),
        ("viewerIdentityValid", False), ("signatureValid", False), ("signaturePending", True),
        ("visibleSlotCount", 1), ("visiblePageCanvasCount", 1), ("modalCount", 1),
        ("outsideActionCount", 1), ("outsideActionCount", False),
        ("nativeCounterVisible", True),
    ):
        forged = copy.deepcopy(frame)
        forged["terminal"][key] = value
        assert not EbookJapanAdapter._is_verified_end_frame(forged, total=287), (key, value)
    for key, value in (
        ("status", "loading"), ("routeStable", False), ("slotCount", 286),
        ("parts", [{}]), ("visibleSlots", [1]), ("counterVisible", True),
    ):
        forged = copy.deepcopy(frame)
        forged[key] = value
        assert not EbookJapanAdapter._is_verified_end_frame(forged, total=287), key


@pytest.mark.parametrize("profile", ["dead-end", "book-last"])
def test_visible_terminal_counter_must_prove_exact_total(profile: str) -> None:
    frame = _terminal_frame(profile)
    frame.update(counterVisible=True, counter={"current": 287, "total": 287})
    frame["terminal"].update(nativeCounterVisible=True, nativeCounter=frame["counter"])
    assert EbookJapanAdapter._is_verified_end_frame(frame, total=287)
    for counter in ({"current": 286, "total": 287}, {"current": 287, "total": 288},
                    {"current": True, "total": 287}, None):
        forged = copy.deepcopy(frame)
        forged["terminal"]["nativeCounter"] = counter
        assert not EbookJapanAdapter._is_verified_end_frame(forged, total=287)


@pytest.mark.parametrize("profile", ["dead-end", "book-last"])
def test_end_rejects_incomplete_native_signature(profile: str) -> None:
    frame = _terminal_frame(profile)
    keys = ("markerCount", "markerControls") if profile == "dead-end" else (
        "nextItemCount", "ctaCount",
    )
    for key in keys:
        for value in (None, False, 2):
            forged = copy.deepcopy(frame)
            forged["terminal"][key] = value
            assert not EbookJapanAdapter._is_verified_end_frame(forged, total=287)
    if profile == "dead-end":
        for key in ("markerInsideInner", "markerVisible", "markerTextExact"):
            forged = copy.deepcopy(frame)
            forged["terminal"][key] = False
            assert not EbookJapanAdapter._is_verified_end_frame(forged, total=287)
        frame["deadEnd"][0]["textExact"] = False
    else:
        frame["deadEnd"] = [{}]
    assert not EbookJapanAdapter._is_verified_end_frame(frame, total=287)


def _observed_angel_unknown_terminal_frame() -> dict[str, object]:
    frame = _terminal_frame()
    frame["status"] = "unknown-terminal-marker"
    frame["terminal"].update(reason="outside-action", outsideActionCount=1)
    return frame


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure", "coverage_complete"),
    [
        ("coverage", False),
        ("capture-binding", True),
        ("outside-action", True),
        ("modal", True),
        ("document", True),
        ("slots", True),
        ("layout", True),
        ("observer", True),
        ("malformed-end", True),
    ],
)
async def test_unknown_terminal_anomalies_fail_before_another_wait(
    monkeypatch: pytest.MonkeyPatch, failure: str, coverage_complete: bool,
) -> None:
    frame = _observed_angel_unknown_terminal_frame()
    if failure == "outside-action":
        frame["terminal"]["outsideActionCount"] = 1
    elif failure == "modal":
        frame["terminal"]["modalCount"] = 1
    elif failure == "document":
        frame["status"] = "identity-mismatch"
    elif failure == "slots":
        frame["status"] = "slot-order-mismatch"
    elif failure == "layout":
        frame["status"] = "layout-mismatch"
    elif failure == "observer":
        frame["status"] = "observer-overflow"
    elif failure == "malformed-end":
        frame["status"] = "end"
        frame["terminal"]["signatureValid"] = False
        frame["terminal"]["reason"] = "verified"

    class Page:
        url = "https://ebookjapan.yahoo.co.jp/viewer/purchased/B123456789012/"

        def __init__(self) -> None:
            self.wait_calls = 0

        async def evaluate(self, _script: str, _arg: object) -> dict[str, object]:
            return frame

        async def wait_for_timeout(self, _milliseconds: int) -> None:
            self.wait_calls += 1

    class PreviousIdentity:
        page_id = "captured-page"

    page = Page()
    adapter = EbookJapanAdapter()
    adapter._reader_path = "/viewer/purchased/B123456789012/"
    adapter._reader_total = 287
    adapter._page = page
    adapter._transition_pending = True
    adapter._transition_before_key = ("captured-frame",)
    adapter._last_capture_node_key = ("captured-frame",)
    adapter._last_capture_page_id = "captured-page"
    if failure == "capture-binding":
        adapter._transition_before_key = ("different-frame",)
    monkeypatch.setattr(adapter, "_capture_coverage_complete", lambda: coverage_complete)

    with pytest.raises(UnknownPageStateError):
        await adapter.wait_for_change(page, PreviousIdentity())

    assert page.wait_calls == 0
    debug = await adapter.collect_debug_metadata(page)
    first_unknown = debug["ebookjapan_terminal_wait"]["first_unknown"]
    assert first_unknown is not None
    assert first_unknown["status"] in {
        "unknown-terminal-marker", "identity-mismatch", "slot-order-mismatch",
        "layout-mismatch", "observer-overflow", "end",
    }


@pytest.mark.asyncio
async def test_terminal_debug_metadata_is_cached_sanitized_and_does_not_read_page() -> None:
    adapter = EbookJapanAdapter()
    frame = _observed_angel_unknown_terminal_frame()
    frame.update(
        {
            "url": "https://private.example/reader?secret=sentinel-url",
            "title": "sentinel-title",
            "actionText": "sentinel-action",
            "privateReaderB": "sentinel-reader-b",
            "sourceBytes": "sentinel-source-bytes",
            "functionSource": "sentinel-function-source",
        }
    )
    frame["terminal"]["privateReaderB"] = "sentinel-terminal-private"
    sample = adapter._safe_terminal_frame_sample(frame, elapsed_ms=14)
    adapter._terminal_diagnostics = {"first_unknown": sample, "last_sample": sample}

    class NeverReadPage:
        url = "https://private.example/sentinel-url"
        title = "sentinel-title"

        async def evaluate(self, *_args: object, **_kwargs: object) -> None:
            pytest.fail("collect_debug_metadata must not read a live Page")

    debug = await adapter.collect_debug_metadata(NeverReadPage())
    serialized = str(debug)
    for sentinel in (
        "sentinel-url", "sentinel-title", "sentinel-action", "sentinel-reader-b",
        "sentinel-terminal-private", "sentinel-source-bytes", "sentinel-function-source",
    ):
        assert sentinel not in serialized
    assert debug["ebookjapan_terminal_wait"]["first_unknown"]["status"] == "unknown-terminal-marker"
    assert debug["ebookjapan_terminal_wait"]["first_unknown"]["native_counter"] is None


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://ebookjapan.yahoo.co.jp/books/134336/A000083590/", ("134336", "A000083590")),
        ("https://ebookjapan.yahoo.co.jp/books/1/A1/", ("1", "A1")),
        ("http://ebookjapan.yahoo.co.jp/books/134336/A000083590/", None),
        ("https://www.ebookjapan.yahoo.co.jp/books/134336/A000083590/", None),
        ("https://ebookjapan.yahoo.co.jp/books/0134336/A000083590/", None),
        ("https://ebookjapan.yahoo.co.jp/books/134336/A000083590", None),
        ("https://ebookjapan.yahoo.co.jp/books/134336/A000083590/?x=1", None),
        ("https://ebookjapan.yahoo.co.jp/books/134336/A000083590/#top", None),
        ("https://ebookjapan.yahoo.co.jp.evil.test/books/134336/A000083590/", None),
    ],
)
def test_product_url_requires_exact_canonical_identity(url: str, expected: object) -> None:
    assert parse_ebookjapan_product_url(url) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1 / 287", (1, 287)),
        (" 148 / 287 ", (148, 287)),
        ("２８７／２８７", None),
        ("0 / 287", None),
        ("288 / 287", None),
        ("1 /", None),
        (None, None),
    ],
)
def test_native_page_counter_parser_is_bounded(value: str | None, expected: object) -> None:
    assert parse_page_counter(value) == expected


def test_title_normalization_only_folds_width_and_whitespace() -> None:
    assert normalize_title(" エンジェル伝説（１０） ") == "エンジェル伝説(10)"
    assert normalize_title("\tＮｅｕ　ｔｒａｌ\nＦｉｘ\tｔｕｒｅ　（ ２ ）\u00a0") == "NeutralFixture(2)"
    assert normalize_title("\u2003ｶﾞｲﾄﾞ\tＡ　Ｂ\n７\u3000") == "ガイドAB7"
    adapter = EbookJapanAdapter()
    adapter._reader_title = "ガイド AB７"
    assert adapter._reader_title_matches("\tｶﾞｲﾄﾞ\nＡ　Ｂ 7\u00a0")
    assert not adapter._reader_title_matches("ガイドAB8")


@pytest.mark.parametrize(
    ("owned", "reader", "expected"),
    [
        ("漫画 2巻", "漫画(2)", True),
        (" ＡＢＣ １０巻 ", "ABC(10)", True),
        ("エンジェル伝説（10）", "エンジェル伝説(10)", True),
        ("漫画 2巻", "漫画(3)", False),
        ("漫画(2)", "漫画 2巻", False),
        ("漫画 02巻", "漫画(2)", False),
        ("シリーズ2 10巻", "シリーズ2(10)", False),
        ("シリーズ 1000巻", "シリーズ(1000)", False),
        ("漫画 2巻", "別漫画(2)", False),
        ("漫画(2)", "漫画 02", False),
    ],
)
def test_reader_title_accepts_only_exact_or_observed_one_way_volume_alias(
    owned: str, reader: str, expected: bool
) -> None:
    assert reader_title_matches_owned_title(owned, reader) is expected


@pytest.mark.parametrize(
    ("caption", "cover_alt", "expected"),
    [
        ("漫画 2巻", "別作品(3)", "漫画 2巻"),
        ("漫画...（2）", "漫画の続き（２）", "漫画の続き（２）"),
        ("漫画...（2）", "漫画の続き　２巻", "漫画の続き　２巻"),
        ("漫画...（2）", "漫画の続き 3巻", None),
        ("漫画...（2）", "別作品 2巻", None),
        ("漫画...（2）", "漫画の続き 02巻", None),
        ("漫画...（2）", "漫画の続き2巻", None),
        ("漫画...（2）", "漫画の続き... 2巻", None),
        ("漫画...（2）", None, None),
        ("漫画...（2）", "別作品(2)", None),
        ("漫画...（2）", "漫画の続き(3)", None),
        ("漫画...（2）", "漫画(2)", None),
        ("漫画...（2）", "漫画の続き...(2)", None),
        ("漫画...（2）", "漫画の続き", None),
    ],
)
def test_abbreviated_card_title_requires_a_complete_consistent_cover_title(
    caption: str, cover_alt: str | None, expected: str | None,
) -> None:
    assert resolve_owned_card_title(caption, cover_alt) == expected


@pytest.mark.parametrize(
    ("cover_alt", "expected"),
    [
        ("Neutral Fixture ２　Subtitle!", "Neutral Fixture ２　Subtitle!"),
        ("Neutral Fixture　２", "Neutral Fixture　２"),
        ("Neutral Fixture 3 Subtitle!", None),
        ("Different Fixture 2 Subtitle!", None),
        ("Neutral Fixture Extra 2 Subtitle!", None),
        ("Neutral Fixture 2", "Neutral Fixture 2"),
        ("Neutral Fixture -Reading-2巻", "Neutral Fixture -Reading-2巻"),
        ("Neutral Fixture -Reading-3巻", None),
        ("Other Fixture -Reading-2巻", None),
        ("Neutral Fixture -Reading-02巻", None),
        ("Neutral Fixture --2巻", None),
        ("Neutral Fixture -Reading2巻", None),
        ("Neutral Fixture -Reading-2巻【特典付き】", None),
        ("Neutral Fixture2", "Neutral Fixture2"),
        ("Nｅｕ　ｔｒａｌ\nＦｉｘｔｕｒｅ２", "Nｅｕ　ｔｒａｌ\nＦｉｘｔｕｒｅ２"),
        ("Neutral Fixture02", None),
        ("Neutral Fixture20", None),
        ("Different Fixture2", None),
        ("Neutral Fixture 3", None),
        ("Different Fixture 2", None),
        ("Neutral Fixture 2巻", "Neutral Fixture 2巻"),
        ("Neutral Fixture　２巻", "Neutral Fixture　２巻"),
        ("Neutral Fixture　２巻【特典付き】", "Neutral Fixture　２巻【特典付き】"),
        ("Neutral Fixture　３巻【特典付き】", None),
        ("Different Fixture　２巻【特典付き】", None),
        ("Neutral Fixture　０２巻【特典付き】", None),
        ("Neutral Fixture　２巻【別の特典】", None),
        ("Neutral Fixture　２巻【特典付き】【特典付き】", None),
        ("Neutral Fixture2巻", "Neutral Fixture2巻"),
        ("Neutral Fixture２ 巻【 特典付 き 】", "Neutral Fixture２ 巻【 特典付 き 】"),
        ("Neutral Fixture 3巻", None),
        ("Different Fixture 2巻", None),
        ("Neutral Fixture 02巻", None),
        ("Neutral Fixture 2巻 Subtitle!", None),
        ("Neutral Fixture 02", "Neutral Fixture 02"),
        ("Neutral Fixture　０２", "Neutral Fixture　０２"),
        ("Neutral Fixture 03", None),
        ("Different Fixture 02", None),
        ("Neutral Fixture 002", None),
        ("Neutral Fixture (02)", None),
        ("Neutral Fixture 00", None),
        ("Neutral Fixture 20 Subtitle!", None),
        ("Neutral Fixture 02 Subtitle!", None),
        (None, None),
    ],
)
def test_subtitled_cover_requires_the_exact_card_base_and_volume(
    cover_alt: str | None, expected: str | None,
) -> None:
    assert resolve_owned_subtitled_title("Neutral Fixture（2）", cover_alt) == expected


@pytest.mark.parametrize(("caption", "cover"), [
    ("Series2(10)", "Series210"), ("Series2(10)", "Series２１０"),
    ("Series2(10)", "Series21 0"), ("Series2(2)", "Series2 02"),
])
def test_joined_cover_volume_does_not_guess_a_numeric_work_name(caption: str, cover: str) -> None:
    assert resolve_owned_subtitled_title(caption, cover) is None


def test_toolbar_shortcut_frame_guard_binds_viewport_nodes_and_paint() -> None:
    frame = {
        "status": "content",
        "routeStable": True,
        "viewport": {"width": 1537, "height": 877},
        "parts": [
            {
                "slotId": 41,
                "canvasId": 42,
                "slotOrdinal": 9,
                "canvasIndex": 0,
                "backingWidth": 934,
                "backingHeight": 1500,
                "cssRect": {"viewport": True, "left": 301.5, "top": 0, "width": 467, "height": 750},
                "drawGeneration": 3,
                "successfulDraws": 3,
                "mutationCount": 7,
                "drawReady": True,
            }
        ],
    }
    adapter = EbookJapanAdapter()
    assert adapter._same_toolbar_reader_frame(frame, copy.deepcopy(frame)) is True

    mutations = (
        lambda value: value["viewport"].update(width=1538),
        lambda value: value["parts"][0].update(slotId=43),
        lambda value: value["parts"][0]["cssRect"].update(left=302),
        lambda value: value["parts"][0].update(drawGeneration=4),
        lambda value: value.update(status="partial"),
        lambda value: value.update(routeStable=False),
    )
    for mutate in mutations:
        changed = copy.deepcopy(frame)
        mutate(changed)
        assert adapter._same_toolbar_reader_frame(frame, changed) is False


@pytest.mark.asyncio
async def test_entry_waits_for_delayed_live_owned_badge_before_returning(monkeypatch) -> None:
    adapter = EbookJapanAdapter()
    adapter._series_id = "134336"
    adapter._external_id = "A000083590"
    row = {
        "path": "/books/134336/A000083590/",
        "title": "エンジェル伝説（10）",
        "visible": True,
    }

    def snapshot(ownership: str, index: int) -> Mapping[str, object]:
        payload = {"pageUrl": "https://ebookjapan.yahoo.co.jp/books/all/134336/", "accountAuthenticated": True}
        captions = ["エンジェル伝説（１０）", "エン ジェル\n伝説 (10)", "エンジェル伝説（10）"]
        covers = ["エンジェル伝説 １０巻", "エン ジェル伝説\n10 巻", "エンジェル伝説　10巻"]
        observed_row = dict(row, title=captions[index % 3])
        return {"payload": payload, "row": observed_row, "title": observed_row["title"],
                "subtitledTitle": covers[index % 3], "ownership": ownership}

    states = ["explicitly_not_owned", "unknown", "owned", "owned", "owned"]
    calls = 0

    async def next_snapshot(_page):
        nonlocal calls
        state = states[min(calls, len(states) - 1)]
        calls += 1
        return snapshot(state, calls)

    class Page:
        async def wait_for_timeout(self, _ms: int) -> None:
            return None

    monkeypatch.setattr(adapter, "_owned_listing_snapshot", next_snapshot)
    monkeypatch.setattr("screenshot_crawler.site_adapters.ebookjapan.adapter._OWNERSHIP_POLL_SECONDS", 0)
    monkeypatch.setattr("screenshot_crawler.site_adapters.ebookjapan.adapter._OWNERSHIP_SETTLE_SECONDS", 0.1)
    result = await adapter._wait_for_owned_card(Page())

    assert result["ownership"] == "owned"
    assert calls == 5


@pytest.mark.asyncio
async def test_entry_does_not_accept_unsettled_or_transient_not_owned_card(monkeypatch) -> None:
    adapter = EbookJapanAdapter()
    adapter._series_id = "134336"
    adapter._external_id = "A000083590"
    row = {"path": "/books/134336/A000083590/", "title": "エンジェル伝説（10）"}

    async def transient(_page):
        return {
            "payload": {"pageUrl": "https://ebookjapan.yahoo.co.jp/books/all/134336/", "accountAuthenticated": True},
            "row": row,
            "title": row["title"],
            "ownership": "explicitly_not_owned",
        }

    class Page:
        async def wait_for_timeout(self, _ms: int) -> None:
            return None

    monkeypatch.setattr(adapter, "_owned_listing_snapshot", transient)
    monkeypatch.setattr("screenshot_crawler.site_adapters.ebookjapan.adapter._OWNERSHIP_SETTLE_SECONDS", 0.01)
    monkeypatch.setattr("screenshot_crawler.site_adapters.ebookjapan.adapter._OWNERSHIP_POLL_SECONDS", 0)

    with pytest.raises(UnknownPageStateError, match="did not settle"):
        await adapter._wait_for_owned_card(Page())


@pytest.mark.asyncio
async def test_entry_waits_for_delayed_signed_in_account_shell(monkeypatch) -> None:
    adapter = EbookJapanAdapter()
    adapter._series_id = "134336"
    states = [False, False, True]

    class Page:
        calls = 0

        async def evaluate(self, _script):
            authenticated = states[min(self.calls, len(states) - 1)]
            self.calls += 1
            return {
                "pageUrl": "https://ebookjapan.yahoo.co.jp/books/all/134336/",
                "pagePath": "/books/all/134336/",
                "pageHost": "ebookjapan.yahoo.co.jp",
                "oldestFirst": True,
                "declaredTotal": 10,
                "accountAuthenticated": authenticated,
            }

        async def wait_for_timeout(self, _ms: int) -> None:
            return None

    monkeypatch.setattr(
        "screenshot_crawler.site_adapters.ebookjapan.adapter._OWNERSHIP_POLL_SECONDS",
        0,
    )
    page = Page()
    await adapter._wait_for_signed_in_listing(page)
    assert page.calls == 3


@pytest.mark.asyncio
async def test_entry_rejects_account_shell_that_never_hydrates(monkeypatch) -> None:
    adapter = EbookJapanAdapter()
    adapter._series_id = "134336"

    class Page:
        async def evaluate(self, _script):
            return {
                "pageUrl": "https://ebookjapan.yahoo.co.jp/books/all/134336/",
                "pagePath": "/books/all/134336/",
                "pageHost": "ebookjapan.yahoo.co.jp",
                "oldestFirst": True,
                "declaredTotal": 10,
                "accountAuthenticated": False,
            }

        async def wait_for_timeout(self, milliseconds: int) -> None:
            await asyncio.sleep(milliseconds / 1000)

    monkeypatch.setattr(
        "screenshot_crawler.site_adapters.ebookjapan.adapter._OWNERSHIP_SETTLE_SECONDS",
        0.01,
    )
    monkeypatch.setattr(
        "screenshot_crawler.site_adapters.ebookjapan.adapter._OWNERSHIP_POLL_SECONDS",
        0.002,
    )
    with pytest.raises(UnknownPageStateError, match="account shell did not settle"):
        await adapter._wait_for_signed_in_listing(Page())


@pytest.mark.asyncio
async def test_stale_owned_card_is_rejected_before_reader_click(monkeypatch) -> None:
    adapter = EbookJapanAdapter()
    adapter._owned_title = "エンジェル伝説（10）"
    monkeypatch.setattr(
        adapter,
        "_owned_listing_snapshot",
        lambda _page: _async_result(
            {"ownership": "explicitly_not_owned", "title": "エンジェル伝説（10）"}
        ),
    )

    class NeverTouched:
        async def count(self):
            pytest.fail("stale card locator must not be inspected after rights loss")

    with pytest.raises(UnknownPageStateError, match="immediately before Reader entry"):
        await adapter._recheck_target_before_click(
            object(),
            target_path="/books/134336/A000083590/",
            card=NeverTouched(),
            action=NeverTouched(),
        )


@pytest.mark.asyncio
async def test_reader_waits_for_natural_canvas_transfer_after_route_is_pinned() -> None:
    adapter = EbookJapanAdapter()
    adapter._owned_title = "Mudazumo Naki Kaikaku"
    path = "/viewer/purchased/B123456789012/"
    states = [
        {"status": "partial", "routeStable": True, "slotCount": 193},
        {
            "status": "content",
            "routeStable": True,
            "slotCount": 193,
            "counterVisible": True,
            "counter": {"current": 1, "total": 193},
            "title": "Mudazumo Naki Kaikaku",
        },
    ]

    class Page:
        url = f"https://ebookjapan.yahoo.co.jp{path}"

        async def evaluate(self, _script, _arg):
            return states.pop(0)

        async def wait_for_timeout(self, _ms: int) -> None:
            return None

    frame = await adapter._wait_for_content_frame(
        Page(),
        expected_path=path,
        expected_current=1,
        expected_total=193,
    )

    assert frame["status"] == "content"
    assert states == []


@pytest.mark.asyncio
async def test_reader_ready_wait_rejects_route_or_slot_identity_drift() -> None:
    adapter = EbookJapanAdapter()
    path = "/viewer/purchased/B123456789012/"

    class Page:
        url = "https://ebookjapan.yahoo.co.jp/viewer/purchased/B999999999999/"

        async def evaluate(self, _script, _arg):
            return {"status": "identity-mismatch"}

    with pytest.raises(UnknownPageStateError, match="identity-mismatch"):
        await adapter._wait_for_content_frame(
            Page(), expected_path=path, expected_current=1, expected_total=193
        )


async def _async_result(value):
    return value
