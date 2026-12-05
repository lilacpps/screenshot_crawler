"""Buffered public listing Discovery for Manga Park Works."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page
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
    DiscoveredItem,
    DiscoveredRecord,
    DiscoveredSource,
    DiscoveryMode,
    IncrementalStopDecision,
)
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.registration.models import UrlResolution, resolved_url
from screenshot_crawler.watchlist.models import DiscoveryScope, WatchlistTarget

ALLOWED_HOST = "manga-park.com"
WORK_PATH = re.compile(r"^/title/(?P<work_id>[1-9][0-9]{0,15})/?$")
EPISODE_PATH = re.compile(r"^/chapter/(?P<episode_id>[1-9][0-9]{0,15})/?$")
SOURCE_FRAGMENT = re.compile(r"^chapter-(?P<episode_id>[1-9][0-9]{0,15})$")
DATE_PATTERN = re.compile(r"^(?P<year>[0-9]{4})/(?P<month>[0-9]{1,2})/(?P<day>[0-9]{1,2})$")

BASE_URL = f"https://{ALLOWED_HOST}"
WORK_URL = f"{BASE_URL}/title/{{work_id}}"
FREE_BADGE_SRC = "/assets/img/mangadetail_badge_free.svg"

LISTING_SELECTOR = (
    "body#title_page > .main-container > .row.title > .chapter > ul"
)
WORK_TITLE_SELECTOR = (
    "body#title_page > .main-container > .row.title.header-sp > .titleMain "
    "> .titleInfo > div > h1.txtColorSubject"
)
FOOTER_SELECTOR = "body#title_page > .main-container > footer#footer"
NAVIGATION_TIMEOUT_MS = 20_000
DOM_TIMEOUT_MS = 12_000
OBSERVATION_TIMEOUT_SECONDS = 12
STABILITY_INTERVAL_MS = 200
MAX_LISTING_ROWS = 10_000


@dataclass(frozen=True, slots=True)
class MangaParkListingRow:
    episode_id: str
    title: str
    access_mode: str
    global_position: int


@dataclass(frozen=True, slots=True)
class _RowSnapshot:
    episode_id: str
    episode_url: str
    native_position: str
    title: str
    date_state: str
    date_value: str | None
    badge_state: str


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


def parse_mangapark_work_url(url: str) -> str | None:
    match = _strict_match(url, WORK_PATH)
    return match.group("work_id") if match else None


def parse_mangapark_episode_url(url: str) -> str | None:
    match = _strict_match(url, EPISODE_PATH)
    return match.group("episode_id") if match else None


def canonical_mangapark_work_url(url: str) -> str:
    work_id = parse_mangapark_work_url(url)
    if work_id is None:
        raise ValueError("Not a supported Manga Park Work URL")
    return WORK_URL.format(work_id=work_id)


def mangapark_source_url(work_id: str, episode_id: str) -> str:
    """Build a stable Work-page locator for a chapter's in-page viewer entry."""

    if WORK_PATH.fullmatch(f"/title/{work_id}") is None:
        raise ValueError("Invalid Manga Park Work ID")
    if EPISODE_PATH.fullmatch(f"/chapter/{episode_id}") is None:
        raise ValueError("Invalid Manga Park chapter ID")
    return f"{WORK_URL.format(work_id=work_id)}#chapter-{episode_id}"


def parse_mangapark_source_url(url: str) -> tuple[str, str] | None:
    """Parse the Work route and chapter fragment used by Manga Park Sources."""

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
        or "?" in url
    ):
        return None
    work_match = WORK_PATH.fullmatch(parsed.path)
    fragment_match = SOURCE_FRAGMENT.fullmatch(parsed.fragment)
    if work_match is None or fragment_match is None:
        return None
    return work_match.group("work_id"), fragment_match.group("episode_id")


