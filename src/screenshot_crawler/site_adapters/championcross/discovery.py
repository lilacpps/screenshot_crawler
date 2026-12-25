"""Buffered public listing Discovery for Championcross works."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import parse_qsl, urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page, Request, Response
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from screenshot_crawler.core.access_guard import AccessGuard, AccessProfile
from screenshot_crawler.core.errors import AccessStopError
from screenshot_crawler.discovery.base import DiscoveryAdapter
from screenshot_crawler.discovery.listing import ListingPreview
from screenshot_crawler.discovery.listing_replay import (
    PreparedListingReplay,
    record_listing_preview,
    take_exclusion_replay,
)
from screenshot_crawler.discovery.models import (
    INCREMENTAL_KNOWN_STREAK_LIMIT,
    DiscoveredItem,
    DiscoveredRecord,
    DiscoveredSource,
    DiscoveryMode,
    DiscoverySourceSnapshot,
)
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.registration.models import (
    ObservedUrlConversion,
    UrlResolution,
    conversion_now,
    resolved_url,
)
from screenshot_crawler.site_adapters.championcross.rental import (
    RENTAL_COUNTDOWN_JS,
    parse_rental_countdown,
    rental_grant_until,
)
from screenshot_crawler.watchlist.models import DiscoveryScope, WatchlistTarget

ALLOWED_HOST = "championcross.jp"
WORK_PATH = re.compile(r"^/series/(?P<work_id>[0-9a-f]{13})/?$")
EPISODE_PATH = re.compile(r"^/episodes/(?P<episode_id>[0-9a-f]{13})/?$")
RANGE_PATH = re.compile(
    r"^/series/(?P<work_id>[0-9a-f]{13})/(?P<page_number>[1-9][0-9]*)/?$"
)
RANGE_LABEL = re.compile(r"^(?P<start>[1-9][0-9]*)-(?P<end>[1-9][0-9]*)$")
POSITIVE_PRICE = re.compile(r"^[1-9][0-9]{0,15}$")

WORK_URL = "https://championcross.jp/series/{work_id}"
RANGE_SELECTOR = ".series-eplist-wrap a.series-sort-link"
LISTING_SELECTOR = ".series-eplist-wrap"
NAVIGATION_TIMEOUT_MS = 20_000
DOM_TIMEOUT_MS = 12_000
OBSERVATION_TIMEOUT_SECONDS = 12
RANGE_PACING_MS = 3_000
MAX_RANGE_PAGES = 100
RANGE_PAGE_SIZE = 30
MAX_LISTING_ROWS = MAX_RANGE_PAGES * RANGE_PAGE_SIZE
MAX_NATIVE_SECONDS = 15 * 24 * 60 * 60
MAX_NATIVE_WORK_SECONDS = 72 * 60 * 60
MAX_NATIVE_RESPONSE_BYTES = 256 * 1024
MAX_NATIVE_RESPONSE_NODES = 8_000
MAX_NATIVE_RESPONSE_DEPTH = 48
MAX_NATIVE_REQUESTS_PER_RANGE = 4
NATIVE_AUTH_FRESH_SECONDS = 60
NATIVE_RESPONSE_FLUSH_SECONDS = 0.25
LATEST_LABEL = "最新話から"
STABILITY_INTERVAL_MS = 250
MISSIONS_TELEMETRY_PATH = "/api/missions"
CAMPAIGN_FREE_LABEL = "今なら無料"
MEMBER_FREE_MARKER = "eliMemFreeBadge"
FREE_BADGE_LABELS = {
    "eliFreeBadge": ("無料", CAMPAIGN_FREE_LABEL),
    MEMBER_FREE_MARKER: (CAMPAIGN_FREE_LABEL,),
}


@dataclass(frozen=True, slots=True)
class ChampioncrossRange:
    page_number: int
    start_position: int
    end_position: int
    url: str
    path: str

    @property
    def label(self) -> str:
        return f"{self.start_position}-{self.end_position}"


@dataclass(frozen=True, slots=True)
class ChampioncrossAccessObservation:
    access_mode: str
    raw_labels: tuple[str, ...] = ()
    free_badge_marker: str | None = None
    rental_remaining: timedelta | None = None
    rental_marker_present: bool = False
    native_grant: ChampioncrossNativeGrantObservation | None = None


@dataclass(frozen=True, slots=True)
class ChampioncrossNativeGrantObservation:
    state: Literal["positive", "negative", "unknown"]
    expiry: datetime | None = None


@dataclass(frozen=True, slots=True)
class ChampioncrossListingRow:
    episode_id: str
    title: str
    access: ChampioncrossAccessObservation
    global_position: int


@dataclass(frozen=True, slots=True)
class _NativeRequestMetadata:
    kind: Literal["auth", "series"]
    started_at: datetime
    document_url: str
    query_range: tuple[int, int] | None = None
    query_valid: bool = True


@dataclass(frozen=True, slots=True)
class _NativeResponseObservation:
    metadata: _NativeRequestMetadata
    status: int | None
    payload: object | None = None
    account_id: int | None = None
    error: str | None = None


def _championcross_native_account_id(payload: object) -> int | None:
    user = payload.get("user") if isinstance(payload, dict) else None
    if type(user) is int and user > 0:
        return user
    if isinstance(user, dict) and type(user.get("id")) is int and user["id"] > 0:
        return user["id"]
    return None


def _championcross_native_query(
    url: str, *, work_id: str
) -> tuple[bool, tuple[int, int] | None]:
    try:
        pairs = parse_qsl(urlsplit(url).query, keep_blank_values=True, max_num_fields=8)
    except (TypeError, ValueError):
        return False, None
    keys = [key for key, _ in pairs]
    values = {key: value for key, value in pairs}
    if values.get("seriesHash") != work_id:
        return False, None
    if len(pairs) != 3 or len(set(keys)) != 3 or set(keys) != {
        "seriesHash", "episodeFrom", "episodeTo"
    }:
        return True, None
    start_text, end_text = values["episodeFrom"], values["episodeTo"]
    if (
        re.fullmatch(r"[1-9][0-9]{0,6}", start_text) is None
        or re.fullmatch(r"[1-9][0-9]{0,6}", end_text) is None
    ):
        return True, None
    start, end = int(start_text), int(end_text)
    if end < start or end - start >= RANGE_PAGE_SIZE:
        return True, None
    return True, (start, end)


def _championcross_native_rows(
    payload: object, *, target_ids: set[str]
) -> dict[str, list[dict[str, object]]]:
    matches = {episode_id: [] for episode_id in target_ids}
    stack: list[tuple[object, int]] = [(payload, 0)]
    visited = 0
    while stack:
        value, depth = stack.pop()
        visited += 1
        if visited > MAX_NATIVE_RESPONSE_NODES or depth > MAX_NATIVE_RESPONSE_DEPTH:
            raise ValueError("native response exceeded its traversal bound")
        if isinstance(value, dict):
            episode_id = value.get("episodeId")
            if isinstance(episode_id, str) and episode_id in matches:
                matches[episode_id].append(value)
            stack.extend((child, depth + 1) for child in value.values())
        elif isinstance(value, list):
            stack.extend((child, depth + 1) for child in value)
    return matches


def _championcross_native_work_identity(row: dict[str, object], *, work_id: str) -> bool:
    identities: list[object] = [
        row[key] for key in ("seriesHash", "workId", "seriesId") if key in row
    ]
    nested = row.get("series")
    if isinstance(nested, dict) and "id" in nested:
        identities.append(nested["id"])
    return not identities or all(value == work_id for value in identities)


def _championcross_native_grant(
    row: dict[str, object], *, work_id: str, started_at: datetime, now: datetime
) -> ChampioncrossNativeGrantObservation:
    if (
        not _championcross_native_work_identity(row, work_id=work_id)
        or type(row.get("hasAccess")) is not bool
        or not isinstance(row.get("accessType"), str)
        or not row["accessType"]
        or len(row["accessType"]) > 64
    ):
        return ChampioncrossNativeGrantObservation("unknown")
    access_type = row["accessType"]
    has_access = row["hasAccess"]
    timer_present = "timeRemainingInSeconds" in row
    remaining = row.get("timeRemainingInSeconds")
    timer_integer = type(remaining) is int
    if has_access is True and access_type in {"waitAndFree", "purchased"}:
        maximum = MAX_NATIVE_WORK_SECONDS if access_type == "waitAndFree" else MAX_NATIVE_SECONDS
        if not timer_integer or not 0 < remaining <= maximum:
            return ChampioncrossNativeGrantObservation("unknown")
        try:
            expiry = started_at + timedelta(seconds=remaining - 1)
        except OverflowError:
            return ChampioncrossNativeGrantObservation("unknown")
        if expiry <= now:
            return ChampioncrossNativeGrantObservation("unknown")
        return ChampioncrossNativeGrantObservation("positive", expiry)
    recognized_negative = access_type in {"waitAndFree", "paidContent"}
    if has_access is False and recognized_negative and (
        (not timer_present)
        or (timer_integer and remaining == 0)
    ):
        return ChampioncrossNativeGrantObservation("negative")
    return ChampioncrossNativeGrantObservation("unknown")


class _ChampioncrossNativeListingObserver:
    """Join only natural same-Work auth and series responses for one range Page."""

    def __init__(self, page: Page, *, work_id: str, document_url: str) -> None:
        self.page = page
        self.work_id = work_id
        self.document_url = document_url
        self._requests: dict[int, _NativeRequestMetadata] = {}
        self._responses: list[_NativeResponseObservation] = []
        self._tasks: set[asyncio.Task[None]] = set()
        self._inflight_response_metadata: dict[
            asyncio.Task[None], _NativeRequestMetadata
        ] = {}
        self._incomplete_responses: list[_NativeRequestMetadata] = []
        self._request_count = 0
        self._closed = False
        self.overflow = False
        self.ambiguous_series_request = False
        self._request_listener = self._on_request
        self._response_listener = self._on_response
        self._failed_listener = self._on_request_failed
        page.on("request", self._request_listener)
        page.on("response", self._response_listener)
        page.on("requestfailed", self._failed_listener)

    @staticmethod
    def _key(request: Request) -> int:
        return id(getattr(request, "_impl_obj", request))

    def _on_request(self, request: Request) -> None:
        try:
            parsed = urlsplit(request.url)
            if (
                parsed.scheme != "https"
                or parsed.netloc.lower() not in {ALLOWED_HOST, f"{ALLOWED_HOST}:443"}
                or request.method.upper() != "GET"
                or request.is_navigation_request()
                or request.frame != self.page.main_frame
                or request.resource_type not in {"fetch", "xhr"}
                or request.frame.url != self.document_url
            ):
                return
            if parsed.path == "/api/auth/session" and not parsed.query:
                metadata = _NativeRequestMetadata(
                    "auth", datetime.now(UTC), self.document_url
                )
            elif parsed.path == "/api/series/access":
                same_work, query_range = _championcross_native_query(
                    request.url, work_id=self.work_id
                )
                if not same_work:
                    return
                if query_range is None:
                    self.ambiguous_series_request = True
                metadata = _NativeRequestMetadata(
                    "series", datetime.now(UTC), self.document_url,
                    query_range=query_range, query_valid=query_range is not None,
                )
            else:
                return
            self._request_count += 1
            if self._request_count > MAX_NATIVE_REQUESTS_PER_RANGE:
                self.overflow = True
                return
            self._requests[self._key(request)] = metadata
        except (PlaywrightError, TypeError, ValueError):
            self.overflow = True

    def _on_response(self, response: Response) -> None:
        metadata = self._requests.pop(self._key(response.request), None)
        if metadata is None:
            return
        if len(self._tasks) >= MAX_NATIVE_REQUESTS_PER_RANGE:
            self.overflow = True
            return
        task = asyncio.create_task(self._consume(response, metadata))
        self._tasks.add(task)
        self._inflight_response_metadata[task] = metadata

        def completed(done: asyncio.Task[None]) -> None:
            self._tasks.discard(done)
            self._inflight_response_metadata.pop(done, None)

        task.add_done_callback(completed)

    def _on_request_failed(self, request: Request) -> None:
        metadata = self._requests.pop(self._key(request), None)
        if metadata is None:
            return
        self._responses.append(
            _NativeResponseObservation(metadata, None, error="request_failed")
        )

    async def _consume(
        self, response: Response, metadata: _NativeRequestMetadata
    ) -> None:
        if response.url != response.request.url or response.status != 200:
            self._responses.append(
                _NativeResponseObservation(metadata, response.status, error="http_status")
            )
            return
        try:
            body = await asyncio.wait_for(response.body(), timeout=2.0)
            if len(body) > MAX_NATIVE_RESPONSE_BYTES:
                raise ValueError("native response too large")
            payload = json.loads(body)
        except (PlaywrightError, TimeoutError, TypeError, ValueError, UnicodeDecodeError):
            self._responses.append(
                _NativeResponseObservation(metadata, response.status, error="invalid_json")
            )
            return
        if metadata.kind == "auth":
            self._responses.append(
                _NativeResponseObservation(
                    metadata, response.status, account_id=_championcross_native_account_id(payload)
                )
            )
        else:
            self._responses.append(
                _NativeResponseObservation(metadata, response.status, payload=payload)
            )

    async def grants_for_rows(
        self, rows: Sequence[ChampioncrossListingRow]
    ) -> dict[str, ChampioncrossNativeGrantObservation | None]:
        if self._tasks:
            _done, pending = await asyncio.wait(
                tuple(self._tasks), timeout=NATIVE_RESPONSE_FLUSH_SECONDS
            )
            self._incomplete_responses.extend(
                metadata
                for task, metadata in self._inflight_response_metadata.items()
                if task in pending
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
        inflight_responses = (
            *self._inflight_response_metadata.values(),
            *self._incomplete_responses,
        )
        result: dict[str, ChampioncrossNativeGrantObservation | None] = {}
        if self.overflow:
            return {
                row.episode_id: ChampioncrossNativeGrantObservation("unknown")
                for row in rows
            }
        auth_rows = [row for row in self._responses if row.metadata.kind == "auth"]
        auth_ids = {row.account_id for row in auth_rows if row.status == 200 and row.account_id is not None}
        unresolved_auth = any(
            metadata.kind == "auth" for metadata in self._requests.values()
        ) or any(metadata.kind == "auth" for metadata in inflight_responses)
        auth_valid = bool(auth_rows) and len(auth_ids) == 1 and all(
            row.status == 200 and row.account_id is not None for row in auth_rows
        ) and not unresolved_auth
        account_id = next(iter(auth_ids)) if auth_valid else None
        series_rows = [row for row in self._responses if row.metadata.kind == "series"]
        for row in rows:
            relevant_pending = [
                metadata
                for metadata in self._requests.values()
                if metadata.kind == "series"
                and metadata.query_range is not None
                and metadata.query_range[0] <= row.global_position <= metadata.query_range[1]
            ]
            relevant_pending.extend(
                metadata
                for metadata in inflight_responses
                if metadata.kind == "series"
                and metadata.query_range is not None
                and metadata.query_range[0] <= row.global_position <= metadata.query_range[1]
            )
            relevant = [
                item
                for item in series_rows
                if item.metadata.query_range is not None
                and item.metadata.query_range[0] <= row.global_position <= item.metadata.query_range[1]
            ]
            if self.ambiguous_series_request or relevant_pending:
                result[row.episode_id] = ChampioncrossNativeGrantObservation("unknown")
                continue
            if not relevant:
                result[row.episode_id] = None
                continue
            if len(relevant) != 1 or not auth_valid:
                result[row.episode_id] = ChampioncrossNativeGrantObservation("unknown")
                continue
            response = relevant[0]
            metadata = response.metadata
            fresh_auth = any(
                item.status == 200
                and item.account_id == account_id
                and item.metadata.started_at <= metadata.started_at
                and (metadata.started_at - item.metadata.started_at).total_seconds()
                <= NATIVE_AUTH_FRESH_SECONDS
                for item in auth_rows
            )
            if (
                not fresh_auth
                or response.status != 200
                or response.error is not None
                or response.payload is None
            ):
                result[row.episode_id] = ChampioncrossNativeGrantObservation("unknown")
                continue
            try:
                matches = _championcross_native_rows(
                    response.payload, target_ids={row.episode_id}
                )[row.episode_id]
            except (TypeError, ValueError):
                result[row.episode_id] = ChampioncrossNativeGrantObservation("unknown")
                continue
            if len(matches) != 1:
                result[row.episode_id] = ChampioncrossNativeGrantObservation("unknown")
                continue
            native = _championcross_native_grant(
                matches[0], work_id=self.work_id,
                started_at=metadata.started_at, now=datetime.now(UTC),
            )
            if native.state == "negative" and row.access.rental_marker_present:
                native = ChampioncrossNativeGrantObservation("unknown")
            result[row.episode_id] = native
        return result

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for event, listener in (
            ("request", self._request_listener),
            ("response", self._response_listener),
            ("requestfailed", self._failed_listener),
        ):
            try:
                self.page.remove_listener(event, listener)
            except PlaywrightError:
                pass
        for task in tuple(self._tasks):
            if not task.done():
                task.cancel()
        if self._tasks:
            await asyncio.gather(*tuple(self._tasks), return_exceptions=True)
        self._requests.clear()
        self._responses.clear()


def _strict_match(url: str, pattern: re.Pattern[str]) -> re.Match[str] | None:
    if (
        not isinstance(url, str)
        or not url
        or len(url) > 4096
        or re.search(r"[\s\\\x00-\x20\x7f]", url)
        or ";" in url
    ):
        return None
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme.lower() != "https"
        or parsed.hostname != ALLOWED_HOST
        or parsed.netloc not in {ALLOWED_HOST, f"{ALLOWED_HOST}:443"}
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.query
        or parsed.fragment
        or "?" in url
        or "#" in url
    ):
        return None
    return pattern.fullmatch(parsed.path)


def parse_championcross_work_url(url: str) -> str | None:
    match = _strict_match(url, WORK_PATH)
    return match.group("work_id") if match else None


def parse_championcross_episode_url(url: str) -> str | None:
    match = _strict_match(url, EPISODE_PATH)
    return match.group("episode_id") if match else None


def canonical_championcross_work_url(url: str) -> str:
    work_id = parse_championcross_work_url(url)
    if work_id is None:
        raise ValueError("Not a supported Championcross Work URL")
    return WORK_URL.format(work_id=work_id)


def canonical_championcross_episode_url(url: str) -> str:
    episode_id = parse_championcross_episode_url(url)
    if episode_id is None:
        raise ValueError("Not a supported Championcross episode URL")
    return f"https://{ALLOWED_HOST}/episodes/{episode_id}"


def is_known_championcross_missions_telemetry(method: str, url: str) -> bool:
    """Identify the exact observed write-shaped telemetry request to abort."""

    try:
        parsed = urlsplit(url)
        port = parsed.port
    except (TypeError, ValueError):
        return False
    return (
        isinstance(method, str)
        and method.upper() == "POST"
        and parsed.scheme == "https"
        and parsed.hostname == ALLOWED_HOST
        and parsed.netloc in {ALLOWED_HOST, f"{ALLOWED_HOST}:443"}
        and port in (None, 443)
        and parsed.path == MISSIONS_TELEMETRY_PATH
        and not parsed.query
        and not parsed.fragment
        and "?" not in url
        and "#" not in url
    )


def parse_range_map(
    entries: Sequence[dict[str, object]], *, work_id: str
) -> tuple[ChampioncrossRange, ...]:
    """Validate every declared numeric range and its canonical route."""

    if not entries or len(entries) > MAX_RANGE_PAGES + 2:
        raise DiscoveryIncompleteError("Championcross range controls are missing or excessive")
    numeric: list[tuple[str, str, str]] = []
    latest_count = 0
    ellipsis_count = 0
    work_url = WORK_URL.format(work_id=work_id)
    for index, entry in enumerate(entries):
        label, href = entry.get("label"), entry.get("href")
        classes = entry.get("class")
        if not isinstance(label, str) or not isinstance(href, str) or not isinstance(classes, str):
            raise DiscoveryIncompleteError(f"Championcross range control {index} is incomplete")
        if label == LATEST_LABEL:
            if href != f"{work_url}/new":
                raise DiscoveryIncompleteError("Championcross latest control has an unexpected route")
            latest_count += 1
            continue
        if label == "...":
            if (
                href != ""
                or entry.get("raw_href") is not None
                or "series-sort-link" not in classes.split()
            ):
                raise DiscoveryIncompleteError(
                    "Championcross range ellipsis has an unexpected route"
                )
            ellipsis_count += 1
            continue
        numeric.append((label, href, classes))

    if (
        latest_count != 1
        or ellipsis_count > 1
        or not numeric
        or len(numeric) > MAX_RANGE_PAGES
    ):
        raise DiscoveryIncompleteError("Championcross numeric range map is incomplete")
    ranges: list[ChampioncrossRange] = []
    expected_start = 1
    page_size: int | None = None
    for page_number, (label, href, classes) in enumerate(numeric, start=1):
        match = RANGE_LABEL.fullmatch(label)
        if match is None:
            raise DiscoveryIncompleteError("Championcross range label is not numeric")
        start, end = int(match["start"]), int(match["end"])
        expected_path = f"/series/{work_id}/{page_number}"
        route = _strict_match(href, RANGE_PATH)
        selected_alias = (
            href == work_url
            and "mode-current" in classes.split()
        )
        if (
            start != expected_start
            or end < start
            or label != f"{start}-{end}"
            or (route is None and not selected_alias)
            or (route is not None and (
                route.group("work_id") != work_id
                or int(route.group("page_number")) != page_number
                or route.group("page_number") != str(page_number)
                or urlsplit(href).path != expected_path
            ))
        ):
            raise DiscoveryIncompleteError(
                "Championcross ranges are not contiguous and bound to their canonical routes"
            )
        if selected_alias and not (1 <= page_number <= len(numeric)):
            raise DiscoveryIncompleteError("Championcross selected range alias is invalid")
        size = end - start + 1
        if size > RANGE_PAGE_SIZE:
            raise DiscoveryIncompleteError("Championcross range exceeds its bounded size")
        if page_size is None:
            page_size = size
        if page_number < len(numeric) and size != page_size:
            raise DiscoveryIncompleteError("Championcross nonfinal range is not full-sized")
        ranges.append(
            ChampioncrossRange(
                page_number=page_number,
                start_position=start,
                end_position=end,
                url=f"https://{ALLOWED_HOST}{expected_path}",
                path=expected_path,
            )
        )
        expected_start = end + 1
    if expected_start - 1 > MAX_LISTING_ROWS:
        raise DiscoveryIncompleteError("Championcross listing exceeds its row bound")
    return tuple(ranges)


def validate_page_range_map(
    entries: Sequence[dict[str, object]],
    *,
    work_id: str,
    ranges: tuple[ChampioncrossRange, ...],
    selected: ChampioncrossRange,
) -> None:
    """Require the same range map on every declared range document."""

    normalized: list[dict[str, object]] = []
    alias_count = 0
    numeric_index = 0
    ellipsis_count = 0
    for entry in entries:
        label = entry.get("label")
        href = entry.get("href")
        classes = entry.get("class")
        if label == LATEST_LABEL:
            normalized.append(entry)
            continue
        if label == "...":
            if (
                href != ""
                or entry.get("raw_href") is not None
                or not isinstance(classes, str)
                or "series-sort-link" not in classes.split()
            ):
                raise DiscoveryIncompleteError(
                    "Championcross range ellipsis has an unexpected route"
                )
            ellipsis_count += 1
            normalized.append(entry)
            continue
        numeric_index += 1
        expected = ranges[numeric_index - 1] if numeric_index <= len(ranges) else None
        if expected is None or label != expected.label or not isinstance(href, str):
            raise DiscoveryIncompleteError("Championcross range map changed during traversal")
        if href == WORK_URL.format(work_id=work_id):
            if (
                numeric_index != selected.page_number
                or not isinstance(classes, str)
                or "mode-current" not in classes.split()
            ):
                raise DiscoveryIncompleteError("Championcross selected range alias is ambiguous")
            href = expected.url
            alias_count += 1
        normalized.append({"label": label, "href": href, "class": classes})
    if alias_count > 1 or ellipsis_count > 1 or numeric_index != len(ranges):
        raise DiscoveryIncompleteError("Championcross range map is incomplete or ambiguous")
    parsed = parse_range_map(normalized, work_id=work_id)
    if parsed != ranges:
        raise DiscoveryIncompleteError("Championcross range map changed during traversal")


def classify_championcross_access(
    raw: dict[str, object], *, member_row: dict[str, object] | None = None
) -> ChampioncrossAccessObservation:
    """Classify exact public row markers; unresolved labels remain unknown."""

    labels = raw.get("labels")
    access_text = raw.get("access_text")
    free_badges = raw.get("free_badges")
    quota_icons = raw.get("quota_icons")
    paid = raw.get("paid")
    if (
        not isinstance(labels, list)
        or not all(isinstance(label, str) for label in labels)
        or not isinstance(access_text, str)
        or not isinstance(free_badges, list)
        or not isinstance(quota_icons, dict)
        or not isinstance(paid, dict)
    ):
        return ChampioncrossAccessObservation("unknown")
    if (
        raw.get("access_wrapper_shape_valid") is not True
        or raw.get("outside_access_marker_count") != 0
        or raw.get("unknown_access_marker_count") != 0
    ):
        return ChampioncrossAccessObservation("unknown", tuple(labels))
    label_tuple = tuple(labels)
    no_paid = (
        paid.get("root_count") == 0
        and paid.get("item_count") == 0
        and paid.get("all_price_marker_count") == 0
        and paid.get("all_coin_marker_count") == 0
    )
    no_quota = (
        quota_icons.get("eliWfIcon") == 0
        and quota_icons.get("eliIfIcon") == 0
        and raw.get("access_icon_count") == 0
    )

    badge = free_badges[0] if len(free_badges) == 1 else None
    marker = badge.get("marker") if isinstance(badge, dict) else None
    if (
        isinstance(marker, str)
        and access_text in FREE_BADGE_LABELS.get(marker, ())
        and badge == {
            "text": access_text,
            "marker": marker,
            "mode_free": True,
            "tag": "SPAN",
        }
        and raw.get("free_badges_shape_valid") is True
        and label_tuple == (access_text,)
        and no_paid
        and no_quota
    ):
        if marker == MEMBER_FREE_MARKER and (
            member_row is None or any(
                member_row.get(field) != raw.get(field)
                for field in (
                    "labels", "free_badges", "access_text", "access_wrapper_shape_valid",
                    "outside_access_marker_count", "unknown_access_marker_count",
                    "free_badges_shape_valid", "quota_icons", "access_icon_count", "paid",
                )
            )
        ):
            return ChampioncrossAccessObservation("unknown", label_tuple)
        return ChampioncrossAccessObservation("free", label_tuple, marker)

    if (
        len(free_badges) == 0
        and not label_tuple
        and access_text == ""
        and quota_icons == {"eliWfIcon": 1, "eliIfIcon": 1}
        and raw.get("access_icon_count") == 2
        and raw.get("quota_icon_markers_valid") is True
        and no_paid
    ):
        # The public row supplies the access mode. The matched signed-in row
        # can additionally supply a countdown for an existing rental.
        remaining = parse_rental_countdown(member_row.get("rental_countdown")) if member_row else None
        marker = member_row.get("rental_marker_present") is True if member_row else False
        return ChampioncrossAccessObservation(
            "quota", rental_remaining=remaining, rental_marker_present=marker
        )

    price = paid.get("price")
    if (
        not label_tuple
        and access_text == price
        and len(free_badges) == 0
        and no_quota
        and paid.get("root_count") == 1
        and paid.get("item_count") == 1
        and paid.get("price_marker_count") == 1
        and paid.get("coin_marker_count") == 1
        and paid.get("all_price_marker_count") == 1
        and paid.get("all_coin_marker_count") == 1
        and paid.get("tree_shape_valid") is True
        and isinstance(price, str)
        and POSITIVE_PRICE.fullmatch(price) is not None
    ):
        remaining = parse_rental_countdown(member_row.get("rental_countdown")) if member_row else None
        marker = member_row.get("rental_marker_present") is True if member_row else False
        return ChampioncrossAccessObservation(
            "paid", rental_remaining=remaining, rental_marker_present=marker
        )
    return ChampioncrossAccessObservation("unknown", label_tuple)

def _access_profile() -> AccessProfile:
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


class _ChampioncrossRequestGuard:
    """Permit only an exact planned main-document GET on Championcross."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.expected_navigation_url: str | None = None
        self.navigation_violation = False
        self.main_frame_navigation_urls: list[str] = []

    def allow_navigation(self, expected_url: str) -> None:
        self.expected_navigation_url = expected_url

    async def __call__(self, route) -> None:
        request = route.request
        try:
            parsed = urlsplit(request.url)
            frame = request.frame
            main_frame = request.is_navigation_request() and frame == self.page.main_frame
        except (PlaywrightError, ValueError):
            await route.abort()
            self.navigation_violation = True
            return
        method = request.method.upper()
        if parsed.hostname == ALLOWED_HOST and method != "GET":
            if not (
                is_known_championcross_missions_telemetry(method, request.url)
                and not main_frame
            ):
                self.navigation_violation = True
            await route.abort()
            return
        if request.is_navigation_request() and main_frame:
            if method != "GET" or request.url != self.expected_navigation_url:
                self.navigation_violation = True
                await route.abort()
                return
            self.main_frame_navigation_urls.append(request.url)
            response = None
            try:
                response = await _fetch_main_document_response_without_redirect(route)
                if response is None:
                    # Test-only route fallback: the earlier synthetic route owns
                    # the response; production uses route.fetch() below.
                    return
                status = int(response.status)
                if 300 <= status < 400 and status != 304:
                    self.navigation_violation = True
                    await route.abort()
                else:
                    await route.fulfill(response=response)
            except Exception:  # noqa: BLE001 - transport text may expose request details
                self.navigation_violation = True
                await route.abort()
            finally:
                if response is not None:
                    try:
                        await response.dispose()
                    except PlaywrightError:
                        self.navigation_violation = True
            return
        await route.fallback()

    def require_navigation(self, expected_url: str, previous_count: int) -> None:
        if (
            self.navigation_violation
            or len(self.main_frame_navigation_urls) != previous_count + 1
            or self.main_frame_navigation_urls[-1] != expected_url
        ):
            raise DiscoveryIncompleteError(
                "Championcross blocked an unapproved or redirected main-frame navigation"
            )

    def raise_if_failed(self) -> None:
        if self.navigation_violation:
            raise DiscoveryIncompleteError(
                "Championcross blocked an unapproved request or main-frame navigation"
            )


