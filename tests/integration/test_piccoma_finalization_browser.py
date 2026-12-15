from dataclasses import replace

import pytest

from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.site_adapters.piccoma.volume_mapping import (
    make_reference,
    read_episode_document,
    read_volume_document,
)
from screenshot_crawler.site_adapters.piccoma.work_search import read_search_document

pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest.mark.parametrize(("listing_order", "volume_count"), [("asc", 1), ("asc", 2), ("desc", 1)])
async def test_public_dom_markers_and_numbered_volumes(browser_page, listing_order, volume_count):
    page = browser_page
    await page.set_content(f"""
    <div id="js_contentBody">
      <h1 class="PCM-headTitle_name">試験</h1><div>全 2 話</div>
      <ul id="js_episodeList" class="PCM-list_{listing_order}">
        <li class="PCM-epList_thum_volumeFirst"><a data-episode_id="11" data-product_id="7">
          <div class="PCM-epList_ep"><span class="PCM-epList_title">第1話</span>
            <div class="PCM-epList_thum"><img data-original="//piccoma.kakaocdn.net/dn/ep-a"></div>
            <span class="PCM-epList_status PCM-epList_status_free"></span></div></a></li>
        <li class="PCM-epList_thum_volumeLast"><a data-episode_id="12" data-product_id="7">
          <div class="PCM-epList_ep"><span class="PCM-epList_title">第2話</span>
            <div class="PCM-epList_thum"><img data-original="//piccoma.kakaocdn.net/dn/ep-b"></div>
            <span class="PCM-epList_status PCM-epList_status_free"></span></div></a></li>
      </ul>
    </div>
    """)
    if listing_order == "desc":
        with pytest.raises(DiscoveryIncompleteError):
            await read_episode_document(page, "7")
        return
    episodes = await read_episode_document(page, "7")
    cards = "".join(f"""<li>
        <span class="PCM-prdVol_title">試験 {number:02}</span>
        <div class="PCM-prdVol_cvrImg"><img data-original="//piccoma.kakaocdn.net/dn/book-{number}"></div>
        <a class="PCM-prdVol_buyBtn" data-episode_id="{20 + number}" data-product_id="7">合成ボタン</a>
      </li>""" for number in range(1, volume_count + 1))
    await page.set_content(f"""
    <div id="js_contentBody">
      <h1 class="PCM-headTitle_name">試験</h1><div>全 {volume_count} 巻</div>
      <ul id="js_volumeList">{cards}</ul>
    </div>
    """)
    books = await read_volume_document(page, "7")
    reference = make_reference("7", episodes, books)
    assert not reference.issues
    assert reference.ranges[0].start.external_id == "7:11"
    assert reference.ranges[0].end.external_id == "7:12"
    assert len(reference.books) == volume_count and len(reference.ranges) == 1
    assert bool(reference.notices) == (volume_count == 2)
    assert not make_reference(
        "7", episodes, (books[0], (replace(books[1][0], number=None),)),
    ).ranges
    with pytest.raises(DiscoveryIncompleteError):
        await read_volume_document(page, "8")


@pytest.mark.parametrize("empty", [False, True])
async def test_search_counts_real_cards_and_excludes_recommendations(browser_page, empty):
    work = ('<div class="PCM-searchResult_empty">該当する作品がありません</div>' if empty else
            '<a href="https://piccoma.com/web/product/7"><span class="PCOM-prdList_title">試験</span></a>')
    await browser_page.set_content(f"""
    <main class="PCM-searchResult">{work}
      <section class="PCM-searchResult_recommend js_empty_content">
        <a href="https://piccoma.com/web/product/8"><span class="PCOM-prdList_title">推薦</span></a>
      </section>
    </main>
    """)
    result = await read_search_document(browser_page)
    assert result.complete
    assert [candidate.product for candidate in result.candidates] == ([] if empty else ["7"])
