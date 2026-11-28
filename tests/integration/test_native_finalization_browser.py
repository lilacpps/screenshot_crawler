from contextlib import asynccontextmanager

import pytest

from screenshot_crawler.site_adapters import hakusensha_volume

pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest.mark.parametrize("site", ["younganimal", "hanayume"])
async def test_native_series_reads_corresponding_episode_and_store_nodes(browser_page, monkeypatch, site):
    work_id = "abacabacabaca"
    url = hakusensha_volume.series_url(site, work_id)
    path = f"/series/{work_id}"
    opened = []

    def marker(volume):
        return f'<a class="series-eplist-store-item-link" href="/store_items/{volume + 10}">{volume}巻</a>'

    def pair(episode, volume=None):
        return f"""
        <li class="series-eplist-item {'mode-store-item-start' if volume else 'mode-store-item-blank'}">
          <a href="/episodes/{episode:013x}"><span class="series-eplist-item-h-text">第{episode}話</span></a>
          {marker(volume) if volume else ''}
        </li>
        <li class="series-eplist-store-item">{marker(volume) if volume else ''}</li>
        """

    @asynccontextmanager
    async def public_document(page, actual):
        opened.append(actual)
        href = f"{path}/1" if actual == url else path
        await page.set_content(f"""
        <div class="series-h">
          <h1 class="series-h-title"><span class="g-hidden">作品ページの</span>合成作品</h1>
          <div class="g-author">合成著者</div>
        </div>
        <div class="series-eplist-main">
          <a class="series-sort-link" href="{path}/new">最新話から</a>
          <a class="series-sort-link" href="{href}">1-3</a>
          <div class="series-eplist" data-e2e="epList">
            <ul>{pair(1, 1)}{pair(2)}{pair(3, 2)}</ul>
          </div>
          <div class="series-eplist" data-e2e="epListUser"><ul>{pair(1, 3)}</ul></div>
        </div>
        """)
        yield

    async def observe(operation):
        return await operation(browser_page)

    monkeypatch.setattr(hakusensha_volume, "public_volume_document", public_document)
    result = await hakusensha_volume.observe_series_reference(observe, site, work_id)
    assert opened == [url, f"{url}/1"]
    assert result.site == site and result.title == "合成作品" and result.author == "合成著者"
    assert [(r.volume, r.start.title, r.end.title) for r in result.ranges] == [
        (1, "第1話", "第2話"), (2, "第3話", "第3話"),
    ]