def _date_state(value: object) -> tuple[str, str | None]:
    if not isinstance(value, str):
        return "unknown", None
    text = value.strip()
    if not text:
        return "unknown", None
    match = DATE_PATTERN.fullmatch(text)
    if match is None:
        return "unknown", None
    try:
        parsed = datetime(
            int(match["year"]), int(match["month"]), int(match["day"])
        )
    except ValueError:
        return "unknown", None
    return "present", parsed.date().isoformat()


def classify_mangapark_access(
    *, badge_state: str, date_state: str
) -> str:
    """Apply the observed Manga Park Free-first, row-date access rule."""

    if badge_state == "free":
        return "free"
    if badge_state != "absent":
        return "unknown"
    if date_state == "present":
        return "quota"
    if date_state == "absent":
        return "paid"
    return "unknown"


def _parse_row_snapshots(
    raw_rows: object, *, work_id: str
) -> tuple[MangaParkListingRow, ...]:
    if WORK_PATH.fullmatch(f"/title/{work_id}") is None:
        raise DiscoveryIncompleteError("Manga Park Work ID is invalid")
    if not isinstance(raw_rows, list) or not raw_rows or len(raw_rows) > MAX_LISTING_ROWS:
        raise DiscoveryIncompleteError("Manga Park chapter listing is empty or excessive")

    rows: list[MangaParkListingRow] = []
    seen_ids: set[str] = set()
    for index, raw in enumerate(raw_rows, start=1):
        if not isinstance(raw, dict):
            raise DiscoveryIncompleteError("Manga Park chapter row is malformed")
        episode_id = raw.get("episode_id")
        episode_url = raw.get("episode_url")
        native_position = raw.get("native_position")
        title = raw.get("title")
        date_state = raw.get("date_state")
        date_value = raw.get("date_value")
        badge_state = raw.get("badge_state")
        if (
            not isinstance(episode_id, str)
            or EPISODE_PATH.fullmatch(f"/chapter/{episode_id}") is None
            or episode_id in seen_ids
            or episode_url != f"/chapter/{episode_id}"
            or native_position != str(index)
            or not isinstance(title, str)
            or not title.strip()
            or not isinstance(date_state, str)
            or date_state not in {"present", "absent", "unknown"}
            or not isinstance(badge_state, str)
            or badge_state not in {"free", "absent", "unknown"}
        ):
            raise DiscoveryIncompleteError(
                "Manga Park chapter identity, title, or native order is incomplete"
            )
        if date_state == "present":
            parsed_state, _normalized_date = _date_state(date_value)
            if parsed_state != "present":
                date_state = "unknown"
        elif date_value is not None:
            date_state = "unknown"
        seen_ids.add(episode_id)
        rows.append(
            MangaParkListingRow(
                episode_id=episode_id,
                title=title.strip(),
                access_mode=classify_mangapark_access(
                    badge_state=badge_state, date_state=date_state
                ),
                global_position=index,
            )
        )
    return tuple(rows)


def _records_from_rows(
    *, rows_oldest_first: tuple[MangaParkListingRow, ...], work_id: str, work_title: str
) -> list[DiscoveredRecord]:
    if not rows_oldest_first or not work_title.strip():
        raise DiscoveryIncompleteError("Manga Park Work title or listing is empty")
    newest_first = [
        DiscoveredRecord(
            item=DiscoveredItem(
                canonical_title=work_title,
                kind="episode",
                order_key=f"{row.global_position:06d}",
                order_label=row.title,
            ),
            source=DiscoveredSource(
                external_id=f"{work_id}:{row.episode_id}",
                url=mangapark_source_url(work_id, row.episode_id),
                access_mode=row.access_mode,
                available=True,
                access_checked_at=datetime.now(UTC),
                global_display_position=row.global_position,
            ),
        )
        for row in rows_oldest_first
    ]
    return list(reversed(newest_first))


