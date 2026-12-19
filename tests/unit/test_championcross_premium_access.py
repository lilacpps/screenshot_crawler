from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from screenshot_crawler.core.errors import AccessStopError, UnknownPageStateError
from screenshot_crawler.site_adapters.championcross.access import (
    ChampioncrossNativeEpisodeAccess,
    ChampioncrossNativeSeriesAccess,
    ChampioncrossSeriesQuery,
    ChampioncrossWorkTicketObserver,
    _ChampioncrossRequest,
    _ChampioncrossTicketObservation,
    _ticket_json_episode,
    _ticket_json_series_response,
    parse_championcross_series_query,
)
from screenshot_crawler.site_adapters.championcross.adapter import (
    ChampioncrossAdapter,
    _wait_for_visible_reader_body_until,
)
from screenshot_crawler.site_adapters.championcross.premium_access import (
    ChampioncrossPremiumEntry,
    ChampioncrossPremiumObserver,
    _candidate_pool,
    _is_supported_ticket_content_type,
    _Observation,
    _RequestInfo,
    _same_episode_snapshot_except_recovery_tick,
    _ticket_checkout,
)

WORK_HASH = "e1aa05ff39ede"
EPISODE_ID = "9be2fa7797f29"
BASE = "https://championcross.jp"


@pytest.mark.parametrize(
    ("recovery", "recovery_state", "changed_field", "expected"),
    [
        (50_253, "valid", None, True),
        (50_250, "valid", None, True),
        (0, "valid", None, False),
        (None, "missing", None, False),
        (None, "null", None, False),
        (None, "malformed", None, False),
        (True, "valid", None, False),
        (50_254, "valid", None, False),
        (50_250, "valid", ("access", True), False),
        (50_250, "valid", ("unknown", "extra"), False),
    ],
    ids=(
        "equal-positive",
        "decreased-positive",
        "zero",
        "missing",
        "null",
        "malformed",
        "bool",
        "increased",
        "access-drift",
        "unknown-key",
    ),
)
def test_premium_preconfirmation_accepts_only_positive_recovery_countdown(
    recovery: object,
    recovery_state: str,
    changed_field: tuple[str, object] | None,
    expected: bool,
) -> None:
    previous: dict[str, object] = {
        "episode_id": EPISODE_ID,
        "work_id": WORK_HASH,
        "access": False,
        "type": "waitAndFree",
        "disabled": False,
        "remaining": None,
        "remaining_state": "missing",
        "recovery": 50_253,
        "recovery_state": "valid",
        "series_episode_number": 7,
        "series_episode_number_state": "valid",
    }
    current = dict(previous)
    current["recovery"] = recovery
    current["recovery_state"] = recovery_state
    if changed_field is not None:
        current[changed_field[0]] = changed_field[1]

    assert _same_episode_snapshot_except_recovery_tick(previous, current) is expected


async def test_reader_body_wait_deadline_covers_hanging_predicate(monkeypatch) -> None:
    started = asyncio.Event()

    async def hanging_predicate(*_args, **_kwargs) -> bool:
        started.set()
        await asyncio.Event().wait()
        return False

    monkeypatch.setattr(
        "screenshot_crawler.site_adapters.championcross.adapter.has_visible_reader_body",
        hanging_predicate,
    )
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 0.03

    assert await _wait_for_visible_reader_body_until(
        object(), "https://championcross.jp/episodes/9be2fa7797f29", deadline=deadline
    ) is False
    assert started.is_set()
    assert loop.time() < deadline + 0.05


async def test_reader_body_wait_preserves_external_cancellation(monkeypatch) -> None:
    started = asyncio.Event()

    async def hanging_predicate(*_args, **_kwargs) -> bool:
        started.set()
        await asyncio.Event().wait()
        return False

    monkeypatch.setattr(
        "screenshot_crawler.site_adapters.championcross.adapter.has_visible_reader_body",
        hanging_predicate,
    )
    loop = asyncio.get_running_loop()
    task = asyncio.create_task(
        _wait_for_visible_reader_body_until(
            object(),
            "https://championcross.jp/episodes/9be2fa7797f29",
            deadline=loop.time() + 1,
        )
    )
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_reader_body_wait_does_not_accept_positive_result_after_deadline(monkeypatch) -> None:
    calls = 0

    async def immediate_positive(*_args, **_kwargs) -> bool:
        nonlocal calls
        calls += 1
        return True

    monkeypatch.setattr(
        "screenshot_crawler.site_adapters.championcross.adapter.has_visible_reader_body",
        immediate_positive,
    )
    loop = asyncio.get_running_loop()

    assert await _wait_for_visible_reader_body_until(
        object(), "https://championcross.jp/episodes/9be2fa7797f29", deadline=loop.time() - 1
    ) is False
    assert calls == 0


@pytest.mark.parametrize("resource", ["work_ticket", "premium_ticket"])
async def test_quota_viewer_gate_keeps_original_absolute_deadline(resource: str) -> None:
    adapter = ChampioncrossAdapter()
    adapter._target_url = f"{BASE}/episodes/{EPISODE_ID}"
    adapter._episode_id = EPISODE_ID
    adapter._expected_work_id = WORK_HASH
    adapter._quota_resource = resource
    expiry = datetime.now(UTC) + timedelta(minutes=1)
    seen_deadlines: list[float] = []

    class Observer:
        async def wait_for_current_grant_until(self, *, deadline: float):
            seen_deadlines.append(deadline)
            return expiry

    if resource == "work_ticket":
        adapter._work_ticket_observer = Observer()
        adapter._work_ticket_expiry = expiry
    else:
        class Entry:
            _expiry = expiry

            async def wait_for_current_grant_until(self, *, deadline: float):
                seen_deadlines.append(deadline)
                return expiry

        adapter._premium_ticket_entry = Entry()

    class Page:
        def __init__(self) -> None:
            self.url = adapter._target_url

        async def evaluate(self, *_args, **_kwargs):
            await asyncio.Event().wait()

    loop = asyncio.get_running_loop()
    deadline = loop.time() + 0.02
    with pytest.raises(UnknownPageStateError, match="within its deadline"):
        await adapter._require_current_access(Page(), deadline=deadline)
    assert seen_deadlines == [deadline]


@pytest.mark.parametrize(
    ("content_type", "expected"),
    [
        ("application/json", True),
        ("application/json; charset=utf-8", True),
        ("text/plain;charset=UTF-8", True),
        (" TEXT/PLAIN;CHARSET=utf-8 ", True),
        (None, False),
        ("", False),
        ("text/plain", False),
        ("text/plain; charset=utf-8", False),
        ("text/plain;charset=iso-8859-1", False),
        ("text/plain;charset=utf-8;foo=bar", False),
        ("application/octet-stream", False),
    ],
)
def test_ticket_checkout_content_type_is_narrowly_compatible(
    content_type: object, expected: bool
) -> None:
    assert _is_supported_ticket_content_type(content_type) is expected


@pytest.mark.parametrize(
    ("status", "error", "expected"),
    [
        (429, "http_status", AccessStopError),
        (200, "response_work_identity_conflict", UnknownPageStateError),
        (200, "invalid_json", UnknownPageStateError),
        (None, "request_failed", UnknownPageStateError),
    ],
)
def test_work_observer_does_not_hide_newer_noncovering_series_failure(
    status: int | None, error: str, expected: type[Exception]
) -> None:
    now = datetime.now(UTC)
    pin = ChampioncrossSeriesQuery(WORK_HASH, 10, 10)
    partial = ChampioncrossSeriesQuery(WORK_HASH, 1, 5)
    observer = object.__new__(ChampioncrossWorkTicketObserver)
    observer.page = None
    observer.episode_id = EPISODE_ID
    observer.work_id = WORK_HASH
    observer._requests = {}
    observer._observations = [
        _ChampioncrossTicketObservation(
            "episode",
            now - timedelta(seconds=4),
            200,
            episode=ChampioncrossNativeEpisodeAccess(
                EPISODE_ID,
                WORK_HASH,
                True,
                "purchased",
                False,
                1_000,
                "valid",
                0,
                "valid",
                10,
                "valid",
            ),
        ),
        _ChampioncrossTicketObservation(
            "series",
            now - timedelta(seconds=3),
            200,
            series=ChampioncrossNativeSeriesAccess(
                EPISODE_ID, True, "purchased", 1_000, "valid", WORK_HASH
            ),
            series_query=pin,
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
            series_point_shape_valid=True,
        ),
        _ChampioncrossTicketObservation(
            "series",
            now - timedelta(seconds=1),
            status,
            error=error,
            series_query=partial,
        ),
    ]
    observer._tasks = set()
    observer._changed = None
    observer._closed = False
    observer.overflow = False
    observer._confirmed_account_id = None
    observer._confirmed_episode_started_at = None
    observer._confirmed_series_started_at = None
    observer._confirmed_expiry = None
    observer._confirmed_access_type = None
    observer._pinned_series_query = pin
    observer._pinned_episode_number = 10
    observer._initial_target_lookup_attempted = True
    observer._work_post_action_series_reads = 0

    with pytest.raises(expected):
        if expected is AccessStopError:
            observer.latest("series")
        else:
            observer.assert_series_observations_safe()


