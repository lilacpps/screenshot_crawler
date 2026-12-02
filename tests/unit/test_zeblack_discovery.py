from __future__ import annotations

from datetime import UTC, datetime

import pytest

from screenshot_crawler.catalog import CatalogService
from screenshot_crawler.discovery import (
    DiscoveryAdapterRegistry,
    DiscoveryIncompleteError,
)
from screenshot_crawler.site_adapters.zeblack.discovery import (
    ZeblackDiscoveryAdapter,
    _DomChapter,
    parse_zeblack_chapter_list_url,
    parse_zeblack_order_label,
)
from screenshot_crawler.site_adapters.zeblack.discovery_protobuf import (
    ConsumptionStatus,
    ZeblackProtobufError,
    decode_zeblack_chapter_records,
    map_zeblack_access_mode,
)
from screenshot_crawler.watchlist import DiscoveryScope, WatchlistTarget
from tests.helpers.acquisition_scope import synthetic_discovery_service


def _varint(value: int) -> bytes:
    result = bytearray()
    while value >= 0x80:
        result.append((value & 0x7F) | 0x80)
        value >>= 7
    result.append(value)
    return bytes(result)


def _field(number: int, value: int) -> bytes:
    return _varint(number << 3) + _varint(value)


def _string_field(number: int, value: str) -> bytes:
    encoded = value.encode()
    return _varint((number << 3) | 2) + _varint(len(encoded)) + encoded


def _message(number: int, payload: bytes) -> bytes:
    return _varint((number << 3) | 2) + _varint(len(payload)) + payload


def _chapter(
    chapter_id: int,
    *,
    title_id: int = 5123,
    label: str = "#1",
    status: int | None = None,
    remaining_rental_time: int | None = None,
    price: int | None = None,
) -> bytes:
    fields = [
        _field(1, chapter_id),
        _field(2, title_id),
        _string_field(3, label),
        _field(7, 1),
    ]
    if status is not None:
        fields.append(_field(11, status))
    if remaining_rental_time is not None:
        fields.append(_field(5, remaining_rental_time))
    if price is not None:
        fields.append(_field(12, price))
    return b"".join(fields)


def _payload(*chapters: bytes) -> bytes:
    return b"".join(_message(1, chapter) for chapter in chapters)


def _target(*, scope: DiscoveryScope | None = None) -> WatchlistTarget:
    return WatchlistTarget(
        key="zeblack-test",
        work_key="zeblack-work",
        site="zeblack",
        url="https://zebrack-comic.shueisha.co.jp/title/5123/chapter/list",
        label="Zeblack Test",
        discovery_scope=scope,
    )


class _FakeRow:
    def __init__(self, chapter_id: str) -> None:
        self.chapter_id = chapter_id

    async def get_attribute(self, name: str) -> str | None:
        return f"chapter{self.chapter_id}" if name == "id" else None


class _FakeLocator:
    def __init__(self, rows: list[str]) -> None:
        self.rows = rows

    async def count(self) -> int:
        return len(self.rows)

    def nth(self, index: int) -> _FakeRow:
        return _FakeRow(self.rows[index])


class _FakeResponse:
    def __init__(self, body: bytes, *, status: int = 200, content_type: str = "application/protobuf"):
        self.url = "https://api2.zebrack-comic.com/api/v3/title_chapter_list"
        self.status = status
        self.headers = {"content-type": content_type}
        self._body = body

    async def body(self) -> bytes:
        return self._body


class _FakePage:
    def __init__(self, rows: list[str], responses: list[_FakeResponse]) -> None:
        self.url = "about:blank"
        self._rows = rows
        self._responses = responses
        self._listeners: list[object] = []

    def on(self, event: str, listener: object) -> None:
        if event == "response":
            self._listeners.append(listener)

    def remove_listener(self, event: str, listener: object) -> None:
        if event == "response" and listener in self._listeners:
            self._listeners.remove(listener)

    def locator(self, _selector: str) -> _FakeLocator:
        return _FakeLocator(self._rows)

    async def goto(self, url: str, **_kwargs: object) -> None:
        self.url = url
        for response in self._responses:
            for listener in tuple(self._listeners):
                listener(response)  # type: ignore[operator]

    async def wait_for_timeout(self, _milliseconds: int) -> None:
        return None


