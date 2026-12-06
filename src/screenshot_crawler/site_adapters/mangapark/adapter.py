"""Free-only Work-page Viewer adapter for Manga Park."""

from __future__ import annotations

import asyncio
import base64
import binascii
import math
import re
import time
from dataclasses import dataclass
from io import BytesIO

from PIL import Image
from playwright.async_api import ElementHandle, Page
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from screenshot_crawler.core.capture import CaptureResult, capture_png_bytes
from screenshot_crawler.core.errors import (
    AccessResourceUnavailableError,
    UnknownPageStateError,
    UnsupportedAccessStrategyError,
)
from screenshot_crawler.core.models import ContentContext, ContentIdentity
from screenshot_crawler.core.state import PageState
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.site_adapters.base import SiteAdapter
from screenshot_crawler.site_adapters.mangapark.discovery import (
    LISTING_SELECTOR,
    OBSERVATION_TIMEOUT_SECONDS,
    WORK_URL,
    _access_profile,
    _MangaParkRequestGuard,
    parse_mangapark_source_url,
    read_mangapark_listing,
)

VIEWER_SELECTOR = ".main-container > .viewer-base > .viewer"
VIEWER_TITLE_SELECTOR = ".title-name"
MINOBI_SELECTOR = "#minobi"
COUNTER_NUMERATOR_SELECTOR = "#minobi-seekbar-pagecounter > .numerator"
COUNTER_DENOMINATOR_SELECTOR = "#minobi-seekbar-pagecounter > .denominator"
END_SELECTOR = "body#title_page > .main-container > .viewer-end-page:not(.hidden)"