@pytest.mark.parametrize(
    ("status", "error", "expected"),
    [
        (429, "request_or_response_invalid", AccessStopError),
        (200, "response_work_identity_conflict", UnknownPageStateError),
        (200, "native_response_unreadable", UnknownPageStateError),
    ],
)
def test_premium_observer_does_not_hide_newer_noncovering_series_failure(
    status: int | None, error: str, expected: type[Exception]
) -> None:
    now = datetime.now(UTC)
    pin = ChampioncrossSeriesQuery(WORK_HASH, 10, 10)
    partial = ChampioncrossSeriesQuery(WORK_HASH, 1, 5)
    observer = object.__new__(ChampioncrossPremiumObserver)
    observer._changed = asyncio.Event()
    observer._ticket_reload_started_at = None
    observer.page = None
    observer.episode_id = EPISODE_ID
    observer.work_id = WORK_HASH
    observer._requests = {}
    observer._observations = {
        "episode": [
            _Observation(
                "episode",
                now - timedelta(seconds=4),
                200,
                {
                    "episode_id": EPISODE_ID,
                    "work_id": WORK_HASH,
                    "series_episode_number": 10,
                    "series_episode_number_state": "valid",
                },
            )
        ],
        "series": [
            _Observation(
                "series",
                now - timedelta(seconds=3),
                200,
                {
                    "episode_id": EPISODE_ID,
                    "work_id": WORK_HASH,
                    "access": True,
                    "type": "purchased",
                    "remaining": 1_000,
                    "remaining_state": "valid",
                },
                series_query=pin,
                series_row_count=1,
                series_target_row_count=1,
                series_off_target_count=0,
                series_point_shape_valid=True,
            ),
            _Observation(
                "series",
                now - timedelta(seconds=1),
                status,
                None,
                error,
                series_query=partial,
            ),
        ],
    }
    observer._tasks = set()
    observer._completed = set()
    observer._pinned_series_query = pin
    observer._pinned_episode_number = 10
    observer._initial_target_lookup_attempted = True
    observer._closed = False
    observer.overflow = False

    with pytest.raises(expected):
        if expected is AccessStopError:
            observer.latest("series")
        else:
            observer.assert_series_observations_safe()


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            "seriesHash=e1aa05ff39ede&episodeFrom=63&episodeTo=67",
            ChampioncrossSeriesQuery("e1aa05ff39ede", 63, 67),
        ),
        (
            "episodeTo=10&seriesHash=e1aa05ff39ede&episodeFrom=10",
            ChampioncrossSeriesQuery("e1aa05ff39ede", 10, 10),
        ),
    ],
)
def test_native_series_query_requires_exact_work_and_bounded_ordered_range(query, expected) -> None:
    assert parse_championcross_series_query(query, expected_work_id=WORK_HASH) == expected


@pytest.mark.parametrize(
    "query",
    [
        "seriesHash=wrong&episodeFrom=10&episodeTo=10",
        "seriesHash=e1aa05ff39ede&episodeFrom=0&episodeTo=10",
        "seriesHash=e1aa05ff39ede&episodeFrom=11&episodeTo=10",
        "seriesHash=e1aa05ff39ede&episodeFrom=1000001&episodeTo=1000001",
        "seriesHash=e1aa05ff39ede&episodeFrom=10&episodeTo=10&extra=1",
        "seriesHash=e1aa05ff39ede&episodeFrom=10&episodeFrom=10&episodeTo=10",
    ],
)
def test_native_series_query_rejects_unbound_or_malformed_ranges(query: str) -> None:
    assert parse_championcross_series_query(query, expected_work_id=WORK_HASH) is None


def test_episode_native_series_number_is_typed_and_bounded() -> None:
    base = {
        "episode": {
            "id": EPISODE_ID,
            "series": {"id": WORK_HASH},
            "access": {
                "episodeId": EPISODE_ID,
                "hasAccess": False,
                "accessType": "waitAndFree",
                "isDisableBonus": False,
            },
        }
    }
    valid = _ticket_json_episode(
        {"episode": {**base["episode"], "seriesEpisodeNumber": 10}},
        episode_id=EPISODE_ID,
        work_id=WORK_HASH,
    )
    assert valid is not None
    assert valid.series_episode_number == 10
    assert valid.series_episode_number_state == "valid"
    for value in (True, 0, 1_000_001, "10", None):
        parsed = _ticket_json_episode(
            {"episode": {**base["episode"], "seriesEpisodeNumber": value}},
            episode_id=EPISODE_ID,
            work_id=WORK_HASH,
        )
        assert parsed is not None
        assert parsed.series_episode_number is None
        assert parsed.series_episode_number_state == "invalid"


def test_point_series_response_requires_one_exact_row_and_consistent_work_identity() -> None:
    query = ChampioncrossSeriesQuery(WORK_HASH, 10, 10)
    row = {
        "episodeId": EPISODE_ID,
        "hasAccess": False,
        "accessType": "waitAndFree",
    }
    parsed = _ticket_json_series_response(
        {
            "seriesAccess": {
                "seriesHash": WORK_HASH,
                "seriesId": WORK_HASH,
                "episodeAccesses": [row],
            }
        },
        episode_id=EPISODE_ID,
        work_id=WORK_HASH,
        query=query,
    )
    assert parsed[0] is not None
    assert parsed[1] is None
    assert parsed[2:] == (1, 1, 0, True)

    for rows, series_hash, series_id in (
        ([row, row], WORK_HASH, WORK_HASH),
        ([{**row, "episodeId": "another-episode"}], WORK_HASH, WORK_HASH),
        ([row], "another-work", WORK_HASH),
        ([row], WORK_HASH, 17),
    ):
        rejected = _ticket_json_series_response(
            {
                "seriesAccess": {
                    "seriesHash": series_hash,
                    "seriesId": series_id,
                    "episodeAccesses": rows,
                }
            },
            episode_id=EPISODE_ID,
            work_id=WORK_HASH,
            query=query,
        )
        assert rejected[0] is None
        assert rejected[1] is not None


class _Observer:
    def __init__(self, values: dict[str, _Observation]) -> None:
        self.values = values
        self.overflow = False
        self._requests = {}
        self._completed = set()
        self._ticket_reload_started_at = None
        self._pinned_episode_number = None
        self._pinned_series_query = None
        self._observations = {"series": []}

    def latest(self, kind: str, *, after: datetime | None = None) -> _Observation | None:
        row = self.values.get(kind)
        if row is None or (after is not None and row.started_at <= after):
            return None
        return row

    def target_state(
        self,
        *,
        after: datetime | None = None,
        require_access: bool = False,
        expected_access_type: str | None = None,
        maximum_remaining_seconds: int | None = None,
    ) -> tuple[_Observation, _Observation, _Observation] | None:
        rows = tuple(self.latest(kind, after=after) for kind in ("auth", "episode", "series"))
        if all(row is not None for row in rows) and require_access:
            series = rows[2]
            assert series is not None and series.value is not None
            if (
                series.value.get("access") is not True
                or expected_access_type is not None
                and series.value.get("type") != expected_access_type
                or series.value.get("remaining_state") in {"null", "malformed"}
                or series.value.get("remaining_state") == "valid"
                and (
                    not isinstance(series.value.get("remaining"), int)
                    or series.value.get("remaining", 0) <= 1
                    or maximum_remaining_seconds is not None
                    and series.value.get("remaining", 0) > maximum_remaining_seconds
                )
            ):
                raise UnknownPageStateError("test observer saw an invalid series grant")
        return rows if all(row is not None for row in rows) else None  # type: ignore[return-value]

    def latest_pinned_series(
        self, *, after: datetime | None = None
    ) -> _Observation | None:
        return self.latest("series", after=after)

    def assert_series_observations_safe(
        self,
        *,
        after: datetime | None = None,
        require_access: bool = False,
        expected_access_type: str | None = None,
        maximum_remaining_seconds: int | None = None,
    ) -> None:
        row = self.latest_pinned_series(after=after)
        if row is not None and row.value is not None and require_access:
            series = row.value
            if (
                series.get("access") is not True
                or expected_access_type is not None
                and series.get("type") != expected_access_type
                or series.get("remaining_state") in {"null", "malformed"}
                or series.get("remaining_state") == "valid"
                and (
                    not isinstance(series.get("remaining"), int)
                    or series.get("remaining", 0) <= 1
                    or maximum_remaining_seconds is not None
                    and series.get("remaining", 0) > maximum_remaining_seconds
                )
            ):
                raise UnknownPageStateError("test observer saw an invalid series grant")

    def cap_grant_expiry(
        self,
        expiry: datetime,
        *,
        expected_access_type: str,
        after: datetime | None = None,
    ) -> datetime | None:
        return expiry


def _observation(kind: str, started_at: datetime, value: dict[str, object]) -> _Observation:
    return _Observation(kind, started_at, 200, value)


def _entry_with_proof(
    checkout_at: datetime,
    *,
    episode_remaining: int = 1_296_000,
    series_state: str = "valid",
    series_remaining: int = 1_296_000,
    native_delay: timedelta = timedelta(seconds=2),
) -> ChampioncrossPremiumEntry:
    entry = object.__new__(ChampioncrossPremiumEntry)
    entry.episode_id = EPISODE_ID
    entry.work_id = WORK_HASH
    native_at = checkout_at + native_delay
    rows = {
        "checkout": _observation("checkout", checkout_at, {"status": 200}),
        "auth": _observation("auth", native_at, {"user": 123}),
        "stock": _observation("stock", native_at, {"count": 9, "coins": 25}),
        "episode": _observation(
            "episode",
            native_at,
            {
                "episode_id": EPISODE_ID,
                "work_id": WORK_HASH,
                "access": True,
                "type": "purchased",
                "remaining_state": "valid",
                "remaining": episode_remaining,
            },
        ),
        "series": _observation(
            "series",
            native_at,
            {
                "episode_id": EPISODE_ID,
                "work_id": WORK_HASH,
                "access": True,
                "type": "purchased",
                "remaining_state": series_state,
                "remaining": series_remaining if series_state == "valid" else None,
            },
        ),
    }
    entry.observer = _Observer(rows)
    return entry