async def _fetch_main_document_response_without_redirect(route):
    return await route.fetch(
        max_redirects=0,
        max_retries=0,
        timeout=NAVIGATION_TIMEOUT_MS,
    )


async def _navigate_document(
    page: Page, guard: _ChampioncrossRequestGuard, expected_url: str
) -> None:
    previous_count = len(guard.main_frame_navigation_urls)
    guard.allow_navigation(expected_url)
    response = await page.goto(
        expected_url,
        wait_until="domcontentloaded",
        timeout=NAVIGATION_TIMEOUT_MS,
    )
    guard.require_navigation(expected_url, previous_count)
    if response is None or response.status != 200 or page.url != expected_url:
        raise DiscoveryIncompleteError(
            "Championcross exact document navigation did not return HTTP 200"
        )


async def _guard_checkpoint(guard: AccessGuard, page: Page) -> None:
    try:
        await asyncio.wait_for(guard.check_page(page), timeout=OBSERVATION_TIMEOUT_SECONDS)
    except AccessStopError as exc:
        raise DiscoveryIncompleteError(
            f"Championcross Discovery stopped by the access guard: {exc.reason}"
        ) from exc
    except TimeoutError as exc:
        raise DiscoveryIncompleteError("Championcross access check timed out") from exc


async def _wait_for_listing(page: Page, guard: AccessGuard) -> None:
    try:
        await page.locator(LISTING_SELECTOR).wait_for(
            state="visible", timeout=DOM_TIMEOUT_MS
        )
        await page.wait_for_function(
            """() => {
              const wrappers = [...document.querySelectorAll('.series-eplist-wrap')];
              const mains = wrappers.length === 1
                ? [...wrappers[0].querySelectorAll('.series-eplist-main')] : [];
              const roots = mains.length === 1
                ? [...mains[0].querySelectorAll(':scope > .series-eplist')] : [];
              const publicRoots = roots.filter(root => !root.classList.contains('mode-user'));
              const userRoots = roots.filter(root => root.classList.contains('mode-user'));
              const defaults = publicRoots.length === 1
                ? [...publicRoots[0].children].filter(node =>
                  node.classList.contains('series-eplist-default') && node.classList.contains('mode-last'))
                : [];
              const publicRoot = publicRoots.length === 1 ? publicRoots[0] : null;
              const publicRect = publicRoot?.getBoundingClientRect();
              const publicStyle = publicRoot ? getComputedStyle(publicRoot) : null;
              const publicVisible = publicRect?.width > 0 && publicRect?.height > 0 &&
                publicStyle.display !== 'none' && publicStyle.visibility !== 'hidden';
              const publicHidden = publicRect?.width === 0 && publicRect?.height === 0 &&
                publicStyle.display === 'none';
              const userRoot = userRoots.length === 1 ? userRoots[0] : null;
              const userRect = userRoot?.getBoundingClientRect();
              const userStyle = userRoot ? getComputedStyle(userRoot) : null;
              const userDefaults = userRoot ? [...userRoot.children].filter(node =>
                node.classList.contains('series-eplist-default') && node.classList.contains('mode-last')) : [];
              const userVisible = userRect?.width > 0 && userRect?.height > 0 &&
                userStyle.display !== 'none' && userStyle.visibility !== 'hidden';
              const settledUserState = userRoots.length === 0
                ? publicVisible
                : userRoots.length === 1 && userRoot.parentElement === mains[0] &&
                  (userRoot.classList.contains('mode-has-eps') && userDefaults.length === 1 &&
                    userVisible && publicHidden ||
                   userRoot.classList.contains('mode-no-user') && userRoot.childElementCount === 0 &&
                    userRect.height === 0 && publicVisible);
              return wrappers.length === 1 && mains.length === 1 &&
                publicRoots.length === 1 && userRoots.length <= 1 && defaults.length === 1 &&
                settledUserState &&
                wrappers[0].querySelectorAll('a.series-sort-link').length > 0;
            }""",
            timeout=DOM_TIMEOUT_MS,
        )
    except (PlaywrightError, PlaywrightTimeoutError) as exc:
        await _guard_checkpoint(guard, page)
        raise DiscoveryIncompleteError(
            "Championcross public Work listing did not become ready"
        ) from exc
    await _guard_checkpoint(guard, page)


