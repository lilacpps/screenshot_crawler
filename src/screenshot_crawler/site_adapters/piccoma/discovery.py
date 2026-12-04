"""Piccoma episode-list Discovery adapter.

The public product episode page renders the complete episode list as one
oldest-first DOM list. This adapter validates that full listing before it
yields any site-neutral records.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from time import monotonic
from urllib.parse import urlparse, urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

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
from screenshot_crawler.watchlist.models import DiscoveryScope, WatchlistTarget

ALLOWED_HOSTS = frozenset({"piccoma.com", "www.piccoma.com"})
VIEWER_PATH = re.compile(
    r"^/web/viewer/(?P<product_id>[0-9]+)/(?P<episode_id>[0-9]+)/?$"
)
LISTING_PATH = re.compile(r"^/web/product/(?P<product_id>[0-9]+)/episodes/?$")
TOTAL_EPISODES = re.compile(r"全\s*(?P<count>[0-9]+)\s*話")

LISTING_SELECTOR = "#js_episodeList"
ROW_SELECTOR = "#js_episodeList a[data-product_id][data-episode_id]"
TITLE_SELECTOR = "#js_contentBody .PCM-headTitle_name"
STATUS_SELECTOR = ".PCM-epList_status"

FREE_MARKER = "PCM-epList_status_free"
WAIT_FREE_MARKER = "PCM-epList_status_waitfree"
BINGE_FREE_MARKER = "PCM-epList_status_bingefree"
ZERO_PLUS_MARKER = "PCM-epList_status_zeroPlus"
POINT_MARKER = "PCM-epList_status_point"
GRANTED_MARKER = "PCM-epList_status_waitfreeRead"
PURCHASED_MARKER = "PCM-epList_status_buy"
_GRANTED_HOURS = re.compile(r"閲覧期限\s*残り([1-9][0-9]{0,2})時間")
QUOTA_MARKER_SETS = (
    {WAIT_FREE_MARKER},
    {WAIT_FREE_MARKER, BINGE_FREE_MARKER},
    {WAIT_FREE_MARKER, ZERO_PLUS_MARKER},
)

WAIT_TIMEOUT_MS = 15_000
MAX_EPISODE_ROWS = 10_000

READ_LISTING_ACCESS_JS = r"""status => {
  const nodes = status ? [status, ...status.querySelectorAll('[class]')] : [];
  const markers = nodes.flatMap(node => [...node.classList])
    .filter(name => name.startsWith('PCM-epList_status_'));
  const purchaseBadges = nodes.filter(node => node.classList.contains('PCM-epList_status_buy'));
  const badge = purchaseBadges.length === 1 ? purchaseBadges[0] : null;
  return {
    markers: [...new Set(markers)],
    label: (status?.innerText || '').trim(),
    pointPrices: status ? [
      ...(status.matches('.PCM-epList_status_point.js_point') ? [status] : []),
      ...status.querySelectorAll('.PCM-epList_status_point.js_point, .PCM-epList_status_point .js_point'),
    ].map(node => node.innerText.trim()) : [],
    // Ownership is account-specific. Require the visible badge on the logged-in listing.
    purchaseBadge: window._init_?.login === true &&
      badge?.checkVisibility?.({visibilityProperty: true, opacityProperty: true}) === true &&
      (badge.innerText || '').replace(/\s+/g, ' ').trim() === '購入済み',
  };
}"""


@dataclass(frozen=True, slots=True)
class PiccomaEpisodeIdentity:
    """Product-scoped Piccoma episode identity."""

    product_id: str
    episode_id: str

    @property
    def external_id(self) -> str:
        return f"{self.product_id}:{self.episode_id}"


@dataclass(frozen=True, slots=True)
class PiccomaListingRow:
    identity: PiccomaEpisodeIdentity
    title: str
    access_mode: str
    dom_index: int
    access_granted_until: datetime | None = None


def parse_piccoma_viewer_url(url: str) -> PiccomaEpisodeIdentity | None:
    """Parse the supported absolute viewer URL without accepting lookalikes."""

    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme.lower() != "https"
        or (parsed.hostname or "").lower() not in ALLOWED_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.query
        or parsed.fragment
    ):
        return None
    match = VIEWER_PATH.fullmatch(parsed.path)
    if match is None:
        return None
    return PiccomaEpisodeIdentity(
        product_id=match.group("product_id"),
        episode_id=match.group("episode_id"),
    )


def canonical_piccoma_viewer_url(url: str) -> str:
    identity = parse_piccoma_viewer_url(url)
    if identity is None:
        raise ValueError("Not a supported Piccoma viewer URL")
    return (
        "https://piccoma.com/web/viewer/"
        f"{identity.product_id}/{identity.episode_id}"
    )


def parse_piccoma_listing_url(url: str) -> str | None:
    """Return the product ID for a strict canonical episode-list URL."""

    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme.lower() != "https"
        or (parsed.hostname or "").lower() not in ALLOWED_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.query
        or parsed.fragment
    ):
        return None
    match = LISTING_PATH.fullmatch(parsed.path)
    return match.group("product_id") if match is not None else None


def classify_piccoma_access(
    markers: Iterable[str], status_label: str, *, point_prices: list[str] | None = None,
    purchase_badge: bool = False,
) -> str:
    """Map only observed, unambiguous listing badges to Catalog access modes."""

    observed = {marker for marker in markers if marker.startswith("PCM-epList_status_")}
    label = " ".join(status_label.split())

    if observed == {PURCHASED_MARKER} and purchase_badge is True and label == "購入済み":
        return "owned"
    if _manual_grant_hours(observed, label) is not None:
        return "quota"
    if observed == {FREE_MARKER} and label == "¥0":
        return "free"
    if FREE_MARKER in observed:
        return "unknown"
    if observed in QUOTA_MARKER_SETS:
        return "quota"
    if observed == {POINT_MARKER}:
        # Read the current price only; campaign copy and crossed-out prices
        # share the status wrapper but do not establish the payable amount.
        if point_prices is not None:
            if not isinstance(point_prices, list) or len(point_prices) > 1:
                return "unknown"
            if point_prices:
                if not isinstance(point_prices[0], str):
                    return "unknown"
                label = " ".join(point_prices[0].split())
        if re.fullmatch(r"[1-9][0-9]*", label):
            return "paid"
    return "unknown"


def _manual_grant_hours(markers: set[str], label: str) -> int | None:
    """Require the observed personal rental badge, never just countdown text."""

    if markers != {GRANTED_MARKER}:
        return None
    match = _GRANTED_HOURS.fullmatch(label)
    return int(match[1]) if match is not None else None


def piccoma_manual_grant_until(
    markers: Iterable[str], status_label: str, observed_at: datetime
) -> datetime | None:
    """Bound the observed whole-hour rental countdown conservatively."""

    hours = _manual_grant_hours(
        {marker for marker in markers if marker.startswith("PCM-epList_status_")},
        " ".join(status_label.split()),
    )
    # Rounding is not established. Reserve one hour rather than overstate
    # the grant; a one-hour display does not establish a future lower bound.
    return observed_at + timedelta(hours=hours - 1) if hours is not None else None


def _validated_listing_rows(
    rows: Sequence[dict[str, object]], product_id: str, declared_count: int,
    observed_at: datetime,
) -> list[PiccomaListingRow]:
    """Validate native rows without inventing a Work title or changing DOM order."""
    if declared_count < 1 or declared_count > MAX_EPISODE_ROWS:
        raise DiscoveryIncompleteError("Piccoma episode count was missing or exceeded the row cap")
    if len(rows) != declared_count:
        raise DiscoveryIncompleteError("Piccoma episode listing count did not match its header")

    parsed_rows: list[PiccomaListingRow] = []
    seen_ids: set[str] = set()
    for dom_index, raw in enumerate(rows):
        row_product_id = raw.get("product_id")
        episode_id = raw.get("episode_id")
        title = raw.get("title")
        status_count = raw.get("status_count")
        status_markers = raw.get("status_markers")
        status_label = raw.get("status_label")
        point_prices = raw.get("point_prices")
        if (
            row_product_id != product_id
            or not isinstance(episode_id, str)
            or not episode_id.isdigit()
            or not isinstance(title, str)
            or not title.strip()
            or status_count != 1
            or not isinstance(status_markers, list)
            or not all(isinstance(marker, str) for marker in status_markers)
            or not isinstance(status_label, str)
            or (point_prices is not None and (
                not isinstance(point_prices, list)
                or not all(isinstance(price, str) for price in point_prices)
            ))
        ):
            raise DiscoveryIncompleteError(
                "Piccoma episode listing contains an incomplete or foreign row"
            )

        identity = PiccomaEpisodeIdentity(product_id, episode_id)
        if identity.external_id in seen_ids:
            raise DiscoveryIncompleteError("Piccoma episode listing contains duplicate identities")
        seen_ids.add(identity.external_id)
        parsed_rows.append(
            PiccomaListingRow(
                identity=identity,
                title=" ".join(title.split()),
                access_mode=classify_piccoma_access(
                    status_markers, status_label, point_prices=point_prices,
                    purchase_badge=raw.get("purchase_badge") is True,
                ),
                dom_index=dom_index,
                access_granted_until=piccoma_manual_grant_until(
                    status_markers, status_label, observed_at
                ),
            )
        )

    return parsed_rows


def _parse_listing_rows(
    *,
    rows: Sequence[dict[str, object]],
    product_id: str,
    canonical_title: str,
    declared_count: int,
    scope: DiscoveryScope | None,
    observed_at: datetime | None = None,
) -> list[DiscoveredRecord]:
    """Validate and buffer a complete DOM snapshot before any record is yielded."""

    if not canonical_title.strip():
        raise DiscoveryIncompleteError("Piccoma product title was missing")
    parsed_rows = _validated_listing_rows(
        rows, product_id, declared_count, observed_at or datetime.now(UTC)
    )

    canonical_rows = list(reversed(parsed_rows))
    if scope is not None:
        canonical_rows = _apply_scope(canonical_rows, product_id, scope)

    return [
        DiscoveredRecord(
            item=DiscoveredItem(
                canonical_title=canonical_title.strip(),
                kind="episode",
                order_label=row.title,
            ),
            source=DiscoveredSource(
                external_id=row.identity.external_id,
                url=(
                    "https://piccoma.com/web/viewer/"
                    f"{row.identity.product_id}/{row.identity.episode_id}"
                ),
                access_mode=row.access_mode,
                available=True,
                global_display_position=row.dom_index + 1,
                access_granted_until=row.access_granted_until,
                access_granted_until_observed=True,
                access_checked_at=observed_at,
            ),
        )
        for row in canonical_rows
    ]


def _apply_scope(
    rows: list[PiccomaListingRow], product_id: str, scope: DiscoveryScope
) -> list[PiccomaListingRow]:
    """Select inclusive site-native boundaries in latest-to-oldest order."""

    if scope.from_url is None and scope.through_url is None:
        raise DiscoveryIncompleteError("Piccoma bounded scope has no boundary")

    indices = {row.identity.external_id: index for index, row in enumerate(rows)}
    boundaries: dict[str, int] = {}
    for name, value in (("from", scope.from_url), ("through", scope.through_url)):
        if value is None:
            continue
        identity = parse_piccoma_viewer_url(value)
        if identity is None:
            raise DiscoveryIncompleteError(f"Piccoma bounded {name} URL is invalid")
        if identity.product_id != product_id:
            raise DiscoveryIncompleteError(
                f"Piccoma bounded {name} boundary belongs to a different product"
            )
        index = indices.get(identity.external_id)
        if index is None:
            raise DiscoveryIncompleteError(
                f"Piccoma bounded {name} boundary was not present in the complete listing"
            )
        boundaries[name] = index

    start = boundaries.get("from", 0)
    end = boundaries.get("through", len(rows) - 1)
    if start > end:
        raise DiscoveryIncompleteError("Piccoma bounded boundaries are reversed")
    return rows[start : end + 1]


async def _read_listing_rows(page):
    return await page.locator(ROW_SELECTOR).evaluate_all(
        """(readAccess => anchors => anchors.map(anchor => {
          const cards = anchor.querySelectorAll('.PCM-epList_ep');
          const card = cards.length === 1 ? cards[0] : null;
          const title = card?.querySelector('.PCM-epList_title');
          const statuses = card ? [...card.querySelectorAll('.PCM-epList_status')] : [];
          const status = statuses.length === 1 ? statuses[0] : null;
          const access = readAccess(status);
          return {
            product_id: anchor.getAttribute('data-product_id'),
            episode_id: anchor.getAttribute('data-episode_id'),
            title: title?.innerText?.trim() || null,
            status_count: statuses.length,
            status_markers: access.markers,
            status_label: access.label,
            point_prices: access.pointPrices,
            purchase_badge: access.purchaseBadge,
          };
        }))(""" + READ_LISTING_ACCESS_JS + ")"
    )


class PiccomaDiscoveryAdapter(DiscoveryAdapter):
    """Enumerate a Piccoma product's full native episode list."""

    registration_hosts = ('piccoma.com', 'www.piccoma.com')

    def resolve_registration_url(self, url: str) -> UrlResolution:
        parts = parse_piccoma_viewer_url(url)
        if parts is None:
            listing_url = url
            # Preserve the original pasted URL for the conversion proof.
            if urlsplit(url).query == "etype=E":
                listing_url = url.removesuffix("?etype=E")
            product = parse_piccoma_listing_url(listing_url)
            if product:
                return UrlResolution(input_url=url,
                    observation_url=f"https://piccoma.com/web/product/{product}/episodes",
                    blockers=("作品一覧の安全な話URL変換が必要です。安全なURL変換を有効にして再解析してください",))
            return UrlResolution(input_url=url, blockers=("Unsupported metadata or URL; use the canonical Discovery entry and confirm manually",))
        return resolved_url(url, canonical_piccoma_viewer_url(url), f"piccoma-product:{parts.product_id}")

    supports_bounded_discovery = True
    supports_exclusion_only_scope = True
    supports_exclusion_replay = True

    async def preview_complete_listing(self, page: Page, target: WatchlistTarget) -> ListingPreview:
        self._exclusion_preview_cache = None
        preview, _records = await self._read_preview_listing(page, target)
        return preview

    async def prepare_exclusion_preview(self, page: Page, target: WatchlistTarget) -> ListingPreview:
        self._exclusion_preview_cache = None
        preview, records = await self._read_preview_listing(page, target)
        self._exclusion_preview_cache = (id(page), target, monotonic() + 30, records)
        return preview

    async def _read_preview_listing(self, page: Page, target: WatchlistTarget):
        from screenshot_crawler.registration.observation import (
            ObservationUnavailable,
            registration_document,
            require_canonical,
        )
        identity = parse_piccoma_viewer_url(target.url)
        if target.site != 'piccoma' or identity is None:
            raise DiscoveryIncompleteError('Piccoma preview requires a strict viewer-shaped target URL')
        url = f'https://piccoma.com/web/product/{identity.product_id}/episodes'
        try:
            async with registration_document(page, url):
                await require_canonical(page, url)
                if (await page.locator(LISTING_SELECTOR).count() != 1
                        or await page.locator('#js_contentBody').count() != 1):
                    raise DiscoveryIncompleteError('Piccoma preview list is missing or ambiguous')
                classes = (await page.locator(LISTING_SELECTOR).get_attribute('class') or '').split()
                if 'PCM-list_asc' not in classes or 'PCM-list_desc' in classes:
                    raise DiscoveryIncompleteError('Piccoma preview order is not oldest-first')
                titles = await page.locator(TITLE_SELECTOR).all_text_contents()
                counts = list(TOTAL_EPISODES.finditer(await page.locator('#js_contentBody').inner_text()))
                if len(titles) != 1 or not titles[0].strip() or len(counts) != 1:
                    raise DiscoveryIncompleteError('Piccoma preview title/count is missing or ambiguous')
                snapshot = await _read_listing_rows(page)
                records = _parse_listing_rows(rows=snapshot, product_id=identity.product_id,
                    canonical_title=titles[0], declared_count=int(counts[0]['count']), scope=None,
                    observed_at=datetime.now(UTC))
                if identity.external_id not in {record.source.external_id for record in records}:
                    raise DiscoveryIncompleteError('Piccoma preview target episode is absent')
                if snapshot != await _read_listing_rows(page):
                    raise DiscoveryIncompleteError('Piccoma preview changed while reading')
        except ObservationUnavailable as exc:
            raise DiscoveryIncompleteError('Piccoma preview document could not be verified') from exc
        listing_identity = f'piccoma-product:{identity.product_id}'
        rows = tuple(ListingRow(record.source.external_id, record.source.url,
            record.source.global_display_position, record.item.order_label or '',
            record.source.access_mode, listing_identity) for record in records)
        return ListingPreview(target.site, target.key, target.url, listing_identity,
            rows, True, datetime.now(UTC), listing_digest(listing_identity, rows)), records

    async def observe_registration_conversion(self, page, resolution):
        from screenshot_crawler.registration.models import ObservedUrlConversion, conversion_now
        from screenshot_crawler.registration.observation import (
            ObservationUnavailable,
            observed_title,
            registration_document,
            require_canonical,
        )
        product = parse_piccoma_listing_url(resolution.observation_url)
        if product is None:
            return resolution.blocked("作品一覧URLが確定していません")
        try:
            async with registration_document(page, resolution.observation_url):
                await require_canonical(page, resolution.observation_url)
                if (await page.locator(LISTING_SELECTOR).count() != 1
                        or await page.locator("#js_contentBody").count() != 1):
                    raise ObservationUnavailable("作品一覧が一意に確認できません")
                classes = (await page.locator(LISTING_SELECTOR).get_attribute("class") or "").split()
                if "PCM-list_asc" not in classes or "PCM-list_desc" in classes:
                    raise ObservationUnavailable("作品一覧の古い話からの表示順を確認できません")
                body = await page.locator("#js_contentBody").inner_text()
                counts = [int(m["count"]) for m in TOTAL_EPISODES.finditer(body)]
                if len(counts) != 1:
                    raise ObservationUnavailable("作品一覧の総話数が一意に確認できません")
                now = conversion_now()
                rows = _validated_listing_rows(await _read_listing_rows(page), product, counts[0], now)
                chosen = next((row for row in rows if row.access_mode == "free"), None)
                if chosen is None:
                    raise ObservationUnavailable("無条件で無料の話がありません。チケット・待てば無料・購入では変換できません")
                seed = f"https://piccoma.com/web/viewer/{product}/{chosen.identity.episode_id}"
                identity = f"piccoma-product:{product}"
                proof = ObservedUrlConversion(
                    resolution.input_url, "piccoma", resolution.observation_url, seed, identity,
                    chosen.identity.external_id, chosen.dom_index, len(rows),
                    ("PCM-list_asc", f"declared-count:{len(rows)}", "status-count:1", FREE_MARKER, "¥0"), now,
                )
                result = replace(resolution, status="converted", discovery_url=seed,
                    site_work_identity=identity, conversion_proof=proof, blockers=(),
                    evidence=(*resolution.evidence,
                        (f"same-product oldest-first free seed: {proof.selected_external_id}; "
                         f"DOM {proof.dom_index + 1}/{proof.row_count}; {now.isoformat()}")),
                    warnings=("一覧から確定した保存URLと作品名を明示確認してください",))
                titles = await page.locator(TITLE_SELECTOR).all_text_contents()
                if len(titles) == 1 and titles[0].strip():
                    result = observed_title(result, titles[0], resolution.observation_url)
            return result
        except (ObservationUnavailable, DiscoveryIncompleteError) as exc:
            return resolution.blocked("安全なURL変換を確認できません: " + str(exc).replace("（手動確認可）", ""))

    def validate_registration_conversion(self, resolution):
        proof = resolution.conversion_proof
        product = parse_piccoma_listing_url(resolution.observation_url or "")
        seed = parse_piccoma_viewer_url(resolution.discovery_url or "")
        return bool(proof and product and seed and seed.product_id == product
            and proof.site_work_identity == f"piccoma-product:{product}"
            and proof.selected_external_id == seed.external_id
            and type(proof.dom_index) is int and type(proof.row_count) is int
            and 0 <= proof.dom_index < proof.row_count <= MAX_EPISODE_ROWS
            and proof.selection_evidence == ("PCM-list_asc", f"declared-count:{proof.row_count}",
                "status-count:1", FREE_MARKER, "¥0"))

    async def observe_registration_metadata(self, page, resolution):
        from screenshot_crawler.registration.observation import (
            ObservationUnavailable,
            observation_failure,
            observed_title,
            registration_document,
            require_canonical,
        )
        identity = parse_piccoma_viewer_url(resolution.discovery_url)
        document_url = f"https://piccoma.com/web/product/{identity.product_id}/episodes"
        try:
            async with registration_document(page, document_url):
                await require_canonical(page, document_url)
                rows = await page.locator(ROW_SELECTOR).evaluate_all(
                    "els => els.map(e => [e.dataset.product_id, e.dataset.episode_id])")
                if (len(rows) > MAX_EPISODE_ROWS or not rows
                        or any(row[0] != identity.product_id for row in rows)
                        or rows.count([identity.product_id, identity.episode_id]) != 1):
                    from screenshot_crawler.registration.observation import ObservationRejected
                    raise ObservationRejected("入力話が同じ作品の一覧に一意に存在しません")
                titles = await page.locator(TITLE_SELECTOR).all_text_contents()
                if len(titles) != 1:
                    raise ObservationUnavailable("一覧の作品名が一意に確認できません（手動確認可）")
                result = observed_title(resolution, titles[0], document_url)
            return result
        except ObservationUnavailable as exc:
            return observation_failure(resolution, exc)

    def incremental_stop_decision(
        self,
        record: DiscoveredRecord,
        previous: DiscoverySourceSnapshot | None,
        target: WatchlistTarget,
    ) -> IncrementalStopDecision:
        # Manual grants can change on any old episode. The entire validated
        # listing is already buffered; a known newest streak is not a safe boundary.
        return IncrementalStopDecision.CONTINUE

    async def iter_records(
        self,
        page: Page,
        target: WatchlistTarget,
        mode: DiscoveryMode,
    ) -> AsyncIterator[DiscoveredRecord]:
        self.reset_complete_listing_inventory()
        cached = getattr(self, '_exclusion_preview_cache', None)
        self._exclusion_preview_cache = None
        scope = target.discovery_scope
        if scope is not None and scope.excluded_external_ids:
            if cached is None or cached[:2] != (id(page), target) or monotonic() > cached[2]:
                raise DiscoveryIncompleteError('Piccoma exclusions require a fresh same-Page complete listing')
            all_records = cached[3]
            urls = {record.source.url: index for index, record in enumerate(all_records)}
            start = urls.get(scope.from_url, -1) if scope.from_url else 0
            end = urls.get(scope.through_url, -1) if scope.through_url else len(all_records) - 1
            if start < 0 or end < start:
                raise DiscoveryIncompleteError('Piccoma exclusion boundaries are missing or reversed')
            records = all_records[start:end + 1]
            if not set(scope.excluded_external_ids).issubset({r.source.external_id for r in records}):
                raise DiscoveryIncompleteError('Piccoma exclusions are absent from the bounded listing')
            records = [r for r in records if r.source.external_id not in scope.excluded_external_ids]
            if mode == 'full':
                self.capture_complete_listing_inventory(target=target, all_records=all_records,
                    selected_records=records, listing_identity=f'piccoma-product:{parse_piccoma_viewer_url(target.url).product_id}')
            for record in records:
                yield record
            return
        target_identity = parse_piccoma_viewer_url(target.url)
        if target_identity is None:
            raise DiscoveryIncompleteError(
                "Piccoma Watchlist target must be an absolute viewer URL"
            )

        listing_url = (
            "https://piccoma.com/web/product/"
            f"{target_identity.product_id}/episodes"
        )
        observed_at = datetime.now(UTC)
        try:
            response = await page.goto(
                listing_url,
                wait_until="domcontentloaded",
                timeout=WAIT_TIMEOUT_MS,
            )
            if response is None or response.status != 200:
                raise DiscoveryIncompleteError("Piccoma episode listing did not return HTTP 200")
            if parse_piccoma_listing_url(page.url) != target_identity.product_id:
                raise DiscoveryIncompleteError(
                    "Piccoma episode listing redirected outside the target product"
                )
            await page.locator("#js_contentBody").wait_for(
                state="visible", timeout=WAIT_TIMEOUT_MS
            )
            await page.locator(LISTING_SELECTOR).wait_for(
                state="visible", timeout=WAIT_TIMEOUT_MS
            )
            await page.wait_for_function(
                "document.querySelectorAll("
                "'#js_episodeList a[data-product_id][data-episode_id]'"
                ").length > 0",
                timeout=WAIT_TIMEOUT_MS,
            )
            list_count = await page.locator(LISTING_SELECTOR).count()
            title_count = await page.locator(TITLE_SELECTOR).count()
            if list_count != 1 or title_count != 1:
                raise DiscoveryIncompleteError(
                    "Piccoma episode listing identity was missing or ambiguous"
                )
            list_classes = set(
                (await page.locator(LISTING_SELECTOR).get_attribute("class") or "").split()
            )
            if "PCM-list_asc" not in list_classes or "PCM-list_desc" in list_classes:
                raise DiscoveryIncompleteError(
                    "Piccoma episode list order was not the observed oldest-first order"
                )

            canonical_title = (await page.locator(TITLE_SELECTOR).inner_text()).strip()
            body_text = await page.locator("#js_contentBody").inner_text()
            total_matches = [int(match.group("count")) for match in TOTAL_EPISODES.finditer(body_text)]
            if len(total_matches) != 1:
                raise DiscoveryIncompleteError(
                    "Piccoma episode listing declared count was missing or ambiguous"
                )
            declared_count = total_matches[0]
            if declared_count < 1 or declared_count > MAX_EPISODE_ROWS:
                raise DiscoveryIncompleteError(
                    "Piccoma episode count was missing or exceeded the row cap"
                )
            if await page.locator(ROW_SELECTOR).count() != declared_count:
                raise DiscoveryIncompleteError(
                    "Piccoma episode listing count did not match its header"
                )
            rows = await _read_listing_rows(page)
        except DiscoveryIncompleteError:
            raise
        except (PlaywrightError, TimeoutError) as exc:
            raise DiscoveryIncompleteError("Piccoma episode listing did not become ready") from exc

        if declared_count > MAX_EPISODE_ROWS:
            raise DiscoveryIncompleteError("Piccoma episode listing exceeded the row cap")
        if not any(
            row.get("product_id") == target_identity.product_id
            and row.get("episode_id") == target_identity.episode_id
            for row in rows
        ):
            raise DiscoveryIncompleteError(
                "Piccoma Watchlist episode was not present in the product listing"
            )

        all_records = _parse_listing_rows(
            rows=rows,
            product_id=target_identity.product_id,
            canonical_title=canonical_title,
            declared_count=declared_count,
            scope=None,
            observed_at=observed_at,
        )
        records = (
            all_records
            if target.discovery_scope is None
            else _parse_listing_rows(
                rows=rows,
                product_id=target_identity.product_id,
                canonical_title=canonical_title,
                declared_count=declared_count,
                scope=target.discovery_scope,
                observed_at=observed_at,
            )
        )
        if mode == "full":
            self.capture_complete_listing_inventory(
                target=target,
                all_records=all_records,
                selected_records=records,
                listing_identity=f"piccoma-product:{target_identity.product_id}",
            )
        for record in records:
            yield record


__all__ = [
    "PiccomaDiscoveryAdapter",
    "PiccomaEpisodeIdentity",
    "canonical_piccoma_viewer_url",
    "classify_piccoma_access",
    "parse_piccoma_listing_url",
    "parse_piccoma_viewer_url",
]