def test_ticket_checkout_requires_exact_one_article_and_zero_coin_payload() -> None:
    assert _ticket_checkout(
        {"articleIds": [EPISODE_ID], "amount": 0, "ticketCount": 1}, EPISODE_ID
    )
    assert not _ticket_checkout(
        {"articleIds": [EPISODE_ID], "amount": 1, "ticketCount": 1}, EPISODE_ID
    )
    assert not _ticket_checkout(
        {"articleIds": [EPISODE_ID, EPISODE_ID], "amount": 0, "ticketCount": 1}, EPISODE_ID
    )


def test_premium_candidate_identity_uses_site_work_hash_not_catalog_integer() -> None:
    candidates = tuple(
        SimpleNamespace(
            locator=f"{BASE}/episodes/{episode_id}",
            external_id=f"{WORK_HASH}:{episode_id}",
            work_id=17,
            source_id=index,
            site="championcross",
            quota_resource="premium_ticket",
            access_strategy="quota",
            consumes_quota=True,
        )
        for index, episode_id in enumerate((EPISODE_ID, "9be2fa7797f30"), start=1)
    )
    assert _candidate_pool(candidates, "premium_ticket") == (WORK_HASH, EPISODE_ID)


@pytest.mark.parametrize(
    ("series_state", "series_remaining"),
    [("null", None), ("malformed", None), ("valid", 0), ("valid", 1)],
)
def test_confirmation_rejects_explicit_invalid_series_expiry(
    series_state: str, series_remaining: int | None
) -> None:
    checkout_at = datetime(2026, 12, 18, tzinfo=UTC)
    entry = _entry_with_proof(
        checkout_at,
        series_state=series_state,
        series_remaining=series_remaining or 0,
    )
    with pytest.raises(UnknownPageStateError):
        entry._confirmed_proof(
            checkout_at,
            account_id=123,
            old_stock={"count": 10, "coins": 25},
            entry_native={"access": False},
        )


def test_confirmation_caps_delayed_full_term_at_fifteen_days_from_checkout() -> None:
    checkout_at = datetime(2026, 12, 18, tzinfo=UTC)
    entry = _entry_with_proof(checkout_at, native_delay=timedelta(seconds=2))
    proof = entry._confirmed_proof(
        checkout_at,
        account_id=123,
        old_stock={"count": 10, "coins": 25},
        entry_native={"access": False},
    )
    assert proof is not None
    consumed_at, expiry, stock = proof
    assert consumed_at == checkout_at
    assert expiry == checkout_at + timedelta(days=15)
    assert stock == 9


def test_current_grant_expires_from_newer_short_native_timer() -> None:
    now = datetime.now(UTC)
    checkout_at = now - timedelta(minutes=1)
    entry = _entry_with_proof(checkout_at, episode_remaining=5, series_state="missing")
    entry._confirmed_at = checkout_at
    entry._account_id = 123
    entry._expiry = checkout_at + timedelta(days=15)
    entry._grant_type = "purchased"
    episode = entry.observer.values["episode"]
    entry.observer.values["episode"] = _observation(
        "episode",
        now - timedelta(seconds=10),
        {**episode.value, "remaining": 5},
    )
    assert not entry.require_current_grant()


def test_current_grant_rejects_explicit_invalid_series_timer() -> None:
    now = datetime.now(UTC)
    checkout_at = now - timedelta(minutes=1)
    entry = _entry_with_proof(checkout_at, series_state="valid", series_remaining=60)
    entry._confirmed_at = checkout_at
    entry._account_id = 123
    entry._expiry = checkout_at + timedelta(days=15)
    entry._grant_type = "purchased"
    series = entry.observer.values["series"]
    entry.observer.values["series"] = _observation(
        "series", now - timedelta(seconds=1), {**series.value, "remaining": 0}
    )
    assert not entry.require_current_grant()


class _HeldResponse:
    def __init__(self, request, payload: object, release: asyncio.Event) -> None:
        self.request = request
        self.url = request.url
        self.status = 200
        self._payload = payload
        self._release = release

    async def body(self) -> bytes:
        await self._release.wait()
        return json.dumps(self._payload).encode()


class _HeldRequest:
    def __init__(self, url: str) -> None:
        self.url = url


@pytest.mark.asyncio
async def test_work_observer_keeps_newer_auth_pending_until_body_is_parsed() -> None:
    now = datetime.now(UTC)
    request = SimpleNamespace(url=f"{BASE}/api/auth/session")
    release = asyncio.Event()
    observer = object.__new__(ChampioncrossWorkTicketObserver)
    observer.page = None
    observer.episode_id = EPISODE_ID
    observer.work_id = WORK_HASH
    observer._requests = {
        id(request): _ChampioncrossRequest("auth", now)
    }
    observer._checkout_dispatch_times = {}
    observer._observations = [
        _ChampioncrossTicketObservation(
            "auth", now - timedelta(seconds=1), 200, auth_positive=True, account_id=123
        )
    ]
    observer._observations.extend(
        [
            _ChampioncrossTicketObservation(
                "episode",
                now - timedelta(seconds=1),
                200,
                episode=ChampioncrossNativeEpisodeAccess(
                    EPISODE_ID, WORK_HASH, True, "purchased", False, 1000, "valid",
                    0, "valid", 10, "valid",
                ),
            ),
            _ChampioncrossTicketObservation(
                "series",
                now - timedelta(seconds=1),
                200,
                series=ChampioncrossNativeSeriesAccess(
                    EPISODE_ID, True, "purchased", 1000, "valid", WORK_HASH
                ),
                series_query=ChampioncrossSeriesQuery(WORK_HASH, 10, 10),
                series_row_count=1,
                series_target_row_count=1,
                series_off_target_count=0,
                series_point_shape_valid=True,
            ),
        ]
    )
    observer._tasks = set()
    observer._changed = asyncio.Event()
    observer._closed = False
    observer.overflow = False
    observer._confirmed_account_id = None
    observer._confirmed_episode_started_at = None
    observer._confirmed_series_started_at = None
    observer._confirmed_expiry = None
    observer._confirmed_access_type = None
    observer._pinned_series_query = ChampioncrossSeriesQuery(WORK_HASH, 10, 10)
    observer._pinned_episode_number = 10
    observer._initial_target_lookup_attempted = False
    observer._work_post_action_series_reads = 0
    observer._confirmed_account_id = 123
    observer._confirmed_episode_started_at = now - timedelta(seconds=1)
    observer._confirmed_series_started_at = now - timedelta(seconds=1)
    observer._confirmed_expiry = now + timedelta(days=1)
    observer._confirmed_access_type = "purchased"

    observer._on_response(_HeldResponse(request, {"user": 456}, release))
    await asyncio.sleep(0)
    assert observer.latest("auth") is None
    assert observer.require_current_grant() is None

    pending = tuple(observer._tasks)
    release.set()
    await asyncio.gather(*pending)
    latest = observer.latest("auth")
    assert latest is not None and latest.account_id == 456
    assert observer.require_current_grant() is None


@pytest.mark.asyncio
async def test_work_observer_waits_for_newer_noncovering_series_body_before_using_cached_grant() -> None:
    now = datetime.now(UTC)
    query = ChampioncrossSeriesQuery(WORK_HASH, 10, 10)
    pending_query = ChampioncrossSeriesQuery(WORK_HASH, 1, 5)
    request = _HeldRequest(f"{BASE}/api/series/access?{pending_query.as_query()}")
    release = asyncio.Event()
    observer = object.__new__(ChampioncrossWorkTicketObserver)
    observer.page = None
    observer.episode_id = EPISODE_ID
    observer.work_id = WORK_HASH
    observer._requests = {
        id(request): _ChampioncrossRequest(
            "series", now, series_hash=WORK_HASH, series_query=pending_query
        )
    }
    observer._checkout_dispatch_times = {}
    observer._observations = [
        _ChampioncrossTicketObservation(
            "auth", now - timedelta(seconds=1), 200, auth_positive=True, account_id=123
        ),
        _ChampioncrossTicketObservation(
            "episode",
            now - timedelta(seconds=1),
            200,
            episode=ChampioncrossNativeEpisodeAccess(
                EPISODE_ID,
                WORK_HASH,
                True,
                "purchased",
                False,
                1000,
                "valid",
                0,
                "valid",
                10,
                "valid",
            ),
        ),
        _ChampioncrossTicketObservation(
            "series",
            now - timedelta(seconds=1),
            200,
            series=ChampioncrossNativeSeriesAccess(
                EPISODE_ID, True, "purchased", 1000, "valid", WORK_HASH
            ),
            series_query=query,
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
            series_point_shape_valid=True,
        )
    ]
    observer._tasks = set()
    observer._changed = asyncio.Event()
    observer._closed = False
    observer.overflow = False
    confirmed_at = now - timedelta(seconds=1)
    observer._confirmed_account_id = 123
    observer._confirmed_episode_started_at = confirmed_at
    observer._confirmed_series_started_at = confirmed_at
    observer._confirmed_expiry = now + timedelta(days=1)
    observer._confirmed_access_type = "purchased"
    observer._pinned_series_query = query
    observer._pinned_episode_number = 10
    observer._initial_target_lookup_attempted = True
    observer._work_post_action_series_reads = 0
    response = _HeldResponse(
        request,
        {
            "seriesAccess": {
                "seriesHash": WORK_HASH,
                "episodeAccesses": [],
            }
        },
        release,
    )

    observer._on_response(response)
    await asyncio.sleep(0)
    assert observer.latest_pinned_series() is None
    assert observer.require_current_grant() is None

    pending = tuple(observer._tasks)
    release.set()
    await asyncio.gather(*pending)
    current = observer.latest_pinned_series()
    assert current is not None and current.series is not None
    assert current.series.has_access is True
    assert observer.require_current_grant() is not None