async def _read_canonical(page: Page, expected_url: str) -> str:
    try:
        values = await page.locator('link[rel="canonical"]').evaluate_all(
            "els => els.map(el => el.href)"
        )
    except (PlaywrightError, PlaywrightTimeoutError) as exc:
        raise DiscoveryIncompleteError("Championcross canonical URL could not be read") from exc
    if page.url != expected_url or values != [expected_url]:
        raise DiscoveryIncompleteError("Championcross document is not at its exact canonical URL")
    return values[0]


async def _read_work_title(page: Page) -> str:
    try:
        titles = await page.locator(".series-h-title").evaluate_all(
            "els => els.map(el => (el.innerText || '').replace(/\\s+/g, ' ').trim())"
        )
    except (PlaywrightError, PlaywrightTimeoutError) as exc:
        raise DiscoveryIncompleteError("Championcross Work title could not be read") from exc
    if not isinstance(titles, list) or len(titles) != 1 or not titles[0]:
        raise DiscoveryIncompleteError("Championcross Work title is missing or ambiguous")
    return titles[0]


async def _read_range_entries(page: Page) -> list[dict[str, object]]:
    try:
        entries = await page.locator(RANGE_SELECTOR).evaluate_all(
            """anchors => anchors.map(anchor => ({
              label: (anchor.innerText || '').replace(/\\s+/g, ' ').trim(),
              href: anchor.getAttribute('href') === null ? '' : anchor.href,
              raw_href: anchor.getAttribute('href'),
              class: anchor.className
            }))"""
        )
    except (PlaywrightError, PlaywrightTimeoutError) as exc:
        raise DiscoveryIncompleteError("Championcross range controls could not be read") from exc
    if not isinstance(entries, list) or not entries:
        raise DiscoveryIncompleteError("Championcross range controls are missing")
    return entries


