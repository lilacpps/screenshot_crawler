"""Read one canonical public document without starting its client-side viewer."""

from __future__ import annotations

from contextlib import asynccontextmanager

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from screenshot_crawler.registration.observation import ObservationUnavailable, require_canonical


@asynccontextmanager
async def public_volume_document(page: Page, url: str):
    used = False

    async def admit(route):
        nonlocal used
        request = route.request
        if (
            not used and request.is_navigation_request() and request.frame == page.main_frame
            and request.method == "GET" and request.url == url and request.redirected_from is None
        ):
            used = True
            await route.continue_()
        else:
            await route.abort()

    await page.route("**/*", admit)
    try:
        response = await page.goto(url, wait_until="domcontentloaded", timeout=15_000)
        if response is None or not response.ok or response.from_service_worker or page.url != url:
            raise ObservationUnavailable("公開巻情報のページを確認できません")
        await require_canonical(page, url)
        yield
        if page.url != url:
            raise ObservationUnavailable("読み取り中に公開巻情報のURLが変わりました")
    except PlaywrightError as exc:
        raise ObservationUnavailable("公開巻情報のページを読み込めません") from exc