@pytest.mark.asyncio
async def test_premium_observer_waits_for_newer_noncovering_series_body_before_cached_grant() -> None:
    now = datetime.now(UTC)
    query = ChampioncrossSeriesQuery(WORK_HASH, 10, 10)
    pending_query = ChampioncrossSeriesQuery(WORK_HASH, 1, 5)
    request = _HeldRequest(f"{BASE}/api/series/access?{pending_query.as_query()}")
    release = asyncio.Event()
    observer = object.__new__(ChampioncrossPremiumObserver)
    observer._changed = asyncio.Event()
    observer._ticket_reload_started_at = None
    observer.page = None
    observer.episode_id = EPISODE_ID
    observer.work_id = WORK_HASH
    observer._requests = {request: _RequestInfo("series", now, True, pending_query)}
    observer._observations = {
        "auth": [
            _Observation("auth", now - timedelta(seconds=1), 200, {"user": 123})
        ],
        "episode": [
            _Observation(
                "episode",
                now - timedelta(seconds=1),
                200,
                {
                    "episode_id": EPISODE_ID,
                    "work_id": WORK_HASH,
                    "access": True,
                    "type": "purchased",
                    "remaining": 1000,
                    "remaining_state": "valid",
                    "series_episode_number": 10,
                    "series_episode_number_state": "valid",
                },
            )
        ],
        "series": [
            _Observation(
                "series",
                now - timedelta(seconds=1),
                200,
                {
                    "episode_id": EPISODE_ID,
                    "work_id": WORK_HASH,
                    "access": True,
                    "type": "purchased",
                    "remaining": 1000,
                    "remaining_state": "valid",
                },
                series_query=query,
                series_row_count=1,
                series_target_row_count=1,
                series_off_target_count=0,
                series_point_shape_valid=True,
            )
        ]
    }
    observer._tasks = set()
    observer._completed = set()
    observer._pinned_series_query = query
    observer._pinned_episode_number = 10
    observer._initial_target_lookup_attempted = True
    observer._closed = False
    observer.overflow = False
    entry = object.__new__(ChampioncrossPremiumEntry)
    entry.episode_id = EPISODE_ID
    entry.work_id = WORK_HASH
    entry.observer = observer
    entry._confirmed_at = now - timedelta(seconds=1)
    entry._account_id = 123
    entry._expiry = now + timedelta(days=1)
    entry._grant_type = "purchased"
    response = _HeldResponse(
        request,
        {
            "seriesAccess": {
                "seriesHash": WORK_HASH,
                "episodeAccesses": [],
            }
        },
        release,
    )

    observer._on_response(response)
    await asyncio.sleep(0)
    assert observer.latest_pinned_series() is None
    assert entry.require_current_grant() is None

    pending = tuple(observer._tasks)
    release.set()
    await asyncio.gather(*pending)
    current = observer.latest_pinned_series()
    assert current is not None and current.value is not None
    assert current.value["access"] is True
    assert entry.require_current_grant() is not None


def test_work_postproof_requires_fresh_observation_for_the_pinned_query() -> None:
    now = datetime.now(UTC)
    pin = ChampioncrossSeriesQuery(WORK_HASH, 10, 10)
    covering = ChampioncrossSeriesQuery(WORK_HASH, 1, 30)
    observer = object.__new__(ChampioncrossWorkTicketObserver)
    observer.page = None
    observer.episode_id = EPISODE_ID
    observer.work_id = WORK_HASH
    observer._requests = {}
    observer._checkout_dispatch_times = {}
    observer._observations = [
        _ChampioncrossTicketObservation(
            "series",
            now - timedelta(seconds=2),
            200,
            series=ChampioncrossNativeSeriesAccess(
                EPISODE_ID, True, "purchased", 1000, "valid", WORK_HASH
            ),
            series_query=pin,
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
            series_point_shape_valid=True,
        ),
        _ChampioncrossTicketObservation(
            "series",
            now,
            200,
            series=ChampioncrossNativeSeriesAccess(
                EPISODE_ID, True, "purchased", 1000, "valid", WORK_HASH
            ),
            series_query=covering,
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        ),
    ]
    observer._tasks = set()
    observer._changed = asyncio.Event()
    observer._closed = False
    observer.overflow = False
    observer._pinned_series_query = pin
    observer._pinned_episode_number = 10

    assert observer.latest("series") is not None
    assert observer.latest_pinned_series(after=now - timedelta(seconds=1)) is None


def test_premium_postproof_requires_fresh_observation_for_the_pinned_query() -> None:
    now = datetime.now(UTC)
    pin = ChampioncrossSeriesQuery(WORK_HASH, 10, 10)
    covering = ChampioncrossSeriesQuery(WORK_HASH, 1, 30)
    observer = object.__new__(ChampioncrossPremiumObserver)
    observer._changed = asyncio.Event()
    observer._ticket_reload_started_at = None
    observer.page = None
    observer.episode_id = EPISODE_ID
    observer.work_id = WORK_HASH
    observer._requests = {}
    observer._observations = {
        "episode": [
            _Observation(
                "episode",
                now - timedelta(seconds=3),
                200,
                {
                    "episode_id": EPISODE_ID,
                    "work_id": WORK_HASH,
                    "series_episode_number": 10,
                    "series_episode_number_state": "valid",
                },
            )
        ],
        "series": [
            _Observation(
                "series",
                now - timedelta(seconds=2),
                200,
                {
                    "episode_id": EPISODE_ID,
                    "work_id": WORK_HASH,
                    "access": True,
                    "type": "purchased",
                    "remaining": 1000,
                    "remaining_state": "valid",
                },
                series_query=pin,
                series_row_count=1,
                series_target_row_count=1,
                series_off_target_count=0,
                series_point_shape_valid=True,
            ),
            _Observation(
                "series",
                now,
                200,
                {
                    "episode_id": EPISODE_ID,
                    "work_id": WORK_HASH,
                    "access": True,
                    "type": "purchased",
                    "remaining": 1000,
                    "remaining_state": "valid",
                },
                series_query=covering,
                series_row_count=1,
                series_target_row_count=1,
                series_off_target_count=0,
            ),
        ]
    }
    observer._tasks = set()
    observer._completed = set()
    observer._pinned_series_query = pin
    observer._pinned_episode_number = 10
    observer._initial_target_lookup_attempted = True
    observer._closed = False
    observer.overflow = False

    assert observer.latest("series") is not None
    assert observer.latest_pinned_series(after=now - timedelta(seconds=1)) is None


def _current_work_ticket_observer(now: datetime) -> ChampioncrossWorkTicketObserver:
    confirmed = now - timedelta(seconds=10)
    pin = ChampioncrossSeriesQuery(WORK_HASH, 10, 10)
    observer = object.__new__(ChampioncrossWorkTicketObserver)
    observer.page = None
    observer.episode_id = EPISODE_ID
    observer.work_id = WORK_HASH
    observer._requests = {}
    observer._checkout_dispatch_times = {}
    observer._observations = [
        _ChampioncrossTicketObservation(
            "auth", confirmed, 200, auth_positive=True, account_id=123
        ),
        _ChampioncrossTicketObservation(
            "episode",
            confirmed,
            200,
            episode=ChampioncrossNativeEpisodeAccess(
                EPISODE_ID, WORK_HASH, True, "waitAndFree", False, 1000, "valid",
                0, "valid", 10, "valid",
            ),
        ),
        _ChampioncrossTicketObservation(
            "series",
            confirmed,
            200,
            series=ChampioncrossNativeSeriesAccess(
                EPISODE_ID, True, "waitAndFree", 1000, "valid", WORK_HASH
            ),
            series_query=pin,
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
            series_point_shape_valid=True,
        ),
    ]
    observer._tasks = set()
    observer._changed = asyncio.Event()
    observer._closed = False
    observer.overflow = False
    observer._confirmed_account_id = 123
    observer._confirmed_auth_started_at = confirmed
    observer._confirmed_episode_started_at = confirmed
    observer._confirmed_series_started_at = confirmed
    observer._confirmed_expiry = now + timedelta(days=2)
    observer._confirmed_access_type = "waitAndFree"
    observer._pinned_series_query = pin
    observer._pinned_episode_number = 10
    observer._initial_target_lookup_attempted = True
    observer._work_post_action_series_reads = 0
    return observer


def test_work_partial_missing_series_waits_for_pending_episode_identity() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    observer._observations.append(
        _ChampioncrossTicketObservation(
            "series",
            now,
            200,
            error="target_series_row_missing",
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 5),
            series_row_count=0,
            series_target_row_count=0,
            series_off_target_count=0,
        )
    )
    pending_key = object()
    observer._requests[pending_key] = _ChampioncrossRequest("episode", now)

    observer.assert_series_observations_safe()
    assert observer._latest_observation("episode") is None

    observer._requests.pop(pending_key)
    observer.assert_series_observations_safe()


def test_work_current_grant_wait_state_resolves_only_after_pending_series_finishes() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    query = ChampioncrossSeriesQuery(WORK_HASH, 47, 51)
    request_key = object()
    observer._requests[request_key] = _ChampioncrossRequest(
        "series", now, series_query=query
    )

    assert observer.current_grant_wait_state() == ("pending", None)

    observer._append(
        _ChampioncrossTicketObservation(
            "series",
            now + timedelta(milliseconds=1),
            200,
            error="target_series_row_missing",
            series_query=query,
            series_row_count=0,
            series_target_row_count=0,
            series_off_target_count=0,
        )
    )
    observer._requests.pop(request_key)
    state, expiry = observer.current_grant_wait_state()
    assert state == "ready" and expiry is not None


async def test_work_current_grant_wait_uses_one_absolute_deadline() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    observer._requests[object()] = _ChampioncrossRequest(
        "series",
        now,
        series_query=ChampioncrossSeriesQuery(WORK_HASH, 47, 51),
    )
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 0.02

    assert await observer.wait_for_current_grant_until(deadline=deadline) is None
    assert loop.time() < deadline + 0.05


