"""Championcross Premium ticket stock, optional free gacha and exact entry."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import weakref
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page, Request, Response

from screenshot_crawler.core.errors import (
    AccessConsumptionUnconfirmedError,
    AccessResourceUnavailableError,
    AccessStopError,
    UnknownPageStateError,
)
from screenshot_crawler.site_adapters.base import AccessConsumption, AccessResourceResolution
from screenshot_crawler.site_adapters.championcross.access import (
    MAX_SERIES_EPISODE_NUMBER,
    ChampioncrossSeriesQuery,
    _ticket_json_series_response,
    parse_championcross_series_query,
)
from screenshot_crawler.site_adapters.championcross.discovery import (
    ALLOWED_HOST,
    canonical_championcross_episode_url,
    is_known_championcross_missions_telemetry,
    parse_championcross_episode_url,
)

HOME = f"https://{ALLOWED_HOST}/"
GACHA = f"https://{ALLOWED_HOST}/gacha"
RESOLUTION_BUDGET_SECONDS = 65.0
GACHA_SETTLE_SECONDS = 5.0
PREMIUM_OBSERVATION_SECONDS = 8.0
PREMIUM_RECONCILIATION_SECONDS = 5.0
PREMIUM_SECONDS = 15 * 24 * 60 * 60
MAX_WORK_GRANT_SECONDS = 72 * 60 * 60
MAX_RECOVERY_SECONDS = 23 * 60 * 60
MAX_NATIVE_BYTES = 256 * 1024
MAX_NATIVE_NODES = 8_000
MAX_OBSERVATIONS = 64
EXTERNAL_ID_PATTERN = re.compile(r"^(?P<work>[0-9a-f]{13}):(?P<episode>[0-9a-f]{13})$")

PREMIUM_CONTROL = (
    '.ep-main-content.mode-charge > .ep-charge > .ep-charge-act '
    '> button[data-e2e="ifRead"]'
)
PREMIUM_CONFIRM = (
    '.ep-main-content.mode-charge > .ep-charge > dialog.dialog[open] '
    '> div.dialog-content-wrap > div.dialog-content > div.dialog-btns '
    '> button[data-e2e="rentConf"]'
)
GACHA_CONTROL = 'a[data-e2e="gachaExecBtn"].gacha-btn.mode-user'
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _RequestInfo:
    kind: Literal["auth", "stock", "gacha", "episode", "series", "checkout"]
    started_at: datetime
    valid: bool
    series_query: ChampioncrossSeriesQuery | None = None


@dataclass(frozen=True, slots=True)
class _Observation:
    kind: str
    started_at: datetime
    status: int | None
    value: dict[str, object] | None
    error: str | None = None
    series_query: ChampioncrossSeriesQuery | None = None
    series_row_count: int | None = None
    series_target_row_count: int | None = None
    series_off_target_count: int | None = None
    series_point_shape_valid: bool | None = None


@dataclass(slots=True)
class _GachaRunState:
    considered: bool = False
    possible_dispatch: bool = False


_GACHA_RUNS: weakref.WeakKeyDictionary[object, _GachaRunState] = weakref.WeakKeyDictionary()


def _positive_integer(value: object, *, maximum: int | None = None) -> bool:
    return (
        type(value) is int
        and value >= 0
        and (maximum is None or value <= maximum)
    )


def _same_episode_snapshot_except_recovery_tick(
    previous: dict[str, object], current: dict[str, object]
) -> bool:
    if previous.keys() != current.keys():
        return False
    previous_recovery = previous.get("recovery")
    current_recovery = current.get("recovery")
    if (
        previous.get("recovery_state") != "valid"
        or current.get("recovery_state") != "valid"
        or type(previous_recovery) is not int
        or type(current_recovery) is not int
        or not 0 < current_recovery <= previous_recovery <= MAX_RECOVERY_SECONDS
    ):
        return False
    return all(
        previous[key] == current[key]
        for key in previous
        if key != "recovery"
    )


def _series_query(query: str, *, work_id: str) -> bool:
    return parse_championcross_series_query(query, expected_work_id=work_id) is not None


def _ticket_checkout(payload: object, episode_id: str) -> bool:
    return (
        type(payload) is dict
        and set(payload) == {"articleIds", "amount", "ticketCount"}
        and payload["articleIds"] == [episode_id]
        and type(payload["amount"]) is int
        and payload["amount"] == 0
        and type(payload["ticketCount"]) is int
        and payload["ticketCount"] == 1
    )


def _is_supported_ticket_content_type(value: object) -> bool:
    if not isinstance(value, str):
        return False
    normalized = value.strip().lower()
    if normalized.split(";", 1)[0].strip() == "application/json":
        return True
    return normalized == "text/plain;charset=utf-8"


def _auth_value(payload: object) -> dict[str, object] | None:
    user = payload.get("user") if isinstance(payload, dict) else None
    if type(user) is int and user > 0:
        return {"user": user}
    return None


def _stock_value(payload: object) -> dict[str, object] | None:
    if not isinstance(payload, dict):
        return None
    count, coins = payload.get("bonusValue"), payload.get("paidCoin")
    if not _positive_integer(count) or not _positive_integer(coins):
        return None
    return {"count": count, "coins": coins}


def _gacha_value(payload: object) -> dict[str, object] | None:
    gacha = payload.get("gacha") if isinstance(payload, dict) else None
    if (
        not isinstance(gacha, dict)
        or type(gacha.get("canRollGacha")) is not bool
        or not _positive_integer(gacha.get("gachaTimes"))
    ):
        return None
    return {"can_roll": gacha["canRollGacha"], "times": gacha["gachaTimes"]}


def _timer(value: object) -> tuple[int | None, Literal["missing", "null", "valid", "malformed"]]:
    if value is _MISSING:
        return None, "missing"
    if value is None:
        return None, "null"
    if _positive_integer(value, maximum=PREMIUM_SECONDS):
        return value, "valid"
    return None, "malformed"


_MISSING = object()


def _episode_value(payload: object, *, episode_id: str, work_id: str) -> dict[str, object] | None:
    episode = payload.get("episode") if isinstance(payload, dict) else None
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
    remaining, remaining_state = _timer(access.get("timeRemainingInSeconds", _MISSING))
    if "waitAndFreeRecoveryTime" not in series:
        recovery, recovery_state = None, "missing"
    else:
        raw_recovery = series.get("waitAndFreeRecoveryTime")
        if _positive_integer(raw_recovery, maximum=MAX_RECOVERY_SECONDS):
            recovery, recovery_state = raw_recovery, "valid"
        else:
            recovery, recovery_state = None, "invalid"
    if "seriesEpisodeNumber" not in episode:
        series_episode_number, series_episode_number_state = None, "missing"
    else:
        raw_number = episode.get("seriesEpisodeNumber")
        if (
            type(raw_number) is int
            and 1 <= raw_number <= MAX_SERIES_EPISODE_NUMBER
        ):
            series_episode_number, series_episode_number_state = raw_number, "valid"
        else:
            series_episode_number, series_episode_number_state = None, "invalid"
    return {
        "episode_id": episode_id,
        "work_id": work_id,
        "access": has_access,
        "type": access_type,
        "disabled": disabled,
        "remaining": remaining,
        "remaining_state": remaining_state,
        "recovery": recovery,
        "recovery_state": recovery_state,
        "series_episode_number": series_episode_number,
        "series_episode_number_state": series_episode_number_state,
    }


def _series_value(
    payload: object,
    *,
    episode_id: str,
    work_id: str,
    query: ChampioncrossSeriesQuery | None,
) -> tuple[dict[str, object] | None, str | None, int | None, int | None, int | None, bool | None]:
    parsed, error, row_count, target_count, off_target_count, point_shape_valid = (
        _ticket_json_series_response(
            payload,
            episode_id=episode_id,
            work_id=work_id,
            query=query,
        )
    )
    if parsed is None:
        return None, error, row_count, target_count, off_target_count, point_shape_valid
    if parsed.remaining_state == "malformed":
        return None, "target_series_row_invalid", row_count, target_count, off_target_count, point_shape_valid
    return (
        {
            "episode_id": episode_id,
            "work_id": work_id,
            "access": parsed.has_access,
            "type": parsed.access_type,
            "remaining": parsed.remaining_seconds,
            "remaining_state": parsed.remaining_state,
        },
        None,
        row_count,
        target_count,
        off_target_count,
        point_shape_valid,
    )


class ChampioncrossPremiumObserver:
    """Bounded request-start observations for stock, identity and purchased grant."""

    def __init__(self, page: Page, *, episode_id: str, work_id: str) -> None:
        self.page = page
        self.episode_id = episode_id
        self.work_id = work_id
        self._requests: dict[Request, _RequestInfo] = {}
        self._observations: dict[str, list[_Observation]] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._completed: set[Request] = set()
        self._changed = asyncio.Event()
        self._pinned_series_query: ChampioncrossSeriesQuery | None = None
        self._pinned_episode_number: int | None = None
        self._initial_target_lookup_attempted = False
        self._closed = False
        self.overflow = False
        self._request_listener = self._on_request
        self._response_listener = self._on_response
        page.on("request", self._request_listener)
        page.on("response", self._response_listener)

    def _on_request(self, request: Request) -> None:
        try:
            parsed = urlsplit(request.url)
            if (
                parsed.scheme != "https"
                or parsed.netloc.lower() not in {ALLOWED_HOST, f"{ALLOWED_HOST}:443"}
                or parsed.username is not None
                or parsed.password is not None
                or parsed.fragment
                or request.is_navigation_request()
                or request.frame != self.page.main_frame
                or request.resource_type not in {"fetch", "xhr"}
            ):
                return
            method = request.method.upper()
            path = parsed.path
            query_free = not parsed.query
            kind: Literal["auth", "stock", "gacha", "episode", "series", "checkout"] | None
            series_query: ChampioncrossSeriesQuery | None = None
            if path == "/api/auth/session":
                kind = "auth"
            elif path == "/api/userPoint":
                kind = "stock"
            elif path == "/api/gacha":
                kind = "gacha"
            elif path == f"/api/episodes/{self.episode_id}":
                kind = "episode"
            elif path.startswith("/api/episodes/"):
                return
            elif path == "/api/series/access":
                kind = "series"
                series_query = parse_championcross_series_query(
                    parsed.query, expected_work_id=self.work_id
                )
            elif path == "/api/checkout/rental":
                kind = "checkout"
            else:
                return
            expected_method = "POST" if kind == "checkout" else "GET"
            valid = query_free if kind != "series" else series_query is not None
            valid = valid and method == expected_method
            if kind == "episode":
                valid = valid and path == f"/api/episodes/{self.episode_id}"
            if kind == "checkout":
                try:
                    valid = (
                        valid
                        and _is_supported_ticket_content_type(
                            request.headers.get("content-type")
                        )
                        and _ticket_checkout(request.post_data_json, self.episode_id)
                    )
                except (PlaywrightError, TypeError, ValueError):
                    valid = False
            if kind == "gacha":
                valid = query_free and method in {"GET", "POST"}
                if method == "POST":
                    valid = valid and request.post_data in {None, ""}
            if len(self._requests) >= MAX_OBSERVATIONS:
                self.overflow = True
                self._changed.set()
                return
            self._requests[request] = _RequestInfo(
                kind,
                datetime.now(UTC),
                valid,
                series_query=series_query,
            )
            self._changed.set()
        except (PlaywrightError, TypeError, ValueError):
            self.overflow = True
            self._changed.set()

    def note_checkout_dispatch(self, request: Request, started_at: datetime) -> None:
        info = self._requests.get(request)
        if info is None or info.kind != "checkout" or not info.valid:
            self.overflow = True
            return
        self._requests[request] = _RequestInfo("checkout", started_at, True)

    def _on_response(self, response: Response) -> None:
        request = response.request
        info = self._requests.get(request)
        if info is None:
            return
        if len(self._tasks) >= MAX_OBSERVATIONS:
            self.overflow = True
            self._changed.set()
            return
        task = asyncio.create_task(self._capture(response, info))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _capture(self, response: Response, info: _RequestInfo) -> None:
        value: dict[str, object] | None = None
        error: str | None = None
        row_count = target_count = off_target_count = None
        point_shape_valid = None
        try:
            if response.status == 200 and response.url == response.request.url and info.valid:
                if info.kind == "checkout":
                    value = {"status": response.status}
                else:
                    body = await asyncio.wait_for(response.body(), timeout=2.0)
                    if len(body) > MAX_NATIVE_BYTES:
                        raise ValueError("native_response_too_large")
                    payload = json.loads(body)
                    if info.kind == "auth":
                        value = _auth_value(payload)
                    elif info.kind == "stock":
                        value = _stock_value(payload)
                    elif info.kind == "gacha":
                        value = _gacha_value(payload)
                    elif info.kind == "episode":
                        value = _episode_value(
                            payload, episode_id=self.episode_id, work_id=self.work_id
                        )
                    elif info.kind == "series":
                        (
                            value,
                            error,
                            row_count,
                            target_count,
                            off_target_count,
                            point_shape_valid,
                        ) = _series_value(
                            payload,
                            episode_id=self.episode_id,
                            work_id=self.work_id,
                            query=info.series_query,
                        )
                    if value is None and error is None:
                        error = "native_shape_or_identity_invalid"
            else:
                error = "request_or_response_invalid"
        except (PlaywrightError, TimeoutError, ValueError, TypeError, UnicodeDecodeError):
            error = "native_response_unreadable"
        if not info.valid:
            error = "request_identity_invalid"
        self._append(
            _Observation(
                info.kind,
                info.started_at,
                response.status,
                value,
                error,
                series_query=info.series_query,
                series_row_count=row_count,
                series_target_row_count=target_count,
                series_off_target_count=off_target_count,
                series_point_shape_valid=point_shape_valid,
            )
        )
        self._completed.add(response.request)

    def _append(self, observation: _Observation) -> None:
        if self._closed:
            return
        rows = self._observations.setdefault(observation.kind, [])
        if len(rows) >= MAX_OBSERVATIONS:
            self.overflow = True
            return
        rows.append(observation)
        self._changed.set()

    def latest(self, kind: str, *, after: datetime | None = None) -> _Observation | None:
        if self.overflow:
            raise UnknownPageStateError("Championcross Premium observer exceeded its bound")
        if kind == "series":
            episode = self.latest("episode")
            current = episode.value if episode is not None else None
            if current is None and any(
                info.kind == "episode" and request not in self._completed
                for request, info in self._requests.items()
            ):
                return None
            number = (
                current.get("series_episode_number")
                if current is not None
                and current.get("series_episode_number_state") == "valid"
                else None
            )
            if self._pinned_series_query is not None and (
                self._pinned_episode_number is not None
                and (type(number) is not int or number != self._pinned_episode_number)
                or type(number) is int
                and self._pinned_episode_number is None
                and not self._pinned_series_query.covers(number)
            ):
                raise UnknownPageStateError(
                    "Championcross Premium pinned episode number changed"
                )
            rows = []
            for row in self._observations.get("series", ()):
                query = row.series_query
                if after is not None and row.started_at <= after:
                    continue
                if query is None or query.work_id != self.work_id:
                    continue
                neutral_partial = (
                    row.error == "target_series_row_missing"
                    and not query.point_lookup
                    and query != self._pinned_series_query
                    and row.series_target_row_count == 0
                    and type(number) is int
                    and not query.covers(number)
                )
                if neutral_partial:
                    continue
                target_row = row.value is not None and row.value.get("episode_id") == self.episode_id
                targets_pin = query == self._pinned_series_query
                covers_number = type(number) is int and query.covers(number)
                has_target = row.series_target_row_count is not None and row.series_target_row_count > 0
                if (
                    target_row
                    or targets_pin
                    or covers_number
                    or has_target
                    or row.error is not None and not neutral_partial
                ):
                    rows.append(row)
            pending = any(
                info.kind == "series"
                and request not in self._completed
                and info.series_query is not None
                and (
                    info.series_query == self._pinned_series_query
                    or type(number) is not int
                    or type(number) is int and info.series_query.covers(number)
                )
                for request, info in self._requests.items()
            )
        else:
            rows = [
                row for row in self._observations.get(kind, ())
                if after is None or row.started_at > after
            ]
            pending = any(
                info.kind == kind
                and started >= max((row.started_at for row in rows), default=datetime.min.replace(tzinfo=UTC))
                and request not in self._completed
                for request, info in self._requests.items()
                for started in (info.started_at,)
            )
        if not rows:
            return None
        latest_at = max(row.started_at for row in rows)
        latest = [row for row in rows if row.started_at == latest_at]
        if len(latest) != 1:
            raise UnknownPageStateError("Championcross Premium native observations conflict")
        if pending:
            return None
        row = latest[0]
        if kind == "series" and row.status in {403, 429}:
            raise AccessStopError(
                reason="premium_series_access_http_status",
                site="championcross",
                url=f"https://{ALLOWED_HOST}/api/series/access",
                status=row.status,
            )
        if row.error is not None:
            if kind == "checkout" and row.status in {403, 429}:
                return row
            raise UnknownPageStateError(
                f"Championcross Premium native state is invalid ({kind})"
            )
        return row

    def latest_pinned_series(
        self, *, after: datetime | None = None
    ) -> _Observation | None:
        query = self._pinned_series_query
        if query is None or query.work_id != self.work_id:
            return None
        rows = [
            row
            for row in self._observations.get("series", ())
            if row.series_query == query
            and (after is None or row.started_at > after)
        ]
        if not rows:
            return None
        latest_at = max(row.started_at for row in rows)
        if any(
            info.kind == "series"
            and request not in self._completed
            and (after is None or info.started_at > after)
            for request, info in self._requests.items()
        ):
            return None
        latest = [row for row in rows if row.started_at == latest_at]
        if len(latest) != 1:
            raise UnknownPageStateError("Championcross Premium pinned series observations conflict")
        row = latest[0]
        if row.status in {403, 429}:
            raise AccessStopError(
                reason="premium_series_access_http_status",
                site="championcross",
                url=f"https://{ALLOWED_HOST}/api/series/access",
                status=row.status,
            )
        if row.error is not None or row.value is None:
            raise UnknownPageStateError("Championcross Premium pinned series response is invalid")
        return row

    def assert_pinned_episode_identity(self) -> None:
        query = self._pinned_series_query
        if query is None:
            return
        observation = self.latest("episode")
        episode = observation.value if observation is not None else None
        if episode is None:
            return
        number = episode.get("series_episode_number")
        number_state = episode.get("series_episode_number_state")
        if self._pinned_episode_number is not None and (
            number_state != "valid"
            or type(number) is not int
            or number != self._pinned_episode_number
        ):
            raise UnknownPageStateError(
                "Championcross Premium native episode number conflicts with pinned series query"
            )
        if (
            self._pinned_episode_number is None
            and number_state == "valid"
            and type(number) is int
            and not query.covers(number)
        ):
            raise UnknownPageStateError(
                "Championcross Premium pinned series query excludes native episode"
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
        pinned_value = pinned.value if pinned is not None else None
        episode = self.latest("episode")
        current = episode.value if episode is not None else None
        episode_identity_pending = any(
            info.kind == "episode"
            and info.valid is True
            and request not in self._completed
            and (after is None or info.started_at > after)
            for request, info in self._requests.items()
        )
        number = (
            current.get("series_episode_number")
            if current is not None
            and current.get("series_episode_number_state") == "valid"
            else None
        )
        neutral_partial_number = number if type(number) is int else None
        if (
            current is None
            and episode_identity_pending
            and self._pinned_episode_number is not None
        ):
            completed_episodes = self._observations.get("episode", ())
            latest_completed_at = max(
                (row.started_at for row in completed_episodes), default=None
            )
            latest_completed = [
                row for row in completed_episodes
                if row.started_at == latest_completed_at
            ]
            if (
                len(latest_completed) == 1
                and latest_completed[0].status == 200
                and latest_completed[0].error is None
                and latest_completed[0].value is not None
                and latest_completed[0].value.get("episode_id") == self.episode_id
                and latest_completed[0].value.get("work_id") == self.work_id
                and latest_completed[0].value.get("series_episode_number_state") == "valid"
                and latest_completed[0].value.get("series_episode_number")
                == self._pinned_episode_number
            ):
                # The prior index classifies only an out-of-range partial response;
                # the pending episode response remains required for current proof.
                neutral_partial_number = self._pinned_episode_number
        for row in self._observations.get("series", ()):
            query = row.series_query
            if (
                query is None
                or query.work_id != self.work_id
                or after is not None
                and row.started_at <= after
            ):
                continue
            neutral_partial = (
                row.status == 200
                and row.error == "target_series_row_missing"
                and not query.point_lookup
                and query != self._pinned_series_query
                and row.series_target_row_count == 0
                and type(neutral_partial_number) is int
                and not query.covers(neutral_partial_number)
            )
            if neutral_partial:
                continue
            if row.status in {403, 429}:
                raise AccessStopError(
                    reason="premium_series_access_http_status",
                    site="championcross",
                    url=f"https://{ALLOWED_HOST}/api/series/access",
                    status=row.status,
                )
            if row.error is not None or row.value is None:
                raise UnknownPageStateError(
                    "Championcross Premium target series observation is invalid"
                )
            if (
                row.value is not None
                and query != self._pinned_series_query
                and type(number) is int
                and not query.covers(number)
            ):
                raise UnknownPageStateError(
                    "Championcross Premium target row conflicts with its native series number"
                )
            if (
                pinned is not None
                and row is not pinned
                and row.started_at >= pinned.started_at
                and (
                    query == self._pinned_series_query
                    or type(number) is int and query.covers(number)
                    or row.value is not None
                )
                and pinned_value is not None
            ):
                candidate = row.value
                if (
                    candidate.get("access") != pinned_value.get("access")
                    or candidate.get("type") != pinned_value.get("type")
                ):
                    raise UnknownPageStateError(
                        "Championcross Premium covering series observations conflict with the pinned target"
                    )
                if candidate.get("remaining_state") in {"null", "malformed"}:
                    raise UnknownPageStateError(
                        "Championcross Premium covering series timer conflicts with the pinned target"
                    )
                if candidate.get("remaining_state") == "valid":
                    seconds = candidate.get("remaining")
                    if candidate.get("access") is True:
                        grant_maximum = maximum_remaining_seconds
                        if grant_maximum is None:
                            grant_maximum = {
                                "waitAndFree": MAX_WORK_GRANT_SECONDS,
                                "purchased": PREMIUM_SECONDS,
                            }.get(str(candidate.get("type")))
                        if (
                            not _positive_integer(seconds)
                            or seconds <= 1
                            or grant_maximum is None
                            or seconds > grant_maximum
                        ):
                            raise UnknownPageStateError(
                                "Championcross Premium covering series grant timer is invalid"
                            )
                    elif type(seconds) is not int or seconds != 0:
                        raise UnknownPageStateError(
                            "Championcross Premium denied series row has a positive timer"
                        )
            if require_access and row.value.get("access") is not True:
                raise UnknownPageStateError("Championcross Premium target series access was denied")
            if require_access and (
                expected_access_type is not None
                and row.value.get("type") != expected_access_type
                or row.value.get("remaining_state") in {"null", "malformed"}
                or row.value.get("remaining_state") == "valid"
                and (
                    not _positive_integer(row.value.get("remaining"))
                    or row.value.get("remaining", 0) <= 1
                    or maximum_remaining_seconds is not None
                    and row.value.get("remaining", 0) > maximum_remaining_seconds
                )
            ):
                raise UnknownPageStateError(
                    "Championcross Premium target series type or timer conflicts with its grant"
                )

    async def wait_pinned_series(
        self,
        *,
        after: datetime | None = None,
        timeout: float = PREMIUM_OBSERVATION_SECONDS,
    ) -> _Observation:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.assert_series_observations_safe(after=after)
            row = self.latest_pinned_series(after=after)
            if row is not None:
                return row
            await asyncio.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
        raise UnknownPageStateError("Championcross pinned series state did not arrive")

    async def wait(
        self, kind: str, *, after: datetime | None = None,
        timeout: float = PREMIUM_OBSERVATION_SECONDS,
    ) -> _Observation:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            row = self.latest(kind, after=after)
            if row is not None:
                return row
            await asyncio.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
        raise UnknownPageStateError(
            f"Championcross Premium native state did not arrive ({kind})"
        )

    async def ensure_target_series_access(
        self,
        page: Page,
        *,
        after: datetime | None = None,
        timeout: float = 2.5,
    ) -> _Observation:
        """Bind access proof to a same-Work series response containing this episode."""
        if self.overflow:
            raise UnknownPageStateError("Championcross Premium observer exceeded its bound")
        existing = self.latest("series", after=after)
        if existing is not None and existing.value is not None:
            episode = self.latest("episode", after=after)
            current = episode.value if episode is not None else None
            if current is None:
                raise UnknownPageStateError("Championcross Premium target episode state is missing")
            number = current.get("series_episode_number")
            if self._pinned_series_query is None:
                self._pinned_series_query = existing.series_query
                self._pinned_episode_number = number if type(number) is int else None
            pinned = self.latest_pinned_series(after=after)
            if pinned is not None:
                return pinned

        auth = await self.wait("auth", after=after, timeout=timeout)
        episode = await self.wait("episode", after=after, timeout=timeout)
        current = episode.value
        if (
            auth.value is None
            or type(auth.value.get("user")) is not int
            or auth.value.get("user", 0) <= 0
            or current is None
            or current.get("episode_id") != self.episode_id
            or current.get("work_id") != self.work_id
            or current.get("series_episode_number_state") != "valid"
            or type(current.get("series_episode_number")) is not int
        ):
            raise UnknownPageStateError(
                "Championcross Premium point lookup lacks fresh authenticated target identity"
            )
        number = int(current["series_episode_number"])
        if (
            self._pinned_episode_number is not None
            and self._pinned_episode_number != number
        ):
            raise UnknownPageStateError("Championcross Premium pinned episode number changed")

        deadline = time.monotonic() + min(timeout, 1.5)
        while time.monotonic() < deadline:
            pending_target = any(
                info.kind == "series"
                and request not in self._completed
                and info.series_query is not None
                and (
                    info.series_query == self._pinned_series_query
                    or info.series_query.covers(number)
                )
                for request, info in self._requests.items()
            )
            if not pending_target:
                break
            await asyncio.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
            existing = self.latest("series", after=after)
            if existing is not None and existing.value is not None:
                if self._pinned_series_query is None:
                    self._pinned_series_query = existing.series_query
                    self._pinned_episode_number = number
                pinned = self.latest_pinned_series(after=after)
                if pinned is not None:
                    return pinned
        existing = self.latest("series", after=after)
        if existing is not None and existing.value is not None:
            if self._pinned_series_query is None:
                self._pinned_series_query = existing.series_query
                self._pinned_episode_number = number
            pinned = self.latest_pinned_series(after=after)
            if pinned is not None:
                return pinned

        if self._initial_target_lookup_attempted:
            raise UnknownPageStateError(
                "Championcross Premium target lookup was already attempted without proof"
            )
        if self._pinned_series_query is None:
            self._pinned_series_query = ChampioncrossSeriesQuery(
                self.work_id, number, number
            )
            self._pinned_episode_number = number
        query = self._pinned_series_query
        if query.work_id != self.work_id or not query.covers(number):
            raise UnknownPageStateError("Championcross Premium pinned query excludes its target")
        self._initial_target_lookup_attempted = True
        return await self._fetch_target_series_query(page, query, timeout=timeout)

    async def refresh_pinned_target_series(
        self, page: Page, *, timeout: float = 1.5
    ) -> _Observation:
        query = self._pinned_series_query
        if query is None or query.work_id != self.work_id:
            raise UnknownPageStateError("Championcross Premium pinned series query is unavailable")
        return await self._fetch_target_series_query(page, query, timeout=timeout)

    async def _fetch_target_series_query(
        self,
        page: Page,
        query: ChampioncrossSeriesQuery,
        *,
        timeout: float,
    ) -> _Observation:
        target_url = f"https://{ALLOWED_HOST}/episodes/{self.episode_id}"
        if page is not self.page or page.url != target_url:
            raise UnknownPageStateError("Championcross Premium target lookup Page changed")
        observation_offset = len(self._observations.get("series", ()))
        if any(
            info.kind == "series"
            and info.series_query == query
            and request not in self._completed
            for request, info in self._requests.items()
        ):
            raise UnknownPageStateError("Championcross Premium target query is already pending")
        deadline = time.monotonic() + timeout
        try:
            result = await asyncio.wait_for(
                page.evaluate(
                    """async url => {
                      const response=await fetch(url,{method:'GET',cache:'no-store',redirect:'error'});
                      return {status:response.status};
                    }""",
                    f"/api/series/access?{query.as_query()}",
                ),
                timeout=max(0.0, deadline - time.monotonic()),
            )
        except (PlaywrightError, TimeoutError) as exc:
            raise UnknownPageStateError(
                "Championcross Premium bounded target lookup failed"
            ) from exc
        status = result.get("status") if isinstance(result, dict) else None
        if status in {403, 429}:
            raise AccessStopError(
                reason="premium_series_access_http_status",
                site="championcross",
                url=f"https://{ALLOWED_HOST}/api/series/access",
                status=status,
            )
        if status != 200:
            raise UnknownPageStateError("Championcross Premium target lookup status is unknown")
        while time.monotonic() < deadline:
            if self.overflow:
                raise UnknownPageStateError("Championcross Premium observer exceeded its bound")
            observations = self._observations.get("series", ())[observation_offset:]
            matching = [row for row in observations if row.series_query == query]
            pending = any(
                info.kind == "series"
                and info.series_query == query
                and request not in self._completed
                for request, info in self._requests.items()
            )
            if matching and not pending:
                latest_at = max(row.started_at for row in matching)
                rows = [row for row in matching if row.started_at == latest_at]
                if len(rows) != 1:
                    raise UnknownPageStateError(
                        "Championcross Premium point lookup observations conflict"
                    )
                row = rows[0]
                if (
                    row.status != 200
                    or row.error is not None
                    or row.value is None
                    or query.point_lookup and row.series_point_shape_valid is not True
                ):
                    raise UnknownPageStateError(
                        "Championcross Premium point lookup did not prove one exact target row"
                    )
                return row
            await asyncio.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
        raise UnknownPageStateError("Championcross Premium target lookup response did not arrive")

    def target_state(
        self,
        *,
        after: datetime | None = None,
        require_access: bool = False,
        expected_access_type: str | None = None,
        maximum_remaining_seconds: int | None = None,
    ) -> tuple[_Observation, _Observation, _Observation] | None:
        auth = self.latest("auth", after=after)
        episode = self.latest("episode", after=after)
        self.assert_series_observations_safe(
            after=after,
            require_access=require_access,
            expected_access_type=expected_access_type,
            maximum_remaining_seconds=maximum_remaining_seconds,
        )
        series = self.latest_pinned_series(after=after)
        if auth is None or episode is None or series is None:
            return None
        if auth.value is None or episode.value is None or series.value is None:
            raise UnknownPageStateError("Championcross Premium target proof is incomplete")
        current, row = episode.value, series.value
        if (
            current.get("episode_id") != self.episode_id
            or current.get("work_id") != self.work_id
            or row.get("episode_id") != self.episode_id
            or row.get("work_id") != self.work_id
            or current.get("access") != row.get("access")
            or current.get("type") != row.get("type")
        ):
            raise UnknownPageStateError("Championcross Premium episode and series state conflict")
        return auth, episode, series

    def cap_grant_expiry(
        self,
        expiry: datetime,
        *,
        expected_access_type: str,
        after: datetime | None = None,
    ) -> datetime | None:
        """Apply newer, target-covering native timers without allowing an extension."""
        maximum = (
            MAX_WORK_GRANT_SECONDS
            if expected_access_type == "waitAndFree"
            else PREMIUM_SECONDS
        )
        self.assert_series_observations_safe(
            after=after,
            require_access=True,
            expected_access_type=expected_access_type,
            maximum_remaining_seconds=maximum,
        )
        pinned = self.latest_pinned_series(after=after)
        if pinned is None:
            return None
        number = self._pinned_episode_number
        for row in self._observations.get("series", ()):
            query = row.series_query
            value = row.value
            if (
                query is None
                or query.work_id != self.work_id
                or value is None
                or row is pinned
                or row.started_at < pinned.started_at
                or not (
                    query == self._pinned_series_query
                    or type(number) is int and query.covers(number)
                    or value is not None
                )
                or value.get("remaining_state") != "valid"
            ):
                continue
            remaining = value.get("remaining")
            if (
                value.get("type") != expected_access_type
                or not _positive_integer(remaining, maximum=maximum)
                or remaining <= 1
            ):
                return None
            try:
                expiry = min(expiry, row.started_at + timedelta(seconds=remaining - 1))
            except OverflowError:
                return None
        return expiry if expiry > datetime.now(UTC) else None

    async def refresh(
        self,
        page: Page,
        *,
        include_gacha: bool = False,
        timeout: float = 2.5,
    ) -> None:
        if self._pinned_series_query is None or self._pinned_series_query.work_id != self.work_id:
            raise UnknownPageStateError("Championcross Premium series query is unavailable")
        paths = [
            "/api/auth/session",
            "/api/userPoint",
            f"/api/episodes/{self.episode_id}",
            f"/api/series/access?{self._pinned_series_query.as_query()}",
        ]
        if include_gacha:
            paths.append("/api/gacha")
        try:
            result = await asyncio.wait_for(
                page.evaluate(
                    """async paths => {
                      for (let index = 0; index < paths.length; index++) {
                        const path = paths[index];
                        const response = await fetch(path, {method:'GET', cache:'no-store', redirect:'error'});
                        if (!response.ok) return {ok:false, index, status:response.status};
                      }
                      return {ok:true};
                    }""",
                    paths,
                ),
                timeout=max(0.0, timeout),
            )
        except (PlaywrightError, TimeoutError) as exc:
            raise UnknownPageStateError("Championcross Premium read-only refresh failed") from exc
        if isinstance(result, dict) and result.get("ok") is False:
            status = result.get("status")
            index = result.get("index")
            if type(status) is int and status in {403, 429}:
                path = paths[index] if type(index) is int and 0 <= index < len(paths) else ""
                kind = (
                    "auth" if path == "/api/auth/session"
                    else "stock" if path == "/api/userPoint"
                    else "episode" if path == f"/api/episodes/{self.episode_id}"
                    else "series" if path.startswith("/api/series/access?")
                    else "gacha"
                )
                raise AccessStopError(
                    reason=f"premium_{kind}_http_status",
                    site="championcross",
                    url=f"https://{ALLOWED_HOST}{path.split('?')[0]}",
                    status=status,
                )
            raise UnknownPageStateError(
                "Championcross Premium read-only refresh returned a non-200 response"
            )

    async def refresh_account_stock(self, page: Page) -> None:
        try:
            await asyncio.wait_for(
                page.evaluate(
                    """async () => {
                      for (const path of ['/api/auth/session', '/api/userPoint']) {
                        const response=await fetch(path,{method:'GET',cache:'no-store',redirect:'error'});
                        if (!response.ok) throw new Error('account or stock refresh rejected');
                      }
                    }"""
                ),
                timeout=2.5,
            )
        except (PlaywrightError, TimeoutError) as exc:
            raise UnknownPageStateError("Championcross Premium account/stock refresh failed") from exc

    def close_nowait(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.page.remove_listener("request", self._request_listener)
        self.page.remove_listener("response", self._response_listener)
        for task in self._tasks:
            if not task.done():
                task.cancel()

    async def close(self) -> None:
        tasks = tuple(self._tasks)
        self.close_nowait()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


class ChampioncrossPremiumResolverGuard:
    """Exact resolver navigation and one bodyless gacha dispatch per Context."""

    def __init__(
        self,
        page: Page,
        *,
        work_id: str,
        episode_id: str,
        run_state: _GachaRunState | None,
    ) -> None:
        self.page = page
        self.work_id = work_id
        self.episode_id = episode_id
        self.run_state = run_state
        self._next_navigation_url: str | None = None
        self.target_navigation_started = False
        self.gacha_armed = False
        self.gacha_permit_revoked = False
        self.gacha_dispatched = False
        self.gacha_started_at: datetime | None = None
        self.gacha_dispatch_seen = asyncio.Event()
        self.retry_blocked = False
        self.violation = False
        self.reason: str | None = None

    def allow_next_navigation(self, url: str) -> None:
        parsed = parse_championcross_episode_url(url)
        if url not in {HOME, GACHA} and (
            parsed is None or canonical_championcross_episode_url(url) != url
        ):
            raise UnknownPageStateError("Championcross Premium resolver navigation is not canonical")
        self._next_navigation_url = url

    def arm_gacha(self) -> None:
        if self.run_state is None or self.run_state.possible_dispatch:
            raise UnknownPageStateError("Championcross gacha is already considered for this Context")
        self.run_state.considered = True
        self.run_state.possible_dispatch = True
        self.gacha_armed = True

    def disarm_gacha(self) -> None:
        if self.gacha_armed:
            self.gacha_armed = False
            self.gacha_permit_revoked = True

    async def __call__(self, route) -> None:
        request = route.request
        try:
            parsed = urlsplit(request.url)
            main = request.is_navigation_request() and request.frame == self.page.main_frame
        except (PlaywrightError, ValueError):
            self.violation = True
            self.reason = "request_identity"
            await route.abort()
            return
        if main:
            if (
                request.method.upper() != "GET"
                or request.url != self._next_navigation_url
            ):
                self.violation = True
                self.reason = "unexpected_navigation"
                await route.abort()
                return
            self._next_navigation_url = None
            if request.url == f"https://{ALLOWED_HOST}/episodes/{self.episode_id}":
                self.target_navigation_started = True
            response = None
            try:
                response = await _fetch_resolver_document_response_without_redirect(route)
                if response is None:
                    # Synthetic fixture routes may own the document fallback.
                    return
                if 300 <= int(response.status) < 400 and response.status != 304:
                    self.violation = True
                    self.reason = "redirect"
                    await route.abort()
                else:
                    await route.fulfill(response=response)
            except Exception:  # noqa: BLE001 - fail closed without transport details
                self.violation = True
                self.reason = "main_document_fetch"
                await route.abort()
            finally:
                if response is not None:
                    try:
                        await response.dispose()
                    except PlaywrightError:
                        self.violation = True
            return
        if parsed.scheme != "https" or parsed.netloc.lower() not in {
            ALLOWED_HOST, f"{ALLOWED_HOST}:443"
        }:
            await route.fallback()
            return
        if request.method.upper() == "GET":
            if parsed.path.startswith("/api/episodes/"):
                if not self.target_navigation_started:
                    await route.abort()
                    return
                if parsed.path != f"/api/episodes/{self.episode_id}" or parsed.query:
                    self.violation = True
                    self.reason = "off_target_episode_api"
                    await route.abort()
                    return
            if parsed.path == "/api/series/access":
                if not self.target_navigation_started:
                    await route.abort()
                    return
                if not _series_query(parsed.query, work_id=self.work_id):
                    self.violation = True
                    self.reason = "off_target_series_query"
                    await route.abort()
                    return
            if parsed.path in {"/api/auth/session", "/api/userPoint", "/api/gacha"} and parsed.query:
                self.violation = True
                self.reason = "unexpected_native_query"
                await route.abort()
                return
            await route.fallback()
            return
        if request.method.upper() == "POST" and parsed.path == "/api/gacha":
            if (
                self.gacha_armed
                and not self.gacha_dispatched
                and not parsed.query
                and not parsed.fragment
                and request.resource_type in {"fetch", "xhr"}
                and not request.is_navigation_request()
                and request.frame == self.page.main_frame
                and request.post_data in {None, ""}
            ):
                self.gacha_armed = False
                self.gacha_dispatched = True
                self.gacha_started_at = datetime.now(UTC)
                self.gacha_dispatch_seen.set()
                try:
                    await route.fallback()
                except PlaywrightError:
                    self.violation = True
                    self.reason = "gacha_dispatch_failed"
                    raise
                return
            if self.gacha_permit_revoked and not self.gacha_dispatched:
                await route.abort()
                return
            if self.gacha_dispatched:
                self.retry_blocked = True
            self.violation = True
            self.reason = "unexpected_or_duplicate_gacha_post"
            await route.abort()
            return
        if not (
            is_known_championcross_missions_telemetry(request.method, request.url)
            and not request.is_navigation_request()
        ):
            self.violation = True
            self.reason = "unexpected_write"
        await route.abort()

    def page_target_episode(self) -> str:
        episode = parse_championcross_episode_url(self.page.url)
        return episode[1] if episode is not None else ""

    def raise_if_failed(self) -> None:
        if self.violation:
            raise UnknownPageStateError(
                f"Championcross Premium resolver blocked a request ({self.reason})"
            )


def _run_state(page: Page) -> _GachaRunState | None:
    try:
        context = page.context
        state = _GACHA_RUNS.get(context)
        if state is None:
            state = _GachaRunState()
            _GACHA_RUNS[context] = state
        return state
    except (AttributeError, TypeError):
        return None


async def _fetch_resolver_document_response_without_redirect(route):
    return await route.fetch(max_redirects=0, max_retries=0, timeout=15_000)


def _selection(
    candidates: tuple[object, ...], count: int, *, reason: str | None = None,
    stop_resource_pass: bool = False,
) -> AccessResourceResolution:
    selected = candidates[:count]
    skipped = candidates[count:]
    return AccessResourceResolution(
        selected_source_ids=tuple(candidate.source_id for candidate in selected),
        skipped_source_reasons=tuple(
            (candidate.source_id, reason or "premium_ticket_stock_limit")
            for candidate in skipped
        ),
        stop_resource_pass=stop_resource_pass,
    )


def _candidate_pool(candidates: tuple[object, ...], resource: str) -> tuple[str, str]:
    if not candidates:
        raise UnknownPageStateError("Championcross Premium resolver requires candidates")
    first = candidates[0]
    parsed = parse_championcross_episode_url(getattr(first, "locator", ""))
    if parsed is None or not isinstance(first.work_id, int):
        raise UnknownPageStateError("Championcross Premium candidate pool identity is invalid")
    first_external = EXTERNAL_ID_PATTERN.fullmatch(getattr(first, "external_id", ""))
    if first_external is None or first_external.group("episode") != parsed:
        raise UnknownPageStateError("Championcross Premium candidate pool identity is invalid")
    work_hash = first_external.group("work")
    source_ids: set[int] = set()
    for candidate in candidates:
        locator = getattr(candidate, "locator", None)
        candidate_url = parse_championcross_episode_url(locator) if isinstance(locator, str) else None
        if (
            candidate_url is None
            or canonical_championcross_episode_url(locator) != locator
            or candidate.work_id != first.work_id
            or candidate.site != "championcross"
            or candidate.quota_resource != resource
            or candidate.access_strategy != "quota"
            or candidate.consumes_quota is not True
            or type(candidate.source_id) is not int
            or candidate.source_id in source_ids
        ):
            raise UnknownPageStateError("Championcross Premium candidate pool identity is invalid")
        external = EXTERNAL_ID_PATTERN.fullmatch(candidate.external_id)
        if (
            external is None
            or external.group("work") != work_hash
            or external.group("episode") != candidate_url
        ):
            raise UnknownPageStateError("Championcross Premium candidate pool identity is invalid")
        source_ids.add(candidate.source_id)
    return work_hash, parsed


async def _goto(page: Page, url: str, guard: ChampioncrossPremiumResolverGuard, timeout_ms: int) -> None:
    guard.allow_next_navigation(url)
    response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    if response is None or response.status != 200 or page.url != url:
        raise UnknownPageStateError("Championcross Premium resolver navigation failed")


async def _refresh_stock_and_auth(
    page: Page, observer: ChampioncrossPremiumObserver, *, previous_user: int, after: datetime
) -> tuple[_Observation, _Observation]:
    await observer.refresh_account_stock(page)
    auth = await observer.wait("auth", after=after)
    stock = await observer.wait("stock", after=after)
    if auth.value is None or auth.value.get("user") != previous_user or stock.value is None:
        raise UnknownPageStateError("Championcross Premium account or stock changed unexpectedly")
    return auth, stock


async def _require_same_authenticated_user(
    observer: ChampioncrossPremiumObserver,
    *,
    expected_user: int,
    after: datetime,
    url: str,
) -> _Observation:
    try:
        auth = await observer.wait("auth", after=after)
    except (AccessStopError, asyncio.CancelledError, KeyboardInterrupt):
        raise
    except Exception as exc:
        raise AccessStopError(
            reason="authentication_state_unknown",
            site="championcross",
            url=url,
        ) from exc
    if auth.value is None:
        raise AccessStopError(
            reason="authentication_state_unknown",
            site="championcross",
            url=url,
        )
    if auth.value.get("user") != expected_user:
        raise AccessStopError(
            reason="authentication_account_changed",
            site="championcross",
            url=url,
        )
    return auth


async def _work_ticket_control_is_ready(page: Page, *, episode_id: str, work_id: str) -> bool:
    # Share the exact same-document Work CTA proof used by the regular Work path.
    from screenshot_crawler.site_adapters.championcross.adapter import _WORK_TICKET_CONTROL_SCRIPT

    try:
        return await page.evaluate(
            _WORK_TICKET_CONTROL_SCRIPT,
            {"episodeId": episode_id, "workId": work_id},
        ) is True
    except (PlaywrightError, TypeError):
        return False


async def _premium_ticket_control_is_ready(
    page: Page, *, episode_id: str, work_id: str
) -> bool:
    try:
        return await page.evaluate(
            r'''({episodeId, workId}) => {
              const visible = n => {
                const r=n?.getBoundingClientRect(), s=n?getComputedStyle(n):null;
                return !!r && r.width>0 && r.height>0 && s.display!=='none' &&
                  s.visibility!=='hidden' && Number.parseFloat(s.opacity)>0 &&
                  n.checkVisibility({checkVisibilityCSS:true});
              };
              const url=`https://championcross.jp/episodes/${episodeId}`;
              const canonical=[...document.querySelectorAll('link[rel="canonical"]')];
              const headers=[...document.querySelectorAll('header#xHeader')];
              const links=headers.length===1
                ? [...headers[0].querySelectorAll('a.ep-h-main-h-series')] : [];
              const roots=[...document.querySelectorAll('.ep-main-content.mode-charge')];
              const controls=[...document.querySelectorAll('button[data-e2e="ifRead"]')];
              const dialogs=[...document.querySelectorAll('dialog[open],[role="dialog"],[aria-modal="true"]')]
                .filter(visible);
              if (location.href!==url || canonical.length!==1 || canonical[0].href!==url ||
                  headers.length!==1 || headers[0].getAttribute('data-series-hash')!==workId ||
                  links.length!==1 || links[0].href!==`https://championcross.jp/series/${workId}` ||
                  roots.length!==1 || controls.length!==1 || dialogs.length) return false;
              const button=controls[0], root=roots[0], r=button.getBoundingClientRect();
              const center=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
              const action=button.parentElement;
              const charge=action?.parentElement;
              const buttons=[...(action?.querySelectorAll('button')||[])].filter(visible);
              return visible(button) && root.contains(button) && action?.classList.contains('ep-charge-act') &&
                charge?.classList.contains('ep-charge') &&
                button.classList.contains('ep-charge-act-btn') && button.type==='button' &&
                !button.disabled && button.getAttribute('aria-disabled')!=='true' &&
                !button.hasAttribute('onclick') && !button.closest('form') &&
                !['data-price','data-cost','data-buy-price','formaction'].some(k=>button.hasAttribute(k)) &&
                buttons.every(n=>n===button || n.dataset.e2e==='wfRead' ||
                  n.dataset.e2e==='epBulkRentTrig') &&
                !!center && (center===button || button.contains(center));
            }''',
            {"episodeId": episode_id, "workId": work_id},
        ) is True
    except (PlaywrightError, TypeError):
        return False


async def _prepare_free_gacha(
    page: Page,
    observer: ChampioncrossPremiumObserver,
    guard: ChampioncrossPremiumResolverGuard,
    *,
    initial_user: int,
    timeout_ms: int,
) -> None:
    state = guard.run_state
    if state is None or state.considered:
        return
    state.considered = True
    failure: Exception | None = None
    try:
        gacha_started = datetime.now(UTC)
        await _goto(page, GACHA, guard, timeout_ms)
        await _require_same_authenticated_user(
            observer,
            expected_user=initial_user,
            after=gacha_started,
            url=GACHA,
        )
        gacha = await observer.wait("gacha", after=gacha_started)
        if gacha.value is None:
            raise UnknownPageStateError("Championcross gacha state is invalid")
        if gacha.value.get("can_roll") is not True or gacha.value.get("times") != 0:
            return
        if await page.locator('dialog[open],[role="dialog"],[aria-modal="true"]').count():
            raise UnknownPageStateError("Championcross gacha has an unverified open dialog")
        button = page.locator(GACHA_CONTROL)
        if await button.count() != 1 or not await button.is_visible() or not await button.is_enabled():
            raise UnknownPageStateError("Championcross free gacha control is not unique and actionable")
        exact = await button.evaluate(r'''n => {
          const r=n.getBoundingClientRect(), s=getComputedStyle(n);
          const c=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
          const label=n.innerText.replace(/\s+/g,' ').trim();
          return n.tagName==='A' && n.classList.length===2 && n.classList.contains('gacha-btn') &&
            n.classList.contains('mode-user') && n.dataset.e2e==='gachaExecBtn' &&
            label==='\u30ac\u30c1\u30e3\u3092\u307e\u308f\u3057\u3066 \u30c1\u30b1\u30c3\u30c8\u3092GET! \u3059\u3050\u7121\u6599\u30ac\u30c1\u30e3\u3092\u307e\u308f\u3059' &&
            !n.hasAttribute('aria-disabled') && !n.hasAttribute('disabled') &&
            !n.hasAttribute('formaction') && !n.closest('form') &&
            r.width>0 && r.height>0 && s.visibility!=='hidden' && s.display!=='none' &&
            Number.parseFloat(s.opacity)>0 && n.checkVisibility({checkVisibilityCSS:true}) &&
            !!c && (c===n || n.contains(c));
        }''')
        if not exact:
            raise UnknownPageStateError("Championcross free gacha control changed or is covered")
        guard.arm_gacha()
        click_error: BaseException | None = None
        try:
            await button.click(timeout=2_000, no_wait_after=True)
        except (asyncio.CancelledError, KeyboardInterrupt):
            raise
        except Exception as exc:  # noqa: BLE001 - optional action is never replayed
            click_error = exc
        try:
            await asyncio.wait_for(
                guard.gacha_dispatch_seen.wait(), timeout=min(2.0, timeout_ms / 1000)
            )
        except TimeoutError as exc:
            raise UnknownPageStateError("Championcross gacha dispatch was not observed") from exc
        if click_error is not None:
            raise UnknownPageStateError("Championcross gacha click outcome is uncertain") from click_error
        await asyncio.sleep(GACHA_SETTLE_SECONDS)
        if guard.retry_blocked:
            raise AccessConsumptionUnconfirmedError(
                "Championcross gacha client retry was blocked; no second spin is allowed"
            )
    except (AccessStopError, AccessConsumptionUnconfirmedError, asyncio.CancelledError, KeyboardInterrupt):
        guard.disarm_gacha()
        raise
    except Exception as exc:  # noqa: BLE001 - optional gacha can only recover read-only
        guard.disarm_gacha()
        guard.raise_if_failed()
        failure = exc
    if failure is not None:
        _LOGGER.warning(
            "Championcross optional free gacha preparation failed; recovering read-only (reason=%s)",
            "optional_preparation_failed",
        )
        await _goto(page, HOME, guard, timeout_ms)
    after = datetime.now(UTC)
    await _refresh_stock_and_auth(page, observer, previous_user=initial_user, after=after)


async def resolve_premium_candidates(
    page: Page,
    candidates: tuple[object, ...],
    *,
    timeout_ms: int,
    resource: str = "premium_ticket",
) -> AccessResourceResolution:
    if resource != "premium_ticket":
        raise UnknownPageStateError("Championcross resolver only supports premium_ticket")
    work_id, episode_id = _candidate_pool(candidates, resource)
    observer = ChampioncrossPremiumObserver(page, episode_id=episode_id, work_id=work_id)
    run_state = _run_state(page)
    guard = ChampioncrossPremiumResolverGuard(
        page, work_id=work_id, episode_id=episode_id, run_state=run_state
    )
    await page.route("**/*", guard)
    try:
        async with asyncio.timeout(RESOLUTION_BUDGET_SECONDS):
            await _goto(page, HOME, guard, timeout_ms)
            auth = await observer.wait("auth")
            stock = await observer.wait("stock")
            if auth.value is None or stock.value is None:
                raise UnknownPageStateError("Championcross Premium account or stock is unknown")
            account_id = auth.value["user"]
            await _prepare_free_gacha(
                page,
                observer,
                guard,
                initial_user=account_id,
                timeout_ms=timeout_ms,
            )
            guard.raise_if_failed()
            fresh_at = datetime.now(UTC)
            await observer.refresh_account_stock(page)
            fresh_auth = await observer.wait("auth", after=fresh_at)
            fresh_stock = await observer.wait("stock", after=fresh_at)
            if (
                fresh_auth.value is None
                or fresh_auth.value.get("user") != account_id
                or fresh_stock.value is None
            ):
                raise UnknownPageStateError("Championcross Premium fresh account or stock is unknown")
            count = int(fresh_stock.value["count"])
            if count == 0:
                return _selection(candidates, 0, reason="premium_ticket_exhausted", stop_resource_pass=True)
            target_started = datetime.now(UTC)
            target_url = candidates[0].locator
            await _goto(page, target_url, guard, timeout_ms)
            await _require_same_authenticated_user(
                observer,
                expected_user=account_id,
                after=target_started,
                url=target_url,
            )
            target_stock = await observer.wait("stock", after=target_started)
            if target_stock.value is None or target_stock.value.get("count") != count:
                raise UnknownPageStateError(
                    "Championcross Premium stock changed between resolution and target preflight"
                )
            target = await observer.wait("episode", after=target_started)
            series = await observer.ensure_target_series_access(
                page, after=target_started
            )
            current = target.value
            row = series.value
            if current is None or row is None:
                raise UnknownPageStateError("Championcross Premium target native state is unknown")
            if current.get("access") is True:
                return _selection(candidates, 0, reason="already_accessible")
            if (
                current.get("type") != "waitAndFree"
                or row.get("type") != "waitAndFree"
                or current.get("disabled") is not False
                or current.get("access") is not False
                or row.get("access") is not False
            ):
                raise UnknownPageStateError("Championcross Premium target is not in an exact eligible state")
            recovery_state = current.get("recovery_state")
            recovery = current.get("recovery")
            if recovery_state == "missing" or recovery_state == "valid" and recovery == 0:
                if not await _work_ticket_control_is_ready(
                    page, episode_id=episode_id, work_id=work_id
                ):
                    raise UnknownPageStateError(
                        "Championcross missing or ready Work recovery lacks exact wfRead proof"
                    )
                return _selection(candidates, 0, reason="work_ticket_priority")
            if recovery_state != "valid" or not _positive_integer(recovery, maximum=MAX_RECOVERY_SECONDS) or recovery == 0:
                raise UnknownPageStateError("Championcross Premium Work recovery state is invalid")
            if not await _premium_ticket_control_is_ready(
                page, episode_id=episode_id, work_id=work_id
            ):
                raise UnknownPageStateError(
                    "Championcross Premium target lacks its exact same-document ifRead control"
                )
            return _selection(candidates, min(count, len(candidates)))
    except TimeoutError as exc:
        raise UnknownPageStateError("Championcross Premium resolver exceeded its bounded budget") from exc
    finally:
        guard.disarm_gacha()
        await observer.close()


class ChampioncrossPremiumEntry:
    """Two-step single-ticket UI confirmation and fresh same-account debit proof."""

    def __init__(self, page: Page, *, episode_id: str, work_id: str) -> None:
        self.observer = ChampioncrossPremiumObserver(page, episode_id=episode_id, work_id=work_id)
        self.episode_id = episode_id
        self.work_id = work_id
        self.url = f"https://{ALLOWED_HOST}/episodes/{episode_id}"
        self.clicked = False
        self.confirmation_attempted = False
        self.checkout_started_at: datetime | None = None
        self.consumption = AccessConsumption()
        self._confirmed_at: datetime | None = None
        self._account_id: int | None = None
        self._expiry: datetime | None = None
        self._grant_type: str | None = None
        self._receipt_stock_count: int | None = None
        self._receipt_coin_balance: int | None = None
        self.existing_grant = False

    async def enter(
        self,
        page: Page,
        *,
        guard,
        entry_only: bool,
        read_identity,
        wait_for_viewer,
        on_attempt,
        on_consumption,
        on_existing_grant,
    ) -> None:
        if self.clicked:
            raise AccessConsumptionUnconfirmedError(
                "Championcross Premium entry was already attempted; retry is forbidden"
            )
        if page.url != self.url:
            raise UnknownPageStateError("Championcross Premium target route changed")
        await read_identity(page)
        auth, stock, episode, series = await self._initial_proof(page)
        account_id = int(auth.value["user"])
        native = episode.value
        row = series.value
        if native["access"] is True:
            expiry = self._existing_native_grant_expiry(
                auth=auth, episode=episode, series=series
            )
            expiry = self.observer.cap_grant_expiry(
                expiry,
                expected_access_type=str(native["type"]),
            ) if expiry is not None else None
            if expiry is None:
                raise UnknownPageStateError(
                    "Championcross existing access lacks a positive bounded native grant"
                )
            self._confirmed_at = min(episode.started_at, series.started_at)
            self._account_id = account_id
            self._expiry = expiry
            self._grant_type = str(native["type"])
            self.existing_grant = True
            on_existing_grant(expiry)
            if entry_only:
                raise AccessResourceUnavailableError(
                    "premium_ticket_already_granted"
                )
            await wait_for_viewer(page)
            return
        if stock.value["count"] == 0:
            raise AccessResourceUnavailableError(
                "premium_ticket_exhausted", stop_resource_pass=True
            )
        if (
            native["type"] != "waitAndFree"
            or row["type"] != "waitAndFree"
            or native["access"] is not False
            or row["access"] is not False
            or native["disabled"] is not False
        ):
            raise AccessResourceUnavailableError("premium_ticket_unavailable")
        if native["recovery_state"] == "missing" or native["recovery"] == 0:
            raise AccessResourceUnavailableError("work_ticket_priority")
        if native["recovery_state"] != "valid" or not _positive_integer(
            native["recovery"], maximum=MAX_RECOVERY_SECONDS
        ):
            raise UnknownPageStateError("Championcross Premium recovery state is invalid")
        await self._click_if_read(page)
        # This first click only opens the ticket dialog. It does not dispatch a checkout.
        await self._wait_for_premium_dialog(page)
        await self._recheck_before_confirmation(
            page,
            account_id=account_id,
            stock=stock.value,
            episode=native,
            series=row,
        )
        confirm = await self._confirm_control(page)
        await self._require_exact_premium_dialog(page)
        on_attempt()
        self.confirmation_attempted = True
        guard.arm_premium_ticket_checkout()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + PREMIUM_RECONCILIATION_SECONDS
        guard.clamp_premium_ticket_checkout_deadline(deadline)
        self.clicked = True
        click_error: BaseException | None = None
        try:
            if loop.time() >= deadline:
                raise UnknownPageStateError(
                    "Championcross Premium confirmation missed its reconciliation deadline"
                )
            try:
                await confirm.click(timeout=2_000, no_wait_after=True)
            except (asyncio.CancelledError, KeyboardInterrupt) as exc:
                click_error = exc
            except Exception as exc:  # noqa: BLE001 - confirmation may dispatch once
                click_error = exc

            def commit_receipt(proof: tuple[datetime, datetime, int]) -> None:
                consumed_at, expiry, new_stock = proof
                if self.consumption.consumed:
                    if self._expiry is not None:
                        self._expiry = min(self._expiry, expiry)
                        self.consumption = AccessConsumption(
                            consumed=True,
                            resource="premium_ticket",
                            consumed_at=self.consumption.consumed_at,
                            access_granted_until=self._expiry,
                            stop_resource_pass=self.consumption.stop_resource_pass,
                        )
                    return
                self._confirmed_at = consumed_at
                self._account_id = account_id
                self._expiry = expiry
                self._grant_type = "purchased"
                self._receipt_stock_count = new_stock
                self._receipt_coin_balance = int(stock.value["coins"])
                self.consumption = AccessConsumption(
                    consumed=True,
                    resource="premium_ticket",
                    consumed_at=consumed_at,
                    access_granted_until=expiry,
                    stop_resource_pass=new_stock == 0,
                )
                on_consumption(self.consumption)

            proof, cancellation = await self._reconcile_after_confirmation(
                page=page,
                guard=guard,
                account_id=account_id,
                old_stock=stock.value,
                entry_native=native,
                deadline=deadline,
                commit_receipt=commit_receipt,
            )
            if proof is None:
                if self.consumption.consumed:
                    raise AccessConsumptionUnconfirmedError(
                        "Championcross Premium receipt was preserved, but the same-document Viewer proof failed"
                    )
                if cancellation is not None:
                    raise AccessConsumptionUnconfirmedError(
                        "Championcross Premium outcome is unknown after cancellation; replay is forbidden"
                    ) from cancellation
                if click_error is not None:
                    raise AccessConsumptionUnconfirmedError(
                        "Championcross Premium checkout outcome is unknown; replay is forbidden"
                    ) from click_error
                raise AccessConsumptionUnconfirmedError(
                    "Championcross Premium consumption was not confirmed; replay is forbidden"
                )
            if cancellation is not None:
                raise cancellation
            if isinstance(click_error, (asyncio.CancelledError, KeyboardInterrupt)):
                raise click_error
            if click_error is not None:
                raise AccessConsumptionUnconfirmedError(
                    "Championcross Premium was confirmed after a click error; stopping without retry"
                ) from click_error
            await wait_for_viewer(page)
        finally:
            guard.disarm_premium_ticket_checkout()
            guard.revoke_premium_ticket_checkout()

    @staticmethod
    def _existing_native_grant_expiry(
        *, auth: _Observation, episode: _Observation, series: _Observation
    ) -> datetime | None:
        auth_value, current, row = auth.value, episode.value, series.value
        if auth_value is None or current is None or row is None:
            return None
        if (
            type(auth_value.get("user")) is not int
            or auth_value["user"] <= 0
            or current.get("access") is not True
            or row.get("access") is not True
            or current.get("type") not in {"waitAndFree", "purchased"}
            or row.get("type") != current.get("type")
        ):
            return None
        grant_type = str(current["type"])
        maximum = MAX_WORK_GRANT_SECONDS if grant_type == "waitAndFree" else PREMIUM_SECONDS
        if (
            current.get("remaining_state") != "valid"
            or not _positive_integer(current.get("remaining"), maximum=maximum)
            or current.get("remaining", 0) <= 1
            or row.get("remaining_state") not in {"missing", "valid"}
            or row.get("remaining_state") == "valid"
            and (
                not _positive_integer(row.get("remaining"), maximum=maximum)
                or row.get("remaining", 0) <= 1
            )
            or abs((max(episode.started_at, series.started_at) - auth.started_at).total_seconds())
            > 60
        ):
            return None
        try:
            expiry = episode.started_at + timedelta(seconds=int(current["remaining"]) - 1)
            if row.get("remaining_state") == "valid":
                expiry = min(
                    expiry,
                    series.started_at + timedelta(seconds=int(row["remaining"]) - 1),
                )
        except (OverflowError, TypeError, ValueError):
            return None
        return expiry if expiry > datetime.now(UTC) else None

    async def _initial_proof(self, page: Page):
        auth, stock, episode = await asyncio.gather(
            self.observer.wait("auth"),
            self.observer.wait("stock"),
            self.observer.wait("episode"),
        )
        series = await self.observer.ensure_target_series_access(page)
        if any(row.value is None for row in (auth, stock, episode, series)):
            raise UnknownPageStateError("Championcross Premium initial native proof is incomplete")
        self.observer.assert_series_observations_safe()
        self._check_state_conflict(episode.value, series.value)
        return auth, stock, episode, series

    @staticmethod
    def _check_state_conflict(episode: dict[str, object], series: dict[str, object]) -> None:
        if (
            episode.get("episode_id") != series.get("episode_id")
            or episode.get("work_id") != series.get("work_id")
            or episode.get("access") != series.get("access")
            or episode.get("type") != series.get("type")
        ):
            raise UnknownPageStateError("Championcross Premium episode and series state conflict")

    async def _click_if_read(self, page: Page) -> None:
        nodes = page.locator(PREMIUM_CONTROL)
        if await nodes.count() != 1 or not await nodes.is_visible() or not await nodes.is_enabled():
            raise AccessResourceUnavailableError("premium_ticket_unavailable")
        exact = await nodes.evaluate(r'''n => {
          const norm=v=>(v||'').replace(/\s+/g,' ').trim(), r=n.getBoundingClientRect();
          const s=getComputedStyle(n), c=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
          const roots=[...document.querySelectorAll('.ep-main-content.mode-charge')];
          const dialogs=[...document.querySelectorAll('dialog[open]')];
          return roots.length===1 && roots[0].contains(n) && dialogs.length===0 &&
            n.tagName==='BUTTON' && n.type==='button' && n.dataset.e2e==='ifRead' &&
            !n.disabled && n.getAttribute('aria-disabled')!=='true' &&
            !['data-price','data-cost','data-buy-price','formaction'].some(k=>n.hasAttribute(k)) &&
            !n.hasAttribute('onclick') && !n.closest('form') && r.width>0 && r.height>0 &&
            s.display!=='none' && s.visibility!=='hidden' && Number(s.opacity||'1')>0 &&
            !!c && (c===n || n.contains(c)) && norm(n.innerText).length>0;
        }''')
        if not exact:
            raise AccessResourceUnavailableError("premium_ticket_unavailable")
        await nodes.click(trial=True, timeout=1_000)
        self.clicked = True
        await nodes.click(timeout=2_000, no_wait_after=True)

    async def _wait_for_premium_dialog(self, page: Page) -> None:
        dialog = page.locator(".ep-main-content.mode-charge > .ep-charge > dialog.dialog[open]")
        try:
            await dialog.wait_for(state="visible", timeout=3_000)
        except (PlaywrightError, TimeoutError) as exc:
            raise UnknownPageStateError("Championcross Premium confirmation dialog did not open") from exc
        await self._require_exact_premium_dialog(page)

    async def _require_exact_premium_dialog(self, page: Page) -> None:
        dialog = page.locator(".ep-main-content.mode-charge > .ep-charge > dialog.dialog[open]")
        if (
            await page.locator("dialog[open]").count() != 1
            or await dialog.locator('[data-e2e="rentConf"]').count() != 1
            or await dialog.locator(".dialog-h-price").count() != 1
            or (await dialog.locator(".dialog-h-price").inner_text()).strip() != "1\u679a"
            or await dialog.locator(".dialog-term-term").count() != 1
            or (await dialog.locator(".dialog-term-term").inner_text()).strip() != "15\u65e5\u9593"
        ):
            raise AccessResourceUnavailableError("premium_ticket_unavailable")

    async def _confirm_control(self, page: Page):
        await self._require_exact_premium_dialog(page)
        nodes = page.locator(PREMIUM_CONFIRM)
        if await nodes.count() != 1 or not await nodes.is_visible() or not await nodes.is_enabled():
            raise AccessResourceUnavailableError("premium_ticket_unavailable")
        valid = await nodes.evaluate(r'''n => {
          const r=n.getBoundingClientRect(), s=getComputedStyle(n);
          const c=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
          const d=n.closest('dialog[open]');
          return n.tagName==='BUTTON' && n.type==='button' && n.dataset.e2e==='rentConf' &&
            n.classList.contains('dialog-btn') && n.classList.contains('mode-buy') &&
            d && [...document.querySelectorAll('dialog[open]')].length===1 &&
            r.width>0 && r.height>0 && s.visibility!=='hidden' && s.display!=='none' &&
            !n.disabled && n.getAttribute('aria-disabled')!=='true' &&
            !!c && (c===n || n.contains(c));
        }''')
        if not valid:
            raise AccessResourceUnavailableError("premium_ticket_unavailable")
        await nodes.click(trial=True, timeout=1_000)
        await self._require_exact_premium_dialog(page)
        return nodes

    async def _recheck_before_confirmation(
        self, page: Page, *, account_id: int, stock: dict[str, object],
        episode: dict[str, object], series: dict[str, object],
    ) -> None:
        started = datetime.now(UTC)
        await self.observer.refresh(page)
        auth, current_stock, current_episode, current_series = await asyncio.gather(
            self.observer.wait("auth", after=started),
            self.observer.wait("stock", after=started),
            self.observer.wait("episode", after=started),
            self.observer.wait_pinned_series(after=started),
        )
        self.observer.assert_series_observations_safe(after=started)
        if any(row.value is None for row in (auth, current_stock, current_episode, current_series)):
            raise UnknownPageStateError("Championcross Premium pre-confirmation state is incomplete")
        self._check_state_conflict(current_episode.value, current_series.value)
        if (
            auth.value.get("user") != account_id
            or current_stock.value != stock
            or not _same_episode_snapshot_except_recovery_tick(
                episode, current_episode.value
            )
            or current_series.value != series
            or page.url != self.url
        ):
            raise UnknownPageStateError("Championcross Premium account, stock or target changed before confirmation")

    async def _reconcile_after_confirmation(
        self,
        *,
        page: Page,
        guard,
        account_id: int,
        old_stock: dict[str, object],
        entry_native: dict[str, object],
        deadline: float,
        commit_receipt,
    ) -> tuple[tuple[datetime, datetime, int] | None, asyncio.CancelledError | None]:
        async def run_with_deadline():
            async with asyncio.timeout_at(deadline):
                return await self._reconcile_after_confirmation_bounded(
                    page=page,
                    guard=guard,
                    account_id=account_id,
                    old_stock=old_stock,
                    entry_native=entry_native,
                    deadline=deadline,
                    commit_receipt=commit_receipt,
                )

        task = asyncio.create_task(run_with_deadline())
        cancellation: asyncio.CancelledError | None = None
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError as exc:
                cancellation = cancellation or exc
                current = asyncio.current_task()
                if current is not None:
                    current.uncancel()
            except (AccessStopError, AccessConsumptionUnconfirmedError):
                break
            except Exception:  # noqa: BLE001 - convert any post-dispatch failure to unknown
                break
        try:
            proof, inner_cancellation = task.result()
        except (AccessStopError, AccessConsumptionUnconfirmedError):
            if cancellation is not None and self.consumption.consumed:
                raise cancellation
            raise
        except Exception as exc:
            if cancellation is not None and self.consumption.consumed:
                raise cancellation
            raise AccessConsumptionUnconfirmedError(
                "Championcross Premium post-checkout outcome is unconfirmed; replay is forbidden"
            ) from exc
        return proof, cancellation or inner_cancellation

    async def _reconcile_after_confirmation_bounded(
        self,
        *,
        page: Page,
        guard,
        account_id: int,
        old_stock: dict[str, object],
        entry_native: dict[str, object],
        deadline: float,
        commit_receipt,
    ) -> tuple[tuple[datetime, datetime, int] | None, asyncio.CancelledError | None]:
        loop = asyncio.get_running_loop()
        cancellation: asyncio.CancelledError | None = None
        dispatch_task = asyncio.create_task(guard.premium_ticket_dispatch_seen.wait())
        while not dispatch_task.done():
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            try:
                await asyncio.wait_for(asyncio.shield(dispatch_task), timeout=remaining)
            except asyncio.CancelledError as exc:
                cancellation = cancellation or exc
                current = asyncio.current_task()
                if current is not None:
                    current.uncancel()
            except TimeoutError:
                break
        if not dispatch_task.done():
            dispatch_task.cancel()
            guard.disarm_premium_ticket_checkout()
            try:
                await dispatch_task
            except asyncio.CancelledError:
                pass
            return None, cancellation
        dispatch_task.result()
        started = guard.premium_ticket_started_at
        if started is None:
            return None, cancellation
        refresh_started_at: datetime | None = None
        while loop.time() < deadline:
            guard.raise_if_failed()
            checkout = self.observer.latest("checkout")
            if checkout is not None and checkout.started_at < started:
                checkout = None
            if checkout is not None:
                if checkout.status in {403, 429}:
                    raise AccessStopError(
                        reason="premium_checkout_http_status",
                        site="championcross",
                        url=f"https://{ALLOWED_HOST}/api/checkout/rental",
                        status=checkout.status,
                    )
                if checkout.status != 200:
                    raise AccessConsumptionUnconfirmedError(
                        "Championcross Premium checkout response was not confirmed; replay is forbidden"
                    )
                if refresh_started_at is None:
                    # The served Premium completion path mutates the current
                    # document, but its own refresh does not provide auth,
                    # stock, and the pinned series response. Complete exactly
                    # one bounded native read set on that same Page after the
                    # accepted checkout response. The original entry deadline
                    # still bounds this refresh and all proof collection.
                    self._assert_post_checkout_account_observations_safe(
                        started, account_id=account_id, old_stock=old_stock
                    )
                    self.observer.assert_series_observations_safe(
                        after=started,
                        require_access=True,
                        expected_access_type="purchased",
                        maximum_remaining_seconds=PREMIUM_SECONDS,
                    )
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        return None, cancellation
                    refresh_started_at = datetime.now(UTC)
                    try:
                        await self.observer.refresh(
                            page,
                            timeout=min(2.5, remaining),
                        )
                    except (asyncio.CancelledError, KeyboardInterrupt):
                        raise
                    except AccessStopError:
                        raise
                    except Exception as exc:
                        self._assert_post_checkout_account_observations_safe(
                            started, account_id=account_id, old_stock=old_stock
                        )
                        self.observer.assert_series_observations_safe(
                            after=started,
                            require_access=True,
                            expected_access_type="purchased",
                            maximum_remaining_seconds=PREMIUM_SECONDS,
                        )
                        raise UnknownPageStateError(
                            "Championcross Premium one-time post-checkout refresh failed"
                        ) from exc
                    if loop.time() >= deadline:
                        return None, cancellation
                try:
                    proof = self._confirmed_proof(
                        started,
                        account_id=account_id,
                        old_stock=old_stock,
                        entry_native=entry_native,
                        native_after=refresh_started_at,
                    )
                    if proof is not None:
                        if loop.time() >= deadline:
                            return None, cancellation
                        commit_receipt(proof)
                        guard.raise_if_failed()
                        return proof, cancellation
                except (UnknownPageStateError, AccessResourceUnavailableError) as exc:
                    raise AccessConsumptionUnconfirmedError(
                        "Championcross Premium post-checkout state is unconfirmed; replay is forbidden"
                    ) from exc
            await asyncio.sleep(min(0.025, max(0.0, deadline - loop.time())))
        return None, cancellation

    def _confirmed_proof(
        self,
        checkout_started_at: datetime,
        *,
        account_id: int,
        old_stock: dict[str, object],
        entry_native: dict[str, object],
        native_after: datetime | None = None,
    ) -> tuple[datetime, datetime, int] | None:
        checkout = self.observer.latest("checkout")
        if checkout is not None and checkout.started_at < checkout_started_at:
            checkout = None
        if not self._assert_post_checkout_account_observations_safe(
            checkout_started_at,
            account_id=account_id,
            old_stock=old_stock,
        ):
            return None
        freshness = max(
            value for value in (checkout_started_at, native_after) if value is not None
        )
        # Validate every completed post-checkout observation before applying the
        # stricter positive-evidence cutoff for the new document generation.
        safety_auth = self.observer.latest("auth", after=checkout_started_at)
        self.observer.latest("stock", after=checkout_started_at)
        self.observer.target_state(
            after=checkout_started_at,
            require_access=True,
            expected_access_type="purchased",
            maximum_remaining_seconds=PREMIUM_SECONDS,
        )
        if (
            safety_auth is not None
            and safety_auth.value is not None
            and safety_auth.value.get("user") != account_id
        ):
            raise UnknownPageStateError("Championcross Premium post-checkout account changed")
        auth = self.observer.latest("auth", after=freshness)
        stock = self.observer.latest("stock", after=freshness)
        target = self.observer.target_state(
            after=freshness,
            require_access=True,
            expected_access_type="purchased",
            maximum_remaining_seconds=PREMIUM_SECONDS,
        )
        if (
            checkout is None
            or checkout.status != 200
            or auth is None
            or stock is None
            or target is None
        ):
            return None
        checkout_at, episode, series = checkout.started_at, target[1], target[2]
        current, row = episode.value, series.value
        if (
            auth.value is None
            or auth.value.get("user") != account_id
            or stock.value is None
            or stock.value.get("count") != old_stock.get("count", 0) - 1
            or stock.value.get("coins") != old_stock.get("coins")
            or current is None
            or row is None
            or current.get("access") is not True
            or row.get("access") is not True
            or current.get("type") != "purchased"
            or row.get("type") != "purchased"
            or current.get("remaining_state") != "valid"
            or not _positive_integer(current.get("remaining"), maximum=PREMIUM_SECONDS)
            or current.get("remaining", 0) <= 1
            or row.get("remaining_state") not in {"missing", "valid"}
            or row.get("remaining_state") == "valid"
            and (
                not _positive_integer(row.get("remaining"), maximum=PREMIUM_SECONDS)
                or row.get("remaining", 0) <= 1
            )
            or entry_native.get("access") is not False
        ):
            raise UnknownPageStateError("Championcross Premium debit and native grant do not agree")
        expiries = [
            episode.started_at + timedelta(seconds=int(current["remaining"]) - 1),
            checkout_at + timedelta(seconds=PREMIUM_SECONDS),
        ]
        expiries.extend(
            observation.started_at
            + timedelta(seconds=int(observation.value["remaining"]) - 1)
            for observation in self.observer._observations.get("episode", ())
            if observation.started_at > checkout_started_at
            and observation.value is not None
        )
        if row.get("remaining_state") == "valid":
            expiries.append(series.started_at + timedelta(seconds=int(row["remaining"]) - 1))
        expiry = min(expiries)
        if expiry <= checkout_at:
            raise UnknownPageStateError("Championcross Premium native expiry is outside 15 days")
        expiry = self.observer.cap_grant_expiry(
            expiry,
            expected_access_type="purchased",
            after=freshness,
        )
        if expiry is None:
            raise UnknownPageStateError("Championcross Premium native expiry is contradictory")
        return checkout_at, expiry, int(stock.value["count"])

    def _assert_post_checkout_account_observations_safe(
        self,
        checkout_started_at: datetime,
        *,
        account_id: int,
        old_stock: dict[str, object],
    ) -> bool:
        expected_stock = old_stock.get("count")
        expected_coins = old_stock.get("coins")
        if type(expected_stock) is not int or expected_stock <= 0:
            raise UnknownPageStateError("Championcross Premium pre-checkout stock is invalid")
        for info in self.observer._requests.values():
            if (
                info.kind in {"auth", "stock", "episode"}
                and info.started_at > checkout_started_at
                and info.valid is not True
            ):
                raise UnknownPageStateError(
                    f"Championcross Premium post-checkout {info.kind} request is invalid"
                )
        for kind in ("auth", "stock", "episode"):
            for row in self.observer._observations.get(kind, ()):
                if row.started_at <= checkout_started_at:
                    continue
                if row.status in {403, 429}:
                    raise AccessStopError(
                        reason=f"premium_{kind}_http_status",
                        site="championcross",
                        url={
                            "auth": f"https://{ALLOWED_HOST}/api/auth/session",
                            "stock": f"https://{ALLOWED_HOST}/api/userPoint",
                            "episode": f"https://{ALLOWED_HOST}/api/episodes/{self.episode_id}",
                        }[kind],
                        status=row.status,
                    )
                if row.status != 200 or row.error is not None or row.value is None:
                    raise UnknownPageStateError(
                        f"Championcross Premium post-checkout {kind} observation is invalid"
                    )
                if kind == "auth" and row.value.get("user") != account_id:
                    raise UnknownPageStateError(
                        "Championcross Premium post-checkout account changed"
                    )
                if kind == "stock" and (
                    row.value.get("count") != expected_stock - 1
                    or row.value.get("coins") != expected_coins
                ):
                    raise UnknownPageStateError(
                        "Championcross Premium post-checkout stock or coins conflict"
                    )
                if kind == "episode":
                    number = row.value.get("series_episode_number")
                    number_state = row.value.get("series_episode_number_state")
                    pinned_query = self.observer._pinned_series_query
                    if (
                        row.value.get("episode_id") != self.episode_id
                        or row.value.get("work_id") != self.work_id
                        or row.value.get("access") is not True
                        or row.value.get("type") != "purchased"
                        or row.value.get("remaining_state") != "valid"
                        or not _positive_integer(
                            row.value.get("remaining"), maximum=PREMIUM_SECONDS
                        )
                        or row.value.get("remaining", 0) <= 1
                        or number_state not in {"valid", "missing"}
                        or number_state == "missing"
                        and self.observer._pinned_episode_number is not None
                        or number_state == "valid"
                        and (
                            type(number) is not int
                            or pinned_query is None
                            or not pinned_query.covers(number)
                            or self.observer._pinned_episode_number is not None
                            and number != self.observer._pinned_episode_number
                        )
                    ):
                        raise UnknownPageStateError(
                            "Championcross Premium post-checkout episode state conflicts"
                        )
        return not any(
            info.valid is True
            and info.kind in {"auth", "stock", "episode"}
            and info.started_at > checkout_started_at
            and request not in self.observer._completed
            for request, info in self.observer._requests.items()
        )

    def require_current_grant(self) -> datetime | None:
        if (
            self._confirmed_at is None
            or self._account_id is None
            or self._expiry is None
            or self._grant_type not in {"waitAndFree", "purchased"}
        ):
            return None
        if self.observer.overflow:
            return None
        receipt_stock = getattr(self, "_receipt_stock_count", None)
        receipt_coins = getattr(self, "_receipt_coin_balance", None)
        receipt_recorded = receipt_stock is not None or receipt_coins is not None
        maximum = (
            MAX_WORK_GRANT_SECONDS
            if self._grant_type == "waitAndFree"
            else PREMIUM_SECONDS
        )
        if receipt_recorded and (
            type(receipt_stock) is not int
            or receipt_stock < 0
            or type(receipt_coins) is not int
            or receipt_coins < 0
        ):
            return None
        reload_started_at = getattr(self.observer, "_ticket_reload_started_at", None)
        generation_after = (
            max(value for value in (self._confirmed_at, reload_started_at) if value is not None)
            if receipt_recorded
            else reload_started_at
        )
        if receipt_recorded and any(
            info.kind in {"auth", "stock", "episode"}
            and info.started_at > generation_after
            and info.valid is not True
            for info in self.observer._requests.values()
        ):
            return None
        try:
            auth = self.observer.latest("auth", after=generation_after)
            stock = self.observer.latest("stock", after=generation_after)
            episode = self.observer.latest("episode", after=generation_after)
            self.observer.assert_series_observations_safe(
                after=max(value for value in (self._confirmed_at, reload_started_at) if value is not None),
                require_access=True,
                expected_access_type=self._grant_type,
                maximum_remaining_seconds=(
                    MAX_WORK_GRANT_SECONDS
                    if self._grant_type == "waitAndFree"
                    else PREMIUM_SECONDS
                ),
            )
            series = self.observer.latest_pinned_series(after=generation_after)
        except (AccessStopError, UnknownPageStateError):
            return None
        if (
            auth is None
            or auth.value is None
            or auth.value.get("user") != self._account_id
            or receipt_recorded
            and (
                stock is None
                or stock.value is None
                or stock.value.get("count") != receipt_stock
                or stock.value.get("coins") != receipt_coins
            )
            or reload_started_at is not None and not receipt_recorded
        ):
            return None
        if receipt_recorded:
            auth_rows = [
                row
                for row in self.observer._observations.get("auth", ())
                if generation_after is not None and row.started_at > generation_after
            ]
            stock_rows = [
                row
                for row in self.observer._observations.get("stock", ())
                if generation_after is not None and row.started_at > generation_after
            ]
            if not auth_rows or not stock_rows or any(
                row.status != 200
                or row.error is not None
                or row.value is None
                or row.value.get("user") != self._account_id
                for row in auth_rows
            ) or any(
                row.status != 200
                or row.error is not None
                or row.value is None
                or row.value.get("count") != receipt_stock
                or row.value.get("coins") != receipt_coins
                for row in stock_rows
            ):
                return None
            pending_current = any(
                info.valid is True
                and info.kind in {"auth", "stock", "episode", "series"}
                and info.started_at > generation_after
                and (
                    info.kind != "series"
                    or info.series_query is not None
                    and info.series_query.work_id == self.work_id
                )
                and request not in self.observer._completed
                for request, info in self.observer._requests.items()
            )
            if pending_current:
                return None
        for observation in (episode, series):
            if observation is None or observation.started_at < self._confirmed_at:
                return None
            value = observation.value
            if (
                value is None
                or value.get("access") is not True
                or value.get("type") != self._grant_type
            ):
                return None
        current = episode.value
        series_value = series.value
        if (
            current.get("remaining_state") != "valid"
            or not _positive_integer(
                current.get("remaining"),
                maximum=MAX_WORK_GRANT_SECONDS
                if self._grant_type == "waitAndFree" else PREMIUM_SECONDS,
            )
            or current.get("remaining", 0) <= 1
            or series_value.get("remaining_state") not in {"missing", "valid"}
            or series_value.get("remaining_state") == "valid"
            and (
                not _positive_integer(
                    series_value.get("remaining"),
                    maximum=MAX_WORK_GRANT_SECONDS
                    if self._grant_type == "waitAndFree" else PREMIUM_SECONDS,
                )
                or series_value.get("remaining", 0) <= 1
            )
        ):
            return None
        latest_expiries = [
            self._expiry,
            episode.started_at + timedelta(seconds=int(current["remaining"]) - 1),
        ]
        if receipt_recorded:
            receipt_episodes = [
                row
                for row in self.observer._observations.get("episode", ())
                if row.started_at > self._confirmed_at
            ]
            if not receipt_episodes:
                return None
            for row in receipt_episodes:
                value = row.value
                if (
                    row.status != 200
                    or row.error is not None
                    or value is None
                    or value.get("episode_id") != self.episode_id
                    or value.get("work_id") != self.work_id
                    or value.get("access") is not True
                    or value.get("type") != self._grant_type
                    or value.get("remaining_state") != "valid"
                    or not _positive_integer(value.get("remaining"), maximum=maximum)
                    or value.get("remaining", 0) <= 1
                    or value.get("series_episode_number_state") == "invalid"
                    or self.observer._pinned_episode_number is not None
                    and (
                        value.get("series_episode_number_state") != "valid"
                        or value.get("series_episode_number")
                        != self.observer._pinned_episode_number
                    )
                ):
                    return None
                latest_expiries.append(
                    row.started_at + timedelta(seconds=int(value["remaining"]) - 1)
                )
        if series_value.get("remaining_state") == "valid":
            latest_expiries.append(
                series.started_at + timedelta(seconds=int(series_value["remaining"]) - 1)
            )
        number = self.observer._pinned_episode_number
        for observation in self.observer._observations.get("series", ()):
            query = observation.series_query
            value = observation.value
            if (
                query is None
                or query.work_id != self.work_id
                or value is None
                or observation.started_at <= self._confirmed_at
                or not (
                    query == self.observer._pinned_series_query
                    or type(number) is int and query.covers(number)
                )
                or value.get("remaining_state") != "valid"
                or not _positive_integer(value.get("remaining"))
            ):
                continue
            latest_expiries.append(
                observation.started_at + timedelta(seconds=int(value["remaining"]) - 1)
            )
        expiry = min(latest_expiries)
        return expiry if expiry > datetime.now(UTC) else None

    def current_grant_wait_state(self) -> tuple[Literal["ready", "pending", "invalid"], datetime | None]:
        """Classify current native proof before waiting on unfinished exact reads."""
        if (
            self.observer.overflow
            or self._confirmed_at is None
            or self._account_id is None
            or self._expiry is None
            or self._expiry <= datetime.now(UTC)
            or self._grant_type not in {"waitAndFree", "purchased"}
            or self.observer._pinned_series_query is None
        ):
            return "invalid", None

        receipt_stock = getattr(self, "_receipt_stock_count", None)
        receipt_coins = getattr(self, "_receipt_coin_balance", None)
        receipt_recorded = receipt_stock is not None or receipt_coins is not None
        if receipt_recorded and (
            type(receipt_stock) is not int
            or receipt_stock < 0
            or type(receipt_coins) is not int
            or receipt_coins < 0
        ):
            return "invalid", None
        reload_started_at = getattr(self.observer, "_ticket_reload_started_at", None)
        cutoff = max(
            value for value in (self._confirmed_at, reload_started_at)
            if value is not None
        )
        if receipt_recorded and any(
            info.kind in {"auth", "stock", "episode"}
            and info.started_at > cutoff
            and info.valid is not True
            for info in self.observer._requests.values()
        ):
            return "invalid", None
        maximum = MAX_WORK_GRANT_SECONDS if self._grant_type == "waitAndFree" else PREMIUM_SECONDS
        observations = self.observer._observations

        def rows_since(kind: str, *, after: datetime = cutoff) -> list[_Observation]:
            if receipt_recorded:
                return [row for row in observations.get(kind, ()) if row.started_at > after]
            return [row for row in observations.get(kind, ()) if row.started_at >= after]

        def latest_unique(rows: list[_Observation]) -> _Observation | None:
            if not rows:
                return None
            newest = max(row.started_at for row in rows)
            matches = [row for row in rows if row.started_at == newest]
            return matches[0] if len(matches) == 1 else None

        auth_rows = rows_since("auth")
        stock_rows = rows_since("stock") if reload_started_at is not None or receipt_recorded else []
        episode_rows = rows_since("episode")
        series_rows = [
            row for row in rows_since("series")
            if row.series_query == self.observer._pinned_series_query
        ]
        if reload_started_at is None and not receipt_recorded and not auth_rows:
            auth_rows = list(observations.get("auth", ()))
        auth = latest_unique(auth_rows)
        stock = latest_unique(stock_rows) if reload_started_at is not None or receipt_recorded else None
        episode = latest_unique(episode_rows)
        series = latest_unique(series_rows)

        for row in auth_rows:
            if row.status != 200 or row.error is not None or row.value is None or row.value.get("user") != self._account_id:
                return "invalid", None
        if reload_started_at is not None or receipt_recorded:
            if not receipt_recorded:
                return "invalid", None
            for row in stock_rows:
                if (
                    row.status != 200
                    or row.error is not None
                    or row.value is None
                    or row.value.get("count") != receipt_stock
                    or row.value.get("coins") != receipt_coins
                ):
                    return "invalid", None

        for row in episode_rows:
            value = row.value
            if (
                row.status != 200
                or row.error is not None
                or value is None
                or value.get("episode_id") != self.episode_id
                or value.get("work_id") != self.work_id
                or value.get("access") is not True
                or value.get("type") != self._grant_type
                or value.get("remaining_state") != "valid"
                or not _positive_integer(value.get("remaining"), maximum=maximum)
                or value.get("remaining", 0) <= 1
                or value.get("series_episode_number_state") == "invalid"
                or self.observer._pinned_episode_number is not None
                and (
                    value.get("series_episode_number_state") != "valid"
                    or value.get("series_episode_number") != self.observer._pinned_episode_number
                )
            ):
                return "invalid", None
        try:
            self.observer.assert_series_observations_safe(
                after=cutoff,
                require_access=True,
                expected_access_type=self._grant_type,
                maximum_remaining_seconds=maximum,
            )
        except (AccessStopError, UnknownPageStateError):
            return "invalid", None

        pending_current = any(
            info.valid is True
            and info.kind in {"auth", "stock", "episode", "series"}
            and (info.started_at > cutoff if receipt_recorded else info.started_at >= cutoff)
            and (
                info.kind != "series"
                or info.series_query is not None
                and info.series_query.work_id == self.work_id
            )
            and request not in self.observer._completed
            for request, info in self.observer._requests.items()
        )

        if auth is None or episode is None or series is None:
            return ("pending", None) if pending_current else ("invalid", None)
        if receipt_recorded and (
            stock is None
            or stock.value is None
            or stock.value.get("count") != receipt_stock
            or stock.value.get("coins") != receipt_coins
        ):
            return ("pending", None) if pending_current else ("invalid", None)
        value = series.value
        if (
            series.status != 200
            or series.error is not None
            or value is None
            or value.get("episode_id") != self.episode_id
            or value.get("work_id") != self.work_id
            or value.get("access") is not True
            or value.get("type") != self._grant_type
            or value.get("remaining_state") in {"null", "malformed"}
            or value.get("remaining_state") == "valid"
            and (
                not _positive_integer(value.get("remaining"), maximum=maximum)
                or value.get("remaining", 0) <= 1
            )
        ):
            return "invalid", None
        if pending_current:
            return "pending", None
        expiry = self.require_current_grant()
        if expiry is not None:
            return "ready", expiry
        return "invalid", None

    async def wait_for_current_grant_until(self, *, deadline: float) -> datetime | None:
        loop = asyncio.get_running_loop()
        try:
            async with asyncio.timeout_at(deadline):
                while loop.time() < deadline:
                    self.observer._changed.clear()
                    state, expiry = self.current_grant_wait_state()
                    if state == "ready":
                        return expiry if loop.time() < deadline else None
                    if state == "invalid":
                        return None
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        return None
                    await asyncio.wait_for(self.observer._changed.wait(), timeout=remaining)
                return None
        except TimeoutError:
            return None

    def close_nowait(self) -> None:
        self.observer.close_nowait()