async def _read_range_rows(
    page: Page, *, first_position: int
) -> tuple[list[ChampioncrossListingRow], dict[str, object]]:
    script = r"""() => {
      RENTAL_COUNTDOWN_HELPER
      const wrappers = [...document.querySelectorAll('.series-eplist-wrap')];
      const wrapper = wrappers.length === 1 ? wrappers[0] : null;
      const mains = wrapper ? [...wrapper.querySelectorAll('.series-eplist-main')] : [];
      const main = mains.length === 1 ? mains[0] : null;
      const allRoots = [...document.querySelectorAll('.series-eplist')];
      const roots = main ? [...main.querySelectorAll(':scope > .series-eplist')] : [];
      const publicRoots = roots.filter(root => !root.classList.contains('mode-user'));
      const userRoots = roots.filter(root => root.classList.contains('mode-user'));
      const root = publicRoots.length === 1 ? publicRoots[0] : null;
      const defaults = root ? [...root.children].filter(node =>
        node.classList.contains('series-eplist-default')) : [];
      const listing = defaults.length === 1 ? defaults[0] : null;
      const userRoot = userRoots.length === 1 ? userRoots[0] : null;
      const userDefaults = userRoot ? [...userRoot.children].filter(node =>
        node.classList.contains('series-eplist-default')) : [];
      const userListing = userDefaults.length === 1 ? userDefaults[0] : null;
      const readRow = row => {
        const links = [...row.querySelectorAll('a.series-eplist-item-link')];
        const rowChildren = [...row.children];
        // Some Works put a volume-store cell (including empty placeholders)
        // before the episode link. It is metadata, never access evidence.
        const storeCell = rowChildren.length === 2 ? rowChildren[0] : null;
        const rowChildrenValid = links.length === 1 && (
          (rowChildren.length === 1 && rowChildren[0] === links[0]) ||
          (storeCell?.tagName === 'DIV' && storeCell.classList.length === 1 &&
            storeCell.classList.contains('series-eplist-store-item') &&
            rowChildren[1] === links[0]));
        const titles = [...row.querySelectorAll('.series-eplist-item-h-text')];
        const accessWrappers = [...row.querySelectorAll('.series-eplist-item-access')];
        const accessWrapper = accessWrappers.length === 1 ? accessWrappers[0] : null;
        const accessText = accessWrapper
          ? (accessWrapper.textContent || '').replace(/\s+/g, ' ').trim() : '';
        const accessChildren = accessWrapper ? [...accessWrapper.children] : [];
        const accessContent = accessChildren.length === 1 && accessChildren[0].tagName === 'DIV'
          ? accessChildren[0] : null;
        const accessTexts = accessWrapper
          ? [...accessWrapper.querySelectorAll('.series-eplist-item-access-text')] : [];
        const freeBadgeNodes = accessWrapper
          ? [...accessWrapper.querySelectorAll('[data-e2e="eliFreeBadge"], [data-e2e="eliMemFreeBadge"]')] : [];
        const freeBadges = freeBadgeNodes.map(node => ({
          text: (node.textContent || '').replace(/\s+/g, ' ').trim(),
          marker: node.dataset.e2e,
          mode_free: node.classList.length === 2 && node.classList.contains('mode-free') &&
            node.classList.contains('series-eplist-item-access-text'),
          tag: node.tagName
        }));
        const iconNodes = accessWrapper
          ? [...accessWrapper.querySelectorAll('.series-eplist-item-access-icon')] : [];
        const quotaCounts = {
          eliWfIcon: iconNodes.filter(node => node.dataset.e2e === 'eliWfIcon').length,
          eliIfIcon: iconNodes.filter(node => node.dataset.e2e === 'eliIfIcon').length
        };
        const paidRoots = accessWrapper
          ? [...accessWrapper.querySelectorAll('.series-eplist-item-access-paid')] : [];
        const paidItems = accessWrapper ? [...accessWrapper.querySelectorAll(
          '.series-eplist-item-access-paid > span.series-eplist-item-access-paid-item[data-e2e="eliPrice"]')] : [];
        const allPriceMarkers = accessWrapper
          ? [...accessWrapper.querySelectorAll('[data-e2e="eliPrice"]')] : [];
        const allCoinMarkers = accessWrapper
          ? [...accessWrapper.querySelectorAll('[data-e2e="eliCoinIcon"]')] : [];
        const coins = paidItems.flatMap(node => [...node.querySelectorAll(
          ':scope > img[data-e2e="eliCoinIcon"][alt="コイン"]')]);
        const prices = paidItems.map(node => (node.textContent || '').replace(/\s+/g, ' ').trim());
        const knownAccessMarkers = new Set([
          'eliFreeBadge', 'eliMemFreeBadge', 'eliWfIcon', 'eliIfIcon', 'eliPrice', 'eliCoinIcon'
        ]);
        const unknownAccessMarkers = accessWrapper
          ? [...accessWrapper.querySelectorAll('[data-e2e]')].filter(node =>
            !knownAccessMarkers.has(node.dataset.e2e)) : [];
        const accessSignalSelector = [
          '.series-eplist-item-access-text', '.series-eplist-item-access-icon',
          '.series-eplist-item-access-paid', '[data-e2e="eliFreeBadge"]', '[data-e2e="eliMemFreeBadge"]',
          '[data-e2e="eliWfIcon"]', '[data-e2e="eliIfIcon"]',
          '[data-e2e="eliPrice"]', '[data-e2e="eliCoinIcon"]'
        ].join(',');
        const outsideAccessMarkers = [...row.querySelectorAll(accessSignalSelector)]
          .filter(node => !accessWrapper || !accessWrapper.contains(node));
        const freeBadgesShapeValid = !!accessContent && accessContent.children.length === 1 &&
          freeBadgeNodes.length === 1 && freeBadgeNodes[0].parentElement === accessContent &&
          freeBadgeNodes[0].tagName === 'SPAN';
        const quotaIconMarkersValid = !!accessContent && accessContent.children.length === 2 &&
          iconNodes.length === 2 && quotaCounts.eliWfIcon === 1 && quotaCounts.eliIfIcon === 1 &&
          iconNodes.every(node => node.tagName === 'svg' && node.parentElement === accessContent);
        const paidTreeShapeValid = !!accessContent && accessContent.children.length === 1 &&
          paidRoots.length === 1 && paidRoots[0].parentElement === accessContent &&
          paidRoots[0].children.length === 1 && paidItems.length === 1 &&
          paidItems[0].parentElement === paidRoots[0] && paidItems[0].children.length === 1 &&
          coins.length === 1 && coins[0].parentElement === paidItems[0];
        return {
          rowMarker: row.dataset.e2e,
          rowClasses: [...row.classList],
          accessWrapperCount: accessWrappers.length,
          rowChildCount: row.children.length,
          rowChildrenValid,
          linkCount: links.length,
          linkMarker: links.length === 1 ? links[0].dataset.e2e : null,
          linkOwnsAccess: links.length === 1 && accessWrappers.length === 1 &&
            links[0].contains(accessWrappers[0]),
          href: links.length === 1 ? links[0].href : null,
          titleCount: titles.length,
          titleMarker: titles.length === 1 ? titles[0].dataset.e2e : null,
          titleTag: titles.length === 1 ? titles[0].tagName : null,
          title: titles.length === 1 ? (titles[0].textContent || '').replace(/\s+/g, ' ').trim() : null,
          rental_countdown: rowChildrenValid && links.length === 1 &&
            links[0].contains(accessWrapper) ? rentalCountdown(row) : null,
          rental_marker_present: rowChildrenValid && links.length === 1 &&
            links[0].contains(accessWrapper) && row.querySelectorAll('[data-e2e="eliRentStat"]').length > 0,
          labels: accessTexts.map(node => (node.textContent || '').replace(/\s+/g, ' ').trim()),
          free_badges: freeBadges,
          access_text: accessText,
          access_wrapper_shape_valid: accessWrappers.length === 1 && !!accessContent &&
            links.length === 1 && links[0].contains(accessWrapper),
          outside_access_marker_count: outsideAccessMarkers.length,
          unknown_access_marker_count: unknownAccessMarkers.length,
          free_badges_shape_valid: freeBadgesShapeValid,
          quota_icons: quotaCounts,
          access_icon_count: iconNodes.length,
          quota_icon_markers_valid: quotaIconMarkersValid,
          paid: {root_count: paidRoots.length, item_count: paidItems.length,
            price_marker_count: paidItems.filter(node => node.dataset.e2e === 'eliPrice' &&
              node.tagName === 'SPAN').length,
            coin_marker_count: coins.length,
            all_price_marker_count: allPriceMarkers.length,
            all_coin_marker_count: allCoinMarkers.length,
            tree_shape_valid: paidTreeShapeValid,
            price: prices.length === 1 ? prices[0] : null}
        };
      };
      const rootRect = root?.getBoundingClientRect();
      const rootStyle = root ? getComputedStyle(root) : null;
      const userRect = userRoot?.getBoundingClientRect();
      const userStyle = userRoot ? getComputedStyle(userRoot) : null;
      const structuralRows = listing ? [...listing.querySelectorAll('.series-eplist-item')] : [];
      const directRows = listing ? [...listing.children].filter(node =>
        node.classList.contains('series-eplist-item')) : [];
      const markedRows = structuralRows.filter(node => node.dataset.e2e === 'eli');
      const publicRows = structuralRows.map(readRow);
      const isUserIndex = userRoot?.classList.contains('mode-has-eps') === true;
      const allUserStructuralRows = userListing
        ? [...userListing.querySelectorAll('.series-eplist-item')] : [];
      const userStructuralRows = isUserIndex && userListing
        ? allUserStructuralRows : [];
      const userDirectRows = isUserIndex && userListing
        ? [...userListing.children].filter(node => node.classList.contains('series-eplist-item')) : [];
      const userMarkedRows = userStructuralRows.filter(node => node.dataset.e2e === 'eli');
      const mirrorRows = isUserIndex ? userStructuralRows.map(row => {
        const links = [...row.querySelectorAll('a.series-eplist-item-link')];
        const titles = [...row.querySelectorAll('.series-eplist-item-h-text')];
        return {
          rowMarker: row.dataset.e2e,
          rowClass: row.classList.contains('series-eplist-item'),
          linkCount: links.length,
          linkMarker: links.length === 1 ? links[0].dataset.e2e : null,
          href: links.length === 1 ? links[0].href : null,
          titleCount: titles.length,
          titleMarker: titles.length === 1 ? titles[0].dataset.e2e : null,
          title: titles.length === 1 ? (titles[0].textContent || '').replace(/\s+/g, ' ').trim() : null
        };
      }) : [];
      const mirrorShapeReady = userDefaults.length === 1 &&
        userListing.classList.contains('mode-last') && userListing.parentElement === userRoot &&
        userStructuralRows.length > 0 && userStructuralRows.length === userMarkedRows.length &&
        userDirectRows.length === userStructuralRows.length &&
        userDirectRows.every(node => node.dataset.e2e === 'eli') &&
        mirrorRows.every(row => row.rowMarker === 'eli' && row.rowClass && row.linkCount === 1 &&
          row.linkMarker === 'eliLnk' && typeof row.href === 'string' && row.titleCount === 1 &&
          row.titleMarker === 'eliTitle' && typeof row.title === 'string' && row.title.length > 0);
      const mirrorMatches = mirrorShapeReady && publicRows.length === mirrorRows.length &&
        publicRows.every((row, index) => row.href === mirrorRows[index].href &&
          row.title === mirrorRows[index].title);
      const publicVisible = rootRect?.width > 0 && rootRect?.height > 0 &&
        rootStyle.display !== 'none' && rootStyle.visibility !== 'hidden';
      const publicHidden = rootRect?.width === 0 && rootRect?.height === 0 &&
        rootStyle.display === 'none';
      const userVisible = userRect?.width > 0 && userRect?.height > 0 &&
        userStyle.display !== 'none' && userStyle.visibility !== 'hidden';
      const emptyUserMirror = userRoot &&
        userRoot.classList.contains('mode-no-user') && userRoot.childElementCount === 0 &&
        !allUserStructuralRows.length && userRect.height === 0;
      const ownerStateReady = !userRoot
        ? publicVisible
        : (isUserIndex && publicHidden && userVisible && mirrorMatches) ||
          (emptyUserMirror && publicVisible);
      return {
        structureReady: wrappers.length === 1 && mains.length === 1 &&
          allRoots.length === roots.length && publicRoots.length === 1 && userRoots.length <= 1 &&
          roots.length === publicRoots.length + userRoots.length &&
          publicRoots[0].parentElement === main &&
          userRoots.every(node => node.parentElement === main) && ownerStateReady &&
          root.classList.contains('series-eplist') && defaults.length === 1 &&
          listing.classList.contains('mode-last') && listing.parentElement === root &&
          structuralRows.length > 0 &&
          structuralRows.length === markedRows.length && directRows.length === structuralRows.length &&
          directRows.every(node => node.dataset.e2e === 'eli'),
        ownerState: !userRoot ? 'public-visible' : isUserIndex
          ? 'authenticated-public-mirror' : 'empty-user-mirror',
        rows: publicRows,
        memberRows: mirrorMatches ? publicRows.map((row, index) => {
          const userRow = userStructuralRows[index];
          return row.free_badges.some(badge => badge.marker === 'eliMemFreeBadge') ||
            userRow.querySelector('[data-e2e="eliRentStat"]') ? readRow(userRow) : null;
        }) : null
      };
    }""".replace("RENTAL_COUNTDOWN_HELPER", RENTAL_COUNTDOWN_JS)
    try:
        snapshot = await asyncio.wait_for(
            page.evaluate(script), timeout=OBSERVATION_TIMEOUT_SECONDS
        )
    except (PlaywrightError, PlaywrightTimeoutError, TimeoutError) as exc:
        raise DiscoveryIncompleteError("Championcross public rows could not be read") from exc
    if not isinstance(snapshot, dict) or snapshot.get("structureReady") is not True:
        raise DiscoveryIncompleteError("Championcross public listing scope is ambiguous")
    raw_rows = snapshot.get("rows")
    member_rows = snapshot.get("memberRows")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise DiscoveryIncompleteError("Championcross declared range has no public rows")
    if member_rows is not None and (
        not isinstance(member_rows, list)
        or len(member_rows) != len(raw_rows)
        or any(row is not None and not isinstance(row, dict) for row in member_rows)
    ):
        raise DiscoveryIncompleteError("Championcross member access rows are malformed")
    rows: list[ChampioncrossListingRow] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_rows):
        if (
            not isinstance(raw, dict)
            or raw.get("rowMarker") != "eli"
            or not isinstance(raw.get("rowClasses"), list)
            or "series-eplist-item" not in raw["rowClasses"]
            or raw.get("accessWrapperCount") != 1
            or raw.get("rowChildrenValid") is not True
            or raw.get("linkCount") != 1
            or raw.get("linkMarker") != "eliLnk"
            or raw.get("linkOwnsAccess") is not True
            or raw.get("titleCount") != 1
            or raw.get("titleMarker") != "eliTitle"
            or raw.get("titleTag") != "SPAN"
            or not isinstance(raw.get("href"), str)
            or not isinstance(raw.get("title"), str)
            or not raw["title"].strip()
        ):
            raise DiscoveryIncompleteError("Championcross public row is incomplete or ambiguous")
        episode_id = parse_championcross_episode_url(raw["href"])
        if (
            episode_id is None
            or raw["href"] != canonical_championcross_episode_url(raw["href"])
            or episode_id in seen
        ):
            raise DiscoveryIncompleteError("Championcross public row has an invalid or repeated episode URL")
        seen.add(episode_id)
        rows.append(
            ChampioncrossListingRow(
                episode_id=episode_id,
                title=raw["title"].strip(),
                access=classify_championcross_access(
                    raw, member_row=member_rows[index] if member_rows is not None else None
                ),
                global_position=first_position + index,
            )
        )
    return rows, {
        "owner_state": snapshot.get("ownerState"),
        "public_rows": raw_rows,
        "member_rows": member_rows,
    }


