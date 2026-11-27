"""Run the site-local public metadata readers in shared crawler Chrome."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from playwright.async_api import Page

from screenshot_crawler.auth.env import read_env_file
from screenshot_crawler.catalog.models import Work
from screenshot_crawler.core.access_guard import AccessGuard
from screenshot_crawler.core.browser import BrowserSession, resolve_cdp_endpoint
from screenshot_crawler.runtime_settings import SiteRuntimeSettings, load_runtime_settings
from screenshot_crawler.site_adapters.piccoma.access import piccoma_access_profile
from screenshot_crawler.site_adapters.piccoma.volume_mapping import (
    PiccomaReference,
    make_reference,
    normalized,
    observe_episodes,
    observe_volumes,
    product_id,
)
from screenshot_crawler.site_adapters.piccoma.work_search import (
    WorkCandidate,
    exact_candidate,
    search_works,
)

from .inventory import FinalizationError


class PiccomaReferenceSession:
    """A single metadata operator with pacing between public documents."""

    def __init__(self, session: BrowserSession, settings: SiteRuntimeSettings):
        self.session = session
        self.settings = settings
        self.next_navigation = 0.0

    async def observe[T](self, operation: Callable[[Page], Awaitable[T]]) -> T:
        loop = asyncio.get_running_loop()
        await asyncio.sleep(max(0, self.next_navigation - loop.time()))
        page = await self.session.new_page()
        guard = AccessGuard.from_profile(
            site="piccoma", profile=piccoma_access_profile(), stop_on_http_403=True,
            stop_on_http_429=True, stop_on_challenge=True, stop_on_captcha=True,
        )
        guard.start(page)
        try:
            try:
                result = await asyncio.wait_for(operation(page), timeout=45)
            except TimeoutError as exc:
                raise FinalizationError("ピッコマの公開画面の確認がタイムアウトしました") from exc
            finally:
                await guard.check_page(page)
            return result
        finally:
            await guard.close()
            await self.session.close_page(page)
            self.next_navigation = loop.time() + self.settings.discovery_inter_target_delay_ms / 1000

    async def reference(self, value: str) -> PiccomaReference:
        product = product_id(value)
        if product is None:
            raise FinalizationError("ピッコマの作品URLまたはproduct IDを指定してください")
        episodes = await self.observe(lambda page: observe_episodes(page, product))
        volumes = await self.observe(lambda page: observe_volumes(page, product))
        return make_reference(product, episodes, volumes)

    async def search(self, title: str):
        return await self.observe(lambda page: search_works(
            page, title, delay_ms=self.settings.discovery_inter_target_delay_ms,
        ))


@asynccontextmanager
async def piccoma_session(runtime_path: Path):
    settings = load_runtime_settings(runtime_path).for_site("piccoma")
    env = Path(".env")
    values = read_env_file(env) if env.is_file() else {}
    endpoint = resolve_cdp_endpoint(site="piccoma", values=values)
    session = await asyncio.wait_for(BrowserSession.connect(endpoint), timeout=12)
    try:
        yield PiccomaReferenceSession(session, settings)
    finally:
        await session.close()


async def fetch_reference(value: str, runtime_path: Path) -> PiccomaReference:
    async with piccoma_session(runtime_path) as session:
        return await session.reference(value)


@dataclass(frozen=True, slots=True)
class ReferenceSearch:
    reference: PiccomaReference | None
    candidates: tuple[WorkCandidate, ...]
    message: str


def _matches_work(reference: PiccomaReference, work: Work, *, require_author: bool) -> bool:
    if normalized(reference.title) != normalized(work.title):
        return False
    if work.author and reference.author:
        return normalized(work.author) == normalized(reference.author)
    return not require_author


async def discover_reference(
    work: Work, registered: tuple[str, ...], saved: dict | None, runtime_path: Path,
) -> ReferenceSearch:
    async with piccoma_session(runtime_path) as session:
        return await find_reference(session, work, registered, saved)


async def find_reference(
    session: PiccomaReferenceSession, work: Work, registered: tuple[str, ...], saved: dict | None,
) -> ReferenceSearch:
    saved_product = product_id(str(saved.get("url", ""))) if saved else None
    registered_products = {product for url in registered if (product := product_id(url))}
    candidates: dict[str, WorkCandidate] = {}
    observed: dict[str, PiccomaReference] = {}
    if saved_product:
        ref = await session.reference(saved_product)
        observed[ref.product] = ref
        same_title = normalized(ref.title) == normalized(str(saved.get("title", "")))
        same_author = normalized(ref.author or "") == normalized(str(saved.get("author") or ""))
        if same_title and same_author and _matches_work(
            ref, work, require_author=ref.product not in registered_products,
        ):
            return ReferenceSearch(ref, (), "保存済みのピッコマ作品を再確認しました。")
        candidates[ref.product] = WorkCandidate(ref.product, ref.title, ref.author, "保存済みURL")
    if len(registered_products) == 1:
        product = next(iter(registered_products))
        ref = observed.get(product) or await session.reference(product)
        observed[ref.product] = ref
        if _matches_work(ref, work, require_author=False):
            return ReferenceSearch(ref, (), "登録済みのピッコマ作品を確認しました。")
        candidates[ref.product] = WorkCandidate(ref.product, ref.title, ref.author, "登録済みURL")
    elif len(registered_products) > 1:
        return ReferenceSearch(None, (), "複数のピッコマ作品が登録されています。作品URLを指定してください。")

    title = work.title
    search = await session.search(title)
    searched = {candidate.product: candidate for candidate in search.candidates}
    complete = search.complete
    if exact_candidate(search.candidates, title) is None and normalized(title) != title:
        search = await session.search(normalized(title))
        complete = complete and search.complete
    for candidate in search.candidates:
        searched.setdefault(candidate.product, candidate)
    for product, candidate in searched.items():
        candidates.setdefault(product, candidate)
    exact = exact_candidate(tuple(searched.values()), title) if complete else None
    if exact is not None:
        ref = observed.get(exact.product) or await session.reference(exact.product)
        if _matches_work(ref, work, require_author=True):
            return ReferenceSearch(ref, (), "作品名・著者が一致するピッコマ作品を確認しました。")
        candidates[exact.product] = replace(
            exact, author=ref.author, evidence="候補の作品名、著者、版を確認してください",
        )
    if candidates:
        return ReferenceSearch(None, tuple(candidates.values()), "ピッコマの候補を確認して選択してください。")
    return ReferenceSearch(None, (), "ピッコマの公開検索に候補がありません。")
