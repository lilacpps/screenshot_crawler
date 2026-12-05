"""Viewer and capture adapter for free and already-rented Championcross episodes."""

from __future__ import annotations

import asyncio
import base64
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Locator, Page
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from screenshot_crawler.core.capture import CaptureResult, capture_png_bytes
from screenshot_crawler.core.errors import (
    AccessResourceUnavailableError,
    UnknownPageStateError,
    UnsupportedAccessStrategyError,
)
from screenshot_crawler.core.models import ContentContext, ContentIdentity
from screenshot_crawler.core.state import PageState
from screenshot_crawler.site_adapters.base import SiteAdapter
from screenshot_crawler.site_adapters.championcross.access import (
    ACCESS_WAIT_MS,
    LISTING_LOOKUP_TIMEOUT_MS,
    ChampioncrossEpisodeProof,
    championcross_access_profile,
    parse_episode_proof_url,
    require_current_episode_access,
    wait_for_episode_access,
)
from screenshot_crawler.site_adapters.championcross.discovery import (
    ALLOWED_HOST,
    is_known_championcross_missions_telemetry,
)
from screenshot_crawler.site_adapters.championcross.native_capture import (
    NATIVE_CAPTURE_SCRIPT,
    encode_native_webp,
)
from screenshot_crawler.site_adapters.reader_visibility import has_visible_reader_body

