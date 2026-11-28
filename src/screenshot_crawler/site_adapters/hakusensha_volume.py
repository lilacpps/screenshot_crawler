"""Read episode-to-book markers from the two Hakusensha public series lists."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from screenshot_crawler.site_adapters.volume_document import public_volume_document
from screenshot_crawler.volume_reference import ReferenceBook, native_reference

SITES = {
    "younganimal": ("younganimal.com", "ヤングアニマルWeb"),
    "hanayume": ("hanayume.com", "花とゆめ＋"),
}
_SERIES = re.compile(r"/series/([a-f0-9]{13})(?:/[1-9][0-9]*)?")
_EPISODE = re.compile(r"/episodes/([a-f0-9]{13})")
_STORE = re.compile(r"/store_items/([0-9]+)")
_VOLUME = re.compile(r"([1-9][0-9]{0,2})巻")
_MAX_PAGES = 40


def parse_series_url(site: str, value: str) -> str | None:
    url = urlsplit(value)
    match = _SERIES.fullmatch(url.path)
    if url.scheme == "https" and url.netloc == SITES[site][0] and not url.query and not url.fragment and match:
        return match[1]
    return None


def series_url(site: str, work_id: str) -> str:
    return f"https://{SITES[site][0]}/series/{work_id}"


async def _listing(page, url: str) -> dict:
    async with public_volume_document(page, url):
        return await page.evaluate("""() => {
            const listings = document.querySelectorAll('.series-eplist[data-e2e="epList"]');
            const heads = document.querySelectorAll('.series-h-title');
            if (listings.length !== 1 || heads.length !== 1) return {};
            const title = heads[0].cloneNode(true);
            title.querySelectorAll('.g-hidden').forEach(node => node.remove());
            const clean = node => node?.textContent.replace(/\\s+/g, ' ').trim() || '';
            const root = listings[0];
            const main = root.closest('.series-eplist-main');
            const rows = [...root.querySelectorAll('.series-eplist-item, .series-eplist-store-item')];
            return {
                title: clean(title) || title.querySelector('img')?.alt || '',
                authors: [...new Set([...document.querySelectorAll('.series-h .g-author')]
                    .map(clean).filter(Boolean))],
                links: [...(main?.querySelectorAll('.series-sort-link') || [])]
                    .map(a => [clean(a), a.getAttribute('href')]),
                rows: rows.map(row => {
                    const ep = row.classList.contains('series-eplist-item');
                    const markers = row.querySelectorAll('a.series-eplist-store-item-link');
                    const links = [...row.querySelectorAll('a[href]')].filter(a =>
                        a.getAttribute('href')?.startsWith('/episodes/'));
                    return {
                        kind: ep ? 'episode' : row.classList.contains('series-eplist-store-item') ? 'marker' : '',
                        episode: ep && links.length === 1 ? links[0].getAttribute('href') : '',
                        title: clean(row.querySelector('.series-eplist-item-h-text')),
                        start: row.classList.contains('mode-store-item-start'),
                        book: markers.length === 1 ? markers[0].getAttribute('href') : '',
                        volume: markers.length === 1 ? clean(markers[0]) : '',
                        markerCount: markers.length,
                    };
                })
            };
        }""")


def _ranges(links: list, root_path: str, selected: int | None = None) -> list[tuple[int, int]]:
    result = []
    next_start = 1
    latest = ellipsis = 0
    for label, href in links:
        if label == "最新話から" and href == f"{root_path}/new":
            latest += 1
            continue
        if label == "..." and href is None:
            ellipsis += 1
            continue
        match = re.fullmatch(r"([1-9][0-9]{0,3})-([1-9][0-9]{0,3})", label)
        index = len(result) + 1
        if not match or (
            href != f"{root_path}/{index}" and not (index == selected and href == root_path)
        ):
            raise ValueError("公開一覧の話範囲リンクを確認できません")
        start, end = map(int, match.groups())
        if start != next_start or not (1 <= end - start + 1 <= 30):
            raise ValueError("公開一覧の話範囲が連続していません")
        result.append((start, end))
        next_start = end + 1
    if (not result or len(result) > _MAX_PAGES or latest != 1 or ellipsis > 1
            or any(end - start != 29 for start, end in result[:-1])):
        raise ValueError("公開一覧のページ範囲を確認できません")
    return result


def read_groups(pages: list[list[dict]], work_id: str):
    groups = []
    for rows in pages:
        if len(rows) % 2:
            raise ValueError("話と巻のマーカーが対応していません")
        for offset in range(0, len(rows), 2):
            episode, marker = rows[offset:offset + 2]
            key = _EPISODE.fullmatch(episode["episode"])
            if episode["kind"] != "episode" or marker["kind"] != "marker" or key is None:
                raise ValueError("公開一覧の話と巻の行を確認できません")
            row = (f"{work_id}:{key[1]}", episode["title"])
            book_id = _STORE.fullmatch(marker["book"])
            number = _VOLUME.fullmatch(marker["volume"])
            if episode["start"] and not marker["markerCount"] and not episode["markerCount"]:
                if not groups or groups[-1][0] is not None:
                    groups.append((None, []))
                elif offset != 0:
                    raise ValueError("巻未確定の開始マーカーが繰り返されています")
            elif episode["start"]:
                if (not book_id or not number or marker["markerCount"] != 1
                        or episode["markerCount"] != 1 or episode["book"] != marker["book"]
                        or episode["volume"] != marker["volume"]):
                    raise ValueError("巻のマーカーに巻番号と巻IDがありません")
                book = ReferenceBook(book_id[1], marker["volume"], int(number[1]), None)
                if not groups or groups[-1][0] != book:
                    groups.append((book, []))
                elif offset != 0:
                    raise ValueError("同じ巻の開始マーカーが繰り返されています")
            elif marker["markerCount"] or episode["markerCount"] or not groups:
                raise ValueError("巻の対応が不明な話があります")
            groups[-1][1].append(row)
    return groups


async def observe_series_reference(observe, site: str, work_id: str):
    url = series_url(site, work_id)
    root_path = urlsplit(url).path
    root = await observe(lambda page: _listing(page, url))
    if not root.get("title"):
        raise ValueError("公開一覧の作品名を確認できません")
    ranges = _ranges(root["links"], root_path)
    pages = []
    for index, (start, end) in enumerate(ranges, 1):
        range_url = f"{url}/{index}"
        current = await observe(lambda page, range_url=range_url: _listing(page, range_url))
        if (current.get("title") != root["title"] or current["authors"] != root["authors"]
                or _ranges(current["links"], root_path, selected=index) != ranges
                or len(current["rows"]) != 2 * (end - start + 1)):
            raise ValueError("公開一覧の話数・作品情報が一致しません")
        pages.append(current["rows"])
    groups = read_groups(pages, work_id)
    return native_reference(site, work_id, url, root["title"], " ".join(root["authors"]) or None, groups)