async def test_work_current_grant_wait_does_not_accept_ready_after_expired_deadline() -> None:
    observer = _current_work_ticket_observer(datetime.now(UTC))
    deadline = asyncio.get_running_loop().time() - 0.001

    assert await observer.wait_for_current_grant_until(deadline=deadline) is None


@pytest.mark.parametrize("contradiction", ["auth", "episode", "series-denial"])
def test_work_current_grant_does_not_wait_past_a_completed_contradiction(
    contradiction: str,
) -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    query = ChampioncrossSeriesQuery(WORK_HASH, 47, 51)
    request_key = object()
    observer._requests[request_key] = _ChampioncrossRequest(
        "series", now, series_query=query
    )
    if contradiction == "auth":
        observer._observations.append(
            _ChampioncrossTicketObservation(
                "auth", now, 200, auth_positive=True, account_id=456
            )
        )
    elif contradiction == "episode":
        observer._observations.append(
            _ChampioncrossTicketObservation(
                "episode",
                now,
                200,
                episode=ChampioncrossNativeEpisodeAccess(
                    EPISODE_ID, WORK_HASH, False, "waitAndFree", False,
                    0, "valid", 0, "valid", 10, "valid",
                ),
            )
        )
    else:
        observer._observations.append(
            _ChampioncrossTicketObservation(
                "series",
                now,
                200,
                series=ChampioncrossNativeSeriesAccess(
                    EPISODE_ID, False, "waitAndFree", 0, "valid", WORK_HASH
                ),
                series_query=observer._pinned_series_query,
                series_row_count=1,
                series_target_row_count=1,
                series_off_target_count=0,
                series_point_shape_valid=True,
            )
        )

    assert observer.current_grant_wait_state() == ("invalid", None)


@pytest.mark.parametrize("completed_state", ["invalid", "missing", "renumbered"])
def test_work_partial_missing_series_does_not_hide_bad_completed_episode(
    completed_state: str,
) -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    prior = next(item for item in observer._observations if item.kind == "episode")
    assert prior.episode is not None
    if completed_state == "invalid":
        completed = _ChampioncrossTicketObservation(
            "episode", now, 200, error="native_shape_or_identity_invalid"
        )
    else:
        number, state = (None, "missing") if completed_state == "missing" else (11, "valid")
        completed = replace(
            prior,
            started_at=now,
            episode=replace(
                prior.episode,
                series_episode_number=number,
                series_episode_number_state=state,
            ),
        )
    observer._observations.append(completed)
    observer._observations.append(
        _ChampioncrossTicketObservation(
            "series",
            now + timedelta(milliseconds=1),
            200,
            error="target_series_row_missing",
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 5),
            series_row_count=0,
            series_target_row_count=0,
            series_off_target_count=0,
        )
    )
    pending_key = object()
    observer._requests[pending_key] = _ChampioncrossRequest(
        "episode", now + timedelta(milliseconds=2)
    )

    with pytest.raises(UnknownPageStateError, match="series observation is invalid"):
        observer.assert_series_observations_safe()


def test_premium_partial_missing_series_waits_for_pending_episode_identity() -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    observer = entry.observer
    observer._observations["series"].append(
        _Observation(
            "series",
            now,
            200,
            None,
            error="target_series_row_missing",
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 5),
            series_row_count=0,
            series_target_row_count=0,
            series_off_target_count=0,
        )
    )
    pending_key = object()
    observer._requests[pending_key] = _RequestInfo("episode", now, True)

    observer.assert_series_observations_safe()
    assert observer.latest("episode") is None

    observer._requests.pop(pending_key)
    observer.assert_series_observations_safe()


@pytest.mark.parametrize("completed_state", ["invalid", "missing", "renumbered"])
def test_premium_partial_missing_series_does_not_hide_bad_completed_episode(
    completed_state: str,
) -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    observer = entry.observer
    prior = observer._observations["episode"][-1]
    if completed_state == "invalid":
        completed = _Observation(
            "episode", now, 200, None, error="native_shape_or_identity_invalid"
        )
    else:
        assert prior.value is not None
        value = dict(prior.value)
        if completed_state == "missing":
            value["series_episode_number"] = None
            value["series_episode_number_state"] = "missing"
        else:
            value["series_episode_number"] = 11
        completed = replace(prior, started_at=now, value=value)
    observer._observations["episode"].append(completed)
    observer._observations["series"].append(
        _Observation(
            "series",
            now + timedelta(milliseconds=1),
            200,
            None,
            error="target_series_row_missing",
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 5),
            series_row_count=0,
            series_target_row_count=0,
            series_off_target_count=0,
        )
    )
    pending_key = object()
    observer._requests[pending_key] = _RequestInfo(
        "episode", now + timedelta(milliseconds=2), True
    )

    with pytest.raises(UnknownPageStateError, match="target series observation is invalid"):
        observer.assert_series_observations_safe()


def test_work_current_grant_requires_auth_started_after_permitted_reload() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    reload_started_at = now - timedelta(seconds=2)
    auth_started_at = now - timedelta(milliseconds=500)
    native_started_at = now - timedelta(milliseconds=250)
    observer.note_work_ticket_reload_started(reload_started_at)

    assert observer.require_current_grant() is None
    observer._observations.append(
        _ChampioncrossTicketObservation(
            "auth",
            auth_started_at,
            200,
            auth_positive=True,
            account_id=123,
        )
    )
    assert observer.require_current_grant() is None

    observer._observations.extend(
        [
            _ChampioncrossTicketObservation(
                "episode",
                native_started_at,
                200,
                episode=ChampioncrossNativeEpisodeAccess(
                    EPISODE_ID,
                    WORK_HASH,
                    True,
                    "waitAndFree",
                    False,
                    900,
                    "valid",
                    0,
                    "valid",
                    10,
                    "valid",
                ),
            ),
            _ChampioncrossTicketObservation(
                "series",
                native_started_at,
                200,
                series=ChampioncrossNativeSeriesAccess(
                    EPISODE_ID, True, "waitAndFree", 900, "valid", WORK_HASH
                ),
                series_query=ChampioncrossSeriesQuery(WORK_HASH, 10, 10),
                series_row_count=1,
                series_target_row_count=1,
                series_off_target_count=0,
                series_point_shape_valid=True,
            ),
        ]
    )

    assert observer.require_current_grant() is not None

    observer._observations.append(
        _ChampioncrossTicketObservation(
            "auth",
            now - timedelta(milliseconds=250),
            200,
            auth_positive=True,
            account_id=456,
        )
    )
    assert observer.require_current_grant() is None


@pytest.mark.asyncio
async def test_work_reload_reconciliation_requires_fresh_native_pair_too() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    checkout_started_at = now - timedelta(seconds=3)
    reload_started_at = now - timedelta(seconds=1)
    before_reload = now - timedelta(seconds=2)
    observer.note_work_ticket_reload_started(reload_started_at)
    observer._observations.extend(
        [
            _ChampioncrossTicketObservation("checkout", checkout_started_at, 200),
            _ChampioncrossTicketObservation(
                "auth",
                now - timedelta(milliseconds=500),
                200,
                auth_positive=True,
                account_id=123,
            ),
            _ChampioncrossTicketObservation(
                "episode",
                before_reload,
                200,
                episode=ChampioncrossNativeEpisodeAccess(
                    EPISODE_ID,
                    WORK_HASH,
                    True,
                    "waitAndFree",
                    False,
                    900,
                    "valid",
                    0,
                    "valid",
                    10,
                    "valid",
                ),
            ),
            _ChampioncrossTicketObservation(
                "series",
                before_reload,
                200,
                series=ChampioncrossNativeSeriesAccess(
                    EPISODE_ID, True, "waitAndFree", 900, "valid", WORK_HASH
                ),
                series_query=ChampioncrossSeriesQuery(WORK_HASH, 10, 10),
                series_row_count=1,
                series_target_row_count=1,
                series_off_target_count=0,
                series_point_shape_valid=True,
            ),
        ]
    )

    assert await observer.reconcile_consumption(
        None,
        checkout_started_at=checkout_started_at,
        account_id=123,
        timeout=0.02,
    ) is None


def _current_premium_entry(now: datetime) -> ChampioncrossPremiumEntry:
    confirmed = now - timedelta(seconds=10)
    pin = ChampioncrossSeriesQuery(WORK_HASH, 10, 10)
    observer = object.__new__(ChampioncrossPremiumObserver)
    observer._changed = asyncio.Event()
    observer._ticket_reload_started_at = None
    observer.page = None
    observer.episode_id = EPISODE_ID
    observer.work_id = WORK_HASH
    observer._requests = {}
    observer._observations = {
        "auth": [_Observation("auth", confirmed, 200, {"user": 123})],
        "episode": [
            _Observation(
                "episode",
                confirmed,
                200,
                {
                    "episode_id": EPISODE_ID,
                    "work_id": WORK_HASH,
                    "access": True,
                    "type": "purchased",
                    "disabled": False,
                    "remaining": 1000,
                    "remaining_state": "valid",
                    "series_episode_number": 10,
                    "series_episode_number_state": "valid",
                },
            )
        ],
        "series": [
            _Observation(
                "series",
                confirmed,
                200,
                {
                    "episode_id": EPISODE_ID,
                    "work_id": WORK_HASH,
                    "access": True,
                    "type": "purchased",
                    "remaining": 1000,
                    "remaining_state": "valid",
                },
                series_query=pin,
                series_row_count=1,
                series_target_row_count=1,
                series_off_target_count=0,
                series_point_shape_valid=True,
            )
        ],
    }
    observer._tasks = set()
    observer._completed = set()
    observer._changed = asyncio.Event()
    observer._ticket_reload_started_at = None
    observer._pinned_series_query = pin
    observer._pinned_episode_number = 10
    observer._initial_target_lookup_attempted = True
    observer._closed = False
    observer.overflow = False
    entry = object.__new__(ChampioncrossPremiumEntry)
    entry.episode_id = EPISODE_ID
    entry.work_id = WORK_HASH
    entry.observer = observer
    entry._confirmed_at = confirmed
    entry._account_id = 123
    entry._expiry = now + timedelta(days=2)
    entry._grant_type = "purchased"
    return entry


