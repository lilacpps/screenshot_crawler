"""Public-free chapter viewer support for ComicFUZ."""

from __future__ import annotations

import asyncio
import base64
import binascii
import functools
import re
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Never

from playwright.async_api import Locator, Page
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from screenshot_crawler.core.access_guard import AccessProfile
from screenshot_crawler.core.capture import CaptureResult, capture_png_bytes
from screenshot_crawler.core.errors import (
    AccessResourceUnavailableError,
    PageChangeTimeoutError,
    UnknownPageStateError,
    UnsupportedAccessStrategyError,
)
from screenshot_crawler.core.models import AccessStrategy, ContentContext, ContentIdentity
from screenshot_crawler.core.state import PageState
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.site_adapters.base import (
    AccessAttemptObservation,
    AccessConsumption,
    ConfirmedAccessGrant,
    SiteAdapter,
)
from screenshot_crawler.site_adapters.comicfuz.access import comicfuz_access_profile
from screenshot_crawler.site_adapters.comicfuz.discovery import (
    SITE_HOST,
    ComicFuzDiscoveryAdapter,
    parse_comicfuz_episode_url,
    parse_comicfuz_work_url,
)
from screenshot_crawler.site_adapters.comicfuz.native_capture import (
    capture_comicfuz_source_bytes,
)
from screenshot_crawler.site_adapters.comicfuz.work_ticket import (
    API_HOST,
    API_PATH,
    ComicFuzTicketEntry,
    ComicFuzTicketNotAttemptedError,
    DirectRentalViewerResult,
    TicketEntryProof,
    find_ticket_modal_cta,
    is_canonical_viewer_url,
    is_target_viewer_url,
    is_ticket_viewer_url,
    open_direct_relative_rental_viewer,
    parse_rental_expiry,
    preload_ticket_viewer_data,
    read_native_ticket_snapshot,
)
from screenshot_crawler.site_adapters.reader_visibility import has_visible_reader_body
from screenshot_crawler.watchlist.models import WatchlistTarget

_COMPOSITE_ID = re.compile(r"^(?P<work>[0-9]+):(?P<chapter>[0-9]+)$")
_PAGE_LABEL = re.compile(r"^page_(?P<number>[0-9]+)$")
_BLOB_PREFIX = "blob:https://comic-fuz.com/"
_PUBLIC_FREE_404_REDIRECT_TIMEOUT_MS = 1_000
_TICKET_PREFLIGHT_UNCONFIRMED = "ticket_preflight_state_unconfirmed"


@dataclass(frozen=True, slots=True)
class _TicketReaderBinding:
    controller: ComicFuzTicketEntry
    proof: TicketEntryProof
    page: Page
    work_id: str
    chapter_id: str
    external_id: str


@dataclass(frozen=True, slots=True)
class _DirectReaderBinding:
    page: Page
    work_id: str
    chapter_id: str
    episode_title: str
    rental_result: DirectRentalViewerResult | None = None


@dataclass(frozen=True, slots=True)
class _EmptySsrReaderIdentity:
    binding: _TicketReaderBinding | _DirectReaderBinding
    document_time_origin: float
    work_id: str
    chapter_id: str
    episode_title: str
    episode_subtitle: str
    work_title: str
    viewer_title: str


def _cleanup_observer_on_failure(
    method: Callable[..., Awaitable[Any]],
) -> Callable[..., Awaitable[Any]]:
    """Release bounded response reads when an adapter operation aborts."""

    @functools.wraps(method)
    async def wrapped(self: ComicFuzAdapter, page: Page, *args: Any, **kwargs: Any) -> Any:
        try:
            return await method(self, page, *args, **kwargs)
        except BaseException:
            await self._cleanup_source_observer()
            raise

    return wrapped


_LINKED_EXTRA_PAIR = ("linked_extra", "linked_extra")
_FOUR_EXTRA_TAIL = ("linked_extra", "linked_extra", "unlinked_extra", "linked_extra")
_FIVE_EXTRA_TAIL = ("linked_extra", *_FOUR_EXTRA_TAIL)


def _classify_viewer_pages(pages: object) -> tuple[tuple[int, ...], int | None]:
    """Accept only the verified body-prefix and exact native reader tails."""

    if not isinstance(pages, list) or len(pages) < 3:
        raise UnknownPageStateError("ComicFUZ viewer page-role manifest is incomplete")
    roles: list[str] = []
    for slot in pages:
        if not isinstance(slot, dict):
            raise UnknownPageStateError("ComicFUZ viewer page-role slot is malformed")
        role = slot.get("role")
        if role == "image":
            extra = slot.get("is_extra")
            linked = slot.get("has_link")
            width, height = slot.get("width"), slot.get("height")
            if (
                not isinstance(width, int)
                or not isinstance(height, int)
                or width <= 0
                or height <= 0
                or (extra is not None and not isinstance(extra, bool))
                or not isinstance(linked, bool)
                or slot.get("link_metadata_valid") is not True
            ):
                raise UnknownPageStateError("ComicFUZ image-role metadata is unsupported")
            if extra is True and linked:
                roles.append("linked_extra")
            elif extra is True and not linked:
                roles.append("unlinked_extra")
            elif extra in {None, False} and not linked:
                roles.append("body_candidate")
            else:
                raise UnknownPageStateError("ComicFUZ image has an unverified page role")
        elif role in {"google_ads", "last_page"}:
            roles.append(role)
        else:
            raise UnknownPageStateError("ComicFUZ viewer contains an unsupported page role")

    extra_positions = [index for index, role in enumerate(roles) if role != "body_candidate"]
    extra_index = extra_positions[0] if extra_positions else len(roles)
    if extra_index < 1 or roles[:extra_index] != ["body_candidate"] * extra_index:
        raise UnknownPageStateError("ComicFUZ body pages are not a contiguous unlinked prefix")
    tail = roles[extra_index:]
    if tail == ["google_ads", "last_page"]:
        return tuple(range(extra_index)), None
    extra_roles = tuple(tail[:-2])
    if (
        tail[-2:] == ["google_ads", "last_page"]
        and (
            (extra_index >= 3 and extra_roles in {_LINKED_EXTRA_PAIR, _FOUR_EXTRA_TAIL})
            or (extra_index == 1 and extra_roles in {_FOUR_EXTRA_TAIL, _FIVE_EXTRA_TAIL})
        )
    ):
        return tuple(range(extra_index)), extra_index
    if tail not in (
        ["linked_extra", "google_ads", "last_page"],
        ["linked_extra", "unlinked_extra", "linked_extra", "google_ads", "last_page"],
        ["unlinked_extra", "unlinked_extra", "linked_extra", "google_ads", "last_page"],
    ):
        raise UnknownPageStateError("ComicFUZ viewer tail differs from the verified layout")
    return tuple(range(extra_index)), extra_index


