"""BookWalker series-scoped Discovery adapter."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from time import monotonic
from urllib.parse import urljoin, urlparse

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Locator, Page
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from screenshot_crawler.discovery.base import DiscoveryAdapter
from screenshot_crawler.discovery.listing import ListingPreview, ListingRow, listing_digest
from screenshot_crawler.discovery.models import (
    DiscoveredItem,
    DiscoveredRecord,
    DiscoveredSource,
    DiscoveryMode,
    DiscoverySourceSnapshot,
    IncrementalStopDecision,
)
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.registration.models import UrlResolution, resolved_url
from screenshot_crawler.site_adapters.bookwalker.adapter import (
    clean_bookwalker_title,
    split_bookwalker_title,
)
from screenshot_crawler.site_adapters.bookwalker.reader_controls import (
    ReaderControlKind,
    classify_reader_control,
    is_bookwalker_free_control,
)
from screenshot_crawler.watchlist.models import DiscoveryScope, WatchlistTarget

# BookWalker has used legacy lists and the current server-rendered main section.
# Keep the compatibility selector narrow so that a
# recommendation list elsewhere on the page cannot become Discovery scope.
SERIES_LIST_SELECTOR = (
    '#js-series-list, ul.m-tile-list, '
    'section.t-c-list-main:has(> #js-list-main-content)'
)
PRODUCT_CARD_SELECTOR = 'article, li.m-tile'
WAIT_TIMEOUT_MS = 10_000
POLL_INTERVAL_MS = 100
PRODUCT_CONTROL_WAIT_TIMEOUT_MS = 5_000
PRODUCT_CONTROL_SETTLE_TIMEOUT_MS = 500
MAX_LIST_PAGES = 200
MAX_PRODUCTS = 5_000

_SERIES_PATH = re.compile(r"^/series/(?P<series_id>\d+)/list/?$", re.IGNORECASE)
_PRODUCT_PATH = re.compile(
    r"^/de(?P<external_id>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/?$",
    re.IGNORECASE,
)
_PAGINATION_LABELS = frozenset({"次へ", "もっと見る", "さらに表示"})
_PAGINATION_SELECTOR = (
    'a[rel="next"], button[rel="next"], '
    '[aria-label="次へ"], [aria-label="もっと見る"], '
    '[data-testid="pagination-next"]'
)
_SERIES_HEADING_TITLE = re.compile(
    r"^[『「](?P<title>.*?)[』」](?:の電子書籍一覧)?$"
)
_PARENTHESIZED_TITLE_SUFFIX = re.compile(r"[（(](?P<value>[^（）()]+)[）)]$")
_BOOKWALKER_PRESENTATION_SUFFIXES = frozenset({"電撃文庫", "ライトノベル"})
_SPECIAL_MARKER_SELECTOR = (
    "[data-category], [data-product-type], [data-badge], .badge"
)


@dataclass(frozen=True, slots=True)
class BookWalkerSeriesParts:
    series_id: str


@dataclass(frozen=True, slots=True)
class BookWalkerListedProduct:
    external_id: str
    url: str
    title: str | None = None
    special: bool = False


@dataclass(frozen=True, slots=True)
class _PreparedSeriesListing:
    page_id: int
    target: WatchlistTarget
    expires_at: float
    products: tuple[BookWalkerListedProduct, ...]
    title: str
    listing_identity: str
    digest: str


BookWalkerProductParts = BookWalkerListedProduct


class BookWalkerAccountState(StrEnum):
    """Account state observed from explicit BookWalker account UI."""

    READY = "ready"
    LOGGED_OUT = "logged_out"
    AMBIGUOUS = "ambiguous"


def classify_bookwalker_account_state(
    metadata: Mapping[str, object],
) -> BookWalkerAccountState:
    """Classify only explicit account/header evidence.

    A member-domain link or arbitrary body text is intentionally ignored. The
    browser-side probe supplies booleans limited to account/header UI and
    authentication forms/challenges.
    """

    if any(
        metadata.get(field) is True
        for field in ("login_cta", "login_form", "password_input")
    ):
        return BookWalkerAccountState.LOGGED_OUT
    if metadata.get("auth_challenge") is True:
        return BookWalkerAccountState.AMBIGUOUS
    return BookWalkerAccountState.READY


def is_bookwalker_special_title(title: str | None) -> bool:
    """Return whether a title starts with an explicit special-product prefix."""

    normalized = (title or "").strip()
    return bool(re.match(r"^(?:【(?:購入)?特典】|〖(?:購入)?特典〗)", normalized))


def bookwalker_temporary_free_counterpart_title(title: str | None) -> str | None:
    """Remove only the live-observed explicit temporary-free edition marker."""
    marker = '【期間限定無料】'
    if not title or title.count(marker) != 1:
        return None
    return ' '.join(title.replace(marker, '').split()) or None


def _bookwalker_host(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme.lower() == "https" and parsed.hostname in {
        "bookwalker.jp",
        "www.bookwalker.jp",
    }


def parse_bookwalker_series_url(url: str) -> BookWalkerSeriesParts | None:
    """Parse only the explicitly supported BookWalker series-list URL."""

    if not _bookwalker_host(url):
        return None
    match = _SERIES_PATH.fullmatch(urlparse(url).path)
    if match is None:
        return None
    return BookWalkerSeriesParts(series_id=match.group("series_id"))


def parse_bookwalker_product_url(url: str) -> BookWalkerProductParts | None:
    """Parse a canonical BookWalker ``/de<uuid>/`` product URL."""

    if not _bookwalker_host(url):
        return None
    parsed = urlparse(url)
    match = _PRODUCT_PATH.fullmatch(parsed.path)
    if match is None:
        return None
    external_id = match.group("external_id").lower()
    return BookWalkerProductParts(
        external_id=external_id,
        url=f"https://bookwalker.jp/de{external_id}/",
    )


def _bookwalker_order_label(number: int) -> str:
    width = 3 if number >= 100 else 2
    return f"第{number:0{width}d}巻"


def parse_bookwalker_order(
    raw_title: str | None,
    *,
    special: bool = False,
) -> tuple[str | None, str | None]:
    """Return a safe numeric order and display label for a product title."""

    cleaned = clean_bookwalker_title(raw_title)
    if special:
        return None, cleaned or None

    hash_match = re.search(r"(?:^|\s)#(?P<number>\d+)(?=\s|$)", cleaned)
    if hash_match:
        return str(int(hash_match.group("number"))), _bookwalker_order_label(
            int(hash_match.group("number"))
        )

    cleaned_title, volume_label = split_bookwalker_title(cleaned)
    if volume_label:
        match = re.search(r"\d+", volume_label)
        if match:
            return str(int(match.group(0))), volume_label

    volume_match = re.search(r"第\s*(?P<number>\d+)\s*巻", cleaned)
    if volume_match:
        number = int(volume_match.group("number"))
        return str(number), _bookwalker_order_label(number)

    volume_match = re.search(r"(?<!\d)(?P<number>\d+)\s*巻", cleaned)
    if volume_match:
        number = int(volume_match.group("number"))
        return str(number), _bookwalker_order_label(number)
    return None, cleaned_title or None


def normalize_bookwalker_series_title(value: str | None) -> str | None:
    """Normalize a BookWalker series/product title for exact comparison."""

    return _clean_series_heading(value).casefold() or None


def _clean_series_heading(value: str | None, labels: Collection[str] = ()) -> str:
    """Strip presentation only from a heading, with labels proved by its cards."""
    normalized = clean_bookwalker_title(value)
    heading_match = _SERIES_HEADING_TITLE.fullmatch(normalized)
    if heading_match:
        normalized = heading_match.group("title").strip()
        suffixes = _BOOKWALKER_PRESENTATION_SUFFIXES | set(labels)
        category = "(マンガ（漫画）)"
        if normalized.endswith(category):
            normalized = normalized[:-len(category)].rstrip()
        while True:
            suffix_match = _PARENTHESIZED_TITLE_SUFFIX.search(normalized)
            if (
                suffix_match is None
                or suffix_match.group("value") not in suffixes
            ):
                break
            normalized = normalized[: suffix_match.start()].rstrip()
    return normalized


def find_bookwalker_first_volume_candidates(
    products: list[BookWalkerListedProduct],
    series_title: str | None,
) -> frozenset[str]:
    """Find the only safe unnumbered first-volume candidate in a listing."""

    normalized_series_title = normalize_bookwalker_series_title(series_title)
    if normalized_series_title is None:
        return frozenset()

    has_later_numbered_volume = any(
        not product.special
        and product.title is not None
        and (
            parsed_order := parse_bookwalker_order(product.title, special=False)[0]
        ) is not None
        and int(parsed_order) >= 2
        for product in products
    )
    if not has_later_numbered_volume:
        return frozenset()

    candidates = [
        product.external_id
        for product in products
        if not product.special
        and product.title is not None
        and parse_bookwalker_order(product.title, special=False)[0] is None
        and normalize_bookwalker_series_title(product.title)
        == normalized_series_title
    ]
    return frozenset(candidates) if len(candidates) == 1 else frozenset()


def resolve_bookwalker_order(
    raw_title: str | None,
    *,
    special: bool = False,
    first_volume_candidate: bool = False,
) -> tuple[str | None, str | None]:
    """Resolve an order while keeping series-context inference explicit."""

    explicit_order = parse_bookwalker_order(raw_title, special=special)
    if explicit_order[0] is not None or not first_volume_candidate:
        return explicit_order
    return "1", _bookwalker_order_label(1)


def clean_bookwalker_author(raw_author: object) -> str | None:
    """Keep the author role and discard later contributor roles."""

    if not isinstance(raw_author, str):
        return None
    normalized = " ".join(raw_author.split())
    if not normalized:
        return None
    role_boundary = re.search(r"\s+(?:イラスト|原作|作画|漫画|訳|監修)", normalized)
    author = normalized[: role_boundary.start()] if role_boundary else normalized
    author = re.sub(r"^著者\s*:?[ \t]*", "", author).strip()
    return author or None


def _has_bookwalker_code_entry(
    controls: list[dict[str, object]], current_product_id: str | None,
) -> bool:
    """Recognize a product-scoped code requirement, never a reader entry."""

    if not current_product_id or not _PRODUCT_PATH.fullmatch(f"/de{current_product_id}/"):
        return False
    expected_path = f"/app/03/products/{current_product_id}/purchase/confirm".lower()
    for control in controls:
        text, href = control.get("text"), control.get("href")
        if (
            control.get("action") != "enter_code"
            or not isinstance(text, str)
            or " ".join(text.split()) != "コードを入力"
            or not isinstance(href, str)
        ):
            continue
        control_id = control.get("uuid")
        if control_id is not None and (
            not isinstance(control_id, str)
            or control_id.lower() != current_product_id.lower()
        ):
            continue
        try:
            destination = urlparse(href)
        except ValueError:
            continue
        if (
            destination.scheme == "https"
            and destination.netloc.lower() in {"member.bookwalker.jp", "member.bookwalker.jp:443"}
            and destination.path.rstrip("/").lower() == expected_path
            and not destination.params
        ):
            return True
    return False


def _has_bookwalker_reservation(
    controls: list[dict[str, object]], current_product_id: str | None,
) -> bool:
    """Observe a matching product's preorder requirement without activating it."""

    if not current_product_id or not _PRODUCT_PATH.fullmatch(f"/de{current_product_id}/"):
        return False
    for control in controls:
        text, control_id = control.get("text"), control.get("uuid")
        if (
            control.get("action") == "reserve"
            and isinstance(text, str)
            and " ".join(text.split()) == "予約する"
            and isinstance(control_id, str)
            and control_id.lower() == current_product_id.lower()
        ):
            return True
    return False