VIEWER_SELECTOR = ".-cv"
PAGES_SELECTOR = ".-cv-pages"
BODY_CANVAS_SELECTOR = (
    ".-cv .-cv-pages > .-cv-page:not(.mode-empty, .mode-ci, .mode-pr, .mode-good, .mode-last) canvas"
)
SEEK_SELECTOR = ".-cv-input-seek"
CURRENT_SELECTOR = ".-cv-f-page-current"
TOTAL_SELECTOR = ".-cv-f-page-total"
VIEWER_TIMEOUT_MS = 15_000
VIEWER_POLL_MS = 150
STABILITY_INTERVAL_MS = 150
MAX_VIEWER_WRAPPERS = 2_000
MAX_CANVAS_BYTES = 32 * 1024 * 1024
MAX_CAPTURE_BYTES = 64 * 1024 * 1024
MAX_CAPTURE_DATA_URL_CHARS = 4 * ((MAX_CAPTURE_BYTES + 2) // 3) + 2 * len("data:image/png;base64,")
EXTERNAL_ID_PATTERN = re.compile(r"^(?P<work>[0-9a-f]{13}):(?P<episode>[0-9a-f]{13})$")
_TOP_EMPTY_MODE = "mode-has-top-emptypage"
_VIEWER_LAYOUT_MODES = frozenset(
    {
        _TOP_EMPTY_MODE,
        "mode-h",
        "mode-dir-rtl",
        "mode-nav-dir-rtl",
        "mode-spread",
        "mode-pc",
        "mode-single",
        "mode-sp",
    }
)
_VIEWER_FEATURE_MODES = frozenset(
    {
        "mode-app-link-comimaga",
        "mode-ci-page",
        "mode-disable-toc",
        "mode-glimpse-bottom",
        "mode-has-comic-info",
        "mode-has-first-ep",
        "mode-has-good-page",
        "mode-has-next-ep",
        "mode-has-pr",
        "mode-has-prev-ep",
        "mode-lang-ja",
        "mode-lastad-page",
        "mode-nav-open",
        "mode-no-toc",
        "mode-prelast-ad",
        "mode-pr-page",
        "mode-skip-next-confirm",
        "mode-top-pr-page",
        "mode-use-glimpse-bottom",
        "mode-vh-change",
    }
)

_MODE_CLASSES = frozenset(
    {
        "mode-empty",
        "mode-pr",
        "mode-top-pr",
        "mode-ci",
        "mode-prelast-ad",
        "mode-good",
        "mode-last",
        "mode-loaded",
        "mode-rendered",
        "mode-loading",
        "mode-req-render",
        "mode-current",
        "mode-first-page",
        "mode-last-page",
        "mode-first",
    }
)
_VIEWER_SNAPSHOT_SCRIPT = r"""() => {
  const all = selector => [...document.querySelectorAll(selector)];
  const modeNames = new Set([
    'mode-empty', 'mode-pr', 'mode-top-pr', 'mode-ci', 'mode-prelast-ad',
    'mode-good', 'mode-last', 'mode-loaded', 'mode-rendered',
    'mode-loading', 'mode-req-render', 'mode-current', 'mode-first-page',
    'mode-last-page', 'mode-first'
  ]);
  const roots = all('.-cv');
  const root = roots.length === 1 ? roots[0] : null;
  const wraps = root ? all('.-cv-pages-wrap').filter(node => root.contains(node)) : [];
  const pagesLists = root ? all('.-cv-pages').filter(node => root.contains(node)) : [];
  const pages = pagesLists.length === 1 ? [...pagesLists[0].children] : [];
  const seeks = root ? all('.-cv-input-seek').filter(node => root.contains(node)) : [];
  const currentNodes = root ? all('.-cv-f-page-current').filter(node => root.contains(node)) : [];
  const totalNodes = root ? all('.-cv-f-page-total').filter(node => root.contains(node)) : [];
  const number = text => /^\d+$/.test((text || '').trim()) ? Number(text.trim()) : NaN;
  const rect = node => {
    const value = node.getBoundingClientRect();
    return {left: value.left, right: value.right, top: value.top, bottom: value.bottom,
      width: value.width, height: value.height};
  };
  const rootClasses = root ? [...root.classList] : [];
  const rootModes = rootClasses.filter(value => value.startsWith('mode-') &&
    !['mode-first-page', 'mode-last-page', 'mode-first', 'mode-last'].includes(value)).sort();
  const presentation = rootModes.includes('mode-spread') && rootModes.includes('mode-pc')
    ? 'spread' : rootModes.includes('mode-single') && rootModes.includes('mode-sp')
      ? 'single' : 'unknown';
  const slots = pages.map((node, index) => {
    const classes = [...node.classList];
    const modes = classes.filter(value => modeNames.has(value) &&
      !['mode-current', 'mode-first-page', 'mode-last-page', 'mode-first'].includes(value)).sort();
    const classSet = new Set(modes);
    const canvases = [...node.querySelectorAll('canvas')];
    let role = 'unknown';
    if (JSON.stringify(modes) === JSON.stringify(['mode-empty', 'mode-pr', 'mode-top-pr'])) role = 'top-pr';
    else if (modes.length === 1 && classSet.has('mode-empty')) role = 'top-empty';
    else if (JSON.stringify(modes) === JSON.stringify(['mode-ci'])) role = 'ci';
    else if (JSON.stringify(modes) === JSON.stringify(['mode-empty', 'mode-pr'])) role = 'pr';
    else if (JSON.stringify(modes) === JSON.stringify(['mode-empty', 'mode-prelast-ad'])) role = 'prelast-ad';
    else if (JSON.stringify(modes) === JSON.stringify(['mode-good'])) role = 'good';
    else if (JSON.stringify(modes) === JSON.stringify(['mode-last'])) role = 'last';
    else if (modes.length === 2 && classSet.has('mode-loaded') && classSet.has('mode-rendered') &&
      canvases.length === 1 && canvases[0] instanceof HTMLCanvasElement) role = 'body';
    else if (modes.length === 0 && canvases.length <= 1) role = 'body-pending';
    else if ((modes.includes('mode-loading') || modes.includes('mode-req-render') ||
      modes.every(mode => ['mode-loaded', 'mode-rendered'].includes(mode))) && canvases.length <= 1) role = 'body-pending';
    else role = 'pending';
    const canvas = canvases.length === 1 ? canvases[0] : null;
    const canvasRect = canvas ? rect(canvas) : null;
    return {index, classes, modes, role, canvasCount: canvases.length,
      canvasWidth: canvas?.width ?? 0, canvasHeight: canvas?.height ?? 0,
      canvasRect, rect: rect(node)};
  });
  const seek = seeks.length === 1 ? seeks[0] : null;
  const min = seek ? Number(seek.min) : NaN;
  const max = seek ? Number(seek.max) : NaN;
  const step = seek ? Number(seek.step) : NaN;
  const value = seek ? Number(seek.value) : NaN;
  const current = currentNodes.length === 1 ? number(currentNodes[0].textContent) : NaN;
  const total = totalNodes.length === 1 ? number(totalNodes[0].textContent) : NaN;
  const modeLastPage = root?.classList.contains('mode-last-page') === true;
  const pagesWrap = wraps.length === 1 ? wraps[0] : null;
  return {
    rootCount: roots.length, rootModes, presentation, wrapperCount: wraps.length,
    pagesListCount: pagesLists.length, pagesDirect: pagesLists.length === 1 && pagesWrap?.contains(pagesLists[0]) &&
      pages.every(node => node.classList.contains('-cv-page')) && pages.length === pagesLists[0].children.length,
    seekCount: seeks.length, seekType: seek?.type || '', min, max, step, value,
    currentCount: currentNodes.length, totalCount: totalNodes.length, current, total,
    wrapperTotal: pages.length, slots, viewportWidth: pagesWrap ? rect(pagesWrap).width : 0,
    viewportHeight: pagesWrap ? rect(pagesWrap).height : 0,
    pagesWrapRect: pagesWrap ? rect(pagesWrap) : null, modeLastPage,
    rootRect: root ? rect(root) : null,
  };
}"""

_CAPTURE_CANVASES_SCRIPT = r"""(expected) => {
  const root = document.querySelector('.-cv');
  const pages = root ? root.querySelector('.-cv-pages') : null;
  const seek = root ? root.querySelector('.-cv-input-seek') : null;
  const counter = root ? root.querySelector('.-cv-f-page-current') : null;
  const total = root ? root.querySelector('.-cv-f-page-total') : null;
  const allPages = pages ? [...pages.children] : [];
  const selected = expected.slots.map(entry => {
    const page = allPages[entry.index];
    const canvases = page ? [...page.querySelectorAll('canvas')] : [];
    if (!page || canvases.length !== 1 || !page.classList.contains('mode-loaded') ||
        !page.classList.contains('mode-rendered') || canvases[0].width !== entry.width ||
        canvases[0].height !== entry.height) throw new Error('canvas_changed');
    const canvas = canvases[0];
    const box = canvas.getBoundingClientRect();
    if (box.width <= 0 || box.height <= 0 || canvas.width <= 0 || canvas.height <= 0 ||
        canvas.width * canvas.height * 4 > expected.maxCanvasBytes) throw new Error('canvas_not_rendered');
    return {index: entry.index, page, canvas, width: canvas.width, height: canvas.height};
  });
  const same = () => root && pages && seek && counter && total &&
    location.href === expected.route && Number(seek.value) === expected.seekValue &&
    (counter.textContent || '').trim() === String(expected.current) &&
    (total.textContent || '').trim() === String(expected.total) &&
    selected.every(entry => {
      const page = allPages[entry.index];
      return page === entry.page && page.classList.contains('mode-loaded') &&
        page.classList.contains('mode-rendered') && page.querySelectorAll('canvas').length === 1 &&
        page.querySelector('canvas') === entry.canvas && entry.canvas.width === entry.width &&
        entry.canvas.height === entry.height;
    });
  if (!same()) throw new Error('viewer_changed_before_capture');
  let sourceImages;
  try {
    sourceImages = window.__championcrossNativeCapture?.collect?.(selected, expected.maxDataUrlChars);
  } catch (_) { /* Normal rendered capture has independent proof. */ }
  const images = sourceImages ?? selected.map(entry => ({index: entry.index, width: entry.width,
    height: entry.height, dataUrl: entry.canvas.toDataURL('image/png')}));
  if (images.reduce((totalBytes, image) => totalBytes + image.dataUrl.length, 0) > expected.maxDataUrlChars)
    throw new Error('capture_size_exceeded');
  if (!same()) throw new Error('viewer_changed_during_capture');
  return {ok: true, images, sourceNative: sourceImages != null};
}"""


@dataclass(frozen=True, slots=True)
class _Slot:
    index: int
    role: str
    modes: tuple[str, ...]
    canvas_count: int
    canvas_width: int
    canvas_height: int
    rendered: bool
    rect: tuple[float, float, float, float, float, float]
    canvas_rect: tuple[float, float, float, float, float, float] | None


@dataclass(frozen=True, slots=True)
class _ViewerSnapshot:
    root_modes: tuple[str, ...]
    presentation: str
    seek_min: int
    seek_max: int
    seek_step: int
    seek_value: int
    current: int
    total: int
    mode_last_page: bool
    viewport_width: float
    viewport_height: float
    pages_viewport: tuple[float, float, float, float, float, float]
    slots: tuple[_Slot, ...]
    active_indices: tuple[int, ...]
    active_body_slots: tuple[int, ...]
    body_slots: tuple[int, ...]
    terminal_indices: tuple[int, ...]
    layout_signature: tuple[object, ...]


def _finite_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = int(value)
    return result if result == value else None


def _rect(value: object) -> tuple[float, float, float, float, float, float] | None:
    if not isinstance(value, dict):
        return None
    keys = ("left", "right", "top", "bottom", "width", "height")
    values = [value.get(key) for key in keys]
    if not all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in values):
        return None
    return tuple(float(item) for item in values)  # type: ignore[return-value]


