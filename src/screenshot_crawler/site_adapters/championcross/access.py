"""Non-consuming free and existing rental access proof for Championcross readers."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page, Request, Response

from screenshot_crawler.core.access_guard import AccessProfile
from screenshot_crawler.core.errors import (
    AccessResourceUnavailableError,
    AccessStopError,
    UnknownPageStateError,
)
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.site_adapters.championcross.discovery import (
    ALLOWED_HOST,
    FREE_BADGE_LABELS,
    MEMBER_FREE_MARKER,
    ChampioncrossDiscoveryAdapter,
    canonical_championcross_episode_url,
    canonical_championcross_work_url,
    parse_championcross_episode_url,
)
from screenshot_crawler.site_adapters.championcross.rental import (
    RENTAL_COUNTDOWN_JS,
    parse_rental_countdown,
    rental_grant_until,
)

ACCESS_WAIT_MS = 12_000
ACCESS_POLL_MS = 200
LISTING_LOOKUP_TIMEOUT_MS = 360_000
TICKET_OBSERVATION_TIMEOUT_SECONDS = 6.0
TICKET_RECONCILIATION_TIMEOUT_SECONDS = 6.0
MAX_TICKET_JSON_BYTES = 256 * 1024
MAX_TICKET_JSON_NODES = 8_000
MAX_TICKET_TIMER_SECONDS = 15 * 24 * 60 * 60
MAX_WORK_GRANT_SECONDS = 72 * 60 * 60
MAX_TICKET_RECOVERY_SECONDS = 23 * 60 * 60
MAX_TICKET_EVENTS = 64
MAX_SERIES_EPISODE_NUMBER = 1_000_000


async def wait_for_exact_document_navigation(
    page: Page,
    *,
    expected_url: str,
    timeout_seconds: float,
    armed_event: asyncio.Event,
) -> Response:
    """Observe one exact main-document navigation through DOMContentLoaded.

    The caller starts this coroutine before the site action which may reload the
    same URL. The returned Response is only a navigation barrier; ticket guards
    must still bind its Request to their accepted one-shot permit.
    """

    timeout_ms = max(1, int(timeout_seconds * 1000))
    try:
        async with page.expect_navigation(
            url=expected_url,
            wait_until="domcontentloaded",
            timeout=timeout_ms,
        ) as navigation:
            armed_event.set()
            response = await navigation.value
    except (PlaywrightError, TimeoutError) as exc:
        raise UnknownPageStateError(
            "Championcross exact target document reload was not ready"
        ) from exc
    if response is None:
        raise UnknownPageStateError(
            "Championcross exact target document navigation had no HTTP response"
        )
    try:
        request = response.request
        valid_request = (
            response.url == expected_url
            and request.url == expected_url
            and request.method.upper() == "GET"
            and request.resource_type == "document"
            and request.is_navigation_request()
            and request.frame == page.main_frame
        )
        status = int(response.status)
    except (PlaywrightError, TypeError, ValueError) as exc:
        raise UnknownPageStateError(
            "Championcross exact target document response identity is unavailable"
        ) from exc
    if not valid_request or status != 200:
        raise UnknownPageStateError(
            "Championcross exact target document reload was not confirmed"
        )
    return response


async def wait_for_navigation_armed(
    armed_event: asyncio.Event,
    navigation_task: asyncio.Task[Response],
    *,
    deadline: float,
) -> None:
    """Boundedly wait until the exact-navigation waiter is installed."""
    loop = asyncio.get_running_loop()
    armed_waiter = asyncio.create_task(armed_event.wait())
    try:
        if loop.time() >= deadline:
            raise UnknownPageStateError(
                "Championcross exact target navigation waiter missed its deadline"
            )
        if navigation_task.done():
            # Propagate a registration/navigation failure before considering the
            # event. A successful early completion is also unsafe: the action
            # has not yet been allowed to trigger this navigation.
            await navigation_task
            raise UnknownPageStateError(
                "Championcross exact target navigation completed before the action"
            )
        if armed_event.is_set():
            if loop.time() >= deadline:
                raise UnknownPageStateError(
                    "Championcross exact target navigation waiter missed its deadline"
                )
            if navigation_task.done():
                await navigation_task
                raise UnknownPageStateError(
                    "Championcross exact target navigation completed before the action"
                )
            return
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise UnknownPageStateError(
                "Championcross exact target navigation waiter missed its deadline"
            )
        done, _ = await asyncio.wait(
            {armed_waiter, navigation_task},
            timeout=remaining,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if loop.time() >= deadline:
            raise UnknownPageStateError(
                "Championcross exact target navigation waiter missed its deadline"
            )
        if navigation_task.done():
            # A completed task can mean registration failed after it set the
            # event. Always observe its result before permitting the click.
            await navigation_task
            raise UnknownPageStateError(
                "Championcross exact target navigation completed before the action"
            )
        if armed_event.is_set():
            return
        if navigation_task in done:
            await navigation_task
        raise UnknownPageStateError(
            "Championcross exact target navigation waiter could not be armed"
        )
    finally:
        if not armed_waiter.done():
            armed_waiter.cancel()
        try:
            await armed_waiter
        except asyncio.CancelledError:
            pass


@dataclass(frozen=True, slots=True)
class ChampioncrossNativeEpisodeAccess:
    episode_id: str
    work_id: str
    has_access: bool
    access_type: str
    is_disable_bonus: bool
    remaining_seconds: int | None
    remaining_state: Literal["missing", "null", "valid", "malformed"]
    recovery_seconds: int | None
    recovery_state: Literal["missing", "valid", "invalid"]
    series_episode_number: int | None = None
    series_episode_number_state: Literal["missing", "valid", "invalid"] = "missing"


@dataclass(frozen=True, slots=True)
class ChampioncrossNativeSeriesAccess:
    episode_id: str
    has_access: bool
    access_type: str
    remaining_seconds: int | None
    remaining_state: Literal["missing", "null", "valid", "malformed"]
    series_hash: str


@dataclass(frozen=True, slots=True)
class ChampioncrossSeriesQuery:
    work_id: str
    episode_from: int
    episode_to: int

    @property
    def point_lookup(self) -> bool:
        return self.episode_from == self.episode_to

    def covers(self, episode_number: int) -> bool:
        return self.episode_from <= episode_number <= self.episode_to

    def as_query(self) -> str:
        return urlencode(
            (
                ("seriesHash", self.work_id),
                ("episodeFrom", str(self.episode_from)),
                ("episodeTo", str(self.episode_to)),
            )
        )


@dataclass(frozen=True, slots=True)
class _ChampioncrossTicketObservation:
    kind: Literal["auth", "episode", "series", "checkout"]
    started_at: datetime
    status: int | None
    auth_positive: bool | None = None
    account_id: int | None = None
    episode: ChampioncrossNativeEpisodeAccess | None = None
    series: ChampioncrossNativeSeriesAccess | None = None
    error: str | None = None
    series_query: ChampioncrossSeriesQuery | None = None
    series_row_count: int | None = None
    series_target_row_count: int | None = None
    series_off_target_count: int | None = None
    series_point_shape_valid: bool | None = None


@dataclass(frozen=True, slots=True)
class _ChampioncrossRequest:
    kind: Literal["auth", "episode", "series", "checkout"]
    started_at: datetime
    series_hash: str | None = None
    series_query: ChampioncrossSeriesQuery | None = None


def _championcross_request_key(request: Request) -> int:
    return id(getattr(request, "_impl_obj", request))


def _positive_remaining(value: object) -> tuple[int | None, Literal["missing", "null", "valid", "malformed"]]:
    if value is _MISSING:
        return None, "missing"
    if value is None:
        return None, "null"
    if type(value) is int and 0 <= value <= MAX_TICKET_TIMER_SECONDS:
        return value, "valid"
    return None, "malformed"


_MISSING = object()


def parse_championcross_series_query(
    query: str, *, expected_work_id: str
) -> ChampioncrossSeriesQuery | None:
    try:
        pairs = parse_qsl(query, keep_blank_values=True, max_num_fields=8)
    except ValueError:
        return None
    keys = [key for key, _ in pairs]
    if len(keys) != 3 or set(keys) != {"seriesHash", "episodeFrom", "episodeTo"}:
        return None
    values = {key: value for key, value in pairs}
    first, last = values["episodeFrom"], values["episodeTo"]
    if (
        values["seriesHash"] != expected_work_id
        or not first.isascii()
        or not first.isdecimal()
        or not last.isascii()
        or not last.isdecimal()
        or len(first) > 7
        or len(last) > 7
    ):
        return None
    episode_from, episode_to = int(first), int(last)
    if (
        not 1 <= episode_from <= MAX_SERIES_EPISODE_NUMBER
        or not episode_from <= episode_to <= MAX_SERIES_EPISODE_NUMBER
    ):
        return None
    return ChampioncrossSeriesQuery(expected_work_id, episode_from, episode_to)


def ticket_work_hash_query(query: str, *, expected_work_id: str) -> bool:
    return parse_championcross_series_query(
        query, expected_work_id=expected_work_id
    ) is not None


def _ticket_json_auth(payload: object) -> int | None:
    if not isinstance(payload, dict):
        return None
    user = payload.get("user")
    if type(user) is int and user > 0:
        return user
    if isinstance(user, dict):
        user_id = user.get("id")
        return user_id if type(user_id) is int and user_id > 0 else None
    return None


def _ticket_json_episode(
    payload: object, *, episode_id: str, work_id: str
) -> ChampioncrossNativeEpisodeAccess | None:
    if not isinstance(payload, dict):
        return None
    episode = payload.get("episode")
    if not isinstance(episode, dict) or episode.get("id") != episode_id:
        return None
    series = episode.get("series")
    access = episode.get("access")
    if not isinstance(series, dict) or series.get("id") != work_id:
        return None
    if not isinstance(access, dict) or access.get("episodeId") != episode_id:
        return None
    has_access = access.get("hasAccess")
    access_type = access.get("accessType")
    disabled = access.get("isDisableBonus")
    if (
        type(has_access) is not bool
        or not isinstance(access_type, str)
        or not access_type
        or len(access_type) > 64
        or type(disabled) is not bool
    ):
        return None
    remaining, remaining_state = _positive_remaining(
        access.get("timeRemainingInSeconds", _MISSING)
    )
    if "waitAndFreeRecoveryTime" not in series:
        recovery, recovery_state = None, "missing"
    else:
        raw_recovery = series.get("waitAndFreeRecoveryTime")
        if type(raw_recovery) is int and 0 <= raw_recovery <= MAX_TICKET_RECOVERY_SECONDS:
            recovery, recovery_state = raw_recovery, "valid"
        else:
            recovery, recovery_state = None, "invalid"
    if "seriesEpisodeNumber" not in episode:
        series_episode_number, series_episode_number_state = None, "missing"
    else:
        raw_number = episode.get("seriesEpisodeNumber")
        if type(raw_number) is int and 1 <= raw_number <= MAX_SERIES_EPISODE_NUMBER:
            series_episode_number, series_episode_number_state = raw_number, "valid"
        else:
            series_episode_number, series_episode_number_state = None, "invalid"
    return ChampioncrossNativeEpisodeAccess(
        episode_id=episode_id,
        work_id=work_id,
        has_access=has_access,
        access_type=access_type,
        is_disable_bonus=disabled,
        remaining_seconds=remaining,
        remaining_state=remaining_state,
        recovery_seconds=recovery,
        recovery_state=recovery_state,
        series_episode_number=series_episode_number,
        series_episode_number_state=series_episode_number_state,
    )


def _ticket_json_series(
    payload: object, *, episode_id: str, work_id: str
) -> ChampioncrossNativeSeriesAccess | None:
    if not isinstance(payload, dict):
        return None
    series_access = payload.get("seriesAccess")
    if isinstance(series_access, dict):
        for identity_field in ("seriesHash", "seriesId"):
            if identity_field in series_access:
                identity = series_access[identity_field]
                if not isinstance(identity, str) or identity != work_id:
                    return None
    stack: list[tuple[object, int]] = [(payload, 0)]
    found: list[dict[str, object]] = []
    visited = 0
    while stack:
        value, depth = stack.pop()
        visited += 1
        if visited > MAX_TICKET_JSON_NODES or depth > 48:
            return None
        if isinstance(value, dict):
            if value.get("episodeId") == episode_id:
                found.append(value)
                if len(found) > 1:
                    return None
            stack.extend((child, depth + 1) for child in value.values())
        elif isinstance(value, list):
            stack.extend((child, depth + 1) for child in value)
    if len(found) != 1:
        return None
    row = found[0]
    has_access = row.get("hasAccess")
    access_type = row.get("accessType")
    if (
        row.get("episodeId") != episode_id
        or type(has_access) is not bool
        or not isinstance(access_type, str)
        or not access_type
        or len(access_type) > 64
    ):
        return None
    remaining, remaining_state = _positive_remaining(
        row.get("timeRemainingInSeconds", _MISSING)
    )
    return ChampioncrossNativeSeriesAccess(
        episode_id=episode_id,
        has_access=has_access,
        access_type=access_type,
        remaining_seconds=remaining,
        remaining_state=remaining_state,
        series_hash=work_id,
    )


def _ticket_json_series_response(
    payload: object,
    *,
    episode_id: str,
    work_id: str,
    query: ChampioncrossSeriesQuery | None,
) -> tuple[
    ChampioncrossNativeSeriesAccess | None,
    str | None,
    int | None,
    int | None,
    int | None,
    bool | None,
]:
    row_count: int | None = None
    target_count: int | None = None
    off_target_count: int | None = None
    point_shape_valid: bool | None = None
    series_access = payload.get("seriesAccess") if isinstance(payload, dict) else None
    rows = (
        series_access.get("episodeAccesses")
        if isinstance(series_access, dict)
        else None
    )
    if isinstance(series_access, dict):
        for identity_field in ("seriesHash", "seriesId"):
            if identity_field in series_access:
                identity = series_access[identity_field]
                if not isinstance(identity, str) or identity != work_id:
                    return None, "response_work_identity_conflict", row_count, target_count, off_target_count, False
    if isinstance(rows, list):
        row_count = len(rows)
        target_count = sum(
            1
            for row in rows
            if isinstance(row, dict) and row.get("episodeId") == episode_id
        )
        malformed_count = sum(
            1
            for row in rows
            if not isinstance(row, dict) or not isinstance(row.get("episodeId"), str)
        )
        off_target_count = row_count - target_count
    else:
        target_count = 0
        malformed_count = 0
    if query is not None and query.point_lookup:
        point_shape_valid = (
            isinstance(rows, list)
            and row_count == 1
            and target_count == 1
            and off_target_count == 0
            and malformed_count == 0
        )
        if not point_shape_valid:
            return None, "point_series_row_shape_invalid", row_count, target_count, off_target_count, False
    series = _ticket_json_series(payload, episode_id=episode_id, work_id=work_id)
    if series is None:
        error = (
            "target_series_row_missing"
            if isinstance(rows, list) and malformed_count == 0 and target_count == 0
            else "target_series_row_invalid"
        )
        return None, error, row_count, target_count, off_target_count, point_shape_valid
    return series, None, row_count, target_count, off_target_count, point_shape_valid


class ChampioncrossWorkTicketObserver:
    """Retain bounded, body-free summaries of target-bound native responses."""

    def __init__(self, page: Page, *, episode_id: str, work_id: str) -> None:
        self.page = page
        self.episode_id = episode_id
        self.work_id = work_id
        self._requests: dict[int, _ChampioncrossRequest] = {}
        self._checkout_dispatch_times: dict[int, datetime] = {}
        self._observations: list[_ChampioncrossTicketObservation] = []
        self._tasks: set[asyncio.Task[None]] = set()
        self._changed = asyncio.Event()
        self._closed = False
        self.overflow = False
        self._confirmed_account_id: int | None = None
        self._confirmed_auth_started_at: datetime | None = None
        self._confirmed_episode_started_at: datetime | None = None
        self._confirmed_series_started_at: datetime | None = None
        self._confirmed_expiry: datetime | None = None
        self._confirmed_access_type: str | None = None
        self._pinned_series_query: ChampioncrossSeriesQuery | None = None
        self._pinned_episode_number: int | None = None
        self._initial_target_lookup_attempted = False
        self._work_post_action_series_reads = 0
        self._work_ticket_reload_started_at: datetime | None = None
        page.on("request", self._on_request)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_request_failed)

    def note_work_ticket_reload_started(self, started_at: datetime) -> None:
        self._work_ticket_reload_started_at = started_at
        self._changed.set()

    def _on_request(self, request: Request) -> None:
        try:
            parsed = urlsplit(request.url)
            if (
                parsed.scheme != "https"
                or parsed.netloc.lower() != ALLOWED_HOST
                or parsed.username is not None
                or parsed.password is not None
                or parsed.fragment
                or request.method.upper() not in {"GET", "POST"}
                or request.is_navigation_request()
                or request.frame != self.page.main_frame
                or request.resource_type not in {"fetch", "xhr"}
            ):
                return
            method = request.method.upper()
            series_query: ChampioncrossSeriesQuery | None = None
            if method == "GET" and parsed.path == "/api/auth/session" and not parsed.query:
                kind: Literal["auth", "episode", "series", "checkout"] = "auth"
                series_hash = None
            elif (
                method == "GET"
                and parsed.path == f"/api/episodes/{self.episode_id}"
                and not parsed.query
            ):
                kind = "episode"
                series_hash = None
            elif method == "GET" and parsed.path == "/api/series/access":
                kind = "series"
                series_query = parse_championcross_series_query(
                    parsed.query, expected_work_id=self.work_id
                )
                series_hash = self.work_id if series_query is not None else None
            elif method == "POST" and parsed.path == "/api/checkout/rental":
                kind = "checkout"
                series_hash = None
            else:
                return
            request_key = _championcross_request_key(request)
            if len(self._requests) >= MAX_TICKET_EVENTS:
                self.overflow = True
                self._changed.set()
                return
            self._requests[request_key] = _ChampioncrossRequest(
                kind=kind,
                started_at=self._checkout_dispatch_times.pop(request_key, datetime.now(UTC)),
                series_hash=series_hash,
                series_query=series_query,
            )
        except (PlaywrightError, ValueError):
            return

    def _on_response(self, response: Response) -> None:
        request = response.request
        metadata = self._requests.get(_championcross_request_key(request))
        if metadata is None:
            return
        if len(self._tasks) >= MAX_TICKET_EVENTS:
            self.overflow = True
            self._changed.set()
            return
        task = asyncio.create_task(self._consume_response(response, metadata))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _on_request_failed(self, request: Request) -> None:
        metadata = self._requests.pop(_championcross_request_key(request), None)
        if metadata is None:
            return
        self._append(
            _ChampioncrossTicketObservation(
                kind=metadata.kind,
                started_at=metadata.started_at,
                status=None,
                error="request_failed",
                series_query=metadata.series_query,
            )
        )

    async def _consume_response(
        self, response: Response, metadata: _ChampioncrossRequest
    ) -> None:
        request_key = _championcross_request_key(response.request)
        try:
            await self._consume_response_body(response, metadata)
        finally:
            self._requests.pop(request_key, None)
            self._changed.set()

    async def _consume_response_body(
        self, response: Response, metadata: _ChampioncrossRequest
    ) -> None:
        if metadata.kind == "checkout":
            self._append(
                _ChampioncrossTicketObservation(
                    kind="checkout",
                    started_at=metadata.started_at,
                    status=response.status,
                    series_query=metadata.series_query,
                )
            )
            return
        if response.status != 200:
            self._append(
                _ChampioncrossTicketObservation(
                    kind=metadata.kind,
                    started_at=metadata.started_at,
                    status=response.status,
                    error="http_status",
                    series_query=metadata.series_query,
                )
            )
            return
        try:
            raw = await asyncio.wait_for(response.body(), timeout=2.0)
            if len(raw) > MAX_TICKET_JSON_BYTES:
                raise ValueError("response_too_large")
            payload = json.loads(raw)
        except (PlaywrightError, TimeoutError, ValueError, TypeError, UnicodeDecodeError):
            self._append(
                _ChampioncrossTicketObservation(
                    kind=metadata.kind,
                    started_at=metadata.started_at,
                    status=response.status,
                    error="invalid_json",
                    series_query=metadata.series_query,
                )
            )
            return
        if metadata.kind == "auth":
            account_id = _ticket_json_auth(payload)
            self._append(
                _ChampioncrossTicketObservation(
                    kind="auth",
                    started_at=metadata.started_at,
                    status=response.status,
                    auth_positive=account_id is not None,
                    account_id=account_id,
                )
            )
        elif metadata.kind == "episode":
            episode = _ticket_json_episode(
                payload, episode_id=self.episode_id, work_id=self.work_id
            )
            self._append(
                _ChampioncrossTicketObservation(
                    kind="episode",
                    started_at=metadata.started_at,
                    status=response.status,
                    episode=episode,
                    error=None if episode is not None else "identity_or_access_mismatch",
                )
            )
        elif metadata.kind == "series":
            series, series_error, row_count, target_row_count, off_target_count, point_shape_valid = (
                _ticket_json_series_response(
                    payload,
                    episode_id=self.episode_id,
                    work_id=self.work_id,
                    query=metadata.series_query,
                )
                if metadata.series_hash == self.work_id
                else (None, "series_query_identity_invalid", None, None, None, False)
            )
            if (
                series is not None
                and metadata.series_query is not None
                and self._pinned_series_query is None
            ):
                self._pinned_series_query = metadata.series_query
                episode_observation = self._latest_observation("episode")
                episode = (
                    episode_observation.episode
                    if episode_observation is not None
                    else None
                )
                if episode is not None and episode.series_episode_number_state == "valid":
                    self._pinned_episode_number = episode.series_episode_number
            self._append(
                _ChampioncrossTicketObservation(
                    kind="series",
                    started_at=metadata.started_at,
                    status=response.status,
                    series=series,
                    error=series_error,
                    series_query=metadata.series_query,
                    series_row_count=row_count,
                    series_target_row_count=target_row_count,
                    series_off_target_count=off_target_count,
                    series_point_shape_valid=point_shape_valid,
                )
            )

    def _append(self, observation: _ChampioncrossTicketObservation) -> None:
        if self._closed:
            return
        if len(self._observations) >= MAX_TICKET_EVENTS:
            self.overflow = True
            self._changed.set()
            return
        self._observations.append(observation)
        self._changed.set()

    def note_checkout_dispatch(self, request: Request, started_at: datetime) -> None:
        """Bind the route's one-shot dispatch clock to its exact Request."""
        key = _championcross_request_key(request)
        if key in self._requests:
            metadata = self._requests[key]
            if metadata.kind != "checkout":
                self.overflow = True
            else:
                self._requests[key] = _ChampioncrossRequest(
                    kind="checkout", started_at=started_at
                )
            return
        if len(self._checkout_dispatch_times) >= MAX_TICKET_EVENTS:
            self.overflow = True
            self._changed.set()
            return
        self._checkout_dispatch_times[key] = started_at

    def _latest_observation(
        self, kind: str, *, after: datetime | None = None
    ) -> _ChampioncrossTicketObservation | None:
        matching = [item for item in self._observations if item.kind == kind]
        if after is not None:
            matching = [item for item in matching if item.started_at > after]
        if not matching:
            return None
        latest_at = max(item.started_at for item in matching)
        latest = [item for item in matching if item.started_at == latest_at]
        if len(latest) != 1:
            return _ChampioncrossTicketObservation(
                kind=kind,
                started_at=latest_at,
                status=None,
                error="equal_time_conflict",
            )
        if any(
            request.kind == kind and request.started_at >= latest_at
            for request in self._requests.values()
        ):
            return None
        return latest[0]

    def latest(self, kind: str) -> _ChampioncrossTicketObservation | None:
        if kind != "series":
            return self._latest_observation(kind)
        if self.overflow:
            return None
        episode = self._latest_observation("episode")
        current = episode.episode if episode is not None else None
        if current is None and any(
            request.kind == "episode" for request in self._requests.values()
        ):
            return None
        number = (
            current.series_episode_number
            if current is not None and current.series_episode_number_state == "valid"
            else None
        )
        if (
            self._pinned_series_query is not None
            and (
                self._pinned_episode_number is not None
                and (
                    current is None
                    or current.series_episode_number_state != "valid"
                    or number != self._pinned_episode_number
                )
                or number is not None
                and self._pinned_episode_number is None
                and not self._pinned_series_query.covers(number)
            )
        ):
            latest_at = episode.started_at if episode is not None else datetime.now(UTC)
            return _ChampioncrossTicketObservation(
                kind="series",
                started_at=latest_at,
                status=episode.status if episode is not None else None,
                error="pinned_episode_number_changed",
                series_query=self._pinned_series_query,
            )
        matching: list[_ChampioncrossTicketObservation] = []
        for observation in self._observations:
            if observation.kind != "series" or observation.series_query is None:
                continue
            query = observation.series_query
            if query.work_id != self.work_id:
                continue
            neutral_partial = (
                observation.error == "target_series_row_missing"
                and not query.point_lookup
                and query != self._pinned_series_query
                and observation.series_target_row_count == 0
                and number is not None
                and not query.covers(number)
            )
            if neutral_partial:
                continue
            target_row = observation.series is not None and (
                observation.series.episode_id == self.episode_id
                and observation.series.series_hash == self.work_id
            )
            target_row_observed = (
                observation.series_target_row_count is not None
                and observation.series_target_row_count > 0
            )
            targets_pinned_query = (
                self._pinned_series_query is not None
                and query == self._pinned_series_query
            )
            covers_index = number is not None and query.covers(number)
            point_matches_index = query.point_lookup and number is not None and query.episode_from == number
            if (
                target_row
                or target_row_observed
                or targets_pinned_query
                or covers_index
                or point_matches_index
                or observation.error is not None
            ):
                matching.append(observation)
        if not matching:
            return None
        latest_at = max(item.started_at for item in matching)
        latest_rows = [item for item in matching if item.started_at == latest_at]
        if len(latest_rows) != 1:
            return _ChampioncrossTicketObservation(
                kind="series",
                started_at=latest_at,
                status=None,
                error="equal_time_conflict",
            )
        latest = latest_rows[0]
        pending_target_queries = [
            request
            for request in self._requests.values()
            if request.kind == "series"
            and request.series_query is not None
            and (
                request.series_query == self._pinned_series_query
                or number is None
                or number is not None and request.series_query.covers(number)
            )
        ]
        if any(request.started_at >= latest.started_at for request in pending_target_queries):
            return None
        if latest.status in {403, 429}:
            raise AccessStopError(
                reason="series_access_http_status",
                site="championcross",
                url=f"https://{ALLOWED_HOST}/api/series/access",
                status=latest.status,
            )
        return latest

    def latest_pinned_series(
        self, *, after: datetime | None = None
    ) -> _ChampioncrossTicketObservation | None:
        query = self._pinned_series_query
        if query is None or query.work_id != self.work_id:
            return None
        matching = [
            item
            for item in self._observations
            if item.kind == "series"
            and item.series_query == query
            and (after is None or item.started_at > after)
        ]
        if not matching:
            return None
        latest_at = max(item.started_at for item in matching)
        if any(
            request.kind == "series"
            and (after is None or request.started_at > after)
            for request in self._requests.values()
        ):
            return None
        latest = [item for item in matching if item.started_at == latest_at]
        if len(latest) != 1:
            raise UnknownPageStateError("Championcross pinned series observations conflict")
        observation = latest[0]
        if observation.status in {403, 429}:
            raise AccessStopError(
                reason="series_access_http_status",
                site="championcross",
                url=f"https://{ALLOWED_HOST}/api/series/access",
                status=observation.status,
            )
        if observation.error is not None or observation.series is None:
            raise UnknownPageStateError("Championcross pinned series response is invalid")
        return observation

    def assert_pinned_episode_identity(self) -> None:
        query = self._pinned_series_query
        if query is None:
            return
        observation = self._latest_observation("episode")
        episode = observation.episode if observation is not None else None
        if episode is None:
            return
        if self._pinned_episode_number is not None and (
            episode.series_episode_number_state != "valid"
            or episode.series_episode_number != self._pinned_episode_number
        ):
            raise UnknownPageStateError(
                "Championcross native episode number conflicts with pinned series query"
            )
        if (
            self._pinned_episode_number is None
            and episode.series_episode_number_state == "valid"
            and episode.series_episode_number is not None
            and not query.covers(episode.series_episode_number)
        ):
            raise UnknownPageStateError(
                "Championcross pinned series query excludes native episode"
            )

    def assert_series_observations_safe(
        self,
        *,
        after: datetime | None = None,
        require_access: bool = False,
        expected_access_type: str | None = None,
        maximum_remaining_seconds: int | None = None,
    ) -> None:
        self.assert_pinned_episode_identity()
        pinned = self.latest_pinned_series(after=after)
        pinned_state = pinned.series if pinned is not None else None
        episode = self._latest_observation("episode")
        current = episode.episode if episode is not None else None
        number = (
            current.series_episode_number
            if current is not None and current.series_episode_number_state == "valid"
            else None
        )
        episode_identity_pending = any(
            request.kind == "episode"
            and (after is None or request.started_at > after)
            for request in self._requests.values()
        )
        neutral_partial_number = number
        if (
            current is None
            and episode_identity_pending
            and self._pinned_episode_number is not None
        ):
            completed_episodes = [
                item for item in self._observations if item.kind == "episode"
            ]
            latest_completed_at = max(
                (item.started_at for item in completed_episodes), default=None
            )
            latest_completed = [
                item for item in completed_episodes
                if item.started_at == latest_completed_at
            ]
            if (
                len(latest_completed) == 1
                and latest_completed[0].status == 200
                and latest_completed[0].error is None
                and latest_completed[0].episode is not None
                and latest_completed[0].episode.episode_id == self.episode_id
                and latest_completed[0].episode.work_id == self.work_id
                and latest_completed[0].episode.series_episode_number_state == "valid"
                and latest_completed[0].episode.series_episode_number
                == self._pinned_episode_number
            ):
                # This trusted index is only for classifying a successful partial
                # row while a newer exact episode response is pending. It is never
                # current identity or positive grant proof.
                neutral_partial_number = self._pinned_episode_number
        for observation in self._observations:
            query = observation.series_query
            if (
                observation.kind != "series"
                or query is None
                or query.work_id != self.work_id
                or after is not None
                and observation.started_at <= after
            ):
                continue
            neutral_partial = (
                observation.status == 200
                and observation.error == "target_series_row_missing"
                and not query.point_lookup
                and query != self._pinned_series_query
                and observation.series_target_row_count == 0
                and neutral_partial_number is not None
                and not query.covers(neutral_partial_number)
            )
            if neutral_partial:
                continue
            if observation.status in {403, 429}:
                raise AccessStopError(
                    reason="series_access_http_status",
                    site="championcross",
                    url=f"https://{ALLOWED_HOST}/api/series/access",
                    status=observation.status,
                )
            if observation.error is not None or observation.series is None:
                raise UnknownPageStateError("Championcross target series observation is invalid")
            if (
                observation.series is not None
                and query != self._pinned_series_query
                and number is not None
                and not query.covers(number)
            ):
                raise UnknownPageStateError(
                    "Championcross target row conflicts with its native series number"
                )
            if (
                pinned is not None
                and observation is not pinned
                and observation.started_at >= pinned.started_at
                and (
                    query == self._pinned_series_query
                    or number is not None and query.covers(number)
                    or observation.series is not None
                )
                and pinned_state is not None
            ):
                candidate = observation.series
                if (
                    candidate.has_access != pinned_state.has_access
                    or candidate.access_type != pinned_state.access_type
                ):
                    raise UnknownPageStateError(
                        "Championcross covering series observations conflict with the pinned target"
                    )
                if candidate.remaining_state in {"null", "malformed"}:
                    raise UnknownPageStateError(
                        "Championcross covering series timer conflicts with the pinned target"
                    )
                if candidate.remaining_state == "valid":
                    seconds = candidate.remaining_seconds
                    if candidate.has_access is True:
                        grant_maximum = maximum_remaining_seconds
                        if grant_maximum is None:
                            grant_maximum = {
                                "waitAndFree": MAX_WORK_GRANT_SECONDS,
                                "purchased": MAX_TICKET_TIMER_SECONDS,
                            }.get(candidate.access_type)
                        if (
                            seconds is None
                            or seconds <= 1
                            or grant_maximum is None
                            or seconds > grant_maximum
                        ):
                            raise UnknownPageStateError(
                                "Championcross covering series grant timer is invalid"
                            )
                    if candidate.has_access is False and seconds != 0:
                        raise UnknownPageStateError(
                            "Championcross denied series row has a positive timer"
                        )
            if require_access and observation.series.has_access is not True:
                raise UnknownPageStateError("Championcross target series access was denied")
            if require_access and (
                expected_access_type is not None
                and observation.series.access_type != expected_access_type
                or observation.series.remaining_state in {"null", "malformed"}
                or observation.series.remaining_state == "valid"
                and (
                    observation.series.remaining_seconds is None
                    or observation.series.remaining_seconds <= 1
                    or maximum_remaining_seconds is not None
                    and observation.series.remaining_seconds > maximum_remaining_seconds
                )
            ):
                raise UnknownPageStateError(
                    "Championcross target series type or timer conflicts with its grant"
                )

    def prestate(self) -> tuple[bool, str | None]:
        if self.overflow:
            return False, "native_observer_overflow"
        self.assert_series_observations_safe()
        auth = self.latest("auth")
        episode = self.latest("episode")
        series = self.latest_pinned_series()
        if (
            auth is None or auth.auth_positive is not True or auth.account_id is None
            or episode is None or episode.episode is None
            or series is None or series.series is None
        ):
            return False, "native_state_missing_or_invalid"
        access = episode.episode
        row = series.series
        if access.access_type != "waitAndFree" or row.access_type != "waitAndFree":
            return False, "not_wait_and_free"
        if access.is_disable_bonus is not False or access.recovery_state == "invalid":
            return False, "recovery_or_bonus_state_invalid"
        if access.has_access != row.has_access:
            return False, "episode_series_access_conflict"
        if access.has_access is False:
            if access.recovery_state == "valid" and access.recovery_seconds not in {None, 0}:
                return False, "work_ticket_recovery_active"
            if access.remaining_state not in {"missing", "valid"}:
                return False, "ungranted_timer_invalid"
            if access.remaining_state == "valid" and access.remaining_seconds != 0:
                return False, "ungranted_timer_conflict"
            if row.remaining_state not in {"missing", "valid"}:
                return False, "series_timer_invalid"
            if row.remaining_state == "valid" and row.remaining_seconds != 0:
                return False, "series_timer_conflict"
        return True, None

    def prestate_account_id(self) -> int | None:
        auth = self.latest("auth")
        return auth.account_id if auth is not None and auth.auth_positive is True else None

    def existing_grant_expiry(self) -> datetime | None:
        ready, _ = self.prestate()
        if not ready:
            return None
        auth = self.latest("auth")
        episode = self.latest("episode")
        series = self.latest_pinned_series()
        if auth is None or episode is None or series is None:
            return None
        proof = self._positive_grant(episode, series)
        if proof is None:
            return None
        expiry = proof[1]
        number = self._pinned_episode_number
        for observation in self._observations:
            query = observation.series_query
            state = observation.series
            if (
                observation.kind != "series"
                or state is None
                or query is None
                or query.work_id != self.work_id
                or observation is series
                or observation.started_at < series.started_at
                or not (
                    query == self._pinned_series_query
                    or number is not None and query.covers(number)
                    or state is not None
                )
                or state.remaining_state != "valid"
                or state.remaining_seconds is None
            ):
                continue
            try:
                expiry = min(
                    expiry,
                    observation.started_at + timedelta(seconds=state.remaining_seconds - 1),
                )
            except OverflowError:
                return None
        if expiry <= datetime.now(UTC):
            return None
        self._confirmed_account_id = auth.account_id
        self._confirmed_auth_started_at = auth.started_at
        self._confirmed_episode_started_at = episode.started_at
        self._confirmed_series_started_at = series.started_at
        self._confirmed_expiry = expiry
        self._confirmed_access_type = "waitAndFree"
        return expiry

    async def wait_for_native_observations(
        self, *, timeout: float = TICKET_OBSERVATION_TIMEOUT_SECONDS
    ) -> bool:
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            if self.overflow:
                raise UnknownPageStateError("Championcross native observer exceeded its bound")
            if all(
                self._latest_observation(kind) is not None
                for kind in ("auth", "episode", "series")
            ):
                return True
            self._changed.clear()
            remaining = deadline - asyncio.get_running_loop().time()
            try:
                await asyncio.wait_for(self._changed.wait(), timeout=max(0.0, remaining))
            except TimeoutError:
                break
        return False

    async def ensure_target_series_access(
        self,
        page: Page,
        *,
        after: datetime | None = None,
        timeout: float = 2.5,
    ) -> _ChampioncrossTicketObservation:
        """Pin an exact target-bearing native query, issuing one point read if needed."""
        if self.overflow:
            raise UnknownPageStateError("Championcross native observer exceeded its bound")
        existing = self.latest("series")
        if (
            existing is not None
            and existing.series is not None
            and (after is None or existing.started_at > after)
        ):
            if self._pinned_series_query is None:
                self._pinned_series_query = existing.series_query
                episode_observation = self._latest_observation("episode")
                current = (
                    episode_observation.episode
                    if episode_observation is not None
                    else None
                )
                if current is not None and current.series_episode_number_state == "valid":
                    self._pinned_episode_number = current.series_episode_number
            pinned = self.latest_pinned_series(after=after)
            if pinned is not None:
                return pinned
        episode_observation = self._latest_observation("episode", after=after)
        auth_observation = self._latest_observation("auth", after=after)
        episode = episode_observation.episode if episode_observation is not None else None
        if (
            episode_observation is None
            or episode_observation.status != 200
            or episode is None
            or episode.episode_id != self.episode_id
            or episode.work_id != self.work_id
            or episode.series_episode_number_state != "valid"
            or episode.series_episode_number is None
            or auth_observation is None
            or auth_observation.status != 200
            or auth_observation.auth_positive is not True
            or auth_observation.account_id is None
        ):
            raise UnknownPageStateError(
                "Championcross target series lookup lacks fresh authenticated episode identity"
            )
        number = episode.series_episode_number
        pending_target_request = any(
            request.kind == "series"
            and request.series_query is not None
            and (
                request.series_query == self._pinned_series_query
                or request.series_query.covers(number)
            )
            for request in self._requests.values()
        )
        if pending_target_request:
            deadline = asyncio.get_running_loop().time() + min(timeout, 1.5)
            while asyncio.get_running_loop().time() < deadline:
                self._changed.clear()
                if not any(
                    request.kind == "series"
                    and request.series_query is not None
                    and (
                        request.series_query == self._pinned_series_query
                        or request.series_query.covers(number)
                    )
                    for request in self._requests.values()
                ):
                    break
                try:
                    await asyncio.wait_for(
                        self._changed.wait(),
                        timeout=max(0.0, deadline - asyncio.get_running_loop().time()),
                    )
                except TimeoutError:
                    break
            existing = self.latest("series")
            if existing is not None:
                if existing.series is None:
                    raise UnknownPageStateError(
                        "Championcross target-covering native query did not prove its row"
                    )
                pinned = self.latest_pinned_series(after=after)
                if pinned is not None:
                    return pinned
        covering_observation = next(
            (
                item
                for item in reversed(self._observations)
                if item.kind == "series"
                and item.series_query is not None
                and item.series_query.work_id == self.work_id
                and (
                    item.series_query == self._pinned_series_query
                    or item.series_query.point_lookup
                    and item.series_query.episode_from == number
                    or item.series_query.covers(number)
                    and item.error is not None
                    or item.series_target_row_count is not None
                    and item.series_target_row_count > 0
                    or item.error is not None
                    and item.error != "target_series_row_missing"
                    or item.status in {403, 429}
                )
            ),
            None,
        )
        if covering_observation is not None:
            raise UnknownPageStateError(
                "Championcross target-covering native response was incomplete or conflicting"
            )
        if self._initial_target_lookup_attempted:
            raise UnknownPageStateError(
                "Championcross target series lookup was already attempted without proof"
            )
        if self._pinned_series_query is None:
            self._pinned_series_query = ChampioncrossSeriesQuery(
                self.work_id, number, number
            )
            self._pinned_episode_number = number
        query = self._pinned_series_query
        if (
            query.work_id != self.work_id
            or self._pinned_episode_number is not None
            and episode.series_episode_number != self._pinned_episode_number
        ):
            raise UnknownPageStateError("Championcross target series query identity changed")
        self._initial_target_lookup_attempted = True
        return await self._fetch_target_series_query(page, query, timeout=timeout)

    async def refresh_pinned_target_series(
        self,
        page: Page,
        *,
        timeout: float = 1.5,
        after: datetime | None = None,
    ) -> _ChampioncrossTicketObservation:
        query = self._pinned_series_query
        if query is None or query.work_id != self.work_id:
            raise UnknownPageStateError("Championcross pinned target series query is unavailable")
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            self._changed.clear()
            if not any(
                request.kind == "series" and request.series_query == query
                for request in self._requests.values()
            ):
                break
            try:
                await asyncio.wait_for(
                    self._changed.wait(),
                    timeout=max(0.0, deadline - asyncio.get_running_loop().time()),
                )
            except TimeoutError as exc:
                raise UnknownPageStateError(
                    "Championcross pinned target series response remained pending"
                ) from exc
        existing = self.latest_pinned_series(after=after)
        if existing is not None:
            return existing
        remaining = max(0.0, deadline - asyncio.get_running_loop().time())
        if remaining <= 0:
            raise UnknownPageStateError("Championcross pinned target series refresh expired")
        return await self._fetch_target_series_query(page, query, timeout=remaining)

    async def _fetch_target_series_query(
        self,
        page: Page,
        query: ChampioncrossSeriesQuery,
        *,
        timeout: float,
    ) -> _ChampioncrossTicketObservation:
        url = f"https://{ALLOWED_HOST}/api/series/access?{query.as_query()}"
        if page is not self.page or page.url != f"https://{ALLOWED_HOST}/episodes/{self.episode_id}":
            raise UnknownPageStateError("Championcross native lookup Page changed")
        observation_offset = len(self._observations)
        if any(
            request.kind == "series" and request.series_query == query
            for request in self._requests.values()
        ):
            raise UnknownPageStateError("Championcross target series lookup is already pending")
        deadline = asyncio.get_running_loop().time() + timeout
        try:
            remaining = max(0.0, deadline - asyncio.get_running_loop().time())
            result = await asyncio.wait_for(
                page.evaluate(
                    """async url => {
                      const response = await fetch(url, {
                        method: 'GET', cache: 'no-store', redirect: 'error'
                      });
                      return {status: response.status};
                    }""",
                    url,
                ),
                timeout=remaining,
            )
        except (PlaywrightError, TimeoutError) as exc:
            raise UnknownPageStateError(
                "Championcross bounded target series lookup failed"
            ) from exc
        status = result.get("status") if isinstance(result, dict) else None
        if status in {403, 429}:
            raise AccessStopError(
                reason="series_access_http_status",
                site="championcross",
                url=f"https://{ALLOWED_HOST}/api/series/access",
                status=status,
            )
        if status != 200:
            raise UnknownPageStateError(
                "Championcross target series lookup returned an unconfirmed status"
            )
        while asyncio.get_running_loop().time() < deadline:
            if self.overflow:
                raise UnknownPageStateError("Championcross native observer exceeded its bound")
            matching = [
                item
                for item in self._observations[observation_offset:]
                if item.kind == "series"
                and item.series_query == query
            ]
            pending = any(
                item.kind == "series"
                and item.series_query == query
                for item in self._requests.values()
            )
            if matching and not pending:
                latest_at = max(item.started_at for item in matching)
                latest_rows = [item for item in matching if item.started_at == latest_at]
                if len(latest_rows) != 1:
                    raise UnknownPageStateError(
                        "Championcross target series lookup observations conflict"
                    )
                observation = latest_rows[0]
                if observation.status in {403, 429}:
                    raise AccessStopError(
                        reason="series_access_http_status",
                        site="championcross",
                        url=f"https://{ALLOWED_HOST}/api/series/access",
                        status=observation.status,
                    )
                if (
                    observation.status != 200
                    or observation.error is not None
                    or observation.series is None
                    or observation.series.episode_id != self.episode_id
                    or observation.series.series_hash != self.work_id
                    or query.point_lookup
                    and observation.series_point_shape_valid is not True
                ):
                    raise UnknownPageStateError(
                        "Championcross target series lookup did not prove one exact row"
                    )
                return observation
            self._changed.clear()
            remaining = deadline - asyncio.get_running_loop().time()
            try:
                await asyncio.wait_for(self._changed.wait(), timeout=max(0.0, remaining))
            except TimeoutError:
                break
        raise UnknownPageStateError("Championcross target series lookup response did not arrive")

    def existing_native_grant_expiry(self) -> datetime | None:
        """Return only an exact authenticated finite same-target rental grant."""

        if self.overflow:
            return None
        try:
            self.assert_series_observations_safe()
        except (AccessStopError, UnknownPageStateError):
            return None
        auth = self.latest("auth")
        episode = self.latest("episode")
        series = self.latest_pinned_series()
        if any(
            observation is None
            or observation.status != 200
            or observation.error is not None
            for observation in (auth, episode, series)
        ):
            return None
        assert auth is not None and episode is not None and series is not None
        current, row = episode.episode, series.series
        if (
            auth.auth_positive is not True
            or auth.account_id is None
            or current is None
            or row is None
            or current.episode_id != self.episode_id
            or current.work_id != self.work_id
            or row.episode_id != self.episode_id
            or row.series_hash != self.work_id
            or current.has_access is not True
            or row.has_access is not True
            or current.access_type not in {"waitAndFree", "purchased"}
            or row.access_type != current.access_type
        ):
            return None
        grant_type = current.access_type
        maximum = MAX_WORK_GRANT_SECONDS if grant_type == "waitAndFree" else MAX_TICKET_TIMER_SECONDS
        if (
            grant_type == "waitAndFree" and current.is_disable_bonus is not False
            or current.remaining_state != "valid"
            or current.remaining_seconds is None
            or not 1 < current.remaining_seconds <= maximum
            or row.remaining_state not in {"missing", "valid"}
            or row.remaining_state == "valid"
            and (
                row.remaining_seconds is None
                or not 1 < row.remaining_seconds <= maximum
            )
            or abs((max(episode.started_at, series.started_at) - auth.started_at).total_seconds()) > 60
        ):
            return None
        try:
            expiry = episode.started_at + timedelta(seconds=current.remaining_seconds - 1)
            if row.remaining_state == "valid" and row.remaining_seconds is not None:
                expiry = min(
                    expiry,
                    series.started_at + timedelta(seconds=row.remaining_seconds - 1),
                )
        except OverflowError:
            return None
        number = self._pinned_episode_number
        for observation in self._observations:
            query = observation.series_query
            state = observation.series
            if (
                observation.kind != "series"
                or state is None
                or query is None
                or query.work_id != self.work_id
                or observation is series
                or observation.started_at < series.started_at
                or not (
                    query == self._pinned_series_query
                    or number is not None and query.covers(number)
                    or state is not None
                )
                or state.remaining_state != "valid"
                or state.remaining_seconds is None
            ):
                continue
            try:
                expiry = min(
                    expiry,
                    observation.started_at + timedelta(seconds=state.remaining_seconds - 1),
                )
            except OverflowError:
                return None
        if expiry <= datetime.now(UTC):
            return None
        self._confirmed_account_id = auth.account_id
        self._confirmed_auth_started_at = auth.started_at
        self._confirmed_episode_started_at = episode.started_at
        self._confirmed_series_started_at = series.started_at
        self._confirmed_expiry = expiry
        self._confirmed_access_type = grant_type
        return expiry

    async def wait_for_prestate(self, *, timeout: float = TICKET_OBSERVATION_TIMEOUT_SECONDS) -> bool:
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            ready, _ = self.prestate()
            if ready:
                return True
            if self.prestate()[1] == "work_ticket_recovery_active":
                return False
            self._changed.clear()
            remaining = deadline - asyncio.get_running_loop().time()
            try:
                await asyncio.wait_for(self._changed.wait(), timeout=max(0.0, remaining))
            except TimeoutError:
                break
        return False

    async def reconcile_consumption(
        self,
        page: Page,
        *,
        checkout_started_at: datetime,
        account_id: int,
        auth_after: datetime | None = None,
        timeout: float = TICKET_RECONCILIATION_TIMEOUT_SECONDS,
        allow_refresh: bool = True,
        use_reload_generation: bool = True,
        expiry_ceiling: datetime | None = None,
    ) -> tuple[datetime, datetime] | None:
        deadline = asyncio.get_running_loop().time() + timeout
        post_action_series_refresh_used = False
        while asyncio.get_running_loop().time() < deadline:
            effective_auth_after = (
                auth_after
                if auth_after is not None
                else (
                    getattr(self, "_work_ticket_reload_started_at", None)
                    if use_reload_generation
                    else None
                )
            )
            proof_after = max(
                checkout_started_at,
                effective_auth_after,
            ) if effective_auth_after is not None else checkout_started_at
            if self.overflow:
                raise AccessResourceUnavailableError("work_ticket_observer_overflow")
            checkout = self.latest("checkout")
            episode = self.latest("episode")
            self.latest("series")
            series = self.latest_pinned_series(after=proof_after)
            episode_after_proof = (
                episode is not None
                and (
                    episode.started_at > proof_after
                    if effective_auth_after is not None
                    else episode.started_at >= checkout_started_at
                )
            )
            if checkout is not None and checkout.started_at >= checkout_started_at:
                if checkout.status in {403, 429}:
                    raise AccessStopError(
                        reason="checkout_http_status",
                        site="championcross",
                        url=f"https://{ALLOWED_HOST}/api/checkout/rental",
                        status=checkout.status,
                    )
                if checkout.status is not None and checkout.status != 200:
                    raise AccessResourceUnavailableError("work_ticket_checkout_rejected")
                if checkout.status == 200:
                    self.assert_series_observations_safe(
                        after=checkout_started_at,
                        require_access=True,
                        expected_access_type="waitAndFree",
                        maximum_remaining_seconds=MAX_WORK_GRANT_SECONDS,
                    )
                    series = self.latest_pinned_series(after=proof_after)
                if episode is not None and episode.started_at >= checkout_started_at and episode.error:
                    raise AccessResourceUnavailableError("work_ticket_native_poststate_conflict")
                if (
                    series is not None
                    and (series.error or series.series is None)
                ):
                    raise AccessResourceUnavailableError("work_ticket_native_poststate_conflict")
                if checkout.status == 200 and episode is not None and series is not None:
                    fresh = (
                        episode_after_proof
                        and series.started_at > proof_after
                        and episode.episode is not None
                        and series.series is not None
                    )
                    if fresh:
                        auth = self.latest("auth")
                        if effective_auth_after is not None and (
                            auth is None or auth.started_at <= effective_auth_after
                        ):
                            auth = None
                        if auth is None and effective_auth_after is None and not any(
                            request.kind == "auth"
                            and request.started_at > checkout_started_at
                            for request in self._requests.values()
                        ):
                            raise AccessResourceUnavailableError("work_ticket_account_changed")
                        if auth is not None and (
                            auth.auth_positive is not True or auth.account_id != account_id
                        ):
                            raise AccessResourceUnavailableError("work_ticket_account_changed")
                        proof = (
                            self._positive_grant(episode, series)
                            if auth is not None
                            else None
                        )
                        if proof is not None:
                            if expiry_ceiling is not None:
                                proof = (proof[0], min(proof[1], expiry_ceiling))
                            self._confirmed_account_id = account_id
                            self._confirmed_auth_started_at = auth.started_at
                            self._confirmed_episode_started_at = episode.started_at
                            self._confirmed_series_started_at = series.started_at
                            self._confirmed_expiry = proof[1]
                            self._confirmed_access_type = "waitAndFree"
                            return proof
                        if episode.error or series.error or episode.episode is None:
                            raise AccessResourceUnavailableError("work_ticket_native_poststate_conflict")
                        if episode.episode.has_access is not True or series.series.has_access is not True:
                            raise AccessResourceUnavailableError("work_ticket_native_poststate_conflict")
                if (
                    checkout.status == 200
                    and allow_refresh
                    and not post_action_series_refresh_used
                    and episode_after_proof
                    and episode is not None
                    and episode.episode is not None
                    and not episode.error
                ):
                    auth = self.latest("auth")
                    if effective_auth_after is not None and (
                        auth is None or auth.started_at <= effective_auth_after
                    ):
                        auth = None
                    if auth is None and effective_auth_after is None:
                        raise AccessResourceUnavailableError("work_ticket_account_changed")
                    if auth is not None and (
                        auth.auth_positive is not True
                        or auth.account_id != account_id
                    ):
                        raise AccessResourceUnavailableError("work_ticket_account_changed")
                    if auth is not None:
                        post_action_series_refresh_used = True
                        remaining = max(0.0, deadline - asyncio.get_running_loop().time())
                        await self.refresh_pinned_target_series(
                            page,
                            timeout=min(1.5, remaining),
                            after=proof_after,
                        )
                        continue
            self._changed.clear()
            remaining = deadline - asyncio.get_running_loop().time()
            try:
                await asyncio.wait_for(self._changed.wait(), timeout=max(0.0, remaining))
            except TimeoutError:
                break
        return None

    def _positive_grant(
        self,
        episode_observation: _ChampioncrossTicketObservation,
        series_observation: _ChampioncrossTicketObservation,
    ) -> tuple[datetime, datetime] | None:
        episode = episode_observation.episode
        series = series_observation.series
        if episode is None or series is None:
            return None
        if (
            episode.has_access is not True
            or series.has_access is not True
            or episode.access_type != "waitAndFree"
            or series.access_type != "waitAndFree"
            or episode.is_disable_bonus is not False
            or episode.recovery_state == "invalid"
            or episode.remaining_state != "valid"
            or not isinstance(episode.remaining_seconds, int)
            or not 1 < episode.remaining_seconds <= MAX_WORK_GRANT_SECONDS
            or series.remaining_state in {"null", "malformed"}
            or series.remaining_state == "valid" and (
                series.remaining_seconds is None
                or not 1 < series.remaining_seconds <= MAX_WORK_GRANT_SECONDS
            )
        ):
            return None
        try:
            expiry = episode_observation.started_at + timedelta(
                seconds=episode.remaining_seconds - 1
            )
            if series.remaining_state == "valid" and series.remaining_seconds is not None:
                expiry = min(
                    expiry,
                    series_observation.started_at + timedelta(seconds=series.remaining_seconds - 1),
                )
        except OverflowError:
            return None
        observed_at = datetime.now(UTC)
        if expiry <= observed_at:
            return None
        return observed_at, expiry

    def require_current_grant(self) -> datetime | None:
        """Recheck the confirmed native grant and reject newer contradictions."""
        if (
            self.overflow
            or self._confirmed_account_id is None
            or self._confirmed_episode_started_at is None
            or self._confirmed_series_started_at is None
            or self._confirmed_expiry is None
            or self._confirmed_access_type not in {"waitAndFree", "purchased"}
            or self._confirmed_expiry <= datetime.now(UTC)
        ):
            return None
        try:
            self.assert_pinned_episode_identity()
            auth = self.latest("auth")
            episode = self.latest("episode")
            series = self.latest_pinned_series()
            self.assert_series_observations_safe(
                after=self._confirmed_series_started_at,
                require_access=True,
                expected_access_type=self._confirmed_access_type,
                maximum_remaining_seconds=(
                    MAX_WORK_GRANT_SECONDS
                    if self._confirmed_access_type == "waitAndFree"
                    else MAX_TICKET_TIMER_SECONDS
                ),
            )
        except (AccessStopError, UnknownPageStateError):
            return None
        if auth is None or episode is None or series is None:
            return None
        reload_started_at = getattr(self, "_work_ticket_reload_started_at", None)
        if reload_started_at is not None and any(
            observation.started_at <= reload_started_at
            for observation in (auth, episode, series)
        ):
            return None
        if auth.auth_positive is not True or auth.account_id != self._confirmed_account_id:
            return None
        expiry = self._confirmed_expiry
        if episode is not None and episode.started_at > self._confirmed_episode_started_at:
            state = episode.episode
            if (
                state is None
                or state.has_access is not True
                or state.access_type != self._confirmed_access_type
                or state.access_type == "waitAndFree" and state.is_disable_bonus is not False
                or state.remaining_state != "valid"
                or state.remaining_seconds is None
                or not 1 < state.remaining_seconds <= (
                    MAX_WORK_GRANT_SECONDS
                    if self._confirmed_access_type == "waitAndFree"
                    else MAX_TICKET_TIMER_SECONDS
                )
            ):
                return None
            try:
                expiry = min(
                    expiry,
                    episode.started_at + timedelta(seconds=state.remaining_seconds - 1),
                )
            except OverflowError:
                return None
        if series is not None and series.started_at > self._confirmed_series_started_at:
            state = series.series
            if (
                state is None
                or state.has_access is not True
                or state.access_type != self._confirmed_access_type
                or state.remaining_state in {"null", "malformed"}
                or state.remaining_state == "valid" and (
                    state.remaining_seconds is None
                    or not 1 < state.remaining_seconds <= (
                        MAX_WORK_GRANT_SECONDS
                        if self._confirmed_access_type == "waitAndFree"
                        else MAX_TICKET_TIMER_SECONDS
                    )
                )
            ):
                return None
            if state.remaining_state == "valid" and state.remaining_seconds is not None:
                try:
                    expiry = min(
                        expiry,
                        series.started_at + timedelta(seconds=state.remaining_seconds - 1),
                    )
                except OverflowError:
                    return None
        number = self._pinned_episode_number
        for observation in self._observations:
            query = observation.series_query
            state = observation.series
            if (
                observation.kind != "series"
                or state is None
                or query is None
                or query.work_id != self.work_id
                or observation.started_at <= self._confirmed_series_started_at
                or not (
                    query == self._pinned_series_query
                    or number is not None and query.covers(number)
                )
                or state.remaining_state != "valid"
                or state.remaining_seconds is None
            ):
                continue
            try:
                expiry = min(
                    expiry,
                    observation.started_at + timedelta(seconds=state.remaining_seconds - 1),
                )
            except OverflowError:
                return None
        return expiry if expiry > datetime.now(UTC) else None

    def current_grant_wait_state(self) -> tuple[Literal["ready", "pending", "invalid"], datetime | None]:
        """Classify a current check before waiting on any unfinished native request."""
        if (
            self.overflow
            or self._confirmed_account_id is None
            or self._confirmed_episode_started_at is None
            or self._confirmed_series_started_at is None
            or self._confirmed_expiry is None
            or self._confirmed_expiry <= datetime.now(UTC)
            or self._confirmed_access_type not in {"waitAndFree", "purchased"}
            or self._pinned_series_query is None
        ):
            return "invalid", None

        reload_started_at = getattr(self, "_work_ticket_reload_started_at", None)
        auth_started_at = getattr(self, "_confirmed_auth_started_at", None)
        if auth_started_at is None:
            auth_started_at = self._confirmed_episode_started_at
        if reload_started_at is not None and any(
            value <= reload_started_at
            for value in (
                auth_started_at,
                self._confirmed_episode_started_at,
                self._confirmed_series_started_at,
            )
        ):
            return "invalid", None

        maximum = (
            MAX_WORK_GRANT_SECONDS
            if self._confirmed_access_type == "waitAndFree"
            else MAX_TICKET_TIMER_SECONDS
        )

        def latest_unique(rows: list[_ChampioncrossTicketObservation]):
            if not rows:
                return None
            newest = max(row.started_at for row in rows)
            matches = [row for row in rows if row.started_at == newest]
            return matches[0] if len(matches) == 1 else None

        auth_rows = [
            row for row in self._observations
            if row.kind == "auth" and row.started_at >= auth_started_at
        ]
        episode_rows = [
            row for row in self._observations
            if row.kind == "episode"
            and row.started_at >= self._confirmed_episode_started_at
        ]
        series_rows = [
            row for row in self._observations
            if row.kind == "series"
            and row.series_query == self._pinned_series_query
            and row.started_at >= self._confirmed_series_started_at
        ]
        auth = latest_unique(auth_rows)
        episode = latest_unique(episode_rows)
        series = latest_unique(series_rows)
        if auth is None or episode is None or series is None:
            return "invalid", None

        for row in auth_rows:
            if (
                row.status != 200
                or row.error is not None
                or row.auth_positive is not True
                or row.account_id != self._confirmed_account_id
            ):
                return "invalid", None
        for row in episode_rows:
            state = row.episode
            if (
                row.status != 200
                or row.error is not None
                or state is None
                or state.episode_id != self.episode_id
                or state.work_id != self.work_id
                or state.has_access is not True
                or state.access_type != self._confirmed_access_type
                or state.access_type == "waitAndFree" and state.is_disable_bonus is not False
                or state.remaining_state != "valid"
                or state.remaining_seconds is None
                or not 1 < state.remaining_seconds <= maximum
                or state.series_episode_number_state == "invalid"
                or self._pinned_episode_number is not None
                and (
                    state.series_episode_number_state != "valid"
                    or state.series_episode_number != self._pinned_episode_number
                )
            ):
                return "invalid", None
        series_state = series.series
        if (
            series.status != 200
            or series.error is not None
            or series_state is None
            or series_state.episode_id != self.episode_id
            or series_state.series_hash != self.work_id
            or series_state.has_access is not True
            or series_state.access_type != self._confirmed_access_type
            or series_state.remaining_state in {"null", "malformed"}
            or series_state.remaining_state == "valid"
            and (
                series_state.remaining_seconds is None
                or not 1 < series_state.remaining_seconds <= maximum
            )
        ):
            return "invalid", None
        try:
            self.assert_series_observations_safe(
                after=self._confirmed_series_started_at,
                require_access=True,
                expected_access_type=self._confirmed_access_type,
                maximum_remaining_seconds=maximum,
            )
        except (AccessStopError, UnknownPageStateError):
            return "invalid", None

        if any(
            request.kind == "auth"
            and request.started_at >= auth_started_at
            or request.kind == "episode"
            and request.started_at >= self._confirmed_episode_started_at
            or request.kind == "series"
            and request.started_at >= self._confirmed_series_started_at
            and (
                request.series_query is not None
                and request.series_query.work_id == self.work_id
            )
            for request in self._requests.values()
        ):
            return "pending", None
        expiry = self.require_current_grant()
        if expiry is not None:
            return "ready", expiry
        return "invalid", None

    async def wait_for_current_grant_until(self, *, deadline: float) -> datetime | None:
        """Wait for checked native requests within the caller's absolute deadline."""
        loop = asyncio.get_running_loop()
        try:
            async with asyncio.timeout_at(deadline):
                while loop.time() < deadline:
                    self._changed.clear()
                    state, expiry = self.current_grant_wait_state()
                    if state == "ready":
                        return expiry if loop.time() < deadline else None
                    if state == "invalid":
                        return None
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        return None
                    await asyncio.wait_for(self._changed.wait(), timeout=remaining)
                return None
        except TimeoutError:
            return None

    async def close(self) -> None:
        if self._closed:
            return
        self.close_nowait()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    def close_nowait(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.page.remove_listener("request", self._on_request)
            self.page.remove_listener("response", self._on_response)
            self.page.remove_listener("requestfailed", self._on_request_failed)
        except PlaywrightError:
            pass
        for task in tuple(self._tasks):
            if not task.done():
                task.cancel()
        self._requests.clear()


@dataclass(frozen=True, slots=True)
class ChampioncrossEpisodeProof:
    episode_id: str
    work_id: str
    episode_title: str
    free_badge: tuple[str, str] | None
    from_work_listing: bool = False
    rental: bool = False
    rental_granted_until: datetime | None = None
    native_grant: bool = False

    def snapshot_expected(self, episode_url: str) -> dict[str, object]:
        return {
            "episodeUrl": episode_url,
            "workId": self.work_id,
            "workUrl": f"https://{ALLOWED_HOST}/series/{self.work_id}",
            "freeBadgeLabels": FREE_BADGE_LABELS,
            "memberMarker": MEMBER_FREE_MARKER,
            "listingBadge": self.free_badge if self.from_work_listing else None,
            "catalogHeaderProof": self.free_badge is None and not self.rental,
            "nativeRental": self.native_grant,
        }


_ACCESS_SNAPSHOT_SCRIPT = r"""(expected) => {
  RENTAL_COUNTDOWN_HELPER
  const norm = value => (value || '').replace(/\s+/g, ' ').trim();
  const visible = element => {
    const rect = element?.getBoundingClientRect();
    const style = element ? getComputedStyle(element) : null;
    return !!rect && rect.width > 0 && rect.height > 0 &&
      style.display !== 'none' && style.visibility !== 'hidden';
  };
  const badgeSelector = '[data-e2e="eliFreeBadge"], [data-e2e="eliMemFreeBadge"]';
  const rentalSelector = '[data-e2e="eliRentStat"]';
  const exactQuotaIcons = row => {
    const wrappers = [...row.querySelectorAll('.series-eplist-item-access')];
    const wrapper = wrappers.length === 1 ? wrappers[0] : null;
    const content = wrapper?.children.length === 1 ? wrapper.firstElementChild : null;
    if (content?.tagName !== 'DIV' || content.children.length !== 2 ||
        norm(wrapper.textContent) !== '') return false;
    const icons = [...content.children];
    const markers = icons.map(node => node.dataset.e2e).sort();
    const signals = [...row.querySelectorAll('.series-eplist-item-access-text, ' +
      '.series-eplist-item-access-icon, .series-eplist-item-access-paid, ' +
      '[data-e2e="eliWfIcon"], [data-e2e="eliIfIcon"], [data-e2e="eliPrice"], [data-e2e="eliCoinIcon"], ' +
      badgeSelector + ', ' + rentalSelector)];
    return JSON.stringify(markers) === JSON.stringify(['eliIfIcon', 'eliWfIcon']) &&
      icons.every(node => node.tagName === 'svg' &&
        node.getAttribute('class') === 'series-eplist-item-access-icon') &&
      wrapper.querySelectorAll('[data-e2e]').length === 2 &&
      signals.length === 2 && signals.every(node => icons.includes(node));
  };
  const exactPaidPrice = row => {
    const wrappers = [...row.querySelectorAll('.series-eplist-item-access')];
    const wrapper = wrappers.length === 1 ? wrappers[0] : null;
    const content = wrapper?.children.length === 1 ? wrapper.firstElementChild : null;
    const roots = wrapper ? [...wrapper.querySelectorAll('.series-eplist-item-access-paid')] : [];
    const root = roots.length === 1 ? roots[0] : null;
    const items = root ? [...root.children] : [];
    const item = items.length === 1 ? items[0] : null;
    const prices = wrapper ? [...wrapper.querySelectorAll('[data-e2e="eliPrice"]')] : [];
    const coins = wrapper ? [...wrapper.querySelectorAll('[data-e2e="eliCoinIcon"]')] : [];
    const otherSignals = wrapper ? [...wrapper.querySelectorAll(
      '.series-eplist-item-access-text, .series-eplist-item-access-icon, [data-e2e="eliWfIcon"], [data-e2e="eliIfIcon"], ' + badgeSelector + ', ' + rentalSelector)] : [];
    return !!content && content.tagName === 'DIV' && content.children.length === 1 &&
      root && root.parentElement === content && root.classList.contains('series-eplist-item-access-paid') &&
      item && item.tagName === 'SPAN' && item.dataset.e2e === 'eliPrice' &&
      item.className === 'series-eplist-item-access-paid-item' && item.children.length === 1 &&
      coins.length === 1 && coins[0] === item.firstElementChild && coins[0].tagName === 'IMG' &&
      coins[0].alt === String.fromCodePoint(0x30b3, 0x30a4, 0x30f3) &&
      prices.length === 1 && prices[0] === item &&
      /^[1-9][0-9]{0,15}$/.test(norm(item.childNodes[0]?.textContent)) &&
      norm(wrapper.textContent) === norm(item.textContent) && otherSignals.length === 0 &&
      wrapper.querySelectorAll('[data-e2e]').length === 2;
  };
  const exactFreeBadge = row => {
    const wrappers = [...row.querySelectorAll('.series-eplist-item-access')];
    const wrapper = wrappers.length === 1 ? wrappers[0] : null;
    const children = wrapper ? [...wrapper.children] : [];
    const content = children.length === 1 && children[0].tagName === 'DIV' ? children[0] : null;
    const badges = wrapper ? [...wrapper.querySelectorAll(badgeSelector)] : [];
    const marker = badges.length === 1 ? badges[0].dataset.e2e : '';
    const label = badges.length === 1 ? norm(badges[0].textContent) : '';
    const otherSignals = wrapper ? [...wrapper.querySelectorAll(
      '.series-eplist-item-access-icon, .series-eplist-item-access-paid, [data-e2e="eliWfIcon"], [data-e2e="eliIfIcon"], [data-e2e="eliPrice"], [data-e2e="eliCoinIcon"]')
    ] : [];
    const badgeClasses = badges.length === 1 ? [...badges[0].classList].sort() : [];
    const unknownMarkers = wrapper ? [...wrapper.querySelectorAll('[data-e2e]')].filter(node =>
      node.dataset.e2e !== marker) : [];
    const allSignals = [...row.querySelectorAll(
      '.series-eplist-item-access-text, .series-eplist-item-access-icon, .series-eplist-item-access-paid, [data-e2e="eliWfIcon"], [data-e2e="eliIfIcon"], [data-e2e="eliPrice"], [data-e2e="eliCoinIcon"], ' + badgeSelector + ', ' + rentalSelector)];
    return wrappers.length === 1 && !!content && content.children.length === 1 &&
      badges.length === 1 && badges[0].tagName === 'SPAN' && badges[0].parentElement === content &&
      JSON.stringify(badgeClasses) === JSON.stringify(['mode-free', 'series-eplist-item-access-text']) &&
      expected.freeBadgeLabels[marker]?.includes(label) && norm(wrapper.textContent) === label &&
      otherSignals.length === 0 && unknownMarkers.length === 0 &&
      allSignals.every(node => wrapper.contains(node)) ? [marker, label] : null;
  };
  const route = location.href;
  const canonicals = [...document.querySelectorAll('link[rel="canonical"]')].map(node => node.href);
  const headerRoots = [...document.querySelectorAll('header#xHeader')];
  const headerRoot = headerRoots.length === 1 ? headerRoots[0] : null;
  const headers = headerRoot ? [...headerRoot.querySelectorAll('a.ep-h-main-h-series')] : [];
  const header = headers.length === 1 ? headers[0] : null;
  const headerTitles = headerRoot ? [...headerRoot.querySelectorAll(
    'h1.ep-h-main-h[data-e2e="ehTitle"] span[data-e2e="ehEpisodeTtl"]')] : [];
  const headerTitle = headerTitles.length === 1 ? norm(headerTitles[0].textContent) : '';
  const seriesId = headerRoot?.getAttribute('data-series-hash') || '';
  const workHref = header?.href || '';
  const viewerRoots = [...document.querySelectorAll('.-cv')];
  const viewerRoot = viewerRoots.length === 1 ? viewerRoots[0] : null;
  const epMain = [...document.querySelectorAll('.ep-main')];
  const epSeries = epMain.length === 1 ? [...epMain[0].querySelectorAll('.series.mode-ep')] : [];
  const series = epSeries.length === 1 ? epSeries[0] : null;
  const wraps = series ? [...series.querySelectorAll('.series-eplist-wrap')] : [];
  const wrap = wraps.length === 1 ? wraps[0] : null;
  const mains = wrap ? [...wrap.querySelectorAll('.series-eplist-main')] : [];
  const main = mains.length === 1 ? mains[0] : null;
  const roots = main ? [...main.children].filter(node => node.classList.contains('series-eplist')) : [];
  const publicRoots = roots.filter(node => !node.classList.contains('mode-user'));
  const userRoots = roots.filter(node => node.classList.contains('mode-user'));
  const publicRoot = publicRoots.length === 1 ? publicRoots[0] : null;
  const userRoot = userRoots.length === 1 ? userRoots[0] : null;
  const contentRoots = [...document.querySelectorAll('.ep-main-content')];
  const contentRoot = contentRoots.length === 1 ? contentRoots[0] : null;
  const visibleChargeActions = [...document.querySelectorAll('.ep-charge-act-btn')].filter(visible);
  const visibleAuthDialogs = [...document.querySelectorAll('dialog[open], [role="dialog"]')].filter(visible);
  const authDialog = visibleAuthDialogs.some(dialog => [...dialog.querySelectorAll(
    'a[href*="login" i], a[href*="register" i], button, input[type="submit"]')].some(control => {
      if (!visible(control)) return false;
      const label = norm(control.getAttribute('aria-label') || control.textContent || control.value || '');
      return /^(ログイン|会員登録|無料会員登録|新規登録|ログインして読む)$/.test(label);
    }));
  const listingBranches = root => {
    const children = root ? [...root.children] : [];
    if (children.length === 1 && children[0].matches('.series-eplist-default.mode-last')) return children;
    if (children.length === 3 && children[0].matches('.series-eplist-default:not(.mode-last)') &&
      children[1].matches('.series-eplist-loader') && children[2].matches('.series-eplist-default.mode-last')) {
      return [children[0], children[2]];
    }
    return [];
  };
  const currentRowsIn = (root, branches) => {
    if (!branches.length) return [];
    return [...root.querySelectorAll('.series-eplist-item.mode-current')];
  };
  const currentRowIn = (rows, branches) => rows.length === 1 && rows[0].dataset.e2e === 'eli' &&
    branches.includes(rows[0].parentElement) ? rows[0] : null;
  const publicBranches = listingBranches(publicRoot);
  const currentRows = currentRowsIn(publicRoot, publicBranches);
  const current = currentRowIn(currentRows, publicBranches);
  const allLinks = current ? [...current.querySelectorAll('a.series-eplist-item-link')] : [];
  const links = allLinks.filter(node => node.dataset.e2e === 'eliLnk');
  const allTitles = current ? [...current.querySelectorAll('.series-eplist-item-h-text')] : [];
  const titles = allTitles.filter(node => node.tagName === 'SPAN' && node.dataset.e2e === 'eliTitle');
  const href = links.length === 1 ? links[0].href : '';
  const title = titles.length === 1 ? norm(titles[0].textContent) : '';
  const observedRowChildren = (row, link) => {
    const children = row ? [...row.children] : [];
    const storeCell = children.length === 2 ? children[0] : null;
    // The optional volume-store cell supplies no episode identity or access proof.
    return children.length === 1 && children[0] === link ||
      storeCell?.tagName === 'DIV' && storeCell.classList.length === 1 &&
      storeCell.classList.contains('series-eplist-store-item') && children[1] === link;
  };
  const publicRowBound = current && observedRowChildren(current, links[0]) && allLinks.length === 1 &&
    links.length === 1 && allTitles.length === 1 && titles.length === 1 &&
    links[0].contains(current.querySelector('.series-eplist-item-access'));
  const publicBadge = publicRowBound ? exactFreeBadge(current) : null;
  const previewOmitsEpisode = (root, branches) =>
    branches.length === 2 &&
      branches.every(branch => branch.querySelector('a.series-eplist-item-link[data-e2e="eliLnk"]')) &&
      !root.querySelector('.series-eplist-item.mode-current') &&
      ![...root.querySelectorAll('a.series-eplist-item-link')].some(link => link.href === expected.episodeUrl);
  const userState = !userRoot ? 'absent' : userRoot.classList.contains('mode-has-eps')
    ? 'has-eps' : userRoot.classList.contains('mode-no-user') ? 'no-user'
    : userRoot.classList.contains('mode-loading') ? 'loading' : 'unknown';
  let ownerReady = false;
  let omittedOwnerReady = false;
  let userCurrentMatches = userState === 'absent' || userState === 'no-user';
  let userBadge = null;
  let userRentalCountdown = null;
  let userRentalMarkerPresent = false;
  if (userState === 'absent') {
    ownerReady = visible(publicRoot);
  } else if (userState === 'no-user') {
    const rect = userRoot.getBoundingClientRect();
    ownerReady = userRoot.childElementCount === 0 && rect.height === 0 && visible(publicRoot);
  } else if (userState === 'has-eps' && publicRoot) {
    const publicRect = publicRoot.getBoundingClientRect();
    const publicStyle = getComputedStyle(publicRoot);
    const userBranches = listingBranches(userRoot);
    const userRow = currentRowIn(currentRowsIn(userRoot, userBranches), userBranches);
    const userLinks = userRow ? [...userRow.querySelectorAll('a.series-eplist-item-link')] : [];
    const userTitles = userRow ? [...userRow.querySelectorAll('.series-eplist-item-h-text')] : [];
    userCurrentMatches = userLinks.length === 1 && observedRowChildren(userRow, userLinks[0]) &&
      userLinks[0].dataset.e2e === 'eliLnk' && userLinks[0].href === href &&
      userTitles.length === 1 && userTitles[0].tagName === 'SPAN' && userTitles[0].dataset.e2e === 'eliTitle' &&
      norm(userTitles[0].textContent) === title;
    const userOwnsListing = publicRect.width === 0 && publicRect.height === 0 &&
      publicStyle.display === 'none' && visible(userRoot) && userBranches.length === publicBranches.length;
    ownerReady = userOwnsListing && userCurrentMatches;
    omittedOwnerReady = userOwnsListing && previewOmitsEpisode(userRoot, userBranches);
    if (ownerReady &&
      userLinks[0].contains(userRow.querySelector('.series-eplist-item-access'))) {
      userBadge = exactFreeBadge(userRow);
      userRentalCountdown = rentalCountdown(userRow);
      userRentalMarkerPresent = [...userRow.querySelectorAll('[data-e2e="eliRentStat"]')].length > 0;
    }
  }
  const result = {
    route, canonicals, seriesId, workHref, viewerSeriesId: viewerRoot?.getAttribute('data-series-id') || '',
    title, href, ownerReady, userState, publicBadge, userBadge, headerTitle,
    contentMode: contentRoot ? [...contentRoot.classList].filter(name => name.startsWith('mode-')).sort() : [],
    visibleChargeActionCount: visibleChargeActions.length, visibleAuthDialog: authDialog,
    currentRowCount: currentRows.length, userRentalMarkerPresent,
    userCurrentMatches,
  };
  const targetMatches = route === expected.episodeUrl && canonicals.length === 1 &&
    canonicals[0] === expected.episodeUrl && headerRoots.length === 1 && headers.length === 1 &&
    seriesId === expected.workId && workHref === expected.workUrl;
  const targetMismatch = route !== expected.episodeUrl ||
    (canonicals.length === 1 && canonicals[0] !== expected.episodeUrl) ||
    (workHref !== '' && workHref !== expected.workUrl) ||
    (result.viewerSeriesId !== '' && result.viewerSeriesId !== expected.workId) ||
    (href !== '' && href !== expected.episodeUrl);
  const entryBlocked = targetMatches && contentRoot?.classList.contains('mode-charge') === true &&
    visibleChargeActions.some(action => contentRoot.contains(action));
  const viewerReady = targetMatches && result.viewerSeriesId === expected.workId &&
    publicRoots.length === 1 && userRoots.length <= 1 &&
    contentRoots.length === 1 && JSON.stringify(result.contentMode) === JSON.stringify(['mode-viewer']) &&
    visibleChargeActions.length === 0 && !authDialog;
  const omittedPreviewReady = viewerReady && header?.dataset.e2e === 'ehSeriesLnk' &&
    headerTitle.length > 0 && previewOmitsEpisode(publicRoot, publicBranches) && (ownerReady || omittedOwnerReady);
  const rowReady = viewerReady && title.length > 0 && href === expected.episodeUrl && ownerReady &&
    currentRows.length === 1 && publicBadge !== null && (publicBadge[0] !== expected.memberMarker ||
      (userState === 'has-eps' && JSON.stringify(userBadge) === JSON.stringify(publicBadge)));
  const rentalReady = viewerReady && publicRowBound && href === expected.episodeUrl &&
    title.length > 0 && title === headerTitle && header?.dataset.e2e === 'ehSeriesLnk' &&
    ownerReady && (exactQuotaIcons(current) || exactPaidPrice(current)) &&
    (userRentalCountdown !== null || expected.nativeRental === true && !userRentalMarkerPresent);
  result.rentalCountdown = rentalReady ? userRentalCountdown : null;
  result.rentalReady = rentalReady;
  if (expected.listingBadge) {
    const ready = omittedPreviewReady &&
      (expected.listingBadge[0] !== expected.memberMarker || (userState === 'has-eps' && omittedOwnerReady));
    return {ready, result};
  }
  const ready = expected.catalogHeaderProof
    ? omittedPreviewReady || (rowReady && title === headerTitle)
    : rowReady;
  return {ready, omittedPreviewReady, authenticatedOmittedReady: omittedPreviewReady && omittedOwnerReady,
    targetMismatch, entryBlocked, result};
}""".replace("RENTAL_COUNTDOWN_HELPER", RENTAL_COUNTDOWN_JS)


def championcross_access_profile() -> AccessProfile:
    def relevant(url: str) -> bool:
        try:
            return (urlsplit(url).hostname or "").lower() == ALLOWED_HOST
        except ValueError:
            return False

    async def challenge(page: Page) -> str | None:
        for selector in ("#challenge-running", "#challenge-stage", "form#challenge-form"):
            try:
                locator = page.locator(selector)
                if await locator.count() and await locator.first.is_visible():
                    return f"cloudflare:{selector}"
            except PlaywrightError:
                continue
        return None

    return AccessProfile(relevant_host=relevant, challenge_detector=challenge)


def parse_episode_proof_url(url: str) -> tuple[str, str] | None:
    episode_id = parse_championcross_episode_url(url)
    if episode_id is None:
        return None
    canonical = canonical_championcross_episode_url(url)
    if canonical != url:
        return None
    return canonical, episode_id


async def has_exact_same_document_public_free_access(
    page: Page, *, episode_url: str, episode_id: str, work_id: str
) -> bool:
    """Recognize a settled public badge before a stale quota action can start."""

    if parse_episode_proof_url(episode_url) != (episode_url, episode_id):
        raise UnknownPageStateError("Championcross requires an exact canonical episode URL")
    if page.url != episode_url:
        return False
    expected = {
        "episodeUrl": episode_url,
        "workId": work_id,
        "workUrl": f"https://{ALLOWED_HOST}/series/{work_id}",
        "freeBadgeLabels": FREE_BADGE_LABELS,
        "memberMarker": MEMBER_FREE_MARKER,
        "listingBadge": None,
        "catalogHeaderProof": False,
    }
    previous: dict[str, object] | None = None
    for index in range(2):
        try:
            value = await page.evaluate(_ACCESS_SNAPSHOT_SCRIPT, expected)
        except PlaywrightError as exc:
            raise UnknownPageStateError(
                "Championcross current public access could not be checked"
            ) from exc
        snapshot = value.get("result") if isinstance(value, dict) else None
        if (
            not isinstance(value, dict)
            or value.get("ready") is not True
            or value.get("targetMismatch") is True
            or not isinstance(snapshot, dict)
            or snapshot.get("href") != episode_url
            or not isinstance(snapshot.get("publicBadge"), list)
        ):
            return False
        if previous is not None and snapshot == previous:
            return True
        previous = snapshot
        if index == 0:
            await page.wait_for_timeout(ACCESS_POLL_MS)
    return False


async def wait_for_episode_access(
    page: Page, *, episode_url: str, episode_id: str, expected_work_id: str | None = None,
    allow_listing_lookup: bool = False, timeout_ms: int = ACCESS_WAIT_MS,
    catalog_grant_until: datetime | None = None,
) -> ChampioncrossEpisodeProof:
    parsed = parse_episode_proof_url(episode_url)
    if parsed is None or parsed != (episode_url, episode_id):
        raise UnknownPageStateError("Championcross requires an exact canonical episode URL")
    deadline = asyncio.get_running_loop().time() + timeout_ms / 1000
    previous: dict[str, object] | None = None
    while asyncio.get_running_loop().time() < deadline:
        try:
            header_identity = await page.evaluate(
                """() => {
                  const headers = [...document.querySelectorAll('header#xHeader')];
                  const links = headers.length === 1
                    ? [...headers[0].querySelectorAll('a.ep-h-main-h-series')] : [];
                  return {headerCount: headers.length, linkCount: links.length,
                    workId: headers.length === 1 ? headers[0].getAttribute('data-series-hash') : null};
                }"""
            )
        except PlaywrightError as exc:
            raise UnknownPageStateError("Championcross episode work identity could not be read") from exc
        work_id = header_identity.get("workId") if isinstance(header_identity, dict) else None
        work_url = f"https://{ALLOWED_HOST}/series/{work_id}" if isinstance(work_id, str) else ""
        try:
            valid_work_identity = (
                isinstance(work_id, str)
                and canonical_championcross_work_url(work_url) == work_url
                and header_identity.get("headerCount") == 1
                and header_identity.get("linkCount") == 1
            )
        except (TypeError, ValueError):
            valid_work_identity = False
        if not valid_work_identity:
            previous = None
            await page.wait_for_timeout(ACCESS_POLL_MS)
            continue
        if expected_work_id is not None and work_id != expected_work_id:
            raise UnknownPageStateError("Championcross episode differs from the configured Catalog work")
        expected = {
            "episodeUrl": episode_url, "workId": work_id, "workUrl": work_url,
            "freeBadgeLabels": FREE_BADGE_LABELS, "memberMarker": MEMBER_FREE_MARKER,
        }
        try:
            value = await page.evaluate(_ACCESS_SNAPSHOT_SCRIPT, expected)
        except PlaywrightError as exc:
            raise UnknownPageStateError("Championcross episode access proof could not be read") from exc
        snapshot = value.get("result") if isinstance(value, dict) else None
        if expected_work_id is not None and isinstance(value, dict):
            if value.get("targetMismatch") is True:
                raise UnknownPageStateError("Championcross Viewer document differs from the configured target")
            if value.get("entryBlocked") is True:
                raise AccessResourceUnavailableError("championcross_direct_entry_requires_login_or_resource")
        ready = isinstance(snapshot, dict) and value.get("ready") is True
        rental_ready = isinstance(snapshot, dict) and parse_rental_countdown(
            snapshot.get("rentalCountdown")
        ) is not None
        # When the preview omits a rental, Batch needs both the saved deadline
        # and a signed-in Viewer. Manual crawl checks the exact Work listing row.
        omitted_with_viewer = isinstance(snapshot, dict) and value.get("omittedPreviewReady") is True
        omitted_ready = omitted_with_viewer and (
            allow_listing_lookup or (expected_work_id is not None and (
                catalog_grant_until is None or (
                    catalog_grant_until > datetime.now(UTC) and value.get("authenticatedOmittedReady") is True
                )
            ))
        )
        proven = ready or rental_ready or omitted_ready
        if proven and snapshot == previous:
            if ready:
                return ChampioncrossEpisodeProof(
                    episode_id=episode_id, work_id=work_id, episode_title=snapshot["title"],
                    free_badge=tuple(snapshot["publicBadge"]),
                )
            if rental_ready:
                return ChampioncrossEpisodeProof(
                    episode_id=episode_id, work_id=work_id, episode_title=snapshot["headerTitle"],
                    free_badge=None, rental=True,
                )
            if expected_work_id is not None:
                return ChampioncrossEpisodeProof(
                    episode_id=episode_id, work_id=work_id, episode_title=snapshot["headerTitle"],
                    free_badge=None, rental=catalog_grant_until is not None,
                    rental_granted_until=catalog_grant_until,
                )
            return await _prove_access_from_listing(
                page, episode_url=episode_url, episode_id=episode_id,
                work_id=work_id, header_title=snapshot["headerTitle"],
            )
        previous = snapshot if proven else None
        await page.wait_for_timeout(ACCESS_POLL_MS)
    if expected_work_id is not None:
        raise UnknownPageStateError("Championcross episode has no settled same-document direct Viewer proof")
    raise UnknownPageStateError(
        "Championcross episode has no settled same-document public free or rental proof"
    )


async def _prove_access_from_listing(
    page: Page, *, episode_url: str, episode_id: str, work_id: str, header_title: str,
) -> ChampioncrossEpisodeProof:
    observed_at = datetime.now(UTC)
    try:
        async with asyncio.timeout(LISTING_LOOKUP_TIMEOUT_MS / 1000):
            listing_page = await page.context.new_page()
            try:
                row = await ChampioncrossDiscoveryAdapter().find_episode(
                    listing_page, work_id=work_id, episode_id=episode_id,
                )
            finally:
                await listing_page.close()
    except DiscoveryIncompleteError as exc:
        if isinstance(exc.__cause__, AccessStopError):
            raise exc.__cause__ from None
        raise UnknownPageStateError("Championcross listing access proof could not be read") from exc
    except (PlaywrightError, TimeoutError) as exc:
        raise UnknownPageStateError("Championcross listing access proof could not be read") from exc
    grant_until = rental_grant_until(observed_at, row.access.rental_remaining)
    badge = row.access.free_badge_marker
    if row.title != header_title:
        raise UnknownPageStateError("Championcross listing title differs from the current episode")
    if row.access.access_mode == "free" and badge and row.access.raw_labels:
        proof = ChampioncrossEpisodeProof(
            episode_id=episode_id, work_id=work_id, episode_title=row.title,
            free_badge=(badge, row.access.raw_labels[0]), from_work_listing=True,
        )
    elif (
        row.access.access_mode in {"quota", "paid"}
        and row.access.native_grant is not None
        and row.access.native_grant.state == "positive"
        and row.access.native_grant.expiry is not None
        and row.access.native_grant.expiry > datetime.now(UTC)
    ):
        proof = ChampioncrossEpisodeProof(
            episode_id=episode_id, work_id=work_id, episode_title=row.title,
            free_badge=None, rental=True,
            rental_granted_until=row.access.native_grant.expiry,
            native_grant=True,
        )
    elif row.access.access_mode in {"quota", "paid"} and grant_until is not None and grant_until > datetime.now(UTC):
        proof = ChampioncrossEpisodeProof(
            episode_id=episode_id, work_id=work_id, episode_title=row.title,
            free_badge=None, rental=True, rental_granted_until=grant_until,
        )
    else:
        raise UnknownPageStateError("Championcross listing does not prove a campaign or active rental")
    await require_current_episode_access(page, episode_url=episode_url, proof=proof)
    return proof


async def require_current_episode_access(
    page: Page, *, episode_url: str, proof: ChampioncrossEpisodeProof
) -> None:
    """Recheck the Viewer gate and bound episode without waiting or navigating."""

    try:
        value = await page.evaluate(
            _ACCESS_SNAPSHOT_SCRIPT,
            proof.snapshot_expected(episode_url),
        )
    except PlaywrightError as exc:
        raise UnknownPageStateError("Championcross current access state could not be rechecked") from exc
    snapshot = value.get("result") if isinstance(value, dict) else None
    if proof.rental:
        bound_valid = (
            proof.rental_granted_until is None
            or proof.rental_granted_until > datetime.now(UTC)
        )
        if (
            bound_valid and isinstance(snapshot, dict)
            and snapshot.get("headerTitle") == proof.episode_title
            and (
                parse_rental_countdown(snapshot.get("rentalCountdown")) is not None
                or proof.native_grant is True and snapshot.get("rentalReady") is True
                or (
                    value.get("authenticatedOmittedReady") is True
                    and proof.rental_granted_until is not None
                )
            )
        ):
            return
        raise UnknownPageStateError("Championcross current Viewer no longer proves active rental access")
    if (
        not isinstance(value, dict)
        or value.get("ready") is not True
        or not isinstance(snapshot, dict)
        or snapshot.get("seriesId") != proof.work_id
        or snapshot.get("viewerSeriesId") != proof.work_id
        or (
            snapshot.get("headerTitle") != proof.episode_title
            if proof.from_work_listing or proof.free_badge is None else
            snapshot.get("title") != proof.episode_title
            or snapshot.get("href") != episode_url
            or snapshot.get("publicBadge") != list(proof.free_badge)
        )
    ):
        raise UnknownPageStateError("Championcross current row no longer proves direct public free access")


__all__ = [
    "LISTING_LOOKUP_TIMEOUT_MS",
    "ChampioncrossEpisodeProof",
    "ChampioncrossNativeEpisodeAccess",
    "ChampioncrossNativeSeriesAccess",
    "ChampioncrossWorkTicketObserver",
    "championcross_access_profile",
    "has_exact_same_document_public_free_access",
    "parse_episode_proof_url",
    "require_current_episode_access",
    "ticket_work_hash_query",
    "wait_for_episode_access",
]