def map_bookwalker_access_mode(
    controls: list[dict[str, object]],
    *,
    current_product_id: str | None = None,
    special: bool = False,
) -> str:
    """Map observed reader controls to the Catalog access modes."""

    classifications = {classify_reader_control(control) for control in controls}
    if ReaderControlKind.OWNED in classifications:
        return "owned"
    if current_product_id is not None and any(
        is_bookwalker_free_control(control, current_product_id=current_product_id)
        for control in controls
    ):
        return "free"
    if ReaderControlKind.MARUYOMI in classifications:
        return "quota"
    if (
        _has_bookwalker_code_entry(controls, current_product_id)
        or _has_bookwalker_reservation(controls, current_product_id)
    ):
        return "paid"
    if not special and ReaderControlKind.TRIAL in classifications:
        return "paid"
    return "unknown"


class BookWalkerDiscoveryAdapter(DiscoveryAdapter):
    """Enumerate products from one explicit BookWalker series list."""

    registration_hosts = ('bookwalker.jp', 'www.bookwalker.jp')

    def resolve_registration_url(self, url: str) -> UrlResolution:
        from urllib.parse import urlsplit
        if urlsplit(url).query not in ("",):
            return UrlResolution(input_url=url, blockers=("Unsupported metadata or URL; use the canonical Discovery entry and confirm manually",))
        parts = parse_bookwalker_series_url(url)
        if parts is None:
            return UrlResolution(input_url=url, blockers=("Unsupported metadata or URL; use the canonical Discovery entry and confirm manually",))
        return resolved_url(url, f"https://bookwalker.jp/series/{parts.series_id}/list/", f"bookwalker-series:{parts.series_id}")

    supports_bounded_discovery = True
    supports_exclusion_only_scope = True
    supports_exclusion_replay = True

    async def preview_complete_listing(self, page, target):
        self._prepared_series_listing = None
        preview, _products, _title = await self._read_preview_listing(page, target)
        return preview

    async def preview_frontmatter_series(self, page, target):
        """Reuse the complete public listing with titles and edition signals."""
        return await self._read_preview_listing(page, target)

    async def preview_frontmatter_author(self, page, product: BookWalkerListedProduct):
        from screenshot_crawler.registration.observation import (
            registration_document,
            require_canonical,
        )

        async with registration_document(page, product.url):
            await require_canonical(page, product.url)
            values = await page.locator('.t-c-product-main-data__authors').all_text_contents()
            return clean_bookwalker_author(values[0]) if len(values) == 1 else None

    async def prepare_exclusion_preview(self, page, target):
        self._prepared_series_listing = None
        preview, products, title = await self._read_preview_listing(page, target)
        self._prepared_series_listing = _PreparedSeriesListing(
            id(page), target, monotonic() + 30, tuple(products), title,
            preview.listing_identity, preview.digest)
        return preview

    async def _read_preview_listing(self, page, target):
        from screenshot_crawler.registration.observation import (
            ObservationUnavailable,
            registration_document,
            require_canonical,
        )
        parts = parse_bookwalker_series_url(target.url)
        if (target.site != 'bookwalker' or parts is None
                or target.url != f'https://bookwalker.jp/series/{parts.series_id}/list/'):
            raise DiscoveryIncompleteError('BookWalker preview requires a canonical series-list URL')
        try:
            async with registration_document(page, target.url):
                await require_canonical(page, target.url)
                listing = await self._series_list(page)
                headings = await page.locator('h1').all_text_contents()
                title = re.fullmatch(r'『(.+)』の電子書籍一覧', ' '.join(headings[0].split())) if len(headings) == 1 else None
                if title is None:
                    raise DiscoveryIncompleteError('BookWalker series heading is missing or ambiguous')
                current = await listing.locator(':scope.t-c-list-main').count() == 1
                sort = listing.locator('.js-filter-sort-select') if current else page.locator('#sortDropdownBox')
                if await sort.count() != 1 or await sort.input_value() != 'release':
                    raise DiscoveryIncompleteError('BookWalker preview requires the native latest-release order')
                section = listing if current else listing.locator('xpath=ancestor::*[contains(concat(" ",normalize-space(@class)," ")," o-contents-section ")][1]')
                if await section.count() != 1:
                    raise DiscoveryIncompleteError('BookWalker series count scope is ambiguous')
                counts = await section.locator('.t-c-list-main-total' if current else '.o-contents-section__search_count').all_text_contents()
                parsed = [re.fullmatch(r'\s*([0-9]+)\s*[～〜~]\s*([0-9]+)\s*件目\s*/\s*全\s*([0-9]+)\s*件\s*', c) for c in counts]
                if len(parsed) != 2 or any(m is None for m in parsed):
                    raise DiscoveryIncompleteError('BookWalker complete-list count is missing')
                values = {tuple(int(v) for v in m.groups()) for m in parsed}
                if len(values) != 1:
                    raise DiscoveryIncompleteError('BookWalker series counts disagree')
                first, last, total = values.pop()
                if first != 1 or last != total or not 0 < total <= MAX_PRODUCTS:
                    raise DiscoveryIncompleteError('BookWalker preview supports only a complete single-page series')
                if await self._pagination_control(section) is not None:
                    raise DiscoveryIncompleteError('BookWalker preview cannot prove paginated series completeness')
                products = await self._preview_products(listing, page.url)
                if len(products) != total:
                    raise DiscoveryIncompleteError('BookWalker product count does not match the declared total')
                if products != await self._preview_products(listing, page.url):
                    raise DiscoveryIncompleteError('BookWalker product rows changed during preview')
                series_title = await self._listed_heading_title(listing, headings[0])
        except ObservationUnavailable as exc:
            raise DiscoveryIncompleteError('BookWalker preview document could not be verified') from exc
        identity = f'bookwalker-series:{parts.series_id}'
        rows = tuple(ListingRow(p.external_id, p.url, total - i, p.title or '', 'unknown', identity)
            for i, p in enumerate(products))
        preview = ListingPreview(target.site, target.key, target.url, identity, rows,
            True, datetime.now(UTC), listing_digest(identity, rows))
        return preview, products, series_title

    async def _preview_products(self, listing, page_url):
        cards = listing.locator(PRODUCT_CARD_SELECTOR)
        count = await cards.count()
        if not 0 < count <= MAX_PRODUCTS:
            raise DiscoveryIncompleteError('BookWalker product card count is invalid')
        products, seen = [], set()
        for index in range(count):
            card = cards.nth(index)
            if not await card.is_visible():
                raise DiscoveryIncompleteError('BookWalker preview contains a hidden product card')
            anchors = card.locator('a[href]')
            candidates = {}
            for href in await anchors.evaluate_all('els => els.map(e => e.getAttribute("href"))'):
                resolved = urljoin(page_url, href or '')
                product = parse_bookwalker_product_url(resolved)
                if product is not None:
                    # Separate trial/free-reader controls are not product-list links.
                    # Never follow them; the same card must supply a canonical link.
                    if resolved in (product.url + '?sample=1', product.url + '?sample=2'):
                        continue
                    if resolved != product.url:
                        raise DiscoveryIncompleteError('BookWalker product link is not canonical')
                    candidates[product.external_id] = product
            if len(candidates) != 1:
                raise DiscoveryIncompleteError('BookWalker card does not identify exactly one product')
            product = next(iter(candidates.values()))
            if product.external_id in seen:
                raise DiscoveryIncompleteError('BookWalker product appears in multiple cards')
            title = await self._card_title(card, anchors)
            if not title:
                raise DiscoveryIncompleteError('BookWalker product card title is missing')
            seen.add(product.external_id)
            products.append(BookWalkerListedProduct(product.external_id, product.url, title,
                await self._card_is_special(card, title)))
        return products

    async def observe_registration_metadata(self, page, resolution):
        from screenshot_crawler.registration.observation import (
            ObservationUnavailable,
            observation_failure,
            observed_title,
            registration_document,
            require_canonical,
        )
        try:
            async with registration_document(page, resolution.discovery_url):
                await require_canonical(page, resolution.discovery_url)
                headings = await page.locator("h1").all_text_contents()
                if len(headings) != 1:
                    raise ObservationUnavailable("シリーズ名が一意に確認できません（手動確認可）")
                match = re.fullmatch(r"『(.+)』の電子書籍一覧", " ".join(headings[0].split()))
                if match is None:
                    raise ObservationUnavailable("未確認のシリーズ見出しです（手動確認可）")
                result = observed_title(resolution, match.group(1), resolution.discovery_url)
            return result
        except ObservationUnavailable as exc:
            return observation_failure(resolution, exc)

    async def iter_records(
        self,
        page: Page,
        target: WatchlistTarget,
        mode: DiscoveryMode,
    ) -> AsyncIterator[DiscoveredRecord]:
        self.reset_complete_listing_inventory()
        cached = getattr(self, '_prepared_series_listing', None)
        self._prepared_series_listing = None
        series_identity = parse_bookwalker_series_url(target.url)
        if series_identity is None:
            raise DiscoveryIncompleteError(
                "Watchlist target must be a BookWalker /series/<id>/list/ URL"
            )
        exclusion_replay = bool(target.discovery_scope and target.discovery_scope.excluded_external_ids)
        if exclusion_replay and (not isinstance(cached, _PreparedSeriesListing)
                or cached.page_id != id(page) or cached.target != target
                or monotonic() >= cached.expires_at):
            raise DiscoveryIncompleteError('BookWalker exclusions require a fresh same-Page complete listing replay')
        if exclusion_replay:
            rows = tuple(ListingRow(p.external_id, p.url, len(cached.products) - i,
                p.title or '', 'unknown', cached.listing_identity) for i, p in enumerate(cached.products))
            if (cached.listing_identity != f'bookwalker-series:{series_identity.series_id}'
                    or listing_digest(cached.listing_identity, rows) != cached.digest):
                raise DiscoveryIncompleteError('BookWalker exclusion replay listing proof changed')
        try:
            if exclusion_replay:
                products, series_title = list(cached.products), cached.title
            else:
                products, series_title = await self._collect_series_products(page, target.url)
        except (PlaywrightError, TimeoutError) as exc:
            raise DiscoveryIncompleteError(
                "BookWalker series listing did not load or advance"
            ) from exc

        canonical_title = (target.label or "").strip() or series_title
        if not canonical_title:
            raise DiscoveryIncompleteError("BookWalker series title was not found")
        first_volume_candidates = find_bookwalker_first_volume_candidates(
            products,
            series_title,
        )
        selected_products = products
        if target.discovery_scope is not None and (
                target.discovery_scope.from_url or target.discovery_scope.through_url):
            selected_products = self._apply_discovery_scope(
                products,
                target.discovery_scope,
            )
        if exclusion_replay:
            excluded = set(target.discovery_scope.excluded_external_ids)
            if not excluded.issubset({p.external_id for p in selected_products}):
                raise DiscoveryIncompleteError('BookWalker excluded products are absent from the selected range')
            selected_products = [p for p in selected_products if p.external_id not in excluded]
        elif target.discovery_scope is not None and not (
                target.discovery_scope.from_url or target.discovery_scope.through_url):
            raise DiscoveryIncompleteError('BookWalker bounded Discovery scope has no boundary')
        if mode == "full" and not exclusion_replay:
            self.capture_listing_identity_inventory(
                target=target,
                external_ids=[product.external_id for product in products],
                selected_external_ids={
                    product.external_id for product in selected_products
                },
                positions=list(range(len(products), 0, -1)),
                listing_identity=f"bookwalker-series:{series_identity.series_id}",
            )
        global_positions = {
            product.external_id: len(products) - index
            for index, product in enumerate(products)
        }

        buffered = []
        for product in selected_products:
            try:
                if exclusion_replay:
                    from screenshot_crawler.registration.observation import (
                        ObservationUnavailable,
                        registration_document,
                    )
                    try:
                        async with registration_document(page, product.url):
                            product_data = await self._observe_product(page, product, navigation_already_guarded=True)
                    except ObservationUnavailable as exc:
                        raise DiscoveryIncompleteError('BookWalker product metadata document could not be verified') from exc
                else:
                    product_data = await self._observe_product(page, product)
            except (PlaywrightError, TimeoutError) as exc:
                raise DiscoveryIncompleteError(
                    f"BookWalker product page did not load: {product.external_id}"
                ) from exc
            product_title = product.title or product_data["title"]
            special = (
                product.special
                or is_bookwalker_special_title(product_data["title"])
                or _has_bookwalker_code_entry(product_data["controls"], product.external_id)
            )
            order_key, order_label = resolve_bookwalker_order(
                product_title,
                special=special,
                first_volume_candidate=product.external_id in first_volume_candidates,
            )
            access_mode = map_bookwalker_access_mode(
                product_data["controls"], current_product_id=product.external_id,
                special=special,
            )
            if exclusion_replay and access_mode == 'unknown':
                raise DiscoveryIncompleteError('BookWalker selected product access metadata is unconfirmed')
            record = DiscoveredRecord(
                item=DiscoveredItem(
                    canonical_title=canonical_title,
                    author=clean_bookwalker_author(product_data["author"]),
                    genre=product_data["genre"],
                    kind="book",
                    order_key=order_key,
                    order_label=order_label,
                ),
                source=DiscoveredSource(
                    external_id=product.external_id,
                    url=product.url,
                    access_mode=access_mode,
                    available=True,
                    global_display_position=(
                        global_positions[product.external_id]
                        if target.discovery_scope is not None
                        else None
                    ),
                ),
            )
            if exclusion_replay:
                buffered.append(record)
            else:
                yield record
        if exclusion_replay:
            if mode == 'full':
                self.capture_listing_identity_inventory(target=target,
                    external_ids=[p.external_id for p in products],
                    selected_external_ids={p.external_id for p in selected_products},
                    positions=list(range(len(products), 0, -1)),
                    listing_identity=cached.listing_identity)
            for record in buffered:
                yield record

    @staticmethod
    def _apply_discovery_scope(
        products: list[BookWalkerListedProduct],
        scope: DiscoveryScope,
    ) -> list[BookWalkerListedProduct]:
        """Select an inclusive range from the complete series listing."""

        if scope.from_url is None and scope.through_url is None:
            raise DiscoveryIncompleteError(
                "BookWalker bounded Discovery scope has no boundary"
            )

        product_indices = {
            product.external_id: index for index, product in enumerate(products)
        }
        boundary_indices: dict[str, int] = {}
        for boundary_name, boundary_url in (
            ("from_url", scope.from_url),
            ("through_url", scope.through_url),
        ):
            if boundary_url is None:
                continue
            boundary = parse_bookwalker_product_url(boundary_url)
            if boundary is None:
                raise DiscoveryIncompleteError(
                    f"BookWalker {boundary_name} is not a product URL"
                )
            boundary_index = product_indices.get(boundary.external_id)
            if boundary_index is None:
                raise DiscoveryIncompleteError(
                    f"BookWalker {boundary_name} was not found in target series listing"
                )
            boundary_indices[boundary_name] = boundary_index

        from_index = boundary_indices.get("from_url", 0)
        through_index = boundary_indices.get("through_url", len(products) - 1)
        if from_index > through_index:
            raise DiscoveryIncompleteError(
                "BookWalker bounded Discovery boundaries are reversed"
            )
        return products[from_index : through_index + 1]

    def reconcile_access_mode(
        self,
        observed_access_mode: str,
        previous: DiscoverySourceSnapshot | None,
        target: WatchlistTarget,
    ) -> str:
        """Preserve BookWalker's stable owned/quota access observations."""

        self._ensure_scope(previous, target)
        if previous is None:
            return observed_access_mode
        if previous.access_mode == "owned":
            return "owned"
        if previous.access_mode == "quota" and observed_access_mode in {
            "paid",
            "unknown",
        }:
            return "quota"
        return observed_access_mode

    def incremental_stop_decision(
        self,
        record: DiscoveredRecord,
        previous: DiscoverySourceSnapshot | None,
        target: WatchlistTarget,
    ) -> IncrementalStopDecision:
        """Stop only at a run-start owned/quota stable boundary."""

        del record
        self._ensure_scope(previous, target)
        if previous is not None and previous.access_mode in {"owned", "quota"}:
            return IncrementalStopDecision.STOP
        return IncrementalStopDecision.CONTINUE

    async def _collect_series_products(
        self,
        page: Page,
        target_url: str,
    ) -> tuple[list[BookWalkerListedProduct], str | None]:
        await page.goto(target_url, wait_until="domcontentloaded", timeout=WAIT_TIMEOUT_MS)
        await self._assert_account_state(page)
        series_list = await self._series_list(page)
        series_title = await self._series_title(page, series_list)
        products: list[BookWalkerListedProduct] = []
        seen_ids: set[str] = set()
        previous_signature: tuple[str, ...] | None = None

        for page_number in range(1, MAX_LIST_PAGES + 1):
            series_list = await self._series_list(page)
            current_products = await self._product_links(series_list, page.url)
            signature = tuple(product.external_id for product in current_products)
            if not signature or signature == previous_signature:
                raise DiscoveryIncompleteError(
                    "BookWalker series listing is empty or did not advance"
                )
            previous_signature = signature
            for product in current_products:
                if product.external_id in seen_ids:
                    continue
                seen_ids.add(product.external_id)
                products.append(product)
                if len(products) > MAX_PRODUCTS:
                    raise DiscoveryIncompleteError(
                        "BookWalker series listing exceeded product limit"
                    )

            control = await self._pagination_control(series_list)
            if control is None:
                return products, series_title
            if page_number == MAX_LIST_PAGES:
                raise DiscoveryIncompleteError(
                    "BookWalker series listing exceeded page limit"
                )
            await control.click(timeout=WAIT_TIMEOUT_MS)
            await self._wait_for_listing_change(page, previous_signature)

        raise DiscoveryIncompleteError("BookWalker series listing did not terminate")

    async def _series_list(self, page: Page) -> Locator:
        listing = page.locator(SERIES_LIST_SELECTOR)
        if await listing.count() != 1:
            raise DiscoveryIncompleteError(
                "BookWalker series product-list scope is not unambiguous"
            )
        if not await listing.is_visible():
            raise DiscoveryIncompleteError("BookWalker series product-list scope is hidden")
        return listing

    async def _series_title(self, page: Page, listing: Locator) -> str | None:
        for selector in ("h1", "[data-series-title]", "h2"):
            candidates = listing.locator(selector)
            for index in range(await candidates.count()):
                candidate = candidates.nth(index)
                if await candidate.is_visible():
                    title = " ".join((await candidate.inner_text()).split())
                    if title:
                        return await self._listed_heading_title(listing, title)
        page_titles = page.locator("h1")
        for index in range(await page_titles.count()):
            candidate = page_titles.nth(index)
            if await candidate.is_visible():
                title = " ".join((await candidate.inner_text()).split())
                if title:
                    return await self._listed_heading_title(listing, title)
        return None

    @staticmethod
    async def _listed_heading_title(listing: Locator, heading: str) -> str:
        labels = await listing.locator('.t-c-tile-card__info.--label').all_text_contents()
        labels = {" ".join(label.split()) for label in labels if label.strip()}
        # Conflicting labels cannot authorize removal of a title suffix.
        return _clean_series_heading(heading, labels if len(labels) == 1 else ())

    async def _product_links(
        self,
        listing: Locator,
        page_url: str,
    ) -> list[BookWalkerListedProduct]:
        cards = listing.locator(PRODUCT_CARD_SELECTOR)
        if await cards.count() == 0:
            raise DiscoveryIncompleteError(
                "BookWalker series product cards are not identifiable"
            )

        products: list[BookWalkerListedProduct] = []
        for card_index in range(await cards.count()):
            card = cards.nth(card_index)
            anchors = card.locator("a[href]")
            card_title = await self._card_title(card, anchors)
            special = await self._card_is_special(card, card_title)
            for anchor_index in range(await anchors.count()):
                href = await anchors.nth(anchor_index).get_attribute("href")
                if not href:
                    continue
                product = parse_bookwalker_product_url(urljoin(page_url, href))
                if product is not None:
                    products.append(
                        BookWalkerListedProduct(
                            external_id=product.external_id,
                            url=product.url,
                            title=card_title,
                            special=special,
                        )
                    )
        return products

    @staticmethod
    async def _card_title(card: Locator, anchors: Locator) -> str | None:
        for selector in ("h3", "h2", "[data-title]", "[data-product-title]"):
            candidates = card.locator(selector)
            for index in range(await candidates.count()):
                candidate = candidates.nth(index)
                if await candidate.is_visible():
                    title = " ".join((await candidate.inner_text()).split())
                    if title:
                        return title
        for index in range(await anchors.count()):
            anchor = anchors.nth(index)
            if await anchor.is_visible():
                title = " ".join((await anchor.inner_text()).split())
                if title:
                    return title
        return None

    @staticmethod
    async def _card_is_special(card: Locator, card_title: str | None) -> bool:
        markers = card.locator(_SPECIAL_MARKER_SELECTOR)
        for index in range(await markers.count()):
            marker = markers.nth(index)
            if await marker.is_visible():
                text = " ".join((await marker.inner_text()).split())
                if "特典" in text:
                    return True
        return is_bookwalker_special_title(card_title)

    async def _pagination_control(self, listing: Locator) -> Locator | None:
        matches: list[Locator] = []
        controls = listing.locator(_PAGINATION_SELECTOR)
        for index in range(await controls.count()):
            control = controls.nth(index)
            if await control.is_visible() and not await self._is_disabled(control):
                matches.append(control)

        if not matches:
            buttons = listing.locator("a, button")
            for index in range(await buttons.count()):
                control = buttons.nth(index)
                if not await control.is_visible() or await self._is_disabled(control):
                    continue
                label = " ".join((await control.inner_text()).split())
                if label in _PAGINATION_LABELS:
                    matches.append(control)
        if len(matches) > 1:
            raise DiscoveryIncompleteError(
                "BookWalker series pagination control is ambiguous"
            )
        return matches[0] if matches else None

    async def _wait_for_listing_change(
        self,
        page: Page,
        previous_signature: tuple[str, ...],
    ) -> None:
        elapsed = 0
        while elapsed < WAIT_TIMEOUT_MS:
            listing = await self._series_list(page)
            signature = tuple(
                product.external_id
                for product in await self._product_links(listing, page.url)
            )
            if signature and signature != previous_signature:
                return
            await page.wait_for_timeout(POLL_INTERVAL_MS)
            elapsed += POLL_INTERVAL_MS
        raise DiscoveryIncompleteError("BookWalker series pagination did not advance")

    async def _observe_product(
        self,
        page: Page,
        product: BookWalkerListedProduct,
        *,
        navigation_already_guarded: bool = False,
    ) -> dict[str, object]:
        if not navigation_already_guarded:
            await page.goto(product.url, wait_until="domcontentloaded", timeout=WAIT_TIMEOUT_MS)
        final_product = parse_bookwalker_product_url(page.url)
        if final_product is None or final_product.external_id != product.external_id:
            raise DiscoveryIncompleteError(
                f"BookWalker product identity changed: {product.external_id}"
            )
        await self._assert_account_state(page)

        latest_data: dict[str, object] | None = None
        elapsed = 0
        paid_observed_at: int | None = None
        while elapsed < PRODUCT_CONTROL_WAIT_TIMEOUT_MS:
            await self._assert_account_state(page)
            data = await page.evaluate(_PRODUCT_METADATA_SCRIPT, product.external_id)
            latest_data = data
            if data["title"]:
                access_mode = map_bookwalker_access_mode(
                    data["controls"], current_product_id=product.external_id,
                    special=product.special or is_bookwalker_special_title(data["title"]),
                )
                if access_mode in {"owned", "free", "quota"}:
                    return data
                if access_mode == "paid":
                    if paid_observed_at is None:
                        paid_observed_at = elapsed
                    elif elapsed - paid_observed_at >= PRODUCT_CONTROL_SETTLE_TIMEOUT_MS:
                        return data
                else:
                    paid_observed_at = None
            await page.wait_for_timeout(POLL_INTERVAL_MS)
            elapsed += POLL_INTERVAL_MS
        if latest_data is None or not latest_data["title"]:
            raise DiscoveryIncompleteError(
                f"BookWalker product metadata was not observed: {product.external_id}"
            )
        return latest_data

    @staticmethod
    async def _assert_account_state(page: Page) -> None:
        state = classify_bookwalker_account_state(
            await page.evaluate(_ACCOUNT_STATE_SCRIPT)
        )
        if state is not BookWalkerAccountState.READY:
            raise DiscoveryIncompleteError(
                f"BookWalker account state is {state.value}"
            )

    @staticmethod
    async def _is_disabled(locator: Locator) -> bool:
        try:
            if await locator.is_disabled():
                return True
        except (PlaywrightTimeoutError, TimeoutError):
            return True
        return (await locator.get_attribute("aria-disabled")) == "true"

    @staticmethod
    def _ensure_scope(
        previous: DiscoverySourceSnapshot | None,
        target: WatchlistTarget,
    ) -> None:
        if (
            previous is not None
            and previous.discovery_key is not None
            and previous.discovery_key != target.key
        ):
            raise DiscoveryIncompleteError(
                "BookWalker source belongs to a different Discovery scope"
            )