def _apply_discovery_scope(
    records: list[DiscoveredRecord],
    *,
    scope: DiscoveryScope | None,
    work_id: str,
) -> list[DiscoveredRecord]:
    if scope is None:
        return records
    if scope.excluded_external_ids:
        raise DiscoveryIncompleteError(
            "Manga Park exclusions require a prepared complete-list replay"
        )
    if scope.from_url is None and scope.through_url is None:
        raise DiscoveryIncompleteError("Manga Park bounded scope has no chapter boundary")
    indices = {record.source.url: index for index, record in enumerate(records)}
    boundaries: dict[str, int] = {}
    for name, value in (("from", scope.from_url), ("through", scope.through_url)):
        if value is None:
            continue
        parsed = parse_mangapark_source_url(value)
        index = indices.get(value) if parsed and parsed[0] == work_id else None
        if index is None or records[index].source.external_id != f"{work_id}:{parsed[1]}":
            raise DiscoveryIncompleteError(
                f"Manga Park bounded {name} locator is invalid or outside the Work"
            )
        boundaries[name] = index
    start = boundaries.get("from", 0)
    end = boundaries.get("through", len(records) - 1)
    if start < 0 or end < start:
        raise DiscoveryIncompleteError("Manga Park bounded chapter boundaries are reversed")
    return records[start : end + 1]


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