def test_zeblack_list_url_parser_is_strict_and_canonical() -> None:
    identity = parse_zeblack_chapter_list_url(
        "https://zebrack-comic.shueisha.co.jp/title/5123/chapter/list?tab=all#top"
    )
    assert identity is not None
    assert identity.title_id == "5123"
    assert identity.canonical_url.endswith("/title/5123/chapter/list")
    for url in (
        "http://zebrack-comic.shueisha.co.jp/title/5123/chapter/list",
        "https://example.test/title/5123/chapter/list",
        "https://zebrack-comic.shueisha.co.jp/title/5123/chapter/list/",
        "https://zebrack-comic.shueisha.co.jp/title/x/chapter/list",
        "https://user:z@zebrack-comic.shueisha.co.jp/title/5123/chapter/list",
        "https://zebrack-comic.shueisha.co.jp:443/title/5123/chapter/list",
    ):
        assert parse_zeblack_chapter_list_url(url) is None


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (ConsumptionStatus.FREE, "free"),
        (ConsumptionStatus.RENTAL, "quota"),
        (ConsumptionStatus.TICKET_AVAILABLE, "quota"),
        (ConsumptionStatus.TICKET_UNAVAILABLE, "quota"),
        (ConsumptionStatus.POINT, "quota"),
        (ConsumptionStatus.COIN, "paid"),
        (ConsumptionStatus.TICKET_UNAVAILABLE_COIN_ONLY, "paid"),
        (99, "unknown"),
    ],
)
def test_zeblack_access_mapping(status: int, expected: str) -> None:
    assert map_zeblack_access_mode(status) == expected


def test_zeblack_protobuf_defaults_status_and_decodes_required_fields() -> None:
    records = decode_zeblack_chapter_records(
        _payload(_chapter(101, label="#17"), _chapter(202, label="special", status=5, price=40)),
        expected_title_id="5123",
    )
    assert records["101"].status_value == 0
    assert records["101"].status_name == "FREE"
    assert records["101"].main_name == "#17"
    assert records["202"].status_name == "COIN"
    assert records["202"].price == 40


@pytest.mark.parametrize(
    "payload",
    [
        _payload(_chapter(101, title_id=9999)),
        _message(1, _field(1, 101) + _field(2, 5123)),
        _message(1, _field(1, 101) + _field(2, 5123) + _string_field(3, "")),
        _payload(_chapter(101))[:-1],
    ],
)
def test_zeblack_protobuf_rejects_invalid_or_unrelated_messages(payload: bytes) -> None:
    with pytest.raises(ZeblackProtobufError):
        decode_zeblack_chapter_records(payload, expected_title_id="5123")


def test_zeblack_protobuf_rejects_duplicate_ids_and_oversized_body() -> None:
    with pytest.raises(ZeblackProtobufError):
        decode_zeblack_chapter_records(
            _payload(_chapter(101), _chapter(101, label="#2")),
            expected_title_id="5123",
        )
    with pytest.raises(ZeblackProtobufError):
        decode_zeblack_chapter_records(b"\x00" * 4_000_001, expected_title_id="5123")


@pytest.mark.parametrize(
    ("label", "order_key", "order_label"),
    [
        ("#17", "17", "#17"),
        ("#17 chapter title", "17", "#17 chapter title"),
        ("special", None, "special"),
    ],
)
def test_zeblack_order_metadata_is_conservative(
    label: str, order_key: str | None, order_label: str
) -> None:
    assert parse_zeblack_order_label(label) == (order_key, order_label)


@pytest.mark.asyncio
async def test_zeblack_full_discovery_is_latest_first_and_buffered() -> None:
    payload = _payload(
        _chapter(101, label="#1", status=0),
        _chapter(202, label="#2", status=2),
        _chapter(303, label="bonus", status=5),
    )
    records = [
        record
        async for record in ZeblackDiscoveryAdapter().iter_records(
            _FakePage(["101", "202", "303"], [_FakeResponse(payload)]),
            _target(),
            "full",
        )
    ]
    assert [record.source.external_id for record in records] == ["303", "202", "101"]
    assert [record.item.order_key for record in records] == [None, "2", "1"]
    assert [record.source.access_mode for record in records] == ["paid", "quota", "free"]
    assert [record.source.global_display_position for record in records] == [3, 2, 1]


@pytest.mark.asyncio
async def test_zeblack_rental_discovery_persists_observed_grant_deadline() -> None:
    records = [
        record
        async for record in ZeblackDiscoveryAdapter().iter_records(
            _FakePage(
                ["101"],
                [
                    _FakeResponse(
                        _payload(
                            _chapter(
                                101,
                                status=int(ConsumptionStatus.RENTAL),
                                remaining_rental_time=3600,
                            )
                        )
                    )
                ],
            ),
            _target(),
            "full",
        )
    ]

    source = records[0].source
    assert source.access_mode == "quota"
    assert source.access_granted_until_observed is True
    assert source.access_granted_until is not None
    observed = datetime.fromisoformat(str(source.access_granted_until))
    assert observed > datetime.now(UTC)