def _current_consumed_premium_entry(now: datetime) -> ChampioncrossPremiumEntry:
    entry = _current_premium_entry(now)
    checkout = now - timedelta(seconds=5)
    native_at = now - timedelta(seconds=2)
    entry._confirmed_at = checkout
    entry._expiry = now + timedelta(days=2)
    entry._receipt_stock_count = 9
    entry._receipt_coin_balance = 25
    entry.observer._observations["auth"].append(
        _Observation("auth", native_at, 200, {"user": 123})
    )
    entry.observer._observations["stock"] = [
        _Observation("stock", native_at, 200, {"count": 9, "coins": 25})
    ]
    old_episode = entry.observer._observations["episode"][0]
    entry.observer._observations["episode"].append(
        replace(old_episode, started_at=native_at)
    )
    old_series = entry.observer._observations["series"][0]
    entry.observer._observations["series"].append(
        replace(old_series, started_at=native_at)
    )
    return entry


def test_premium_consumed_receipt_requires_same_document_fresh_stock_and_native_proof() -> None:
    entry = _current_consumed_premium_entry(datetime.now(UTC))

    assert getattr(entry.observer, "_ticket_reload_started_at", None) is None
    assert entry.require_current_grant() is not None
    state, expiry = entry.current_grant_wait_state()
    assert state == "ready"
    assert expiry is not None


def test_premium_consumed_receipt_keeps_shorter_completed_episode_timer() -> None:
    now = datetime.now(UTC)
    entry = _current_consumed_premium_entry(now)
    checkout = entry._confirmed_at
    assert checkout is not None
    latest = entry.observer._observations["episode"][-1]
    earlier_started = checkout + timedelta(seconds=1)
    earlier_value = dict(latest.value or {})
    earlier_value["remaining"] = 10
    entry.observer._observations["episode"].append(
        replace(latest, started_at=earlier_started, value=earlier_value)
    )

    expiry = entry.require_current_grant()

    assert expiry is not None
    assert expiry <= earlier_started + timedelta(seconds=9)


@pytest.mark.parametrize("mutation", ["missing-auth", "wrong-auth", "stock", "coins"])
def test_premium_consumed_receipt_rejects_missing_or_changed_same_document_balance(
    mutation: str,
) -> None:
    entry = _current_consumed_premium_entry(datetime.now(UTC))
    if mutation == "missing-auth":
        entry.observer._observations["auth"] = entry.observer._observations["auth"][:1]
    elif mutation == "wrong-auth":
        auth = entry.observer._observations["auth"][-1]
        entry.observer._observations["auth"].append(
            replace(auth, started_at=auth.started_at + timedelta(milliseconds=1), value={"user": 456})
        )
    else:
        stock = entry.observer._observations["stock"][-1]
        value = dict(stock.value or {})
        value["count" if mutation == "stock" else "coins"] -= 1
        entry.observer._observations["stock"].append(
            replace(stock, started_at=stock.started_at + timedelta(milliseconds=1), value=value)
        )

    assert entry.require_current_grant() is None
    state, expiry = entry.current_grant_wait_state()
    assert state == "invalid"
    assert expiry is None


def test_premium_consumed_receipt_pending_auth_does_not_hide_later_contradiction() -> None:
    now = datetime.now(UTC)
    entry = _current_consumed_premium_entry(now)
    request = object()
    entry.observer._requests[request] = _RequestInfo("auth", now - timedelta(milliseconds=1), True)

    assert entry.current_grant_wait_state() == ("pending", None)
    assert entry.require_current_grant() is None

    auth = entry.observer._observations["auth"][-1]
    entry.observer._observations["auth"].append(
        replace(auth, started_at=now, value={"user": 456})
    )
    assert entry.current_grant_wait_state() == ("invalid", None)


@pytest.mark.parametrize("kind", ["auth", "stock", "episode"])
def test_premium_consumed_receipt_rejects_invalid_postcheckout_request_metadata(
    kind: str,
) -> None:
    now = datetime.now(UTC)
    entry = _current_consumed_premium_entry(now)
    checkout = entry._confirmed_at
    assert checkout is not None
    entry.observer._requests[object()] = _RequestInfo(
        kind, checkout + timedelta(milliseconds=1), False
    )

    assert entry.require_current_grant() is None
    assert entry.current_grant_wait_state() == ("invalid", None)


@pytest.mark.parametrize("kind", ["auth", "stock"])
def test_premium_postcheckout_contradiction_is_not_healed_by_a_newer_good_row(
    kind: str,
) -> None:
    now = datetime.now(UTC)
    entry = _current_consumed_premium_entry(now)
    checkout_started_at = entry._confirmed_at
    assert checkout_started_at is not None
    first = checkout_started_at + timedelta(milliseconds=1)
    later = checkout_started_at + timedelta(milliseconds=2)
    if kind == "auth":
        entry.observer._observations["auth"] = [
            _Observation("auth", first, 200, {"user": 456}),
            _Observation("auth", later, 200, {"user": 123}),
        ]
    else:
        entry.observer._observations["stock"] = [
            _Observation("stock", first, 200, {"count": 8, "coins": 25}),
            _Observation("stock", later, 200, {"count": 9, "coins": 25}),
        ]

    with pytest.raises(UnknownPageStateError):
        entry._assert_post_checkout_account_observations_safe(
            checkout_started_at,
            account_id=123,
            old_stock={"count": 10, "coins": 25},
        )


@pytest.mark.parametrize("kind", ["auth", "stock", "episode"])
def test_premium_postcheckout_older_pending_request_blocks_receipt_and_later_good_row(
    kind: str,
) -> None:
    now = datetime.now(UTC)
    entry = _current_consumed_premium_entry(now)
    checkout_started_at = entry._confirmed_at
    assert checkout_started_at is not None
    entry.observer._observations["checkout"] = [
        _Observation("checkout", checkout_started_at, 200, {"status": 200})
    ]
    pending_started = checkout_started_at + timedelta(milliseconds=1)
    request = object()
    entry.observer._requests[request] = _RequestInfo(kind, pending_started, True)

    assert entry._confirmed_proof(
        checkout_started_at,
        account_id=123,
        old_stock={"count": 10, "coins": 25},
        entry_native={"access": False},
        native_after=checkout_started_at + timedelta(milliseconds=2),
    ) is None

    entry.observer._completed.add(request)
    if kind == "auth":
        bad = _Observation("auth", pending_started, 200, {"user": 456})
    elif kind == "stock":
        bad = _Observation("stock", pending_started, 200, {"count": 8, "coins": 25})
    else:
        good = entry.observer._observations["episode"][-1]
        value = dict(good.value or {})
        value["access"] = False
        bad = replace(good, started_at=pending_started, value=value)
    entry.observer._observations.setdefault(kind, []).append(bad)

    with pytest.raises(UnknownPageStateError):
        entry._confirmed_proof(
            checkout_started_at,
            account_id=123,
            old_stock={"count": 10, "coins": 25},
            entry_native={"access": False},
            native_after=checkout_started_at + timedelta(milliseconds=2),
        )


def test_premium_postcheckout_expired_deadline_does_not_commit_receipt() -> None:
    async def run() -> None:
        entry = _current_consumed_premium_entry(datetime.now(UTC))
        checkout_started_at = entry._confirmed_at
        assert checkout_started_at is not None

        class Guard:
            def __init__(self) -> None:
                self.premium_ticket_dispatch_seen = asyncio.Event()
                self.premium_ticket_started_at = checkout_started_at

            @staticmethod
            def raise_if_failed() -> None:
                return None

            @staticmethod
            def disarm_premium_ticket_checkout() -> None:
                return None

        guard = Guard()
        guard.premium_ticket_dispatch_seen.set()
        await asyncio.sleep(0)
        committed: list[object] = []
        proof, cancellation = await entry._reconcile_after_confirmation_bounded(
            page=None,
            guard=guard,
            account_id=123,
            old_stock={"count": 10, "coins": 25},
            entry_native={"access": False},
            deadline=asyncio.get_running_loop().time() - 0.001,
            commit_receipt=committed.append,
        )

        assert proof is None
        assert cancellation is None
        assert committed == []

    asyncio.run(run())


def test_premium_postcheckout_expiry_keeps_shorter_completed_episode_timer() -> None:
    now = datetime.now(UTC)
    entry = _current_consumed_premium_entry(now)
    checkout_started_at = entry._confirmed_at
    assert checkout_started_at is not None
    entry.observer._observations["checkout"] = [
        _Observation("checkout", checkout_started_at, 200, {"status": 200})
    ]
    earlier = checkout_started_at + timedelta(milliseconds=1)
    earlier_episode = entry.observer._observations["episode"][-1]
    earlier_value = dict(earlier_episode.value or {})
    earlier_value["remaining"] = 90
    entry.observer._observations["episode"].append(
        replace(earlier_episode, started_at=earlier, value=earlier_value)
    )

    proof = entry._confirmed_proof(
        checkout_started_at,
        account_id=123,
        old_stock={"count": 10, "coins": 25},
        entry_native={"access": False},
        native_after=checkout_started_at + timedelta(seconds=1),
    )

    assert proof is not None
    assert proof[1] <= earlier + timedelta(seconds=89)