class _MangaParkRequestGuard:
    """Allow only the exact planned Manga Park Work document navigation."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.expected_navigation_url: str | None = None
        self.navigation_violation = False
        self.main_frame_navigation_urls: list[str] = []
        self.navigation_consumed = False

    def allow_navigation(self, expected_url: str) -> None:
        self.expected_navigation_url = expected_url

    async def __call__(self, route) -> None:
        request = route.request
        try:
            main_frame = (
                request.is_navigation_request() and request.frame == self.page.main_frame
            )
        except PlaywrightError:
            await route.abort()
            self.navigation_violation = True
            return
        try:
            request_host = (urlsplit(request.url).hostname or "").lower()
        except ValueError:
            await route.abort()
            self.navigation_violation = True
            return
        if request_host == ALLOWED_HOST and request.method.upper() != "GET":
            self.navigation_violation = True
            await route.abort()
            return
        if main_frame:
            if (
                self.navigation_consumed
                or request.method.upper() != "GET"
                or request.url != self.expected_navigation_url
            ):
                self.navigation_violation = True
                await route.abort()
                return
            self.navigation_consumed = True
            self.main_frame_navigation_urls.append(request.url)
            response = None
            try:
                response = await _fetch_main_document_response_without_redirect(route)
                if response is None:
                    return
                if 300 <= response.status < 400 and response.status != 304:
                    self.navigation_violation = True
                    await route.abort()
                else:
                    await route.fulfill(response=response)
            except Exception:  # noqa: BLE001 - transport error may include a private URL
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
                "Manga Park blocked an unapproved or redirected Work navigation"
            )

    def raise_if_failed(self) -> None:
        if self.navigation_violation:
            raise DiscoveryIncompleteError(
                "Manga Park blocked an unapproved or redirected Work navigation"
            )


async def _fetch_main_document_response_without_redirect(route):
    return await route.fetch(
        max_redirects=0,
        max_retries=0,
        timeout=NAVIGATION_TIMEOUT_MS,
    )


async def _navigate_document(
    page: Page, request_guard: _MangaParkRequestGuard, expected_url: str
) -> None:
    previous_count = len(request_guard.main_frame_navigation_urls)
    request_guard.allow_navigation(expected_url)
    response = await page.goto(
        expected_url,
        wait_until="domcontentloaded",
        timeout=NAVIGATION_TIMEOUT_MS,
    )
    request_guard.require_navigation(expected_url, previous_count)
    if response is None or response.status != 200 or page.url != expected_url:
        raise DiscoveryIncompleteError(
            "Manga Park exact Work navigation did not return HTTP 200"
            if response is None
            else f"Manga Park Work listing returned HTTP {response.status}"
        )


async def _guard_checkpoint(guard: AccessGuard, page: Page) -> None:
    try:
        await asyncio.wait_for(guard.check_page(page), timeout=OBSERVATION_TIMEOUT_SECONDS)
    except AccessStopError as exc:
        raise DiscoveryIncompleteError(
            f"Manga Park Discovery stopped by the access guard: {exc.reason}"
        ) from exc
    except TimeoutError as exc:
        raise DiscoveryIncompleteError("Manga Park access check timed out") from exc


async def _wait_for_listing(page: Page) -> None:
    try:
        await page.locator(LISTING_SELECTOR).wait_for(
            state="visible", timeout=DOM_TIMEOUT_MS
        )
        await page.locator(FOOTER_SELECTOR).wait_for(state="attached", timeout=DOM_TIMEOUT_MS)
        await page.wait_for_function(
            """() => [...document.querySelectorAll(
              'body#title_page > .main-container > .row.title > .chapter > ul > li .free-badge img'
            )].every(image => image.complete)""",
            timeout=DOM_TIMEOUT_MS,
        )
    except (PlaywrightError, PlaywrightTimeoutError) as exc:
        raise DiscoveryIncompleteError("Manga Park full chapter listing did not settle") from exc


async def _snapshot_listing(page: Page) -> tuple[str, list[dict[str, object]]]:
    try:
        raw = await asyncio.wait_for(
            page.evaluate(
                """({listingSelector, titleSelector, freeBadgeSrc, maxRows}) => {
              const listings = [...document.querySelectorAll(listingSelector)];
              const titleNodes = [...document.querySelectorAll(titleSelector)];
              const footers = [...document.querySelectorAll(
                'body#title_page > .main-container > footer#footer'
              )];
              if (document.querySelectorAll('body#title_page').length !== 1 ||
                  listings.length !== 1 || titleNodes.length !== 1 || footers.length !== 1) {
                return null;
              }
              const ageGate = [...document.querySelectorAll('h1')].some(node =>
                node.textContent?.trim() === 'あなたは18歳以上ですか？' &&
                node.getClientRects().length > 0 && getComputedStyle(node).display !== 'none' &&
                getComputedStyle(node).visibility !== 'hidden');
              const blockingPopup = [...document.querySelectorAll(
                '.popup-container .popupLoginRequired, .popup-container .popupVerification'
              )].some(node => node.getClientRects().length > 0 &&
                getComputedStyle(node).display !== 'none' &&
                getComputedStyle(node).visibility !== 'hidden');
              if (ageGate || blockingPopup) return null;
              const rendered = node => {
                for (let current = node; current; current = current.parentElement) {
                  const style = getComputedStyle(current);
                  if (style.display === 'none' || style.visibility === 'hidden' ||
                      Number(style.opacity) === 0) return false;
                }
                const rect = node.getBoundingClientRect();
                return rect.width > 0 && rect.height > 0;
              };
              const list = listings[0];
              const chapter = list.parentElement;
              if (!chapter || chapter.className !== 'chapter' || chapter.children.length !== 1 ||
                  chapter.children[0] !== list || list.parentElement !== chapter) {
                return null;
              }
              const workTitle = titleNodes[0].textContent?.trim() || '';
              if (!rendered(titleNodes[0])) return null;
              const rows = [...list.children];
              if (!workTitle || !rows.length || rows.length > maxRows) return null;
              if (chapter.querySelectorAll('a, button, [data-load-more], [aria-expanded="false"]').length) {
                return null;
              }
              const snapshot = [];
              for (const row of rows) {
                if (row.tagName !== 'LI' || row.children.length !== 1) return null;
                if (!rendered(row)) return null;
                const card = row.children[0];
                if (!(card.classList.contains('chapter-container') && card.classList.contains('pointer')) ||
                    card.parentElement !== row || card.children.length !== 3) return null;
                const buckets = [...card.children];
                const badgeRoots = buckets.filter(node => node.classList.contains('free-badge'));
                const thumbnailRoots = buckets.filter(node => node.classList.contains('thumbnail'));
                const infoRoots = buckets.filter(node => node.classList.contains('info'));
                if (badgeRoots.length !== 1 || thumbnailRoots.length !== 1 || infoRoots.length !== 1 ||
                    buckets[0] !== badgeRoots[0] || buckets[1] !== thumbnailRoots[0] ||
                    buckets[2] !== infoRoots[0]) return null;
                const info = infoRoots[0];
                const bodies = [...info.children].filter(node => node.classList.contains('info-body'));
                const footers = [...info.children].filter(node => node.classList.contains('info-footer'));
                if (info.children.length !== 2 || bodies.length !== 1 || footers.length !== 1 ||
                    info.children[0] !== bodies[0] || info.children[1] !== footers[0]) return null;
                const titleNodes = [...bodies[0].children].filter(node =>
                  node.tagName === 'P' && node.classList.contains('chapterTitle'));
                if (bodies[0].children.length !== 1 || titleNodes.length !== 1) return null;
                const episodeId = row.dataset.chapterId || '';
                const episodeUrl = row.dataset.url || '';
                const nativePosition = row.dataset.chapterName || '';
                const title = titleNodes[0].textContent?.trim() || '';
                const dateRoots = [...footers[0].children].filter(node => node.classList.contains('date'));
                const footerChildren = [...footers[0].children];
                const flexChildren = footerChildren.filter(node => node.classList.contains('flex'));
                if (flexChildren.length !== 2 ||
                    footerChildren[0] !== flexChildren[0] || footerChildren[1] !== flexChildren[1] ||
                    !((footerChildren.length === 2 && dateRoots.length === 0) ||
                      (footerChildren.length === 3 && dateRoots.length === 1 &&
                       footerChildren[2] === dateRoots[0]))) return null;
                const dateSpanRoots = dateRoots.length === 1
                  ? [...dateRoots[0].children].filter(node => node.tagName === 'SPAN') : [];
                let dateState = 'unknown';
                let dateValue = null;
                if (dateRoots.length === 0) {
                  dateState = 'absent';
                } else if (dateRoots.length === 1 && dateRoots[0].children.length === 1 &&
                           dateSpanRoots.length === 1 && rendered(dateRoots[0]) &&
                           rendered(dateSpanRoots[0])) {
                  const value = dateSpanRoots[0].textContent?.trim() || '';
                  if (value) {
                    dateState = 'present';
                    dateValue = value;
                  }
                }
                const badge = badgeRoots[0];
                const badgeImages = [...badge.querySelectorAll('img')];
                let badgeState = 'unknown';
                if (badge.children.length === 0 && !badge.textContent?.trim()) {
                  badgeState = 'absent';
                } else if (rendered(badge) && badge.children.length === 1 && badgeImages.length === 1 &&
                           badge.children[0] === badgeImages[0] && !badge.textContent?.trim()) {
                  const image = badgeImages[0];
                  const rect = image.getBoundingClientRect();
                  const style = getComputedStyle(image);
                  let currentSource = null;
                  try { currentSource = new URL(image.currentSrc, location.href); } catch {}
                  if (image.getAttribute('src') === freeBadgeSrc &&
                      currentSource?.origin === location.origin &&
                      currentSource.pathname === freeBadgeSrc && !currentSource.search &&
                      !currentSource.hash && image.complete && image.naturalWidth > 0 &&
                      rect.width > 0 && rect.height > 0 && rendered(badge) && rendered(image) &&
                      style.display !== 'none' && style.visibility !== 'hidden') {
                    badgeState = 'free';
                  }
                }
                snapshot.push({episode_id: episodeId, episode_url: episodeUrl,
                  native_position: nativePosition, title, date_state: dateState,
                  date_value: dateValue, badge_state: badgeState});
              }
              return {workTitle, rows: snapshot};
                }""",
                {
                    "listingSelector": LISTING_SELECTOR,
                    "titleSelector": WORK_TITLE_SELECTOR,
                    "freeBadgeSrc": FREE_BADGE_SRC,
                    "maxRows": MAX_LISTING_ROWS,
                },
            ),
            timeout=OBSERVATION_TIMEOUT_SECONDS,
        )
    except TimeoutError as exc:
        raise DiscoveryIncompleteError("Manga Park listing snapshot timed out") from exc
    except PlaywrightError as exc:
        raise DiscoveryIncompleteError("Manga Park listing snapshot could not be read") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("rows"), list):
        raise DiscoveryIncompleteError("Manga Park Work listing structure is incomplete")
    work_title = raw.get("workTitle")
    if not isinstance(work_title, str) or not work_title.strip():
        raise DiscoveryIncompleteError("Manga Park Work title is unavailable")
    return work_title.strip(), raw["rows"]


async def read_mangapark_listing(
    page: Page, *, work_id: str
) -> tuple[str, tuple[MangaParkListingRow, ...]]:
    """Read and validate the Work's complete currently-rendered public listing.

    The Page must already be on the exact Work route. The helper is public for
    site-local fresh-access checks that can inspect a listing without opening
    any chapter.
    """

    if WORK_PATH.fullmatch(f"/title/{work_id}") is None:
        raise DiscoveryIncompleteError("Manga Park Work ID is invalid")
    expected_url = WORK_URL.format(work_id=work_id)
    parsed_current = urlsplit(page.url)
    parsed_expected = urlsplit(expected_url)
    fragment = parsed_current.fragment
    source_fragment = SOURCE_FRAGMENT.fullmatch(fragment)
    page_matches = (
        parsed_current.scheme == parsed_expected.scheme
        and parsed_current.netloc == parsed_expected.netloc
        and parsed_current.path == parsed_expected.path
        and not parsed_current.query
        and (not fragment or source_fragment is not None)
    )
    if not page_matches:
        raise DiscoveryIncompleteError("Manga Park listing page is not the expected Work")
    initial_url = page.url
    try:
        await _wait_for_listing(page)
        first = await _snapshot_listing(page)
        await page.wait_for_timeout(STABILITY_INTERVAL_MS)
        second = await _snapshot_listing(page)
    except (PlaywrightError, PlaywrightTimeoutError, TimeoutError) as exc:
        raise DiscoveryIncompleteError("Manga Park full listing did not complete") from exc
    if second != first:
        raise DiscoveryIncompleteError("Manga Park Work listing changed while reading")
    if page.url != initial_url:
        raise DiscoveryIncompleteError("Manga Park navigated while reading the Work listing")
    work_title, raw_rows = first
    rows = _parse_row_snapshots(raw_rows, work_id=work_id)
    return work_title, rows


class MangaParkDiscoveryAdapter(DiscoveryAdapter):
    """Validate the complete ordered public chapter list before yielding records."""

    registration_hosts = (ALLOWED_HOST,)
    supports_bounded_discovery = True
    supports_exclusion_only_scope = True
    supports_exclusion_replay = True
    allow_inferred_display_positions = False

    def __init__(self) -> None:
        self._prepared_listing_replay: PreparedListingReplay | None = None

    def resolve_registration_url(self, url: str) -> UrlResolution:
        work_id = parse_mangapark_work_url(url)
        if work_id is not None:
            canonical = WORK_URL.format(work_id=work_id)
            return resolved_url(url, canonical, f"mangapark-title:{work_id}")
        if parse_mangapark_episode_url(url) is not None:
            return UrlResolution(
                input_url=url,
                blockers=(
                    "Manga Park chapter URLs require an independently confirmed Work target",
                ),
            )
        return UrlResolution(
            input_url=url,
            blockers=("Use a canonical Manga Park Work URL such as /title/31705",),
        )

    async def preview_complete_listing(
        self, page: Page, target: WatchlistTarget
    ) -> ListingPreview:
        self._prepared_listing_replay = None
        preview, _records = await self._read_preview_records(page, target)
        return preview

    async def prepare_exclusion_preview(
        self, page: Page, target: WatchlistTarget
    ) -> ListingPreview:
        self._prepared_listing_replay = None
        preview, records = await self._read_preview_records(page, target)
        self._prepared_listing_replay = PreparedListingReplay.create(
            page, target, preview, records
        )
        return preview

    async def _read_preview_records(
        self, page: Page, target: WatchlistTarget
    ) -> tuple[ListingPreview, list[DiscoveredRecord]]:
        all_records = await self._read_all_records(page, target)
        work_id = parse_mangapark_work_url(target.url)
        if work_id is None:
            raise DiscoveryIncompleteError("Manga Park preview requires a canonical Work target")
        identity = f"mangapark-title:{work_id}"
        return record_listing_preview(target, identity, all_records), all_records

    async def _read_all_records(
        self, page: Page, target: WatchlistTarget
    ) -> list[DiscoveredRecord]:
        work_id = parse_mangapark_work_url(target.url)
        work_url = WORK_URL.format(work_id=work_id) if work_id else None
        if target.site != "mangapark" or work_url is None or target.url != work_url:
            raise DiscoveryIncompleteError(
                "Manga Park Discovery requires the canonical Work listing URL"
            )
        guard = AccessGuard.from_profile(
            site="mangapark",
            profile=_access_profile(),
            stop_on_http_403=True,
            stop_on_http_429=True,
            stop_on_challenge=True,
            stop_on_captcha=True,
        )
        request_guard = _MangaParkRequestGuard(page)
        await page.route("**/*", request_guard)
        guard.start(page)
        try:
            await _navigate_document(page, request_guard, work_url)
            await _guard_checkpoint(guard, page)
            if page.url != work_url:
                raise DiscoveryIncompleteError("Manga Park navigated away from the Work listing")
            await _wait_for_listing(page)
            work_title, rows = await read_mangapark_listing(page, work_id=work_id)
            await _guard_checkpoint(guard, page)
            request_guard.raise_if_failed()
            return _records_from_rows(
                rows_oldest_first=rows,
                work_id=work_id,
                work_title=work_title,
            )
        except AccessStopError as exc:
            raise DiscoveryIncompleteError(
                f"Manga Park Discovery stopped by the access guard: {exc.reason}"
            ) from exc
        except DiscoveryIncompleteError:
            await _guard_checkpoint(guard, page)
            raise
        except (PlaywrightError, PlaywrightTimeoutError, TimeoutError) as exc:
            await _guard_checkpoint(guard, page)
            raise DiscoveryIncompleteError("Manga Park full listing did not complete") from exc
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
            for record in replay:
                yield record
            return
        all_records = await self._read_all_records(page, target)
        work_id = parse_mangapark_work_url(target.url)
        if work_id is None:
            raise DiscoveryIncompleteError("Manga Park Work identity disappeared")
        records = _apply_discovery_scope(
            all_records,
            scope=target.discovery_scope,
            work_id=work_id,
        )
        if mode == "full":
            self.capture_complete_listing_inventory(
                target=target,
                all_records=all_records,
                selected_records=records,
                listing_identity=f"mangapark-title:{work_id}",
            )
        for record in records:
            yield record

    def incremental_stop_decision(
        self,
        record: DiscoveredRecord,
        previous,
        target: WatchlistTarget,
    ) -> IncrementalStopDecision:
        del record, previous, target
        return IncrementalStopDecision.CONTINUE


__all__ = [
    "MangaParkDiscoveryAdapter",
    "MangaParkListingRow",
    "_apply_discovery_scope",
    "_parse_row_snapshots",
    "_records_from_rows",
    "canonical_mangapark_work_url",
    "classify_mangapark_access",
    "mangapark_source_url",
    "parse_mangapark_episode_url",
    "parse_mangapark_source_url",
    "parse_mangapark_work_url",
    "read_mangapark_listing",
]