def _records_from_rows(
    *, rows_oldest_first: Sequence[ChampioncrossListingRow], work_id: str, work_title: str,
    observed_at: datetime,
    previous_sources: Mapping[str, DiscoverySourceSnapshot] | None = None,
    first_position: int = 1,
) -> list[DiscoveredRecord]:
    if not rows_oldest_first or len(rows_oldest_first) > MAX_LISTING_ROWS:
        raise DiscoveryIncompleteError("Championcross listing is empty or exceeds its row bound")
    ids = [row.episode_id for row in rows_oldest_first]
    positions = [row.global_position for row in rows_oldest_first]
    if (
        type(first_position) is not int
        or first_position < 1
        or len(ids) != len(set(ids))
        or positions != list(range(first_position, first_position + len(rows_oldest_first)))
    ):
        raise DiscoveryIncompleteError("Championcross listing identities or positions are incomplete")
    newest_first = []
    for row in rows_oldest_first:
        external_id = f"{work_id}:{row.episode_id}"
        previous = previous_sources.get(external_id) if previous_sources is not None else None
        expiry, expiry_observed = _grant_fields(
            row.access, previous=previous, observed_at=observed_at
        )
        newest_first.append(DiscoveredRecord(
            item=DiscoveredItem(
                canonical_title=work_title,
                kind="episode",
                order_key=f"{row.global_position:06d}",
                order_label=row.title,
            ),
            source=DiscoveredSource(
                external_id=external_id,
                url=f"https://{ALLOWED_HOST}/episodes/{row.episode_id}",
                access_mode=row.access.access_mode,
                available=True,
                access_checked_at=observed_at,
                access_granted_until=expiry,
                access_granted_until_observed=expiry_observed,
                global_display_position=row.global_position,
            ),
        ))
    return list(reversed(newest_first))