@pytest.mark.parametrize("kind", ["auth", "stock", "episode"])
def test_premium_postcheckout_invalid_request_metadata_is_terminal(kind: str) -> None:
    now = datetime.now(UTC)
    entry = _current_consumed_premium_entry(now)
    checkout_started_at = entry._confirmed_at
    assert checkout_started_at is not None
    entry.observer._requests[object()] = _RequestInfo(
        kind, checkout_started_at + timedelta(milliseconds=1), False
    )

    with pytest.raises(UnknownPageStateError):
        entry._assert_post_checkout_account_observations_safe(
            checkout_started_at,
            account_id=123,
            old_stock={"count": 10, "coins": 25},
        )


@pytest.mark.parametrize(
    "mutation",
    ["status", "body", "identity", "index", "access", "type", "timer"],
)
def test_premium_postcheckout_bad_episode_row_cannot_be_healed_by_newer_proof(
    mutation: str,
) -> None:
    now = datetime.now(UTC)
    entry = _current_consumed_premium_entry(now)
    checkout_started_at = entry._confirmed_at
    assert checkout_started_at is not None
    good = entry.observer._observations["episode"][-1]
    value = dict(good.value or {})
    status = good.status
    error = good.error
    if mutation == "status":
        status = 500
    elif mutation == "body":
        error = "native_response_unreadable"
    elif mutation == "identity":
        value["episode_id"] = "fffffffffffff"
    elif mutation == "index":
        value["series_episode_number"] = 11
    elif mutation == "access":
        value["access"] = False
    elif mutation == "type":
        value["type"] = "waitAndFree"
    else:
        value["remaining_state"] = "invalid"
        value["remaining"] = None
    entry.observer._observations["episode"].append(
        replace(
            good,
            started_at=checkout_started_at + timedelta(milliseconds=1),
            status=status,
            value=value,
            error=error,
        )
    )

    with pytest.raises(UnknownPageStateError):
        entry._assert_post_checkout_account_observations_safe(
            checkout_started_at,
            account_id=123,
            old_stock={"count": 10, "coins": 25},
        )


def test_work_current_grant_preserves_natural_pin_without_episode_number() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    natural_pin = ChampioncrossSeriesQuery(WORK_HASH, 1, 5)
    observer._pinned_series_query = natural_pin
    observer._pinned_episode_number = None
    observer._observations = [
        replace(
            row,
            episode=replace(
                row.episode,
                series_episode_number=None,
                series_episode_number_state="missing",
            ),
        )
        if row.kind == "episode" and row.episode is not None
        else replace(
            row,
            series_query=natural_pin,
            series_point_shape_valid=False,
        )
        if row.kind == "series"
        else row
        for row in observer._observations
    ]

    state, expiry = observer.current_grant_wait_state()

    assert state == "ready"
    assert expiry is not None


def test_premium_current_grant_preserves_natural_pin_without_episode_number() -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    natural_pin = ChampioncrossSeriesQuery(WORK_HASH, 1, 5)
    entry.observer._pinned_series_query = natural_pin
    entry.observer._pinned_episode_number = None
    episode = entry.observer._observations["episode"][0]
    assert episode.value is not None
    episode_value = {
        **episode.value,
        "series_episode_number": None,
        "series_episode_number_state": "missing",
    }
    entry.observer._observations["episode"][0] = replace(
        episode, value=episode_value
    )
    series = entry.observer._observations["series"][0]
    entry.observer._observations["series"][0] = replace(
        series,
        series_query=natural_pin,
        series_point_shape_valid=False,
    )

    state, expiry = entry.current_grant_wait_state()

    assert state == "ready"
    assert expiry is not None


async def test_premium_current_grant_wait_resolves_after_pending_pinned_series() -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    query = entry.observer._pinned_series_query
    assert query is not None
    request_key = object()
    entry.observer._requests[request_key] = _RequestInfo(
        "series", now, True, series_query=query
    )

    assert entry.current_grant_wait_state() == ("pending", None)

    prior = entry.observer._observations["series"][0]
    entry.observer._observations["series"].append(
        replace(prior, started_at=now + timedelta(milliseconds=1))
    )
    entry.observer._requests.pop(request_key)
    entry.observer._changed.set()
    deadline = asyncio.get_running_loop().time() + 0.2

    expiry = await entry.wait_for_current_grant_until(deadline=deadline)

    assert expiry is not None


@pytest.mark.parametrize("contradiction", ["auth", "episode", "series"])
def test_premium_current_grant_does_not_wait_past_completed_contradiction(
    contradiction: str,
) -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    query = entry.observer._pinned_series_query
    assert query is not None
    entry.observer._requests[object()] = _RequestInfo(
        "series", now, True, series_query=query
    )
    if contradiction == "auth":
        entry.observer._observations["auth"].append(
            _Observation("auth", now, 200, {"user": 456})
        )
    elif contradiction == "episode":
        episode = entry.observer._observations["episode"][0]
        assert episode.value is not None
        entry.observer._observations["episode"].append(
            replace(episode, started_at=now, value={**episode.value, "access": False})
        )
    else:
        series = entry.observer._observations["series"][0]
        assert series.value is not None
        entry.observer._observations["series"].append(
            replace(series, started_at=now, value={**series.value, "access": False})
        )

    assert entry.current_grant_wait_state() == ("invalid", None)


async def test_premium_current_grant_wait_uses_one_absolute_deadline() -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    query = entry.observer._pinned_series_query
    assert query is not None
    entry.observer._requests[object()] = _RequestInfo(
        "series", now, True, series_query=query
    )
    loop = asyncio.get_running_loop()

    assert await entry.wait_for_current_grant_until(deadline=loop.time() - 0.001) is None
    assert await entry.wait_for_current_grant_until(deadline=loop.time() + 0.01) is None


def test_work_current_grant_stops_on_pinned_episode_number_drift() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    prior = observer._observations[1]
    assert prior.episode is not None
    observer._observations.append(
        _ChampioncrossTicketObservation(
            "episode",
            now - timedelta(seconds=1),
            200,
            episode=ChampioncrossNativeEpisodeAccess(
                EPISODE_ID, WORK_HASH, True, "waitAndFree", False, 900, "valid",
                0, "valid", 11, "valid",
            ),
        )
    )

    assert observer.require_current_grant() is None
    with pytest.raises(UnknownPageStateError, match="episode number conflicts"):
        observer.prestate()


def test_premium_current_grant_stops_on_pinned_episode_number_drift() -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    entry.observer._observations["episode"].append(
        _Observation(
            "episode",
            now - timedelta(seconds=1),
            200,
            {
                **entry.observer._observations["episode"][0].value,
                "series_episode_number": 11,
            },
        )
    )

    assert entry.require_current_grant() is None
    with pytest.raises(UnknownPageStateError, match="episode number conflicts"):
        entry.observer.target_state()


@pytest.mark.parametrize(
    ("access", "access_type", "remaining", "expected_safe"),
    [
        (False, "waitAndFree", 900, False),
        (True, "purchased", 900, False),
        (True, "waitAndFree", 0, False),
        (True, "waitAndFree", 5, True),
    ],
)
def test_work_current_grant_rechecks_other_covering_series_state_and_shorter_timer(
    access: bool, access_type: str, remaining: int, expected_safe: bool
) -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    observer._observations.append(
        _ChampioncrossTicketObservation(
            "series",
            now - timedelta(seconds=1),
            200,
            series=ChampioncrossNativeSeriesAccess(
                EPISODE_ID, access, access_type, remaining, "valid", WORK_HASH
            ),
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 30),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        )
    )

    expiry = observer.require_current_grant()
    assert (expiry is not None) is expected_safe
    if expected_safe:
        assert expiry is not None and expiry <= now + timedelta(seconds=5)


@pytest.mark.parametrize(
    ("access", "access_type", "remaining", "expected_safe"),
    [
        (False, "purchased", 900, False),
        (True, "waitAndFree", 900, False),
        (True, "purchased", 0, False),
        (True, "purchased", 5, True),
    ],
)
def test_premium_current_grant_rechecks_other_covering_series_state_and_shorter_timer(
    access: bool, access_type: str, remaining: int, expected_safe: bool
) -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    entry.observer._observations["series"].append(
        _Observation(
            "series",
            now - timedelta(seconds=1),
            200,
            {
                "episode_id": EPISODE_ID,
                "work_id": WORK_HASH,
                "access": access,
                "type": access_type,
                "remaining": remaining,
                "remaining_state": "valid",
            },
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 30),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        )
    )

    expiry = entry.require_current_grant()
    assert (expiry is not None) is expected_safe
    if expected_safe:
        assert expiry is not None and expiry <= now + timedelta(seconds=5)


def test_work_prestate_rejects_newer_covering_access_contradiction() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    episode_observation = observer._observations[1]
    pinned_observation = observer._observations[2]
    assert episode_observation.episode is not None
    assert pinned_observation.series is not None
    observer._observations[1] = replace(
        episode_observation,
        episode=replace(
            episode_observation.episode,
            has_access=False,
            remaining_seconds=0,
        ),
    )
    observer._observations[2] = replace(
        pinned_observation,
        series=replace(
            pinned_observation.series,
            has_access=False,
            remaining_seconds=0,
        ),
    )
    observer._observations.append(
        _ChampioncrossTicketObservation(
            "series",
            now - timedelta(seconds=1),
            200,
            series=ChampioncrossNativeSeriesAccess(
                EPISODE_ID, True, "waitAndFree", 900, "valid", WORK_HASH
            ),
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 30),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        )
    )

    with pytest.raises(UnknownPageStateError, match="observations conflict"):
        observer.prestate()


def test_work_existing_grant_does_not_return_expiry_after_covering_denial() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    observer._confirmed_expiry = None
    observer._observations.append(
        _ChampioncrossTicketObservation(
            "series",
            now - timedelta(seconds=1),
            200,
            series=ChampioncrossNativeSeriesAccess(
                EPISODE_ID, False, "waitAndFree", 0, "valid", WORK_HASH
            ),
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 30),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        )
    )

    assert observer.existing_native_grant_expiry() is None
    assert observer._confirmed_expiry is None


