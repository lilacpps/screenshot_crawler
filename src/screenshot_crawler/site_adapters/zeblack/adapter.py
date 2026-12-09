"""Production adapter for the Zeblack horizontal chapter viewer."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import ElementHandle, Locator, Page
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from screenshot_crawler.core.access_guard import AccessProfile
from screenshot_crawler.core.capture import CaptureResult
from screenshot_crawler.core.errors import (
    AccessResourceUnavailableError,
    CaptureUnavailableError,
    PageChangeTimeoutError,
    UnknownPageStateError,
    UnsupportedAccessStrategyError,
)
from screenshot_crawler.core.models import AccessStrategy, ContentContext, ContentIdentity
from screenshot_crawler.core.state import PageState
from screenshot_crawler.site_adapters.base import (
    AccessConsumption,
    AccessResourceResolution,
    SiteAdapter,
)
from screenshot_crawler.site_adapters.reader_visibility import has_visible_reader_body
from screenshot_crawler.site_adapters.zeblack.access import zeblack_access_profile
from screenshot_crawler.site_adapters.zeblack.discovery_protobuf import ConsumptionStatus
from screenshot_crawler.site_adapters.zeblack.live_access import (
    ZeblackLiveAccessError,
    ZeblackLiveAccessState,
    canonical_zeblack_chapter_list_url,
    live_access_from_snapshot,
    observe_zeblack_live_access,
)
from screenshot_crawler.site_adapters.zeblack.native_capture import (
    capture_zeblack_source_image,
    is_zeblack_blob_response,
    select_zeblack_active_rows,
)
from screenshot_crawler.site_adapters.zeblack.native_capture import (
    parse_zeblack_page_alt as _parse_zeblack_page_alt,
)

ZEBLACK_VIEWER_HOST = "zebrack-comic.shueisha.co.jp"

_VIEWER_PATH_PREFIX = "/title/"
_IMG_ROWS_SCRIPT = r"""
(elements) => elements.map((element, domOrder) => {
  const rect = element.getBoundingClientRect();
  const style = getComputedStyle(element);
  const visibility = style.visibility;
  const visible = style.display !== "none" && visibility !== "hidden" &&
    visibility !== "collapse" && rect.width > 0 && rect.height > 0;
  const inViewport = rect.right > 0 && rect.left < window.innerWidth &&
    rect.bottom > 0 && rect.top < window.innerHeight;
  return {
    page_alt: element.getAttribute("alt") || "",
    src: element.getAttribute("src") || "",
    current_src: element.currentSrc || element.src || "",
    natural_width: Number(element.naturalWidth) || 0,
    natural_height: Number(element.naturalHeight) || 0,
    visibility,
    visible,
    in_viewport: inViewport,
    dom_order: domOrder,
    x: rect.x,
    y: rect.y,
    width: rect.width,
    height: rect.height,
  };
})
"""
_FOCUS_SCRIPT = r"""
() => {
  const element = document.activeElement;
  if (!element) return {unsafe: false};
  const tag = String(element.tagName || '').toLowerCase();
  return {
    unsafe: ['input', 'textarea', 'select'].includes(tag) || Boolean(element.isContentEditable),
    tag,
    contenteditable: Boolean(element.isContentEditable),
  };
}
"""
_NEXT_CONTENT_SCRIPT = r"""
(elements) => elements.some((element) => {
  const style = getComputedStyle(element);
  const rect = element.getBoundingClientRect();
  if (style.display === "none" || style.visibility === "hidden" ||
      style.visibility === "collapse" || style.opacity === "0" ||
      rect.width <= 0 || rect.height <= 0 || rect.right <= 0 ||
      rect.left >= window.innerWidth || rect.bottom <= 0 ||
      rect.top >= window.innerHeight) return false;
  const text = [element.innerText || '', element.getAttribute('aria-label') || '',
    element.getAttribute('title') || ''].join(' ').replace(/\s+/g, ' ').trim();
  return /次の話\s*を\s*読む|次の話\s*へ|next\s+(?:chapter|episode|content)/i.test(text);
})
"""
_ADVERTISEMENT_SCRIPT = r"""
(elements) => elements.some((element) => {
  const style = getComputedStyle(element);
  const rect = element.getBoundingClientRect();
  if (style.display === "none" || style.visibility === "hidden" ||
      style.visibility === "collapse" || style.opacity === "0" ||
      rect.width <= 0 || rect.height <= 0 || rect.right <= 0 ||
      rect.left >= window.innerWidth || rect.bottom <= 0 ||
      rect.top >= window.innerHeight) return false;
  return Boolean(element.closest(".-KWKsa_spread"));
})
"""
_LAST_PAGE_SCRIPT = r"""
(elements) => elements.some((element) => {
  const style = getComputedStyle(element);
  const rect = element.getBoundingClientRect();
  if (style.display === "none" || style.visibility === "hidden" ||
      style.visibility === "collapse" || style.opacity === "0" ||
      rect.width <= 0 || rect.height <= 0 || rect.right <= 0 ||
      rect.left >= window.innerWidth || rect.bottom <= 0 ||
      rect.top >= window.innerHeight) return false;
  const text = (element.innerText || '').replace(/\s+/g, ' ').trim();
  return text.includes("続きの巻購入で、何度でも読み返し！") ||
    text.includes("次の話を読む");
})
"""
_END_PAGE_SCRIPT = r"""
(elements) => {
  const text = element => (element.textContent || '').replace(/\s+/g, ' ').trim();
  const visible = element => {
    const rect = element.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0 || rect.right <= 0 ||
        rect.left >= window.innerWidth || rect.bottom <= 0 ||
        rect.top >= window.innerHeight) return false;
    for (let node = element; node; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.display === 'none' || style.visibility === 'hidden' ||
          style.visibility === 'collapse' || style.opacity === '0') return false;
    }
    return true;
  };
  // The counter supports the observed end card; it is never an END signal alone.
  // Viewer controls can slide below the viewport, so do not require its visibility.
  const counters = Array.from(document.querySelectorAll('p'))
    .map(element => text(element).match(/^(\d+)\s*\/\s*(\d+)$/)).filter(Boolean);
  if (counters.length !== 1 || Number(counters[0][1]) <= 0 ||
      Number(counters[0][1]) !== Number(counters[0][2])) return false;
  const cards = elements.filter(element => visible(element) &&
    visible(element.closest('.-KWKsa_spread')));
  if (cards.length !== 1) return false;
  const card = cards[0];
  const controls = Array.from(card.querySelectorAll('button, a, [role="button"]'));
  // A hidden/offscreen next control can still be hydrating. Do not call it END.
  if (controls.some(element => /次の話|next\s+(?:chapter|episode|content)/i.test(
    [text(element), element.getAttribute('aria-label') || '',
      element.getAttribute('title') || ''].join(' ')))) return false;
  const hasLabel = label => controls.some(element => visible(element) &&
    Array.from(element.querySelectorAll('p')).some(child =>
      visible(child) && text(child) === label));
  const banners = Array.from(card.querySelectorAll('img')).filter(element => {
    const src = element.getAttribute('src') || '';
    return /^\/assets\/app_appeal-[\w-]+\.png$/.test(src) &&
      element.complete && element.naturalWidth > 0 && visible(element);
  });
  const recommendations = Array.from(card.querySelectorAll('div')).some(element =>
    element.children.length === 0 && visible(element) && text(element) === 'あなたへのおすすめ');
  return banners.length === 1 && hasLabel('コメントする') && hasLabel('お気に入り') &&
    recommendations;
}
"""

_TICKET_ENTRY_TEXT = "チケットを使って読む"
_FREE_TICKET_ENTRY_TEXT = "無料チケットを使って読む"
_TICKET_ENTRY_TEXTS = (_TICKET_ENTRY_TEXT, _FREE_TICKET_ENTRY_TEXT)
_POINT_ENTRY_TEXT = "ポイントを使って読む"
_COIN_ENTRY_TEXT = "コインを使って読む"
_POINT_AND_COIN_ENTRY_TEXT = "アイテムを使って読む"
_PURCHASE_ENTRY_TEXT = "コインを購入する"
_CANCEL_TEXT = "キャンセル"
MAX_MODAL_ANCESTOR_DEPTH = 12
_TICKET_STATUS_VALUES = frozenset(
    {
        int(ConsumptionStatus.TICKET_UNAVAILABLE),
        int(ConsumptionStatus.POINT),
        int(ConsumptionStatus.COIN),
        int(ConsumptionStatus.TICKET_UNAVAILABLE_COIN_ONLY),
    }
)


def validate_zeblack_ticket_control_counts(
    ticket_count: int,
    *,
    point_count: int = 0,
    coin_count: int = 0,
) -> None:
    """Require one unambiguous ticket-only control and no paid controls."""

    if ticket_count != 1 or point_count != 0 or coin_count != 0:
        raise UnsupportedAccessStrategyError(
            "Zeblack ticket entry UI is missing or ambiguous"
        )


@dataclass(frozen=True, slots=True)
class ZeblackViewerIdentity:
    title_id: str
    chapter_id: str

    @property
    def key(self) -> tuple[str, str]:
        return self.title_id, self.chapter_id


def parse_zeblack_viewer_url(url: str) -> ZeblackViewerIdentity | None:
    """Parse only an HTTPS Zeblack ``/title/id/chapter/id/viewer`` URL."""

    if not isinstance(url, str):
        return None
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme.lower() != "https"
        or parsed.hostname != ZEBLACK_VIEWER_HOST
        or port is not None
        or parsed.username is not None
        or parsed.password is not None
    ):
        return None
    parts = parsed.path.split("/")
    if len(parts) != 6 or parts[1] != "title" or parts[3] != "chapter" or parts[5] != "viewer":
        return None
    title_id, chapter_id = parts[2], parts[4]
    if not title_id.isdecimal() or not chapter_id.isdecimal():
        return None
    return ZeblackViewerIdentity(title_id=title_id, chapter_id=chapter_id)


def parse_zeblack_page_alt(value: object) -> int | None:
    """Expose the pure page label parser from the production adapter module."""

    return _parse_zeblack_page_alt(value)


@dataclass
class _PreparedZeblackEntry:
    page: Page
    document: ElementHandle
    source_url: str
    access: ZeblackLiveAccessState
    used: bool = False


class ZeblackAdapter(SiteAdapter):
    page_change_timeout_ms = 10_000
    render_stable_checks = 2
    source_response_wait_timeout_ms = 2_000
    max_blob_responses = 128

    def __init__(self) -> None:
        self._access_strategy: AccessStrategy = "auto"
        self._quota_resource: str | None = None
        self._access_consumption = AccessConsumption()
        self._live_access: ZeblackLiveAccessState | None = None
        self._preexisting_accessible = False
        self._chapter_click_attempted = False
        self._ticket_click_attempted = False
        self._ticket_confirmation_state: str | None = None
        self._target_url: str | None = None
        self._target_viewer: ZeblackViewerIdentity | None = None
        self._target_main_name: str | None = None
        self._initial_context: ContentContext | None = None
        self._output_title: str | None = None
        self._transition_pending = False
        self._transition_stable = False
        self._transition_kind = "idle"
        self._transition_before_signature: tuple[object, ...] | None = None
        self._transition_before_url: str | None = None
        self._capture_mode = "unavailable"
        self._direct_source_success: bool | None = None
        self._direct_source_failure_reason: str | None = None
        self._last_detection_failure: str | None = None
        self._last_active_indices: tuple[int, ...] = ()
        self._source_responses: OrderedDict[str, object] = OrderedDict()
        self._source_response_tasks: OrderedDict[str, asyncio.Task[bytes | None]] = OrderedDict()
        self._listener_page: Page | None = None
        self._prepared_entry: _PreparedZeblackEntry | None = None
        self._protected_source_urls: set[str] = set()
        self._resolution_page_turn_delay_ms = 1000
        self._resolution_blocked_ids: frozenset[str] = frozenset()

    def get_access_profile(self) -> AccessProfile:
        return zeblack_access_profile()

    def get_initialize_timeout_ms(self, default_ms: int) -> int:
        # Quota entry may perform viewer -> chapter list -> viewer -> entry ->
        # content confirmation. Keep this overall bound finite while allowing
        # each bounded phase to use the existing page-change budget.
        return max(default_ms, 4 * self.page_change_timeout_ms)

    async def configure_run(self, page: Page, access_strategy: AccessStrategy) -> None:
        del page
        if access_strategy not in {"auto", "direct", "quota"}:
            raise UnsupportedAccessStrategyError(
                f"ZeblackAdapter does not support access_strategy={access_strategy!r}"
            )
        self._access_strategy = access_strategy
        self._quota_resource = None
        self._access_consumption = AccessConsumption()
        self._live_access = None
        self._preexisting_accessible = False
        self._chapter_click_attempted = False
        self._ticket_click_attempted = False
        self._ticket_confirmation_state = None
        self._target_url = None
        self._target_viewer = None
        self._target_main_name = None

    def resolve_initial_navigation_url(self, source_url: str) -> str:
        """Keep the viewer as the target but enter quota runs via chapter/list."""

        target_viewer = parse_zeblack_viewer_url(source_url)
        self._target_url = source_url
        self._target_viewer = target_viewer
        if self._access_strategy == "quota" and self._quota_resource == "work_ticket":
            if target_viewer is None:
                raise ValueError(
                    "Zeblack quota/work_ticket requires a strict viewer source URL"
                )
            return canonical_zeblack_chapter_list_url(target_viewer.title_id)
        return source_url

    async def configure_quota_resource(
        self, page: Page, quota_resource: str | None
    ) -> None:
        del page
        if quota_resource not in {None, "work_ticket"}:
            raise UnsupportedAccessStrategyError(
                f"ZeblackAdapter does not support quota_resource={quota_resource!r}"
            )
        if quota_resource is not None and self._access_strategy != "quota":
            raise UnsupportedAccessStrategyError(
                "Zeblack quota_resource requires access_strategy='quota'"
            )
        if self._access_strategy == "quota" and quota_resource != "work_ticket":
            raise UnsupportedAccessStrategyError(
                "Zeblack quota access requires quota_resource='work_ticket'"
            )
        self._quota_resource = quota_resource

    def configure_access_resource_resolution(
        self, *, timeout_ms: int, page_turn_delay_ms: int,
        blocked_external_ids: frozenset[str] = frozenset(),
    ) -> int:
        from screenshot_crawler.site_adapters.zeblack.recovery import RECOVERY_TIMEOUT_MS

        self._resolution_page_turn_delay_ms = page_turn_delay_ms
        self._resolution_blocked_ids = blocked_external_ids
        return max(timeout_ms, RECOVERY_TIMEOUT_MS)

    async def resolve_access_resource_candidates(
        self,
        page: Page,
        candidates: tuple[object, ...],
        quota_resource: str,
        *,
        timeout_ms: int = 15_000,
    ) -> AccessResourceResolution | None:
        self._prepared_entry = None
        if quota_resource != "work_ticket":
            raise UnsupportedAccessStrategyError(
                f"ZeblackAdapter does not support quota_resource={quota_resource!r}"
            )
        from screenshot_crawler.site_adapters.zeblack.access_resolver import (
            resolve_zeblack_work_ticket_candidates,
        )

        snapshots = {}
        resolution = await resolve_zeblack_work_ticket_candidates(
            page,
            candidates,  # type: ignore[arg-type]
            timeout_ms=timeout_ms,
            selected_snapshots=snapshots,
            page_turn_delay_ms=self._resolution_page_turn_delay_ms,
            blocked_external_ids=self._resolution_blocked_ids,
        )
        if len(resolution.selected_source_ids) == 1:
            source_id = resolution.selected_source_ids[0]
            selected = next(item for item in candidates if item.source_id == source_id)
            document = snapshots[source_id].document
            if document is None:
                raise UnknownPageStateError("Zeblack resolver document is unavailable")
            self._prepared_entry = _PreparedZeblackEntry(
                page, document, selected.locator,
                live_access_from_snapshot(snapshots[source_id], chapter_id=selected.external_id),
            )
        return resolution

    async def adopt_prepared_access_entry(self, page: Page, source_url: str) -> bool:
        prepared = self._prepared_entry
        if prepared is None:
            raise UnknownPageStateError("Zeblack prepared snapshot is unavailable")
        if prepared.used:
            raise UnknownPageStateError("Zeblack prepared snapshot was already used")
        prepared.used = True
        target = self._target_viewer
        if (
            page is not prepared.page
            or source_url != prepared.source_url
            or self._access_strategy != "quota"
            or self._quota_resource != "work_ticket"
            or target is None
            or target.title_id != prepared.access.title_id
            or target.chapter_id != prepared.access.chapter_id
            or str(page.url) != canonical_zeblack_chapter_list_url(target.title_id)
        ):
            raise UnknownPageStateError("Zeblack prepared snapshot identity changed")
        try:
            same_document = await prepared.document.evaluate(
                "node => node.isConnected && node === document.documentElement"
            )
        except Exception as exc:
            raise UnknownPageStateError("Zeblack prepared snapshot document changed") from exc
        if not same_document or not prepared.access.target_ticket_available:
            raise UnknownPageStateError("Zeblack prepared snapshot is no longer valid")
        self._live_access = prepared.access
        return True

    def get_access_consumption(self) -> AccessConsumption:
        return self._access_consumption

    async def prepare_page(self, page: Page) -> None:
        await self._clear_source_cache()
        if self._listener_page is not None and callable(
            getattr(self._listener_page, "remove_listener", None)
        ):
            self._listener_page.remove_listener("response", self._handle_source_response)
        page.on("response", self._handle_source_response)
        self._listener_page = page

    def _handle_source_response(self, response: object) -> None:
        if not is_zeblack_blob_response(response):
            return
        url = str(getattr(response, "url", ""))
        if not url or url in self._source_responses:
            return
        try:
            task = asyncio.create_task(self._read_response(response))
        except RuntimeError:
            return
        self._source_responses[url] = response
        self._source_response_tasks[url] = task
        self._trim_source_cache()

    @staticmethod
    async def _read_response(response: object) -> bytes | None:
        try:
            body = await response.body()  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001 - direct capture may fall back
            return None
        return body if isinstance(body, bytes) else None

    def _trim_source_cache(self) -> None:
        while len(self._source_response_tasks) > self.max_blob_responses:
            candidate = next(
                (
                    url
                    for url in self._source_response_tasks
                    if url not in self._protected_source_urls
                ),
                None,
            )
            if candidate is None:
                return
            task = self._source_response_tasks.pop(candidate)
            self._source_responses.pop(candidate, None)
            if not task.done():
                task.cancel()

    async def _clear_source_cache(self) -> None:
        tasks = tuple(self._source_response_tasks.values())
        self._source_response_tasks.clear()
        self._source_responses.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _release_source_urls(self, urls: set[str]) -> None:
        tasks: list[asyncio.Task[bytes | None]] = []
        for url in urls:
            task = self._source_response_tasks.pop(url, None)
            self._source_responses.pop(url, None)
            if task is not None:
                if not task.done():
                    task.cancel()
                tasks.append(task)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _dom_rows(self, page: Page) -> list[dict[str, object]]:
        locator = page.locator("img")
        rows = await asyncio.wait_for(locator.evaluate_all(_IMG_ROWS_SCRIPT), timeout=2)
        return rows if isinstance(rows, list) else []

    async def _active_page_rows(self, page: Page) -> list[dict[str, object]]:
        try:
            rows = select_zeblack_active_rows(await self._dom_rows(page))
        except (ValueError, TimeoutError) as exc:
            self._last_detection_failure = str(exc)
            raise CaptureUnavailableError(
                f"Zeblack active page detection failed: {exc}"
            ) from exc
        self._last_detection_failure = None
        self._last_active_indices = tuple(int(row["page_index"]) for row in rows)
        return rows

    async def _safe_active_page_rows(
        self, page: Page
    ) -> list[dict[str, object]] | None:
        try:
            return await self._active_page_rows(page)
        except CaptureUnavailableError:
            return None

    @staticmethod
    def _row_signature(rows: list[dict[str, object]]) -> tuple[object, ...]:
        return tuple(
            (
                int(row["page_index"]),
                str(row["source_url"]),
                int(row["natural_width"]),
                int(row["natural_height"]),
                round(float(row.get("x", 0))),
                round(float(row.get("y", 0))),
                round(float(row.get("width", 0))),
                round(float(row.get("height", 0))),
            )
            for row in rows
        )

    @staticmethod
    def _page_id(rows: list[dict[str, object]]) -> str | None:
        return "+".join(str(row["page_alt"]) for row in rows) or None

    async def _visible_next_content_signal(self, page: Page) -> bool:
        try:
            controls = page.locator("button, a, [role='button']")
            result = await asyncio.wait_for(
                controls.evaluate_all(_NEXT_CONTENT_SCRIPT), timeout=2
            )
        except Exception:  # noqa: BLE001 - terminal evidence must fail closed
            return False
        return result is True

    async def _visible_advertisement_signal(self, page: Page) -> bool:
        """Detect a visible ad spread without treating unrelated frames as AD."""

        try:
            controls = page.locator(
                ".-KWKsa_spread [data-fluct-ad-script-already-reserved], "
                ".-KWKsa_spread iframe"
            )
            result = await asyncio.wait_for(
                controls.evaluate_all(_ADVERTISEMENT_SCRIPT), timeout=2
            )
        except Exception:  # noqa: BLE001 - ad evidence must fail closed
            return False
        return result is True

    async def _last_page_signal(self, page: Page) -> bool:
        """Detect Zeblack's non-content volume/next-story spreads."""

        try:
            spreads = page.locator(".-KWKsa_spread")
            result = await asyncio.wait_for(
                spreads.evaluate_all(_LAST_PAGE_SCRIPT), timeout=2
            )
        except Exception:  # noqa: BLE001 - interstitial evidence must fail closed
            return False
        return result is True

    async def _end_page_signal(self, page: Page) -> bool:
        """Recognize the observed final-chapter card with no next-story control."""

        try:
            cards = page.locator(".-KWKsa_spread ._b9ZNa_embed")
            result = await asyncio.wait_for(
                cards.evaluate_all(_END_PAGE_SCRIPT), timeout=2
            )
        except Exception:  # noqa: BLE001 - missing end-card evidence must fail closed
            return False
        return result is True

    async def _snapshot(self, page: Page) -> dict[str, object]:
        current_url = str(page.url)
        viewer = parse_zeblack_viewer_url(current_url)
        rows = await self._safe_active_page_rows(page)
        terminal_signal = await self._visible_next_content_signal(page)
        advertisement_signal = await self._visible_advertisement_signal(page)
        last_page_signal = await self._last_page_signal(page)
        end_signal = await self._end_page_signal(page)
        row_signature = self._row_signature(rows) if rows is not None else ()
        return {
            "url": current_url,
            "viewer": viewer,
            "rows": rows,
            "page_id": self._page_id(rows) if rows is not None else None,
            "terminal_signal": terminal_signal,
            "advertisement_signal": advertisement_signal,
            "last_page_signal": last_page_signal,
            "end_signal": end_signal,
            "fingerprint": (
                current_url,
                row_signature,
                tuple(item[1] for item in row_signature),
                terminal_signal,
                advertisement_signal,
                last_page_signal,
                end_signal,
                self._last_detection_failure,
            ),
        }

    async def _wait_for_initial_content(self, page: Page) -> None:
        elapsed_ms = 0
        previous: tuple[object, ...] | None = None
        stable = 0
        while elapsed_ms < self.page_change_timeout_ms:
            rows = await self._safe_active_page_rows(page)
            if rows:
                signature = self._row_signature(rows)
                if signature == previous:
                    stable += 1
                    if stable >= self.render_stable_checks:
                        return
                else:
                    previous = signature
                    stable = 1
            else:
                previous = None
                stable = 0
            await page.wait_for_timeout(100)
            elapsed_ms += 100
        raise PageChangeTimeoutError(
            "Zeblack viewer did not expose stable in-viewport page_N content"
        )

    async def _wait_for_viewer_ready(self, page: Page) -> None:
        """Wait for viewer hydration before a same-page live-access preflight."""

        elapsed_ms = 0
        while elapsed_ms < self.page_change_timeout_ms:
            rows = await self._safe_active_page_rows(page)
            if rows:
                await self._wait_for_initial_content(page)
                return
            if await self._visible_access_gate(page):
                return
            await page.wait_for_timeout(100)
            elapsed_ms += 100
        raise PageChangeTimeoutError("Zeblack viewer did not become ready")

    async def _visible_access_gate(self, page: Page) -> bool:
        """Return whether a known access gate proves viewer hydration."""

        for text in (
            *_TICKET_ENTRY_TEXTS,
            _POINT_ENTRY_TEXT,
            _POINT_AND_COIN_ENTRY_TEXT,
            _COIN_ENTRY_TEXT,
            _PURCHASE_ENTRY_TEXT,
        ):
            if await self._visible_exact_text_count(page, text):
                return True
        return False

    async def _has_preexisting_content(self, page: Page) -> bool:
        """Return true only when content is already observable in the viewer."""

        rows = await self._safe_active_page_rows(page)
        if not rows:
            return False
        await self._wait_for_initial_content(page)
        return True

    @staticmethod
    def _exact_text_locator(page: Page | Locator, text: str) -> Locator:
        return page.get_by_text(text, exact=True)

    async def _visible_exact_text_count(self, page: Page | Locator, text: str) -> int:
        locator = self._exact_text_locator(page, text)
        count = await locator.count()
        visible = 0
        for index in range(count):
            if await locator.nth(index).is_visible():
                visible += 1
        return visible

    async def _exact_leaf_text_matches(
        self, scope: Page | Locator, text: str
    ) -> list[Locator]:
        """Return exact text elements, excluding ancestor text duplicates."""

        # Enumerate descendants and validate textContent ourselves. Playwright's
        # scoped get_by_text can omit a leaf when its row has an exact-text
        # ancestor; the bounded DOM check below keeps the identity unambiguous.
        locator = scope.locator("*")
        matches: list[Locator] = []
        for index in range(await locator.count()):
            candidate = locator.nth(index)
            if (await candidate.text_content() or "").strip() != text:
                continue
            has_exact_child = await candidate.evaluate(
                """element => Array.from(element.children).some(
                    child => (child.textContent || '').trim() === element.textContent.trim()
                )"""
            )
            if not has_exact_child and await candidate.is_visible():
                matches.append(candidate)
        return matches

    async def _visible_exact_leaf_matches(
        self, scope: Page | Locator, text: str
    ) -> list[Locator]:
        """Find visible exact-text leaves without enumerating the DOM."""

        locator = self._exact_text_locator(scope, text)
        matches: list[Locator] = []
        for index in range(await locator.count()):
            candidate = locator.nth(index)
            if not await candidate.is_visible():
                continue
            has_exact_child = await candidate.evaluate(
                """element => Array.from(element.children).some(
                    child => (child.textContent || '').trim() === element.textContent.trim()
                )"""
            )
            if not has_exact_child:
                matches.append(candidate)
        return matches

    async def _visible_ticket_matches(self, scope: Page | Locator) -> list[Locator]:
        matches: list[Locator] = []
        for text in _TICKET_ENTRY_TEXTS:
            matches.extend(await self._visible_exact_leaf_matches(scope, text))
        return matches

    async def _validate_ticket_control(self, scope: Locator) -> Locator:
        """Validate one exact ticket control inside a bounded DOM scope."""

        matches: list[Locator] = []
        for text in _TICKET_ENTRY_TEXTS:
            matches.extend(await self._exact_leaf_text_matches(scope, text))
        if len(matches) != 1:
            raise UnsupportedAccessStrategyError(
                "Zeblack ticket entry control is ambiguous"
            )
        ticket = matches[0]
        if not await ticket.is_visible() or not await ticket.is_enabled():
            raise UnsupportedAccessStrategyError(
                "Zeblack ticket entry control is not visible and enabled"
            )
        tag_name = await ticket.evaluate("element => element.tagName.toLowerCase()")
        if tag_name not in {"button", "a", "div"}:
            raise UnsupportedAccessStrategyError(
                f"Zeblack ticket entry control has unsupported tag: {tag_name}"
            )
        if (
            (await ticket.text_content() or "").strip() == _FREE_TICKET_ENTRY_TEXT
            and tag_name != "button"
        ):
            raise UnsupportedAccessStrategyError(
                "Zeblack free ticket entry control is not a button"
            )
        return ticket

    async def _visible_dialog_count(self, page: Page) -> int:
        dialogs = page.locator('[role="dialog"], dialog')
        visible = 0
        for index in range(await dialogs.count()):
            if await dialogs.nth(index).is_visible():
                visible += 1
        return visible

    async def _find_ticket_modal_scope(
        self, page: Page, target_main_name: str
    ) -> Locator | None:
        """Find the smallest visible ticket-anchored modal scope."""

        ticket_matches = await self._visible_ticket_matches(page)
        if not ticket_matches:
            return None
        if len(ticket_matches) != 1:
            raise UnsupportedAccessStrategyError(
                "Zeblack confirmation modal controls are ambiguous"
            )

        ticket = ticket_matches[0]
        free_ticket_ui = (
            (await ticket.text_content() or "").strip() == _FREE_TICKET_ENTRY_TEXT
        )
        scope = ticket.locator("xpath=..")
        for _ in range(MAX_MODAL_ANCESTOR_DEPTH):
            tag_name = (await scope.evaluate("element => element.tagName")).lower()
            if tag_name in {"body", "html"}:
                return None
            if await scope.is_visible():
                scoped_target = await self._visible_exact_leaf_matches(
                    scope, target_main_name
                )
                scoped_ticket = await self._visible_ticket_matches(scope)
                if free_ticket_ui:
                    # Observed 2026-10-15: the free-ticket modal uses an icon
                    # button rather than the legacy exact cancel text.
                    close_buttons = scope.locator('button[aria-label="閉じる"]')
                    scoped_cancel = [
                        close_buttons.nth(index)
                        for index in range(await close_buttons.count())
                        if await close_buttons.nth(index).is_visible()
                    ]
                else:
                    scoped_cancel = await self._visible_exact_leaf_matches(
                        scope, _CANCEL_TEXT
                    )
                if (
                    len(scoped_target) == 1
                    and len(scoped_ticket) == 1
                    and len(scoped_cancel) == 1
                ):
                    point_count = await self._visible_exact_text_count(
                        scope, _POINT_ENTRY_TEXT
                    ) + await self._visible_exact_text_count(
                        scope, _POINT_AND_COIN_ENTRY_TEXT
                    )
                    coin_count = await self._visible_exact_text_count(
                        scope, _COIN_ENTRY_TEXT
                    ) + await self._visible_exact_text_count(
                        scope, _PURCHASE_ENTRY_TEXT
                    )
                    validate_zeblack_ticket_control_counts(
                        1,
                        point_count=point_count,
                        coin_count=coin_count,
                    )
                    await self._validate_ticket_control(scope)
                    return scope
            scope = scope.locator("xpath=..")
        raise UnsupportedAccessStrategyError(
            "Zeblack confirmation modal identity is ambiguous"
        )

    async def _wait_for_ticket_modal(
        self, page: Page, *, target_main_name: str, chapter_list_url: str
    ) -> Locator:
        """Wait for the observed confirmation modal, without selector guessing."""

        elapsed_ms = 0
        while elapsed_ms < self.page_change_timeout_ms:
            if str(page.url) != chapter_list_url:
                raise UnsupportedAccessStrategyError(
                    "Zeblack chapter selection navigated away before confirmation"
                )
            scope = await self._find_ticket_modal_scope(page, target_main_name)
            if scope is not None:
                return scope
            await page.wait_for_timeout(100)
            elapsed_ms += 100
        raise UnsupportedAccessStrategyError(
            "Zeblack confirmation modal did not expose the required controls"
        )

    async def _click_target_chapter(self, page: Page) -> Locator:
        if self._chapter_click_attempted:
            raise UnsupportedAccessStrategyError(
                "Zeblack target chapter action was already attempted"
            )
        if self._target_viewer is None or self._live_access is None:
            raise UnknownPageStateError("Zeblack target chapter identity is unavailable")
        chapter_list_url = canonical_zeblack_chapter_list_url(
            self._target_viewer.title_id
        )
        if str(page.url) != chapter_list_url:
            raise UnknownPageStateError(
                "Zeblack chapter-list identity changed before chapter selection"
            )
        # The ChapterV3 decoder may preserve presentation whitespace in
        # mainName, while the rendered chapter control is matched after
        # trimming DOM text. Normalize the observed label once at this
        # boundary so both the row and the later modal use the same identity.
        target_main_name = self._live_access.target_main_name.strip()
        row = page.locator(f"#chapter{self._target_viewer.chapter_id}")
        elapsed_ms = 0
        while elapsed_ms < self.page_change_timeout_ms:
            row_count = await row.count()
            if row_count > 1:
                raise UnsupportedAccessStrategyError(
                    "Zeblack target chapter row is ambiguous"
                )
            if row_count == 1 and await row.is_visible():
                controls = await self._exact_leaf_text_matches(
                    row, target_main_name
                )
                if len(controls) > 1:
                    raise UnsupportedAccessStrategyError(
                        "Zeblack target chapter mainName is ambiguous"
                    )
                if len(controls) == 1:
                    control = controls[0]
                    break
            wait_ms = min(100, self.page_change_timeout_ms - elapsed_ms)
            if wait_ms <= 0:
                break
            await page.wait_for_timeout(wait_ms)
            elapsed_ms += wait_ms
        else:
            if await row.count() == 1 and await row.is_visible():
                raise UnsupportedAccessStrategyError(
                    "Zeblack target chapter mainName did not become ready"
                )
            raise UnsupportedAccessStrategyError(
                "Zeblack target chapter row did not become ready"
            )

        if await control.evaluate(
            "element => Boolean(element.closest('a[href]'))"
        ):
            raise UnsupportedAccessStrategyError(
                "Zeblack target chapter control is a direct navigation link"
            )
        self._chapter_click_attempted = True
        await control.click(timeout=self.page_change_timeout_ms)
        return await self._wait_for_ticket_modal(
            page,
            target_main_name=target_main_name,
            chapter_list_url=chapter_list_url,
        )

    async def _wait_for_target_viewer_content(self, page: Page) -> None:
        """Confirm navigation to the exact target viewer and stable content."""

        if self._target_viewer is None:
            raise UnknownPageStateError("Zeblack target viewer identity is unavailable")
        elapsed_ms = 0
        while elapsed_ms < self.page_change_timeout_ms:
            current_url = str(page.url)
            current = parse_zeblack_viewer_url(current_url)
            if current is not None:
                if current.key != self._target_viewer.key:
                    raise UnsupportedAccessStrategyError(
                        "Zeblack access entry navigated to a different chapter"
                    )
                await self._wait_for_initial_content(page)
                return
            if parse_zeblack_viewer_url(current_url) is None and not current_url.startswith(
                canonical_zeblack_chapter_list_url(self._target_viewer.title_id)
            ):
                raise UnsupportedAccessStrategyError(
                    "Zeblack access entry navigated to an unexpected URL"
                )
            await page.wait_for_timeout(100)
            elapsed_ms += 100
        raise PageChangeTimeoutError(
            "Zeblack access entry did not navigate to the target viewer"
        )

    async def _goto_target_viewer(self, page: Page) -> None:
        if self._target_url is None or self._target_viewer is None:
            raise UnknownPageStateError("Zeblack target viewer identity is unavailable")
        try:
            await page.goto(
                self._target_url,
                wait_until="commit",
                timeout=self.page_change_timeout_ms,
            )
        except (PlaywrightTimeoutError, TimeoutError) as exc:
            raise PageChangeTimeoutError(
                "Zeblack target viewer navigation did not complete"
            ) from exc
        await self._wait_for_target_viewer_content(page)

    async def _enter_with_work_ticket(
        self, page: Page, *, modal_scope: Locator
    ) -> None:
        if modal_scope is None:
            raise UnsupportedAccessStrategyError(
                "Zeblack Work Ticket entry cannot proceed without a modal scope"
            )
        if self._ticket_click_attempted:
            raise UnsupportedAccessStrategyError(
                "Zeblack ticket action was already attempted"
            )
        if self._target_viewer is None:
            raise UnknownPageStateError("Zeblack viewer identity is unavailable")
        if self._live_access is None:
            raise UnknownPageStateError("Zeblack live access state is unavailable")
        control = await self._validate_ticket_control(modal_scope)
        current_url = canonical_zeblack_chapter_list_url(self._target_viewer.title_id)
        if str(page.url) != current_url:
            raise UnsupportedAccessStrategyError(
                "Zeblack ticket entry control is not on the target chapter list"
            )

        self._ticket_click_attempted = True
        self._ticket_confirmation_state = "click_attempted"
        await control.click(timeout=self.page_change_timeout_ms)
        try:
            await self._wait_for_target_viewer_content(page)
        except BaseException:
            self._ticket_confirmation_state = "unconfirmed"
            raise

        self._ticket_confirmation_state = "confirmed"
        self._access_consumption = AccessConsumption(
            consumed=True,
            resource="work_ticket",
            consumed_at=datetime.now(UTC),
        )

    async def _initialize_quota_entry(
        self, page: Page, *, entry_only: bool
    ) -> None:
        # Selecting a TICKET_AVAILABLE chapter on chapter/list only reveals
        # the confirmation modal. It does not consume a Work Ticket. The
        # consuming action is one of the observed exact ticket controls below;
        # the distinct point action must remain rejected by the fail-closed
        # control-count checks.
        if self._quota_resource != "work_ticket":
            raise UnsupportedAccessStrategyError(
                "Zeblack quota initialization requires work_ticket"
            )
        if self._target_url is None or self._target_viewer is None:
            raise UnknownPageStateError("Zeblack target viewer identity is unavailable")
        if self._live_access is None:
            try:
                self._live_access = await observe_zeblack_live_access(
                    page,
                    title_id=self._target_viewer.title_id,
                    chapter_id=self._target_viewer.chapter_id,
                    timeout_ms=self.page_change_timeout_ms,
                )
            except ZeblackLiveAccessError as exc:
                raise UnknownPageStateError(str(exc)) from exc

        assert self._live_access is not None
        self._target_main_name = self._live_access.target_main_name
        if self._live_access.status_value == int(ConsumptionStatus.TICKET_AVAILABLE):
            modal_scope = await self._click_target_chapter(page)
            await self._enter_with_work_ticket(page, modal_scope=modal_scope)
            return
        if self._live_access.status_value in {
            int(ConsumptionStatus.FREE),
            int(ConsumptionStatus.RENTAL),
        }:
            if entry_only:
                raise AccessResourceUnavailableError(
                    "work_ticket_not_needed",
                    refresh_discovery=self._live_access.status_value == int(ConsumptionStatus.FREE),
                )
            await self._goto_target_viewer(page)
            return
        if self._live_access.status_value in _TICKET_STATUS_VALUES:
            if self._live_access.ticket_available_ids:
                raise AccessResourceUnavailableError(
                    "work_ticket_not_available_for_chapter",
                    stop_resource_pass=False,
                )
            raise AccessResourceUnavailableError(
                "work_ticket_unavailable",
                stop_resource_pass=True,
            )
        raise UnknownPageStateError(
            f"Zeblack live access status is unknown: {self._live_access.status_value}"
        )

    async def initialize(self, page: Page) -> None:
        current_url = str(page.url)
        if self._target_viewer is None:
            viewer = parse_zeblack_viewer_url(current_url)
            if viewer is None:
                raise ValueError("Zeblack page URL is not a strict viewer URL")
            self._target_url = current_url
            self._target_viewer = viewer
        elif self._access_strategy != "quota":
            current_viewer = parse_zeblack_viewer_url(current_url)
            if current_viewer is None or current_viewer.key != self._target_viewer.key:
                raise ValueError("Zeblack page URL is not the canonical target viewer")
        elif current_url != canonical_zeblack_chapter_list_url(
            self._target_viewer.title_id
        ):
            raise ValueError("Zeblack quota entry did not start on chapter/list")
        self._transition_pending = False
        self._transition_stable = False
        self._transition_kind = "idle"
        self._transition_before_signature = None
        self._transition_before_url = None
        self._capture_mode = "unavailable"
        self._direct_source_success = None
        self._direct_source_failure_reason = None
        if self._access_strategy == "quota":
            await self._initialize_quota_entry(page, entry_only=False)
        else:
            await self._wait_for_initial_content(page)
        self._initial_context = await self.get_content_context(page)
        self._output_title = self._initial_context.title

    async def initialize_entry_only(self, page: Page) -> None:
        """Confirm Zeblack access without entering full capture readiness."""

        current_url = str(page.url)
        if self._target_viewer is None:
            viewer = parse_zeblack_viewer_url(current_url)
            if viewer is None:
                raise ValueError("Zeblack page URL is not a strict viewer URL")
            self._target_url = current_url
            self._target_viewer = viewer
        elif self._access_strategy != "quota":
            current_viewer = parse_zeblack_viewer_url(current_url)
            if current_viewer is None or current_viewer.key != self._target_viewer.key:
                raise ValueError("Zeblack page URL is not the canonical target viewer")
        elif current_url != canonical_zeblack_chapter_list_url(
            self._target_viewer.title_id
        ):
            raise ValueError("Zeblack quota entry did not start on chapter/list")
        self._transition_pending = False
        self._transition_stable = False
        self._transition_kind = "idle"
        self._capture_mode = "unavailable"
        self._initial_context = None
        if self._access_strategy == "quota":
            await self._initialize_quota_entry(page, entry_only=True)
        else:
            await self._wait_for_initial_content(page)
        self._initial_context = await self.get_content_context(page)

    async def has_readable_current_episode(self, page: Page, *, source_url: str) -> bool:
        viewer_url = page.url
        expected = parse_zeblack_viewer_url(source_url)
        current = parse_zeblack_viewer_url(viewer_url)
        if expected is None or current is None or current.key != expected.key:
            return False
        if not await has_visible_reader_body(page, viewer_url, 'img[alt^="page_"]'):
            return False
        return not await self._visible_access_gate(page) and page.url == viewer_url

    async def detect_state(self, page: Page) -> PageState:
        current = parse_zeblack_viewer_url(str(page.url))
        if current is None:
            return PageState.UNKNOWN
        if self._target_viewer is not None and current.key != self._target_viewer.key:
            return PageState.NEXT_CONTENT

        rows = await self._safe_active_page_rows(page)
        if rows is None:
            return PageState.UNKNOWN
        if rows:
            return PageState.CONTENT
        if (
            self._transition_stable
            and self._transition_kind == "terminal_end"
            and self._target_viewer is not None
            and current.key == self._target_viewer.key
            and await self._end_page_signal(page)
        ):
            return PageState.END
        if (
            self._transition_stable
            and self._transition_kind in {"advertisement", "last_page"}
            and self._target_viewer is not None
            and current.key == self._target_viewer.key
            and (
                await self._visible_advertisement_signal(page)
                if self._transition_kind == "advertisement"
                else await self._last_page_signal(page)
            )
        ):
            return PageState.AD
        if (
            self._transition_stable
            and self._transition_kind == "terminal_next_content"
            and self._target_viewer is not None
            and current.key == self._target_viewer.key
            and await self._visible_next_content_signal(page)
        ):
            return PageState.NEXT_CONTENT
        return PageState.UNKNOWN

    async def get_capture_target(self, page: Page) -> Locator:
        targets = await self.get_capture_targets(page)
        return targets[0]

    async def get_capture_targets(self, page: Page) -> tuple[Locator, ...]:
        rows = await self._active_page_rows(page)
        self._capture_mode = "locator_fallback"
        targets = page.locator("img")
        return tuple(targets.nth(int(row["dom_order"])) for row in rows)

    async def capture_page(self, page: Page) -> tuple[CaptureResult, ...] | None:
        """Capture every active page from its exact blob response, all-or-none."""

        rows = await self._active_page_rows(page)
        if not rows:
            self._direct_source_success = False
            self._direct_source_failure_reason = "no_active_page_rows"
            raise CaptureUnavailableError("Zeblack has no active page_N images")

        source_urls = {str(row["source_url"]) for row in rows}
        self._protected_source_urls.update(source_urls)
        captures: list[CaptureResult] = []
        used_source_urls: set[str] = set()
        try:
            for row in rows:
                source_url = str(row["source_url"])
                task = self._source_response_tasks.get(source_url)
                if task is None:
                    response = self._source_responses.get(source_url)
                    if response is not None:
                        task = asyncio.create_task(self._read_response(response))
                        self._source_response_tasks[source_url] = task
                if task is None:
                    raise CaptureUnavailableError(
                        f"exact blob response was not observed for {source_url}"
                    )
                try:
                    body = await asyncio.wait_for(
                        asyncio.shield(task),
                        timeout=self.source_response_wait_timeout_ms / 1000,
                    )
                except (TimeoutError, asyncio.CancelledError) as exc:
                    raise CaptureUnavailableError(
                        f"blob response body was unavailable for {source_url}"
                    ) from exc
                if body is None:
                    raise CaptureUnavailableError(
                        f"blob response body was unavailable for {source_url}"
                    )
                try:
                    captures.append(
                        capture_zeblack_source_image(
                            body,
                            expected_width=int(row["natural_width"]),
                            expected_height=int(row["natural_height"]),
                        )
                    )
                except ValueError as exc:
                    raise CaptureUnavailableError(str(exc)) from exc
                used_source_urls.add(source_url)
        except CaptureUnavailableError as exc:
            self._direct_source_success = False
            self._direct_source_failure_reason = str(exc)
            self._capture_mode = "unavailable"
            raise
        finally:
            self._protected_source_urls.difference_update(source_urls)

        self._direct_source_success = True
        self._direct_source_failure_reason = None
        self._capture_mode = "blob_source_native"
        await self._release_source_urls(used_source_urls)
        return tuple(captures)

    async def get_content_identity(self, page: Page) -> ContentIdentity:
        rows = await self._active_page_rows(page)
        chapter_id = self._target_viewer.chapter_id if self._target_viewer else None
        return ContentIdentity(
            page_id=self._page_id(rows),
            page_number=(int(rows[0]["page_index"]) + 1) if rows else None,
            source_id=chapter_id,
        )

    async def get_content_context(self, page: Page) -> ContentContext:
        viewer = parse_zeblack_viewer_url(str(page.url))
        if viewer is None:
            raise ValueError("Zeblack page URL is not a strict viewer URL")
        title: str | None = None
        try:
            raw_title = (await page.title()).strip()
            title = raw_title.split(" | ", 1)[0].strip() or None
        except Exception:  # noqa: BLE001 - title is optional metadata
            title = None
        return ContentContext(
            content_id=viewer.chapter_id,
            work_id=viewer.title_id,
            episode_id=viewer.chapter_id,
            chapter_id=viewer.chapter_id,
            title=title,
        )

    async def go_next(self, page: Page) -> None:
        current = parse_zeblack_viewer_url(str(page.url))
        if (
            current is None
            or self._target_viewer is None
            or current.key != self._target_viewer.key
        ):
            raise PageChangeTimeoutError("Zeblack next-page guard rejected the current URL")
        rows = await self._active_page_rows(page)
        advertisement_ready = (
            self._transition_stable
            and self._transition_kind in {"advertisement", "last_page"}
        )
        if (
            (not rows and not advertisement_ready)
            or self._transition_pending
            or (
                self._transition_stable
                and self._transition_kind in {"terminal_next_content", "terminal_end"}
            )
        ):
            raise PageChangeTimeoutError("Zeblack next-page guard rejected the current state")
        try:
            focus = await page.evaluate(_FOCUS_SCRIPT)
        except Exception as exc:  # do not send a key without safety evidence
            raise PageChangeTimeoutError("Zeblack keyboard focus could not be verified") from exc
        if isinstance(focus, dict) and focus.get("unsafe") is True:
            raise PageChangeTimeoutError("Zeblack ArrowLeft was blocked by focused form content")
        if not isinstance(focus, dict):
            raise PageChangeTimeoutError("Zeblack keyboard focus evidence was unavailable")

        self._transition_before_signature = (await self._snapshot(page))["fingerprint"]  # type: ignore[assignment]
        self._transition_before_url = str(page.url)
        self._transition_pending = True
        self._transition_stable = False
        self._transition_kind = "pending"
        try:
            await page.keyboard.press("ArrowLeft")
        except Exception:
            self._transition_pending = False
            self._transition_kind = "idle"
            raise

    async def wait_for_change(
        self, page: Page, previous_identity: ContentIdentity | None
    ) -> None:
        if previous_identity is None:
            await self._wait_for_initial_content(page)
            return

        before = self._transition_before_signature
        if before is None:
            before = ("previous_identity", previous_identity.page_id)
        elapsed_ms = 0
        changed = False
        previous_fingerprint: tuple[object, ...] | None = None
        stable_checks = 0
        while elapsed_ms < self.page_change_timeout_ms:
            snapshot = await self._snapshot(page)
            fingerprint = snapshot["fingerprint"]
            if fingerprint != before:
                changed = True
            if changed and fingerprint == previous_fingerprint:
                stable_checks += 1
            elif changed:
                previous_fingerprint = fingerprint  # type: ignore[assignment]
                stable_checks = 1
            if changed and stable_checks >= self.render_stable_checks and self._transition_is_valid(
                snapshot, previous_identity
            ):
                self._transition_pending = False
                self._transition_stable = True
                self._transition_kind = self._transition_kind_for(snapshot, previous_identity)
                return
            await page.wait_for_timeout(100)
            elapsed_ms += 100
        raise PageChangeTimeoutError(
            "Zeblack viewer did not produce a changed and stable page transition"
        )

    def _transition_is_valid(
        self, snapshot: dict[str, object], previous_identity: ContentIdentity
    ) -> bool:
        viewer = snapshot.get("viewer")
        if not isinstance(viewer, ZeblackViewerIdentity):
            return True
        if self._target_viewer is not None and viewer.key != self._target_viewer.key:
            return True
        rows = snapshot.get("rows")
        if rows is None:
            return False
        if isinstance(rows, list) and rows:
            return self._page_id(rows) != previous_identity.page_id
        if (
            snapshot.get("advertisement_signal") is True
            or snapshot.get("last_page_signal") is True
        ):
            return viewer.key == (
                self._target_viewer.key if self._target_viewer else viewer.key
            )
        return (
            viewer.key == (self._target_viewer.key if self._target_viewer else viewer.key)
            and (
                snapshot.get("terminal_signal") is True
                or snapshot.get("end_signal") is True
            )
        )

    def _transition_kind_for(
        self, snapshot: dict[str, object], previous_identity: ContentIdentity
    ) -> str:
        viewer = snapshot.get("viewer")
        if (
            isinstance(viewer, ZeblackViewerIdentity)
            and self._target_viewer is not None
            and viewer.key != self._target_viewer.key
        ):
            return "chapter_escape"
        rows = snapshot.get("rows")
        if isinstance(rows, list) and rows and self._page_id(rows) != previous_identity.page_id:
            return "content"
        if snapshot.get("terminal_signal") is True:
            return "terminal_next_content"
        if snapshot.get("end_signal") is True:
            return "terminal_end"
        if snapshot.get("advertisement_signal") is True:
            return "advertisement"
        if snapshot.get("last_page_signal") is True:
            return "last_page"
        return "unknown"

    async def collect_debug_metadata(self, page: Page) -> dict[str, Any]:
        try:
            rows = await self._safe_active_page_rows(page)
            active_indices = [int(row["page_index"]) for row in rows] if rows else []
        except Exception:  # noqa: BLE001 - diagnostics must not replace crawl behavior
            active_indices = list(self._last_active_indices)
        live_access = self._live_access
        return {
            "access_strategy": self._access_strategy,
            "quota_resource": self._quota_resource,
            "live_access": {
                "title_id": live_access.title_id,
                "chapter_id": live_access.chapter_id,
                "target_main_name": live_access.target_main_name,
                "target_status": live_access.status_name,
                "target_status_value": live_access.status_value,
                "ticket_available_count": len(live_access.ticket_available_ids),
                "target_ticket_available": live_access.target_ticket_available,
            }
            if live_access is not None
            else None,
            "preexisting_accessible": self._preexisting_accessible,
            "ticket_click_attempted": self._ticket_click_attempted,
            "ticket_confirmation_state": self._ticket_confirmation_state,
            "access_consumption": {
                "consumed": self._access_consumption.consumed,
                "resource": self._access_consumption.resource,
                "consumed_at": (
                    self._access_consumption.consumed_at.isoformat()
                    if self._access_consumption.consumed_at is not None
                    else None
                ),
            },
            "capture_mode": self._capture_mode,
            "active_page_indices": active_indices,
            "direct_source_success": self._direct_source_success,
            "direct_source_failure_reason": self._direct_source_failure_reason,
            "source_cache_size": len(self._source_response_tasks),
            "transition_state": {
                "pending": self._transition_pending,
                "stable": self._transition_stable,
                "kind": self._transition_kind,
            },
        }

    def get_output_metadata(self) -> dict[str, str | None]:
        return {"title": self._output_title, "author": None, "order": None, "genre": "漫画"}
