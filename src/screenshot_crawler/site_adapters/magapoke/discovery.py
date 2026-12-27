"""Magapoke episode-list Discovery adapter."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from time import monotonic
from urllib.parse import urljoin, urlparse

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Locator, Page

from screenshot_crawler.catalog.service import JST
from screenshot_crawler.discovery.base import DiscoveryAdapter
from screenshot_crawler.discovery.listing import ListingPreview, ListingRow, listing_digest
from screenshot_crawler.discovery.models import (
    DiscoveredItem,
    DiscoveredRecord,
    DiscoveredSource,
    DiscoveryMode,
)
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.registration.models import UrlResolution, resolved_url
from screenshot_crawler.watchlist.models import DiscoveryScope, WatchlistTarget

MAGAPOKE_HOST = "pocket.shonenmagazine.com"
EPISODE_SECTION_SELECTOR = "div.p-episode__sec"
EPISODE_LIST_SELECTOR = ".p-episode__list"
EPISODE_ITEMS_SELECTOR = "ul.c-episode-items"
EPISODE_ROW_SELECTOR = f"{EPISODE_ITEMS_SELECTOR} > li.c-episode-items__item"
EPISODE_ITEM_SELECTOR = f"{EPISODE_ROW_SELECTOR} > a.c-episode-item"
EPISODE_TITLE_SELECTOR = "h2.c-episode-item__ttl"
WORK_TITLE_SELECTOR = "h1.p-episode__comic-ttl"
MORE_BUTTON_SELECTOR = "button.p-episode__more-btn"
WAIT_TIMEOUT_MS = 10_000
POLL_INTERVAL_MS = 100
MAX_EXPAND_ATTEMPTS = 200
RENTING_TEXT_SELECTOR = ".c-episode-item__txt--renting"
RENTING_LABEL_SELECTOR = ".c-episode-item__label02-txt"
PUBLISHED_DATE_SELECTOR = "p.c-episode-item__date"
_RENTAL_REMAINING_HOURS = re.compile(r"^あと\s*(\d+)\s*時間$")

_EPISODE_PATH = re.compile(
    r"^/title/(?P<title_id>\d+)/episode/(?P<episode_id>\d+)/?$"
)
_ACCESS_CLASSES = {
    "c-episode-item__ico--free": "free",
    "c-episode-item__ico--get-point": "free",
    "c-episode-item__ico--ticket-free": "quota",
    "c-episode-item__ico--renting": "quota",
    "c-episode-item__ico--point": "paid",
    "c-episode-item__ico--purchased": "owned",
}


@dataclass(frozen=True, slots=True)
class MagapokeEpisodeParts:
    """The stable identity components of a Magapoke episode URL."""

    title_id: str
    episode_id: str


def parse_magapoke_episode_url(url: str) -> MagapokeEpisodeParts | None:
    """Parse a canonical Magapoke episode URL and preserve leading zeroes."""

    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != MAGAPOKE_HOST:
        return None
    match = _EPISODE_PATH.fullmatch(parsed.path)
    if match is None:
        return None
    return MagapokeEpisodeParts(
        title_id=match.group("title_id"),
        episode_id=match.group("episode_id"),
    )


def canonical_magapoke_episode_url(parts: MagapokeEpisodeParts) -> str:
    """Build the query-free canonical URL for an episode identity."""

    return (
        f"https://{MAGAPOKE_HOST}/title/{parts.title_id}/episode/"
        f"{parts.episode_id}"
    )


def map_magapoke_access_mode(icon_classes: str | Iterable[str] | None) -> str:
    """Map observed row icon classes to site-neutral access modes."""

    values = [icon_classes] if isinstance(icon_classes, str) else (icon_classes or ())
    recognized_classes = {
        class_name
        for value in values
        for class_name in (value or "").split()
        if class_name in _ACCESS_CLASSES
    }
    # A reading-reward badge may accompany free access; other conflicts stay closed.
    if len(recognized_classes) > 1 and recognized_classes != {
        "c-episode-item__ico--free",
        "c-episode-item__ico--get-point",
    }:
        raise DiscoveryIncompleteError("Magapoke episode row has conflicting access states")
    if not recognized_classes:
        return "unknown"
    return _ACCESS_CLASSES[next(iter(recognized_classes))]


def _clean_text(value: str) -> str:
    return " ".join(value.split()).strip()


def parse_magapoke_published_at(text: str | None) -> datetime | None:
    """Parse the observed YYYY/MM/DD date as a JST calendar-day timestamp."""

    match = re.fullmatch(r"(\d{4})/(\d{2})/(\d{2})", _clean_text(text or ""))
    if match is None:
        return None
    try:
        return datetime(
            int(match.group(1)), int(match.group(2)), int(match.group(3)), tzinfo=JST
        )
    except ValueError:
        return None


def magapoke_rental_grant_until(
    text: str | None,
    *,
    observed_at: datetime,
) -> datetime | None:
    """Return a conservative grant lower bound from the displayed whole hours."""

    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("observed_at must be a timezone-aware datetime")
    match = _RENTAL_REMAINING_HOURS.fullmatch(_clean_text(text or ""))
    if match is None:
        return None
    return observed_at + timedelta(hours=int(match.group(1)))


class MagapokeDiscoveryAdapter(DiscoveryAdapter):
    """Enumerate Magapoke episodes in the site's newest-first order."""

    registration_hosts = ('pocket.shonenmagazine.com',)

    def resolve_registration_url(self, url: str) -> UrlResolution:
        from urllib.parse import urlsplit
        if urlsplit(url).query not in ("",):
            return UrlResolution(input_url=url, blockers=("Unsupported metadata or URL; use the canonical Discovery entry and confirm manually",))
        parts = parse_magapoke_episode_url(url)
        if parts is None:
            return UrlResolution(input_url=url, blockers=("Unsupported metadata or URL; use the canonical Discovery entry and confirm manually",))
        return resolved_url(url, canonical_magapoke_episode_url(parts), f"magapoke-title:{parts.title_id}")

    async def observe_registration_metadata(self, page, resolution):
        from screenshot_crawler.registration.observation import (
            ObservationRejected,
            ObservationUnavailable,
            observation_failure,
            observed_title,
            registration_document,
            require_canonical,
        )
        try:
            async with registration_document(page, resolution.discovery_url):
                await require_canonical(page, resolution.discovery_url)
                titles = await page.locator('h1.p-episode__comic-ttl').all_text_contents()
                if len(titles) != 1 or not titles[0].strip():
                    raise ObservationUnavailable("マガポケの作品名が一意に確認できません（手動確認可）")
                title = " ".join(titles[0].split())
                meta = await page.locator('meta[property="og:title"]').evaluate_all(
                    "nodes => nodes.map(node => node.content)")
                if len(meta) == 1 and not " ".join(meta[0].split()).startswith(title + " | "):
                    raise ObservationRejected("マガポケの作品名とmetadataが一致しません")
                result = observed_title(resolution, title, page.url)
            return result
        except ObservationUnavailable as exc:
            return observation_failure(resolution, exc)

    supports_bounded_discovery = True
    supports_exclusion_only_scope = True
    supports_exclusion_replay = True
    _EXCLUSION_PREVIEW_TTL_SECONDS = 30.0

    async def iter_records(
        self,
        page: Page,
        target: WatchlistTarget,
        mode: DiscoveryMode,
    ) -> AsyncIterator[DiscoveredRecord]:
        self.reset_complete_listing_inventory()
        if mode == "incremental" and target.discovery_scope is None:
            self._exclusion_preview_cache = None
            async for record in self._iter_incremental_records(page, target):
                yield record
            return

        cached = getattr(self, "_exclusion_preview_cache", None)
        cache_key = self._exclusion_cache_key(page, target)
        if (
            cached is not None
            and cached["key"] == cache_key
            and monotonic() <= cached["expires_at"]
        ):
            target_parts, all_records = cached["target_parts"], cached["records"]
            self._exclusion_preview_cache = None
        else:
            self._exclusion_preview_cache = None
            target_parts, _canonical_title, all_records = await self._load_complete_records(
                page, target
            )
        records = all_records
        if target.discovery_scope is not None:
            records = self._with_positions(records)
            records = self._apply_discovery_scope(
                records,
                target_parts,
                target.discovery_scope,
            )
        if mode == "full":
            self.capture_complete_listing_inventory(
                target=target,
                all_records=all_records,
                selected_records=records,
                listing_identity=f"magapoke-title:{target_parts.title_id}",
            )

        for record in records:
            yield record

    async def preview_complete_listing(
        self, page: Page, target: WatchlistTarget
    ) -> ListingPreview:
        """Read every visible Magapoke episode without invoking Catalog logic."""

        self._exclusion_preview_cache = None
        return await self._preview_complete_listing(page, target, cache_for_exclusion=False)

    async def prepare_exclusion_preview(
        self, page: Page, target: WatchlistTarget
    ) -> ListingPreview:
        """Bind one complete listing for the immediately following Discovery."""

        return await self._preview_complete_listing(page, target, cache_for_exclusion=True)

    async def _preview_complete_listing(
        self, page: Page, target: WatchlistTarget, *, cache_for_exclusion: bool
    ) -> ListingPreview:

        target_parts, _canonical_title, records = await self._load_complete_records(
            page, target
        )
        listing_identity = f"magapoke-title:{target_parts.title_id}"
        positioned = self._with_positions(records)
        rows = tuple(
            ListingRow(
                external_id=record.source.external_id,
                url=record.source.url,
                site_position=record.source.global_display_position or 0,
                display_title=record.item.order_label or "",
                access_observation=record.source.access_mode,
                listing_identity=listing_identity,
            )
            for record in positioned
        )
        if any(row.site_position < 1 for row in rows):
            raise DiscoveryIncompleteError(
                "Magapoke complete listing has no authoritative positions"
            )
        if cache_for_exclusion:
            self._exclusion_preview_cache = {
                "key": self._exclusion_cache_key(page, target),
                "target_parts": target_parts,
                "records": records,
                "expires_at": monotonic() + self._EXCLUSION_PREVIEW_TTL_SECONDS,
            }
        return ListingPreview(
            site=target.site,
            target_key=target.key,
            target_url=target.url,
            listing_identity=listing_identity,
            rows=rows,
            complete=True,
            observed_at=datetime.now(UTC),
            digest=listing_digest(listing_identity, rows),
        )

    @staticmethod
    def _exclusion_cache_key(page: Page, target: WatchlistTarget) -> tuple[object, ...]:
        scope = target.discovery_scope
        return (
            id(page),
            target.site,
            target.key,
            target.work_key,
            target.url,
            None if scope is None else scope.from_url,
            None if scope is None else scope.through_url,
            () if scope is None else tuple(sorted(scope.excluded_external_ids)),
        )

    async def _open_listing(
        self, page: Page, target: WatchlistTarget
    ) -> tuple[MagapokeEpisodeParts, Locator, str]:
        target_parts = parse_magapoke_episode_url(target.url)
        if target_parts is None:
            raise DiscoveryIncompleteError(
                "Watchlist target must be an HTTPS Magapoke episode URL"
            )
        await page.goto(target.url, wait_until="domcontentloaded", timeout=WAIT_TIMEOUT_MS)
        listing = await self._wait_for_episode_list(page)
        return target_parts, listing, await self._work_title(page)

    async def _load_complete_records(
        self, page: Page, target: WatchlistTarget
    ) -> tuple[MagapokeEpisodeParts, str, list[DiscoveredRecord]]:
        try:
            target_parts, listing, canonical_title = await self._open_listing(page, target)
            async for _ in self._episode_list_stages(page, listing, target_parts):
                pass
            records = await self._parse_records(listing, page.url, target_parts, canonical_title)
        except (PlaywrightError, TimeoutError) as exc:
            raise DiscoveryIncompleteError(
                "Magapoke episode listing did not load or advance"
            ) from exc
        return target_parts, canonical_title, records

    async def _iter_incremental_records(
        self, page: Page, target: WatchlistTarget
    ) -> AsyncIterator[DiscoveredRecord]:
        try:
            target_parts, listing, canonical_title = await self._open_listing(page, target)
            page_url = page.url
            emitted: tuple[str, ...] = ()
            async for button in self._episode_list_stages(page, listing, target_parts):
                rows = await self._row_locators(listing)
                prefix_size = (
                    len(rows) if button is None else await self._latest_prefix_size(button)
                )
                if prefix_size == 0:
                    continue
                identities = await self._identity_signature(
                    listing, page_url, target_parts, limit=prefix_size
                )
                if (
                    prefix_size > len(rows)
                    or len(identities) != prefix_size
                    or identities[:len(emitted)] != emitted
                ):
                    raise DiscoveryIncompleteError("Magapoke latest episode prefix changed")
                for index in range(len(emitted), prefix_size):
                    row = rows[index]
                    parts = await self._row_parts(row, page_url, target_parts)
                    if parts.episode_id != identities[index]:
                        raise DiscoveryIncompleteError("Magapoke latest episode prefix changed")
                    yield await self._parse_record(row, parts, canonical_title)
                emitted = identities
        except (PlaywrightError, TimeoutError) as exc:
            raise DiscoveryIncompleteError(
                "Magapoke episode listing did not load or advance"
            ) from exc

    @staticmethod
    async def _latest_prefix_size(button: Locator) -> int:
        """Only the list immediately before the expansion control is contiguous."""

        return await button.evaluate(
            """(button, selectors) => {
                const more = button.parentElement;
                const prefix = more?.previousElementSibling;
                const tail = more?.nextElementSibling;
                if (!more?.matches('.p-episode__more') ||
                    !more.parentElement?.matches(selectors.section) ||
                    !prefix?.matches(selectors.list) || !tail?.matches(selectors.list)) return 0;
                const before = [...prefix.querySelectorAll(selectors.row)];
                const rows = [...more.parentElement.querySelectorAll(selectors.row)];
                if (!tail.querySelector(selectors.row) ||
                    !before.every((row, index) => row === rows[index])) return 0;
                return before.length;
            }""",
            {
                "section": EPISODE_SECTION_SELECTOR,
                "list": EPISODE_LIST_SELECTOR,
                "row": EPISODE_ITEM_SELECTOR,
            },
        )

    @staticmethod
    def _with_positions(records: list[DiscoveredRecord]) -> list[DiscoveredRecord]:
        return [
            replace(
                record,
                source=replace(
                    record.source,
                    global_display_position=len(records) - index,
                ),
            )
            for index, record in enumerate(records)
        ]

    @staticmethod
    def _apply_discovery_scope(
        records: list[DiscoveredRecord],
        target_parts: MagapokeEpisodeParts,
        scope: DiscoveryScope,
    ) -> list[DiscoveredRecord]:
        """Select an inclusive range in the already-parsed listing order."""

        boundary_indices: dict[str, int] = {}
        record_indices = {
            record.source.external_id: index for index, record in enumerate(records)
        }
        for boundary_name, boundary_url in (
            ("from", scope.from_url),
            ("through", scope.through_url),
        ):
            if boundary_url is None:
                continue
            boundary_parts = parse_magapoke_episode_url(boundary_url)
            if boundary_parts is None:
                raise DiscoveryIncompleteError(
                    f"Magapoke bounded Discovery {boundary_name} boundary URL is invalid"
                )
            if boundary_parts.title_id != target_parts.title_id:
                raise DiscoveryIncompleteError(
                    "Magapoke bounded Discovery "
                    f"{boundary_name} boundary belongs to a different title_id"
                )
            try:
                boundary_indices[boundary_name] = record_indices[boundary_parts.episode_id]
            except KeyError as exc:
                raise DiscoveryIncompleteError(
                    f"Magapoke bounded Discovery {boundary_name} boundary was not found"
                ) from exc

        from_index = boundary_indices.get("from", 0)
        through_index = boundary_indices.get("through", len(records) - 1)
        if from_index > through_index:
            raise DiscoveryIncompleteError(
                "Magapoke bounded Discovery boundaries are reversed"
            )
        selected = records[from_index : through_index + 1]
        excluded = set(scope.excluded_external_ids)
        return [record for record in selected if record.source.external_id not in excluded]

    async def _wait_for_episode_list(self, page: Page) -> Locator:
        elapsed = 0
        while elapsed < WAIT_TIMEOUT_MS:
            listing = await self._find_episode_list(page)
            if listing is not None:
                return listing
            await page.wait_for_timeout(POLL_INTERVAL_MS)
            elapsed += POLL_INTERVAL_MS
        raise DiscoveryIncompleteError("Magapoke episode-list scope was not found")

    async def _find_episode_list(self, page: Page) -> Locator | None:
        sections = page.locator(EPISODE_SECTION_SELECTOR)
        matches: list[Locator] = []
        for index in range(await sections.count()):
            section = sections.nth(index)
            if not await section.is_visible():
                continue
            item_lists = section.locator(
                f"{EPISODE_LIST_SELECTOR} {EPISODE_ITEMS_SELECTOR}"
            )
            if await item_lists.count():
                matches.append(section)

        if len(matches) > 1:
            raise DiscoveryIncompleteError(
                "Magapoke episode-list section is not unambiguous"
            )
        if not matches:
            return None

        listing = matches[0]
        list_containers = listing.locator(EPISODE_LIST_SELECTOR)
        item_lists = listing.locator(EPISODE_ITEMS_SELECTOR)
        if await list_containers.count() == 0:
            raise DiscoveryIncompleteError("Magapoke episode-list scope is not visible")
        for index in range(await list_containers.count()):
            if not await list_containers.nth(index).is_visible():
                raise DiscoveryIncompleteError("Magapoke episode-list scope is not visible")
        if await item_lists.count() == 0:
            raise DiscoveryIncompleteError("Magapoke episode items are not identifiable")
        return listing

    async def _work_title(self, page: Page) -> str:
        titles = page.locator(WORK_TITLE_SELECTOR)
        visible: list[str] = []
        for index in range(await titles.count()):
            title = titles.nth(index)
            if await title.is_visible():
                text = _clean_text(await title.inner_text())
                if text:
                    visible.append(text)
        if len(visible) != 1:
            raise DiscoveryIncompleteError("Magapoke work title is not unambiguous")
        return visible[0]

    async def _row_locators(self, listing: Locator) -> list[Locator]:
        items = listing.locator(EPISODE_ROW_SELECTOR)
        rows = listing.locator(EPISODE_ITEM_SELECTOR)
        item_count = await items.count()
        row_count = await rows.count()
        if item_count == 0 or item_count != row_count:
            raise DiscoveryIncompleteError(
                "Magapoke episode list contains an invalid row structure"
            )
        return [rows.nth(index) for index in range(row_count)]

    async def _row_parts(
        self,
        row: Locator,
        page_url: str,
        target_parts: MagapokeEpisodeParts,
    ) -> MagapokeEpisodeParts:
        return self._parse_row_href(await row.get_attribute("href"), page_url, target_parts)

    @staticmethod
    def _parse_row_href(
        href: str | None,
        page_url: str,
        target_parts: MagapokeEpisodeParts,
    ) -> MagapokeEpisodeParts:
        if not href:
            raise DiscoveryIncompleteError("Magapoke episode row has no href")
        parts = parse_magapoke_episode_url(urljoin(page_url, href))
        if parts is None:
            raise DiscoveryIncompleteError("Magapoke episode row has an invalid href")
        if parts.title_id != target_parts.title_id:
            raise DiscoveryIncompleteError(
                "Magapoke episode list contains a different title_id"
            )
        return parts

    async def _identity_signature(
        self,
        listing: Locator,
        page_url: str,
        target_parts: MagapokeEpisodeParts,
        *,
        limit: int | None = None,
    ) -> tuple[str, ...]:
        hrefs = await listing.evaluate(
            """(section, {itemSelector, linkSelector, limit}) => {
                const items = section.querySelectorAll(itemSelector);
                const rows = [...section.querySelectorAll(linkSelector)];
                if (items.length === 0 || items.length !== rows.length) return null;
                return rows.slice(0, limit ?? rows.length).map(row => row.getAttribute('href'));
            }""",
            {"itemSelector": EPISODE_ROW_SELECTOR, "linkSelector": EPISODE_ITEM_SELECTOR,
             "limit": limit},
        )
        if hrefs is None:
            raise DiscoveryIncompleteError("Magapoke episode list contains an invalid row structure")
        identities = tuple(
            self._parse_row_href(href, page_url, target_parts).episode_id for href in hrefs
        )
        if len(set(identities)) != len(identities):
            raise DiscoveryIncompleteError("Magapoke episode list contains duplicate episode_id")
        return identities

    async def _visible_more_button(self, section: Locator) -> Locator | None:
        buttons = section.locator(MORE_BUTTON_SELECTOR)
        visible: list[Locator] = []
        for index in range(await buttons.count()):
            button = buttons.nth(index)
            if await button.is_visible():
                visible.append(button)
        if len(visible) > 1:
            raise DiscoveryIncompleteError(
                "Magapoke episode-list expand control is ambiguous"
            )
        return visible[0] if visible else None

    async def _wait_for_progress(
        self,
        page: Page,
        listing: Locator,
        page_url: str,
        target_parts: MagapokeEpisodeParts,
        previous: tuple[str, ...],
    ) -> tuple[str, ...]:
        elapsed = 0
        previous_set = set(previous)
        while elapsed < WAIT_TIMEOUT_MS:
            if page.url != page_url:
                raise DiscoveryIncompleteError("Magapoke episode-list expansion changed the page URL")
            current = await self._identity_signature(listing, page_url, target_parts)
            if len(current) > len(previous) and previous_set.issubset(current):
                return current
            await page.wait_for_timeout(POLL_INTERVAL_MS)
            elapsed += POLL_INTERVAL_MS
        raise DiscoveryIncompleteError(
            "Magapoke episode-list expansion did not add new episode identities"
        )

    async def _episode_list_stages(
        self,
        page: Page,
        listing: Locator,
        target_parts: MagapokeEpisodeParts,
    ) -> AsyncIterator[Locator | None]:
        """Expose the current listing before activating the next expansion."""

        page_url = page.url
        for attempt in range(MAX_EXPAND_ATTEMPTS):
            button = await self._visible_more_button(listing)
            yield button
            if button is None:
                return
            if attempt == MAX_EXPAND_ATTEMPTS - 1:
                raise DiscoveryIncompleteError(
                    "Magapoke episode-list expansion exceeded its attempt bound"
                )
            if page.url != page_url:
                raise DiscoveryIncompleteError("Magapoke episode-list expansion changed the page URL")
            previous = await self._identity_signature(listing, page_url, target_parts)
            if await button.is_disabled() or await button.get_attribute("aria-disabled") == "true":
                raise DiscoveryIncompleteError("Magapoke episode-list expand control is disabled")
            if not await button.is_visible() or _clean_text(await button.inner_text()) != "もっと見る":
                raise DiscoveryIncompleteError("Magapoke episode-list expand control changed")
            # Use native keyboard activation to avoid pointer clicks on moving ad frames.
            await button.press("Enter", timeout=WAIT_TIMEOUT_MS)
            await self._wait_for_progress(
                page,
                listing,
                page_url,
                target_parts,
                previous,
            )
        raise DiscoveryIncompleteError("Magapoke episode-list expansion did not terminate")

    async def _parse_records(
        self,
        listing: Locator,
        page_url: str,
        target_parts: MagapokeEpisodeParts,
        canonical_title: str,
    ) -> list[DiscoveredRecord]:
        rows = await self._row_locators(listing)
        records: list[DiscoveredRecord] = []
        seen_ids: set[str] = set()
        for row in rows:
            parts = await self._row_parts(row, page_url, target_parts)
            if parts.episode_id in seen_ids:
                raise DiscoveryIncompleteError(
                    "Magapoke episode list contains duplicate episode_id"
                )
            seen_ids.add(parts.episode_id)
            records.append(await self._parse_record(row, parts, canonical_title))
        return records

    @staticmethod
    async def _parse_record(
        row: Locator, parts: MagapokeEpisodeParts, canonical_title: str
    ) -> DiscoveredRecord:
        titles = row.locator(EPISODE_TITLE_SELECTOR)
        if await titles.count() != 1 or not await titles.first.is_visible():
            raise DiscoveryIncompleteError("Magapoke episode row title is missing")
        order_label = _clean_text(await titles.first.inner_text())
        if not order_label:
            raise DiscoveryIncompleteError("Magapoke episode row title is empty")

        date_elements = row.locator(PUBLISHED_DATE_SELECTOR)
        published_at = None
        if await date_elements.count() == 1 and await date_elements.first.is_visible():
            published_at = parse_magapoke_published_at(await date_elements.first.inner_text())

        icons = row.locator(".c-episode-item__ico")
        icon_classes = [
            await icons.nth(index).get_attribute("class")
            for index in range(await icons.count())
        ]
        access_mode = map_magapoke_access_mode(icon_classes)
        access_granted_until = None
        if any(
            "c-episode-item__ico--renting" in (classes or "").split()
            for classes in icon_classes
        ):
            rental_text = None
            renting_text = row.locator(RENTING_TEXT_SELECTOR)
            if await renting_text.count() == 1:
                rental_text = await renting_text.first.inner_text()
            else:
                label_text = row.locator(RENTING_LABEL_SELECTOR)
                if await label_text.count() == 1:
                    rental_text = await label_text.first.inner_text()
            access_granted_until = magapoke_rental_grant_until(
                rental_text, observed_at=datetime.now(UTC)
            )
        return DiscoveredRecord(
            item=DiscoveredItem(
                canonical_title=canonical_title,
                author=None,
                genre="漫画",
                kind="episode",
                order_key=None,
                order_label=order_label,
            ),
            source=DiscoveredSource(
                external_id=parts.episode_id,
                url=canonical_magapoke_episode_url(parts),
                access_mode=access_mode,
                free_until=None,
                published_at=published_at,
                access_granted_until=access_granted_until,
                available=True,
            ),
        )