def _grant_fields(
    access: ChampioncrossAccessObservation,
    *,
    previous: DiscoverySourceSnapshot | None,
    observed_at: datetime,
) -> tuple[datetime | None, bool]:
    grant = access.native_grant
    if grant is not None:
        if grant.state == "positive" and grant.expiry is not None:
            return grant.expiry, True
        if grant.state == "negative":
            return None, True
        return None, False
    if not access.rental_marker_present:
        return None, False
    display_expiry = rental_grant_until(observed_at, access.rental_remaining)
    if display_expiry is None:
        return None, False
    previous_expiry = _snapshot_expiry(previous)
    if previous_expiry is not None and previous_expiry > observed_at:
        return previous_expiry, True
    return display_expiry, True


def _record_with_grant_fields(
    record: DiscoveredRecord,
    *,
    access: ChampioncrossAccessObservation,
    previous: DiscoverySourceSnapshot | None,
) -> DiscoveredRecord:
    checked_at = record.source.access_checked_at
    if not isinstance(checked_at, datetime) or checked_at.tzinfo is None:
        return record
    expiry, observed = _grant_fields(
        access, previous=previous, observed_at=checked_at.astimezone(UTC)
    )
    return replace(
        record,
        source=replace(
            record.source,
            access_granted_until=expiry,
            access_granted_until_observed=observed,
        ),
    )


def _snapshot_expiry(
    snapshot: DiscoverySourceSnapshot | None,
) -> datetime | None:
    if snapshot is None:
        return None
    value = snapshot.access_granted_until
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(
                value[:-1] + "+00:00" if value.endswith("Z") else value
            )
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(UTC)


