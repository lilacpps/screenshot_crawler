"""Find candidate works using the Piccoma public site-search form."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, replace
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from screenshot_crawler.registration.observation import ObservationUnavailable
from screenshot_crawler.volume_reference import work_title_key

from .volume_mapping import ORIGIN, normalized, product_id

_HOME = f"{ORIGIN}/web/"
_SEARCH_PATH = "/web/search/result"
_RESULT_LIST_PATH = "/web/search/result_ajax/list"
_RESULTS = ".PCM-searchResult"
_CARDS = (
    '.PCM-searchResult a:has(.PCOM-prdList_title)'
    ':not(.js_empty_content a):not(.PCM-searchResult_recommend a)'
)
_EMPTY = ".PCM-searchResult .PCM-searchResult_empty:visible"
_MAX_CANDIDATES = 24
_EDITION = re.compile(r"完全版|愛蔵版|新装版|特装版|限定版|単話版|分冊版|カラー|合本|通常版")


@dataclass(frozen=True, slots=True)
class WorkCandidate:
    product: str
    title: str
    author: str | None = None
    evidence: str = "公開検索結果"
    listing_url: str | None = None

    @property
    def url(self) -> str:
        return self.listing_url or f"{ORIGIN}/web/product/{self.product}/episodes"

    @property
    def edition(self) -> str:
        return " / ".join(dict.fromkeys(_EDITION.findall(self.title))) or "版の注記なし"


@dataclass(frozen=True, slots=True)
class SearchPage:
    candidates: tuple[WorkCandidate, ...]
    complete: bool


def _in_search(url: str, title: str) -> bool:
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https" and parsed.netloc == "piccoma.com"
        and parsed.path == _SEARCH_PATH and not parsed.fragment
        and parse_qs(parsed.query) == {"word": [title]}
    )


async def read_search_document(page: Page) -> SearchPage:
    root = page.locator(_RESULTS)
    if await root.count() != 1:
        raise ObservationUnavailable("ピッコマの検索結果を確認できません")
    cards, empty = page.locator(_CARDS), page.locator(_EMPTY)
    try:
        await cards.first.or_(empty.first).first.wait_for(state="visible", timeout=8000)
    except PlaywrightError as exc:
        raise ObservationUnavailable("ピッコマの検索結果の表示を確認できません") from exc
    if await empty.count():
        if await cards.count():
            raise ObservationUnavailable("ピッコマの検索結果と無結果表示が同時にあります")
        return SearchPage((), True)
    count = await cards.count()
    if count < 1:
        raise ObservationUnavailable("ピッコマの検索候補を確認できません")
    visible_more = root.get_by_text(re.compile(r"^(?:もっと見る|次へ|さらに表示)$"))
    complete = count <= _MAX_CANDIDATES and not any(
        [await item.is_visible() for item in await visible_more.all()]
    )
    rows = await cards.evaluate_all(
        """(nodes, max) => nodes.slice(0, max).map(a => [
            a.href, a.querySelector('.PCOM-prdList_title')?.textContent.trim()
        ])""",
        _MAX_CANDIDATES,
    )
    candidates: dict[str, WorkCandidate] = {}
    for url, title in rows:
        product = product_id(url)
        if product is None or not title:
            raise ObservationUnavailable("ピッコマの検索カードの作品を確認できません")
        candidate = WorkCandidate(product, title)
        old = candidates.get(product)
        if old is not None and normalized(old.title) != normalized(title):
            raise ObservationUnavailable("同じproductに異なる検索結果タイトルがあります")
        candidates[product] = candidate
    return SearchPage(tuple(candidates.values()), complete)


async def search_works(page: Page, title: str, *, delay_ms: int) -> SearchPage:
    if not title.strip() or len(title) > 350:
        raise ValueError("ピッコマで検索できる作品名を指定してください")

    list_requested = False

    def result_list(url: str) -> bool:
        parsed = urlsplit(url)
        query = parse_qs(parsed.query)
        return (
            parsed.scheme == "https" and parsed.netloc == "piccoma.com"
            and parsed.path == _RESULT_LIST_PATH and query.get("word") == [title]
        )

    async def restrict(route):
        nonlocal list_requested
        request = route.request
        url = request.url
        path = urlsplit(url)
        if request.method != "GET" or request.redirected_from is not None:
            await route.abort()
        elif request.is_navigation_request():
            if url == _HOME or _in_search(url, title):
                await route.continue_()
            else:
                await route.abort()
        elif path.netloc == "piccoma.com" and path.path.startswith("/static/") and (
            request.resource_type in {"script", "stylesheet", "font"}
        ):
            await route.continue_()
        elif (result_list(url) and request.resource_type in {"xhr", "fetch"}
                and not list_requested):
            list_requested = True
            await route.continue_()
        else:
            await route.abort()

    await page.route("**/*", restrict)
    try:
        home = await page.goto(_HOME, wait_until="domcontentloaded", timeout=15_000)
        if home is None or not home.ok or home.from_service_worker or page.url != _HOME:
            raise ObservationUnavailable("ピッコマの公開トップページを確認できません")
        field = page.locator('form[action="/web/search/result"] input[name="word"]')
        if await field.count() != 1:
            raise ObservationUnavailable("ピッコマの作品検索欄を確認できません")
        await asyncio.sleep(delay_ms / 1000)
        await field.fill(title, timeout=5000)
        async with page.expect_response(
            lambda response: result_list(response.url), timeout=15_000,
        ) as data_event:
            async with page.expect_navigation(wait_until="domcontentloaded", timeout=12_000) as event:
                await field.press("Enter", timeout=5000)
            result = await event.value
        data = await data_event.value
        if result is None or not result.ok or result.from_service_worker or not _in_search(page.url, title):
            raise ObservationUnavailable("ピッコマの検索結果ページを確認できません")
        if not data.ok or data.from_service_worker:
            raise ObservationUnavailable("ピッコマの検索結果を受信できません")
        dom = await read_search_document(page)
        return _confirmed_search_page(dom, await data.json())
    except PlaywrightError as exc:
        raise ObservationUnavailable("ピッコマの作品検索が利用できません") from exc


def _confirmed_search_page(dom: SearchPage, payload: object) -> SearchPage:
    if not isinstance(payload, dict) or type(payload.get("status")) is not int or payload["status"] != 0:
        raise ObservationUnavailable("ピッコマの検索件数を確認できません")
    listing = payload.get("data")
    if not isinstance(listing, dict):
        raise ObservationUnavailable("ピッコマの検索件数の形式が変わりました")
    count, pages = listing.get("total_count"), listing.get("total_page")
    empty, items = listing.get("no_search_result"), listing.get("products")
    if (type(count) is not int or count < 0 or type(pages) is not int or pages < 0
            or type(empty) is not bool or not isinstance(items, list)):
        raise ObservationUnavailable("ピッコマの検索件数の形式が変わりました")
    if empty != (not dom.candidates) or (empty and (count != 0 or items)):
        raise ObservationUnavailable("ピッコマの表示と検索件数が一致しません")
    return replace(
        dom, complete=dom.complete and pages <= 1 and count == len(items) == len(dom.candidates),
    )


def exact_candidate(candidates: tuple[WorkCandidate, ...], title: str) -> WorkCandidate | None:
    exact = [candidate for candidate in candidates if work_title_key(candidate.title) == work_title_key(title)]
    return exact[0] if len(exact) == 1 else None