_ACCOUNT_STATE_SCRIPT = """
() => {
  const visible = element => {
    const style = window.getComputedStyle(element);
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      (element.offsetWidth > 0 || element.offsetHeight > 0 || element.getClientRects().length > 0);
  };
  const textOf = element => (element.innerText || element.getAttribute('aria-label') ||
    element.getAttribute('title') || '').replace(/\\s+/g, ' ').trim();
  const roots = document.querySelectorAll(
    'header, [role="banner"], #header, #globalHeader, [data-testid="header"]'
  );
  let loginCta = false;
  for (const root of roots) {
    for (const element of root.querySelectorAll('a, button, [role="link"], [role="button"]')) {
      if (visible(element) && textOf(element).includes('ログイン')) {
        loginCta = true;
      }
    }
  }
  const passwordInput = [...document.querySelectorAll('input[type="password"]')]
    .some(visible);
  const loginForm = [...document.querySelectorAll('form')].some(form => {
    if (!visible(form)) return false;
    return [...form.querySelectorAll(
      'input[type="password"], input[type="email"], input[autocomplete="username"], input[name="j_username"]'
    )].some(visible);
  });
  const authChallenge = [...document.querySelectorAll(
    '[id*="captcha" i], [class*="captcha" i], iframe[src*="captcha" i], [aria-label*="認証"]'
  )].some(visible);
  return {login_cta: loginCta, login_form: loginForm, password_input: passwordInput,
    auth_challenge: authChallenge};
}
"""