def _apply_discovery_scope(
    records: list[DiscoveredRecord], *, scope: DiscoveryScope | None, work_id: str
) -> list[DiscoveredRecord]:
    if scope is None:
        return records
    if scope.excluded_external_ids:
        raise DiscoveryIncompleteError("Championcross exclusions require a prepared full-list replay")
    if scope.from_url is None and scope.through_url is None:
        raise DiscoveryIncompleteError("Championcross bounded scope has no episode boundary")
    indices: dict[str, int] = {}
    for index, record in enumerate(records):
        indices[record.source.url] = index
    boundaries: dict[str, int] = {}
    for name, value in (("from", scope.from_url), ("through", scope.through_url)):
        if value is None:
            continue
        episode_id = parse_championcross_episode_url(value)
        external_id = f"{work_id}:{episode_id}" if episode_id else ""
        index = indices.get(canonical_championcross_episode_url(value)) if episode_id else None
        if index is None or records[index].source.external_id != external_id:
            raise DiscoveryIncompleteError(
                f"Championcross bounded {name} URL is invalid or outside the Work"
            )
        boundaries[name] = index
    start = boundaries.get("from", 0)
    end = boundaries.get("through", len(records) - 1)
    if start < 0 or end < start:
        raise DiscoveryIncompleteError("Championcross bounded boundaries are missing or reversed")
    return records[start : end + 1]