@pytest.mark.asyncio
async def test_zeblack_non_rental_observation_clears_stale_grant_and_preserves_item(
    tmp_path,
) -> None:
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("zeblack", ZeblackDiscoveryAdapter)
    service = synthetic_discovery_service(catalog, registry)
    target = _target()

    rental_payload = _payload(
        _chapter(
            101,
            status=int(ConsumptionStatus.RENTAL),
            remaining_rental_time=3600,
        )
    )
    await service.discover(
        _FakePage(["101"], [_FakeResponse(rental_payload)]), target, "full"
    )
    source = catalog.list_sources(site="zeblack")[0]
    item = catalog.get_item(source.item_id)
    assert source.access_granted_until is not None
    catalog.mark_item_completed(item.id)

    free_payload = _payload(_chapter(101, status=int(ConsumptionStatus.FREE)))
    await service.discover(
        _FakePage(["101"], [_FakeResponse(free_payload)]), target, "full"
    )

    refreshed = catalog.get_source(source.id)
    assert refreshed.access_granted_until is None
    assert catalog.get_item(item.id).status == "completed"


@pytest.mark.asyncio
async def test_zeblack_bounded_discovery_is_inclusive_and_uses_chapter_id_only() -> None:
    payload = _payload(
        _chapter(101, label="#1"),
        _chapter(202, label="#2"),
        _chapter(303, label="bonus"),
        _chapter(404, label="#4"),
    )
    target = _target(
        scope=DiscoveryScope(
            from_url="https://zebrack-comic.shueisha.co.jp/title/5123/chapter/303/viewer",
            through_url="https://zebrack-comic.shueisha.co.jp/title/5123/chapter/202/viewer?x=1",
        )
    )
    records = [
        record
        async for record in ZeblackDiscoveryAdapter().iter_records(
            _FakePage(["101", "202", "303", "404"], [_FakeResponse(payload)]),
            target,
            "full",
        )
    ]
    assert [record.source.external_id for record in records] == ["303", "202"]
    assert [record.source.global_display_position for record in records] == [3, 2]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scope",
    [
        DiscoveryScope(from_url="https://zebrack-comic.shueisha.co.jp/title/9999/chapter/202/viewer"),
        DiscoveryScope(from_url="https://zebrack-comic.shueisha.co.jp/title/5123/chapter/999/viewer"),
        DiscoveryScope(
            from_url="https://zebrack-comic.shueisha.co.jp/title/5123/chapter/101/viewer",
            through_url="https://zebrack-comic.shueisha.co.jp/title/5123/chapter/202/viewer",
        ),
        DiscoveryScope(from_url="https://example.test/title/5123/chapter/202/viewer"),
    ],
)
async def test_zeblack_invalid_boundaries_fail_closed_without_yield(
    scope: DiscoveryScope,
) -> None:
    payload = _payload(_chapter(101, label="#1"), _chapter(202, label="#2"))
    yielded: list[object] = []
    with pytest.raises(DiscoveryIncompleteError):
        async for record in ZeblackDiscoveryAdapter().iter_records(
            _FakePage(["101", "202"], [_FakeResponse(payload)]),
            _target(scope=scope),
            "full",
        ):
            yielded.append(record)
    assert yielded == []
@pytest.mark.asyncio
@pytest.mark.parametrize("conflict", ["content", "order"])
async def test_zeblack_conflicting_duplicate_responses_fail_closed(conflict: str) -> None:
    first = _payload(_chapter(101, label="#1"), _chapter(202, label="#2"))
    second = (
        _payload(_chapter(101, label="#1"), _chapter(202, label="#9"))
        if conflict == "content"
        else _payload(_chapter(202, label="#2"), _chapter(101, label="#1"))
    )
    yielded = []
    with pytest.raises(DiscoveryIncompleteError, match="protobuf responses disagree"):
        async for record in ZeblackDiscoveryAdapter().iter_records(
            _FakePage(["101", "202"], [_FakeResponse(first), _FakeResponse(second)]),
            _target(),
            "full",
        ):
            yielded.append(record)
    assert yielded == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("dom_rows", "payload_rows", "error"),
    [
        (["101", "202", "303"], [101, 202], "ID sets do not match"),
        (["101", "202"], [101, 202, 303], "ID sets do not match"),
        (["101", "101"], [101], "duplicate Zeblack DOM chapter ids"),
        (["101", "202"], [202, 101], "ID orders do not match"),
    ],
)
async def test_zeblack_dom_and_protobuf_listing_must_match_before_yield(
    dom_rows: list[str], payload_rows: list[int], error: str
) -> None:
    payload = _payload(*(_chapter(chapter_id) for chapter_id in payload_rows))
    yielded: list[object] = []
    with pytest.raises(DiscoveryIncompleteError, match=error):
        async for record in ZeblackDiscoveryAdapter().iter_records(
            _FakePage(dom_rows, [_FakeResponse(payload)]),
            _target(),
            "full",
        ):
            yielded.append(record)
    assert yielded == []


