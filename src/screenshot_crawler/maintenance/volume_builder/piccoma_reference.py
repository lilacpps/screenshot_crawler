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
from screenshot_crawler.core.access_guard import AccessGuard, AccessProfile
from screenshot_crawler.core.browser import BrowserSession, resolve_cdp_endpoint
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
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
from screenshot_crawler.volume_reference import NativeVolumeReference, authors_match, work_title_key

from .inventory import FinalizationError


class PublicReferenceSession:
    """A single metadata operator with pacing between public documents."""

    def __init__(
        self, session: BrowserSession, settings: SiteRuntimeSettings, site: str, profile: AccessProfile,
    ):
        self.session = session
        self.settings = settings
        self.site = site
        self.profile = profile
        self.next_navigation = 0.0

    async def observe[T](self, operation: Callable[[Page], Awaitable[T]]) -> T:
        loop = asyncio.get_running_loop()
        await asyncio.sleep(max(0, self.next_navigation - loop.time()))
        page = await self.session.new_page()
        guard = AccessGuard.from_profile(
            site=self.site, profile=self.profile, stop_on_http_403=True,
            stop_on_http_429=True, stop_on_challenge=True, stop_on_captcha=True,
        )
        guard.start(page)
        try:
            try:
                result = await asyncio.wait_for(operation(page), timeout=45)
            except TimeoutError as exc:
                raise FinalizationError("公開画面の確認がタイムアウトしました") from exc
            finally:
                await guard.check_page(page)
            return result
        finally:
            await guard.close()
            await self.session.close_page(page)
            self.next_navigation = loop.time() + self.settings.discovery_inter_target_delay_ms / 1000


class PiccomaReferenceSession(PublicReferenceSession):
    def __init__(self, session: BrowserSession, settings: SiteRuntimeSettings):
        super().__init__(session, settings, "piccoma", piccoma_access_profile())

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
async def _browser_session(runtime_path: Path, site: str):
    settings = load_runtime_settings(runtime_path).for_site(site)
    env = Path(".env")
    values = read_env_file(env) if env.is_file() else {}
    endpoint = resolve_cdp_endpoint(site=site, values=values)
    session = await asyncio.wait_for(BrowserSession.connect(endpoint), timeout=12)
    try:
        yield session, settings
    finally:
        await session.close()


@asynccontextmanager
async def public_reference_session(runtime_path: Path, site: str, profile: AccessProfile):
    async with _browser_session(runtime_path, site) as (session, settings):
        yield PublicReferenceSession(session, settings, site, profile)


@asynccontextmanager
async def piccoma_session(runtime_path: Path):
    async with _browser_session(runtime_path, "piccoma") as (session, settings):
        yield PiccomaReferenceSession(session, settings)


async def fetch_reference(value: str, runtime_path: Path) -> PiccomaReference:
    async with piccoma_session(runtime_path) as session:
        return await session.reference(value)


@dataclass(frozen=True, slots=True)
class ReferenceSearch:
    reference: PiccomaReference | NativeVolumeReference | None
    candidates: tuple[WorkCandidate, ...]
    message: str
    complete: bool = False


def matches_work(reference: PiccomaReference | NativeVolumeReference, work: Work, *, require_author: bool) -> bool:
    if work_title_key(reference.title) != work_title_key(work.title):
        return False
    if work.author and reference.author:
        return authors_match(work.author, reference.author)
    return not require_author


def has_numbered_ranges(reference: PiccomaReference | NativeVolumeReference) -> bool:
    return not reference.issues and any(area.volume is not None for area in reference.ranges)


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
    observed: dict[str, PiccomaReference | None] = {}
    missing_ranges = False

    async def confirm(product: str):
        nonlocal missing_ranges
        if product not in observed:
            try:
                observed[product] = await session.reference(product)
            except DiscoveryIncompleteError:
                missing_ranges = True
                observed[product] = None
        return observed[product]

    if saved_product:
        ref = await confirm(saved_product)
        if ref:
            same_title = work_title_key(ref.title) == work_title_key(str(saved.get("title", "")))
            saved_author = str(saved.get("author") or "")
            same_author = (
                normalized(ref.author or "") == normalized(saved_author)
                or authors_match(ref.author or "", saved_author)
            )
            if same_title and same_author and has_numbered_ranges(ref) and matches_work(
                ref, work, require_author=ref.product not in registered_products,
            ):
                return ReferenceSearch(ref, (), "保存済みのピッコマ作品を再確認しました。")
            candidates[ref.product] = WorkCandidate(ref.product, ref.title, ref.author, "保存済みURL")
    if len(registered_products) == 1:
        ref = await confirm(next(iter(registered_products)))
        if ref:
            if has_numbered_ranges(ref) and matches_work(ref, work, require_author=False):
                return ReferenceSearch(ref, (), "登録済みのピッコマ作品を確認しました。")
            candidates[ref.product] = WorkCandidate(ref.product, ref.title, ref.author, "登録済みURL")
    elif len(registered_products) > 1:
        return ReferenceSearch(None, (), "複数のピッコマ作品が登録されています。作品URLを指定してください。")

    title = work.title
    search = await session.search(title)
    searched = {candidate.product: candidate for candidate in search.candidates}
    complete = search.complete
    if exact_candidate(search.candidates, title) is None and work_title_key(title) != title:
        search = await session.search(work_title_key(title))
        complete = complete and search.complete
    for candidate in search.candidates:
        searched.setdefault(candidate.product, candidate)
    for product, candidate in searched.items():
        candidates.setdefault(product, candidate)
    exact = exact_candidate(tuple(searched.values()), title) if complete else None
    if exact is not None:
        ref = await confirm(exact.product)
        if ref:
            if matches_work(ref, work, require_author=True):
                return ReferenceSearch(ref, (), "作品名・著者が一致するピッコマ作品を確認しました。", complete)
            candidates[exact.product] = replace(
                exact, author=ref.author, evidence="候補の作品名、著者、版を確認してください",
            )
    if missing_ranges:
        return ReferenceSearch(None, tuple(candidates.values()), "ピッコマの公開巻区間を確認できません。", complete)
    if candidates:
        return ReferenceSearch(None, tuple(candidates.values()), "ピッコマの候補を確認して選択してください。", complete)
    return ReferenceSearch(None, (), "ピッコマの公開検索に候補がありません。", complete)