class ChampioncrossDiscoveryAdapter(DiscoveryAdapter):
    """Validate numeric ranges, reading newest-first for unscoped Incremental."""

    registration_hosts = (ALLOWED_HOST,)
    supports_bounded_discovery = True
    supports_exclusion_only_scope = True
    supports_exclusion_replay = True
    allow_inferred_display_positions = False

    def __init__(self) -> None:
        self._source_snapshots: dict[str, DiscoverySourceSnapshot] = {}
        self._last_access_observations: dict[str, ChampioncrossAccessObservation] = {}
        self._prepared_access_observations: dict[str, ChampioncrossAccessObservation] = {}

    def configure_source_snapshots(
        self,
        target: WatchlistTarget,
        snapshots: tuple[DiscoverySourceSnapshot, ...],
    ) -> None:
        work_id = parse_championcross_work_url(target.url)
        if target.site != "championcross" or work_id is None:
            raise DiscoveryIncompleteError("Championcross source snapshots require a canonical Work")
        parsed: dict[str, DiscoverySourceSnapshot] = {}
        for snapshot in snapshots:
            match = re.fullmatch(r"([0-9a-f]{13}):([0-9a-f]{13})", snapshot.external_id)
            if (
                match is None
                or match.group(1) != work_id
                or snapshot.discovery_key != target.key
                or snapshot.external_id in parsed
            ):
                raise DiscoveryIncompleteError("Championcross run-start source snapshots are ambiguous")
            parsed[snapshot.external_id] = snapshot
        self._source_snapshots = parsed

    def resolve_registration_url(self, url: str) -> UrlResolution:
        work_id = parse_championcross_work_url(url)
        if work_id is not None:
            canonical = WORK_URL.format(work_id=work_id)
            return resolved_url(url, canonical, f"championcross-series:{work_id}")
        episode_id = parse_championcross_episode_url(url)
        if episode_id is not None:
            return UrlResolution(
                input_url=url,
                observation_url=canonical_championcross_episode_url(url),
                blockers=("Championcross episode URL requires read-only Work identity confirmation",),
            )
        return UrlResolution(
            input_url=url,
            blockers=("Use a canonical Championcross Work or episode URL",),
        )

    async def observe_registration_metadata(self, page: Page, resolution: UrlResolution) -> UrlResolution:
        from screenshot_crawler.registration.observation import (
            ObservationUnavailable,
            observation_failure,
            observed_title,
            registration_document,
            require_canonical,
        )

        work_url = resolution.discovery_url
        try:
            async with registration_document(page, work_url):
                await require_canonical(page, work_url)
                headings = await page.locator("h1.series-h-title").evaluate_all(
                    """nodes => nodes.map(node => {
                      const heading = node.cloneNode(true);
                      heading.querySelectorAll('.g-hidden').forEach(hidden => hidden.remove());
                      return heading.textContent;
                    })"""
                )
                titles = await page.locator('meta[property="og:title"]').evaluate_all(
                    "nodes => nodes.map(node => node.content)"
                )
                if len(headings) != 1 or len(titles) != 1 or headings[0].split() != titles[0].split():
                    raise ObservationUnavailable("作品見出しと作品名メタデータが一致しません（手動確認可）")
                result = observed_title(resolution, titles[0], work_url)
            return result
        except ObservationUnavailable as exc:
            return observation_failure(resolution, exc)

    async def observe_registration_conversion(self, page, resolution):
        from screenshot_crawler.registration.observation import (
            ObservationRejected,
            ObservationUnavailable,
            observed_title,
            registration_document,
            require_canonical,
        )

        episode_id = parse_championcross_episode_url(resolution.observation_url or "")
        input_episode_id = parse_championcross_episode_url(resolution.input_url)
        if (
            resolution.site != "championcross"
            or episode_id is None
            or episode_id != input_episode_id
        ):
            return resolution.blocked("Championcross episode conversion candidate is inconsistent")
        observation_url = canonical_championcross_episode_url(resolution.observation_url)
        try:
            async with registration_document(page, observation_url):
                await require_canonical(page, observation_url)
                headers = await page.locator("header#xHeader").evaluate_all(
                    """nodes => nodes.map(header => ({
                      workId: header.getAttribute('data-series-hash'),
                      links: [...header.querySelectorAll('a.ep-h-main-h-series')]
                        .map(link => ({href: link.href, text: link.textContent || ''})),
                    }))"""
                )
                if len(headers) != 1:
                    raise ObservationRejected("Championcross Work header is missing or ambiguous")
                header = headers[0]
                work_id = header.get("workId")
                links = header.get("links")
                if not isinstance(work_id, str) or re.fullmatch(r"[0-9a-f]{13}", work_id) is None:
                    raise ObservationRejected("Championcross header Work identity is invalid")
                if not isinstance(links, list) or len(links) != 1:
                    raise ObservationRejected("Championcross canonical Work link is missing or ambiguous")
                link = links[0]
                if not isinstance(link, dict):
                    raise ObservationRejected("Championcross canonical Work link is malformed")
                work_url = WORK_URL.format(work_id=work_id)
                if (
                    not isinstance(link.get("href"), str)
                    or link["href"] != work_url
                    or parse_championcross_work_url(link["href"]) != work_id
                    or not isinstance(link.get("text"), str)
                    or not " ".join(link["text"].split())
                ):
                    raise ObservationRejected("Championcross header Work link disagrees with its identity")
                identity = f"championcross-series:{work_id}"
                now = conversion_now()
                proof = ObservedUrlConversion(
                    input_url=resolution.input_url,
                    site="championcross",
                    observation_url=observation_url,
                    discovery_url=work_url,
                    site_work_identity=identity,
                    selected_external_id=f"{work_id}:{episode_id}",
                    dom_index=0,
                    row_count=1,
                    selection_evidence=(
                        "canonical-episode",
                        "header#xHeader[data-series-hash]",
                        "unique-canonical-Work-link",
                        "nonempty-Work-link-text",
                    ),
                    observed_at=now,
                )
                result = replace(
                    resolution,
                    status="converted",
                    discovery_url=work_url,
                    site_work_identity=identity,
                    conversion_proof=proof,
                    blockers=(),
                    evidence=(
                        *resolution.evidence,
                        f"same-document episode-to-Work identity: {proof.selected_external_id}; {now.isoformat()}",
                    ),
                    warnings=("保存する作品URLと手動の作品名を確認してください",),
                )
                result = observed_title(result, link["text"], observation_url)
            return result
        except (ObservationUnavailable, DiscoveryIncompleteError) as exc:
            return resolution.blocked("Championcross episode-to-Work conversion could not be verified: " + str(exc))

    def validate_registration_conversion(self, resolution) -> bool:
        proof = resolution.conversion_proof
        episode_id = parse_championcross_episode_url(resolution.input_url)
        work_id = parse_championcross_work_url(resolution.discovery_url or "")
        return bool(
            proof
            and episode_id
            and work_id
            and resolution.status == "converted"
            and resolution.site == "championcross"
            and resolution.observation_url == canonical_championcross_episode_url(
                resolution.input_url
            )
            and resolution.discovery_url == WORK_URL.format(work_id=work_id)
            and resolution.site_work_identity == f"championcross-series:{work_id}"
            and proof.input_url == resolution.input_url
            and proof.site == "championcross"
            and proof.observation_url == resolution.observation_url
            and proof.discovery_url == resolution.discovery_url
            and proof.site_work_identity == resolution.site_work_identity
            and proof.selected_external_id == f"{work_id}:{episode_id}"
            and type(proof.dom_index) is int
            and proof.dom_index == 0
            and type(proof.row_count) is int
            and proof.row_count == 1
            and proof.selection_evidence == (
                "canonical-episode",
                "header#xHeader[data-series-hash]",
                "unique-canonical-Work-link",
                "nonempty-Work-link-text",
            )
        )

    async def preview_complete_listing(self, page: Page, target: WatchlistTarget) -> ListingPreview:
        self._prepared_listing_replay = None
        self._prepared_access_observations = {}
        self._source_snapshots = {}
        preview, _records = await self._read_preview_records(page, target)
        return preview

    async def prepare_exclusion_preview(
        self, page: Page, target: WatchlistTarget
    ) -> ListingPreview:
        self._prepared_listing_replay = None
        self._prepared_access_observations = {}
        self._source_snapshots = {}
        preview, records = await self._read_preview_records(page, target)
        self._prepared_listing_replay = PreparedListingReplay.create(
            page, target, preview, records
        )
        self._prepared_access_observations = dict(self._last_access_observations)
        return preview

    async def _read_preview_records(
        self, page: Page, target: WatchlistTarget
    ) -> tuple[ListingPreview, list[DiscoveredRecord]]:
        all_records = await self._read_records(page, target)
        work_id = parse_championcross_work_url(target.url)
        if work_id is None:
            raise DiscoveryIncompleteError("Championcross preview requires a strict Work target")
        preview = record_listing_preview(
            target, f"championcross-work:{work_id}", all_records
        )
        return preview, all_records

    async def _read_records(
        self, page: Page, target: WatchlistTarget, *, incremental: bool = False
    ) -> list[DiscoveredRecord]:
        work_id = parse_championcross_work_url(target.url)
        work_url = WORK_URL.format(work_id=work_id) if work_id else None
        if target.site != "championcross" or work_url is None or target.url != work_url:
            raise DiscoveryIncompleteError(
                "Championcross Discovery requires the canonical Work listing URL"
            )
        assert work_id is not None
        observed_at = datetime.now(UTC)
        work_title, rows = await self._read_listing(page, work_id, incremental=incremental)
        self._last_access_observations = {
            f"{work_id}:{row.episode_id}": row.access for row in rows
        }
        return _records_from_rows(
            rows_oldest_first=rows, work_id=work_id, work_title=work_title,
            observed_at=observed_at, previous_sources=self._source_snapshots,
            first_position=rows[0].global_position if incremental else 1,
        )

    async def find_episode(
        self, page: Page, *, work_id: str, episode_id: str
    ) -> ChampioncrossListingRow:
        """Recheck one exact episode in the canonical listing, stopping at its validated range."""
        _, rows = await self._read_listing(page, work_id, episode_id=episode_id)
        return rows[0]

    async def _read_listing(
        self, page: Page, work_id: str, *, episode_id: str | None = None,
        incremental: bool = False,
    ) -> tuple[str, list[ChampioncrossListingRow]]:
        work_url = WORK_URL.format(work_id=work_id)
        guard = AccessGuard.from_profile(
            site="championcross",
            profile=_access_profile(),
            stop_on_http_403=True,
            stop_on_http_429=True,
            stop_on_challenge=True,
            stop_on_captcha=True,
        )
        request_guard = _ChampioncrossRequestGuard(page)
        await page.route("**/*", request_guard)
        guard.start(page)
        try:
            await _navigate_document(page, request_guard, work_url)
            await _guard_checkpoint(guard, page)
            request_guard.raise_if_failed()
            await _wait_for_listing(page, guard)
            root_snapshot = (
                await _read_canonical(page, work_url),
                await _read_work_title(page),
                await _read_range_entries(page),
            )
            await page.wait_for_timeout(STABILITY_INTERVAL_MS)
            repeated_root_snapshot = (
                await _read_canonical(page, work_url),
                await _read_work_title(page),
                await _read_range_entries(page),
            )
            if repeated_root_snapshot != root_snapshot:
                raise DiscoveryIncompleteError("Championcross Work listing changed while reading")
            work_title = root_snapshot[1]
            ranges = parse_range_map(root_snapshot[2], work_id=work_id)
            await _guard_checkpoint(guard, page)
            request_guard.raise_if_failed()

            rows_oldest_first: list[ChampioncrossListingRow] = []
            seen_ids: set[str] = set()
            known_streak = 0
            for episode_range in reversed(ranges) if incremental else ranges:
                await page.wait_for_timeout(RANGE_PACING_MS)
                await _guard_checkpoint(guard, page)
                request_guard.raise_if_failed()
                native_observer = _ChampioncrossNativeListingObserver(
                    page, work_id=work_id, document_url=episode_range.url
                )
                try:
                    await _navigate_document(page, request_guard, episode_range.url)
                    await _guard_checkpoint(guard, page)
                    await _wait_for_listing(page, guard)

                    async def read_snapshot(episode_range=episode_range):
                        canonical = await _read_canonical(page, episode_range.url)
                        title = await _read_work_title(page)
                        entries = await _read_range_entries(page)
                        validate_page_range_map(
                            entries, work_id=work_id, ranges=ranges, selected=episode_range
                        )
                        page_rows, raw_rows = await _read_range_rows(
                            page,
                            first_position=episode_range.start_position,
                        )
                        return (canonical, title, entries, raw_rows, page_rows), page_rows

                    first_snapshot, page_rows = await read_snapshot()
                    await page.wait_for_timeout(STABILITY_INTERVAL_MS)
                    second_snapshot, _repeated_rows = await read_snapshot()
                    if second_snapshot != first_snapshot or first_snapshot[1] != work_title:
                        raise DiscoveryIncompleteError(
                            "Championcross public range changed while reading"
                        )
                    expected_count = episode_range.end_position - episode_range.start_position + 1
                    if len(page_rows) != expected_count:
                        raise DiscoveryIncompleteError(
                            "Championcross row count disagrees with its declared range"
                        )
                    grants = await native_observer.grants_for_rows(page_rows)
                    page_rows = [
                        replace(row, access=replace(row.access, native_grant=grants[row.episode_id]))
                        for row in page_rows
                    ]
                    for row in page_rows:
                        if row.episode_id in seen_ids:
                            raise DiscoveryIncompleteError(
                                "Championcross ranges overlap or repeat episode IDs"
                            )
                        seen_ids.add(row.episode_id)
                    if incremental:
                        rows_oldest_first[:0] = page_rows
                    else:
                        rows_oldest_first.extend(page_rows)
                    await _guard_checkpoint(guard, page)
                    request_guard.raise_if_failed()
                    if episode_id is not None:
                        for row in page_rows:
                            if row.episode_id == episode_id:
                                return work_title, [row]
                    if incremental:
                        # Match the service boundary before opening another range.
                        # Every ID is unique and scoped to the run-start target.
                        for row in reversed(page_rows):
                            external_id = f"{work_id}:{row.episode_id}"
                            known_streak = (
                                known_streak + 1 if external_id in self._source_snapshots else 0
                            )
                            if known_streak >= INCREMENTAL_KNOWN_STREAK_LIMIT:
                                rows_oldest_first = [
                                    candidate for candidate in rows_oldest_first
                                    if candidate.global_position >= row.global_position
                                ]
                                break
                        if known_streak >= INCREMENTAL_KNOWN_STREAK_LIMIT:
                            break
                finally:
                    await native_observer.close()
            if episode_id is not None:
                raise DiscoveryIncompleteError("Championcross episode is absent from the Work listing")
            first_position = rows_oldest_first[0].global_position if incremental else 1
            if [row.global_position for row in rows_oldest_first] != list(
                range(first_position, ranges[-1].end_position + 1)
            ):
                raise DiscoveryIncompleteError(
                    "Championcross ranges do not cover their declared total"
                )
            await _guard_checkpoint(guard, page)
            request_guard.raise_if_failed()
            return work_title, rows_oldest_first
        except AccessStopError as exc:
            raise DiscoveryIncompleteError(
                f"Championcross Discovery stopped by the access guard: {exc.reason}"
            ) from exc
        except DiscoveryIncompleteError:
            await _guard_checkpoint(guard, page)
            raise
        except (PlaywrightError, PlaywrightTimeoutError, TimeoutError) as exc:
            await _guard_checkpoint(guard, page)
            raise DiscoveryIncompleteError("Championcross full listing did not complete") from exc
        finally:
            try:
                await page.unroute("**/*", request_guard)
            except PlaywrightError:
                pass
            await guard.close()

    async def iter_records(
        self, page: Page, target: WatchlistTarget, mode: DiscoveryMode
    ) -> AsyncIterator[DiscoveredRecord]:
        self.reset_complete_listing_inventory()
        replay = take_exclusion_replay(self, page, target, mode)
        if replay is not None:
            access_observations = self._prepared_access_observations
            self._prepared_access_observations = {}
            for record in replay:
                access = access_observations.get(record.source.external_id)
                previous = self._source_snapshots.get(record.source.external_id)
                yield (
                    _record_with_grant_fields(record, access=access, previous=previous)
                    if access is not None else record
                )
            return
        self._prepared_access_observations = {}
        all_records = await self._read_records(
            page, target, incremental=mode == "incremental" and target.discovery_scope is None,
        )
        work_id = parse_championcross_work_url(target.url)
        if work_id is None:
            raise DiscoveryIncompleteError("Championcross Work identity disappeared")
        records = _apply_discovery_scope(
            all_records, scope=target.discovery_scope, work_id=work_id
        )
        if mode == "full":
            self.capture_complete_listing_inventory(
                target=target,
                all_records=all_records,
                selected_records=records,
                listing_identity=f"championcross-work:{work_id}",
            )
        for record in records:
            yield record


__all__ = [
    "ChampioncrossAccessObservation",
    "ChampioncrossDiscoveryAdapter",
    "ChampioncrossListingRow",
    "ChampioncrossRange",
    "_apply_discovery_scope",
    "_records_from_rows",
    "canonical_championcross_episode_url",
    "canonical_championcross_work_url",
    "classify_championcross_access",
    "is_known_championcross_missions_telemetry",
    "parse_championcross_episode_url",
    "parse_championcross_work_url",
    "parse_range_map",
    "validate_page_range_map",
]