_PRODUCT_METADATA_SCRIPT = """
(currentId) => {
  const visible = element => {
    const style = window.getComputedStyle(element);
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      (element.offsetWidth > 0 || element.offsetHeight > 0 || element.getClientRects().length > 0);
  };
  const textOf = element => (element.innerText || element.getAttribute('aria-label') ||
    element.getAttribute('title') || '').trim();
  const roots = [
    document.querySelector('#js-read-check-book-cover-main-button'),
    document.querySelector('#js-read-check'),
    document.querySelector('#js-subscription-check')
  ].filter(Boolean);
  const controls = [];
  const seen = new Set();
  for (const root of roots) {
    const elements = [];
    if (root.matches('a, button, [role="button"], [data-action-label]')) {
      elements.push(root);
    }
    elements.push(...root.querySelectorAll(
      'a, button, [role="button"], [data-action-label]'
    ));
    for (const element of elements) {
      if (!visible(element) || seen.has(element)) continue;
      const uuid = element.getAttribute('data-uuid');
      if (uuid && currentId && uuid.toLowerCase() !== currentId.toLowerCase()) continue;
      seen.add(element);
      controls.push({
        text: textOf(element),
        action: element.getAttribute('data-action-label'),
        href: element.href || element.getAttribute('data-href') || element.getAttribute('data-url') || '',
        uuid
      });
    }
  }
  const title = document.querySelector('h1.t-c-product-main-data__title, h1');
  const author = document.querySelector('.t-c-product-main-data__authors');
  let genre = document.querySelector('.t-c-product-main-data__genre, .t-c-product-main-data__category');
  if (!genre) {
    for (const dt of document.querySelectorAll('dt')) {
      if (/カテゴリ|ジャンル|category|genre/i.test(textOf(dt))) {
        genre = dt.nextElementSibling;
        break;
      }
    }
  }
  return {
    title: title && visible(title) ? textOf(title) : '',
    author: author && visible(author) ? textOf(author) : null,
    genre: genre && visible(genre) ? textOf(genre) : null,
    controls
  };
}
"""