def _parse_snapshot(raw: object) -> _ViewerSnapshot:
    if not isinstance(raw, dict):
        raise UnknownPageStateError("Championcross Viewer snapshot is malformed")
    if (
        raw.get("rootCount") != 1
        or raw.get("presentation") not in {"spread", "single"}
        or raw.get("wrapperCount") != 1
        or raw.get("pagesListCount") != 1
        or raw.get("pagesDirect") is not True
        or raw.get("seekCount") != 1
        or raw.get("seekType") != "range"
        or raw.get("currentCount") != 1
        or raw.get("totalCount") != 1
        or raw.get("modeLastPage") not in {True, False}
    ):
        raise UnknownPageStateError("Championcross Viewer controls or page owner are ambiguous")
    root_modes = raw.get("rootModes")
    if not isinstance(root_modes, list) or not all(isinstance(item, str) for item in root_modes):
        raise UnknownPageStateError("Championcross Viewer direction markers are missing")
    required_modes = {"mode-h", "mode-dir-rtl", "mode-nav-dir-rtl"}
    root_mode_allowlist = _VIEWER_LAYOUT_MODES | _VIEWER_FEATURE_MODES
    if not required_modes.issubset(root_modes) or not set(root_modes).issubset(root_mode_allowlist):
        raise UnknownPageStateError("Championcross Viewer direction is not a witnessed RTL layout")
    if raw["presentation"] == "spread":
        if not {"mode-spread", "mode-pc"}.issubset(root_modes) or "mode-single" in root_modes:
            raise UnknownPageStateError("Championcross spread presentation markers are ambiguous")
    elif not {"mode-single", "mode-sp"}.issubset(root_modes) or "mode-spread" in root_modes:
        raise UnknownPageStateError("Championcross single-page presentation markers are ambiguous")
    slots_raw = raw.get("slots")
    viewport_width = raw.get("viewportWidth")
    viewport_height = raw.get("viewportHeight")
    if (
        not isinstance(slots_raw, list)
        or not slots_raw
        or len(slots_raw) > MAX_VIEWER_WRAPPERS
        or not isinstance(viewport_width, (int, float))
        or isinstance(viewport_width, bool)
        or viewport_width <= 0
        or not isinstance(viewport_height, (int, float))
        or isinstance(viewport_height, bool)
        or viewport_height <= 0
    ):
        raise UnknownPageStateError("Championcross Viewer page count or viewport is invalid")
    slots: list[_Slot] = []
    for index, value in enumerate(slots_raw):
        if not isinstance(value, dict) or value.get("index") != index:
            raise UnknownPageStateError("Championcross Viewer page wrappers are not contiguous")
        raw_role = value.get("role")
        if raw_role == "pending":
            raise UnknownPageStateError("Championcross Viewer has a page slot that did not render")
        if raw_role not in {
            "body", "body-pending", "top-pr", "top-empty", "ci", "pr", "prelast-ad", "good", "last"
        }:
            raise UnknownPageStateError("Championcross Viewer has an unfamiliar page slot")
        role = "body" if raw_role in {"body", "body-pending"} else raw_role
        modes = value.get("modes")
        classes = value.get("classes")
        width = _finite_int(value.get("canvasWidth"))
        height = _finite_int(value.get("canvasHeight"))
        canvas_count = _finite_int(value.get("canvasCount"))
        rect = _rect(value.get("rect"))
        canvas_rect = _rect(value.get("canvasRect"))
        if (
            not isinstance(modes, list)
            or not all(isinstance(item, str) for item in modes)
            or not isinstance(classes, list)
            or not all(isinstance(item, str) for item in classes)
            or any(item.startswith("mode-") and item not in _MODE_CLASSES for item in classes)
            or rect is None
            or rect[4] <= 0
            or rect[5] <= 0
            or canvas_count is None
        ):
            raise UnknownPageStateError("Championcross Viewer page role or geometry is malformed")
        rendered = raw_role == "body"
        if rendered and (
            canvas_count != 1 or width is None or height is None or width <= 0 or height <= 0
            or canvas_rect is None or canvas_rect[4] <= 0 or canvas_rect[5] <= 0
        ):
            raise UnknownPageStateError("Championcross body canvas is not rendered")
        if not rendered and role == "body" and canvas_count not in {0, 1}:
            raise UnknownPageStateError("Championcross inactive body has an ambiguous canvas")
        if role != "body" and canvas_count != 0:
            raise UnknownPageStateError("Championcross non-body slot unexpectedly contains a canvas")
        slots.append(
            _Slot(
                index=index,
                role=role,
                modes=tuple(modes),
                canvas_count=canvas_count,
                canvas_width=width or 0,
                canvas_height=height or 0,
                rendered=rendered,
                rect=rect,
                canvas_rect=canvas_rect,
            )
        )
    roles = [slot.role for slot in slots]
    if roles[-1:] != ["last"]:
        raise UnknownPageStateError("Championcross Viewer terminal markers are not at the tail")
    presentation = raw["presentation"]
    paired_terminal = presentation == "spread" and len(roles) % 2 == 0
    if paired_terminal:
        if roles[-2:] != ["good", "last"]:
            raise UnknownPageStateError("Championcross even spread END markers are malformed")
        terminal_indices = (len(roles) - 2, len(roles) - 1)
        prefix_end = len(roles) - 2
    else:
        terminal_indices = (len(roles) - 1,)
        prefix_end = len(roles) - 1
    body_start = 1 if roles[0] == "top-pr" else 0
    has_top_empty = _TOP_EMPTY_MODE in root_modes
    blank_indices = [index for index, role in enumerate(roles) if role == "top-empty"]
    if has_top_empty:
        # The viewer pairs the top PR with a blank on the first spread.
        # Require that exact pair before excluding either slot from body tracking.
        if presentation != "spread" or body_start != 1 or blank_indices != [1]:
            raise UnknownPageStateError("Championcross Viewer top empty lead-in is malformed")
        body_start = 2
    elif blank_indices:
        raise UnknownPageStateError("Championcross Viewer top empty marker is missing")
    cursor = body_start
    while cursor < prefix_end and roles[cursor] == "body":
        cursor += 1
    body_slots = tuple(range(body_start, cursor))
    if not body_slots:
        raise UnknownPageStateError("Championcross Viewer has no rendered body pages")
    tail = roles[cursor:prefix_end]
    if tail:
        if tail[0] == "ci":
            tail = tail[1:]
        if "ci" in tail or any(role not in {"pr", "prelast-ad", "good"} for role in tail):
            raise UnknownPageStateError("Championcross Viewer interstitial order is unfamiliar")
        if tail.count("prelast-ad") > 1 or ("prelast-ad" in tail and tail.index("prelast-ad") != len(tail) - (2 if tail[-1] == "good" else 1)):
            raise UnknownPageStateError("Championcross Viewer advertisement markers are ambiguous")
        if tail.count("good") > 1 or ("good" in tail and tail[-1] != "good"):
            raise UnknownPageStateError("Championcross Viewer penultimate marker is ambiguous")
    misplaced_good = any(
        role == "good" and not (not paired_terminal and index == len(roles) - 2)
        for index, role in enumerate(roles[:prefix_end])
    )
    if (
        any(role == "top-pr" for role in roles[1:])
        or "last" in roles[:prefix_end]
        or misplaced_good
    ):
        raise UnknownPageStateError("Championcross Viewer page marker order is invalid")

    minimum = _finite_int(raw.get("min"))
    maximum = _finite_int(raw.get("max"))
    step = _finite_int(raw.get("step"))
    value = _finite_int(raw.get("value"))
    current = _finite_int(raw.get("current"))
    total = _finite_int(raw.get("total"))
    page_width = 2 if raw["presentation"] == "spread" else 1
    expected_step = page_width
    expected_max = (
        2 * ((len(slots) - 1) // 2) + 1
        if page_width == 2
        else len(slots)
    )
    if (
        minimum != 1
        or maximum != expected_max
        or step != expected_step
        or value is None
        or value < minimum
        or value > maximum
        or (maximum - value) % step != 0
    ):
        raise UnknownPageStateError("Championcross public seek range disagrees with its page layout")
    first = maximum - value
    active_indices = tuple(range(first, min(first + page_width, len(slots))))
    if current != first + 1 or total != maximum or not active_indices:
        raise UnknownPageStateError("Championcross Viewer counter disagrees with the public seek")
    pages_viewport = _rect(raw.get("pagesWrapRect"))
    if pages_viewport is None or pages_viewport[4] <= 0 or pages_viewport[5] <= 0:
        raise UnknownPageStateError("Championcross page viewport geometry is unavailable")
    visible_indices = tuple(
        slot.index
        for slot in slots
        if min(slot.rect[1], pages_viewport[1]) - max(slot.rect[0], pages_viewport[0]) > 0.5
        and min(slot.rect[3], pages_viewport[3]) - max(slot.rect[2], pages_viewport[2]) > 0.5
    )
    if visible_indices != active_indices:
        raise UnknownPageStateError("Championcross visible wrappers disagree with the public seek")
    intervals = sorted(
        (
            max(slots[index].rect[0], pages_viewport[0]),
            min(slots[index].rect[1], pages_viewport[1]),
        )
        for index in active_indices
    )
    covered = 0.0
    edge = 0.0
    for left, right in intervals:
        if right <= left:
            continue
        covered += max(0.0, right - max(left, edge))
        edge = max(edge, right)
    if len(active_indices) == 1:
        only = slots[active_indices[0]]
        overlap = min(only.rect[1], pages_viewport[1]) - max(only.rect[0], pages_viewport[0])
        if overlap / only.rect[4] < 0.95:
            raise UnknownPageStateError("Championcross active page wrapper is clipped by the viewport")
    elif covered / pages_viewport[4] < 0.95:
        raise UnknownPageStateError("Championcross active spread does not cover the viewport")
    if presentation == "spread" and len(active_indices) == 2 and not (
        slots[active_indices[0]].rect[0] > slots[active_indices[1]].rect[0]
    ):
        raise UnknownPageStateError("Championcross spread wrapper order is not observed right-to-left")
    active_body = tuple(index for index in active_indices if slots[index].role == "body")
    terminal_now = (
        raw["modeLastPage"] is True
        and value == minimum
        and active_indices == terminal_indices
    )
    if raw["modeLastPage"] is True and not terminal_now:
        raise UnknownPageStateError("Championcross END marker appeared outside the terminal spread")
    stable_root_modes = tuple(
        mode for mode in root_modes
        if mode in _VIEWER_LAYOUT_MODES
    )
    signature: tuple[object, ...] = (
        stable_root_modes,
        presentation,
        minimum,
        maximum,
        step,
        tuple((slot.index, slot.role) for slot in slots),
        terminal_indices,
    )
    return _ViewerSnapshot(
        root_modes=tuple(root_modes),
        presentation=presentation,
        seek_min=minimum,
        seek_max=maximum,
        seek_step=step,
        seek_value=value,
        current=current,
        total=total,
        mode_last_page=raw["modeLastPage"],
        viewport_width=float(viewport_width),
        viewport_height=float(viewport_height),
        pages_viewport=pages_viewport,
        slots=tuple(slots),
        active_indices=active_indices,
        active_body_slots=active_body,
        body_slots=body_slots,
        terminal_indices=terminal_indices,
        layout_signature=signature,
    )


class _ChampioncrossNavigationGuard:
    def __init__(self, page: Page) -> None:
        self.page = page
        self.expected_url: str | None = None
        self.initial_navigation_seen = False
        self.violation = False
        self.reason: str | None = None

    def allow_initial(self, expected_url: str) -> None:
        self.expected_url = expected_url

    async def __call__(self, route) -> None:
        request = route.request
        try:
            parsed = urlsplit(request.url)
            main = request.is_navigation_request() and request.frame == self.page.main_frame
            expected_episode_path = (
                urlsplit(self.expected_url).path if self.expected_url is not None else None
            )
            episode_read = (
                self.expected_url is not None
                and request.method == "POST"
                and parsed.scheme == "https"
                and parsed.netloc == ALLOWED_HOST
                and expected_episode_path is not None
                and parsed.path
                in {
                    f"/api{expected_episode_path}/read",
                    f"/api{expected_episode_path}/readCompleted",
                }
                and request.resource_type == "fetch"
                and not request.is_navigation_request()
                and request.frame == self.page.main_frame
            )
        except (PlaywrightError, ValueError):
            self.violation = True
            self.reason = "request_identity"
            await route.abort()
            return
        if parsed.hostname == ALLOWED_HOST and request.method.upper() != "GET":
            if not (
                episode_read
                or (
                    is_known_championcross_missions_telemetry(request.method, request.url)
                    and not request.is_navigation_request()
                )
            ):
                self.violation = True
                self.reason = "unexpected_write"
            await route.abort()
            return
        if main:
            if (
                self.initial_navigation_seen
                or request.method.upper() != "GET"
                or request.url != self.expected_url
            ):
                self.violation = True
                self.reason = "unexpected_navigation"
                await route.abort()
                return
            self.initial_navigation_seen = True
            response = None
            try:
                response = await _fetch_main_document_response_without_redirect(route)
                if response is None:
                    return
                if 300 <= int(response.status) < 400 and response.status != 304:
                    self.violation = True
                    self.reason = "redirect"
                    await route.abort()
                else:
                    await route.fulfill(response=response)
            except Exception:  # noqa: BLE001 - fail closed without retaining transport text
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
        await route.fallback()

    def raise_if_failed(self) -> None:
        if self.violation:
            raise UnknownPageStateError(
                f"Championcross blocked an unexpected request or navigation ({self.reason})"
            )


async def _fetch_main_document_response_without_redirect(route):
    return await route.fetch(max_redirects=0, max_retries=0, timeout=15_000)


class ChampioncrossAdapter(SiteAdapter):
    """Capture only an exact episode with verified direct free access."""

    page_change_timeout_ms = VIEWER_TIMEOUT_MS

    def __init__(self) -> None:
        self._target_url: str | None = None
        self._episode_id: str | None = None
        self._expected_work_id: str | None = None
        self._catalog_grant_until: datetime | None = None
        self._expected_episode_id: str | None = None
        self._work_key: str | None = None
        self._proof: ChampioncrossEpisodeProof | None = None
        self._guard: _ChampioncrossNavigationGuard | None = None
        self._layout: _ViewerSnapshot | None = None
        self._captured_slots: list[int] = []
        self._last_capture_slots: tuple[int, ...] = ()
        self._capture_mode = "rendered_canvas_png"
        self._pending: tuple[str, int, tuple[int, ...]] | None = None
        self._ended = False

    def get_access_profile(self):
        return championcross_access_profile()

    def get_output_metadata(self) -> dict[str, str | None]:
        return {"genre": "漫画"}

    def get_initialize_timeout_ms(self, default_ms: int) -> int:
        listing_budget = LISTING_LOOKUP_TIMEOUT_MS if self._expected_work_id is None else 0
        return max(default_ms, ACCESS_WAIT_MS + listing_budget + 2 * VIEWER_TIMEOUT_MS)

    def resolve_initial_navigation_url(self, source_url: str) -> str:
        parsed = parse_episode_proof_url(source_url)
        if parsed is None:
            raise UnknownPageStateError("Championcross Viewer requires a canonical episode URL")
        self._target_url, self._episode_id = parsed
        if self._expected_episode_id is not None and self._episode_id != self._expected_episode_id:
            raise UnknownPageStateError("Championcross episode URL differs from the configured Catalog target")
        if self._guard is not None:
            self._guard.allow_initial(self._target_url)
        return self._target_url

    async def configure_target_identity(self, external_id: str, work_key: str) -> None:
        match = EXTERNAL_ID_PATTERN.fullmatch(external_id)
        if match is None or not isinstance(work_key, str) or not work_key.strip():
            raise UnknownPageStateError("Championcross Catalog target identity is malformed")
        self._expected_work_id = match.group("work")
        self._expected_episode_id = match.group("episode")
        self._work_key = work_key

    def configure_existing_access_grant(self, access_granted_until: datetime | None) -> None:
        self._catalog_grant_until = access_granted_until

    async def prepare_page(self, page: Page) -> None:
        self._guard = _ChampioncrossNavigationGuard(page)
        if self._target_url is not None:
            self._guard.allow_initial(self._target_url)
        await page.route("**/*", self._guard)
        try:
            await page.add_init_script(NATIVE_CAPTURE_SCRIPT)
        except PlaywrightError:
            # Native capture is optional. The rendered path uses its own proof.
            pass

    async def configure_run(self, page: Page, access_strategy: str) -> None:
        del page
        if access_strategy not in {"auto", "direct"}:
            raise UnsupportedAccessStrategyError(
                "Championcross Viewer supports non-consuming direct access only"
            )

    async def configure_quota_resource(self, page: Page, quota_resource: str | None) -> None:
        del page
        if quota_resource is not None:
            raise UnknownPageStateError("Championcross Viewer does not support quota resources")

    async def initialize(self, page: Page) -> None:
        self._require_target(page)
        self._raise_if_guard_failed()
        if self._guard is None or not self._guard.initial_navigation_seen:
            raise UnknownPageStateError("Championcross entry was not loaded through its exact document route")
        assert self._target_url is not None and self._episode_id is not None
        self._proof = await wait_for_episode_access(
            page, episode_url=self._target_url, episode_id=self._episode_id,
            expected_work_id=self._expected_work_id, allow_listing_lookup=self._expected_work_id is None,
            catalog_grant_until=self._catalog_grant_until,
        )
        first = await self._wait_stable_snapshot(page)
        first_body_slots = tuple(index for index in first.body_slots if index < first.seek_step)
        await self._arm_native_capture(page, first_body_slots)
        await self._set_seek_value(page, first.seek_max)
        rewound = await self._wait_for_snapshot(
            page,
            lambda snapshot: snapshot.seek_value == snapshot.seek_max
            and snapshot.current == 1
            and snapshot.active_indices[0] == 0,
            reason="Championcross Viewer did not rewind to the first spread",
        )
        if rewound.layout_signature != first.layout_signature:
            raise UnknownPageStateError("Championcross Viewer layout changed during rewind")
        first_group_roles = tuple(rewound.slots[index].role for index in rewound.active_indices)
        if not rewound.active_body_slots and first_group_roles not in {
            ("top-pr",), ("top-pr", "top-empty")
        }:
            raise UnknownPageStateError("Championcross rewound first spread has no body or observed top blank")
        self._layout = rewound

    async def detect_state(self, page: Page) -> PageState:
        self._require_target(page)
        self._raise_if_guard_failed()
        await self.get_content_context(page)
        if self._ended:
            return PageState.END
        observation = await self._try_stable_snapshot(page)
        if observation is None:
            return PageState.LOADING
        self._require_layout(observation)
        if observation.mode_last_page:
            if self._captured_slots != list(observation.body_slots):
                raise UnknownPageStateError("Championcross END arrived before complete body coverage")
            assert self._proof is not None and self._target_url is not None
            await require_current_episode_access(
                page, episode_url=self._target_url, proof=self._proof
            )
            self._ended = True
            self._pending = None
            return PageState.END
        next_offset = len(self._captured_slots)
        if observation.active_body_slots:
            if any(not observation.slots[index].rendered for index in observation.active_body_slots):
                return PageState.LOADING
            expected = observation.body_slots[
                next_offset : next_offset + len(observation.active_body_slots)
            ]
            if observation.active_body_slots != expected or not expected:
                raise UnknownPageStateError("Championcross body spread has a gap or repeats a page")
            return PageState.CONTENT
        preceding_body = tuple(
            index for index in observation.body_slots if index < observation.active_indices[0]
        )
        if tuple(self._captured_slots) != preceding_body:
            raise UnknownPageStateError("Championcross non-body spread skipped an uncaptured body page")
        if next_offset >= len(observation.body_slots):
            # The remaining observed reader positions are only known interstitial/tail slots.
            return PageState.AD
        return PageState.AD

    async def has_readable_current_episode(self, page: Page, *, source_url: str) -> bool:
        if self._target_url is None or source_url != self._target_url:
            return False
        try:
            self._raise_if_guard_failed()
            if self._proof is not None:
                await require_current_episode_access(
                    page, episode_url=self._target_url, proof=self._proof
                )
            else:
                await wait_for_episode_access(
                    page, episode_url=self._target_url, episode_id=self._episode_id or "",
                    expected_work_id=self._expected_work_id,
                    catalog_grant_until=self._catalog_grant_until,
                )
            return await has_visible_reader_body(
                page, self._target_url, BODY_CANVAS_SELECTOR, gate_selector=".ep-charge-act-btn",
            )
        except (AccessResourceUnavailableError, UnknownPageStateError):
            return False

    async def get_capture_target(self, page: Page) -> Locator:
        del page
        raise UnknownPageStateError("Championcross capture requires its verified rendered canvas")

    async def get_capture_targets(self, page: Page) -> tuple[Locator, ...]:
        del page
        raise UnknownPageStateError("Championcross generic screenshot fallback is disabled")

    async def capture_page(self, page: Page) -> tuple[CaptureResult, ...] | None:
        self._require_target(page)
        self._raise_if_guard_failed()
        await self.get_content_context(page)
        observation = await self._wait_stable_snapshot(page)
        self._require_layout(observation)
        if observation.mode_last_page or not observation.active_body_slots:
            raise UnknownPageStateError("Championcross has no active body canvas to capture")
        if any(not observation.slots[index].rendered for index in observation.active_body_slots):
            raise UnknownPageStateError("Championcross active body canvas is still loading")
        assert self._proof is not None and self._target_url is not None
        await require_current_episode_access(
            page, episode_url=self._target_url, proof=self._proof
        )
        offset = len(self._captured_slots)
        expected = observation.body_slots[offset : offset + len(observation.active_body_slots)]
        if observation.active_body_slots != expected or self._captured_slots != list(observation.body_slots[:offset]):
            raise UnknownPageStateError("Championcross capture would skip or repeat a body page")
        entries = []
        for index in expected:
            slot = observation.slots[index]
            entries.append(
                {
                    "index": index,
                    "width": slot.canvas_width,
                    "height": slot.canvas_height,
                }
            )
        try:
            result = await page.evaluate(
                _CAPTURE_CANVASES_SCRIPT,
                {
                    "route": self._target_url,
                    "seekValue": observation.seek_value,
                    "current": observation.current,
                    "total": observation.total,
                    "slots": entries,
                    "maxCanvasBytes": MAX_CANVAS_BYTES,
                    "maxDataUrlChars": MAX_CAPTURE_DATA_URL_CHARS,
                },
            )
        except PlaywrightError as exc:
            raise UnknownPageStateError("Championcross rendered canvas was unreadable or changed") from exc
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise UnknownPageStateError("Championcross rendered canvas capture proof is malformed")
        images = result.get("images")
        if not isinstance(images, list) or len(images) != len(expected):
            raise UnknownPageStateError("Championcross capture omitted an active body canvas")
        captures: list[CaptureResult] = []
        for index, image in zip(expected, images, strict=True):
            if (
                not isinstance(image, dict)
                or image.get("index") != index
                or not isinstance(image.get("width"), int)
                or not isinstance(image.get("height"), int)
                or not isinstance(image.get("dataUrl"), str)
            ):
                raise UnknownPageStateError("Championcross rendered canvas result is malformed")
            data_url = image["dataUrl"]
            prefix = "data:image/png;base64,"
            if not data_url.startswith(prefix):
                raise UnknownPageStateError("Championcross rendered canvas did not return PNG data")
            try:
                data = base64.b64decode(data_url[len(prefix) :], validate=True)
                capture = capture_png_bytes(data)
            except (ValueError, TypeError) as exc:
                raise UnknownPageStateError("Championcross rendered canvas PNG is invalid") from exc
            if (capture.width, capture.height) != (image["width"], image["height"]):
                raise UnknownPageStateError("Championcross rendered canvas dimensions changed")
            captures.append(capture)
        if not captures or sum(len(capture.data) for capture in captures) > MAX_CAPTURE_BYTES:
            raise UnknownPageStateError("Championcross rendered spread exceeds its capture bound")
        captured = tuple(captures)
        self._capture_mode = "rendered_canvas_png"
        if result.get("sourceNative") is True:
            self._capture_mode = "source_canvas_png"
            native_webp = await asyncio.to_thread(
                encode_native_webp, captured, max_bytes=MAX_CAPTURE_BYTES
            )
            if native_webp:
                captured = native_webp
                self._capture_mode = "source_canvas_lossless_vp8l"
        self._captured_slots.extend(expected)
        self._last_capture_slots = expected
        return captured

    async def get_content_identity(self, page: Page) -> ContentIdentity:
        self._require_target(page)
        await self.get_content_context(page)
        observation = await self._wait_stable_snapshot(page)
        self._require_layout(observation)
        if observation.mode_last_page or not observation.active_body_slots:
            raise UnknownPageStateError("Championcross current body identity is unavailable")
        if any(not observation.slots[index].rendered for index in observation.active_body_slots):
            raise UnknownPageStateError("Championcross current body identity is loading")
        offset = len(self._captured_slots)
        expected = observation.body_slots[offset : offset + len(observation.active_body_slots)]
        if observation.active_body_slots != expected:
            raise UnknownPageStateError("Championcross content identity is not the next body spread")
        page_number = offset + 1
        return ContentIdentity(
            page_id=",".join(str(index) for index in observation.active_body_slots),
            page_number=page_number,
            source_id=self._episode_id,
        )

    async def get_content_context(self, page: Page) -> ContentContext:
        self._require_target(page)
        self._raise_if_guard_failed()
        if self._proof is None or self._episode_id is None:
            raise UnknownPageStateError("Championcross free access proof has not been established")
        try:
            identity = await page.evaluate(
                """() => {
                  const roots = [...document.querySelectorAll('.-cv')];
                  const headers = [...document.querySelectorAll('header#xHeader')];
                  const links = headers.length === 1
                    ? [...headers[0].querySelectorAll('a.ep-h-main-h-series')] : [];
                  const root = roots.length === 1 ? roots[0] : null;
                  const header = headers.length === 1 ? headers[0] : null;
                  const link = links.length === 1 ? links[0] : null;
                  return {route: location.href, seriesId: root?.getAttribute('data-series-id') || '',
                    headerSeriesId: header?.getAttribute('data-series-hash') || '',
                    workHref: link?.href || ''};
                }"""
            )
        except PlaywrightError as exc:
            raise UnknownPageStateError("Championcross work/episode identity could not be rechecked") from exc
        if (
            not isinstance(identity, dict)
            or identity.get("route") != self._target_url
            or identity.get("seriesId") != self._proof.work_id
            or identity.get("headerSeriesId") != self._proof.work_id
            or identity.get("workHref") != f"https://{ALLOWED_HOST}/series/{self._proof.work_id}"
            or (self._expected_work_id is not None and identity.get("seriesId") != self._expected_work_id)
        ):
            raise UnknownPageStateError("Championcross Viewer changed work or episode before END")
        return ContentContext(
            content_id=self._episode_id,
            work_id=self._proof.work_id,
            episode_id=self._episode_id,
            title=self._proof.episode_title,
        )

    async def go_next(self, page: Page) -> None:
        self._require_target(page)
        self._raise_if_guard_failed()
        await self.get_content_context(page)
        observation = await self._wait_stable_snapshot(page)
        self._require_layout(observation)
        if self._pending is not None:
            raise UnknownPageStateError("Championcross has an unverified page transition")
        if observation.mode_last_page or self._ended:
            raise UnknownPageStateError("Championcross cannot advance past its verified END")
        if observation.active_body_slots:
            if not self._last_capture_slots or observation.active_body_slots != self._last_capture_slots:
                raise UnknownPageStateError("Championcross cannot advance before capturing the current body spread")
            if self._captured_slots != list(observation.body_slots[: len(self._captured_slots)]):
                raise UnknownPageStateError("Championcross captured body sequence is not contiguous")
        else:
            preceding_body = tuple(
                index for index in observation.body_slots if index < observation.active_indices[0]
            )
            if tuple(self._captured_slots) != preceding_body:
                raise UnknownPageStateError("Championcross cannot pass a non-body spread over uncaptured body")
        if len(self._captured_slots) == len(observation.body_slots):
            target_value = observation.seek_min
            transition = "terminal"
        else:
            target_value = observation.seek_value - observation.seek_step
            if target_value < observation.seek_min:
                raise UnknownPageStateError("Championcross next spread would leave the observed seek range")
            transition = "body"
        expected_slots: tuple[int, ...] = ()
        if transition == "body":
            next_first = observation.seek_max - target_value
            next_width = 2 if observation.presentation == "spread" else 1
            expected_slots = tuple(
                index for index in range(next_first, min(next_first + next_width, len(observation.slots)))
                if observation.slots[index].role == "body"
            )
        await self._arm_native_capture(page, expected_slots)
        await self._set_seek_value(page, target_value)
        self._pending = (transition, observation.seek_value, expected_slots)

    async def wait_for_change(
        self, page: Page, previous_identity: ContentIdentity | None
    ) -> None:
        del previous_identity
        self._require_target(page)
        self._raise_if_guard_failed()
        await self.get_content_context(page)
        if self._pending is None:
            raise UnknownPageStateError("Championcross has no pending public seek transition")
        kind, previous_value, expected_slots = self._pending
        if kind == "terminal":
            observed = await self._wait_for_snapshot(
                page,
                lambda row: row.seek_value == row.seek_min
                and row.mode_last_page is True
                and row.active_indices == row.terminal_indices
                and self._captured_slots == list(row.body_slots),
                reason="Championcross terminal marker did not follow complete body coverage",
            )
            self._require_layout(observed)
            assert self._proof is not None and self._target_url is not None
            await require_current_episode_access(
                page, episode_url=self._target_url, proof=self._proof
            )
            self._pending = None
            self._ended = True
            return
        if expected_slots:
            target_predicate = lambda row: row.seek_value == previous_value - row.seek_step and row.active_body_slots == expected_slots
        else:
            target_predicate = lambda row: row.seek_value == previous_value - row.seek_step and not row.active_body_slots
        observed = await self._wait_for_snapshot(
            page,
            target_predicate,
            reason="Championcross next observed spread did not settle",
        )
        self._require_layout(observed)
        if observed.active_body_slots:
            expected = observed.body_slots[
                len(self._captured_slots) : len(self._captured_slots) + len(observed.active_body_slots)
            ]
            if observed.active_body_slots != expected:
                raise UnknownPageStateError("Championcross page turn skipped or repeated body slots")
        self._pending = None

    async def collect_debug_metadata(self, page: Page) -> dict[str, Any]:
        del page
        return {
            "capture_mode": self._capture_mode,
            "episode_id": self._episode_id,
            "work_id": self._proof.work_id if self._proof else None,
            "body_slot_count": len(self._layout.body_slots) if self._layout else None,
            "captured_body_slots": list(self._last_capture_slots),
            "viewer_presentation": self._layout.presentation if self._layout else None,
            "end_verified": self._ended,
        }

    async def _wait_stable_snapshot(self, page: Page) -> _ViewerSnapshot:
        deadline = asyncio.get_running_loop().time() + VIEWER_TIMEOUT_MS / 1000
        previous: _ViewerSnapshot | None = None
        last_error = "no stable snapshot"
        while asyncio.get_running_loop().time() < deadline:
            self._raise_if_guard_failed()
            self._require_target(page)
            raw = await self._read_raw_snapshot(page)
            try:
                current = _parse_snapshot(raw)
            except UnknownPageStateError as exc:
                last_error = str(exc)
                previous = None
                await page.wait_for_timeout(VIEWER_POLL_MS)
                continue
            if previous is not None and self._same_observation(previous, current):
                return current
            previous = current
            await page.wait_for_timeout(STABILITY_INTERVAL_MS)
        raise UnknownPageStateError(
            f"Championcross Viewer did not reach a stable supported layout ({last_error})"
        )

    async def _try_stable_snapshot(self, page: Page) -> _ViewerSnapshot | None:
        try:
            return await self._wait_stable_snapshot(page)
        except UnknownPageStateError as exc:
            if str(exc).startswith("Championcross Viewer did not reach a stable supported layout"):
                return None
            raise

    async def _wait_for_snapshot(self, page: Page, predicate, *, reason: str) -> _ViewerSnapshot:
        deadline = asyncio.get_running_loop().time() + VIEWER_TIMEOUT_MS / 1000
        previous: _ViewerSnapshot | None = None
        while asyncio.get_running_loop().time() < deadline:
            self._raise_if_guard_failed()
            self._require_target(page)
            raw = await self._read_raw_snapshot(page)
            try:
                current = _parse_snapshot(raw)
            except UnknownPageStateError:
                previous = None
                await page.wait_for_timeout(VIEWER_POLL_MS)
                continue
            if predicate(current):
                if previous is not None and self._same_observation(previous, current):
                    return current
                previous = current
            else:
                previous = None
            await page.wait_for_timeout(STABILITY_INTERVAL_MS)
        raise UnknownPageStateError(reason)

    async def _read_raw_snapshot(self, page: Page) -> object:
        try:
            return await page.evaluate(_VIEWER_SNAPSHOT_SCRIPT)
        except (PlaywrightError, PlaywrightTimeoutError) as exc:
            raise UnknownPageStateError("Championcross Viewer state could not be read") from exc

    @staticmethod
    def _same_observation(left: _ViewerSnapshot, right: _ViewerSnapshot) -> bool:
        return (
            left.layout_signature == right.layout_signature
            and left.seek_value == right.seek_value
            and left.current == right.current
            and left.active_indices == right.active_indices
            and left.viewport_width == right.viewport_width
            and left.viewport_height == right.viewport_height
            and tuple(slot.rect for slot in left.slots) == tuple(slot.rect for slot in right.slots)
        )

    def _require_layout(self, observation: _ViewerSnapshot) -> None:
        if self._layout is None or observation.layout_signature != self._layout.layout_signature:
            raise UnknownPageStateError("Championcross Viewer slot mapping changed during capture")

    async def _arm_native_capture(self, page: Page, slots: tuple[int, ...]) -> None:
        assert self._target_url is not None and self._proof is not None
        if slots:
            await require_current_episode_access(
                page, episode_url=self._target_url, proof=self._proof
            )
        try:
            await page.evaluate(
                "([route, slots, byteLimit]) => "
                "window.__championcrossNativeCapture?.arm(route, slots, byteLimit)",
                [self._target_url, slots, MAX_CANVAS_BYTES],
            )
        except PlaywrightError:
            # Missing observer/window proof means rendered capture for this group.
            pass

    async def _set_seek_value(self, page: Page, value: int) -> None:
        self._raise_if_guard_failed()
        try:
            await page.locator(SEEK_SELECTOR).evaluate(
                """(input, nextValue) => {
                  const min = Number(input.min), max = Number(input.max), step = Number(input.step);
                  if (!Number.isInteger(nextValue) || nextValue < min || nextValue > max ||
                      (max - nextValue) % step !== 0) throw new Error('seek_value_out_of_range');
                  input.value = String(nextValue);
                  input.dispatchEvent(new Event('input', {bubbles: true}));
                  input.dispatchEvent(new Event('change', {bubbles: true}));
                }""",
                value,
            )
        except PlaywrightError as exc:
            raise UnknownPageStateError("Championcross public seek control rejected the requested value") from exc

    def _require_target(self, page: Page) -> None:
        if self._target_url is None or self._episode_id is None:
            raise UnknownPageStateError("Championcross target episode has not been configured")
        if page.url and page.url != self._target_url:
            raise UnknownPageStateError("Championcross Viewer navigated away from the exact episode")

    def _raise_if_guard_failed(self) -> None:
        if self._guard is not None:
            self._guard.raise_if_failed()


__all__ = ["ChampioncrossAdapter"]
