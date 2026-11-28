"""Adapter for the Manga ONE image-based chapter viewer.

Manga ONE renders chapter pages as individual ``img`` elements in a
horizontal, right-to-left reader.  The viewer can show one page or a spread;
the adapter returns the currently visible images in reading order and never
captures the surrounding chapter page.
"""

from __future__ import annotations

import asyncio
import re
from urllib.parse import urlparse

from playwright.async_api import Locator, Page
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from screenshot_crawler.core.access_guard import AccessProfile
from screenshot_crawler.core.capture import CaptureResult, capture_locator
from screenshot_crawler.core.errors import (
    AccessEntryNotAttemptedError,
    PageChangeTimeoutError,
    UnsupportedAccessStrategyError,
)
from screenshot_crawler.core.models import AccessStrategy, ContentContext, ContentIdentity
from screenshot_crawler.core.state import PageState
from screenshot_crawler.site_adapters.base import SiteAdapter
from screenshot_crawler.site_adapters.mangaone.access import mangaone_access_profile
from screenshot_crawler.site_adapters.mangaone.discovery import parse_mangaone_chapter_url
from screenshot_crawler.site_adapters.mangaone.login import login_mangaone
from screenshot_crawler.site_adapters.mangaone.native_capture import capture_source_bytes
from screenshot_crawler.site_adapters.reader_visibility import has_visible_reader_body

_PAGE_LABEL = re.compile(r"^page_(?P<number>\d+)$")
_CHAPTER_URL = re.compile(r"/manga/(?P<work_id>[^/]+)/chapter/(?P<chapter_id>[^/?#]+)")
_EPISODE_TITLE = re.compile(
    r"^(?P<title>.+?)\s*第\s*(?P<number>\d+)\s*話"
    r"(?:\s*[（(]\s*(?P<part>前編|後編)\s*[）)])?$"
)


def parse_mangaone_page_number(label: str | None) -> int | None:
    """Convert a Manga ONE page alt label to its zero-based page index."""

    match = _PAGE_LABEL.fullmatch((label or "").strip())
    return int(match.group("number")) if match else None


def order_mangaone_pages(pages: list[tuple[str, float]]) -> tuple[str, ...]:
    """Return visible page labels in Manga ONE's right-to-left order."""

    return tuple(label for label, _ in sorted(pages, key=lambda item: item[1], reverse=True))


def split_mangaone_episode_title(raw_title: str | None) -> tuple[str, str | None]:
    """Return ``(work_title, episode_label)`` from a Manga ONE page title."""

    normalized = " ".join((raw_title or "").split())
    normalized = normalized.split(" | ", 1)[0].strip()
    match = _EPISODE_TITLE.fullmatch(normalized)
    if not match:
        return normalized, None

    episode = f"第{int(match.group('number')):02d}話"
    if match.group("part"):
        episode += f"-{match.group('part')}"
    return match.group("title").strip(), episode


def mangaone_identity_from_pages(
    labels: tuple[str, ...],
    *,
    chapter_id: str | None = None,
) -> ContentIdentity:
    """Build a stable identity for one visible page or spread."""

    numbers = [
        number
        for number in (parse_mangaone_page_number(label) for label in labels)
        if number is not None
    ]
    page_id = "|".join(labels) or None
    return ContentIdentity(
        page_id=page_id,
        page_number=max(numbers) + 1 if numbers else None,
        source_id=chapter_id,
    )


