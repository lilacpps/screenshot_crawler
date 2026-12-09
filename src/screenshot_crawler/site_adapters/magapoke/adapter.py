"""Site adapter for the Magapoke canvas viewer."""

from __future__ import annotations

import asyncio
import re
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Locator, Page
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from screenshot_crawler.core.access_guard import AccessProfile
from screenshot_crawler.core.capture import CaptureResult, capture_locator
from screenshot_crawler.core.errors import (
    AccessResourceUnavailableError,
    PageChangeTimeoutError,
    UnsupportedAccessStrategyError,
)
from screenshot_crawler.core.models import AccessStrategy, ContentContext, ContentIdentity
from screenshot_crawler.core.state import PageState
from screenshot_crawler.patterns.forward_click import ForwardClick, ForwardObservation
from screenshot_crawler.site_adapters.base import AccessConsumption, SiteAdapter
from screenshot_crawler.site_adapters.magapoke.access import magapoke_access_profile
from screenshot_crawler.site_adapters.magapoke.native_capture import (
    MagapokeUrlParts,
    is_magapoke_jpeg_response,
    jpeg_dimensions,
    normalize_source_path,
    parse_magapoke_url,
    reconstruct_jpeg_lossless,
    reconstruct_jpeg_png,
    source_matches_episode,
)
from screenshot_crawler.site_adapters.reader_visibility import has_visible_reader_body

_CANVAS_HOOK = r"""
(() => {
  if (window.__magapokeCaptureState) return;
  const state = {
    offscreenSources: new WeakMap(),
    visibleSources: new WeakMap(),
    sequence: 0,
  };
  // The live CDN uses `.jpeg`; retain `.jpg` compatibility for older URLs.
  const sourcePattern = /^\/static\/web_titles\/[^/]+\/episodes\/[^/]+\/[^/]+\.jpe?g$/i;
  function imageSource(source) {
    if (!(source instanceof HTMLImageElement)) return null;
    const raw = source.currentSrc || source.src || '';
    try {
      const parsed = new URL(raw, location.href);
      if (parsed.hostname !== 'mgpk-cdn.magazinepocket.com' ||
          !sourcePattern.test(parsed.pathname)) return null;
      return {
        sourcePath: parsed.pathname,
        sourceWidth: source.naturalWidth || source.width || 0,
        sourceHeight: source.naturalHeight || source.height || 0,
        sequence: ++state.sequence,
      };
    } catch (_) { return null; }
  }
  function sourceMeta(source) {
    const image = imageSource(source);
    if (image) return { ...image, sourceType: 'HTMLImageElement' };
    return null;
  }
  function offscreenMeta(source, meta) {
    if (!globalThis.OffscreenCanvas || !(source instanceof globalThis.OffscreenCanvas) || !meta) {
      return null;
    }
    return {
      sourcePath: meta.sourcePath,
      sourceWidth: source.width,
      sourceHeight: source.height,
      sourceType: 'OffscreenCanvas',
    };
  }
  function geometry(args, source) {
    const sourceWidth = source && (source.naturalWidth || source.width || 0) || 0;
    const sourceHeight = source && (source.naturalHeight || source.height || 0) || 0;
    if (args.length === 3) {
      return { sx: 0, sy: 0, sw: sourceWidth, sh: sourceHeight,
        dx: Number(args[1]), dy: Number(args[2]), dw: sourceWidth, dh: sourceHeight };
    }
    if (args.length === 5) {
      return { sx: 0, sy: 0, sw: sourceWidth, sh: sourceHeight,
        dx: Number(args[1]), dy: Number(args[2]), dw: Number(args[3]), dh: Number(args[4]) };
    }
    if (args.length === 9) {
      return { sx: Number(args[1]), sy: Number(args[2]), sw: Number(args[3]), sh: Number(args[4]),
        dx: Number(args[5]), dy: Number(args[6]), dw: Number(args[7]), dh: Number(args[8]) };
    }
    return null;
  }
  function drawRecord(ctx, args, sourceInfo) {
    const rect = geometry(args, args[0]);
    if (!sourceInfo || !rect || Object.values(rect).some(value => !Number.isFinite(value))) {
      return null;
    }
    const transform = ctx.getTransform();
    return {
      ...sourceInfo,
      ...rect,
      canvasWidth: ctx.canvas.width,
      canvasHeight: ctx.canvas.height,
      transform: [transform.a, transform.b, transform.c, transform.d, transform.e, transform.f],
      compositeOperation: ctx.globalCompositeOperation,
      filter: ctx.filter,
      imageSmoothingEnabled: ctx.imageSmoothingEnabled,
      sequence: ++state.sequence,
    };
  }
  function isFullCanvasDraw(record) {
    return record && record.sx === 0 && record.sy === 0 &&
      record.sw === record.sourceWidth && record.sh === record.sourceHeight &&
      record.dx === 0 && record.dy === 0 &&
      record.dw === record.canvasWidth && record.dh === record.canvasHeight;
  }
  function copyState(meta) {
    if (!meta) return null;
    return {
      sourcePath: meta.sourcePath,
      sourceWidth: meta.sourceWidth,
      sourceHeight: meta.sourceHeight,
      canvasWidth: meta.canvasWidth,
      canvasHeight: meta.canvasHeight,
      sequence: meta.sequence,
      base: meta.base ? { ...meta.base, transform: [...meta.base.transform] } : null,
      mapping: meta.mapping.map(item => ({ ...item, transform: [...item.transform] })),
      visibleDraw: meta.visibleDraw
        ? { ...meta.visibleDraw, transform: [...meta.visibleDraw.transform] }
        : null,
    };
  }
  const offscreenProto = globalThis.OffscreenCanvasRenderingContext2D &&
    globalThis.OffscreenCanvasRenderingContext2D.prototype;
  if (offscreenProto && offscreenProto.drawImage && !offscreenProto.drawImage.__magapoke) {
    const original = offscreenProto.drawImage;
    function hookedOffscreenDrawImage(...args) {
      const sourceInfo = sourceMeta(args[0]);
      const record = drawRecord(this, args, sourceInfo);
      if (record && this.canvas) {
        let meta = state.offscreenSources.get(this.canvas);
        if (!meta || meta.sourcePath !== record.sourcePath || isFullCanvasDraw(record)) {
          meta = { ...record, base: null, mapping: [] };
          state.offscreenSources.set(this.canvas, meta);
        }
        if (isFullCanvasDraw(record)) meta.base = record;
        else if (meta.mapping.length < 128) meta.mapping.push(record);
      }
      return original.apply(this, args);
    }
    hookedOffscreenDrawImage.__magapoke = true;
    offscreenProto.drawImage = hookedOffscreenDrawImage;
  }
  const canvasProto = CanvasRenderingContext2D.prototype;
  if (canvasProto.drawImage && !canvasProto.drawImage.__magapoke) {
    const original = canvasProto.drawImage;
    function hookedCanvasDrawImage(...args) {
      const source = args[0];
      const meta = source && state.offscreenSources.get(source);
      if (this.canvas) {
        if (meta) {
          const visibleDraw = drawRecord(this, args, offscreenMeta(source, meta));
          const snapshot = copyState(meta);
          snapshot.visibleDraw = visibleDraw;
          state.visibleSources.set(this.canvas, snapshot);
        } else {
          state.visibleSources.delete(this.canvas);
        }
      }
      return original.apply(this, args);
    }
    hookedCanvasDrawImage.__magapoke = true;
    canvasProto.drawImage = hookedCanvasDrawImage;
  }
  function firstContentPageGeometry() {
    const pageItems = [...document.querySelectorAll('.c-viewer__pages-item')];
    const index = pageItems.findIndex(item => [...item.querySelectorAll('.c-viewer__comic canvas')]
      .some(canvas => canvas.width > 0 && canvas.height > 0));
    if (index < 0) return null;
    const itemRect = pageItems[index].getBoundingClientRect();
    const pages = document.querySelector('.c-viewer__pages');
    const pagesRect = pages ? pages.getBoundingClientRect() : null;
    if (!pagesRect) return null;
    return {
      index,
      left: itemRect.left,
      right: itemRect.right,
      viewportLeft: pagesRect.left,
      viewportRight: pagesRect.right,
    };
  }
  window.__magapokeCaptureState = {
    getFirstContentPageIndex() {
      return firstContentPageGeometry()?.index ?? -1;
    },
    getFirstContentPageGeometry() {
      return firstContentPageGeometry();
    },
    getCanvasSources() {
      return [...document.querySelectorAll('.c-viewer__comic canvas')].map((canvas, index) => {
        const rect = canvas.getBoundingClientRect();
        const item = canvas.closest('.c-viewer__pages-item');
        const pageItems = [...document.querySelectorAll('.c-viewer__pages-item')];
        const meta = state.visibleSources.get(canvas) || null;
        const visible = rect.width > 0 && rect.height > 0 && rect.right > 0 &&
          rect.left < window.innerWidth && rect.bottom > 0 && rect.top < window.innerHeight;
        return {
          index, pageIndex: item ? pageItems.indexOf(item) : -1,
          x: rect.x, y: rect.y, width: rect.width, height: rect.height, visible,
          sourcePath: meta && meta.sourcePath || null,
          sourceWidth: meta && meta.sourceWidth || 0,
          sourceHeight: meta && meta.sourceHeight || 0,
          canvasWidth: meta && meta.visibleDraw && meta.visibleDraw.canvasWidth || canvas.width,
          canvasHeight: meta && meta.visibleDraw && meta.visibleDraw.canvasHeight || canvas.height,
          base: meta && meta.base || null,
          mapping: meta && meta.mapping || null,
          visibleDraw: meta && meta.visibleDraw || null,
          sequence: meta && meta.sequence || 0,
        };
      }).filter(row => row.visible);
    }
  };
})();
"""