VIEWER_TIMEOUT_MS = 20_000
VIEWER_POLL_MS = 120
STABILITY_INTERVAL_MS = 100
MAX_VIEWER_SLOTS = 10_000
MAX_REWIND_STEPS = 32
MAX_REWIND_MILLISECONDS = 30_000
MAX_CAPTURE_PIXELS = 24_000_000
MAX_CAPTURE_BYTES = 32 * 1024 * 1024
MAX_CAPTURE_DATA_URL_CHARS = 4 * ((MAX_CAPTURE_BYTES + 2) // 3) + 64
WEBP_ENCODE_TIMEOUT_SECONDS = 5
EXTERNAL_ID_PATTERN = re.compile(r"^(?P<work>[1-9][0-9]{0,15}):(?P<episode>[1-9][0-9]{0,15})$")

_VIEWER_SNAPSHOT_SCRIPT = r"""async (root, options) => {
  const workUrl = options.workUrl;
  const visible = node => {
    if (!node) return false;
    for (let current = node; current; current = current.parentElement) {
      const style = getComputedStyle(current);
      if (style.display === 'none' || style.visibility === 'hidden' ||
          Number(style.opacity) === 0) return false;
    }
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && rect.right > 0 && rect.bottom > 0 &&
      rect.left < innerWidth && rect.top < innerHeight &&
      node.checkVisibility({checkVisibilityCSS: true, checkOpacity: true});
  };
  const tokenFor = async url => {
    if (!url) return '';
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(url));
    return [...new Uint8Array(digest)].map(value => value.toString(16).padStart(2, '0')).join('');
  };
  const sample = async () => {
    const viewerNodes = [...document.querySelectorAll(options.viewerSelector)];
    const titles = root ? [...root.querySelectorAll(options.titleSelector)] : [];
    const minobiNodes = [...root.querySelectorAll(options.minobiSelector)];
    const endNodes = [...document.querySelectorAll(options.endSelector)];
    const gateNodes = [...document.querySelectorAll(
      '.popup-container .popupLoginRequired, .popup-container .popupVerification,' +
      'dialog,[role="dialog"],[aria-modal="true"],#challenge-running,#challenge-stage,#challenge-form'
    )];
    if (location.href !== workUrl || viewerNodes.length !== 1 || viewerNodes[0] !== root ||
        !root?.isConnected || titles.length > 1 || minobiNodes.length > 1 ||
        endNodes.length > 1) return {valid: false, reason: 'viewer_identity'};
    if (gateNodes.some(visible)) return {valid: false, reason: 'access_gate'};
    if (titles.length === 0 || minobiNodes.length === 0) {
      return {loading: true, reason: 'startup_loading'};
    }
    const title = (titles[0].textContent || '').trim();
    if (!title || !visible(root)) return {loading: true, reason: 'startup_loading'};
    const numeratorNodes = [...root.querySelectorAll(options.numeratorSelector)];
    const denominatorNodes = [...root.querySelectorAll(options.denominatorSelector)];
    if (numeratorNodes.length > 1 || denominatorNodes.length > 1) {
      return {valid: false, reason: 'counter_structure'};
    }
    if (numeratorNodes.length === 0 || denominatorNodes.length === 0) {
      return {loading: true, reason: 'startup_loading'};
    }
    const numeratorText = (numeratorNodes[0].textContent || '').trim();
    const denominatorText = (denominatorNodes[0].textContent || '').trim();
    if (!numeratorText || !denominatorText || numeratorText === '0' || denominatorText === '0') {
      return {loading: true, reason: 'startup_loading'};
    }
    if (!/^\d+$/.test(numeratorText) || !/^\d+$/.test(denominatorText)) {
      return {valid: false, reason: 'counter'};
    }
    const numerator = Number(numeratorText);
    const denominator = Number(denominatorText);
    if (numerator < 1 ||
        denominator < numerator || denominator > options.maxSlots) {
      return {valid: false, reason: 'counter'};
    }
    const minobi = minobiNodes[0];
    const faces = [...minobi.children].filter(node => node.classList.contains('manga-face'));
    const activeFaces = faces.filter(node => node.classList.contains('active'));
    if (faces.length !== minobi.children.length || activeFaces.length > 1) {
      return {valid: false, reason: 'active_face'};
    }
    if (!activeFaces.length || !visible(minobi) || !visible(activeFaces[0])) {
      return {loading: true, reason: 'startup_loading'};
    }
    const face = activeFaces[0];
    const pageNodes = [...face.children];
    if (!pageNodes.length) return {loading: true, reason: 'startup_loading'};
    if (pageNodes.length > 2 ||
        pageNodes.some(node => !node.classList.contains('manga-page'))) {
      return {valid: false, reason: 'active_pages'};
    }
    const pages = [];
    const imageNodes = [];
    const sourceUrls = [];
    for (const node of pageNodes) {
      const rect = node.getBoundingClientRect();
      const isHtmlPage = node.classList.contains('manga-page-html');
      const isImagePage = node.classList.contains('manga-page-image');
      const directImages = [...node.children].filter(child =>
        child.tagName === 'IMG' && child.classList.contains('manga-image'));
      const nestedImages = [...node.querySelectorAll('img.manga-image')];
      const directIntroControls = [...node.children].filter(child =>
        child.classList.contains('go-to-next-page'));
      if (isHtmlPage && !isImagePage && directImages.length === 0 &&
          nestedImages.length === 0 && directIntroControls.length === 1 &&
          node.children.length === 1) {
        pages.push({role: 'intro', visible: visible(node), rect: [rect.left, rect.right, rect.top,
          rect.bottom, rect.width, rect.height]});
        continue;
      }
      if (!isImagePage || isHtmlPage || directImages.length !== 1 ||
          nestedImages.length !== 1 || node.children.length !== 1 ||
          node.children[0] !== directImages[0]) {
        return {valid: false, reason: 'page_markup'};
      }
      const image = directImages[0];
      const imageRect = image.getBoundingClientRect();
      const style = getComputedStyle(image);
      let protocol = '';
      try { protocol = new URL(image.currentSrc, location.href).protocol; } catch {}
      const imageVisible = visible(node) && visible(image);
      const decoded = image.complete && image.naturalWidth > 0 && image.naturalHeight > 0;
      const imageInfo = {naturalWidth: image.naturalWidth, naturalHeight: image.naturalHeight,
        complete: image.complete, visible: imageVisible, blob: protocol === 'blob:',
        rect: [imageRect.left, imageRect.right, imageRect.top, imageRect.bottom,
          imageRect.width, imageRect.height], display: style.display, visibility: style.visibility};
      pages.push({role: 'body', visible: imageVisible, image: imageInfo,
        rect: [rect.left, rect.right, rect.top, rect.bottom, rect.width, rect.height]});
      imageNodes.push(image);
      sourceUrls.push(image.currentSrc);
    }
    const allVisibleImages = [...root.querySelectorAll('img.manga-image')].filter(visible);
    if (allVisibleImages.some(node => !imageNodes.includes(node))) {
      return {valid: false, reason: 'stale_visible_image'};
    }
    const sourceTokens = await Promise.all(sourceUrls.map(tokenFor));
    const endVisible = endNodes.length === 1 && visible(endNodes[0]);
    if (endNodes.length === 1 && !endVisible) return {valid: false, reason: 'end_visibility'};
    const snapshot = {valid: true, title, numerator, denominator, pages, sourceTokens,
      endCount: endNodes.length, endVisible, viewportWidth: innerWidth,
      viewerRect: (() => { const r = root.getBoundingClientRect();
        return [r.left, r.right, r.top, r.bottom, r.width, r.height]; })()};
    return {snapshot, viewer: root, sources: sourceUrls};
  };
  const first = await sample();
  if (first.loading) return {valid: false, reason: 'startup_loading'};
  if (!first.snapshot) return {valid: false, reason: first.reason || 'snapshot'};
  await new Promise(resolve => setTimeout(resolve, options.stabilityMs));
  const second = await sample();
  if (second.loading) return {valid: false, reason: 'startup_loading'};
  if (!second.snapshot) return {valid: false, reason: second.reason || 'snapshot'};
  const same = JSON.stringify(first.snapshot) === JSON.stringify(second.snapshot) &&
    first.viewer === second.viewer && first.sources.length === second.sources.length &&
    first.sources.every((value, index) => value === second.sources[index]);
  return {...second.snapshot, stable: same};
}"""

_CAPTURE_PIXELS_SCRIPT = r"""async (root, expected) => {
  const visible = node => {
    if (!node) return false;
    for (let current = node; current; current = current.parentElement) {
      const style = getComputedStyle(current);
      if (style.display === 'none' || style.visibility === 'hidden' ||
          Number(style.opacity) === 0) return false;
    }
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && node.checkVisibility({
      checkVisibilityCSS: true, checkOpacity: true
    });
  };
  const tokenFor = async url => {
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(url));
    return [...new Uint8Array(digest)].map(value => value.toString(16).padStart(2, '0')).join('');
  };
  const one = selector => {
    const nodes = [...root.querySelectorAll(selector)];
    return nodes.length === 1 ? nodes[0] : null;
  };
  const currentRoot = document.querySelector(expected.viewerSelector);
  const titles = [...root.querySelectorAll(expected.titleSelector)];
  const minobiNodes = [...root.querySelectorAll(expected.minobiSelector)];
  const minobi = minobiNodes.length === 1 ? minobiNodes[0] : null;
  const numeratorNodes = [...root.querySelectorAll(expected.numeratorSelector)];
  const denominatorNodes = [...root.querySelectorAll(expected.denominatorSelector)];
  const endNodes = [...document.querySelectorAll(expected.endSelector)];
  const faces = minobi ? [...minobi.children].filter(node => node.classList.contains('manga-face')) : [];
  const activeFaces = faces.filter(node => node.classList.contains('active'));
  const pages = activeFaces.length === 1 ? [...activeFaces[0].children] : [];
  const images = [];
  for (const page of pages) {
    const candidates = [...page.children].filter(node =>
      node.tagName === 'IMG' && node.classList.contains('manga-image'));
    if (page.classList.contains('manga-page-image') && candidates.length === 1) {
      images.push(candidates[0]);
    }
  }
  const count = selector => [...root.querySelectorAll(selector)];
  const firstTitle = titles.length === 1 ? (titles[0].textContent || '').trim() : '';
  const numerator = numeratorNodes.length === 1 ? Number((numeratorNodes[0].textContent || '').trim()) : NaN;
  const denominator = denominatorNodes.length === 1 ? Number((denominatorNodes[0].textContent || '').trim()) : NaN;
  const sources = images.map(image => image.currentSrc);
  const tokens = await Promise.all(sources.map(tokenFor));
  const sameDocument = () => {
    let bodyIndex = 0;
    return location.href === expected.workUrl && root.isConnected &&
    currentRoot === root && titles.length === 1 && firstTitle === expected.title &&
    Number((numeratorNodes[0]?.textContent || '').trim()) === expected.numerator &&
    Number((denominatorNodes[0]?.textContent || '').trim()) === expected.denominator &&
    endNodes.length === 0 && minobi && faces.length === minobi.children.length &&
    activeFaces.length === 1 && pages.length === expected.pages.length &&
    pages.every((page, index) => {
      if (!page.classList.contains('manga-page')) return false;
      if (expected.roles[index] === 'intro') return page.classList.contains('manga-page-html') &&
        !page.classList.contains('manga-page-image') && page.children.length === 1 &&
        page.children[0].classList.contains('go-to-next-page');
      const image = images[bodyIndex++];
      return expected.roles[index] === 'body' && page.classList.contains('manga-page-image') &&
        !page.classList.contains('manga-page-html') && page.children.length === 1 &&
        page.children[0] === image;
    }) &&
    images.length === expected.images.length &&
    tokens.length === expected.imageTokens.length &&
    tokens.every((token, index) => token === expected.imageTokens[index]) &&
    images.every((image, index) => image.complete && image.naturalWidth === expected.images[index].width &&
      image.naturalHeight === expected.images[index].height && image.currentSrc === sources[index] &&
      visible(image));
  };
  if (!sameDocument()) throw new Error('viewer_identity_changed');
  const captured = [];
  let totalChars = 0;
  for (const image of images) {
    const pixels = image.naturalWidth * image.naturalHeight;
    if (!image.complete || image.naturalWidth < 1 || image.naturalHeight < 1 ||
        pixels > expected.maxPixels) throw new Error('image_not_ready_or_oversized');
    const canvas = document.createElement('canvas');
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    const context = canvas.getContext('2d');
    if (!context) throw new Error('canvas_context_unavailable');
    context.drawImage(image, 0, 0, image.naturalWidth, image.naturalHeight);
    const dataUrl = canvas.toDataURL('image/png');
    canvas.width = 0;
    canvas.height = 0;
    if (!dataUrl.startsWith('data:image/png;base64,')) throw new Error('png_encoding_failed');
    totalChars += dataUrl.length;
    if (totalChars > expected.maxDataUrlChars) throw new Error('capture_too_large');
    captured.push({dataUrl, width: image.naturalWidth, height: image.naturalHeight});
  }
  if (!sameDocument() || !sources.every((source, index) => images[index].currentSrc === source))
    throw new Error('viewer_changed_during_capture');
  return {images: captured};
}"""

_FREE_CLICK_ADMISSION_SCRIPT = r"""(card, expected) => {
  const state = {observed: false, denied: false, reason: null};
  const controller = new AbortController();
  const rendered = node => {
    if (!node) return false;
    for (let current = node; current; current = current.parentElement) {
      const style = getComputedStyle(current);
      if (style.display === 'none' || style.visibility === 'hidden' ||
          Number(style.opacity) === 0) return false;
    }
    const rect = node.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && node.checkVisibility({
      checkVisibilityCSS: true, checkOpacity: true
    });
  };
  const predicate = () => {
    if (location.href !== expected.workUrl || !card.isConnected) return false;
    const lists = [...document.querySelectorAll(expected.listingSelector)];
    if (lists.length !== 1) return false;
    const rows = [...lists[0].children].filter(row =>
      row.tagName === 'LI' && row.dataset.chapterId === expected.episodeId &&
      row.dataset.url === `/chapter/${expected.episodeId}`);
    if (rows.length !== 1 || rows[0].children.length !== 1 || rows[0].children[0] !== card ||
        !rendered(rows[0]) || !rendered(card)) return false;
    const buckets = [...card.children];
    if (buckets.length !== 3 || !buckets[0].classList.contains('free-badge') ||
        !buckets[1].classList.contains('thumbnail') || !buckets[2].classList.contains('info')) return false;
    const badge = buckets[0];
    const images = [...badge.children].filter(node => node.tagName === 'IMG');
    if (badge.children.length !== 1 || images.length !== 1 || badge.textContent?.trim()) return false;
    const image = images[0];
    let source = null;
    try { source = new URL(image.currentSrc, location.href); } catch {}
    if (image.getAttribute('src') !== expected.badgeSrc || image.hasAttribute('srcset') ||
        source?.origin !== location.origin || source.pathname !== expected.badgeSrc ||
        source.search || source.hash || !image.complete || image.naturalWidth < 1 ||
        !rendered(badge) || !rendered(image)) return false;
    const infos = [...buckets[2].children].filter(node => node.classList.contains('info-body'));
    const titleNodes = infos.length === 1
      ? [...infos[0].querySelectorAll(':scope > p.chapterTitle')] : [];
    return titleNodes.length === 1 && titleNodes[0].textContent?.trim() === expected.title;
  };
  const onClick = event => {
    state.observed = true;
    const path = typeof event.composedPath === 'function' ? event.composedPath() : [];
    if (!path.includes(card) || !predicate()) {
      state.denied = true;
      state.reason = 'free_row_changed_at_click';
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  };
  window.addEventListener('click', onClick, {capture: true, signal: controller.signal});
  state.controller = controller;
  return state;
}"""


@dataclass(frozen=True, slots=True)
class _DisplayedImage:
    width: int
    height: int
    source_token: str
    center_x: float
    rect_width: float
    ready: bool
    visible: bool
    blob: bool


@dataclass(frozen=True, slots=True)
class _ViewerSnapshot:
    title: str
    numerator: int
    denominator: int
    roles: tuple[str, ...]
    images: tuple[_DisplayedImage, ...]
    end_visible: bool
    stable: bool
    viewport_width: float
    viewer_width: float

    @property
    def page_count(self) -> int:
        return len(self.roles)


class MangaParkAdapter(SiteAdapter):
    """Capture decoded pixels only from one freshly verified public Free chapter."""

    page_change_timeout_ms = VIEWER_TIMEOUT_MS

    def __init__(self) -> None:
        self._source_url: str | None = None
        self._work_id: str | None = None
        self._episode_id: str | None = None
        self._work_url: str | None = None
        self._work_key: str | None = None
        self._expected_work_id: str | None = None
        self._expected_episode_id: str | None = None
        self._guard: _MangaParkRequestGuard | None = None
        self._viewer: ElementHandle | None = None
        self._work_title: str | None = None
        self._episode_title: str | None = None
        self._episode_order: str | None = None
        self._total_slots: int | None = None
        self._intro_slots: int | None = None
        self._body_slot_total: int | None = None
        self._expected_numerator = 1
        self._captured_body_slots: list[int] = []
        self._previous_image_tokens: frozenset[str] = frozenset()
        self._captured_image_tokens: set[str] = set()
        self._webp_encode_timed_out = False
        self._last_snapshot: _ViewerSnapshot | None = None
        self._last_state: PageState | None = None
        self._pending_advance: tuple[int, int, int, bool] | None = None
        self._terminal_confirmed = False
        self._terminal_last_numerator: int | None = None

    def get_access_profile(self):
        return _access_profile()

    def get_output_metadata(self) -> dict[str, str | None]:
        title = None
        if self._work_title and self._episode_title:
            title = f"{self._work_title} - {self._episode_title}"
        elif self._episode_title:
            title = self._episode_title
        return {"title": title, "order": self._episode_order, "genre": "漫画"}

    def get_initialize_timeout_ms(self, default_ms: int) -> int:
        return max(default_ms, 85_000)

    def get_page_change_timeout_ms(self, default_ms: int) -> int:
        return max(default_ms, VIEWER_TIMEOUT_MS)

    def get_capture_timeout_ms(self, default_ms: int) -> int:
        return max(default_ms, VIEWER_TIMEOUT_MS)

    def resolve_initial_navigation_url(self, source_url: str) -> str:
        parsed = parse_mangapark_source_url(source_url)
        if parsed is None:
            raise UnknownPageStateError(
                "Manga Park Viewer requires an exact Work-page chapter Source locator"
            )
        work_id, episode_id = parsed
        self._source_url = source_url
        self._work_id = work_id
        self._episode_id = episode_id
        self._work_url = WORK_URL.format(work_id=work_id)
        if self._guard is not None:
            self._guard.allow_navigation(self._work_url)
        if (
            self._expected_work_id is not None
            and self._expected_work_id != work_id
        ) or (
            self._expected_episode_id is not None
            and self._expected_episode_id != episode_id
        ):
            raise UnknownPageStateError(
                "Manga Park Source locator differs from the configured Catalog chapter"
            )
        return self._work_url

    async def configure_target_identity(self, external_id: str, work_key: str) -> None:
        match = EXTERNAL_ID_PATTERN.fullmatch(external_id)
        if match is None or not isinstance(work_key, str) or not work_key.strip():
            raise UnknownPageStateError("Manga Park Catalog identity is malformed")
        self._work_key = work_key
        self._expected_work_id = match["work"]
        self._expected_episode_id = match["episode"]
        if self._work_id is not None and self._work_id != match["work"]:
            raise UnknownPageStateError(
                "Manga Park Source Work differs from the configured Catalog chapter"
            )
        if self._episode_id is not None and self._episode_id != match["episode"]:
            raise UnknownPageStateError(
                "Manga Park Source locator differs from the configured Catalog chapter"
            )

    async def prepare_page(self, page: Page) -> None:
        self._guard = _MangaParkRequestGuard(page)
        if self._work_url is not None:
            self._guard.allow_navigation(self._work_url)
        await page.route("**/*", self._guard)

    async def prepare_entry_only_page(self, page: Page) -> None:
        del page
        raise UnsupportedAccessStrategyError(
            "Manga Park Viewer does not support entry-only execution"
        )

    async def configure_run(self, page: Page, access_strategy: str) -> None:
        del page
        if access_strategy not in {"auto", "direct"}:
            raise UnsupportedAccessStrategyError(
                "Manga Park free Viewer supports direct access only"
            )

    async def configure_quota_resource(self, page: Page, quota_resource: str | None) -> None:
        del page
        if quota_resource is not None:
            raise UnsupportedAccessStrategyError(
                "Manga Park free Viewer does not support quota resources"
            )

    async def initialize_entry_only(self, page: Page) -> None:
        del page
        raise UnsupportedAccessStrategyError(
            "Manga Park Viewer does not support entry-only execution"
        )

    async def initialize(self, page: Page) -> None:
        self._require_source()
        self._raise_if_guard_failed()
        assert self._work_id is not None and self._episode_id is not None
        assert self._work_url is not None and self._source_url is not None
        if page.url != self._work_url or self._guard is None or not self._guard.navigation_consumed:
            raise UnknownPageStateError(
                "Manga Park did not load the exact guarded Work document"
            )
        await self._require_listing_preflight(page)
        viewer_count = await page.locator(VIEWER_SELECTOR).count()
        if viewer_count != 0:
            raise UnknownPageStateError(
                "Manga Park Viewer was already present before the exact Free row click"
            )

        title_matches, title = await self._matching_free_row(page)
        if title_matches != 1:
            raise UnknownPageStateError(
                "Manga Park chapter title is not unique within the Work listing"
            )
        self._episode_title = title
        if not await self._validate_exact_free_row(page, title):
            raise UnknownPageStateError(
                "Manga Park Free row changed after the fresh listing preflight"
            )
        card_root = page.locator(
            f'{_listing_rows_selector()}[data-chapter-id="{self._episode_id}"]'
            f'[data-url="/chapter/{self._episode_id}"] > .chapter-container.pointer'
            ":not(:has(> .free-badge ~ .free-badge))"
        )
        free_badge = page.locator(
            ".free-badge:has(> img:only-child)"
        ).filter(has_not_text=re.compile(r"\S"))
        badge_image = page.locator(
            "img[src='/assets/img/mangadetail_badge_free.svg']:visible:not([srcset])"
        )
        card = card_root.filter(has=free_badge).filter(has=badge_image)
        card_count = await card.count()
        card_visible = card_count == 1 and await card.is_visible()
        if not card_visible:
            raise UnknownPageStateError(
                "Manga Park exact Free row is no longer uniquely visible "
                f"(card={card_count}/{card_visible})"
            )
        card_handle = await card.element_handle()
        if card_handle is None:
            raise UnknownPageStateError("Manga Park exact Free row disappeared before click")
        try:
            admission = await card_handle.evaluate_handle(
                _FREE_CLICK_ADMISSION_SCRIPT,
                {
                    "workUrl": self._work_url,
                    "listingSelector": _listing_selector(),
                    "episodeId": self._episode_id,
                    "title": title,
                    "badgeSrc": "/assets/img/mangadetail_badge_free.svg",
                },
            )
        except PlaywrightError as exc:
            raise UnknownPageStateError(
                "Manga Park exact Free click admission could not be installed"
            ) from exc
        try:
            await card.click(timeout=VIEWER_TIMEOUT_MS)
            admission_state = await admission.evaluate(
                "state => ({observed: state.observed, denied: state.denied, reason: state.reason})"
            )
            if (
                not isinstance(admission_state, dict)
                or admission_state.get("observed") is not True
                or admission_state.get("denied") is True
            ):
                raise UnknownPageStateError(
                    "Manga Park exact Free row failed its click-time admission check"
                )
            await page.locator(VIEWER_SELECTOR).wait_for(
                state="visible", timeout=VIEWER_TIMEOUT_MS
            )
            if await page.locator(VIEWER_SELECTOR).count() != 1:
                raise UnknownPageStateError("Manga Park Viewer root is duplicated")
            self._viewer = await page.locator(VIEWER_SELECTOR).element_handle()
        except (PlaywrightError, PlaywrightTimeoutError) as exc:
            self._raise_if_guard_failed()
            raise UnknownPageStateError(
                "Manga Park exact Free row did not open the in-page Viewer"
            ) from exc
        finally:
            try:
                await admission.evaluate("state => state.controller.abort()")
            except PlaywrightError:
                pass
            await admission.dispose()
        if self._viewer is None:
            raise UnknownPageStateError("Manga Park Viewer root is unavailable")
        first = await self._wait_for_ready_viewer(page)
        if first.end_visible:
            raise UnknownPageStateError("Manga Park Viewer opened directly at its end marker")
        first = await self._rewind_to_first_slot(page, first)
        self._total_slots = first.denominator
        first_intro_count = sum(role == "intro" for role in first.roles)
        if first_intro_count not in {0, 1}:
            raise UnknownPageStateError("Manga Park first Viewer spread has duplicate intros")
        if first_intro_count and (first.numerator != 1 or first.roles[0] != "intro"):
            raise UnknownPageStateError("Manga Park intro does not occupy only slot one")
        self._intro_slots = first_intro_count
        self._body_slot_total = first.denominator - first_intro_count
        if self._body_slot_total < 1:
            raise UnknownPageStateError("Manga Park Viewer has no body images after its intro")
        self._expected_numerator = 1
        self._last_snapshot = first
        self._last_state = None
        self._validate_initial_face(first)

    async def _require_listing_preflight(self, page: Page) -> None:
        assert self._work_id is not None
        try:
            work_title, rows = await read_mangapark_listing(page, work_id=self._work_id)
        except (DiscoveryIncompleteError, PlaywrightError) as exc:
            raise UnknownPageStateError(
                "Manga Park fresh Work listing preflight did not complete"
            ) from exc
        selected = [row for row in rows if row.episode_id == self._episode_id]
        if len(selected) != 1:
            raise AccessResourceUnavailableError(
                "Manga Park chapter is absent from the current Work listing"
            )
        if selected[0].access_mode != "free":
            raise AccessResourceUnavailableError(
                "Manga Park chapter is no longer publicly Free"
            )
        self._work_title = work_title
        self._episode_order = str(selected[0].global_position)
        if sum(row.title == selected[0].title for row in rows) != 1:
            raise UnknownPageStateError(
                "Manga Park chapter title is not unique within the Work listing"
            )

    async def _matching_free_row(self, page: Page) -> tuple[int, str]:
        assert self._episode_id is not None
        _work_title, rows = await read_mangapark_listing(page, work_id=self._work_id or "")
        matches = [row for row in rows if row.episode_id == self._episode_id]
        if len(matches) != 1 or matches[0].access_mode != "free":
            raise AccessResourceUnavailableError(
                "Manga Park chapter is not exactly one current public Free row"
            )
        title = matches[0].title
        return sum(row.title == title for row in rows), title

    async def _validate_exact_free_row(self, page: Page, title: str) -> bool:
        assert self._episode_id is not None
        try:
            return await page.evaluate(
                r"""({episodeId, expectedTitle, listingSelector, freeBadgeSrc}) => {
                  const lists = [...document.querySelectorAll(listingSelector)];
                  if (lists.length !== 1) return false;
                  const rows = [...lists[0].children].filter(row =>
                    row.tagName === 'LI' && row.dataset.chapterId === episodeId);
                  if (rows.length !== 1) return false;
                  const row = rows[0];
                  const cards = [...row.children].filter(node =>
                    node.classList.contains('chapter-container') && node.classList.contains('pointer'));
                  if (cards.length !== 1 || row.children.length !== 1) return false;
                  const info = [...cards[0].children].filter(node => node.classList.contains('info'));
                  const badge = [...cards[0].children].filter(node => node.classList.contains('free-badge'));
                  const titleNodes = info.length === 1
                    ? [...info[0].querySelectorAll('.info-body > .chapterTitle')] : [];
                  if (titleNodes.length !== 1 || titleNodes[0].textContent?.trim() !== expectedTitle ||
                      badge.length !== 1 || badge[0].children.length !== 1 ||
                      badge[0].textContent?.trim()) return false;
                  const images = [...badge[0].children].filter(node => node.tagName === 'IMG');
                  const image = images.length === 1 ? images[0] : null;
                  let url = null;
                  try { url = new URL(image?.currentSrc || '', location.href); } catch {}
                  const rendered = node => {
                    if (!node) return false;
                    for (let parent = node; parent; parent = parent.parentElement) {
                      const style = getComputedStyle(parent);
                      if (style.display === 'none' || style.visibility === 'hidden' ||
                          Number(style.opacity) === 0) return false;
                    }
                    const rect = node.getBoundingClientRect();
                    return rect.width > 0 && rect.height > 0 &&
                      node.checkVisibility({checkVisibilityCSS: true, checkOpacity: true});
                  };
                  return row.dataset.url === `/chapter/${episodeId}` &&
                    row.dataset.chapterName && Number(row.dataset.chapterName) > 0 &&
                    image?.getAttribute('src') === freeBadgeSrc && !image.hasAttribute('srcset') &&
                    url?.origin === location.origin &&
                    url?.pathname === freeBadgeSrc && !url.search && !url.hash &&
                    image.complete && image.naturalWidth > 0 && rendered(row) &&
                    rendered(cards[0]) && rendered(image);
                }""",
                {
                    "episodeId": self._episode_id,
                    "expectedTitle": title,
                    "listingSelector": _listing_selector(),
                    "freeBadgeSrc": "/assets/img/mangadetail_badge_free.svg",
                },
            )
        except PlaywrightError as exc:
            raise UnknownPageStateError(
                "Manga Park exact Free row could not be revalidated"
            ) from exc

    async def _wait_for_ready_viewer(self, page: Page) -> _ViewerSnapshot:
        deadline = time.monotonic() + VIEWER_TIMEOUT_MS / 1000
        last_snapshot: _ViewerSnapshot | None = None
        while time.monotonic() < deadline:
            snapshot = await self._read_snapshot(page, allow_startup_loading=True)
            if snapshot is None:
                await page.wait_for_timeout(VIEWER_POLL_MS)
                continue
            last_snapshot = snapshot
            if any(image.ready and not image.blob for image in snapshot.images):
                raise UnknownPageStateError("Manga Park image source scheme is unfamiliar")
            if snapshot.stable and all(image.ready and image.visible and image.blob for image in snapshot.images):
                return snapshot
            await page.wait_for_timeout(VIEWER_POLL_MS)
        if last_snapshot is None:
            raise UnknownPageStateError("Manga Park Viewer did not produce a stable frame")
        raise UnknownPageStateError("Manga Park Viewer images did not decode within the bounded wait")

    async def _rewind_to_first_slot(
        self, page: Page, snapshot: _ViewerSnapshot
    ) -> _ViewerSnapshot:
        deadline = time.monotonic() + MAX_REWIND_MILLISECONDS / 1000
        steps = 0
        previous = snapshot
        while previous.numerator != 1:
            if steps >= MAX_REWIND_STEPS or time.monotonic() >= deadline:
                raise UnknownPageStateError(
                    "Manga Park saved reading position is outside the bounded rewind"
                )
            if previous.end_visible or previous.numerator <= 1:
                raise UnknownPageStateError("Manga Park rewind reached an unknown terminal state")
            try:
                await page.keyboard.press("ArrowRight")
            except PlaywrightError as exc:
                raise UnknownPageStateError("Manga Park rewind key was rejected") from exc
            step_deadline = min(deadline, time.monotonic() + VIEWER_TIMEOUT_MS / 1000)
            rewound: _ViewerSnapshot | None = None
            while time.monotonic() < step_deadline:
                current = await self._read_snapshot(page)
                if current.end_visible:
                    raise UnknownPageStateError("Manga Park rewind opened the end marker")
                if current.denominator != previous.denominator:
                    raise UnknownPageStateError("Manga Park page total changed during rewind")
                if current.numerator != previous.numerator:
                    if current.numerator + current.page_count != previous.numerator:
                        raise UnknownPageStateError(
                            "Manga Park ArrowRight rewind skipped or repeated a logical slot"
                        )
                    if not current.stable or any(
                        image.ready and (not image.visible or not image.blob)
                        for image in current.images
                    ):
                        await page.wait_for_timeout(VIEWER_POLL_MS)
                        continue
                    if {previous_image.source_token for previous_image in previous.images} & {
                        image.source_token for image in current.images
                    }:
                        await page.wait_for_timeout(VIEWER_POLL_MS)
                        continue
                    rewound = current
                    break
                await page.wait_for_timeout(VIEWER_POLL_MS)
            if rewound is None:
                raise UnknownPageStateError("Manga Park ArrowRight rewind did not settle")
            previous = rewound
            steps += 1
        if previous.numerator != 1 or previous.end_visible or not previous.stable:
            raise UnknownPageStateError("Manga Park rewind did not reach the first slot")
        self._validate_initial_face(previous)
        return previous

    def _validate_initial_face(self, snapshot: _ViewerSnapshot) -> None:
        if snapshot.numerator != 1 or snapshot.denominator < 1:
            raise UnknownPageStateError("Manga Park Viewer did not return to its first logical slot")
        intro_count = sum(role == "intro" for role in snapshot.roles)
        if intro_count not in {0, 1} or (
            intro_count == 1 and snapshot.roles[0] != "intro"
        ):
            raise UnknownPageStateError("Manga Park first spread has an unexpected intro layout")
        if any(image.ready and (not image.visible or not image.blob) for image in snapshot.images):
            raise UnknownPageStateError("Manga Park first spread image visibility is ambiguous")

    async def detect_state(self, page: Page) -> PageState:
        snapshot = await self._read_snapshot(page)
        if not snapshot.stable:
            return PageState.LOADING
        if snapshot.title != self._episode_title:
            raise UnknownPageStateError("Manga Park Viewer chapter title changed")
        if self._terminal_confirmed:
            if (
                not snapshot.end_visible
                or snapshot.numerator != self._terminal_last_numerator
                or snapshot.denominator != self._total_slots
            ):
                raise UnknownPageStateError("Manga Park confirmed END marker disappeared or drifted")
            return PageState.END
        if snapshot.end_visible:
            raise UnknownPageStateError("Manga Park end marker appeared before verified completion")
        if snapshot.denominator != self._total_slots:
            raise UnknownPageStateError("Manga Park page total changed during Viewer capture")
        if snapshot.numerator != self._expected_numerator:
            raise UnknownPageStateError("Manga Park Viewer counter skipped or repeated a slot")
        self._validate_intro_layout(snapshot)
        if not all(image.ready and image.visible and image.blob for image in snapshot.images):
            return PageState.LOADING
        if not snapshot.images:
            if (
                snapshot.numerator == 1
                and self._intro_slots == 1
                and snapshot.roles == ("intro",)
                and not self._captured_body_slots
            ):
                self._last_snapshot = snapshot
                self._last_state = PageState.AD
                return PageState.AD
            raise UnknownPageStateError("Manga Park Viewer has no recognized body image")
        self._validate_body_face(snapshot)
        expected_slots = [
            snapshot.numerator + index
            for index, role in enumerate(snapshot.roles)
            if role == "body"
        ]
        next_slot = self._next_expected_body_slot()
        if expected_slots != list(range(next_slot, next_slot + len(expected_slots))):
            raise UnknownPageStateError("Manga Park Viewer body pages are not contiguous")
        if len(self._captured_body_slots) + len(expected_slots) > (self._body_slot_total or 0):
            raise UnknownPageStateError("Manga Park Viewer exposed extra body pages")
        self._last_snapshot = snapshot
        self._last_state = PageState.CONTENT
        return PageState.CONTENT

    async def has_readable_current_episode(self, page: Page, *, source_url: str) -> bool:
        """Prove this direct Source still shows its exact decoded public body."""

        parsed = parse_mangapark_source_url(source_url)
        if parsed is None or parsed != (self._work_id, self._episode_id):
            return False
        if (
            self._expected_work_id != parsed[0]
            or self._expected_episode_id != parsed[1]
            or self._episode_title is None
            or self._total_slots is None
            or self._terminal_confirmed
        ):
            return False
        try:
            snapshot = await self._read_snapshot(page, allow_startup_loading=True)
            if (
                snapshot is None
                or snapshot.title != self._episode_title
                or snapshot.denominator != self._total_slots
            ):
                return False
            self._require_content_snapshot(snapshot)
            return True
        except (AccessResourceUnavailableError, UnknownPageStateError):
            return False

    async def get_content_context(self, page: Page) -> ContentContext:
        self._require_source()
        self._raise_if_guard_failed()
        self._require_page_url(page)
        await self._require_pinned_viewer(page)
        snapshot = await self._read_snapshot(page)
        if snapshot.title != self._episode_title:
            raise UnknownPageStateError("Manga Park Viewer chapter context changed")
        assert self._work_id is not None and self._episode_id is not None
        return ContentContext(
            content_id=f"{self._work_id}:{self._episode_id}",
            work_id=self._work_id,
            episode_id=self._episode_id,
            title=self._episode_title,
        )

    async def get_content_identity(self, page: Page) -> ContentIdentity:
        snapshot = await self._read_snapshot(page)
        self._require_content_snapshot(snapshot)
        first_body_slot = next(
            snapshot.numerator + index
            for index, role in enumerate(snapshot.roles)
            if role == "body"
        )
        assert self._episode_id is not None
        return ContentIdentity(
            page_id=f"{self._episode_id}:slot-{first_body_slot}",
            page_number=first_body_slot,
            source_id=f"mangapark:{self._work_id}:{self._episode_id}",
        )

    async def get_capture_target(self, page: Page):
        del page
        raise UnknownPageStateError(
            "Manga Park disables generic screenshot fallback; verified pixel capture is required"
        )

    async def get_capture_targets(self, page: Page):
        del page
        raise UnknownPageStateError(
            "Manga Park disables generic screenshot fallback; verified pixel capture is required"
        )

    async def capture_page(self, page: Page) -> tuple[CaptureResult, ...]:
        self._require_source()
        self._raise_if_guard_failed()
        snapshot = await self._read_snapshot(page)
        self._require_content_snapshot(snapshot)
        assert self._viewer is not None and self._work_url is not None
        expected_body_slots = [
            snapshot.numerator + index
            for index, role in enumerate(snapshot.roles)
            if role == "body"
        ]
        if expected_body_slots != self._next_expected_body_slots(len(expected_body_slots)):
            raise UnknownPageStateError("Manga Park capture would skip or repeat a body slot")
        try:
            raw = await asyncio.wait_for(
                self._viewer.evaluate(
                    _CAPTURE_PIXELS_SCRIPT,
                    {
                        "workUrl": self._work_url,
                        "title": self._episode_title,
                        "viewerSelector": VIEWER_SELECTOR,
                        "titleSelector": VIEWER_TITLE_SELECTOR,
                        "minobiSelector": MINOBI_SELECTOR,
                        "numeratorSelector": COUNTER_NUMERATOR_SELECTOR,
                        "denominatorSelector": COUNTER_DENOMINATOR_SELECTOR,
                        "endSelector": END_SELECTOR,
                        "numerator": snapshot.numerator,
                        "denominator": snapshot.denominator,
                        "pages": list(snapshot.roles),
                        "roles": list(snapshot.roles),
                        "imageTokens": [image.source_token for image in snapshot.images],
                        "images": [
                            {"width": image.width, "height": image.height}
                            for image in snapshot.images
                        ],
                        "maxPixels": MAX_CAPTURE_PIXELS,
                        "maxDataUrlChars": MAX_CAPTURE_DATA_URL_CHARS,
                    },
                ),
                timeout=OBSERVATION_TIMEOUT_SECONDS,
            )
        except (PlaywrightError, TimeoutError) as exc:
            raise UnknownPageStateError(
                "Manga Park displayed image pixels could not be captured safely"
            ) from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("images"), list):
            raise UnknownPageStateError("Manga Park pixel capture result is malformed")
        if len(raw["images"]) != len(snapshot.images):
            raise UnknownPageStateError("Manga Park pixel capture lost a spread panel")
        results: list[CaptureResult] = []
        total_bytes = 0
        for encoded, expected in zip(raw["images"], snapshot.images, strict=True):
            if not isinstance(encoded, dict):
                raise UnknownPageStateError("Manga Park pixel capture part is malformed")
            data_url = encoded.get("dataUrl")
            if (
                not isinstance(data_url, str)
                or not data_url.startswith("data:image/png;base64,")
                or encoded.get("width") != expected.width
                or encoded.get("height") != expected.height
            ):
                raise UnknownPageStateError("Manga Park pixel capture dimensions changed")
            try:
                data = base64.b64decode(data_url.split(",", 1)[1], validate=True)
                result = capture_png_bytes(data)
            except (ValueError, binascii.Error) as exc:
                raise UnknownPageStateError("Manga Park pixel capture is not valid PNG") from exc
            if (result.width, result.height) != (expected.width, expected.height):
                raise UnknownPageStateError("Manga Park PNG dimensions disagree with the image")
            total_bytes += len(data)
            if total_bytes > MAX_CAPTURE_BYTES:
                raise UnknownPageStateError("Manga Park spread capture exceeds the byte limit")
            results.append(result)

        captures = tuple(results)
        if not self._webp_encode_timed_out:
            try:
                captures = await asyncio.wait_for(
                    asyncio.to_thread(_prefer_lossless_webp, captures),
                    timeout=WEBP_ENCODE_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                # A running encoder thread cannot be cancelled. Do not start another.
                self._webp_encode_timed_out = True

        after = await self._read_snapshot(page)
        if self._snapshot_key(after) != self._snapshot_key(snapshot):
            raise UnknownPageStateError("Manga Park Viewer changed while pixels were captured")
        current_tokens = {image.source_token for image in snapshot.images}
        if self._captured_image_tokens.intersection(current_tokens):
            raise UnknownPageStateError("Manga Park capture repeated a stale displayed image")
        if not results:
            raise UnknownPageStateError("Manga Park Viewer has no safe body image capture")
        self._captured_body_slots.extend(expected_body_slots)
        self._previous_image_tokens = frozenset(image.source_token for image in snapshot.images)
        self._captured_image_tokens.update(current_tokens)
        self._last_snapshot = snapshot
        return captures

    async def go_next(self, page: Page) -> None:
        self._require_source()
        self._raise_if_guard_failed()
        self._require_page_url(page)
        await self._require_pinned_viewer(page)
        snapshot = await self._read_snapshot(page)
        if self._last_state not in {PageState.CONTENT, PageState.AD}:
            raise UnknownPageStateError("Manga Park ArrowLeft requested outside a known viewer state")
        if self._last_snapshot is None or self._snapshot_key(snapshot) != self._snapshot_key(
            self._last_snapshot
        ):
            raise UnknownPageStateError("Manga Park Viewer changed before ArrowLeft")
        if snapshot.denominator != self._total_slots or snapshot.numerator != self._expected_numerator:
            raise UnknownPageStateError("Manga Park Viewer counter is not at the expected turn")
        if self._last_state is PageState.AD:
            if snapshot.roles != ("intro",) or self._captured_body_slots:
                raise UnknownPageStateError("Manga Park only permits skipping its slot-one intro")
        else:
            expected_slots = [
                snapshot.numerator + index
                for index, role in enumerate(snapshot.roles)
                if role == "body"
            ]
            if self._captured_body_slots[-len(expected_slots):] != expected_slots:
                raise UnknownPageStateError("Manga Park must save every displayed image before advance")
        next_numerator = snapshot.numerator + snapshot.page_count
        terminal = next_numerator > (snapshot.denominator or 0)
        if terminal:
            expected_slots = list(
                range(1 + (self._intro_slots or 0), (self._total_slots or 0) + 1)
            )
            if self._captured_body_slots != expected_slots:
                raise UnknownPageStateError("Manga Park cannot open END before all body images are saved")
        self._pending_advance = (
            snapshot.numerator,
            snapshot.denominator,
            snapshot.page_count,
            terminal,
        )
        try:
            await page.keyboard.press("ArrowLeft")
        except PlaywrightError as exc:
            self._pending_advance = None
            raise UnknownPageStateError("Manga Park ArrowLeft advance was rejected") from exc
        self._last_state = None

    async def wait_for_change(
        self, page: Page, previous_identity: ContentIdentity | None
    ) -> None:
        del previous_identity
        if self._pending_advance is None:
            raise UnknownPageStateError("Manga Park has no planned ArrowLeft transition")
        old_numerator, old_total, old_count, terminal = self._pending_advance
        expected_numerator = old_numerator + old_count
        deadline = time.monotonic() + VIEWER_TIMEOUT_MS / 1000
        while time.monotonic() < deadline:
            snapshot = await self._read_snapshot(page)
            if snapshot.denominator != old_total:
                raise UnknownPageStateError("Manga Park page total changed during ArrowLeft")
            if terminal:
                if snapshot.end_visible:
                    if (
                        snapshot.numerator != old_numerator
                        or self._captured_body_slots
                        != list(range(1 + (self._intro_slots or 0), old_total + 1))
                    ):
                        raise UnknownPageStateError("Manga Park END marker has incomplete page proof")
                    self._terminal_confirmed = True
                    self._terminal_last_numerator = old_numerator
                    self._pending_advance = None
                    self._last_snapshot = snapshot
                    return
                if snapshot.numerator != old_numerator:
                    raise UnknownPageStateError("Manga Park moved beyond its final body spread")
            else:
                if snapshot.end_visible:
                    raise UnknownPageStateError("Manga Park END marker appeared before body completion")
                if snapshot.numerator > expected_numerator:
                    raise UnknownPageStateError("Manga Park ArrowLeft skipped a logical slot")
                if snapshot.numerator == expected_numerator and snapshot.stable:
                    if not all(image.ready and image.visible and image.blob for image in snapshot.images):
                        await page.wait_for_timeout(VIEWER_POLL_MS)
                        continue
                    self._validate_intro_layout(snapshot)
                    if snapshot.images and self._previous_image_tokens.intersection(
                        image.source_token for image in snapshot.images
                    ):
                        # Manga Park advances the counter before replacing the
                        # previous ready spread. Keep polling inside this bounded
                        # transition deadline.
                        await page.wait_for_timeout(VIEWER_POLL_MS)
                        continue
                    if snapshot.images:
                        self._validate_body_face(snapshot)
                    expected_body_start = self._next_expected_body_slot()
                    current_body_slots = [
                        snapshot.numerator + index
                        for index, role in enumerate(snapshot.roles)
                        if role == "body"
                    ]
                    if current_body_slots and current_body_slots != list(
                        range(expected_body_start, expected_body_start + len(current_body_slots))
                    ):
                        raise UnknownPageStateError("Manga Park ArrowLeft body sequence has a gap")
                    self._expected_numerator = expected_numerator
                    self._pending_advance = None
                    self._last_snapshot = snapshot
                    return
            await page.wait_for_timeout(VIEWER_POLL_MS)
        raise UnknownPageStateError("Manga Park Viewer did not settle after ArrowLeft")

    async def _read_snapshot(
        self, page: Page, *, allow_startup_loading: bool = False
    ) -> _ViewerSnapshot | None:
        self._require_source()
        self._raise_if_guard_failed()
        self._require_page_url(page)
        await self._require_pinned_viewer(page)
        assert self._viewer is not None and self._work_url is not None
        try:
            raw = await asyncio.wait_for(
                self._viewer.evaluate(
                    _VIEWER_SNAPSHOT_SCRIPT,
                    {
                        "workUrl": self._work_url,
                        "viewerSelector": VIEWER_SELECTOR,
                        "titleSelector": VIEWER_TITLE_SELECTOR,
                        "minobiSelector": MINOBI_SELECTOR,
                        "numeratorSelector": COUNTER_NUMERATOR_SELECTOR,
                        "denominatorSelector": COUNTER_DENOMINATOR_SELECTOR,
                        "endSelector": END_SELECTOR,
                        "maxSlots": MAX_VIEWER_SLOTS,
                        "stabilityMs": STABILITY_INTERVAL_MS,
                    },
                ),
                timeout=OBSERVATION_TIMEOUT_SECONDS,
            )
        except (PlaywrightError, TimeoutError) as exc:
            raise UnknownPageStateError("Manga Park Viewer snapshot failed") from exc
        if (
            allow_startup_loading
            and isinstance(raw, dict)
            and raw.get("valid") is False
            and raw.get("reason") == "startup_loading"
        ):
            return None
        return self._parse_snapshot(raw)

    def _parse_snapshot(self, raw: object) -> _ViewerSnapshot:
        if not isinstance(raw, dict) or raw.get("valid") is not True:
            raise UnknownPageStateError("Manga Park Viewer identity or page structure is unknown")
        title = raw.get("title")
        numerator = raw.get("numerator")
        denominator = raw.get("denominator")
        raw_pages = raw.get("pages")
        source_tokens = raw.get("sourceTokens")
        stable = raw.get("stable")
        end_count = raw.get("endCount")
        end_visible = raw.get("endVisible")
        viewport_width = raw.get("viewportWidth")
        viewer_rect = raw.get("viewerRect")
        if (
            not isinstance(title, str)
            or not title.strip()
            or not _positive_int(numerator)
            or not _positive_int(denominator)
            or numerator > denominator
            or denominator > MAX_VIEWER_SLOTS
            or not isinstance(raw_pages, list)
            or not raw_pages
            or len(raw_pages) > 2
            or not isinstance(source_tokens, list)
            or not isinstance(stable, bool)
            or not isinstance(end_count, int)
            or isinstance(end_count, bool)
            or end_count not in {0, 1}
            or not isinstance(end_visible, bool)
            or not _positive_number(viewport_width)
            or not isinstance(viewer_rect, list)
            or len(viewer_rect) != 6
        ):
            raise UnknownPageStateError("Manga Park Viewer snapshot fields are malformed")
        viewer_width = _finite_number(viewer_rect[4])
        if viewer_width is None or viewer_width <= 0:
            raise UnknownPageStateError("Manga Park Viewer geometry is invalid")
        roles: list[str] = []
        images: list[_DisplayedImage] = []
        for page in raw_pages:
            if not isinstance(page, dict):
                raise UnknownPageStateError("Manga Park active page is malformed")
            role = page.get("role")
            page_visible = page.get("visible")
            rect = _rect(page.get("rect"))
            if role not in {"intro", "body"} or not isinstance(page_visible, bool) or rect is None:
                raise UnknownPageStateError("Manga Park active page has an unknown role")
            roles.append(role)
            if role == "intro":
                if not page_visible:
                    raise UnknownPageStateError("Manga Park intro page is not visible")
                if page.get("image") is not None:
                    raise UnknownPageStateError("Manga Park intro page unexpectedly has an image")
                continue
            image = page.get("image")
            if not isinstance(image, dict):
                raise UnknownPageStateError("Manga Park body page has no image")
            image_rect = _rect(image.get("rect"))
            width = image.get("naturalWidth")
            height = image.get("naturalHeight")
            complete = image.get("complete")
            visible = image.get("visible")
            blob = image.get("blob")
            token_index = len(images)
            token = source_tokens[token_index] if token_index < len(source_tokens) else None
            center_x = (image_rect[0] + image_rect[1]) / 2 if image_rect else -1
            if (
                isinstance(width, bool)
                or not isinstance(width, int)
                or width < 0
                or isinstance(height, bool)
                or not isinstance(height, int)
                or height < 0
                or (width > 0 and height > 0 and width * height > MAX_CAPTURE_PIXELS)
                or not isinstance(complete, bool)
                or not isinstance(visible, bool)
                or not isinstance(blob, bool)
                or not isinstance(token, str)
                or (complete and not token)
            ):
                raise UnknownPageStateError("Manga Park image dimensions or source token are invalid")
            images.append(
                _DisplayedImage(
                    width=width,
                    height=height,
                    source_token=token,
                    center_x=center_x,
                    rect_width=image_rect[4] if image_rect else 0,
                    ready=complete and width > 0 and height > 0,
                    visible=visible and page_visible,
                    blob=blob,
                )
            )
        if len(source_tokens) != len(images) or len({image.source_token for image in images}) != len(images):
            raise UnknownPageStateError("Manga Park active spread has duplicate or unowned images")
        if "intro" in roles and (roles.count("intro") != 1 or roles[0] != "intro" or numerator != 1):
            raise UnknownPageStateError("Manga Park intro is not the unique first logical slot")
        if end_count == 1 and not end_visible:
            raise UnknownPageStateError("Manga Park end marker visibility is ambiguous")
        if len(images) == 2 and all(image.ready for image in images) and not (
            images[0].center_x > images[1].center_x
        ):
            raise UnknownPageStateError("Manga Park spread DOM order is not observed right-to-left")
        if (
            len(images) == 1
            and images[0].ready
            and numerator == denominator
            and viewport_width > images[0].rect_width * 1.5
            and abs(
                images[0].center_x - (viewer_rect[0] + viewer_rect[1]) / 2
            )
            > max(12.0, viewer_width * 0.02)
        ):
            raise UnknownPageStateError("Manga Park odd final image is not centered")
        return _ViewerSnapshot(
            title=title.strip(),
            numerator=numerator,
            denominator=denominator,
            roles=tuple(roles),
            images=tuple(images),
            end_visible=end_visible,
            stable=stable,
            viewport_width=float(viewport_width),
            viewer_width=viewer_width,
        )

    def _validate_intro_layout(self, snapshot: _ViewerSnapshot) -> None:
        if self._intro_slots == 1 and any(
            role == "intro" for role in snapshot.roles if snapshot.numerator != 1
        ):
            raise UnknownPageStateError("Manga Park intro reappeared after slot one")
        if snapshot.numerator == 1:
            intro_count = snapshot.roles.count("intro")
            if self._intro_slots is None:
                if intro_count not in {0, 1} or (intro_count == 1 and snapshot.roles[0] != "intro"):
                    raise UnknownPageStateError("Manga Park first spread has an unfamiliar intro")
            elif intro_count != self._intro_slots:
                raise UnknownPageStateError("Manga Park first-slot intro layout changed")
        elif "intro" in snapshot.roles:
            raise UnknownPageStateError("Manga Park intro appeared outside slot one")

    def _validate_body_face(self, snapshot: _ViewerSnapshot) -> None:
        if not snapshot.images or any(role != "body" for role in snapshot.roles if role != "intro"):
            raise UnknownPageStateError("Manga Park active spread contains unknown HTML content")
        # Narrow single-page mode is observed; desktop single-page states are
        # allowed only when the final odd slot is centered by _parse_snapshot.
        if (
            snapshot.page_count == 1
            and snapshot.numerator < snapshot.denominator
            and snapshot.viewport_width > snapshot.images[0].rect_width * 1.5
            and snapshot.numerator != 1
        ):
            raise UnknownPageStateError("Manga Park desktop spread is unexpectedly partial")

    def _require_content_snapshot(self, snapshot: _ViewerSnapshot) -> None:
        if not snapshot.stable or snapshot.end_visible:
            raise UnknownPageStateError("Manga Park has no stable body spread to capture")
        if snapshot.title != self._episode_title or snapshot.denominator != self._total_slots:
            raise UnknownPageStateError("Manga Park chapter identity changed during capture")
        if snapshot.numerator != self._expected_numerator:
            raise UnknownPageStateError("Manga Park capture would skip or repeat a page slot")
        self._validate_intro_layout(snapshot)
        if not all(image.ready and image.visible and image.blob for image in snapshot.images):
            raise UnknownPageStateError("Manga Park displayed image is not decoded and visible")
        self._validate_body_face(snapshot)

    async def _require_pinned_viewer(self, page: Page) -> None:
        if self._viewer is None:
            raise UnknownPageStateError("Manga Park Viewer identity has not been pinned")
        self._require_page_url(page)
        try:
            valid = await self._viewer.evaluate(
                "(root, selector) => root.isConnected && document.querySelectorAll(selector).length === 1 && "
                "document.querySelector(selector) === root",
                VIEWER_SELECTOR,
            )
        except PlaywrightError as exc:
            raise UnknownPageStateError("Manga Park Viewer node was replaced") from exc
        if valid is not True:
            raise UnknownPageStateError("Manga Park Viewer node was replaced or duplicated")

    def _require_page_url(self, page: Page) -> None:
        if self._work_url is None or page.url != self._work_url:
            raise UnknownPageStateError("Manga Park navigated away from the pinned Work URL")

    def _raise_if_guard_failed(self) -> None:
        if self._guard is not None:
            try:
                self._guard.raise_if_failed()
            except DiscoveryIncompleteError as exc:
                raise UnknownPageStateError(
                    "Manga Park blocked an unexpected request or navigation"
                ) from exc

    def _require_source(self) -> None:
        if (
            self._source_url is None
            or self._work_id is None
            or self._episode_id is None
            or self._work_url is None
        ):
            raise UnknownPageStateError("Manga Park exact Work/chapter Source was not configured")

    def _next_expected_body_slot(self) -> int:
        if self._intro_slots is None:
            raise UnknownPageStateError("Manga Park first-slot role has not been established")
        return 1 + self._intro_slots + len(self._captured_body_slots)

    def _next_expected_body_slots(self, count: int) -> list[int]:
        start = self._next_expected_body_slot()
        return list(range(start, start + count))

    @staticmethod
    def _snapshot_key(snapshot: _ViewerSnapshot) -> tuple[object, ...]:
        return (
            snapshot.title,
            snapshot.numerator,
            snapshot.denominator,
            snapshot.roles,
            tuple(
                (image.width, image.height, image.source_token, image.center_x, image.rect_width)
                for image in snapshot.images
            ),
            snapshot.end_visible,
            snapshot.viewport_width,
            snapshot.viewer_width,
        )


def _prefer_lossless_webp(pngs: tuple[CaptureResult, ...]) -> tuple[CaptureResult, ...]:
    """Encode the displayed image's natural-size pixels without changing any RGBA sample."""
    webps = []
    total_bytes = 0
    for page in pngs:
        try:
            with Image.open(BytesIO(page.data)) as source:
                if source.format != "PNG" or source.size != (page.width, page.height):
                    raise ValueError("Unexpected capture format or dimensions")
                pixels = source.convert("RGBA")
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise UnknownPageStateError("Manga Park capture did not contain valid PNG pixels") from exc

        with pixels:
            try:
                encoded = BytesIO()
                pixels.save(encoded, format="WEBP", lossless=True, method=4, exact=True)
                data = encoded.getvalue()
                total_bytes += len(data)
                if total_bytes > MAX_CAPTURE_BYTES or (
                    data[:4] != b"RIFF" or data[8:16] != b"WEBPVP8L"
                ):
                    return pngs
                with Image.open(BytesIO(data)) as decoded:
                    if (
                        decoded.format != "WEBP"
                        or decoded.size != pixels.size
                        or decoded.convert("RGBA").tobytes() != pixels.tobytes()
                    ):
                        return pngs
            except (OSError, ValueError, KeyError):
                return pngs
        webps.append(CaptureResult(data, page.width, page.height, "image/webp", ".webp"))
    return tuple(webps)


def _listing_selector() -> str:
    return LISTING_SELECTOR


def _listing_rows_selector() -> str:
    return f"{_listing_selector()} > li"


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _positive_number(value: object) -> bool:
    result = _finite_number(value)
    return result is not None and result > 0


def _rect(value: object) -> tuple[float, float, float, float, float, float] | None:
    if not isinstance(value, list) or len(value) != 6:
        return None
    fields = tuple(_finite_number(item) for item in value)
    if any(item is None for item in fields):
        return None
    return fields  # type: ignore[return-value]


__all__ = ["MangaParkAdapter"]