class MangaOneAdapter(SiteAdapter):
    """Image viewer adapter for one Manga ONE chapter."""

    page_change_timeout_ms = 10_000
    render_stable_checks = 3
    advance_retry_count = 2
    end_grace_ms = 2_500
    quota_entry_wait_timeout_ms = 2_000
    quota_entry_poll_interval_ms = 100
    source_response_wait_timeout_ms = 2_000
    source_response_retry_count = 2
    source_response_retry_interval_ms = 100

    viewer_selector = ".viewer-container"
    page_selector = '.viewer-container img[alt^="page_"]'
    terminal_marker_selector = (
        'img[src*="/assets/viewer/dialog/app-guidance-"], '
        '[class*="bg-viewer-last-page"]'
    )
    fullscreen_label = "全画面"

    quota_entry_label = "\u7121\u6599\u30e9\u30a4\u30d5\u3067\u8aad\u3080"

    def __init__(self) -> None:
        self._access_strategy: AccessStrategy = "auto"
        self._quota_entry_clicked = False
        self._initial_url: str | None = None
        self._initial_context: ContentContext | None = None
        self._advance_pending = False
        self._ended = False
        self._output_title: str | None = None
        self._output_order: str | None = None
        self._source_responses: dict[str, object] = {}
        self._source_response_tasks: dict[str, asyncio.Task[bytes | None]] = {}

    def get_access_profile(self) -> AccessProfile:
        return mangaone_access_profile()

    async def prepare_page(self, page: Page) -> None:
        """Record blob response bodies before the chapter navigation starts."""

        tasks = tuple(self._source_response_tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._source_responses.clear()
        self._source_response_tasks.clear()
        page.on("response", self._handle_source_response)

    def _handle_source_response(self, response: object) -> None:
        response_url = str(getattr(response, "url", ""))
        if not response_url.startswith("blob:"):
            return
        request = getattr(response, "request", None)
        resource_type = getattr(request, "resource_type", None)
        if resource_type not in {None, "", "image"}:
            return
        self._source_responses[response_url] = response
        self._source_response_tasks[response_url] = asyncio.create_task(
            self._read_source_response(response)
        )

    @staticmethod
    async def _read_source_response(response: object) -> bytes | None:
        try:
            body = await response.body()  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            return None
        return body if isinstance(body, bytes) else None

    async def _source_bytes_for(self, source_url: str) -> bytes | None:
        """Get source bytes with bounded retries for transient retrieval failures.

        A response may be registered after capture starts, and a response body
        task may finish with ``None`` after a temporary body-read error. In both
        cases the next attempt re-checks the response registry and, when safe,
        starts a fresh body-read task. A timed-out task remains alive during the
        retry window so a later completion can still be used.
        """

        max_attempts = self.source_response_retry_count + 1
        for attempt in range(max_attempts):
            task = self._source_response_tasks.get(source_url)
            if task is None:
                response = self._source_responses.get(source_url)
                if response is not None:
                    task = asyncio.create_task(self._read_source_response(response))
                    self._source_response_tasks[source_url] = task

            if task is not None:
                try:
                    source_bytes = await asyncio.wait_for(
                        asyncio.shield(task),
                        timeout=self.source_response_wait_timeout_ms / 1000,
                    )
                except TimeoutError:
                    # Keep the task alive. It may complete before the next
                    # attempt and is cancelled only after retries are exhausted.
                    source_bytes = None
                except Exception:  # noqa: BLE001
                    source_bytes = None
                if source_bytes is not None:
                    return source_bytes

            if attempt >= max_attempts - 1:
                break

            await asyncio.sleep(self.source_response_retry_interval_ms / 1000)

            # Do not await the same completed failure repeatedly. A fresh
            # response.body() call can recover from a transient body-read
            # exception, while a still-pending task must be retained so a
            # timeout does not destroy its chance to complete successfully.
            task = self._source_response_tasks.get(source_url)
            if task is not None and task.done():
                response = self._source_responses.get(source_url)
                should_retry_body_read = task.cancelled()
                if not should_retry_body_read:
                    try:
                        should_retry_body_read = task.result() is None
                    except Exception:  # noqa: BLE001
                        should_retry_body_read = True
                if response is not None and should_retry_body_read:
                    self._source_response_tasks[source_url] = asyncio.create_task(
                        self._read_source_response(response)
                    )

        task = self._source_response_tasks.get(source_url)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return None

    async def capture_page(self, page: Page) -> tuple[CaptureResult, ...] | None:
        """Prefer original blob bytes, falling back per image to a screenshot."""

        targets = await self._visible_page_images(page)
        if not targets:
            return None

        captures = []
        for locator, row in targets:
            source_url = str(row.get("src") or "")
            source_bytes = await self._source_bytes_for(source_url)
            native_capture = (
                capture_source_bytes(source_bytes) if source_bytes is not None else None
            )
            if native_capture is not None and (
                native_capture.width != int(row.get("naturalWidth", 0))
                or native_capture.height != int(row.get("naturalHeight", 0))
            ):
                native_capture = None
            captures.append(native_capture or await capture_locator(locator))
        return tuple(captures)

    async def login(
        self,
        page: Page,
        *,
        email: str,
        password: str,
        home_url: str = "https://manga-one.com/login",
    ) -> None:
        """Run the site-specific login flow on an existing browser page."""

        await login_mangaone(page, email=email, password=password, home_url=home_url)

    async def configure_run(
        self, page: Page, access_strategy: AccessStrategy
    ) -> None:
        """Store Manga ONE's access intent before the runner navigates."""

        del page
        if access_strategy not in {"auto", "direct", "quota"}:
            raise UnsupportedAccessStrategyError(
                f"MangaOneAdapter does not support access_strategy={access_strategy!r}"
            )
        self._access_strategy = access_strategy
        self._quota_entry_clicked = False

    @staticmethod
    def chapter_parts_from_url(url: str) -> tuple[str | None, str | None]:
        """Return ``(work_id, chapter_id)`` from a Manga ONE chapter URL."""

        match = _CHAPTER_URL.search(urlparse(url).path)
        return (
            (match.group("work_id"), match.group("chapter_id"))
            if match
            else (None, None)
        )

    async def _visible(self, locator: Locator) -> bool:
        try:
            return await asyncio.wait_for(locator.is_visible(timeout=500), timeout=1)
        except (PlaywrightTimeoutError, TimeoutError):
            return False

    async def _page_image_rows(self, page: Page) -> list[dict[str, object]]:
        """Return ready page images that overlap the current viewport."""

        locator = page.locator(self.page_selector)
        try:
            return await asyncio.wait_for(
                locator.evaluate_all(
                    """
                    (elements) => elements.map((element, index) => {
                      const rect = element.getBoundingClientRect();
                      const visible = rect.width > 0 && rect.height > 0 &&
                        rect.right > 0 && rect.left < window.innerWidth &&
                        rect.bottom > 0 && rect.top < window.innerHeight &&
                        element.complete && element.naturalWidth > 0;
                      return {
                        index,
                        alt: element.alt || '',
                        src: element.currentSrc || element.src || '',
                        x: rect.x,
                        y: rect.y,
                        width: rect.width,
                        height: rect.height,
                        naturalWidth: element.naturalWidth,
                        naturalHeight: element.naturalHeight,
                        visible,
                      };
                    }).filter(item => item.visible)
                    """
                ),
                timeout=2,
            )
        except (PlaywrightTimeoutError, TimeoutError):
            return []

    async def _visible_page_images(
        self, page: Page
    ) -> list[tuple[Locator, dict[str, object]]]:
        locator = page.locator(self.page_selector)
        rows = await self._page_image_rows(page)
        result = [(locator.nth(int(row["index"])), row) for row in rows]
        result.sort(key=lambda item: float(item[1]["x"]), reverse=True)
        return result

    async def _page_signature(
        self, page: Page
    ) -> tuple[tuple[str, int, int, int, int], ...]:
        rows = await self._page_image_rows(page)
        ordered = sorted(rows, key=lambda row: float(row["x"]), reverse=True)
        return tuple(
            (
                str(row["alt"]),
                round(float(row["x"])),
                round(float(row["y"])),
                round(float(row["width"])),
                round(float(row["height"])),
            )
            for row in ordered
        )

    async def _visible_terminal_marker(self, page: Page) -> bool:
        """Return whether Manga ONE's terminal viewer UI overlaps the viewport."""

        locator = page.locator(self.terminal_marker_selector)
        try:
            return await asyncio.wait_for(
                locator.evaluate_all(
                    """
                    (elements) => elements.some((element) => {
                      const rect = element.getBoundingClientRect();
                      const style = getComputedStyle(element);
                      return style.display !== 'none' &&
                        style.visibility !== 'hidden' &&
                        rect.width > 0 && rect.height > 0 &&
                        rect.right > 0 && rect.left < window.innerWidth &&
                        rect.bottom > 0 && rect.top < window.innerHeight;
                    })
                    """
                ),
                timeout=2,
            )
        except (PlaywrightTimeoutError, TimeoutError):
            return False

    def _is_initial_chapter(self, page: Page) -> bool:
        if self._initial_url is None:
            return False
        initial_parts = self.chapter_parts_from_url(self._initial_url)
        current_parts = self.chapter_parts_from_url(page.url)
        return (
            initial_parts[0] is not None
            and initial_parts[1] is not None
            and initial_parts == current_parts
        )

    async def _wait_for_render_ready(self, page: Page) -> None:
        elapsed_ms = 0
        stable_checks = 0
        previous: tuple[tuple[str, int, int, int, int], ...] | None = None
        while elapsed_ms < self.page_change_timeout_ms:
            signature = await self._page_signature(page)
            if signature and signature == previous:
                stable_checks += 1
                if stable_checks >= self.render_stable_checks:
                    return
            else:
                stable_checks = 0
            previous = signature
            await page.wait_for_timeout(100)
            elapsed_ms += 100
        raise PageChangeTimeoutError(
            "Manga ONE viewer did not finish loading within the timeout"
        )

    async def _enter_fullscreen_reader(self, page: Page) -> None:
        """Use Manga ONE's own Full Screen control to obtain a Full HD page."""

        button = page.get_by_role("button", name=self.fullscreen_label, exact=True)
        if not await self._visible(button):
            return
        try:
            await button.click(timeout=1_000, no_wait_after=True)
        except PlaywrightTimeoutError:
            return
        await page.wait_for_timeout(200)

    async def _enter_quota_reader(self, page: Page) -> None:
        """Enter the observed Manga ONE free-life reader entry point once."""

        if self._quota_entry_clicked:
            raise PageChangeTimeoutError(
                "Manga ONE quota entry was already attempted in this run"
            )

        entry = page.get_by_role(
            "button",
            name=re.compile(rf"^{re.escape(self.quota_entry_label)}(?:\s|$)"),
        )
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.quota_entry_wait_timeout_ms / 1000
        while True:
            if await entry.count() == 1 and await entry.is_visible():
                break
            remaining = deadline - loop.time()
            if remaining <= 0:
                # No entry click has started here. Only this pre-click failure
                # may tell Batch to withdraw its assumed re-reading grant.
                login = page.get_by_role("button", name="ログインして読む", exact=True)
                if await login.count() == 1 and await self._visible(login):
                    raise AccessEntryNotAttemptedError(
                        "Manga ONE requires login; free-life entry was not attempted"
                    )
                raise AccessEntryNotAttemptedError(
                    "Manga ONE quota entry button was not observed safely; "
                    "free-life entry was not attempted"
                )
            await page.wait_for_timeout(
                min(self.quota_entry_poll_interval_ms, max(1, round(remaining * 1000)))
            )

        self._quota_entry_clicked = True
        try:
            await entry.click(timeout=1_000, no_wait_after=True)
        except PlaywrightTimeoutError as exc:
            raise PageChangeTimeoutError(
                "Manga ONE quota entry button could not be clicked"
            ) from exc

        try:
            await page.locator(self.viewer_selector).wait_for(
                state="visible", timeout=self.page_change_timeout_ms
            )
        except PlaywrightTimeoutError as exc:
            raise PageChangeTimeoutError(
                "Manga ONE quota entry did not reveal the viewer"
            ) from exc

    async def initialize(self, page: Page) -> None:
        self._initial_url = page.url
        self._advance_pending = False
        self._ended = False
        if self._access_strategy == "quota":
            await self._enter_quota_reader(page)
        # The chapter page mounts the reader controls asynchronously. Wait for
        # the first image before looking for the Full Screen control, then wait
        # again because entering Full Screen changes the image geometry.
        await self._wait_for_render_ready(page)
        await self._enter_fullscreen_reader(page)
        await self._wait_for_render_ready(page)
        self._initial_context = await self.get_content_context(page)
        self._output_title, self._output_order = split_mangaone_episode_title(
            self._initial_context.title
        )

    def get_output_metadata(self) -> dict[str, str | None]:
        return {
            "title": self._output_title,
            "order": self._output_order,
            "author": None,
            "genre": "漫画",
        }

    async def has_readable_current_episode(self, page: Page, *, source_url: str) -> bool:
        viewer_url = page.url
        expected = parse_mangaone_chapter_url(source_url)
        if expected is None or parse_mangaone_chapter_url(viewer_url) != expected:
            return False
        if await page.get_by_role("button", name="ログインして読む", exact=True).count():
            return False
        return await has_visible_reader_body(page, viewer_url, self.page_selector)

    async def detect_state(self, page: Page) -> PageState:
        if self._ended:
            return PageState.END

        if self._initial_url is not None:
            initial_work, initial_chapter = self.chapter_parts_from_url(self._initial_url)
            current_work, current_chapter = self.chapter_parts_from_url(page.url)
            if (
                initial_chapter is not None
                and current_chapter is not None
                and (initial_work, initial_chapter) != (current_work, current_chapter)
            ):
                return PageState.NEXT_CONTENT

        if await self._page_image_rows(page):
            return PageState.CONTENT
        if await page.locator(self.page_selector).count():
            return PageState.LOADING
        if await self._visible(page.locator(self.viewer_selector)):
            return PageState.LOADING if self._advance_pending else PageState.UNKNOWN
        return PageState.UNKNOWN

    async def get_capture_target(self, page: Page) -> Locator:
        targets = await self._visible_page_images(page)
        if not targets:
            raise LookupError("Manga ONE content image is not visible")
        return targets[0][0]

    async def get_capture_targets(self, page: Page) -> tuple[Locator, ...]:
        """Return one or two page images, ordered right-to-left."""

        targets = await self._visible_page_images(page)
        if not targets:
            raise LookupError("Manga ONE content image is not visible")
        return tuple(locator for locator, _ in targets)

    async def get_content_identity(self, page: Page) -> ContentIdentity:
        labels = tuple(
            str(row["alt"])
            for row in sorted(
                await self._page_image_rows(page),
                key=lambda row: float(row["x"]),
                reverse=True,
            )
        )
        _, chapter_id = self.chapter_parts_from_url(page.url)
        return mangaone_identity_from_pages(labels, chapter_id=chapter_id)

    async def get_content_context(self, page: Page) -> ContentContext:
        work_id, chapter_id = self.chapter_parts_from_url(page.url)
        title: str | None = None
        try:
            raw_title = (await page.title()).strip()
            title = raw_title.split(" | ", 1)[0].strip() or None
        except (PlaywrightTimeoutError, TimeoutError):
            pass
        return ContentContext(
            content_id=chapter_id,
            work_id=work_id,
            episode_id=chapter_id,
            chapter_id=chapter_id,
            title=title,
        )

    async def go_next(self, page: Page) -> None:
        self._advance_pending = True
        viewer = page.locator(self.viewer_selector)
        box = await viewer.bounding_box()
        if box and box["width"] > 0 and box["height"] > 0:
            try:
                await viewer.click(
                    position={"x": min(80, box["width"] / 10), "y": box["height"] / 2},
                    force=True,
                    timeout=1_000,
                    no_wait_after=True,
                )
                return
            except PlaywrightTimeoutError:
                pass
        await page.mouse.click(50, await page.evaluate("window.innerHeight / 2"))

    async def wait_for_change(
        self,
        page: Page,
        previous_identity: ContentIdentity | None,
    ) -> None:
        if previous_identity is None:
            await self._wait_for_render_ready(page)
            return

        elapsed_ms = 0
        retry_count = 0
        retry_at_ms = self.page_change_timeout_ms // (self.advance_retry_count + 1)
        no_page_since: int | None = None
        terminal_marker_checks = 0
        while elapsed_ms < self.page_change_timeout_ms:
            if self._ended:
                return

            if self._is_initial_chapter(page) and await self._visible_terminal_marker(page):
                terminal_marker_checks += 1
                if terminal_marker_checks >= self.render_stable_checks:
                    self._ended = True
                    self._advance_pending = False
                    return
                await page.wait_for_timeout(100)
                elapsed_ms += 100
                continue
            else:
                terminal_marker_checks = 0

            rows = await self._page_image_rows(page)
            if rows:
                no_page_since = None
                current = await self.get_content_identity(page)
                if current != previous_identity:
                    await self._wait_for_render_ready(page)
                    self._advance_pending = False
                    return
                if retry_count < self.advance_retry_count and elapsed_ms >= retry_at_ms:
                    await self.go_next(page)
                    retry_count += 1
                    retry_at_ms = self.page_change_timeout_ms * (retry_count + 1) // (
                        self.advance_retry_count + 1
                    )
            else:
                if no_page_since is None:
                    no_page_since = elapsed_ms
                if elapsed_ms - no_page_since >= self.end_grace_ms:
                    self._ended = True
                    self._advance_pending = False
                    return

            await page.wait_for_timeout(100)
            elapsed_ms += 100
        raise PageChangeTimeoutError("Manga ONE page did not change within the timeout")