@pytest.mark.asyncio
async def test_zeblack_complete_listing_preview_is_latest_first_and_read_only() -> None:
    payload = _payload(
        _chapter(303, label="#7"),
        _chapter(101, label="bonus"),
        _chapter(202, label="#1"),
    )
    preview = await ZeblackDiscoveryAdapter().preview_complete_listing(
        _FakePage(["303", "101", "202"], [_FakeResponse(payload)]), _target()
    )
    assert preview.ready
    assert preview.listing_identity == "zeblack-title:5123"
    assert [row.external_id for row in preview.rows] == ["202", "101", "303"]
    assert [row.site_position for row in preview.rows] == [3, 2, 1]
    assert [row.display_title for row in preview.rows] == ["#1", "bonus", "#7"]
    assert preview.digest


@pytest.mark.asyncio
async def test_zeblack_exclusion_preview_is_replayed_once_without_rereading() -> None:
    payload = _payload(_chapter(101, label="#1"), _chapter(202, label="#2"))
    page = _FakePage(["101", "202"], [_FakeResponse(payload)])
    target = _target(scope=DiscoveryScope(excluded_external_ids=("202",)))
    adapter = ZeblackDiscoveryAdapter()
    calls = 0
    original = adapter._load_listing

    async def load_once(*args, **kwargs):
        nonlocal calls
        calls += 1
        return await original(*args, **kwargs)

    adapter._load_listing = load_once  # type: ignore[method-assign]
    await adapter.prepare_exclusion_preview(page, target)
    records = [record async for record in adapter.iter_records(page, target, "full")]
    assert calls == 1
    assert [record.source.external_id for record in records] == ["101"]


@pytest.mark.asyncio
async def test_zeblack_unknown_exclusion_fails_before_yield() -> None:
    payload = _payload(_chapter(101, label="#1"), _chapter(202, label="#2"))
    yielded: list[object] = []
    with pytest.raises(DiscoveryIncompleteError, match="fresh prepared"):
        async for record in ZeblackDiscoveryAdapter().iter_records(
            _FakePage(["101", "202"], [_FakeResponse(payload)]),
            _target(scope=DiscoveryScope(excluded_external_ids=("999",))),
            "full",
        ):
            yielded.append(record)
    assert yielded == []


@pytest.mark.asyncio
async def test_zeblack_exclusion_replay_requires_fresh_matching_preparation() -> None:
    payload = _payload(_chapter(101, label="#1"), _chapter(202, label="#2"))
    page = _FakePage(["101", "202"], [_FakeResponse(payload)])
    target = _target(scope=DiscoveryScope(excluded_external_ids=("202",)))
    adapter = ZeblackDiscoveryAdapter()
    with pytest.raises(DiscoveryIncompleteError, match="fresh prepared"):
        _ = [record async for record in adapter.iter_records(page, target, "full")]
    await adapter.prepare_exclusion_preview(page, target)
    adapter._exclusion_preview_cache["expires_at"] = 0
    with pytest.raises(DiscoveryIncompleteError, match="fresh prepared"):
        _ = [record async for record in adapter.iter_records(page, target, "full")]


def test_zeblack_exclusion_outside_boundaries_is_rejected() -> None:
    records = ZeblackDiscoveryAdapter._build_records(
        [_DomChapter("101", 0), _DomChapter("202", 1)],
        decode_zeblack_chapter_records(
            _payload(_chapter(101, label="#1"), _chapter(202, label="#2")),
            expected_title_id="5123",
        ),
        target=_target(),
        target_identity=parse_zeblack_chapter_list_url(_target().url),
    )
    with pytest.raises(DiscoveryIncompleteError, match="inside"):
        ZeblackDiscoveryAdapter._apply_discovery_scope(
            records,
            "5123",
            DiscoveryScope(
                from_url="https://zebrack-comic.shueisha.co.jp/title/5123/chapter/202/viewer",
                through_url="https://zebrack-comic.shueisha.co.jp/title/5123/chapter/202/viewer",
                excluded_external_ids=("101",),
            ),
        )
