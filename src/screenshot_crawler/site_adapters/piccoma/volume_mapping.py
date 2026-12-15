"""Piccoma's public episode ranges and same-product numbered volume list."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from itertools import pairwise
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.registration.observation import ObservationUnavailable, require_canonical
from screenshot_crawler.volume_reference import ReferenceBook, ReferenceEpisode, ReferenceRange

from .discovery import (
    ALLOWED_HOSTS,
    LISTING_SELECTOR,
    ROW_SELECTOR,
    TITLE_SELECTOR,
    TOTAL_EPISODES,
    _read_listing_rows,
    _validated_listing_rows,
    parse_piccoma_viewer_url,
)

ORIGIN = "https://piccoma.com"
PRODUCT = re.compile(r"/web/product/([1-9][0-9]*)(/episodes)?/?\Z")
_VOLUME_COUNT = re.compile(r"全\s*([0-9]+)\s*巻")
_VOLUME_SELECTOR = "#js_volumeList"
_MAX_VOLUMES = 2_000
_AUTHOR_TITLE_SEPARATOR = "｜無料漫画（まんが）ならピッコマ｜"
# Extra text in the volume cards of these specific Piccoma editions.
_VOLUME_AFFIXES = {
    ("4922", "NOT LIVES"): ("-ノットライヴス-", ""),
    ("5449", "タブー・タトゥー"): ("TABOO TATTOO ", ""),
    ("132445", "偽聖女クソオブザイヤー"): ("", " 理想の聖女? 残念、偽聖女でした!"),
}
_GAKKOU_SUPPLEMENT = "がっこうぐらし!~おたより~"
_MONKEY_TURN_LENGTHS = (9, 13, 12) + (13,) * 27
# Public listing IDs, labels and thumbnail keys at both ends of the verified
# ranges and on all 30 numbered book cards. See the finalization runbook.
_MONKEY_TURN_EVIDENCE = "d2801bc20b2b29d85b2f841a5e3b29a49f0ee0cf252a9529e8f119fa894d0b94"


@dataclass(frozen=True, slots=True)
class PiccomaReference:
    product: str
    title: str
    author: str | None
    observed_at: str
    episodes: tuple[ReferenceEpisode, ...]
    books: tuple[ReferenceBook, ...]
    ranges: tuple[ReferenceRange, ...]
    issues: tuple[str, ...]
    evidence_digest: str

    @property
    def site(self) -> str:
        return "piccoma"

    @property
    def url(self) -> str:
        return f"{ORIGIN}/web/product/{self.product}/episodes"

    @property
    def unmapped_books(self) -> tuple[ReferenceBook, ...]:
        if self.issues or not self.ranges:
            return ()
        mapped = {area.volume for area in self.ranges}
        return tuple(book for book in self.books if book.number not in mapped)

    @property
    def notices(self) -> tuple[str, ...]:
        return tuple(
            f"第{book.number}巻: 話一覧で巻区間を確認できないため、自動照合の対象外です。"
            for book in self.unmapped_books
        )

    def to_dict(self) -> dict:
        return {**asdict(self), "url": self.url, "notices": list(self.notices)}


def product_id(value: str) -> str | None:
    value = value.strip()
    if re.fullmatch(r"[1-9][0-9]{0,14}", value):
        return value
    viewer = parse_piccoma_viewer_url(value)
    if viewer is not None:
        return viewer.product_id
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    match = PRODUCT.fullmatch(parts.path)
    if (
        not match or parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS
        or parts.username is not None or parts.password is not None or port not in {443, None}
        or parts.fragment
    ):
        return None
    allowed = {"", "etype=E", "etype=V"} if match[2] else {"", "etype=episode", "etype=volume"}
    return match[1] if parts.query in allowed else None


def normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split())


def _volume_number(label: str, title: str, *, product: str | None = None) -> int | None:
    label, title = normalized(label), normalized(title)
    suffixed = label.startswith(title) and label != title
    if suffixed:
        label = label[len(title):].lstrip()
        # This explicit label identifies the standard volume, as observed on
        # product 13590's ordinary listing alongside separately sold editions.
        label = label.removeprefix("【通常版】").lstrip()
        if affixes := _VOLUME_AFFIXES.get((product, title)):
            prefix, suffix = affixes
            label = label.removeprefix(prefix).removesuffix(suffix).strip()
    match = re.fullmatch(r"第\s*([0-9]{1,5})\s*巻|([0-9]{1,5})\s*巻", label)
    if match is None and suffixed:
        match = re.fullmatch(r"\(([0-9]{1,5})\)|([0-9]{1,5})", label)
    if match is None:
        return None
    return int(next(group for group in match.groups() if group)) or None


def _cover_key(url: str | None) -> str | None:
    if not url:
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if (
        parts.hostname != "piccoma.kakaocdn.net" or not parts.path.startswith("/dn/")
        or parts.scheme not in {"", "https"} or parts.username is not None
    ):
        return None
    return hashlib.sha256(parts.path.encode()).hexdigest()


def resolve_ranges(
    episodes: tuple[ReferenceEpisode, ...], books: tuple[ReferenceBook, ...],
    *, product: str | None = None, title: str | None = None,
) -> tuple[tuple[ReferenceRange, ...], tuple[str, ...]]:
    """Pair complete oldest-first groups with the same-product numbered books."""
    expected = tuple(range(1, len(books) + 1))
    if (product == "15876" and len(books) == 13
            and normalized(books[-1].label) == _GAKKOU_SUPPLEMENT):
        expected = (*expected[:-1], None)
    if not books or tuple(book.number for book in books) != expected:
        return (), ("巻一覧で連続した実巻番号を確認できません。版と巻番号を確認してください。",)
    if len({book.cover for book in books if book.cover}) != len(books):
        return (), ("巻表紙が欠落または重複しています。",)
    if (product == "6913" and normalized(title or "") == "モンキーターン"
            and not any(episode.first or episode.last for episode in episodes)):
        groups = _monkey_turn_groups(episodes, books)
        if not groups:
            return (), ("モンキーターンの巻内の話番号と全30巻の構成が一致しません。",)
    else:
        groups = _marked_groups(episodes)
        if (not groups or len(groups) > len(books) or groups[0][0].position != 1
                or len(groups) < len(books) and (
                    any(book.number is None for book in books)
                    or groups[-1][1] != episodes[-1]
                )):
            return (), ("全巻に対応する話一覧の開始・終了標識がそろっていません。",)
    if any(current[0].position != previous[1].position + 1
           for previous, current in pairwise(groups)):
        return (), ("巻区間の間に標識のない話があります。",)
    if any(not first.cover or not last.cover for first, last in groups):
        return (), ("巻区間の先頭か末尾にサムネイルがありません。",)
    cover_volumes = {book.cover: book.external_id for book in books}
    ranges = []
    for book, (first, last) in zip(books[:len(groups)], groups, strict=True):
        group = episodes[first.position - 1:last.position]
        if any(episode.cover in cover_volumes and cover_volumes[episode.cover] != book.external_id
               for episode in group):
            return (), ("表紙IDと巻区間の並びが矛盾しています。",)
        ranges.append(ReferenceRange(book.number, first, last, book.label if book.number is None else None))
    issues = ("最終巻の収録末尾より後に話があります。",) if groups[-1][1] != episodes[-1] else ()
    return tuple(ranges), issues


def _marked_groups(
    episodes: tuple[ReferenceEpisode, ...],
) -> list[tuple[ReferenceEpisode, ReferenceEpisode]]:
    groups = []
    start = None
    for episode in episodes:
        if episode.first:
            if start is not None:
                return []
            start = episode
        if episode.last:
            if start is None:
                return []
            groups.append((start, episode))
            start = None
    return groups if start is None else []


def _monkey_turn_groups(
    episodes: tuple[ReferenceEpisode, ...], books: tuple[ReferenceBook, ...],
) -> list[tuple[ReferenceEpisode, ReferenceEpisode]]:
    """Check the per-volume TURN numbering of the verified 30-book listing."""
    if len(books) != len(_MONKEY_TURN_LENGTHS) or len(episodes) != sum(_MONKEY_TURN_LENGTHS):
        return []
    groups = []
    offset = 0
    for length in _MONKEY_TURN_LENGTHS:
        group = episodes[offset:offset + length]
        for turn, episode in enumerate(group, 1):
            position = offset + turn
            token = "FINAL TURN" if position == len(episodes) else f"TURN{turn}"
            if (episode.position != position or not episode.cover
                    or not normalized(episode.title).startswith(token + " ")):
                return []
        groups.append((group[0], group[-1]))
        offset += length
    return groups if _monkey_turn_evidence(groups, books) == _MONKEY_TURN_EVIDENCE else []


def _monkey_turn_evidence(
    groups: list[tuple[ReferenceEpisode, ReferenceEpisode]], books: tuple[ReferenceBook, ...],
) -> str:
    records = [
        [
            (start.external_id, start.cover, normalized(start.title)),
            (end.external_id, end.cover, normalized(end.title)),
            (book.external_id, book.cover, normalized(book.label)),
        ]
        for (start, end), book in zip(groups, books, strict=True)
    ]
    return hashlib.sha256(
        json.dumps(records, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


async def _header(page: Page) -> tuple[str, str | None, str]:
    names = [value.strip() for value in await page.locator(TITLE_SELECTOR).all_text_contents()]
    if len(names) != 1 or not names[0] or await page.locator("#js_contentBody").count() != 1:
        raise DiscoveryIncompleteError("ピッコマの作品名を確認できません")
    og = await page.locator('meta[property="og:title"]').evaluate_all(
        "elements => elements.map(element => element.content)"
    )
    author = None
    if len(og) == 1:
        title, sep, people = og[0].partition(_AUTHOR_TITLE_SEPARATOR)
        if sep and normalized(title) == normalized(names[0]) and people.strip():
            author = people.strip()
    return names[0], author, await page.locator("#js_contentBody").inner_text()


async def read_episode_document(page: Page, product: str) -> tuple[
    str, str | None, tuple[ReferenceEpisode, ...],
]:
    title, author, header = await _header(page)
    listing = page.locator(LISTING_SELECTOR)
    if await listing.count() != 1:
        raise DiscoveryIncompleteError("ピッコマの全話一覧を確認できません")
    classes = (await listing.get_attribute("class") or "").split()
    counts = list(TOTAL_EPISODES.finditer(header))
    if "PCM-list_asc" not in classes or "PCM-list_desc" in classes or len(counts) != 1:
        raise DiscoveryIncompleteError("ピッコマの話数または古い順の表示を確認できません")
    parsed = _validated_listing_rows(
        await _read_listing_rows(page), product, int(counts[0]["count"]), datetime.now(UTC),
    )
    markers = await page.locator(ROW_SELECTOR).evaluate_all(
        """rows => rows.map(a => {
          const cover = a.querySelector('.PCM-epList_thum img');
          return [a.dataset.episode_id,
            a.parentElement.classList.contains('PCM-epList_thum_volumeFirst'),
            a.parentElement.classList.contains('PCM-epList_thum_volumeLast'),
            cover?.getAttribute('data-original') || cover?.getAttribute('src') || null];
        })"""
    )
    if [entry[0] for entry in markers] != [row.identity.episode_id for row in parsed]:
        raise DiscoveryIncompleteError("読み取り中に話一覧が変わりました")
    return title, author, tuple(
        ReferenceEpisode(row.identity.external_id, row.title, row.dom_index + 1,
                         first, last, _cover_key(cover))
        for row, (_, first, last, cover) in zip(parsed, markers, strict=True)
    )


async def read_volume_document(page: Page, product: str) -> tuple[str, tuple[ReferenceBook, ...]]:
    title, _, header = await _header(page)
    counts = _VOLUME_COUNT.findall(header)
    listing = page.locator(_VOLUME_SELECTOR)
    if await listing.count() != 1 or len(counts) != 1:
        raise DiscoveryIncompleteError("ピッコマの全巻一覧を確認できません")
    declared = int(counts[0])
    if not 1 <= declared <= _MAX_VOLUMES or await listing.locator(":scope > *").count() != declared:
        raise DiscoveryIncompleteError("表示巻数と巻一覧の件数が一致しません")
    rows = await listing.locator(":scope > *").evaluate_all(
        """rows => rows.map(row => {
          const titles = row.querySelectorAll('.PCM-prdVol_title');
          const books = row.querySelectorAll('.PCM-prdVol_buyBtn[data-product_id][data-episode_id]');
          const cover = row.querySelector('.PCM-prdVol_cvrImg img');
          return [titles.length === 1 ? titles[0].textContent.trim() : null,
            books.length === 1 ? books[0].dataset.product_id : null,
            books.length === 1 ? books[0].dataset.episode_id : null,
            cover?.getAttribute('data-original') || cover?.getAttribute('src') || null];
        })"""
    )
    if (len(rows) != declared or any(not label or owner != product or not key or not key.isdigit()
                                     for label, owner, key, _ in rows)
            or len({key for _, _, key, _ in rows}) != declared):
        raise DiscoveryIncompleteError("巻一覧の所属または巻IDを確認できません")
    return title, tuple(
        ReferenceBook(f"{product}:{key}", label, _volume_number(label, title, product=product),
                      _cover_key(cover))
        for label, _, key, cover in rows
    )


async def observe_episodes(page: Page, product: str):
    url = f"{ORIGIN}/web/product/{product}/episodes"
    async with _public_listing(page, url):
        return await read_episode_document(page, product)


async def observe_volumes(page: Page, product: str):
    url = f"{ORIGIN}/web/product/{product}/episodes?etype=V"
    async with _public_listing(page, url):
        return await read_volume_document(page, product)


@asynccontextmanager
async def _public_listing(page: Page, url: str):
    """Allow only the dedicated Page's single public listing navigation."""
    requested = False

    async def restrict(route):
        nonlocal requested
        request = route.request
        if (not requested and request.is_navigation_request() and request.url == url
                and request.method == "GET" and request.redirected_from is None):
            requested = True
            await route.continue_()
        else:
            await route.abort()

    await page.route("**/*", restrict)
    try:
        response = await page.goto(url, wait_until="domcontentloaded", timeout=15_000)
        if response is None or not response.ok or response.from_service_worker or page.url != url:
            raise ObservationUnavailable("ピッコマの公開一覧に接続できません")
        await require_canonical(page, url)
        yield
        if page.url != url:
            raise ObservationUnavailable("公開一覧を読み取り中に作品URLが変わりました")
    except PlaywrightError as exc:
        raise ObservationUnavailable("ピッコマの公開一覧を読み込めません") from exc


def make_reference(product: str, episode_document, volume_document) -> PiccomaReference:
    title, author, episodes = episode_document
    volume_title, books = volume_document
    if normalized(title) != normalized(volume_title):
        raise DiscoveryIncompleteError("話一覧と巻一覧の作品名が一致しません")
    ranges, issues = resolve_ranges(episodes, books, product=product, title=title)
    content = json.dumps([asdict(row) for row in (*episodes, *books)], ensure_ascii=False)
    return PiccomaReference(
        product, title, author, datetime.now(UTC).isoformat(), episodes, books, ranges, issues,
        hashlib.sha256(content.encode("utf-8")).hexdigest(),
    )
