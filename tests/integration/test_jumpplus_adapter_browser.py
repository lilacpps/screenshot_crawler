import pytest
from playwright.async_api import Page

from screenshot_crawler.site_adapters.jumpplus.adapter import JumpPlusAdapter


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.parametrize("variant", ["image-front", "no-front-role", "interactive", "visible-body"])
async def test_jumpplus_image_only_opening_spread(browser_page: Page, variant: str) -> None:
    front_class = "ordinary-card" if variant == "no-front-role" else "js-front-link-page"
    action = '<button type="button">Read</button>' if variant == "interactive" else ""
    body_left = 10 if variant == "visible-body" else -170
    await browser_page.set_content(f"""
        <style>
          .viewer {{position: relative; width: 600px; height: 240px}}
          .page-area {{position: absolute; top: 0; width: 200px; height: 200px}}
          .page {{width: 180px; height: 180px}}
        </style>
        <section class="viewer js-viewer">
          <button class="page-navigation-backward js-slide-backward">Back</button>
          <button class="page-navigation-forward js-slide-forward">Next</button>
          <div class="image-container js-viewer-content is-spread">
            <div class="page-area js-page-area align-left" style="left:260px">
              <div class="page page-dummy js-page"></div>
            </div>
            <div class="page-area js-page-area align-right" style="left:20px">
              <div class="page front-link-page {front_class} link-page-full">
                <div class="link-page-content"><div class="link-slot">
                  <img width="180" height="180" alt="">{action}
                </div></div>
              </div>
            </div>
            <p class="page-area js-page-area align-left" style="left:{body_left}px">
              <canvas class="page-image js-page-image" width="140" height="180"></canvas>
            </p>
          </div>
        </section>
    """)
    adapter = JumpPlusAdapter()
    start = await adapter._initial_viewer_state(browser_page)
    assert start == ("front_link_start" if variant == "image-front" else "unknown")
    if variant == "image-front":
        assert await adapter._wait_for_initial_viewer_state(browser_page) == ("front_link_start", [])
