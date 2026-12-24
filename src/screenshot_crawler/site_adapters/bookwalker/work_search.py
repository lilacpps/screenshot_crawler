"""Bounded public search and product-to-series metadata; never open a reader."""

import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlencode

from screenshot_crawler.registration.observation import (
    ObservationRejected,
    ObservationUnavailable,
    registration_document,
    require_canonical,
)

from .discovery import (
    clean_bookwalker_author,
    parse_bookwalker_product_url,
    parse_bookwalker_series_url,
)

MAX_CANDIDATES = 24
_CARDS = 'section.t-c-list-main .t-c-tile-card'
_EMPTY = '入力したキーワードに一致する作品が見つかりませんでした。'
_TOTAL = re.compile(r'(\d+)\s*[～~]\s*(\d+)件目/全(\d+)件')


def normalized(value: str | None) -> str:
    return ' '.join(unicodedata.normalize('NFKC', value or '').split()).casefold()


@dataclass(frozen=True, slots=True)
class WorkCandidate:
    url: str
    title: str
    author: str | None = None
    genre: str | None = None
    label: str | None = None

    @property
    def work_title(self) -> str:
        title, label = normalized(self.title), normalized(self.label)
        suffix = f'({label})'
        return title[:-len(suffix)].rstrip() if label and title.endswith(suffix) else title


@dataclass(frozen=True, slots=True)
class SearchPage:
    candidates: tuple[WorkCandidate, ...]
    complete: bool


def exact_candidate(search: SearchPage, work) -> WorkCandidate | None:
    # Unknown medium/author, partial results and edition differences need review.
    media = {'manga': 'マンガ', '漫画': 'マンガ', 'マンガ': 'マンガ', 'マンガ(漫画)': 'マンガ',
             '小説': '文芸', '文芸': '文芸', 'ライトノベル': 'ラノベ', 'ラノベ': 'ラノベ'}
    medium = media.get(normalized(work.genre))
    if not search.complete or not normalized(work.author) or medium is None:
        return None
    same_title = [candidate for candidate in search.candidates if candidate.work_title == normalized(work.title)]
    if any(not normalized(candidate.author) or not candidate.genre for candidate in same_title):
        return None
    matches = [candidate for candidate in same_title
               if normalized(candidate.author) == normalized(work.author)
               and candidate.genre == medium]
    return matches[0] if len(matches) == 1 else None


async def read_search_document(page) -> SearchPage:
    totals = await page.locator('.t-c-list-main-total').all_text_contents()
    parsed = [_TOTAL.fullmatch(unicodedata.normalize('NFKC', value).strip().replace(',', ''))
              for value in totals]
    if not parsed or any(match is None for match in parsed):
        raise ObservationUnavailable('BOOK☆WALKERの検索件数を確認できません')
    counts = {tuple(map(int, match.groups())) for match in parsed}
    if len(counts) != 1:
        raise ObservationUnavailable('BOOK☆WALKERの検索件数が一致しません')
    start, end, total = counts.pop()
    cards = page.locator(_CARDS)
    count = await cards.count()
    if (start, end, total) == (0, 0, 0) and count == 0 and await page.get_by_text(_EMPTY, exact=True).count() == 1:
        return SearchPage((), True)
    if (await page.locator('section.t-c-list-main').count() != 1
            or not 1 == start <= end <= total or count != end):
        raise ObservationUnavailable('BOOK☆WALKERの検索一覧を確認できません')
    rows = await cards.evaluate_all('''(nodes, limit) => nodes.slice(0, limit).map(e => ({
        links: Array.from(e.querySelectorAll('a.t-o-heading-book-title__link')).map(a => [a.href, a.textContent.trim()]),
        authors: Array.from(e.querySelectorAll('.t-c-tile-card__info.--author')).map(a => a.textContent.trim()),
        genres: Array.from(e.querySelectorAll('.t-o-genre-label')).map(a => a.textContent.trim()),
        labels: Array.from(e.querySelectorAll('.t-c-tile-card__info.--label')).map(a => a.textContent.trim())
    }))''', MAX_CANDIDATES)
    candidates = {}
    for row in rows:
        if len(row['links']) != 1:
            raise ObservationUnavailable('BOOK☆WALKERの検索商品のリンクが曖昧です')
        url, title = row['links'][0]
        product = parse_bookwalker_product_url(url)
        if product is None or product.url != url or not title:
            raise ObservationRejected('BOOK☆WALKERの検索商品URLを確認できません')
        author = row['authors'][0] if len(row['authors']) == 1 else ''
        author = re.sub(r'^著[：:]\s*', '', author)
        # The search card's "他" does not identify all contributors.
        author = None if author.endswith(' 他') else clean_bookwalker_author(author)
        candidate = WorkCandidate(url, title, author,
                                  row['genres'][0] if len(row['genres']) == 1 else None,
                                  row['labels'][0] if len(row['labels']) == 1 else None)
        if url in candidates:
            raise ObservationUnavailable('BOOK☆WALKERの検索商品が重複しています')
        candidates[url] = candidate
    return SearchPage(tuple(candidates.values()), count == total and count <= MAX_CANDIDATES)


async def search_works(page, title: str) -> SearchPage:
    if not title.strip() or len(title) > 350:
        raise ObservationUnavailable('BOOK☆WALKERで検索できる作品名を指定してください')
    url = 'https://bookwalker.jp/search/?' + urlencode({'word': title})
    status = None

    def response_received(response):
        nonlocal status
        request = response.request
        if request.is_navigation_request() and request.frame == page.main_frame and response.url == url:
            status = response.status

    page.on('response', response_received)
    try:
        try:
            async with registration_document(page, url):
                result = await read_search_document(page)
            return result
        except ObservationRejected:
            raise
        except ObservationUnavailable:
            # Live search serves a real zero-result document with HTTP 404.
            if status == 404 and page.url == url:
                result = await read_search_document(page)
                if result == SearchPage((), True):
                    return result
            raise
    finally:
        page.remove_listener('response', response_received)


async def candidate_series_url(page, candidate: WorkCandidate) -> str:
    product = parse_bookwalker_product_url(candidate.url)
    if product is None or product.url != candidate.url:
        raise ObservationRejected('BOOK☆WALKERの正規商品URLが必要です')
    async with registration_document(page, product.url):
        await require_canonical(page, product.url)
        # Only this product's breadcrumb, never recommendations/search history.
        urls = await page.locator('.t-c-breadcrumb a[href*="/series/"]').evaluate_all(
            'els => [...new Set(els.map(a => a.href))]')
        if len(urls) != 1:
            raise ObservationUnavailable('商品のシリーズを一意に確認できません。URLを手動入力してください')
        url = urls[0]
        series = parse_bookwalker_series_url(url)
        if series is None or url != f'https://bookwalker.jp/series/{series.series_id}/list/':
            raise ObservationRejected('商品の正規シリーズURLを確認できません')
        return url