class ComicFuzAdapter(SiteAdapter):
    """Capture only a freshly verified public-free ComicFUZ episode."""

    page_change_timeout_ms = 12_000
    render_stable_checks = 3
    render_poll_ms = 100
    max_rewind_turns = 32
    max_blob_entries = 16
    max_source_response_bytes = 4 * 1024 * 1024
    source_response_timeout_ms = 2_000
    source_response_retries = 1

    page_selector = 'img[class*="G54Y0W_page"]'
    viewer_title_selector = 'h2[class*="title_detail_viewer__detail__info__viewerTitle"]'
    end_panel_selector = '[class*="ChapterLastPage_lastpage__nextChapter"]'
    end_panel_root_selector = '[class*="ChapterLastPage_lastpage__"]'
    next_chapter_selector = 'a[class*="ChapterLastPage_nextChapter__button"]'

    def __init__(self, *, preflight_work_url: str | None = None) -> None:
        self._preflight_work_url = preflight_work_url
        self._work_id: str | None = None
        self._chapter_id: str | None = None
        self._target_url: str | None = None
        self._access_strategy: AccessStrategy = "auto"
        self._quota_resource: str | None = None
        self._direct_rental_revalidation = False
        self._direct_rental_guard_check: Callable[[], None] | None = None
        self._direct_rental_guard_page: Page | None = None
        self._existing_access_grant_until: datetime | None = None
        self._ticket_entry: ComicFuzTicketEntry | None = None
        self._ticket_entry_confirmed = False
        self._ticket_reader_binding: _TicketReaderBinding | None = None
        self._direct_reader_binding: _DirectReaderBinding | None = None
        self._empty_ssr_reader_identity: _EmptySsrReaderIdentity | None = None
        self._access_consumption = AccessConsumption()
        self._episode_title: str | None = None
        self._expected_episode_title: str | None = None
        self._expected_viewer_title: str | None = None
        self._output_title: str | None = None
        self._viewer_pages: list[dict[str, Any]] | None = None
        self._body_page_indices: tuple[int, ...] = ()
        self._is_first_page_blank: bool | None = None
        self._initial_body_indices: tuple[int, ...] = ()
        self._extra_page_index: int | None = None
        self._advanced_extra_groups: tuple[tuple[int, ...], ...] = ()
        self._source_responses: OrderedDict[str, object] = OrderedDict()
        self._source_response_tasks: OrderedDict[str, asyncio.Task[bytes | None]] = OrderedDict()
        self._bound_page: Page | None = None
        self._captured_indices: list[int] = []
        self._last_captured_group: tuple[int, ...] = ()
        self._last_captured_proofs: dict[int, tuple[str, int, int]] = {}
        self._last_rendered_group: tuple[int, ...] = ()
        self._advance_pending = False
        self._ended = False
        self._initialized = False

    def get_access_profile(self) -> AccessProfile:
        return comicfuz_access_profile()

    async def prepare_page(self, page: Page) -> None:
        await self._cleanup_source_observer()
        self._bound_page = page
        page.on("response", self._handle_source_response)
        page.on("close", self._on_page_closed)

    async def prepare_entry_only_page(self, page: Page) -> None:
        """Keep only Page lifecycle tracking; grant-only never reads image bodies."""

        await self._cleanup_source_observer()
        self._bound_page = page
        page.on("close", self._on_page_closed)

    def configure_existing_access_grant(
        self, access_granted_until: datetime | None
    ) -> None:
        if (
            isinstance(access_granted_until, datetime)
            and access_granted_until.tzinfo is not None
            and access_granted_until.utcoffset() is not None
        ):
            self._existing_access_grant_until = access_granted_until
        else:
            self._existing_access_grant_until = None

    def get_access_consumption(self) -> AccessConsumption:
        if self._ticket_entry is not None and self._ticket_entry.consumption.consumed:
            return self._ticket_entry.consumption
        return self._access_consumption

    async def _cleanup_source_observer(self) -> None:
        page = self._bound_page
        if page is not None:
            with suppress(Exception):
                page.remove_listener("response", self._handle_source_response)
                page.remove_listener("close", self._on_page_closed)
        self._bound_page = None
        tasks = list(self._source_response_tasks.values())
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            done, pending = await asyncio.wait(tasks, timeout=0.1)
            del done
            for task in pending:
                task.cancel()
        self._source_responses.clear()
        self._source_response_tasks.clear()

    def _on_page_closed(self) -> None:
        for task in self._source_response_tasks.values():
            if not task.done():
                task.cancel()
        self._source_responses.clear()
        self._source_response_tasks.clear()
        self._bound_page = None

    def _handle_source_response(self, response: object) -> None:
        response_url = str(getattr(response, "url", ""))
        if not response_url.startswith(_BLOB_PREFIX):
            return
        request = getattr(response, "request", None)
        resource_type = getattr(request, "resource_type", None)
        if resource_type not in {None, "", "image"}:
            return
        headers = getattr(response, "headers", {})
        declared_length = None
        if isinstance(headers, dict):
            raw_length = headers.get("content-length")
            try:
                declared_length = int(raw_length) if raw_length is not None else None
            except (TypeError, ValueError):
                declared_length = None
        if declared_length is not None and (
            declared_length < 0 or declared_length > self.max_source_response_bytes
        ):
            return
        previous = self._source_response_tasks.get(response_url)
        if previous is not None:
            if not previous.done():
                return
            try:
                if previous.result() is not None:
                    return
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 - replace a failed read
                self._source_response_tasks.pop(response_url, None)
        self._source_responses[response_url] = response
        self._source_responses.move_to_end(response_url)
        task = asyncio.create_task(self._read_source_response(response))
        self._source_response_tasks[response_url] = task
        task.add_done_callback(
            lambda completed, url=response_url: self._discard_failed_source_read(url, completed)
        )
        self._source_response_tasks.move_to_end(response_url)
        while len(self._source_responses) > self.max_blob_entries:
            old_url, _ = self._source_responses.popitem(last=False)
            old_task = self._source_response_tasks.pop(old_url, None)
            if old_task is not None and not old_task.done():
                old_task.cancel()

    def _discard_failed_source_read(
        self, source_url: str, task: asyncio.Task[bytes | None]
    ) -> None:
        if self._source_response_tasks.get(source_url) is not task:
            return
        try:
            successful = task.result() is not None
        except (asyncio.CancelledError, Exception):  # noqa: BLE001 - failed reads are discarded
            successful = False
        if not successful:
            self._source_response_tasks.pop(source_url, None)
            self._source_responses.pop(source_url, None)

    async def _read_source_response(self, response: object) -> bytes | None:
        try:
            body = await asyncio.wait_for(
                response.body(),  # type: ignore[attr-defined]
                timeout=self.source_response_timeout_ms / 1000,
            )
        except Exception:  # noqa: BLE001 - unavailable response bodies use native readback
            return None
        if not isinstance(body, bytes) or len(body) > self.max_source_response_bytes:
            return None
        return body

    async def configure_target_identity(self, external_id: str, work_key: str) -> None:
        """Keep Batch's composite Catalog identity as the exact reader target."""

        del work_key  # The Catalog external ID is the site identity authority.
        match = _COMPOSITE_ID.fullmatch(external_id)
        if match is None:
            raise UnknownPageStateError("ComicFUZ Catalog identity is malformed")
        self._work_id = match.group("work")
        self._chapter_id = match.group("chapter")
        self._target_url = f"https://{SITE_HOST}/manga/viewer/{self._chapter_id}"

    async def configure_run(self, page: Page, access_strategy: AccessStrategy) -> None:
        if access_strategy not in {"auto", "direct", "quota"}:
            raise UnsupportedAccessStrategyError(
                "ComicFUZ supports access_strategy='auto', 'direct', or 'quota'"
            )
        if (
            self._direct_rental_guard_check is not None
            and self._direct_rental_guard_page is page
            and not page.is_closed()
        ):
            raise UnknownPageStateError(
                "ComicFUZ direct rental Page must close before adapter reconfiguration"
            )
        self._access_strategy = access_strategy
        self._quota_resource = None
        self._direct_rental_revalidation = False
        self._direct_rental_guard_check = None
        self._direct_rental_guard_page = None
        self._ticket_entry = None
        self._ticket_entry_confirmed = False
        self._ticket_reader_binding = None
        self._direct_reader_binding = None
        self._empty_ssr_reader_identity = None
        self._access_consumption = AccessConsumption()

    async def configure_quota_resource(self, page: Page, quota_resource: str | None) -> None:
        del page
        if self._access_strategy == "direct":
            if quota_resource not in {None, "work_ticket"}:
                raise UnsupportedAccessStrategyError(
                    "ComicFUZ direct access supports only the selected work_ticket revalidation context"
                )
            if quota_resource == "work_ticket":
                if self._work_id is None or self._chapter_id is None:
                    raise UnknownPageStateError(
                        "ComicFUZ direct rental revalidation requires a configured target identity"
                    )
                self._quota_resource = quota_resource
                self._direct_rental_revalidation = True
            return
        if self._access_strategy != "quota":
            if quota_resource is not None:
                raise UnsupportedAccessStrategyError(
                    "ComicFUZ quota resource requires access_strategy='quota'"
                )
            return
        if quota_resource != "work_ticket":
            raise UnsupportedAccessStrategyError(
                "ComicFUZ quota access supports only quota_resource='work_ticket'"
            )
        if self._work_id is None or self._chapter_id is None:
            raise UnknownPageStateError(
                "ComicFUZ Work Ticket requires a configured Catalog target identity"
            )
        if self._ticket_entry is not None:
            raise UnknownPageStateError("ComicFUZ Work Ticket entry is already configured")
        self._quota_resource = quota_resource
        self._ticket_entry = ComicFuzTicketEntry(
            work_id=self._work_id,
            chapter_id=self._chapter_id,
            external_id=f"{self._work_id}:{self._chapter_id}",
        )
        self._ticket_reader_binding = None
        self._empty_ssr_reader_identity = None
        self._access_consumption = AccessConsumption()

    def _ticket_not_attempted(
        self, reason: str, *, cause: Exception | None = None
    ) -> Never:
        if self._work_id is None or self._chapter_id is None:
            raise UnknownPageStateError("ComicFUZ ticket target identity is unavailable")
        self.report_access_attempt(
            AccessAttemptObservation(
                site="comicfuz",
                external_id=f"{self._work_id}:{self._chapter_id}",
                resource="work_ticket",
                resource_kind="work_ticket",
                status="not_attempted",
                observed_at=datetime.now(UTC),
                reason=reason,
            )
        )
        raise ComicFuzTicketNotAttemptedError(reason) from cause

    async def _initialize_work_ticket_entry(self, page: Page) -> str:
        """Open one Catalog-selected row and confirm exactly its ticket entry."""

        if (
            self._work_id is None
            or self._chapter_id is None
            or self._ticket_entry is None
            or self._quota_resource != "work_ticket"
        ):
            raise UnsupportedAccessStrategyError(
                "ComicFUZ ticket entry requires a configured work_ticket target"
            )
        work_parts = parse_comicfuz_work_url(page.url)
        if work_parts is None or work_parts.work_id != self._work_id:
            raise UnknownPageStateError("ComicFUZ ticket entry did not start on its work page")
        discovery = ComicFuzDiscoveryAdapter()
        try:
            await discovery.wait_for_target_row_hydration(
                page,
                work_id=self._work_id,
                chapter_id=self._chapter_id,
            )
            row = await discovery.observe_target_row(
                page,
                work_id=self._work_id,
                chapter_id=self._chapter_id,
            )
        except DiscoveryIncompleteError as exc:
            self._ticket_not_attempted(_TICKET_PREFLIGHT_UNCONFIRMED, cause=exc)
        if row.access_mode in {"free", "paid"}:
            self._ticket_not_attempted(f"target_access_{row.access_mode}")
        if row.access_mode != "quota":
            self._ticket_not_attempted(_TICKET_PREFLIGHT_UNCONFIRMED)

        try:
            native = await read_native_ticket_snapshot(
                page,
                work_id=self._work_id,
                chapter_id=self._chapter_id,
                page_mode="listing",
            )
        except UnknownPageStateError as exc:
            self._ticket_not_attempted(_TICKET_PREFLIGHT_UNCONFIRMED, cause=exc)
        if " ".join(native.chapter_label.split()) != row.label:
            self._ticket_not_attempted(_TICKET_PREFLIGHT_UNCONFIRMED)
        now = datetime.now(UTC)
        if native.rental_value:
            if not native.rental_present:
                self._ticket_not_attempted(_TICKET_PREFLIGHT_UNCONFIRMED)
            try:
                expiry = parse_rental_expiry(native.rental_value)
            except UnknownPageStateError as exc:
                self._ticket_not_attempted(_TICKET_PREFLIGHT_UNCONFIRMED, cause=exc)
            if expiry is None:
                self._ticket_not_attempted(_TICKET_PREFLIGHT_UNCONFIRMED)
            if expiry > now:
                self.report_confirmed_access_grant(
                    ConfirmedAccessGrant(
                        site="comicfuz",
                        external_id=f"{self._work_id}:{self._chapter_id}",
                        observed_at=now,
                        access_granted_until=expiry,
                        expiry_evidence="site_absolute_expiry",
                    )
                )
                self._ticket_not_attempted("target_has_active_rental")
        if not (
            native.point_type == 0
            and native.point_amount > 0
            and native.is_charge_needed_present
            and native.is_charge_needed
            and native.is_ticket_available_present
            and native.is_ticket_available
            and native.charge_status_present
            and native.charge_status in {"\u30c1\u30e3\u30fc\u30b8\u5b8c\u4e86!"}
        ):
            self._ticket_not_attempted("work_ticket_unavailable")

        # ComicFUZ can return 404 on the CTA's viewer navigation until the
        # site's Next.js cache is populated by a GET of the chapter JSON.
        if not await preload_ticket_viewer_data(
            page, work_id=self._work_id, chapter_id=self._chapter_id
        ):
            self._ticket_not_attempted("ticket_viewer_data_unconfirmed")

        heading = page.locator('h3[class*="Chapter_chapter__name__"]').nth(row.index)
        if (
            row.index < 0
            or await page.locator('h3[class*="Chapter_chapter__name__"]').count() <= row.index
            or not await heading.is_visible()
            or " ".join((await heading.inner_text()).split()) != row.label
        ):
            self._ticket_not_attempted(_TICKET_PREFLIGHT_UNCONFIRMED)
        original_url = page.url
        blocked_selection_requests: list[bool] = []

        async def block_unexpected_viewer_api(route) -> None:
            blocked_selection_requests.append(True)
            await route.abort("blockedbyclient")

        route_pattern = f"https://{API_HOST}{API_PATH}**"
        await page.route(route_pattern, block_unexpected_viewer_api)
        try:
            await heading.click()
            await page.wait_for_timeout(100)
        finally:
            with suppress(Exception):
                await page.unroute(route_pattern, block_unexpected_viewer_api)
        if blocked_selection_requests or page.url != original_url:
            raise UnknownPageStateError(
                "ComicFUZ row selection changed route or requested the viewer API unexpectedly"
            )
        try:
            after_modal = await read_native_ticket_snapshot(
                page,
                work_id=self._work_id,
                chapter_id=self._chapter_id,
                page_mode="listing",
            )
        except UnknownPageStateError as exc:
            if page.url != original_url:
                raise
            self._ticket_not_attempted(_TICKET_PREFLIGHT_UNCONFIRMED, cause=exc)
        if after_modal != native:
            self._ticket_not_attempted(_TICKET_PREFLIGHT_UNCONFIRMED)

        async def click_charge_cta() -> None:
            cta = await find_ticket_modal_cta(page, chapter_label=row.label)
            await cta.click()

        try:
            await self._ticket_entry.enter(
                page,
                chapter_label=row.label,
                native_state=after_modal,
                row_access_mode=row.access_mode,
                attempt_reporter=self.report_access_attempt,
                grant_reporter=self.report_confirmed_access_grant,
                click=click_charge_cta,
            )
        finally:
            self._access_consumption = self._ticket_entry.consumption
        proof = self._ticket_entry.proof
        consumption = self._ticket_entry.consumption
        expected_external_id = f"{self._work_id}:{self._chapter_id}"
        if not (
            isinstance(proof, TicketEntryProof)
            and self._ticket_entry.work_id == self._work_id
            and self._ticket_entry.chapter_id == self._chapter_id
            and self._ticket_entry.external_id == expected_external_id
            and consumption.consumed is True
            and consumption.resource == "work_ticket"
        ):
            raise UnknownPageStateError(
                "ComicFUZ ticket entry lacks an exact bound consumption proof"
            )
        self._ticket_reader_binding = _TicketReaderBinding(
            controller=self._ticket_entry,
            proof=proof,
            page=page,
            work_id=self._work_id,
            chapter_id=self._chapter_id,
            external_id=expected_external_id,
        )
        self._ticket_entry_confirmed = True
        self._access_consumption = self._ticket_entry.consumption
        self._expected_episode_title = row.label
        return row.label

    def _ticket_reader_binding_matches(self, page: Page) -> bool:
        binding = self._ticket_reader_binding
        controller = self._ticket_entry
        return bool(
            self._ticket_entry_confirmed
            and self._access_strategy == "quota"
            and self._quota_resource == "work_ticket"
            and binding is not None
            and controller is binding.controller
            and controller.proof is binding.proof
            and controller.consumption.consumed is True
            and controller.consumption.resource == "work_ticket"
            and controller.consumption.consumed_at == binding.proof.request_started_at
            and binding.page is page
            and binding.work_id == self._work_id
            and binding.chapter_id == self._chapter_id
            and binding.external_id == f"{self._work_id}:{self._chapter_id}"
            and controller.work_id == binding.work_id
            and controller.chapter_id == binding.chapter_id
            and controller.external_id == binding.external_id
        )

    def _empty_ssr_entry_binding(
        self, page: Page,
    ) -> _TicketReaderBinding | _DirectReaderBinding | None:
        """Require same-Page entry evidence before trusting client-rendered identity."""
        if self._ticket_reader_binding_matches(page):
            return self._ticket_reader_binding
        binding = self._direct_reader_binding
        if (
            binding is None
            or binding.page is not page
            or binding.work_id != self._work_id
            or binding.chapter_id != self._chapter_id
            or binding.episode_title != self._expected_episode_title
            or not is_canonical_viewer_url(page.url, chapter_id=binding.chapter_id)
        ):
            return None
        rental = binding.rental_result
        if rental is None:
            if self._access_strategy in {"auto", "direct"} and self._quota_resource is None:
                return binding
        elif (
            self._access_strategy == "direct"
            and self._quota_resource == "work_ticket"
            and self._direct_rental_revalidation
            and self._direct_rental_guard_page is page
            and self._direct_rental_guard_check is rental.assert_route_healthy
        ):
            return binding
        return None

    def resolve_initial_navigation_url(self, source_url: str) -> str:
        """Choose the minimum observed entry route for free, grant, or ticket."""

        chapter_id = parse_comicfuz_episode_url(source_url)
        if chapter_id is None:
            raise UnknownPageStateError("ComicFUZ crawl requires a canonical viewer URL")
        if self._chapter_id is not None and chapter_id != self._chapter_id:
            raise UnknownPageStateError("ComicFUZ URL differs from the configured Catalog target")
        if self._chapter_id is not None and self._work_id is not None:
            work_url = self._preflight_work_url or f"https://{SITE_HOST}/manga/{self._work_id}"
            work_parts = parse_comicfuz_work_url(work_url)
            if work_parts is None or work_parts.work_id != self._work_id:
                raise UnknownPageStateError(
                    "COMICFUZ_WORK_URL does not match the configured target"
                )
        else:
            work_url = self._preflight_work_url or ""
            work_parts = parse_comicfuz_work_url(work_url)
            if work_parts is None:
                raise UnknownPageStateError(
                    "ComicFUZ manual crawl requires canonical COMICFUZ_WORK_URL"
                )
            if self._work_id is not None and work_parts.work_id != self._work_id:
                raise UnknownPageStateError("COMICFUZ_WORK_URL does not match the target work")
            self._work_id = work_parts.work_id
            self._chapter_id = chapter_id
            self._target_url = source_url
        if self._target_url != source_url:
            raise UnknownPageStateError(
                "ComicFUZ source URL is not the exact configured viewer route"
            )
        if self._access_strategy == "quota":
            return work_url
        if (
            self._access_strategy == "direct"
            and self._existing_access_grant_until is not None
            and self._existing_access_grant_until > datetime.now(UTC)
        ):
            return self._target_url
        return work_url

    @_cleanup_observer_on_failure
    async def initialize(self, page: Page) -> None:
        if self._work_id is None or self._chapter_id is None or self._target_url is None:
            raise UnknownPageStateError("ComicFUZ target was not resolved before navigation")
        self._captured_indices = []
        self._last_captured_group = ()
        self._last_captured_proofs = {}
        self._last_rendered_group = ()
        self._viewer_pages = None
        self._expected_viewer_title = None
        self._body_page_indices = ()
        self._is_first_page_blank = None
        self._initial_body_indices = ()
        self._extra_page_index = None
        self._advanced_extra_groups = ()
        self._advance_pending = False
        self._ended = False
        self._initialized = False
        self._direct_reader_binding = None
        self._empty_ssr_reader_identity = None

        work_url = self._preflight_work_url or f"https://{SITE_HOST}/manga/{self._work_id}"
        if self._access_strategy == "quota":
            expected_episode_title = await self._initialize_work_ticket_entry(page)
        elif self._direct_rental_revalidation:
            if self._quota_resource != "work_ticket":
                raise UnsupportedAccessStrategyError(
                    "ComicFUZ direct rental context lost its work_ticket resource"
                )
            work_parts = parse_comicfuz_work_url(page.url)
            if work_parts is None or work_parts.work_id != self._work_id:
                raise UnknownPageStateError(
                    "ComicFUZ direct rental revalidation did not start on its target Work page"
                )
            discovery = ComicFuzDiscoveryAdapter()
            await discovery.wait_for_target_row_hydration(
                page,
                work_id=self._work_id,
                chapter_id=self._chapter_id,
                require_charge=False,
            )
            row = await discovery.observe_target_row(
                page,
                work_id=self._work_id,
                chapter_id=self._chapter_id,
            )
            if row.access_mode in {"free", "paid", "quota"}:
                self._ticket_not_attempted(f"current_access_{row.access_mode}")
            if row.access_mode != "unknown":
                raise UnknownPageStateError(
                    "ComicFUZ direct rental target has an unsupported current access state"
                )
            native = await read_native_ticket_snapshot(
                page,
                work_id=self._work_id,
                chapter_id=self._chapter_id,
                page_mode="rental_listing",
            )
            if (
                row.chapter_id != self._chapter_id
                or row.index < 0
                or " ".join(native.chapter_label.split()) != row.label
            ):
                raise UnknownPageStateError(
                    "ComicFUZ direct rental target differs from its current native row"
                )
            def install_direct_rental_guard(check: Callable[[], None]) -> None:
                self._direct_rental_guard_check = check
                self._direct_rental_guard_page = page

            direct_result = await open_direct_relative_rental_viewer(
                page,
                pre_state=native,
                on_guard_installed=install_direct_rental_guard,
            )
            expected_episode_title = direct_result.snapshot.chapter_label
            self._direct_reader_binding = _DirectReaderBinding(
                page, self._work_id, self._chapter_id, expected_episode_title, direct_result
            )
        elif (
            self._access_strategy == "direct"
            and self._existing_access_grant_until is not None
            and self._existing_access_grant_until > datetime.now(UTC)
        ):
            if page.url != self._target_url:
                raise UnknownPageStateError("ComicFUZ existing grant did not open its canonical viewer")
            native = await read_native_ticket_snapshot(
                page,
                work_id=self._work_id,
                chapter_id=self._chapter_id,
                page_mode="viewer",
            )
            expiry = parse_rental_expiry(native.rental_value)
            now = datetime.now(UTC)
            if (
                not native.rental_present
                or expiry is None
                or expiry <= now
                or native.chapter_label.strip() == ""
            ):
                raise UnknownPageStateError(
                    "ComicFUZ existing direct grant is not confirmed by the live target viewer"
                )
            self.report_confirmed_access_grant(
                ConfirmedAccessGrant(
                    site="comicfuz",
                    external_id=f"{self._work_id}:{self._chapter_id}",
                    observed_at=now,
                    access_granted_until=expiry,
                    expiry_evidence="site_absolute_expiry",
                )
            )
            expected_episode_title = native.chapter_label
        else:
            target = WatchlistTarget(
                key=f"comicfuz-preflight-{self._work_id}",
                work_key=f"comicfuz:{self._work_id}",
                site="comicfuz",
                url=work_url,
                label=f"ComicFUZ {self._work_id}",
            )
            records = [
                record
                async for record in ComicFuzDiscoveryAdapter().iter_records(page, target, "full")
            ]
            matches = [
                record
                for record in records
                if record.source.external_id == f"{self._work_id}:{self._chapter_id}"
            ]
            if len(matches) != 1 or matches[0].source.access_mode != "free":
                raise UnknownPageStateError(
                    "ComicFUZ target episode lacks exact current public-free listing evidence"
                )
            if matches[0].source.url != self._target_url:
                raise UnknownPageStateError(
                    "ComicFUZ free-list target route did not match the reader URL"
                )
            expected_episode_title = matches[0].item.order_label
            if not isinstance(expected_episode_title, str) or not expected_episode_title.strip():
                raise UnknownPageStateError("ComicFUZ preflight episode label is unavailable")
            await self._open_public_free_viewer(page, self._target_url)
            self._direct_reader_binding = _DirectReaderBinding(
                page, self._work_id, self._chapter_id, expected_episode_title
            )
        self._expected_episode_title = expected_episode_title
        manifest_deadline = (
            asyncio.get_running_loop().time() + self.page_change_timeout_ms / 1000
        )
        while asyncio.get_running_loop().time() < manifest_deadline:
            if await self._validate_reader_identity(page, allow_initial_manifest_loading=True):
                break
            await page.wait_for_timeout(self.render_poll_ms)
        else:
            raise PageChangeTimeoutError(
                "ComicFUZ first-party viewer page-role manifest did not become available"
            )
        first = await self._wait_for_stable_body(page, allow_initial_rewind=True)
        if tuple(row["number"] for row in first) != self._initial_body_indices:
            first = await self._rewind_to_first_body(
                page, first, allow_initial_rewind=True
            )
        if tuple(row["number"] for row in first) != self._initial_body_indices:
            raise UnknownPageStateError("ComicFUZ reader did not restore to its first body page")
        self._episode_title = await self._read_episode_title(page)
        if not self._episode_title:
            raise UnknownPageStateError("ComicFUZ episode title is unavailable")
        if self._episode_title != self._expected_viewer_title:
            raise UnknownPageStateError(
                "ComicFUZ reader title does not match its freshly verified listing row"
            )
        self._initialized = True

    async def _open_public_free_viewer(self, page: Page, target_url: str) -> None:
        homepage = f"https://{SITE_HOST}/"
        for attempt in range(2):
            # Read the document status before a ComicFUZ 404 can redirect from JS.
            response = await page.goto(target_url, wait_until="commit", timeout=15_000)
            if response is None or response.url != target_url:
                raise UnknownPageStateError("ComicFUZ public-free viewer navigation left the target")
            if response.status == 200:
                await page.wait_for_load_state("domcontentloaded", timeout=15_000)
                if page.url != target_url:
                    raise UnknownPageStateError(
                        "ComicFUZ public-free viewer navigation left the target"
                    )
                return
            if response.status != 404:
                raise UnknownPageStateError(
                    f"ComicFUZ public-free viewer returned HTTP {response.status}"
                )
            if attempt == 1:
                break
            try:
                await page.wait_for_url(
                    homepage, wait_until="commit", timeout=_PUBLIC_FREE_404_REDIRECT_TIMEOUT_MS
                )
            except PlaywrightTimeoutError:
                if page.url == target_url:
                    break
            if page.url != homepage:
                raise UnknownPageStateError(
                    "ComicFUZ public-free viewer redirected to an unexpected page after HTTP 404"
                )
        raise AccessResourceUnavailableError("comicfuz_public_free_viewer_404")

    async def initialize_entry_only(self, page: Page) -> None:
        """Confirm a ticket entry without invoking the image response observer."""

        if self._access_strategy != "quota" or self._quota_resource != "work_ticket":
            raise UnsupportedAccessStrategyError(
                "ComicFUZ grant-only entry requires quota/work_ticket"
            )
        await self._initialize_work_ticket_entry(page)

    def get_output_metadata(self) -> dict[str, str | None]:
        self._assert_direct_rental_guard_healthy()
        return {
            "title": self._output_title,
            "author": None,
            "order": self._episode_title,
            "genre": "漫画",
        }

    @_cleanup_observer_on_failure
    async def has_readable_current_episode(self, page: Page, *, source_url: str) -> bool:
        viewer_url = page.url
        expected = parse_comicfuz_episode_url(source_url)
        if (
            expected is None or expected != self._chapter_id
            or not self._body_page_indices or not await self._reader_route_is_target(page)
        ):
            return False
        selector = ",".join(f'{self.page_selector}[alt="page_{index}"]' for index in self._body_page_indices)
        return await has_visible_reader_body(page, viewer_url, selector)

    async def detect_state(self, page: Page) -> PageState:
        self._assert_direct_rental_guard_healthy()
        if not await self._reader_route_is_target(page):
            raise UnknownPageStateError(
                "ComicFUZ left the configured free episode before verified END"
            )
        terminal_candidate = await self._positive_end_panel(page)
        await self._validate_reader_identity(
            page,
            allow_cached_manifest_at_end=bool(terminal_candidate and self._viewer_pages),
            terminal_title=terminal_candidate.get("title") if terminal_candidate else None,
        )
        rows = await self._active_page_rows(page)
        if rows:
            if any(not row["ready"] for row in rows):
                return PageState.LOADING
            self._validate_page_group(rows)
            actual_rendered = tuple(int(row["number"]) for row in rows)
            body_rows = self._body_rows(rows)
            actual_body = tuple(int(row["number"]) for row in body_rows)
            if not body_rows:
                self._require_extra_tail_sequence(rows)
                if tuple(int(row["number"]) for row in rows) in self._advanced_extra_groups:
                    raise UnknownPageStateError("ComicFUZ extra tail repeated after advance")
                return PageState.AD
            if (
                self._captured_indices
                and actual_rendered == self._last_rendered_group
                and actual_body == self._last_captured_group
            ):
                return PageState.CONTENT
            expected_group = self._expected_body_group()
            expected_rendered_count = (
                len(self._initial_body_indices) if not self._captured_indices else 2
            )
            if len(rows) != expected_rendered_count:
                return PageState.LOADING
            if actual_body != expected_group:
                raise UnknownPageStateError(
                    "ComicFUZ body pages have a gap, repeat, or unexpected spread"
                )
            return PageState.CONTENT

        terminal = terminal_candidate
        if terminal and self._captured_indices and self._episode_title == terminal["title"]:
            if self._captured_indices != list(self._body_page_indices):
                raise UnknownPageStateError(
                    "ComicFUZ reached its end panel with incomplete body sequence"
                )
            if await self._terminal_body_shells_clear(page):
                self._require_extra_tail_end()
                self._ended = True
                await self._cleanup_source_observer()
                return PageState.END
            return PageState.LOADING

        if await page.locator(self.page_selector).count() or self._advance_pending:
            return PageState.LOADING
        return PageState.UNKNOWN

    async def get_capture_target(self, page: Page) -> Locator:
        targets = await self.get_capture_targets(page)
        if not targets:
            raise UnknownPageStateError("ComicFUZ body image is not ready")
        return targets[0]

    async def get_capture_targets(self, page: Page) -> tuple[Locator, ...]:
        self._assert_direct_rental_guard_healthy()
        rows = await self._active_page_rows(page)
        self._validate_page_group(rows)
        if any(not row["ready"] for row in rows):
            raise UnknownPageStateError("ComicFUZ full visible spread is not ready for fallback capture")
        self._require_supported_group_size(rows)
        self._require_complete_initial_group(rows)
        locator = page.locator(self.page_selector)
        return tuple(locator.nth(int(row["index"])) for row in self._body_rows(rows))

    async def get_content_identity(self, page: Page) -> ContentIdentity:
        self._assert_direct_rental_guard_healthy()
        rows = await self._active_page_rows(page)
        self._validate_page_group(rows)
        if any(not row["ready"] for row in rows):
            raise UnknownPageStateError("ComicFUZ full visible spread is not ready for identity")
        body_rows = self._body_rows(rows)
        self._require_supported_group_size(rows)
        numbers = tuple(int(row["number"]) for row in body_rows)
        self._require_complete_initial_group(rows)
        self._require_expected_sequence(numbers)
        labels = tuple(str(row["alt"]) for row in body_rows)
        return ContentIdentity(
            page_id="|".join(labels),
            page_number=max(numbers) + 1,
            source_id=self._chapter_id,
        )

    async def get_content_context(self, page: Page) -> ContentContext:
        self._assert_direct_rental_guard_healthy()
        chapter_id = parse_comicfuz_episode_url(page.url)
        if chapter_id is None:
            chapter_id = self._chapter_id
        title = self._episode_title
        return ContentContext(
            content_id=chapter_id,
            work_id=self._work_id,
            episode_id=chapter_id,
            chapter_id=chapter_id,
            title=title,
        )

    async def go_next(self, page: Page) -> None:
        state = await self.detect_state(page)
        if state not in {PageState.CONTENT, PageState.AD}:
            raise UnknownPageStateError("ComicFUZ next-page action requires a verified spread")
        if state is PageState.AD:
            rows = await self._active_page_rows(page)
            self._require_extra_tail_sequence(rows)
            self._last_rendered_group = tuple(int(row["number"]) for row in rows)
            self._advanced_extra_groups += (self._last_rendered_group,)
            self._last_captured_proofs = {
                int(row["number"]): (
                    str(row["src"]), int(row["naturalWidth"]), int(row["naturalHeight"])
                ) for row in rows
            }
        self._advance_pending = True
        await page.keyboard.press("ArrowLeft")

    @_cleanup_observer_on_failure
    async def wait_for_change(
        self,
        page: Page,
        previous_identity: ContentIdentity | None,
    ) -> None:
        self._assert_direct_rental_guard_healthy()
        deadline = asyncio.get_running_loop().time() + self.page_change_timeout_ms / 1000
        previous_signature: tuple[object, ...] | None = None
        stable_checks = 0
        while asyncio.get_running_loop().time() < deadline:
            if not await self._reader_route_is_target(page):
                raise UnknownPageStateError(
                    "ComicFUZ left the configured free episode before verified END"
                )
            terminal_candidate = await self._positive_end_panel(page)
            await self._validate_reader_identity(
                page,
                allow_cached_manifest_at_end=bool(terminal_candidate and self._viewer_pages),
                terminal_title=terminal_candidate.get("title") if terminal_candidate else None,
            )
            rows = [
                row for row in await self._all_page_rows(page) if row["active"]
            ]
            if rows:
                if len(rows) > 2 and self._is_pending_transition_overlap(rows):
                    # During a page turn ComicFUZ can briefly keep the old
                    # spread mounted while mounting the next one. This state
                    # is useful only as a reason to wait: it must never be
                    # treated as content or passed to capture/identity code.
                    stable_checks = 0
                    previous_signature = None
                    await page.wait_for_timeout(self.render_poll_ms)
                    continue
                self._validate_page_group(rows)
                if all(row["ready"] for row in rows):
                    signature = self._body_signature(rows)
                    body_rows = self._body_rows(rows)
                    if not body_rows:
                        self._require_extra_tail_sequence(rows)
                        if tuple(int(row["number"]) for row in rows) not in self._advanced_extra_groups:
                            stable_checks = stable_checks + 1 if signature == previous_signature else 0
                            if stable_checks >= self.render_stable_checks:
                                self._advance_pending = False
                                return
                        else:
                            # A stale/repeated extra group must time out; only
                            # the exact next group may receive another turn.
                            stable_checks = 0
                        previous_signature = signature
                        await page.wait_for_timeout(self.render_poll_ms)
                        continue
                    current = self._identity_for_rows(body_rows)
                    actual_body = tuple(int(row["number"]) for row in body_rows)
                    expected_body = tuple(
                        range(len(self._captured_indices), len(self._captured_indices) + len(body_rows))
                    )
                    actual_rendered = tuple(int(row["number"]) for row in rows)
                    expected_group = self._expected_body_group()
                    required_count = (
                        len(self._initial_body_indices) if not self._captured_indices else 2
                    )
                    expected_full_body_count = len(expected_group)
                    expected_body = expected_group[: len(actual_body)]
                    is_partial_expected = (
                        len(rows) < required_count
                        and actual_body == expected_body
                    ) or (len(body_rows) < expected_full_body_count and actual_body == expected_body)
                    if (
                        len(rows) == required_count
                        and actual_body == expected_group
                        and current != previous_identity
                    ):
                        stable_checks = stable_checks + 1 if signature == previous_signature else 0
                        if stable_checks >= self.render_stable_checks:
                            self._advance_pending = False
                            return
                    elif (
                        actual_rendered == self._last_rendered_group
                        and actual_body == self._last_captured_group
                        and current == previous_identity
                    ):
                        # ComicFUZ can update its footer before replacing the
                        # prior ready image. Keep waiting; never recapture it
                        # as the next page.
                        stable_checks = 0
                    elif is_partial_expected:
                        stable_checks = 0
                    else:
                        stable_checks = stable_checks + 1 if signature == previous_signature else 0
                        if stable_checks >= self.render_stable_checks:
                            raise UnknownPageStateError(
                                "ComicFUZ page turn settled on a skipped or repeated body spread"
                            )
                    previous_signature = signature
                else:
                    stable_checks = 0
                    previous_signature = None
            else:
                terminal = terminal_candidate
                if terminal and terminal["title"] == self._episode_title:
                    if not await self._terminal_body_shells_clear(page):
                        stable_checks = 0
                        previous_signature = None
                    else:
                        signature = ("end", terminal["title"], terminal["bounds"])
                        stable_checks = stable_checks + 1 if signature == previous_signature else 0
                        if stable_checks >= self.render_stable_checks:
                            if not self._captured_indices:
                                raise UnknownPageStateError(
                                    "ComicFUZ end panel appeared before any body capture"
                                )
                            if self._captured_indices != list(self._body_page_indices):
                                raise UnknownPageStateError(
                                    "ComicFUZ end panel appeared before the verified body prefix was complete"
                                )
                            self._require_extra_tail_end()
                            self._ended = True
                            self._advance_pending = False
                            await self._cleanup_source_observer()
                            return
                        previous_signature = signature
                else:
                    stable_checks = 0
                    previous_signature = None
            await page.wait_for_timeout(self.render_poll_ms)
        raise PageChangeTimeoutError(
            "ComicFUZ page turn did not reach a stable next page or end panel"
        )

    @_cleanup_observer_on_failure
    async def capture_page(self, page: Page) -> tuple[CaptureResult, ...] | None:
        self._assert_direct_rental_guard_healthy()
        rows = await self._active_page_rows(page)
        self._validate_page_group(rows)
        if any(not row["ready"] for row in rows):
            raise UnknownPageStateError("ComicFUZ full visible spread is not ready for capture")
        self._require_supported_group_size(rows)
        self._require_complete_initial_group(rows)
        body_rows = self._body_rows(rows)
        if not body_rows or any(row.get("role") != "body" for row in body_rows):
            raise UnknownPageStateError("ComicFUZ spread has no verified body page to capture")
        numbers = tuple(int(row["number"]) for row in body_rows)
        self._require_expected_sequence(numbers)
        initial_signature = self._body_signature(rows)
        locator = page.locator(self.page_selector)
        captures: list[CaptureResult] = []
        for row in body_rows:
            source_url = str(row["src"])
            width = int(row["naturalWidth"])
            height = int(row["naturalHeight"])
            source_bytes = await self._source_bytes_for(source_url)
            result = (
                capture_comicfuz_source_bytes(
                    source_bytes,
                    expected_width=width,
                    expected_height=height,
                )
                if source_bytes is not None
                else None
            )
            if result is None:
                result = await self._native_canvas_capture(locator.nth(int(row["index"])), row)
            captures.append(result)

        current_rows = await self._active_page_rows(page)
        if self._body_signature(current_rows) != initial_signature:
            raise UnknownPageStateError("ComicFUZ page changed during capture")
        if not await self._reader_route_is_target(page):
            raise UnknownPageStateError("ComicFUZ reader identity changed during capture")
        self._assert_direct_rental_guard_healthy()
        await self._validate_reader_identity(page)
        if numbers != tuple(
            range(len(self._captured_indices), len(self._captured_indices) + len(numbers))
        ):
            raise UnknownPageStateError("ComicFUZ capture would skip or repeat body pages")
        self._captured_indices.extend(numbers)
        self._last_captured_group = numbers
        self._last_rendered_group = tuple(int(row["number"]) for row in rows)
        self._last_captured_proofs = {
            int(row["number"]): (
                str(row["src"]),
                int(row["naturalWidth"]),
                int(row["naturalHeight"]),
            )
            for row in rows
        }
        return tuple(captures)

    async def _source_bytes_for(self, source_url: str) -> bytes | None:
        if not source_url.startswith(_BLOB_PREFIX):
            return None
        response = self._source_responses.get(source_url)
        if response is None:
            return None
        for attempt in range(self.source_response_retries + 1):
            task = self._source_response_tasks.get(source_url)
            if task is None:
                task = asyncio.create_task(self._read_source_response(response))
                self._source_response_tasks[source_url] = task
                task.add_done_callback(
                    lambda completed, url=source_url: self._discard_failed_source_read(
                        url, completed
                    )
                )
            try:
                done, _ = await asyncio.wait(
                    {task}, timeout=self.source_response_timeout_ms / 1000
                )
                if done:
                    try:
                        data = task.result()
                    except (asyncio.CancelledError, Exception):  # noqa: BLE001
                        data = None
                else:
                    data = None
                    task.cancel()
                    await asyncio.wait({task}, timeout=0.1)
                    if self._source_response_tasks.get(source_url) is task:
                        self._source_response_tasks.pop(source_url, None)
            except asyncio.CancelledError:
                task.cancel()
                await asyncio.wait({task}, timeout=0.1)
                if self._source_response_tasks.get(source_url) is task:
                    self._source_response_tasks.pop(source_url, None)
                self._source_responses.pop(source_url, None)
                raise
            if data is not None:
                return data
            if attempt < self.source_response_retries:
                if self._source_response_tasks.get(source_url) is task:
                    self._source_response_tasks.pop(source_url, None)
                continue
            if self._source_response_tasks.get(source_url) is task:
                self._source_response_tasks.pop(source_url, None)
            self._source_responses.pop(source_url, None)
        return None

    async def _native_canvas_capture(self, locator: Locator, row: dict[str, Any]) -> CaptureResult:
        expected = {
            "alt": row["alt"],
            "src": row["src"],
            "width": row["naturalWidth"],
            "height": row["naturalHeight"],
        }
        try:
            data_url = await locator.evaluate(
                """(element, expected) => {
                  const rect = element.getBoundingClientRect();
                  const current = {
                    alt: element.alt || '', src: element.currentSrc || element.src || '',
                    width: element.naturalWidth, height: element.naturalHeight
                  };
                  if (!element.complete || !element.naturalWidth || !element.naturalHeight
                      || JSON.stringify(current) !== JSON.stringify(expected)
                      || !(rect.right > 0 && rect.left < innerWidth && rect.bottom > 0 && rect.top < innerHeight))
                    throw new Error('selected image changed or is not active');
                  const canvas = document.createElement('canvas');
                  canvas.width = element.naturalWidth; canvas.height = element.naturalHeight;
                  const context = canvas.getContext('2d', {alpha: false});
                  if (!context) throw new Error('native canvas unavailable');
                  context.drawImage(element, 0, 0, canvas.width, canvas.height);
                  const output = canvas.toDataURL('image/png');
                  const after = {
                    alt: element.alt || '', src: element.currentSrc || element.src || '',
                    width: element.naturalWidth, height: element.naturalHeight
                  };
                  if (JSON.stringify(after) !== JSON.stringify(expected))
                    throw new Error('selected image changed during native readback');
                  return output;
                }""",
                expected,
            )
        except Exception as exc:
            raise UnknownPageStateError(
                "ComicFUZ viewer-delivered image bytes and native pixel readback are unavailable"
            ) from exc
        if not isinstance(data_url, str) or not data_url.startswith("data:image/png;base64,"):
            raise UnknownPageStateError("ComicFUZ native pixel readback was not a PNG")
        try:
            result = capture_png_bytes(base64.b64decode(data_url.split(",", 1)[1], validate=True))
        except (ValueError, binascii.Error) as exc:
            raise UnknownPageStateError("ComicFUZ native pixel readback is malformed") from exc
        if (result.width, result.height) != (row["naturalWidth"], row["naturalHeight"]):
            raise UnknownPageStateError(
                "ComicFUZ native pixel dimensions do not match the selected image"
            )
        return result

    async def _validate_reader_identity(
        self,
        page: Page,
        *,
        allow_initial_manifest_loading: bool = False,
        allow_cached_manifest_at_end: bool = False,
        terminal_title: str | None = None,
    ) -> bool:
        self._assert_direct_rental_guard_healthy()
        if not await self._reader_route_is_target(page):
            raise UnknownPageStateError("ComicFUZ reader route differs from the verified target")
        snapshot = await self._read_viewer_snapshot(page)
        if (
            snapshot.get("ssr_mode") == "full"
            and snapshot.get("legacy_manifest_state") == "malformed"
        ):
            raise UnknownPageStateError(
                "ComicFUZ first-party viewer page-role manifest is malformed"
            )
        empty_ssr = snapshot.get("ssr_mode") == "empty_viewer"
        binding = None
        document_time_origin = snapshot.get("document_time_origin")
        if empty_ssr:
            binding = self._empty_ssr_entry_binding(page)
            if binding is None:
                raise UnknownPageStateError(
                    "ComicFUZ empty viewer SSR lacks a bound public-free, rental, or ticket entry"
                )
            cached_identity = self._empty_ssr_reader_identity
            if (
                type(document_time_origin) not in {float, int}
                or document_time_origin <= 0
                or (
                    cached_identity is not None
                    and (cached_identity.binding is not binding
                         or cached_identity.document_time_origin != document_time_origin)
                )
            ):
                raise UnknownPageStateError("ComicFUZ empty SSR reader document changed")
            runtime_state = snapshot.get("runtime_state")
            if runtime_state == "missing":
                cached = await self._empty_ssr_identity_for_end(
                    page,
                    snapshot,
                    allow_cached_manifest_at_end=allow_cached_manifest_at_end,
                    terminal_title=terminal_title,
                )
                if cached is not None:
                    snapshot.update(cached)
                elif allow_initial_manifest_loading and not self._initialized:
                    return False
                else:
                    raise UnknownPageStateError("ComicFUZ viewer runtime identity is unavailable")
            elif runtime_state != "valid":
                raise UnknownPageStateError(
                    "ComicFUZ viewer runtime identity is ambiguous or malformed"
                )
            if snapshot.get("runtime_state") == "valid":
                identity = {
                    "chapter_id": snapshot.get("runtime_chapter_id"),
                    "work_id": snapshot.get("runtime_work_id"),
                    "episode_title": snapshot.get("runtime_episode_title"),
                    "episode_subtitle": snapshot.get("runtime_episode_subtitle"),
                    "work_title": snapshot.get("runtime_work_title"),
                    "viewer_chapter_id": snapshot.get("runtime_chapter_id"),
                    "pages": snapshot.get("runtime_pages"),
                    "is_first_page_blank": snapshot.get("runtime_is_first_page_blank"),
                }
                snapshot.update(identity)
            else:
                identity = {
                    "chapter_id": snapshot.get("cached_chapter_id"),
                    "work_id": snapshot.get("cached_work_id"),
                    "episode_title": snapshot.get("cached_episode_title"),
                    "episode_subtitle": snapshot.get("cached_episode_subtitle"),
                    "work_title": snapshot.get("cached_work_title"),
                    "viewer_chapter_id": snapshot.get("cached_chapter_id"),
                    "pages": None,
                    "is_first_page_blank": None,
                }
                snapshot.update(identity)
        elif snapshot.get("ssr_mode") != "full":
            raise UnknownPageStateError("ComicFUZ first-party viewer SSR is malformed")
        if (
            snapshot.get("chapter_id") != self._chapter_id
            or snapshot.get("work_id") != self._work_id
            or snapshot.get("episode_title") != self._expected_episode_title
        ):
            raise UnknownPageStateError(
                "ComicFUZ first-party work or episode metadata differs from the free listing row"
            )
        subtitle = snapshot.get("episode_subtitle")
        if not isinstance(subtitle, str):
            raise UnknownPageStateError("ComicFUZ first-party episode subtitle is malformed")
        expected_viewer_title = " ".join(f"{self._expected_episode_title} {subtitle}".split())
        if (
            empty_ssr
            and snapshot.get("runtime_state") == "valid"
            and snapshot.get("runtime_dom_title") != expected_viewer_title
        ):
            raise UnknownPageStateError(
                "ComicFUZ viewer title differs from its bound native chapter"
            )
        if self._expected_viewer_title is None:
            self._expected_viewer_title = expected_viewer_title
        elif self._expected_viewer_title != expected_viewer_title:
            raise UnknownPageStateError("ComicFUZ first-party episode subtitle changed")
        work_title = snapshot.get("work_title")
        if not isinstance(work_title, str) or not work_title.strip():
            raise UnknownPageStateError("ComicFUZ first-party work title is unavailable")
        if self._output_title is None:
            self._output_title = work_title
        elif self._output_title != work_title:
            raise UnknownPageStateError("ComicFUZ first-party work title changed during the crawl")

        manifest_available = True
        pages = snapshot.get("pages")
        if pages is not None:
            is_first_page_blank = snapshot.get("is_first_page_blank")
            if not isinstance(is_first_page_blank, bool):
                raise UnknownPageStateError(
                    "ComicFUZ first-page layout flag is missing or malformed"
                )
            body_indices, extra_index = _classify_viewer_pages(pages)
            if self._chapter_id != snapshot.get("viewer_chapter_id"):
                raise UnknownPageStateError("ComicFUZ viewer page list belongs to another episode")
            if (
                extra_index is not None and len(pages) == extra_index + 6
                and (is_first_page_blank != (extra_index == 1) or extra_index % 2 == 0)
            ):
                raise UnknownPageStateError(
                    "ComicFUZ four extra pages conflict with the first-page layout"
                )
            if (
                extra_index is not None and len(pages) == extra_index + 7
                and (extra_index != 1 or not is_first_page_blank)
            ):
                raise UnknownPageStateError(
                    "ComicFUZ five extra pages require the verified single blank-first body"
                )
            if extra_index is None and len(body_indices) % 2 != (1 if is_first_page_blank else 0):
                raise UnknownPageStateError(
                    "ComicFUZ body-page parity conflicts with the first-page layout"
                )
            initial_body_indices = (0,) if is_first_page_blank else (0, 1)
            if not set(initial_body_indices).issubset(body_indices):
                raise UnknownPageStateError(
                    "ComicFUZ first-page layout flag conflicts with its body-page manifest"
                )
            if self._viewer_pages is None:
                self._viewer_pages = pages
                self._body_page_indices = body_indices
                self._extra_page_index = extra_index
                self._is_first_page_blank = is_first_page_blank
                self._initial_body_indices = initial_body_indices
            elif (
                pages != self._viewer_pages
                or body_indices != self._body_page_indices
                or extra_index != self._extra_page_index
                or is_first_page_blank != self._is_first_page_blank
            ):
                raise UnknownPageStateError("ComicFUZ viewer page-role manifest changed")
        elif self._viewer_pages is None:
            if allow_initial_manifest_loading:
                return False
            raise UnknownPageStateError("ComicFUZ first-party viewer page-role manifest is unavailable")
        elif allow_initial_manifest_loading and not self._initialized:
            # Hydration can replace the initial image fibers after the first
            # manifest read. Wait for the same bound manifest before capture.
            return False
        elif allow_cached_manifest_at_end:
            manifest_available = False
        else:
            raise UnknownPageStateError("ComicFUZ established viewer page-role manifest disappeared")

        if self._episode_title is not None:
            current_title = await self._read_episode_title(page)
            if current_title != self._episode_title:
                raise UnknownPageStateError("ComicFUZ episode title changed during the crawl")
        if binding is not None and snapshot.get("runtime_state") == "valid":
            self._empty_ssr_reader_identity = _EmptySsrReaderIdentity(
                binding=binding,
                document_time_origin=document_time_origin,
                work_id=self._work_id or "",
                chapter_id=self._chapter_id or "",
                episode_title=self._expected_episode_title or "",
                episode_subtitle=subtitle,
                work_title=work_title,
                viewer_title=self._expected_viewer_title,
            )
        return manifest_available

    async def _empty_ssr_identity_for_end(
        self,
        page: Page,
        snapshot: dict[str, Any],
        *,
        allow_cached_manifest_at_end: bool,
        terminal_title: str | None,
    ) -> dict[str, str] | None:
        cached = self._empty_ssr_reader_identity
        binding = self._empty_ssr_entry_binding(page)
        if not (
            allow_cached_manifest_at_end
            and cached is not None
            and binding is cached.binding
            and snapshot.get("document_time_origin") == cached.document_time_origin
            and snapshot.get("ssr_mode") == "empty_viewer"
            and terminal_title == cached.viewer_title
            and self._episode_title == cached.viewer_title
            and self._expected_viewer_title == cached.viewer_title
            and self._viewer_pages is not None
            and self._captured_indices == list(self._body_page_indices)
            and self._work_id == cached.work_id
            and self._chapter_id == cached.chapter_id
        ):
            return None
        if await self._read_episode_title(page) != cached.viewer_title:
            return None
        if not await self._terminal_body_shells_clear(page):
            return None
        return {
            "cached_work_id": cached.work_id,
            "cached_chapter_id": cached.chapter_id,
            "cached_episode_title": cached.episode_title,
            "cached_episode_subtitle": cached.episode_subtitle,
            "cached_work_title": cached.work_title,
        }

    async def _read_viewer_snapshot(self, page: Page) -> dict[str, Any]:
        try:
            snapshot = await asyncio.wait_for(
                page.evaluate(
                    r"""args => {
                      const own = (value, key) => value !== null && typeof value === 'object'
                        && Object.prototype.hasOwnProperty.call(value, key);
                      const isObject = value => value !== null && typeof value === 'object'
                        && !Array.isArray(value);
                      const norm = value => String(value || '').trim().replace(/\s+/g, ' ');
                      const emptyPlainObject = value => isObject(value)
                        && Object.getPrototypeOf(value) === Object.prototype
                        && Object.keys(value).length === 0;
                      const scripts = [...document.querySelectorAll('#__NEXT_DATA__')];
                      let next = null;
                      let ssrMode = 'invalid';
                      let props = null, pageProps = null, data = null;
                      if (scripts.length === 1 && scripts[0].tagName === 'SCRIPT'
                          && scripts[0].type === 'application/json') {
                        try { next = JSON.parse(scripts[0].textContent || ''); }
                        catch (_) { next = null; }
                      }
                      if (isObject(next) && isObject(next.props)) {
                        props = next.props;
                        pageProps = own(props, 'pageProps') ? props.pageProps : null;
                        data = isObject(pageProps) && own(pageProps, 'data') ? pageProps.data : null;
                        const exactEmptyViewer = next.page === '/manga/viewer/[chapterId]'
                          && own(next, 'query') && emptyPlainObject(next.query)
                          && own(props, 'pageProps') && emptyPlainObject(pageProps);
                        ssrMode = exactEmptyViewer ? 'empty_viewer' : 'full';
                      }
                      const images = [...document.querySelectorAll('img[class*="G54Y0W_page"]')];
                      const titleElements = [...document.querySelectorAll(args.titleSelector)];
                      const visible = element => {
                        if (!element || element.getClientRects().length === 0) return false;
                        for (let node = element; node; node = node.parentElement) {
                          const style = getComputedStyle(node);
                          if (node.hidden || style.display === 'none'
                              || style.visibility === 'hidden' || style.visibility === 'collapse'
                              || Number(style.opacity) === 0) return false;
                        }
                        const rect = element.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                      };
                      const visibleTitles = titleElements.filter(visible);
                      const domTitle = visibleTitles.length === 1
                        ? norm(visibleTitles[0].innerText) : null;
                      const refs = new Set();
                      let firstImageWeb = null;
                      let malformedRuntimeProp = false;
                      const collect = element => {
                        const fiberKey = Object.keys(element).find(key => key.startsWith('__reactFiber$'));
                        let fiber = fiberKey ? element[fiberKey] : null;
                        for (let depth = 0; fiber && depth < 35; depth++, fiber = fiber.return) {
                          const props = fiber.memoizedProps;
                          if (isObject(props) && own(props, 'webMangaViewerData')) {
                            const candidate = props.webMangaViewerData;
                            if (isObject(candidate)) refs.add(candidate);
                            else malformedRuntimeProp = true;
                            if (images.includes(element) && firstImageWeb === null
                                && candidate !== null && typeof candidate === 'object')
                              firstImageWeb = candidate;
                          }
                        }
                      };
                      for (const image of images) collect(image);
                      for (const title of titleElements) collect(title);
                      const web = refs.size === 1 ? [...refs][0] : null;
                      let runtimeState = malformedRuntimeProp ? 'invalid'
                        : (refs.size > 1 || visibleTitles.length > 1 ? 'ambiguous'
                          : (refs.size === 0 ? 'missing' : 'invalid'));
                      let runtime = null;
                      const mapPages = sourcePages => sourcePages.map(slot => {
                        if (!isObject(slot)) return {role:'unsupported'};
                        const keys = Object.keys(slot);
                        if (keys.length !== 1) return {role:'unsupported'};
                        if (keys[0] === 'image') {
                          const image = slot.image;
                          if (!isObject(image)) return {role:'unsupported'};
                          const ownsExtra = own(image, 'isExtraPage');
                          const ownsLink = own(image, 'urlScheme');
                          const link = image.urlScheme;
                          return {
                            role:'image',
                            is_extra: ownsExtra ? image.isExtraPage : null,
                            has_link: ownsLink && typeof link === 'string' && link.trim().length > 0,
                            link_metadata_valid: !ownsLink || (typeof link === 'string' && link.trim().length > 0),
                            width: Number(image.imageWidth), height: Number(image.imageHeight)
                          };
                        }
                        if (keys[0] === 'googleAds') return {role:'google_ads'};
                        if (keys[0] === 'lastPage') return {role:'last_page'};
                        return {role:'unsupported'};
                      });
                      let legacyPages = null;
                      let legacyViewerChapterId = null;
                      let legacyFirstPageBlank = null;
                      let legacyManifestState = 'missing';
                      const legacySource = firstImageWeb?.viewerData?.pages;
                      if (Array.isArray(legacySource)) {
                        legacyManifestState = 'valid';
                        legacyViewerChapterId = String(firstImageWeb.chapterId ?? '');
                        legacyPages = mapPages(legacySource);
                        const flag = firstImageWeb.viewerData?.isFirstPageBlank;
                        if (typeof flag === 'boolean') legacyFirstPageBlank = flag;
                      } else if (firstImageWeb !== null) {
                        legacyManifestState = 'malformed';
                      }
                      if (web) {
                        const manga = web.manga;
                        const groups = web.chapters;
                        const sourcePages = web.viewerData?.pages;
                        const groupsComplete = Array.isArray(groups) && groups.length > 0
                          && Array.from({length:groups.length}, (_, i) => i).every(i => own(groups, i)
                            && isObject(groups[i]) && Array.isArray(groups[i].chapters)
                            && groups[i].chapters.length > 0
                            && Array.from({length:groups[i].chapters.length}, (_, j) => j)
                              .every(j => own(groups[i].chapters, j)
                                && isObject(groups[i].chapters[j])
                                && own(groups[i].chapters[j], 'chapterId')
                                && Number.isSafeInteger(groups[i].chapters[j].chapterId)
                                && groups[i].chapters[j].chapterId > 0));
                        const chapters = groupsComplete
                          ? groups.flatMap(group => group.chapters) : [];
                        const chapterIds = chapters.map(chapter => chapter.chapterId);
                        const chapterIdsUnique = new Set(chapterIds).size === chapterIds.length;
                        const matches = chapters.filter(chapter =>
                          chapter.chapterId === args.targetChapterId);
                        let subtitle = null;
                        let subtitleValid = false;
                        if (matches.length === 1) {
                          const chapter = matches[0];
                          if (own(chapter, 'chapterSubName')
                              && typeof chapter.chapterSubName === 'string') {
                            subtitle = chapter.chapterSubName;
                            subtitleValid = true;
                          } else if (!own(chapter, 'chapterSubName')
                              && 'chapterSubName' in chapter) {
                            const prototype = Object.getPrototypeOf(chapter);
                            const descriptor = prototype
                              ? Object.getOwnPropertyDescriptor(prototype, 'chapterSubName') : null;
                            if (descriptor && own(descriptor, 'value')
                                && descriptor.value === '' && typeof descriptor.value === 'string') {
                              subtitle = '';
                              subtitleValid = true;
                            }
                          }
                        }
                        const target = matches.length === 1 ? matches[0] : null;
                        const mangaIdValid = isObject(manga) && own(manga, 'mangaId')
                          && Number.isSafeInteger(manga.mangaId)
                          && manga.mangaId === args.targetWorkId;
                        const mangaNameValid = isObject(manga) && own(manga, 'mangaName')
                          && typeof manga.mangaName === 'string' && manga.mangaName.trim().length > 0;
                        const webChapterValid = own(web, 'chapterId')
                          && Number.isSafeInteger(web.chapterId)
                          && web.chapterId === args.targetChapterId;
                        const chapterNameValid = target !== null && own(target, 'chapterMainName')
                          && typeof target.chapterMainName === 'string'
                          && target.chapterMainName.trim().length > 0;
                        const pageFlag = web.viewerData?.isFirstPageBlank;
                        const pageShapeValid = Array.isArray(sourcePages)
                          && typeof pageFlag === 'boolean';
                        const nativeIdentityValid = mangaIdValid && mangaNameValid && webChapterValid
                          && groupsComplete && chapterIdsUnique && matches.length === 1 && chapterNameValid
                          && norm(target?.chapterMainName) === args.expectedEpisodeTitle
                          && subtitleValid && pageShapeValid;
                        const valid = nativeIdentityValid
                          && visibleTitles.length === 1 && domTitle !== null;
                        if (malformedRuntimeProp) runtimeState = 'invalid';
                        else if (refs.size > 1 || visibleTitles.length > 1) runtimeState = 'ambiguous';
                        else if (refs.size === 0) runtimeState = 'missing';
                        else if (!nativeIdentityValid) runtimeState = 'invalid';
                        else if (visibleTitles.length === 0 || domTitle === null) runtimeState = 'missing';
                        else runtimeState = valid ? 'valid' : 'invalid';
                        if (valid) {
                          runtime = {
                            work_id:String(manga.mangaId),
                            chapter_id:String(web.chapterId),
                            episode_title:norm(target.chapterMainName),
                            episode_subtitle:norm(subtitle),
                            work_title:norm(manga.mangaName),
                            pages:mapPages(sourcePages),
                            is_first_page_blank:pageFlag,
                            viewer_chapter_id:String(web.chapterId),
                            dom_title:domTitle,
                            chapter_count:chapters.length
                          };
                        }
                      }
                      const runtimeValid = runtime !== null && refs.size === 1
                        && !malformedRuntimeProp;
                      const ssrData = isObject(data) ? data : null;
                      const ssrChapterId = isObject(pageProps) && own(pageProps, 'chapterId')
                        ? String(pageProps.chapterId ?? '') : '';
                      const ssrWorkId = ssrData && own(ssrData, 'mangaId')
                        ? String(ssrData.mangaId ?? '') : '';
                      return {
                        ssr_mode:ssrMode,
                        document_time_origin:performance.timeOrigin,
                        legacy_manifest_state:legacyManifestState,
                        ssr_page:isObject(next) && typeof next.page === 'string' ? next.page : null,
                        chapter_id:ssrChapterId,
                        work_id:ssrWorkId,
                        episode_title:ssrData && typeof ssrData.chapterMainName === 'string'
                          ? norm(ssrData.chapterMainName) : '',
                        episode_subtitle:ssrData && ssrData.chapterSubName == null ? ''
                          : (ssrData && typeof ssrData.chapterSubName === 'string'
                            ? norm(ssrData.chapterSubName) : null),
                        work_title:ssrData && typeof ssrData.mangaName === 'string'
                          ? norm(ssrData.mangaName) : '',
                        viewer_chapter_id:legacyViewerChapterId,
                        is_first_page_blank:legacyFirstPageBlank,
                        pages:legacyPages,
                        runtime_state:runtimeValid ? 'valid' : runtimeState,
                        runtime_work_id:runtime?.work_id ?? null,
                        runtime_chapter_id:runtime?.chapter_id ?? null,
                        runtime_episode_title:runtime?.episode_title ?? null,
                        runtime_episode_subtitle:runtime?.episode_subtitle ?? null,
                        runtime_work_title:runtime?.work_title ?? null,
                        runtime_pages:runtime?.pages ?? null,
                        runtime_is_first_page_blank:runtime?.is_first_page_blank ?? null,
                        runtime_dom_title:runtime?.dom_title ?? null,
                        runtime_chapter_count:runtime?.chapter_count ?? null,
                        runtime_reference_count:refs.size
                      };
                    }""",
                    {
                        "titleSelector": self.viewer_title_selector,
                        "targetChapterId": int(self._chapter_id or "0"),
                        "targetWorkId": int(self._work_id or "0"),
                        "expectedEpisodeTitle": self._expected_episode_title or "",
                    },
                ),
                timeout=3,
            )
        except (PlaywrightTimeoutError, TimeoutError) as exc:
            raise UnknownPageStateError("ComicFUZ first-party viewer metadata could not be read") from exc
        if not isinstance(snapshot, dict):
            raise UnknownPageStateError("ComicFUZ first-party viewer metadata is malformed")
        # Discovery normalizes listing labels with split/join. Use the same
        # rule for native titles before comparing them to that bound label.
        if isinstance(snapshot.get("episode_title"), str):
            snapshot["episode_title"] = " ".join(snapshot["episode_title"].split())
        return snapshot

    async def _reader_route_is_target(self, page: Page) -> bool:
        self._assert_direct_rental_guard_healthy()
        if self._chapter_id is None or not is_target_viewer_url(
            page.url, chapter_id=str(self._chapter_id)
        ):
            return False
        if is_canonical_viewer_url(page.url, chapter_id=str(self._chapter_id)):
            return True
        return (
            self._ticket_reader_binding_matches(page)
            and self._quota_resource == "work_ticket"
            and is_ticket_viewer_url(page.url, chapter_id=str(self._chapter_id))
        )

    async def _read_episode_title(self, page: Page) -> str | None:
        locator = page.locator(self.viewer_title_selector)
        if await locator.count() != 1 or not await locator.is_visible():
            return None
        value = " ".join((await locator.inner_text()).split())
        return value or None

    async def _all_page_rows(self, page: Page) -> list[dict[str, Any]]:
        locator = page.locator(self.page_selector)
        try:
            rows = await asyncio.wait_for(
                locator.evaluate_all(
                    """elements => elements.map((element, index) => {
                      const rect = element.getBoundingClientRect();
                      let visible = !!element.getClientRects().length;
                      for (let node = element; node && visible; node = node.parentElement) {
                        const style = getComputedStyle(node);
                        visible = !node.hidden && style.display !== 'none'
                          && style.visibility !== 'hidden' && style.visibility !== 'collapse'
                          && Number(style.opacity) !== 0;
                      }
                      const shown = visible && rect.width > 0 && rect.height > 0;
                      const intersects = shown
                        && rect.right > 0 && rect.left < innerWidth
                        && rect.bottom > 0 && rect.top < innerHeight;
                      const fullyVisible = intersects && rect.left >= 0 && rect.top >= 0
                        && rect.right <= innerWidth && rect.bottom <= innerHeight;
                      const proof = [];
                      let visualSafe = true;
                      let overflowClipped = false;
                      const near = (a, b) => Math.abs(a - b) < 0.01;
                      const imageStyle = getComputedStyle(element);
                      const fit = imageStyle.objectFit || 'fill';
                      if (fit === 'cover' || !['fill', 'contain', 'scale-down'].includes(fit))
                        visualSafe = false;
                      if (fit === 'fill' && element.naturalWidth > 0 && element.naturalHeight > 0
                          && rect.height > 0
                          && !near(rect.width / rect.height, element.naturalWidth / element.naturalHeight))
                        visualSafe = false;
                      for (let node = element; node && visualSafe; node = node.parentElement) {
                        const style = getComputedStyle(node);
                        const transform = style.transform;
                        let transformProof = 'none';
                        if (transform !== 'none') {
                          try {
                            const matrix = new DOMMatrixReadOnly(transform);
                            if (!matrix.is2D || matrix.a <= 0 || matrix.d <= 0
                                || !near(matrix.b, 0) || !near(matrix.c, 0)) {
                              visualSafe = false;
                            } else {
                              transformProof = [matrix.a, matrix.d, matrix.e, matrix.f].join(',');
                            }
                          } catch (_) { visualSafe = false; }
                        }
                        const backdrop = style.backdropFilter || style.webkitBackdropFilter || 'none';
                        const mask = style.maskImage || style.webkitMaskImage || 'none';
                        const clipPath = style.clipPath || style.webkitClipPath || 'none';
                        const radii = ['borderTopLeftRadius','borderTopRightRadius',
                          'borderBottomLeftRadius','borderBottomRightRadius']
                          .map(key => style[key] || '0px');
                        const rounded = radii.some(value => value.split(/\\s+/)
                          .some(part => Number.parseFloat(part) > 0));
                        const rotate = style.rotate || 'none';
                        const scale = style.scale || 'none';
                        const translate = style.translate || 'none';
                        const perspective = style.perspective || 'none';
                        if (style.filter !== 'none' || backdrop !== 'none'
                            || mask !== 'none' || clipPath !== 'none'
                            || rotate !== 'none' || scale !== 'none' || translate !== 'none'
                            || perspective !== 'none' || style.clip !== 'auto'
                            || style.mixBlendMode !== 'normal' || !near(Number(style.opacity), 1))
                          visualSafe = false;
                        if (rounded && (node === element
                            || (style.overflowX !== 'visible' || style.overflowY !== 'visible')))
                          visualSafe = false;
                        if (node !== element
                            && (style.overflowX !== 'visible' || style.overflowY !== 'visible')) {
                          const clip = node.getBoundingClientRect();
                          const left = clip.left + node.clientLeft;
                          const top = clip.top + node.clientTop;
                          const right = left + node.clientWidth;
                          const bottom = top + node.clientHeight;
                          if (rect.left < left - 0.5 || rect.top < top - 0.5
                              || rect.right > right + 0.5 || rect.bottom > bottom + 0.5)
                            overflowClipped = true;
                        }
                        proof.push([style.filter, backdrop, mask,
                          clipPath, rotate, scale, translate, perspective, style.clip,
                          style.mixBlendMode, style.opacity, transformProof,
                          style.overflowX, style.overflowY].join(':'));
                      }
                      const match = /^page_(\\d+)$/.exec(element.alt || '');
                      return {
                        index, alt: element.alt || '', number: match ? Number(match[1]) : null,
                        src: element.currentSrc || element.src || '',
                        x: rect.x, y: rect.y, width: rect.width, height: rect.height,
                        naturalWidth: element.naturalWidth, naturalHeight: element.naturalHeight,
                        visualSafe: visualSafe && !overflowClipped,
                        onlyOverflowClipped: visualSafe && overflowClipped,
                        visualProof: [fit, ...proof].join('|'),
                        shown, active: intersects,
                        imageReady: element.complete && element.naturalWidth > 0
                          && element.naturalHeight > 0 && !!(element.currentSrc || element.src),
                        ready: fullyVisible && element.complete && element.naturalWidth > 0
                          && element.naturalHeight > 0 && !!(element.currentSrc || element.src)
                      };
                    })"""
                ),
                timeout=3,
            )
        except (PlaywrightTimeoutError, TimeoutError) as exc:
            raise UnknownPageStateError("ComicFUZ page image state could not be read") from exc
        if not isinstance(rows, list):
            return []
        if rows and self._viewer_pages is None:
            raise UnknownPageStateError("ComicFUZ page images have no verified native page manifest")
        for row in rows:
            number = row.get("number")
            if not isinstance(number, int) or self._viewer_pages is None:
                raise UnknownPageStateError("ComicFUZ rendered image has no exact page index")
            if number < 0 or number >= len(self._viewer_pages):
                raise UnknownPageStateError("ComicFUZ rendered image index is outside the page manifest")
            slot = self._viewer_pages[number]
            if number in self._body_page_indices:
                row["role"] = "body"
            elif (
                self._extra_page_index is not None
                and self._extra_page_index <= number < len(self._viewer_pages) - 2
                and slot.get("is_extra") is True
            ):
                row["role"] = "linked_extra" if slot.get("has_link") else "unlinked_extra"
            else:
                raise UnknownPageStateError("ComicFUZ non-image tail slot appeared as a page image")
            row["descriptorWidth"] = slot.get("width")
            row["descriptorHeight"] = slot.get("height")
            if row.get("imageReady") and (
                int(row.get("naturalWidth") or 0) != slot.get("width")
                or int(row.get("naturalHeight") or 0) != slot.get("height")
            ):
                raise UnknownPageStateError(
                    "ComicFUZ rendered page dimensions differ from the native page descriptor"
                )
        rows.sort(key=lambda row: float(row["x"]), reverse=True)
        return rows

    async def _active_page_rows(
        self,
        page: Page,
        *,
        allow_initial_rewind: bool = False,
    ) -> list[dict[str, Any]]:
        rows = [row for row in await self._all_page_rows(page) if row["active"]]
        if rows:
            self._validate_page_group(rows, allow_initial_rewind=allow_initial_rewind)
        return rows

    @staticmethod
    def _body_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [row for row in rows if row.get("role") == "body"]

    def _manifest_role_at(self, index: int) -> str | None:
        if self._viewer_pages is None or index < 0 or index >= len(self._viewer_pages):
            return None
        if index in self._body_page_indices:
            return "body"
        slot = self._viewer_pages[index]
        if slot.get("role") != "image" or slot.get("is_extra") is not True:
            return None
        linked = slot.get("has_link")
        if type(linked) is not bool:
            return None
        return "linked_extra" if linked else "unlinked_extra"

    def _native_extra_tail_roles(self) -> tuple[str | None, ...]:
        extra = self._extra_page_index
        if extra is None or self._viewer_pages is None or len(self._viewer_pages) < extra + 3:
            return ()
        return tuple(
            self._manifest_role_at(index)
            for index in range(extra, len(self._viewer_pages) - 2)
        )

    def _expected_extra_tail_group(self) -> tuple[int, ...]:
        """Return only the next group in the supported extra-tail layouts."""
        extra = self._extra_page_index
        if (
            extra is None
            or self._viewer_pages is None
            or self._captured_indices != list(self._body_page_indices)
        ):
            return ()
        tail_roles = self._native_extra_tail_roles()
        if tail_roles in {_FOUR_EXTRA_TAIL, _FIVE_EXTRA_TAIL}:
            groups = self._multi_extra_groups(extra)
            if not groups:
                return ()
            advanced = self._advanced_extra_groups
            if advanced:
                if (
                    len(advanced) < len(groups)
                    and advanced == groups[:len(advanced)]
                    and self._last_rendered_group == advanced[-1]
                ):
                    return groups[len(advanced)]
                return ()
            last_body_spread = (0,) if extra == 1 else (extra - 1, extra)
            if (
                not self._advanced_extra_groups
                and self._last_rendered_group == last_body_spread
                and self._last_captured_group == (extra - 1,)
            ):
                return groups[0]
            return ()
        if tail_roles == _LINKED_EXTRA_PAIR:
            next_group = self._linked_extra_pair_group(extra)
            if len(next_group) == 2:
                last_body = (extra - 2, extra - 1)
                last_spread = last_body
            else:
                last_body = (extra - 1,)
                last_spread = (extra - 1, extra)
            if (
                not self._advanced_extra_groups
                and self._last_rendered_group == last_spread
                and self._last_captured_group == last_body
            ):
                return next_group
            return ()
        if len(self._viewer_pages) != extra + 5:
            return ()
        if tail_roles == ("unlinked_extra", "unlinked_extra", "linked_extra"):
            if self._advanced_extra_groups:
                if (
                    self._advanced_extra_groups == ((extra, extra + 1),)
                    and self._last_rendered_group == (extra, extra + 1)
                ):
                    return (extra + 2,)
                return ()
            if self._last_rendered_group == (extra - 1, extra):
                return (extra + 1, extra + 2)
            if (
                self._last_captured_group
                and self._last_rendered_group == self._last_captured_group
                and self._last_captured_group[-1] == extra - 1
            ):
                return (extra, extra + 1)
            return ()
        if tail_roles != ("linked_extra", "unlinked_extra", "linked_extra"):
            return ()
        if self._advanced_extra_groups:
            if (
                self._advanced_extra_groups == ((extra, extra + 1),)
                and self._last_rendered_group == (extra, extra + 1)
            ):
                return (extra + 2,)
            return ()
        if self._last_rendered_group == (extra - 1, extra):
            return (extra + 1, extra + 2)
        if (
            self._last_captured_group
            and self._last_rendered_group == self._last_captured_group
            and self._last_captured_group[-1] == extra - 1
        ):
            return (extra, extra + 1)
        return ()

    def _require_extra_tail_sequence(self, rows: list[dict[str, Any]]) -> None:
        """Require the exact next extra group, or an already advanced stale group."""
        extra = self._extra_page_index
        numbers = tuple(int(row["number"]) for row in rows)
        stale = bool(
            self._advanced_extra_groups
            and numbers == self._advanced_extra_groups[-1] == self._last_rendered_group
        )
        expected_roles = tuple(self._manifest_role_at(number) for number in numbers)
        if (
            not numbers
            or extra is None
            or self._viewer_pages is None
            or len(self._viewer_pages) not in {extra + 4, extra + 5, extra + 6, extra + 7}
            or self._captured_indices != list(self._body_page_indices)
            or (numbers != self._expected_extra_tail_group() and not stale)
            or any(role is None for role in expected_roles)
            or tuple(row.get("role") for row in rows) != expected_roles
        ):
            raise UnknownPageStateError("ComicFUZ extra tail is out of sequence")

    def _linked_extra_pair_group(self, extra: int) -> tuple[int, ...]:
        # `extra` is the first extra's native index and thus the body count.
        # A blank opening leaves one body image on the first spread. The
        # remaining body images fill pairs when the total is odd (blank-first)
        # or even (nonblank-first), leaving both extras together.
        complete_body_spread = extra % 2 == (1 if self._is_first_page_blank else 0)
        return (extra, extra + 1) if complete_body_spread else (extra + 1,)

    @staticmethod
    def _four_extra_groups(extra: int) -> tuple[tuple[int, ...], tuple[int, ...]]:
        # With one blank-first body page, both extra spreads are separate.
        # The nonblank layout includes its first extra in the last body spread.
        if extra == 1:
            return (extra, extra + 1), (extra + 2, extra + 3)
        return (extra + 1, extra + 2), (extra + 3,)

    def _multi_extra_groups(self, extra: int) -> tuple[tuple[int, ...], ...]:
        if self._native_extra_tail_roles() == _FIVE_EXTRA_TAIL:
            # Only the live-observed one-body, blank-first layout is admitted.
            if extra != 1 or self._is_first_page_blank is not True:
                return ()
            return (1, 2), (3, 4), (5,)
        return self._four_extra_groups(extra)

    def _require_extra_tail_end(self) -> None:
        extra = self._extra_page_index
        if extra is None:
            return
        tail_roles = self._native_extra_tail_roles()
        if (
            tail_roles == _LINKED_EXTRA_PAIR
            and self._advanced_extra_groups != (self._linked_extra_pair_group(extra),)
        ):
            raise UnknownPageStateError("ComicFUZ end panel skipped the final linked extra")
        if (
            tail_roles in {_FOUR_EXTRA_TAIL, _FIVE_EXTRA_TAIL}
            and self._advanced_extra_groups != self._multi_extra_groups(extra)
        ):
            raise UnknownPageStateError("ComicFUZ end panel skipped the final extra sequence")

    def _is_pending_transition_overlap(self, rows: list[dict[str, Any]]) -> bool:
        if not self._advance_pending or self._viewer_pages is None or len(rows) not in {3, 4}:
            return False
        if all(row.get("ready") for row in rows):
            return False
        if not self._last_rendered_group or not self._last_captured_group:
            return False

        previous = self._last_rendered_group
        expected_body = self._expected_body_group()
        expected_next = list(expected_body)
        if not expected_body:
            expected_next = list(self._expected_extra_tail_group())
            if not expected_next:
                return False
        else:
            previous_body = tuple(number for number in previous if number in self._body_page_indices)
            if previous_body != self._last_captured_group:
                return False
            if tuple(self._captured_indices[-len(previous_body) :]) != previous_body:
                return False
            if (
                len(expected_body) == 1
                and self._extra_page_index is not None
                and expected_body[-1] == self._body_page_indices[-1]
            ):
                expected_next.append(self._extra_page_index)
        if len(expected_next) > 2:
            return False

        previous_set = set(previous)
        expected_set = set(expected_next)
        if len(previous_set) != len(previous) or len(expected_set) != len(expected_next):
            return False
        if not previous_set.isdisjoint(expected_set):
            return False
        if tuple(previous) != tuple(sorted(previous)) or tuple(expected_next) != tuple(
            sorted(expected_next)
        ):
            return False

        numbers = tuple(row.get("number") for row in rows)
        if (
            any(not isinstance(number, int) for number in numbers)
            or numbers != tuple(sorted(numbers))
            or len(set(numbers)) != len(numbers)
            or numbers != tuple(range(numbers[0], numbers[0] + len(numbers)))
        ):
            return False
        combined = previous_set | expected_set
        if not set(numbers).issubset(combined):
            return False
        if not set(numbers).intersection(previous_set) or not set(numbers).intersection(
            expected_set
        ):
            return False

        expected_roles = {
            number: "body" if number in self._body_page_indices else (
                "linked_extra" if self._viewer_pages[number].get("has_link") else "unlinked_extra"
            )
            for number in combined
        }
        if any(row.get("role") != expected_roles.get(row["number"]) for row in rows):
            return False
        if any(
            not isinstance(row.get("number"), int)
            or not isinstance(row.get("alt"), str)
            or not row.get("alt")
            or row.get("role") not in {"body", "linked_extra", "unlinked_extra"}
            or float(row.get("width") or 0) <= 0
            or float(row.get("height") or 0) <= 0
            for row in rows
        ):
            return False

        # A departing page can fit inside the viewport while the slider clips it.
        # This exception lets the turn keep polling for the next spread.
        for row in rows:
            if row.get("ready"):
                number = row["number"]
                verified_outgoing = (
                    number in previous_set
                    and self._last_captured_proofs.get(number)
                    == (row.get("src"), row.get("naturalWidth"), row.get("naturalHeight"))
                )
                self._validate_page_row(row, allow_overflow_clip=verified_outgoing)
        return True

    def _assert_direct_rental_guard_healthy(self) -> None:
        if self._direct_rental_guard_check is not None:
            self._direct_rental_guard_check()

    async def _terminal_body_shells_clear(self, page: Page) -> bool:
        shells = [row for row in await self._all_page_rows(page) if row["shown"]]
        if not shells:
            return True
        if not self._last_rendered_group:
            return False
        shell_numbers = tuple(
            sorted(int(row["number"]) for row in shells if isinstance(row["number"], int))
        )
        if len(shell_numbers) != len(shells) or shell_numbers != tuple(
            sorted(self._last_rendered_group)
        ):
            return False
        for row in shells:
            number = int(row["number"])
            proof = self._last_captured_proofs.get(number)
            if (
                row["active"]
                or not row["imageReady"]
                or proof != (str(row["src"]), int(row["naturalWidth"]), int(row["naturalHeight"]))
            ):
                return False
        return True

    def _validate_page_group(
        self,
        rows: list[dict[str, Any]],
        *,
        allow_initial_rewind: bool = False,
    ) -> None:
        if not rows or len(rows) > 2:
            raise UnknownPageStateError("ComicFUZ visible page spread has an unsupported shape")
        for row in rows:
            ComicFuzAdapter._validate_page_row(row)
        numbers = [int(row["number"]) for row in rows]
        if len(numbers) != len(set(numbers)) or numbers != sorted(numbers):
            raise UnknownPageStateError("ComicFUZ spread has duplicate or reversed page identities")
        if len(rows) == 2 and numbers[1] != numbers[0] + 1:
            raise UnknownPageStateError("ComicFUZ spread page identities are not contiguous")
        roles = [row.get("role") for row in rows]
        initial_uul_rewind = bool(
            allow_initial_rewind
            and not self._initialized
            and not self._captured_indices
            and self._native_extra_tail_roles()
            == ("unlinked_extra", "unlinked_extra", "linked_extra")
        )
        if roles in (
            ["body"], ["body", "body"], ["unlinked_extra", "linked_extra"],
            ["linked_extra", "unlinked_extra"], ["linked_extra"],
        ):
            return
        extra = self._extra_page_index
        if tuple(roles) == _LINKED_EXTRA_PAIR and extra is not None:
            tail_roles = self._native_extra_tail_roles()
            if (
                tail_roles == _LINKED_EXTRA_PAIR
                and tuple(numbers) == self._linked_extra_pair_group(extra)
            ):
                return
            groups = self._multi_extra_groups(extra)
            if (
                tail_roles in {_FOUR_EXTRA_TAIL, _FIVE_EXTRA_TAIL} and extra == 1
                and groups and tuple(numbers) == groups[0]
            ):
                return
        if roles == ["body", "linked_extra"]:
            if numbers[1] != numbers[0] + 1:
                raise UnknownPageStateError(
                    "ComicFUZ linked extra is not joined to the final spread"
                )
            return
        if roles == ["body", "unlinked_extra"]:
            extra = self._extra_page_index
            body_indices = self._body_page_indices
            numbers_tuple = tuple(numbers)
            before_last_body = bool(
                extra is not None
                and self._native_extra_tail_roles()
                    == ("unlinked_extra", "unlinked_extra", "linked_extra")
                and numbers_tuple == (extra - 1, extra)
                and tuple(self._captured_indices) == body_indices[:-1]
                and self._expected_body_group() == (extra - 1,)
            )
            captured_last_body = bool(
                extra is not None
                and self._native_extra_tail_roles()
                    == ("unlinked_extra", "unlinked_extra", "linked_extra")
                and numbers_tuple == (extra - 1, extra)
                and tuple(self._captured_indices) == body_indices
                and self._last_captured_group == (extra - 1,)
                and self._last_rendered_group == numbers_tuple
            )
            initial_final_body_and_extra = bool(
                initial_uul_rewind
                and extra is not None
                and numbers_tuple == (extra - 1, extra)
            )
            if not (before_last_body or captured_last_body or initial_final_body_and_extra):
                raise UnknownPageStateError(
                    "ComicFUZ unlinked extra is not joined to the expected final body page"
                )
            return
        if roles == ["unlinked_extra", "unlinked_extra"]:
            extra = self._extra_page_index
            numbers_tuple = tuple(numbers)
            stale_advanced_group = bool(
                self._advanced_extra_groups
                and numbers_tuple == self._advanced_extra_groups[-1] == self._last_rendered_group
            )
            initial_unlinked_pair = bool(
                initial_uul_rewind
                and extra is not None
                and numbers_tuple == (extra, extra + 1)
            )
            if (
                extra is None
                or self._native_extra_tail_roles()
                    != ("unlinked_extra", "unlinked_extra", "linked_extra")
                or (
                    tuple(self._captured_indices) != self._body_page_indices
                    and not initial_unlinked_pair
                )
                or numbers_tuple != (extra, extra + 1)
                or (
                    numbers_tuple != self._expected_extra_tail_group()
                    and not stale_advanced_group
                    and not initial_unlinked_pair
                )
            ):
                raise UnknownPageStateError(
                    "ComicFUZ unlinked extra pair is not the expected post-body tail group"
                )
            return
        raise UnknownPageStateError("ComicFUZ spread contains an unsupported page-role sequence")

    @staticmethod
    def _validate_page_row(row: dict[str, Any], *, allow_overflow_clip: bool = False) -> None:
        if (
            not isinstance(row.get("number"), int)
            or not isinstance(row.get("alt"), str)
            or row.get("role") not in {"body", "linked_extra", "unlinked_extra"}
            or float(row.get("width") or 0) <= 0
            or float(row.get("height") or 0) <= 0
        ):
            raise UnknownPageStateError("ComicFUZ rendered page identity or role is malformed")
        if row.get("ready") and (
            not row.get("imageReady")
            or not isinstance(row.get("src"), str)
            or not row.get("src")
            or int(row.get("naturalWidth") or 0) <= 0
            or int(row.get("naturalHeight") or 0) <= 0
        ):
            raise UnknownPageStateError("ComicFUZ ready page image lacks a stable source")
        if (
            row.get("ready")
            and row.get("visualSafe") is not True
            and not (allow_overflow_clip and row.get("onlyOverflowClipped") is True)
        ):
            raise UnknownPageStateError(
                "ComicFUZ visible image has an unverified filter, transform, or crop"
            )

    def _require_expected_sequence(self, numbers: tuple[int, ...]) -> None:
        if not numbers:
            raise UnknownPageStateError("ComicFUZ has no active body page identity")
        expected = tuple(
            range(len(self._captured_indices), len(self._captured_indices) + len(numbers))
        )
        if numbers != expected:
            raise UnknownPageStateError("ComicFUZ body page sequence has a gap or repeat")

    @staticmethod
    def _require_supported_group_size(rows: list[dict[str, Any]]) -> None:
        expected = 1 if tuple(int(row["number"]) for row in rows) == (0,) else 2
        if len(rows) != expected:
            raise UnknownPageStateError(
                "ComicFUZ page group does not match the observed reader layout"
            )

    def _expected_body_group(self) -> tuple[int, ...]:
        if self._is_first_page_blank is None or not self._initial_body_indices:
            raise UnknownPageStateError("ComicFUZ first-page layout is not verified")
        if not self._captured_indices:
            return self._initial_body_indices
        remaining = self._body_page_indices[len(self._captured_indices) :]
        return remaining[:2]

    def _require_complete_initial_group(self, rows: list[dict[str, Any]]) -> None:
        if not self._captured_indices:
            actual = tuple(int(row["number"]) for row in self._body_rows(rows))
            if actual != self._initial_body_indices:
                raise UnknownPageStateError(
                    "ComicFUZ first spread does not match its verified native blank-page mode"
                )

    def _identity_for_rows(self, rows: list[dict[str, Any]]) -> ContentIdentity:
        numbers = tuple(int(row["number"]) for row in rows)
        labels = tuple(str(row["alt"]) for row in rows)
        return ContentIdentity(
            page_id="|".join(labels),
            page_number=max(numbers) + 1,
            source_id=self._chapter_id,
        )

    @staticmethod
    def _body_signature(rows: list[dict[str, Any]]) -> tuple[object, ...]:
        return tuple(
            (
                row["alt"],
                row.get("role"),
                row["src"],
                round(float(row["x"])),
                round(float(row["y"])),
                round(float(row["width"])),
                round(float(row["height"])),
                row["naturalWidth"],
                row["naturalHeight"],
                row.get("visualProof"),
                row.get("visualSafe"),
                row["ready"],
            )
            for row in rows
        )

    async def _positive_end_panel(self, page: Page) -> dict[str, Any] | None:
        return await page.evaluate(
            """args => {
              const visible = (element, inViewport = true) => {
                if (!element || element.getClientRects().length === 0) return false;
                for (let node = element; node; node = node.parentElement) {
                  const style = getComputedStyle(node);
                  if (node.hidden || style.display === 'none' || style.visibility === 'hidden'
                      || style.visibility === 'collapse' || Number(style.opacity) === 0) return false;
                }
                const r = element.getBoundingClientRect();
                return r.width > 0 && r.height > 0 && (!inViewport || (
                  r.right > 0 && r.left < innerWidth && r.bottom > 0 && r.top < innerHeight));
              };
              const links = [...document.querySelectorAll(args.nextSelector)]
                .filter(a => (a.innerText || '').trim() === '次の話を読む' && visible(a));
              if (links.length === 0) {
                // Observed latest-episode panel: no next chapter, but a
                // dedicated last-page root with three actions and recommendations.
                if (document.querySelectorAll(args.nextSelector).length
                    || document.querySelectorAll(args.panelSelector).length) return null;
                const roots = [...document.querySelectorAll(args.rootSelector)].filter(root => {
                  if (!visible(root)) return false;
                  const actions = [...root.querySelectorAll(args.actionsSelector)]
                    .filter(e => e.parentElement === root && visible(e));
                  const recommendations = [...root.querySelectorAll(args.recommendationsSelector)]
                    .filter(e => e.parentElement === root && visible(e)
                      && (e.innerText || '').trim()
                        .startsWith('この作品を読んだあなたにおすすめ'));
                  if (actions.length !== 1 || recommendations.length !== 1) return false;
                  const labels = [...actions[0].querySelectorAll(args.actionTextSelector)]
                    .filter(e => visible(e)).map(e => (e.innerText || '').trim());
                  return JSON.stringify(labels) === JSON.stringify(['お気に入り','いいね','コメント']);
                });
                const titles = [...document.querySelectorAll(args.titleSelector)]
                  .filter(e => visible(e, false));
                if (roots.length !== 1 || titles.length !== 1) return null;
                const r = roots[0].getBoundingClientRect();
                return {title:(titles[0].innerText || '').trim().replace(/\\s+/g, ' '),
                  bounds:[Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]};
              }
              if (links.length !== 1) return null;
              const link = links[0];
              const panel = link.parentElement;
              const root = panel?.parentElement;
              if (!panel || !panel.matches(args.panelSelector) || !root?.matches(args.rootSelector)
                  || !visible(panel) || !visible(root)) return null;
              const titles = [...document.querySelectorAll(args.titleSelector)].filter(e => visible(e));
              if (titles.length !== 1) return null;
              const pr = root.getBoundingClientRect();
              const ar = link.getBoundingClientRect();
              const tr = titles[0].getBoundingClientRect();
              return {
                title: (titles[0].innerText || '').trim().replace(/\\s+/g, ' '),
                bounds: [Math.round(pr.x), Math.round(pr.y), Math.round(pr.width), Math.round(pr.height),
                  Math.round(ar.x), Math.round(ar.y), Math.round(ar.width), Math.round(ar.height),
                  Math.round(tr.x), Math.round(tr.y), Math.round(tr.width), Math.round(tr.height)]
              };
            }""",
            {
                "nextSelector": self.next_chapter_selector,
                "panelSelector": self.end_panel_selector,
                "rootSelector": self.end_panel_root_selector,
                "titleSelector": self.viewer_title_selector,
                "actionsSelector": '[class*="ChapterLastPage_lastpage__actions__3actions__"]',
                "actionTextSelector": 'p[class*="ChapterLastPage_action__text__"]',
                "recommendationsSelector": 'div[class*="ChapterLastPage_lastpagetitle__"]',
            },
        )

    async def _wait_for_stable_body(
        self,
        page: Page,
        *,
        allow_initial_rewind: bool = False,
    ) -> list[dict[str, Any]]:
        deadline = asyncio.get_running_loop().time() + self.page_change_timeout_ms / 1000
        previous: tuple[object, ...] | None = None
        stable = 0
        while asyncio.get_running_loop().time() < deadline:
            if not await self._validate_reader_identity(page, allow_initial_manifest_loading=True):
                previous = None
                stable = 0
                await page.wait_for_timeout(self.render_poll_ms)
                continue
            rows = await self._active_page_rows(
                page,
                allow_initial_rewind=allow_initial_rewind,
            )
            if rows and all(row["ready"] for row in rows):
                self._validate_page_group(rows, allow_initial_rewind=allow_initial_rewind)
                numbers = tuple(int(row["number"]) for row in rows)
                if self._is_incomplete_initial_group(numbers):
                    previous = None
                    stable = 0
                    await page.wait_for_timeout(self.render_poll_ms)
                    continue
                signature = self._body_signature(rows)
                stable = stable + 1 if signature == previous else 0
                if stable >= self.render_stable_checks:
                    return rows
                previous = signature
            else:
                previous = None
                stable = 0
            await page.wait_for_timeout(self.render_poll_ms)
        raise PageChangeTimeoutError("ComicFUZ first reader page did not become stable")

    def _is_incomplete_initial_group(self, numbers: tuple[int, ...]) -> bool:
        return (
            len(numbers) < len(self._initial_body_indices)
            and bool(numbers)
            and all(number in self._initial_body_indices for number in numbers)
        )

    async def _rewind_to_first_body(
        self,
        page: Page,
        rows: list[dict[str, Any]],
        *,
        allow_initial_rewind: bool = False,
    ) -> list[dict[str, Any]]:
        if allow_initial_rewind and (self._initialized or self._captured_indices):
            raise UnknownPageStateError(
                "ComicFUZ initial rewind allowance is unavailable after capture"
            )
        previous = rows
        for _ in range(self.max_rewind_turns):
            numbers = tuple(int(row["number"]) for row in previous)
            if numbers == self._initial_body_indices:
                return previous
            if not numbers or numbers[0] <= self._initial_body_indices[0]:
                break
            await page.keyboard.press("ArrowRight")
            deadline = asyncio.get_running_loop().time() + self.page_change_timeout_ms / 1000
            signature = self._body_signature(previous)
            stable = 0
            prior_signature: tuple[object, ...] | None = None
            while asyncio.get_running_loop().time() < deadline:
                if not await self._validate_reader_identity(page, allow_initial_manifest_loading=True):
                    stable = 0
                    prior_signature = None
                    await page.wait_for_timeout(self.render_poll_ms)
                    continue
                current = await self._active_page_rows(
                    page,
                    allow_initial_rewind=allow_initial_rewind,
                )
                if current and all(row["ready"] for row in current):
                    self._validate_page_group(
                        current,
                        allow_initial_rewind=allow_initial_rewind,
                    )
                    current_signature = self._body_signature(current)
                    stable = stable + 1 if current_signature == prior_signature else 0
                    if stable >= self.render_stable_checks and current_signature != signature:
                        current_numbers = tuple(int(row["number"]) for row in current)
                        if not current_numbers or current_numbers[0] >= numbers[0]:
                            raise UnknownPageStateError(
                                "ComicFUZ rewind did not move toward the first page"
                            )
                        if current_numbers[0] < self._initial_body_indices[0]:
                            raise UnknownPageStateError(
                                "ComicFUZ rewind moved before the first body page"
                            )
                        if self._is_incomplete_initial_group(current_numbers):
                            stable = 0
                            prior_signature = current_signature
                            await page.wait_for_timeout(self.render_poll_ms)
                            continue
                        previous = current
                        break
                    prior_signature = current_signature
                await page.wait_for_timeout(self.render_poll_ms)
            else:
                raise PageChangeTimeoutError("ComicFUZ reader position could not be rewound")
        return previous