def test_work_existing_grant_expiry_is_capped_before_source_confirmation() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    observer._observations.append(
        _ChampioncrossTicketObservation(
            "series",
            now - timedelta(seconds=1),
            200,
            series=ChampioncrossNativeSeriesAccess(
                EPISODE_ID, True, "waitAndFree", 5, "valid", WORK_HASH
            ),
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 30),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        )
    )

    expiry = observer.existing_native_grant_expiry()
    assert expiry is not None and expiry <= now + timedelta(seconds=5)
    assert observer._confirmed_expiry == expiry


def test_work_missing_episode_number_does_not_neutralize_targetless_series_row() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    episode = observer._observations[1]
    assert episode.episode is not None
    observer._observations[1] = replace(
        episode,
        episode=replace(
            episode.episode,
            series_episode_number=None,
            series_episode_number_state="missing",
        ),
    )
    observer._pinned_episode_number = None
    observer._observations.append(
        _ChampioncrossTicketObservation(
            "series",
            now - timedelta(seconds=1),
            200,
            error="target_series_row_missing",
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 63, 67),
            series_row_count=0,
            series_target_row_count=0,
            series_off_target_count=0,
        )
    )

    with pytest.raises(UnknownPageStateError):
        observer.prestate()


def test_premium_missing_episode_number_does_not_neutralize_targetless_series_row() -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    episode = entry.observer._observations["episode"][0]
    assert episode.value is not None
    entry.observer._observations["episode"][0] = replace(
        episode,
        value={
            **episode.value,
            "series_episode_number": None,
            "series_episode_number_state": "missing",
        },
    )
    entry.observer._pinned_episode_number = None
    entry.observer._observations["series"].append(
        _Observation(
            "series",
            now - timedelta(seconds=1),
            200,
            None,
            error="target_series_row_missing",
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 63, 67),
            series_row_count=0,
            series_target_row_count=0,
            series_off_target_count=0,
        )
    )

    with pytest.raises(UnknownPageStateError):
        entry.observer.target_state()


def test_work_target_row_from_noncovering_query_conflicts_with_native_number() -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    observer._observations.append(
        _ChampioncrossTicketObservation(
            "series",
            now - timedelta(seconds=1),
            200,
            series=ChampioncrossNativeSeriesAccess(
                EPISODE_ID, True, "waitAndFree", 900, "valid", WORK_HASH
            ),
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 63, 67),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        )
    )

    with pytest.raises(UnknownPageStateError, match="conflicts with its native series number"):
        observer.prestate()


def test_premium_target_row_from_noncovering_query_conflicts_with_native_number() -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    entry.observer._observations["series"].append(
        _Observation(
            "series",
            now - timedelta(seconds=1),
            200,
            {
                "episode_id": EPISODE_ID,
                "work_id": WORK_HASH,
                "access": True,
                "type": "purchased",
                "remaining": 900,
                "remaining_state": "valid",
            },
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 63, 67),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        )
    )

    with pytest.raises(UnknownPageStateError, match="conflicts with its native series number"):
        entry.observer.target_state()


def test_premium_target_state_rejects_newer_covering_access_contradiction() -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    entry.observer._observations["series"].append(
        _Observation(
            "series",
            now - timedelta(seconds=1),
            200,
            {
                "episode_id": EPISODE_ID,
                "work_id": WORK_HASH,
                "access": False,
                "type": "purchased",
                "remaining": 0,
                "remaining_state": "valid",
            },
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 30),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        )
    )

    with pytest.raises(UnknownPageStateError, match="observations conflict"):
        entry.observer.target_state()


def test_premium_target_state_rejects_newer_grant_before_checkout() -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    episode = entry.observer._observations["episode"][0]
    pinned = entry.observer._observations["series"][0]
    assert episode.value is not None and pinned.value is not None
    entry.observer._observations["episode"][0] = replace(
        episode,
        value={
            **episode.value,
            "access": False,
            "type": "waitAndFree",
            "remaining": 0,
        },
    )
    entry.observer._observations["series"][0] = replace(
        pinned,
        value={
            **pinned.value,
            "access": False,
            "type": "waitAndFree",
            "remaining": 0,
        },
    )
    entry.observer._observations["series"].append(
        _Observation(
            "series",
            now - timedelta(seconds=1),
            200,
            {
                "episode_id": EPISODE_ID,
                "work_id": WORK_HASH,
                "access": True,
                "type": "purchased",
                "remaining": 900,
                "remaining_state": "valid",
            },
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 30),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        )
    )

    with pytest.raises(UnknownPageStateError, match="observations conflict"):
        entry.observer.target_state()


def test_premium_existing_grant_expiry_is_capped_by_newer_covering_timer() -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    entry.observer._observations["series"].append(
        _Observation(
            "series",
            now - timedelta(seconds=1),
            200,
            {
                "episode_id": EPISODE_ID,
                "work_id": WORK_HASH,
                "access": True,
                "type": "purchased",
                "remaining": 5,
                "remaining_state": "valid",
            },
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 30),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        )
    )

    expiry = entry.observer.cap_grant_expiry(
        entry._expiry,
        expected_access_type="purchased",
    )
    assert expiry is not None and expiry <= now + timedelta(seconds=5)


@pytest.mark.parametrize(
    ("access", "access_type"),
    [(False, "purchased"), (True, "waitAndFree")],
)
def test_premium_confirmation_rejects_other_fresh_covering_denial_or_type_change(
    access: bool, access_type: str
) -> None:
    now = datetime.now(UTC)
    entry = _current_premium_entry(now)
    checkout_at = now - timedelta(seconds=3)
    observer = entry.observer
    observer._observations["checkout"] = [
        _Observation("checkout", checkout_at, 200, {"status": 200})
    ]
    observer._observations["auth"].append(
        _Observation("auth", checkout_at + timedelta(seconds=1), 200, {"user": 123})
    )
    observer._observations["stock"] = [
        _Observation(
            "stock", checkout_at + timedelta(seconds=1), 200, {"count": 9, "coins": 25}
        )
    ]
    observer._observations["episode"].append(
        _Observation(
            "episode",
            checkout_at + timedelta(seconds=1),
            200,
            {
                "episode_id": EPISODE_ID,
                "work_id": WORK_HASH,
                "access": True,
                "type": "purchased",
                "remaining": 1000,
                "remaining_state": "valid",
                "series_episode_number": 10,
                "series_episode_number_state": "valid",
            },
        )
    )
    observer._observations["series"].append(
        _Observation(
            "series",
            checkout_at + timedelta(seconds=1),
            200,
            {
                "episode_id": EPISODE_ID,
                "work_id": WORK_HASH,
                "access": True,
                "type": "purchased",
                "remaining": 1000,
                "remaining_state": "valid",
            },
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 10, 10),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
            series_point_shape_valid=True,
        )
    )
    observer._observations["series"].append(
        _Observation(
            "series",
            checkout_at + timedelta(seconds=2),
            200,
            {
                "episode_id": EPISODE_ID,
                "work_id": WORK_HASH,
                "access": access,
                "type": access_type,
                "remaining": 900,
                "remaining_state": "valid",
            },
            series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 30),
            series_row_count=1,
            series_target_row_count=1,
            series_off_target_count=0,
        )
    )

    with pytest.raises(UnknownPageStateError):
        entry._confirmed_proof(
            checkout_at,
            account_id=123,
            old_stock={"count": 10, "coins": 25},
            entry_native={"access": False},
        )


@pytest.mark.parametrize(
    ("access", "access_type"),
    [(False, "waitAndFree"), (True, "purchased")],
)
@pytest.mark.asyncio
async def test_work_reconciliation_rejects_other_fresh_covering_denial_or_type_change(
    access: bool, access_type: str
) -> None:
    now = datetime.now(UTC)
    observer = _current_work_ticket_observer(now)
    checkout_at = now - timedelta(seconds=3)
    observer._observations.extend(
        [
            _ChampioncrossTicketObservation(
                "checkout", checkout_at, 200
            ),
            _ChampioncrossTicketObservation(
                "auth", checkout_at + timedelta(seconds=1), 200,
                auth_positive=True, account_id=123,
            ),
            _ChampioncrossTicketObservation(
                "episode",
                checkout_at + timedelta(seconds=1),
                200,
                episode=ChampioncrossNativeEpisodeAccess(
                    EPISODE_ID, WORK_HASH, True, "waitAndFree", False, 900, "valid",
                    0, "valid", 10, "valid",
                ),
            ),
            _ChampioncrossTicketObservation(
                "series",
                checkout_at + timedelta(seconds=1),
                200,
                series=ChampioncrossNativeSeriesAccess(
                    EPISODE_ID, True, "waitAndFree", 900, "valid", WORK_HASH
                ),
                series_query=ChampioncrossSeriesQuery(WORK_HASH, 10, 10),
                series_row_count=1,
                series_target_row_count=1,
                series_off_target_count=0,
                series_point_shape_valid=True,
            ),
            _ChampioncrossTicketObservation(
                "series",
                checkout_at + timedelta(seconds=2),
                200,
                series=ChampioncrossNativeSeriesAccess(
                    EPISODE_ID, access, access_type, 800, "valid", WORK_HASH
                ),
                series_query=ChampioncrossSeriesQuery(WORK_HASH, 1, 30),
                series_row_count=1,
                series_target_row_count=1,
                series_off_target_count=0,
            ),
        ]
    )

    with pytest.raises(UnknownPageStateError):
        await observer.reconcile_consumption(
            None, checkout_started_at=checkout_at, account_id=123, timeout=0.1
        )