_PREMIUM_TICKET_COUNT = re.compile(r"^\s*(\d+)\s*枚\s*$")
_WORK_TICKET_TEXT = "作品チケットで読む"
_PREMIUM_TICKET_TEXT = "プレミアムチケットで読む"
_WORK_TICKET_CLASS = "c-btn-icon-primary--ticket"
_PREMIUM_TICKET_CLASS = "c-btn-icon-primary--premium-ticket"
_PREMIUM_TICKET_LABEL = "プレミアムチケット"
_POINT_PURCHASE_TEXT = re.compile(r"^[1-9]\d*ポイントで購入$")


def parse_premium_ticket_count(value: str | None) -> int | None:
    """Parse the exact live `N枚` Premium Ticket value format."""

    if value is None:
        return None
    match = _PREMIUM_TICKET_COUNT.fullmatch(value)
    return int(match.group(1)) if match is not None else None


class MagapokeAdapter(SiteAdapter):
    """Capture one Magapoke episode from its shared browser page."""

    page_change_timeout_ms = 10_000
    render_stable_checks = 3
    advance_retry_count = 2
    source_response_wait_timeout_ms = 2_000
    source_response_retry_count = 2
    source_response_retry_interval_ms = 100
    capture_retry_count = 2
    capture_retry_interval_ms = 100
    max_source_responses = 128
    rewind_max_steps = 32
    confirmation_trace_limit = 128

    viewer_selector = ".c-viewer"
    content_canvas_selector = ".c-viewer__comic canvas"
    access_controls_selector = (
        ".p-episode-purchase a, .p-episode-purchase button, "
        ".p-episode-purchase [role='button'], "
        ".p-episode-purchase input[type='button'], "
        ".p-episode-purchase input[type='submit']"
    )
    next_selector = ".c-viewer__pager-next"
    terminal_selector = ".c-viewer__last"

    def __init__(self) -> None:
        self._access_strategy: AccessStrategy = "auto"
        self._quota_resource: str | None = None
        self._access_consumption = AccessConsumption()
        self._premium_target_url: str | None = None
        self._requested_source_url: str | None = None
        self._premium_preflight_count: int | None = None
        self._initial_url: str | None = None
        self._initial_parts: MagapokeUrlParts | None = None
        self._source_episode: MagapokeUrlParts | None = None
        self._advance_pending = False
        self._forward_click = ForwardClick()
        self._source_responses: dict[str, object] = {}
        self._source_response_tasks: dict[str, asyncio.Task[bytes | None]] = {}
        self._output_title: str | None = None
        self._output_order: str | None = None
        self._confirmation_trace: list[dict[str, Any]] = []
        self._confirmation_poll_count = 0
        self._confirmation_started_monotonic: float | None = None
        self._confirmation_final_observation: str | None = None
        self._preexisting_accessible = False
        self._ticket_click_attempted = False
        self._last_viewer_observation: dict[str, Any] = {}
        self._last_canvas_probe_error: str | None = None
        self._initialization_mode: str | None = None
        self._initial_viewer_recovery: dict[str, Any] = {}

    def get_access_profile(self) -> AccessProfile:
        return magapoke_access_profile()

    def get_initialize_timeout_ms(self, default_ms: int) -> int:
        # Initialization can sequence readiness, click confirmation, viewer
        # setup, and render stabilization. Keep each phase bounded without
        # cancelling the overall operation at the single-phase deadline.
        return max(default_ms, 5 * self.page_change_timeout_ms)

    async def configure_run(
        self, page: Page, access_strategy: AccessStrategy
    ) -> None:
        """Allow direct navigation and defer quota resource validation to its hook."""

        del page
        if access_strategy not in {"auto", "direct", "quota"}:
            raise UnsupportedAccessStrategyError(
                f"MagapokeAdapter does not support access_strategy={access_strategy!r}"
            )
        self._access_strategy = access_strategy
        self._forward_click = ForwardClick()
        self._access_consumption = AccessConsumption()
        self._premium_target_url = None
        self._requested_source_url = None
        self._premium_preflight_count = None
        self._confirmation_trace = []
        self._confirmation_poll_count = 0
        self._confirmation_started_monotonic = None
        self._confirmation_final_observation = None
        self._preexisting_accessible = False
        self._ticket_click_attempted = False
        self._last_viewer_observation = {}
        self._last_canvas_probe_error = None
        self._initialization_mode = None
        self._initial_viewer_recovery = {}

    async def configure_quota_resource(
        self, page: Page, quota_resource: str | None
    ) -> None:
        del page
        if quota_resource not in {None, "work_ticket", "premium_ticket"}:
            raise UnsupportedAccessStrategyError(
                f"MagapokeAdapter does not support quota_resource={quota_resource!r}"
            )
        if quota_resource is not None and self._access_strategy != "quota":
            raise UnsupportedAccessStrategyError(
                "Magapoke quota_resource requires access_strategy='quota'"
            )
        if self._access_strategy == "quota" and quota_resource not in {
            "work_ticket",
            "premium_ticket",
        }:
            raise UnsupportedAccessStrategyError(
                "Magapoke quota access requires a supported ticket resource"
            )
        self._quota_resource = quota_resource

    def get_access_consumption(self) -> AccessConsumption:
        return self._access_consumption

    def resolve_initial_navigation_url(self, source_url: str) -> str:
        self._requested_source_url = source_url
        # An episode may hide both the Premium button and balance at zero.
        # Read the account's semantic balance before opening any episode.
        if self._access_strategy == "quota" and self._quota_resource == "premium_ticket":
            self._premium_target_url = source_url
            return "https://pocket.shonenmagazine.com/my/setting"
        return source_url

    async def _check_premium_account_balance(self, page: Page) -> None:
        panel = page.locator("dl.p-my-setting__data--ticket:visible")
        try:
            await panel.first.wait_for(state="visible", timeout=self.page_change_timeout_ms)
            if await panel.count() != 1:
                raise ValueError("ambiguous Premium account balance")
            label = panel.locator("dt.p-my-setting__data-ttl")
            value = panel.locator("dd.p-my-setting__data-point")
            if await label.count() != 1 or await value.count() != 1:
                raise ValueError("unexpected Premium account balance structure")
            if self._normalized_access_text(await label.inner_text()) != _PREMIUM_TICKET_LABEL:
                raise ValueError("unexpected Premium account balance label")
            text = (await value.inner_text()).strip()
            if re.fullmatch(r"[0-9]+", text) is None:
                raise ValueError("malformed Premium account balance")
            count = int(text)
        except (PlaywrightError, ValueError) as exc:
            raise AccessResourceUnavailableError(
                "premium_ticket_balance_unknown", stop_resource_pass=True
            ) from exc
        self._premium_preflight_count = count
        if count == 0:
            raise AccessResourceUnavailableError(
                "premium_ticket_exhausted", stop_resource_pass=True
            )

    def _record_confirmation_trace(self, record: dict[str, Any]) -> None:
        self._confirmation_trace.append(record)
        if len(self._confirmation_trace) > self.confirmation_trace_limit:
            del self._confirmation_trace[: -self.confirmation_trace_limit]

    async def prepare_page(self, page: Page) -> None:
        for task in self._source_response_tasks.values():
            task.cancel()
        if self._source_response_tasks:
            await asyncio.gather(*self._source_response_tasks.values(), return_exceptions=True)
        self._source_responses.clear()
        self._source_response_tasks.clear()
        await page.add_init_script(_CANVAS_HOOK)
        page.on("response", self._handle_source_response)

    def _handle_source_response(self, response: object) -> None:
        if not is_magapoke_jpeg_response(response):
            return
        path = normalize_source_path(str(getattr(response, "url", "")))
        if path is None or path in self._source_responses:
            return
        if len(self._source_responses) >= self.max_source_responses:
            return
        self._source_responses[path] = response
        self._source_response_tasks[path] = asyncio.create_task(
            self._read_source_response(response)
        )

    @staticmethod
    async def _read_source_response(response: object) -> bytes | None:
        try:
            body = await response.body()  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001 - one image may safely fallback
            return None
        return body if isinstance(body, bytes) else None

    async def _source_bytes_for(self, source_path: str) -> bytes | None:
        for attempt in range(self.source_response_retry_count + 1):
            task = self._source_response_tasks.get(source_path)
            response = self._source_responses.get(source_path)
            if task is None and response is not None:
                task = asyncio.create_task(self._read_source_response(response))
                self._source_response_tasks[source_path] = task
            if task is not None:
                try:
                    body = await asyncio.wait_for(
                        asyncio.shield(task),
                        timeout=self.source_response_wait_timeout_ms / 1000,
                    )
                except Exception:  # noqa: BLE001 - fallback is per canvas
                    body = None
                if body is not None:
                    return body
            if attempt < self.source_response_retry_count:
                await asyncio.sleep(self.source_response_retry_interval_ms / 1000)
                task = self._source_response_tasks.get(source_path)
                if task is not None and task.done() and response is not None:
                    self._source_response_tasks[source_path] = asyncio.create_task(
                        self._read_source_response(response)
                    )
        task = self._source_response_tasks.get(source_path)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return None

    async def _discard_source(self, source_path: str) -> None:
        """Release a source after the current canvas has been resolved."""

        self._source_responses.pop(source_path, None)
        task = self._source_response_tasks.pop(source_path, None)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _canvas_rows(self, page: Page) -> list[dict[str, object]]:
        self._last_canvas_probe_error = None
        try:
            rows = await asyncio.wait_for(
                page.evaluate(
                    """() => window.__magapokeCaptureState
                    ? window.__magapokeCaptureState.getCanvasSources() : []"""
                ),
                timeout=2,
            )
        except Exception as exc:  # noqa: BLE001 - state is classified as loading/unknown
            self._last_canvas_probe_error = type(exc).__name__
            return []
        if not isinstance(rows, list):
            return []
        return sorted(
            [row for row in rows if isinstance(row, dict)],
            key=lambda row: float(row.get("x", 0)),
            reverse=True,
        )

    async def _first_content_page_index(self, page: Page) -> int | None:
        geometry = await self._first_content_page_geometry(page)
        if geometry is None:
            return None
        page_index = geometry.get("index")
        return int(page_index) if isinstance(page_index, int) and page_index >= 0 else None

    async def _first_content_page_geometry(
        self, page: Page
    ) -> dict[str, float | int] | None:
        self._last_canvas_probe_error = None
        try:
            geometry = await asyncio.wait_for(
                page.evaluate(
                    """() => window.__magapokeCaptureState
                    ? window.__magapokeCaptureState.getFirstContentPageGeometry() : null"""
                ),
                timeout=2,
            )
        except Exception as exc:  # noqa: BLE001 - state is classified as loading/unknown
            self._last_canvas_probe_error = type(exc).__name__
            return None
        if not isinstance(geometry, dict):
            return None
        required = ("index", "left", "right", "viewportLeft", "viewportRight")
        if not all(key in geometry for key in required):
            return None
        return geometry

    async def _recover_first_content_from_prefix(
        self,
        page: Page,
        *,
        rows: list[dict[str, object]],
        deadline: float,
    ) -> None:
        """Boundedly recover a persisted position before the first comic page."""

        recovery = self._initial_viewer_recovery
        recovery["last_canvas_row_count"] = len(rows)
        if rows or recovery.get("next_click_count", 0) >= 1:
            recovery["last_reason"] = (
                "content_visible" if rows else "next_clicked_waiting_for_content"
            )
            return

        geometry = await self._first_content_page_geometry(page)
        recovery["last_geometry"] = geometry
        if geometry is None:
            recovery["last_reason"] = "geometry_unavailable"
            return
        page_index = geometry.get("index")
        if isinstance(page_index, int) and page_index >= 0:
            recovery["first_content_page_index"] = page_index
        if geometry["right"] > geometry["viewportLeft"]:
            recovery["last_reason"] = "content_not_offscreen_left"
            return

        next_button = page.locator(self.next_selector)
        if await next_button.count() != 1:
            recovery["last_reason"] = "next_control_not_unique"
            return
        remaining_ms = max(1, round((deadline - asyncio.get_running_loop().time()) * 1000))
        try:
            await next_button.click(
                timeout=min(1_000, remaining_ms), no_wait_after=True
            )
        except PlaywrightTimeoutError:
            recovery["last_reason"] = "next_control_click_timeout"
            return
        recovery["next_click_count"] = recovery.get("next_click_count", 0) + 1
        recovery["last_reason"] = "next_clicked_waiting_for_content"
        await page.wait_for_timeout(min(150, max(1, remaining_ms)))

    async def _wait_for_render_ready(
        self,
        page: Page,
        *,
        allow_terminal: bool = False,
        recover_initial_prefix: bool = False,
    ) -> bool:
        deadline = asyncio.get_running_loop().time() + self.page_change_timeout_ms / 1000
        previous: tuple[object, ...] | None = None
        stable = 0
        previous_terminal: tuple[object, ...] | None = None
        terminal_stable = 0
        while asyncio.get_running_loop().time() < deadline:
            if self._initial_url is not None and page.url != self._initial_url:
                if recover_initial_prefix:
                    self._initial_viewer_recovery["last_reason"] = (
                        "url_changed_during_initial_recovery"
                    )
                    raise PageChangeTimeoutError(
                        "Magapoke viewer changed episode during initial recovery"
                    )
                return True
            rows = await self._canvas_rows(page)
            if recover_initial_prefix:
                self._initial_viewer_recovery["last_canvas_row_count"] = len(rows)
                if rows:
                    self._initial_viewer_recovery["last_reason"] = "content_visible"
                else:
                    await self._recover_first_content_from_prefix(
                        page, rows=rows, deadline=deadline
                    )
            signature = tuple(
                (
                    row.get("pageIndex"), row.get("sourcePath"),
                    round(float(row.get("x", 0))), round(float(row.get("y", 0))),
                )
                for row in rows
            )
            if signature and signature == previous:
                stable += 1
                if stable >= self.render_stable_checks:
                    return True
            else:
                stable = 0
            previous = signature
            if allow_terminal:
                terminal = await self._terminal_screen_signature(page)
                if terminal is not None and not rows:
                    if terminal == previous_terminal:
                        terminal_stable += 1
                        if terminal_stable >= self.render_stable_checks:
                            return False
                    else:
                        terminal_stable = 0
                    previous_terminal = terminal
            else:
                previous_terminal = None
                terminal_stable = 0
            remaining_ms = max(
                1, round((deadline - asyncio.get_running_loop().time()) * 1000)
            )
            await page.wait_for_timeout(min(100, remaining_ms))
        raise PageChangeTimeoutError("Magapoke viewer did not finish loading within the timeout")

    async def _terminal_screen_signature(
        self, page: Page
    ) -> tuple[object, ...] | None:
        """Return a stable viewport signal for Magapoke's final episode card."""

        try:
            value = await asyncio.wait_for(
                page.evaluate(
                    """(selector) => {
                        const viewportWidth = window.innerWidth;
                        const viewportHeight = window.innerHeight;
                        const candidates = [...document.querySelectorAll(selector)];
                        const visible = candidates.map((element, index) => {
                            const rect = element.getBoundingClientRect();
                            const inViewport = rect.width > 0 && rect.height > 0 &&
                                rect.right > 0 && rect.bottom > 0 &&
                                rect.left < viewportWidth && rect.top < viewportHeight;
                            if (!inViewport) return null;
                            const button = element.querySelector('.c-viewer__page-btn');
                            const buttonRect = button ? button.getBoundingClientRect() : null;
                            const buttonVisible = Boolean(
                                buttonRect && buttonRect.width > 0 && buttonRect.height > 0 &&
                                buttonRect.right > 0 && buttonRect.bottom > 0 &&
                                buttonRect.left < viewportWidth && buttonRect.top < viewportHeight
                            );
                            return [
                                index,
                                Math.round(rect.left), Math.round(rect.top),
                                Math.round(rect.width), Math.round(rect.height),
                                buttonVisible,
                            ];
                        }).filter(Boolean);
                        return visible.length === 1 ? visible[0] : null;
                    }""",
                    self.terminal_selector,
                ),
                timeout=2,
            )
        except Exception:  # noqa: BLE001 - transient DOM state is not terminal
            return None
        if not isinstance(value, list) or len(value) != 6:
            return None
        return tuple(value)

    @staticmethod
    def _normalized_access_text(value: str) -> str:
        return " ".join(value.split())

    async def _visible_access_controls(self, page: Page) -> list[tuple[Locator, str, set[str]]]:
        controls = page.locator(self.access_controls_selector)
        state = await self._visible_access_control_state(page)
        return [
            (
                controls.nth(int(entry["index"])),
                str(entry["text"]),
                set(entry["classes"]),
            )
            for entry in state
        ]

    async def _visible_access_control_state(self, page: Page) -> list[dict[str, Any]]:
        """Read access controls atomically during Vue/document transitions."""

        value = await page.evaluate(
            """(selector) => Array.from(document.querySelectorAll(selector))
                .map((element, index) => {
                    const rect = element.getBoundingClientRect();
                    const style = window.getComputedStyle(element);
                    const visible = rect.width > 0 && rect.height > 0 &&
                        style.display !== 'none' && style.visibility !== 'hidden';
                    if (!visible) return null;
                    const classes = Array.from(element.classList);
                    const tagName = element.tagName.toLowerCase();
                    const href = element.getAttribute('href');
                    const knownCommentNavigation = tagName === 'a' &&
                        classes.includes('p-episode-comment-btn') &&
                        ((classes.includes('p-episode-comment-btn--pc') && href === '#comment') ||
                         (classes.includes('p-episode-comment-btn--sp') &&
                          href === 'javascript:void(0);'));
                    const text = (element.innerText || '').replace(/\\s+/g, ' ').trim();
                    const knownPointGuideNavigation = tagName === 'a' &&
                        classes.includes('p-episode-purchase__point-guide-btn') &&
                        classes.includes('c-btn-icon-primary--free-point') &&
                        !classes.some(name => [
                            'c-btn-icon-primary--ticket',
                            'c-btn-icon-primary--premium-ticket',
                            'c-btn-icon-primary--point',
                        ].includes(name)) &&
                        text === '無料ポイント獲得' &&
                        element.getAttribute('target') === '_blank' &&
                        (href || '').startsWith('https://ow.skyflag.jp/ad/p/ow/index?');
                    if (knownCommentNavigation || knownPointGuideNavigation) return null;
                    return {
                        index,
                        text,
                        classes,
                    };
                })
                .filter(Boolean)""",
            self.access_controls_selector,
        )
        if not isinstance(value, list):
            return []
        return [entry for entry in value if isinstance(entry, dict)]

    @staticmethod
    def _point_purchase_only(controls: list[tuple[Locator, str, set[str]]]) -> bool:
        """Recognize the observed locked point-only panel without buying anything."""

        if len(controls) != 1:
            return False
        _, text, classes = controls[0]
        return bool(
            "c-btn-icon-primary--point" in classes
            and _WORK_TICKET_CLASS not in classes
            and _PREMIUM_TICKET_CLASS not in classes
            and _POINT_PURCHASE_TEXT.fullmatch(text)
        )

    async def _wait_for_quota_entry_state(
        self, page: Page
    ) -> tuple[list[dict[str, object]], list[tuple[Locator, str, set[str]]], bool]:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.page_change_timeout_ms / 1000
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise PageChangeTimeoutError(
                    "Magapoke viewer content or access controls did not load"
                )
            try:
                rows = await asyncio.wait_for(self._canvas_rows(page), timeout=remaining)
                if rows:
                    return rows, [], True

                remaining = deadline - loop.time()
                if remaining <= 0:
                    continue
                if await asyncio.wait_for(
                    self._viewer_canvas_visible(page), timeout=remaining
                ):
                    return rows, [], True

                remaining = deadline - loop.time()
                if remaining <= 0:
                    continue
                controls = await asyncio.wait_for(
                    self._visible_access_controls(page), timeout=remaining
                )
            except TimeoutError as exc:
                raise PageChangeTimeoutError(
                    "Magapoke viewer content or access controls did not load"
                ) from exc
            if controls:
                return rows, controls, False

            remaining_ms = int((deadline - loop.time()) * 1000)
            if remaining_ms <= 0:
                continue
            await page.wait_for_timeout(min(100, remaining_ms))

    async def _enter_with_work_ticket(self, page: Page) -> None:
        rows, controls, already_accessible = await self._wait_for_quota_entry_state(page)
        if already_accessible:
            self._preexisting_accessible = True
            return
        work = [
            entry for entry in controls
            if entry[1] == _WORK_TICKET_TEXT and _WORK_TICKET_CLASS in entry[2]
        ]
        premium = [
            entry for entry in controls
            if entry[1] == _PREMIUM_TICKET_TEXT and _PREMIUM_TICKET_CLASS in entry[2]
        ]
        if any(
            (_WORK_TICKET_CLASS in classes)
            and (_PREMIUM_TICKET_CLASS in classes)
            for _, _, classes in controls
        ):
            raise UnsupportedAccessStrategyError(
                "Magapoke access control has conflicting Work/Premium Ticket classes"
            )
        if len(work) > 1 or len(premium) > 1:
            raise UnsupportedAccessStrategyError("Magapoke ticket controls are ambiguous")
        if self._point_purchase_only(controls):
            raise AccessResourceUnavailableError("work_ticket_unavailable")
        # A Premium-only screen is normal for a charging Work Ticket; never fallback to it.
        if len(controls) == 1 and len(premium) == 1 and not work:
            raise AccessResourceUnavailableError("work_ticket_unavailable")
        if len(controls) != 1 or len(work) != 1 or premium:
            raise UnsupportedAccessStrategyError(
                "Magapoke Work Ticket entry UI is unknown or ambiguous"
            )

        rows = await self._canvas_rows(page)
        if rows or await self._viewer_canvas_visible(page):
            self._preexisting_accessible = True
            return

        control = work[0][0]
        self._ticket_click_attempted = True
        self._record_confirmation_trace(
            {
                "phase": "ticket_click",
                "resource": "work_ticket",
                "event": "start",
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )
        await control.click(timeout=self.page_change_timeout_ms)
        self._record_confirmation_trace(
            {
                "phase": "ticket_click",
                "resource": "work_ticket",
                "event": "complete",
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )
        await self._confirm_ticket_consumption(page, resource="work_ticket")

    async def _enter_with_premium_ticket(self, page: Page) -> None:
        _, controls, already_accessible = await self._wait_for_quota_entry_state(page)
        if already_accessible:
            self._preexisting_accessible = True
            return
        work = [
            entry for entry in controls
            if entry[1] == _WORK_TICKET_TEXT and _WORK_TICKET_CLASS in entry[2]
        ]
        premium = [
            entry for entry in controls
            if entry[1] == _PREMIUM_TICKET_TEXT and _PREMIUM_TICKET_CLASS in entry[2]
        ]
        if any(
            (_WORK_TICKET_CLASS in classes)
            and (_PREMIUM_TICKET_CLASS in classes)
            for _, _, classes in controls
        ):
            raise UnsupportedAccessStrategyError(
                "Magapoke access control has conflicting Work/Premium Ticket classes"
            )
        if len(work) > 1 or len(premium) > 1:
            raise UnsupportedAccessStrategyError("Magapoke ticket controls are ambiguous")
        if self._point_purchase_only(controls):
            raise AccessResourceUnavailableError("premium_ticket_unavailable")
        if len(work) + len(premium) != len(controls):
            raise UnsupportedAccessStrategyError(
                "Magapoke Premium Ticket entry UI is unknown or ambiguous"
            )
        if work:
            # Premium requested with a separate Work Ticket action is a
            # resource ambiguity. Never spend either ticket in this state.
            raise AccessResourceUnavailableError("premium_ticket_unavailable")
        if not premium:
            if len(controls) == 1 and len(work) == 1:
                raise AccessResourceUnavailableError("premium_ticket_unavailable")
            raise UnsupportedAccessStrategyError(
                "Magapoke Premium Ticket entry UI is unknown or ambiguous"
            )

        count = await self._read_premium_ticket_count(page)
        if count == 0:
            raise AccessResourceUnavailableError(
                "premium_ticket_exhausted", stop_resource_pass=True
            )

        self._ticket_click_attempted = True
        self._record_confirmation_trace(
            {
                "phase": "ticket_click",
                "resource": "premium_ticket",
                "event": "start",
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )
        await premium[0][0].click(timeout=self.page_change_timeout_ms)
        self._record_confirmation_trace(
            {
                "phase": "ticket_click",
                "resource": "premium_ticket",
                "event": "complete",
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )
        await self._confirm_ticket_consumption(page, resource="premium_ticket")
        if count == 1 or self._premium_preflight_count == 1:
            # The requested debit is now confirmed. Do not open another page to
            # rediscover exhaustion; first let this capture/grant finish normally.
            self._access_consumption = replace(
                self._access_consumption, stop_resource_pass=True
            )

    async def _read_premium_ticket_count(self, page: Page) -> int:
        panels = page.locator("dl.p-episode-purchase__point")
        matches: list[Locator] = []
        for index in range(await panels.count()):
            panel = panels.nth(index)
            labels = panel.locator("dt.p-episode-purchase__point-ttl")
            matching_labels = []
            for label_index in range(await labels.count()):
                label = labels.nth(label_index)
                text = self._normalized_access_text(await label.inner_text())
                if text == _PREMIUM_TICKET_LABEL:
                    matching_labels.append(label)
            if matching_labels:
                if len(matching_labels) != 1:
                    raise UnsupportedAccessStrategyError(
                        "Magapoke Premium Ticket balance label is duplicated"
                    )
                matches.append(panel)

        if len(matches) != 1:
            raise UnsupportedAccessStrategyError(
                "Magapoke Premium Ticket balance is missing or ambiguous"
            )
        label = matches[0].locator("dt.p-episode-purchase__point-ttl")
        value = matches[0].locator("dd.p-episode-purchase__point-data")
        if await label.count() != 1 or await value.count() != 1:
            raise UnsupportedAccessStrategyError(
                "Magapoke Premium Ticket balance structure is unexpected"
            )
        label_text = self._normalized_access_text(await label.inner_text())
        count = parse_premium_ticket_count(await value.inner_text())
        if label_text != _PREMIUM_TICKET_LABEL or count is None:
            raise UnsupportedAccessStrategyError(
                "Magapoke Premium Ticket balance value is malformed"
            )
        return count

    async def _confirm_ticket_consumption(
        self, page: Page, *, resource: str
    ) -> None:
        resource_label = "Work Ticket" if resource == "work_ticket" else "Premium Ticket"
        loop = asyncio.get_running_loop()
        started = loop.time()
        deadline = loop.time() + self.page_change_timeout_ms / 1000
        self._confirmation_started_monotonic = started
        self._confirmation_poll_count = 0
        self._confirmation_final_observation = None
        while True:
            self._confirmation_poll_count += 1
            poll_started = loop.time()
            remaining_ms = int((deadline - loop.time()) * 1000)
            if remaining_ms <= 0:
                self._confirmation_final_observation = "timeout"
                self._record_confirmation_trace(
                    {
                        "phase": "confirmation",
                        "poll": self._confirmation_poll_count,
                        "elapsed_ms": round((poll_started - started) * 1000, 1),
                        "remaining_ms": 0,
                        "outcome": "timeout",
                    }
                )
                raise PageChangeTimeoutError(
                    f"Magapoke {resource_label} click did not reach confirmed viewer content"
                )
            observation: dict[str, Any] = {
                "phase": "confirmation",
                "poll": self._confirmation_poll_count,
                "elapsed_ms": round((poll_started - started) * 1000, 1),
                "remaining_ms": remaining_ms,
            }
            try:
                probe_started = loop.time()
                rows = await asyncio.wait_for(
                    self._canvas_rows(page), timeout=remaining_ms / 1000
                )
                observation["canvas_rows_ms"] = round((loop.time() - probe_started) * 1000, 1)
                observation["canvas_row_count"] = len(rows)
                if self._last_canvas_probe_error is not None:
                    observation["canvas_rows_error_type"] = self._last_canvas_probe_error
                remaining_ms = int((deadline - loop.time()) * 1000)
                if remaining_ms <= 0:
                    observation["outcome"] = "timeout"
                    self._confirmation_final_observation = "timeout"
                    self._record_confirmation_trace(observation)
                    continue
                probe_started = loop.time()
                viewer_visible = await asyncio.wait_for(
                    self._viewer_canvas_visible(page), timeout=remaining_ms / 1000
                )
                observation["viewer_ms"] = round((loop.time() - probe_started) * 1000, 1)
                observation["viewer_canvas_visible"] = viewer_visible
                observation.update(
                    {
                        key: value
                        for key, value in self._last_viewer_observation.items()
                        if key in {
                            "canvas_count",
                            "visible_canvas_count",
                            "non_empty_canvas_count",
                            "probe_error_types",
                        }
                    }
                )
                remaining_ms = int((deadline - loop.time()) * 1000)
                if remaining_ms <= 0:
                    observation["outcome"] = "timeout"
                    self._confirmation_final_observation = "timeout"
                    self._record_confirmation_trace(observation)
                    continue
                probe_started = loop.time()
                control_state = await asyncio.wait_for(
                    self._visible_access_control_state(page),
                    timeout=remaining_ms / 1000,
                )
                observation["controls_ms"] = round((loop.time() - probe_started) * 1000, 1)
                observation["access_control_count"] = len(control_state)
                observation["work_ticket_visible"] = any(
                    entry.get("text") == _WORK_TICKET_TEXT
                    and _WORK_TICKET_CLASS in entry.get("classes", [])
                    for entry in control_state
                )
                observation["premium_ticket_visible"] = any(
                    entry.get("text") == _PREMIUM_TICKET_TEXT
                    and _PREMIUM_TICKET_CLASS in entry.get("classes", [])
                    for entry in control_state
                )
            except PlaywrightError as exc:
                observation.update(
                    {
                        "outcome": "transient_probe_error",
                        "probe": "access_controls",
                        "error_type": type(exc).__name__,
                        "error_message": str(exc)[:500],
                        "elapsed_ms": round((loop.time() - started) * 1000, 1),
                    }
                )
                self._record_confirmation_trace(observation)
                remaining_ms = int((deadline - loop.time()) * 1000)
                if remaining_ms <= 0:
                    self._confirmation_final_observation = "probe_timeout"
                    raise PageChangeTimeoutError(
                        f"Magapoke {resource_label} click did not reach confirmed viewer content"
                    ) from exc
                await page.wait_for_timeout(min(100, remaining_ms))
                continue
            except TimeoutError as exc:
                observation.update(
                    {
                        "outcome": "probe_timeout",
                        "error_type": type(exc).__name__,
                        "elapsed_ms": round((loop.time() - started) * 1000, 1),
                    }
                )
                self._confirmation_final_observation = "probe_timeout"
                self._record_confirmation_trace(observation)
                raise PageChangeTimeoutError(
                    f"Magapoke {resource_label} click did not reach confirmed viewer content"
                ) from exc
            except BaseException as exc:
                observation.update(
                    {
                        "outcome": "probe_error",
                        "error_type": type(exc).__name__,
                        "error_message": str(exc)[:500],
                        "elapsed_ms": round((loop.time() - started) * 1000, 1),
                    }
                )
                self._confirmation_final_observation = "probe_error"
                self._record_confirmation_trace(observation)
                raise
            remaining_ms = int((deadline - loop.time()) * 1000)
            still_visible = (
                observation["work_ticket_visible"]
                if resource == "work_ticket"
                else observation["premium_ticket_visible"]
            )
            if (rows or viewer_visible) and not still_visible:
                observation["outcome"] = "confirmed"
                self._confirmation_final_observation = "confirmed"
                self._record_confirmation_trace(observation)
                self._access_consumption = AccessConsumption(
                    consumed=True,
                    resource=resource,
                    consumed_at=datetime.now(UTC),
                )
                return
            if remaining_ms <= 0:
                observation["outcome"] = "timeout"
                self._confirmation_final_observation = "timeout"
                self._record_confirmation_trace(observation)
                continue
            observation["outcome"] = "waiting"
            self._record_confirmation_trace(observation)
            await page.wait_for_timeout(min(100, remaining_ms))

    async def collect_debug_metadata(self, page: Page) -> dict[str, Any]:
        """Expose bounded, body-free entry-state signals for failure diagnostics."""

        rows = await self._canvas_rows(page)
        controls = await self._visible_access_controls(page)
        canvases = page.locator(self.content_canvas_selector)
        visible_canvas_count = 0
        for index in range(await canvases.count()):
            if await canvases.nth(index).is_visible():
                visible_canvas_count += 1
        first_content_geometry = await self._first_content_page_geometry(page)
        recovery = dict(self._initial_viewer_recovery)
        recovery.pop("started_monotonic", None)
        recovery["final_canvas_row_count"] = len(rows)
        recovery["final_geometry"] = first_content_geometry
        started = self._initial_viewer_recovery.get("started_monotonic")
        recovery["elapsed_ms"] = (
            round((asyncio.get_running_loop().time() - started) * 1000, 1)
            if isinstance(started, (int, float))
            else None
        )
        return {
            "forward_click": dict(self._forward_click.debug),
            "magapoke_entry_confirmation": {
                "requested_resource": self._quota_resource,
                "initialization_mode": self._initialization_mode,
                "canvas_row_count": len(rows),
                "visible_canvas_count": visible_canvas_count,
                "viewer_canvas_visible": visible_canvas_count > 0,
                "work_ticket_visible": any(
                    text == _WORK_TICKET_TEXT and _WORK_TICKET_CLASS in classes
                    for _, text, classes in controls
                ),
                "premium_ticket_visible": any(
                    text == _PREMIUM_TICKET_TEXT and _PREMIUM_TICKET_CLASS in classes
                    for _, text, classes in controls
                ),
                "capture_hook_installed": bool(
                    await page.evaluate("() => Boolean(window.__magapokeCaptureState)")
                ),
                "trace": list(self._confirmation_trace),
                "poll_count": self._confirmation_poll_count,
                "elapsed_ms": (
                    round((asyncio.get_running_loop().time() - self._confirmation_started_monotonic) * 1000, 1)
                    if self._confirmation_started_monotonic is not None
                    else None
                ),
                "timeout_ms": self.page_change_timeout_ms,
                "final_observation": self._confirmation_final_observation,
                "preexisting_accessible": self._preexisting_accessible,
                "ticket_click_attempted": self._ticket_click_attempted,
                "consumption_confirmed": self._access_consumption.consumed,
                "initial_viewer_recovery": recovery,
            }
        }

    async def _viewer_canvas_visible(self, page: Page) -> bool:
        canvases = page.locator(self.content_canvas_selector)
        canvas_count = await canvases.count()
        visible_canvas_count = 0
        non_empty_canvas_count = 0
        probe_errors: list[str] = []
        for index in range(canvas_count):
            canvas = canvases.nth(index)
            if not await canvas.is_visible():
                continue
            visible_canvas_count += 1
            try:
                has_pixels = await canvas.evaluate(
                    "element => element.width > 0 && element.height > 0"
                )
            except PlaywrightError as exc:
                probe_errors.append(type(exc).__name__)
                continue
            if has_pixels:
                non_empty_canvas_count += 1
        self._last_viewer_observation = {
            "canvas_count": canvas_count,
            "visible_canvas_count": visible_canvas_count,
            "non_empty_canvas_count": non_empty_canvas_count,
        }
        if probe_errors:
            self._last_viewer_observation["probe_error_types"] = probe_errors
        return non_empty_canvas_count > 0

    async def _initialize_access_entry(self, page: Page) -> list[dict[str, object]]:
        if self._premium_target_url is not None:
            await self._check_premium_account_balance(page)
            target_url = self._premium_target_url
            self._premium_target_url = None
            await page.goto(
                target_url, wait_until="domcontentloaded",
                timeout=self.page_change_timeout_ms,
            )
        self._initial_url = page.url
        self._initial_parts = parse_magapoke_url(page.url)
        self._source_episode = self._initial_parts
        self._advance_pending = False
        rows = await self._canvas_rows(page)
        already_accessible = bool(rows) or await self._viewer_canvas_visible(page)
        if already_accessible and self._access_strategy == "quota":
            self._preexisting_accessible = True
        if (
            self._access_strategy == "quota"
            and not already_accessible
        ):
            if self._quota_resource == "work_ticket":
                await self._enter_with_work_ticket(page)
            elif self._quota_resource == "premium_ticket":
                await self._enter_with_premium_ticket(page)
            rows = await self._canvas_rows(page)
        return rows

    async def initialize_entry_only(self, page: Page) -> None:
        """Confirm access without requiring native capture readiness."""

        self._initialization_mode = "entry_only"
        await self._initialize_access_entry(page)
        if self._preexisting_accessible and not self._ticket_click_attempted:
            raise AccessResourceUnavailableError(
                "already_accessible",
                refresh_discovery=self._requested_source_url is not None
                and page.url == self._requested_source_url,
            )

    async def initialize(self, page: Page) -> None:
        self._initialization_mode = "full"
        rows = await self._initialize_access_entry(page)
        first_content_geometry = await self._first_content_page_geometry(page)
        first_content_page_index = (
            int(first_content_geometry["index"])
            if first_content_geometry is not None
            else None
        )
        self._initial_viewer_recovery = {
            "first_content_page_index": first_content_page_index,
            "initial_canvas_row_count": len(rows),
            "initial_geometry": first_content_geometry,
            "next_click_count": 0,
            "last_geometry": first_content_geometry,
            "last_canvas_row_count": len(rows),
            "last_reason": "content_visible" if rows else "waiting_for_geometry",
            "started_monotonic": asyncio.get_running_loop().time(),
        }
        page_indices = [
            int(row["pageIndex"])
            for row in rows
            if int(row.get("pageIndex", -1)) >= 0
        ]
        needs_rewind = bool(
            rows
            and page_indices
            and first_content_page_index is not None
            and min(page_indices) > first_content_page_index
        )
        if needs_rewind:
            previous_button = page.locator(".c-viewer__pager-prev")
            elapsed = 0
            while await previous_button.count() == 0 and elapsed < 3_000:
                await page.wait_for_timeout(100)
                elapsed += 100
            if await previous_button.count() == 1:
                try:
                    await previous_button.wait_for(
                        state="visible", timeout=self.page_change_timeout_ms
                    )
                except PlaywrightTimeoutError as exc:
                    raise PageChangeTimeoutError(
                        "Magapoke viewer controls did not finish loading"
                    ) from exc
                await self._rewind_to_first_content(page)
            elif not rows:
                raise PageChangeTimeoutError(
                    "Magapoke viewer content and navigation controls did not load"
                )
        await self._wait_for_render_ready(
            page,
            recover_initial_prefix=not rows,
        )
        context = await self.get_content_context(page)
        self._output_title, self._output_order = self._split_title(context.title)

    async def _rewind_to_first_content(self, page: Page) -> None:
        """Clear a persisted viewer position without assuming episode length."""

        first_content_page_index = await self._first_content_page_index(page)
        if first_content_page_index is None:
            return
        previous_signature: tuple[object, ...] | None = None
        for _ in range(self.rewind_max_steps):
            rows = await self._canvas_rows(page)
            page_indices = [
                int(row["pageIndex"])
                for row in rows
                if int(row.get("pageIndex", -1)) >= 0
            ]
            if not page_indices:
                return
            if min(page_indices) <= first_content_page_index:
                return
            signature = tuple(
                (row.get("pageIndex"), row.get("sourcePath"), row.get("sequence"))
                for row in rows
            )
            previous_signature = signature
            previous_button = page.locator(".c-viewer__pager-prev")
            if await previous_button.count() != 1:
                return
            try:
                await previous_button.click(timeout=1_000, force=True, no_wait_after=True)
            except PlaywrightTimeoutError:
                return
            await page.wait_for_timeout(150)
            next_rows = await self._canvas_rows(page)
            if not next_rows:
                return
            next_signature = tuple(
                (row.get("pageIndex"), row.get("sourcePath"), row.get("sequence"))
                for row in next_rows
            )
            if previous_signature == next_signature and next_signature:
                return

    @staticmethod
    def _split_title(raw_title: str | None) -> tuple[str | None, str | None]:
        parts = [part.strip() for part in (raw_title or "").split(" | ") if part.strip()]
        title = parts[0] if parts else None
        order = parts[1].split(" / ", 1)[0].strip() if len(parts) > 1 else None
        return title, order or None

    def get_output_metadata(self) -> dict[str, str | None]:
        return {
            "title": self._output_title,
            "order": self._output_order,
            "author": None,
            "genre": "漫画",
        }

    async def has_readable_current_episode(self, page: Page, *, source_url: str) -> bool:
        viewer_url = page.url
        expected = parse_magapoke_url(source_url)
        if (
            urlparse(viewer_url).hostname != "pocket.shonenmagazine.com"
            or expected is None or parse_magapoke_url(viewer_url) != expected
        ):
            return False
        if await self._visible_access_control_state(page):
            return False
        return await has_visible_reader_body(page, viewer_url, self.content_canvas_selector)

    async def detect_state(self, page: Page) -> PageState:
        if self._initial_parts is not None:
            current = parse_magapoke_url(page.url)
            if current is not None and current != self._initial_parts:
                return PageState.NEXT_CONTENT
        if await self._canvas_rows(page):
            return PageState.CONTENT
        if await self._terminal_screen_signature(page) is not None:
            return PageState.END
        if await page.locator(self.content_canvas_selector).count():
            return PageState.LOADING
        try:
            visible = await page.locator(self.viewer_selector).is_visible(timeout=500)
        except (PlaywrightTimeoutError, TimeoutError):
            visible = False
        return PageState.LOADING if visible and self._advance_pending else PageState.UNKNOWN

    async def get_capture_target(self, page: Page) -> Locator:
        targets = await self.get_capture_targets(page)
        return targets[0]

    async def get_capture_targets(self, page: Page) -> tuple[Locator, ...]:
        rows = await self._canvas_rows(page)
        if not rows:
            raise LookupError("Magapoke content canvas is not visible")
        return self._targets_for_rows(page, rows)

    def _targets_for_rows(self, page: Page, rows: list[dict[str, object]]) -> tuple[Locator, ...]:
        locator = page.locator(self.content_canvas_selector)
        return tuple(locator.nth(int(row["index"])) for row in rows)

    async def _capture_native_attempt(
        self,
        page: Page,
        rows: list[dict[str, object]],
        paths_to_release: set[str],
    ) -> tuple[tuple[CaptureResult, ...] | None, tuple[Locator, ...], bool]:
        targets = self._targets_for_rows(page, rows)
        records: list[dict[str, object]] = []
        observation_retryable = False
        deterministic_source_failure = False
        for row in rows:
            path = str(row.get("sourcePath") or "")
            paths_to_release.add(path)
            mappings = row.get("mapping")
            base = row.get("base")
            visible_draw = row.get("visibleDraw")
            width = int(row.get("canvasWidth") or 0)
            height = int(row.get("canvasHeight") or 0)
            body = None
            if not path or self._source_episode is None:
                observation_retryable = True
            elif not source_matches_episode(path, self._source_episode):
                deterministic_source_failure = True
            elif not (
                isinstance(mappings, list)
                and mappings
                and isinstance(base, dict)
                and isinstance(visible_draw, dict)
                and width > 0
                and height > 0
            ):
                observation_retryable = True
            else:
                body = await self._source_bytes_for(path)
                if (
                    body is None
                    or body[:3] != b"\xff\xd8\xff"
                    or jpeg_dimensions(body) is None
                ):
                    observation_retryable = True
            records.append(
                {
                    "path": path,
                    "body": body,
                    "base": base,
                    "mappings": mappings,
                    "visible_draw": visible_draw,
                    "canvas_size": (width, height),
                }
            )

        if deterministic_source_failure:
            return None, targets, False
        if observation_retryable:
            return None, targets, True

        lossless_captures: list[CaptureResult] = []
        for record in records:
            body = record["body"]
            result = reconstruct_jpeg_lossless(
                body,
                base=record["base"],
                mappings=record["mappings"],
                visible_draw=record["visible_draw"],
                source_path=str(record["path"]),
                canvas_size=record["canvas_size"],
            )
            if result is None:
                break
            lossless_captures.append(result)
        else:
            return tuple(lossless_captures), targets, False

        png_captures: list[CaptureResult] = []
        for record in records:
            body = record["body"]
            result = reconstruct_jpeg_png(
                body,
                base=record["base"],
                mappings=record["mappings"],
                visible_draw=record["visible_draw"],
                source_path=str(record["path"]),
                canvas_size=record["canvas_size"],
            )
            if result is None:
                return None, targets, False
            png_captures.append(result)
        return tuple(png_captures), targets, False

    async def capture_page(self, page: Page) -> tuple[CaptureResult, ...] | None:
        paths_to_release: set[str] = set()
        fallback_targets: tuple[Locator, ...] = ()
        try:
            for attempt in range(self.capture_retry_count + 1):
                rows = await self._canvas_rows(page)
                if rows:
                    captures, targets, retryable = await self._capture_native_attempt(
                        page, rows, paths_to_release
                    )
                    fallback_targets = targets
                    if captures is not None:
                        return captures
                else:
                    retryable = True
                if not retryable or attempt >= self.capture_retry_count:
                    break
                await page.wait_for_timeout(self.capture_retry_interval_ms)
        finally:
            for path in paths_to_release:
                if path:
                    await self._discard_source(path)
        if not fallback_targets:
            return None
        # A visible spread is all-native or all-fallback; never mix provenance.
        return tuple([await capture_locator(target) for target in fallback_targets])

    async def get_content_identity(self, page: Page) -> ContentIdentity:
        rows = await self._canvas_rows(page)
        page_id = "|".join(
            f"{row.get('pageIndex', -1)}:{row.get('sourcePath') or 'draw-' + str(row.get('sequence', 0))}"
            for row in rows
        ) or None
        page_number = None
        page_indices = [int(row["pageIndex"]) for row in rows if int(row.get("pageIndex", -1)) >= 0]
        if page_indices:
            page_number = min(page_indices) + 1
        current = parse_magapoke_url(page.url)
        return ContentIdentity(
            page_id=page_id,
            page_number=page_number,
            source_id=current.episode_id if current else None,
        )

    async def get_content_context(self, page: Page) -> ContentContext:
        parts = parse_magapoke_url(page.url)
        title: str | None = None
        try:
            raw_title = (await page.title()).strip()
            title = raw_title.split(" | ", 1)[0].strip() or None
        except (PlaywrightTimeoutError, TimeoutError):
            pass
        return ContentContext(
            content_id=parts.content_id if parts else None,
            work_id=parts.work_id if parts else None,
            episode_id=parts.episode_id if parts else None,
            chapter_id=None,
            title=title,
        )

    async def _forward_observation(self, page: Page) -> ForwardObservation | None:
        rows = await self._canvas_rows(page)
        if not rows:
            return None
        positions = tuple(row.get("pageIndex", -1) for row in rows)
        signature = tuple((row.get("pageIndex"), row.get("sourcePath"),
                           round(float(row.get("x", 0))), round(float(row.get("y", 0))))
                          for row in rows)
        return ForwardObservation(positions, signature)

    async def go_next(self, page: Page) -> None:
        button = page.locator(self.next_selector)
        if await button.count() != 1:
            raise PageChangeTimeoutError("Magapoke next control was not uniquely identified")
        box = await button.bounding_box()
        if box is None or box["width"] <= 0 or box["height"] <= 0:
            raise PageChangeTimeoutError("Magapoke next control was not visible")
        self._advance_pending = True
        await self._forward_click.click(
            page, button, await self._forward_observation(page),
            position={"x": min(80, box["width"] / 10), "y": box["height"] / 2},
            timeout_error=PageChangeTimeoutError("Magapoke next control could not be clicked"),
        )

    async def wait_for_change(
        self, page: Page, previous_identity: ContentIdentity | None
    ) -> None:
        if self._forward_click.error is not None:
            await self._forward_click.recover(
                page, lambda: self._forward_observation(page),
                timeout_ms=self.page_change_timeout_ms, stable_checks=self.render_stable_checks,
            )
            self._advance_pending = False
            return
        if previous_identity is None:
            await self._wait_for_render_ready(page)
            return
        elapsed = 0
        retries = 0
        retry_at = self.page_change_timeout_ms // (self.advance_retry_count + 1)
        previous_terminal: tuple[object, ...] | None = None
        terminal_stable = 0
        while elapsed < self.page_change_timeout_ms:
            current_parts = parse_magapoke_url(page.url)
            if self._initial_url is not None and page.url != self._initial_url:
                self._advance_pending = False
                return
            if self._initial_parts is not None and current_parts != self._initial_parts:
                self._advance_pending = False
                return
            current = await self.get_content_identity(page)
            if current.page_id is not None and current != previous_identity:
                # Re-check captureable content after the identity read. During
                # the final transition, the identity can briefly change while
                # the old canvas is being removed and the terminal card is
                # taking over the viewport.
                rows = await self._canvas_rows(page)
                if rows:
                    await self._wait_for_render_ready(page, allow_terminal=True)
                    self._advance_pending = False
                    return

            terminal = await self._terminal_screen_signature(page)
            if terminal is not None:
                if terminal == previous_terminal:
                    terminal_stable += 1
                    if terminal_stable >= self.render_stable_checks:
                        self._advance_pending = False
                        return
                else:
                    terminal_stable = 0
                previous_terminal = terminal
            else:
                previous_terminal = None
                terminal_stable = 0
            if (
                terminal is None
                and retries < self.advance_retry_count
                and elapsed >= retry_at * (retries + 1)
            ):
                retries += 1
                await self.go_next(page)
            await page.wait_for_timeout(100)
            elapsed += 100
        raise PageChangeTimeoutError("Magapoke viewer page did not change within the timeout")
