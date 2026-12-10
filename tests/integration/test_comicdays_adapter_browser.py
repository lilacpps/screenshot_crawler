from __future__ import annotations

import asyncio
import json
import zipfile
from datetime import UTC, datetime
from urllib.parse import quote

import pytest
from playwright.async_api import Locator
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from screenshot_crawler.core.capture import CaptureResult
from screenshot_crawler.core.errors import PageChangeTimeoutError
from screenshot_crawler.core.models import ContentIdentity, RunConfig
from screenshot_crawler.core.packaging import package_crawl_output
from screenshot_crawler.core.runner import CrawlerRunner
from screenshot_crawler.core.state import PageState
from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.site_adapters.comicdays import adapter as adapter_module
from screenshot_crawler.site_adapters.comicdays import discovery as discovery_module
from screenshot_crawler.site_adapters.comicdays.adapter import ComicDaysAdapter
from screenshot_crawler.site_adapters.comicdays.live_access import (
    ComicDaysLiveAccessState,
    ComicDaysTicketState,
)
from screenshot_crawler.watchlist.models import DiscoveryScope, WatchlistTarget

pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest.fixture(autouse=True)
def synthetic_live_access(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep synthetic viewer tests independent of first-party network APIs."""

    async def observe(_page, *, series_id: str, episode_id: str, **_kwargs):
        return ComicDaysLiveAccessState(
            series_id=str(series_id),
            episode_id=str(episode_id),
            row={},
            access_mode="free",
            grant_until=None,
            grant_observed=True,
            ticket=ComicDaysTicketState(
                series_id=str(series_id),
                is_charged=True,
                charged_at=datetime(1999, 1, 1, tzinfo=UTC),
            ),
        )

    monkeypatch.setattr(adapter_module, "observe_comicdays_live_access", observe)


HTML = """
<section class="private-viewer viewer js-viewer" data-json-url="https://comic-days.com/episode/1.json">
  <div class="content-inner scroll-horizontal js-horizontal-viewer">
    <div class="image-container js-viewer-content is-spread">
      <div class="page-area js-page-area" id="ad" style="display:none"><a href="/episode/999">ad</a></div>
      <div class="page-area js-page-area" id="body-one"><canvas class="page-image js-page-image"></canvas></div>
      <div class="page-area js-page-area" id="body-two" style="display:none;position:absolute;left:300px"><canvas class="page-image js-page-image"></canvas></div>
      <div class="page-area js-page-area" id="body-three" style="display:none;position:absolute;left:0"><canvas class="page-image js-page-image"></canvas></div>
      <div class="page-area js-page-area" id="body-four" style="display:none;position:absolute;left:300px"><canvas class="page-image js-page-image"></canvas></div>
      <div class="page-area js-page-area" style="display:none;position:absolute;left:-1000px;top:0;width:300px;height:300px"><div class="page js-page back-link-page link-page js-link-page js-back-link-page link-page-half" style="display:block;width:300px;height:300px"><div class="link-page-content"><img alt="back"><img alt="back"></div></div></div>
      <div class="page-area js-page-area" style="display:none;position:absolute;left:-1000px;top:0;width:300px;height:300px"><div class="page js-page page-ad js-page-ad" style="display:block;width:300px;height:300px"><div class="ad-nav-area-wrap page-content"><iframe></iframe><iframe></iframe></div></div></div>
      <div class="page-area js-page-area" id="viewer-colophon" style="display:none;width:300px;height:300px"><div class="back-matter js-back-matter"><div class="back-matter-content"><img><img><img><img><img><img><img><img><img><img></div></div></div>
    </div>
  </div>
  <span class="js-viewer-slider-pagenum-now">1</span><span class="js-viewer-slider-pagenum-last">8</span>
  <button class="page-navigation-backward js-slide-backward" disabled>back</button>
  <button class="page-navigation-forward js-slide-forward" style="position:relative;z-index:5">next</button>
</section>
<h1 class="series-header-title">Synthetic Work</h1>
<script>
  const now = document.querySelector('.js-viewer-slider-pagenum-now');
  const one = document.querySelector('#body-one'); const two = document.querySelector('#body-two'); const three = document.querySelector('#body-three');
  const end = document.querySelector('#viewer-colophon'); const tailBack = document.querySelector('.js-back-link-page').parentElement; const tailAd = document.querySelector('.js-page-ad').parentElement;
  document.querySelector('.js-slide-forward').onclick = () => {
    const current = Number(now.textContent); const n = current === 3 ? 6 : current === 6 ? 8 : current + 2; now.textContent = String(n);
    if (n === 3) { one.style.display='none'; two.style.display='block'; three.style.display='block'; }
    if (n === 6) { two.style.display='none'; three.style.display='none'; tailBack.style.display='block'; tailBack.style.left='0px'; tailAd.style.display='block'; tailAd.style.left='310px'; }
    if (n >= 8) { tailBack.style.display='none'; tailAd.style.display='none'; end.style.display='block'; }
  };
</script>
"""


FRONT_PREFIX_TAIL_HTML = """
<section class="viewer js-viewer" data-json-url="https://comic-days.com/episode/1.json" style="position:relative;width:900px;height:400px">
  <div class="content-inner scroll-horizontal js-horizontal-viewer">
    <div class="image-container js-viewer-content is-spread">
      <div class="page-area js-page-area" id="dummy"><div class="page-dummy js-page"></div></div>
      <div class="page-area js-page-area" id="front-one"><div class="page js-page front-link-page link-page js-link-page js-front-link-page link-page-full"><div class="link-page-content"><div class="link-slot"><img><a href="https://example.test/front-one"><p>front</p></a></div></div></div></div>
      <div class="page-area js-page-area" id="front-two"><div class="page js-page front-link-page link-page js-link-page js-front-link-page link-page-full"><div class="link-page-content"><div class="link-slot"><img><a href="https://example.test/front-two"><p>front</p></a></div></div></div></div>
      <div class="page-area js-page-area" id="body-one" style="display:none"><canvas class="page-image js-page-image"></canvas></div>
      <div class="page-area js-page-area" id="body-two" style="display:none;position:absolute;left:300px"><canvas class="page-image js-page-image"></canvas></div>
      <div class="page-area js-page-area" id="body-three" style="display:none;position:absolute;left:0"><canvas class="page-image js-page-image"></canvas></div>
      <div class="page-area js-page-area" id="body-four" style="display:none"><canvas class="page-image js-page-image"></canvas></div>
      <div class="page-area js-page-area" id="back-full" style="display:none"><div class="page js-page back-link-page link-page js-link-page js-back-link-page link-page-full"><div class="link-page-content"><div class="link-slot"><img><a href="https://example.test/back"><p>back</p></a></div></div></div></div>
      <div class="page-area js-page-area" id="back-half" style="display:none;position:absolute;left:300px"><div class="page js-page back-link-page link-page js-link-page js-back-link-page link-page-half"><div class="link-page-content"><div class="link-slot"><img><a href="https://example.test/back-one"><p>back</p></a></div><div class="link-slot"><img><a href="https://example.test/back-two"><p>back</p></a></div></div></div></div>
      <div class="page-area js-page-area" id="tail-ad" style="display:none"><div class="page js-page page-ad js-page-ad"><div class="ad-nav-area-wrap page-content"><iframe></iframe><iframe></iframe></div></div></div>
      <div id="viewer-colophon" class="page-area js-page-area" style="display:none;width:300px;height:300px"><div class="back-matter js-back-matter"><div class="back-matter-content"><img><img><img><img><img><img><img><img><img><img></div></div></div>
    </div>
  </div>
  <span class="js-viewer-slider-pagenum-now">1</span><span class="js-viewer-slider-pagenum-last">10</span>
  <button class="page-navigation-backward js-slide-backward" disabled>back</button>
  <button class="page-navigation-forward js-slide-forward">next</button>
</section>
<script>
  const now = document.querySelector('.js-viewer-slider-pagenum-now');
  const ids = ['body-one','body-two','body-three','body-four','back-full','back-half','tail-ad','viewer-colophon'];
  const show = (...names) => { for (const area of document.querySelectorAll('.page-area')) area.style.display = 'none'; for (const id of names) document.getElementById(id).style.display = 'block'; };
  const forward = document.querySelector('.js-slide-forward');
  const backward = document.querySelector('.js-slide-backward');
  forward.onclick = () => {
    const current = Number(now.textContent);
    const next = current === 1 ? 2 : current === 2 ? 4 : current === 4 ? 6 : current === 6 ? 7 : 9;
    now.textContent = String(next); backward.disabled = false;
    if (next === 2) show('body-one');
    if (next === 4) show('body-two','body-three');
    if (next === 6) show('body-four');
    if (next === 7) show('back-full','back-half');
    if (next === 9) show('tail-ad','viewer-colophon');
  };
  backward.onclick = () => { now.textContent = '1'; show('dummy','front-one','front-two'); backward.disabled = true; };
  show('dummy','front-one','front-two');
</script>
"""


FRONT_PREFIX_DOUBLE_TAIL_HTML = (
    FRONT_PREFIX_TAIL_HTML
    .replace(
        '      <div class="page-area js-page-area" id="dummy"><div class="page-dummy js-page"></div></div>\n',
        "",
    )
    .replace(
        "    const next = current === 1 ? 2 : current === 2 ? 4 : current === 4 ? 6 : current === 6 ? 7 : 9;",
        "    const next = current === 1 ? 3 : current === 3 ? 4 : current === 4 ? 6 : 9;",
    )
    .replace(
        "    if (next === 2) show('body-one');\n    if (next === 4) show('body-two','body-three');\n    if (next === 6) show('body-four');\n    if (next === 7) show('back-full','back-half');\n    if (next === 9) show('tail-ad','viewer-colophon');",
        "    if (next === 3) show('body-one','body-two');\n    if (next === 4) show('body-three','body-four');\n    if (next === 6) show('back-full','back-half','tail-ad');\n    if (next === 9) show('viewer-colophon');",
    )
    .replace("    show('dummy','front-one','front-two');", "    show('front-one','front-two');")
)


def _long_front_prefix_tail_html() -> str:
    body_areas = "\n".join(
        f'      <div class="page-area js-page-area" id="body-{index}" '
        'style="display:none;position:absolute;top:0;width:300px;height:400px">'
        '<canvas class="page-image js-page-image" style="width:300px;height:400px"></canvas></div>'
        for index in range(2, 43)
    )
    return """
<section class="viewer js-viewer" data-json-url="https://comic-days.com/episode/1.json" style="position:relative;width:1200px;height:500px">
  <div class="content-inner scroll-horizontal js-horizontal-viewer">
    <div class="image-container js-viewer-content is-spread" style="position:relative;width:1200px;height:500px">
      <div class="page-area js-page-area" id="front-one" style="position:absolute;left:0;top:0;width:300px;height:400px">
        <div class="page js-page front-link-page link-page js-link-page js-front-link-page link-page-full" style="width:300px;height:400px">
          <div class="link-page-content"><div class="link-slot"><img><a href="https://example.test/front-one"><p>front</p></a></div></div>
        </div>
      </div>
      <div class="page-area js-page-area" id="front-two" style="position:absolute;left:310px;top:0;width:300px;height:400px">
        <div class="page js-page front-link-page link-page js-link-page js-front-link-page link-page-full" style="width:300px;height:400px">
          <div class="link-page-content"><div class="link-slot"><img><a href="https://example.test/front-two"><p>front</p></a></div></div>
        </div>
      </div>
      BODY_AREAS
      <div class="page-area js-page-area" id="back-full" style="display:none;position:absolute;left:0;top:0;width:300px;height:400px">
        <div class="page js-page back-link-page link-page js-link-page js-back-link-page link-page-full" style="width:300px;height:400px">
          <div class="link-page-content"><div class="link-slot"><img><a href="https://example.test/back"><p>back</p></a></div></div>
        </div>
      </div>
      <div class="page-area js-page-area" id="back-half" style="display:none;position:absolute;left:310px;top:0;width:300px;height:400px">
        <div class="page js-page back-link-page link-page js-link-page js-back-link-page link-page-half" style="width:300px;height:400px">
          <div class="link-page-content"><div class="link-slot"><img><a href="https://example.test/back-one"><p>back</p></a></div><div class="link-slot"><img><a href="https://example.test/back-two"><p>back</p></a></div></div>
        </div>
      </div>
      <div class="page-area js-page-area" id="tail-ad" style="display:none;position:absolute;left:620px;top:0;width:300px;height:400px">
        <div class="page js-page page-ad js-page-ad" style="width:300px;height:400px"><div class="ad-nav-area-wrap page-content"><iframe></iframe><iframe></iframe></div></div>
      </div>
      <div id="viewer-colophon" class="page-area js-page-area" style="display:none;position:absolute;left:930px;top:0;width:300px;height:400px">
        <div class="back-matter js-back-matter"><div class="back-matter-content"><img><img><img><img><img><img><img><img><img><img></div></div>
      </div>
    </div>
  </div>
  <span class="js-viewer-slider-pagenum-now">1</span><span class="js-viewer-slider-pagenum-last">47</span>
  <button class="page-navigation-backward js-slide-backward" disabled>back</button>
  <button class="page-navigation-forward js-slide-forward">next</button>
</section>
<script>
  const now = document.querySelector('.js-viewer-slider-pagenum-now');
  const forward = document.querySelector('.js-slide-forward');
  const allAreas = () => document.querySelectorAll('.page-area.js-page-area');
  const hideAll = () => allAreas().forEach(area => { area.style.display = 'none'; });
  const showPrefix = () => { hideAll(); document.querySelector('#front-one').style.display = 'block'; document.querySelector('#front-two').style.display = 'block'; };
  const showBody = first => {
    hideAll();
    for (const index of [first, first + 1]) {
      const area = document.querySelector(`#body-${index}`); area.style.display = 'block';
      area.style.left = index === first ? '0px' : '310px';
    }
  };
  const showTail = (...ids) => { hideAll(); for (const id of ids) document.querySelector(`#${id}`).style.display = 'block'; };
  const unmountLeadingBody = () => {
    for (let index = 2; index < 16; index++) {
      const area = document.querySelector(`#body-${index}`);
      area.replaceChildren(Object.assign(document.createElement('div'), {className: 'page-image js-page-image'}));
    }
  };
  forward.onclick = () => {
    const current = Number(now.textContent);
    const next = current === 1 ? 3 : current === 3 ? 17 : current === 17 ? 41 : current === 41 ? 43 : current === 43 ? 45 : 47;
    now.textContent = String(next);
    if (next === 3) showBody(2);
    if (next === 17) { unmountLeadingBody(); showBody(16); }
    if (next === 41) showBody(40);
    if (next === 43) { hideAll(); document.querySelector('#body-42').style.display = 'block'; document.querySelector('#body-42').style.left = '0px'; document.querySelector('#back-full').style.display = 'block'; document.querySelector('#back-full').style.left = '310px'; document.querySelector('#back-half').style.display = 'block'; document.querySelector('#back-half').style.left = '620px'; }
    if (next === 45) showTail('back-full', 'back-half', 'tail-ad', 'viewer-colophon');
    if (next === 47) showTail('tail-ad', 'viewer-colophon');
  };
  showPrefix();
</script>
""".replace("BODY_AREAS", body_areas)


LONG_FRONT_PREFIX_TAIL_HTML = _long_front_prefix_tail_html()


RUNNER_HTML = HTML.replace(
    "const one = document.querySelector('#body-one'); const two = document.querySelector('#body-two'); const three = document.querySelector('#body-three');",
    "const one = document.querySelector('#body-one'); const two = document.querySelector('#body-two'); const three = document.querySelector('#body-three'); const four = document.querySelector('#body-four');",
).replace(
    "if (n === 3) { one.style.display='none'; two.style.display='block'; three.style.display='block'; }",
    "if (n === 3) { one.style.display='none'; two.style.display='block'; three.style.display='block'; window.paintRunner?.(); }",
).replace(
    "const current = Number(now.textContent); const n = current === 3 ? 6 : current === 6 ? 8 : current + 2; now.textContent = String(n);",
    "const current = Number(now.textContent); const n = current === 3 ? 5 : current === 5 ? 6 : current === 6 ? 8 : current + 2; now.textContent = String(n);",
).replace(
    "if (n === 6) { two.style.display='none'; three.style.display='none'; tailBack.style.display='block';",
    "if (n === 5) { two.style.display='none'; three.style.display='none'; four.style.display='block'; window.paintRunner?.(); }\n    if (n === 6) { four.style.display='none'; tailBack.style.display='block';",
).replace(
    "</script>",
    """
  window.paintRunner = async () => {
    const sourceCanvas = document.createElement('canvas'); sourceCanvas.width=10; sourceCanvas.height=8;
    const source = sourceCanvas.getContext('2d'); source.fillStyle='#e22'; source.fillRect(0,0,5,5);
    source.fillStyle='#2e2'; source.fillRect(5,0,5,5); source.fillStyle='#22e'; source.fillRect(0,5,5,5);
    source.fillStyle='#ee2'; source.fillRect(5,5,5,5);
    const blob = await new Promise(resolve => sourceCanvas.toBlob(resolve, 'image/png'));
    const url = URL.createObjectURL(blob);
    await Promise.all([...document.querySelectorAll('canvas.page-image')].map(canvas => new Promise(resolve => {
      const image = new Image(); image.onload = () => {
        const ctx=canvas.getContext('2d'); canvas.width=10; canvas.height=8; ctx.drawImage(image,0,0,10,8);
        for (let destY=0; destY<4; destY++) for (let destX=0; destX<4; destX++) ctx.drawImage(image,destY*2,destX*2,2,2,destX*2,destY*2,2,2);
        resolve();
      }; image.src=url;
    })));
  };
  window.paintRunner();
</script>""",
)


NEXT_CONTENT_HTML = RUNNER_HTML + """
<script>
  document.querySelector('.js-slide-forward').onclick = () => history.pushState({}, '', '#episode2');
</script>
"""


TAIL_HTML = """
<section class="private-viewer viewer js-viewer" data-json-url="https://comic-days.com/episode/1.json" style="position:relative;width:900px;height:400px">
  <div class="image-container js-viewer-content is-spread"><canvas class="page-image js-page-image"></canvas></div>
  <div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div><div class="page-area js-page-area" style="display:none"></div>
  <div class="page-area js-page-area" style="display:none;position:absolute;left:-1000px;top:0;width:300px;height:300px"><div class="page js-page back-link-page link-page js-link-page js-back-link-page link-page-half" style="display:block;width:300px;height:300px"><div class="link-page-content"><img><img></div></div></div>
  <div class="page-area js-page-area" style="display:none;position:absolute;left:-1000px;top:0;width:300px;height:300px"><div class="page js-page page-ad js-page-ad" style="display:block;width:300px;height:300px"><div class="ad-nav-area-wrap page-content"><iframe></iframe><iframe></iframe></div></div></div>
  <div id="viewer-colophon" class="page-area js-page-area" style="display:none;position:absolute;left:-1000px;top:0;width:300px;height:300px"><div class="back-matter js-back-matter"><div class="back-matter-content"><img><img><img><img><img><img><img><img><img><img></div></div></div>
  <span class="js-viewer-slider-pagenum-now">17</span><span class="js-viewer-slider-pagenum-last">21</span>
  <button class="page-navigation-forward js-slide-forward" style="position:relative;z-index:5">next</button>
</section>
<script>
  window.__tailState = {sliderNow:17, sliderLast:21, colophon:false, complete:true, rows:[{areaIndex:16, renderReady:true, canvasIndex:0}]};
  window.__comicDaysProductionCapture = {active: () => ({...window.__tailState, rows: [...window.__tailState.rows]})};
  const back = document.querySelector('.js-back-link-page').parentElement; const ad = document.querySelector('.js-page-ad').parentElement; const end = document.querySelector('#viewer-colophon');
  const now = document.querySelector('.js-viewer-slider-pagenum-now');
  document.querySelector('.js-slide-forward').onclick = () => {
    if (window.__tailState.sliderNow === 17) {
      window.__tailState = {sliderNow:19, sliderLast:21, colophon:false, complete:false, rows:[]}; back.style.display='block'; ad.style.display='block'; back.style.left='0px'; ad.style.left='310px';
      now.textContent = '19';
    } else if (window.__tailState.sliderNow === 19) {
      window.__tailState = {sliderNow:21, sliderLast:21, colophon:true, complete:false, rows:[]}; back.style.display='none'; ad.style.display='none'; back.style.left='-1000px'; ad.style.left='-1000px'; end.style.display='block'; end.style.left='0px';
      now.textContent = '21';
    }
  };
</script>
"""


SERIES_LIKE_TAIL_HTML = """
<section class="viewer js-viewer" data-json-url="https://comic-days.com/episode/1.json" style="position:relative;width:1300px;height:500px">
  <div class="content-inner scroll-horizontal js-horizontal-viewer">
    <div class="image-container js-viewer-content is-spread" style="position:relative;width:1300px;height:500px">
      <div class="page-area js-page-area" id="dummy" style="display:block;position:absolute;left:0;top:0;width:300px;height:400px"><div class="page-dummy js-page"></div></div>
      <div class="page-area js-page-area" id="body-one" style="display:block;position:absolute;left:0;top:0;width:300px;height:400px"><canvas class="page-image js-page-image" style="width:300px;height:400px"></canvas></div>
      <div class="page-area js-page-area" id="body-two" style="display:none;position:absolute;left:310px;top:0;width:300px;height:400px"><canvas class="page-image js-page-image" style="width:300px;height:400px"></canvas></div>
      <div class="page-area js-page-area" id="body-three" style="display:none;position:absolute;left:0;top:0;width:300px;height:400px"><canvas class="page-image js-page-image" style="width:300px;height:400px"></canvas></div>
      <div class="page-area js-page-area" id="body-four" style="display:none;position:absolute;left:0;top:0;width:300px;height:400px"><canvas class="page-image js-page-image" style="width:300px;height:400px"></canvas></div>
      <div class="page-area js-page-area" id="back-half" style="display:none;position:absolute;left:0;top:0;width:300px;height:400px"><div class="page js-page back-link-page link-page js-link-page js-back-link-page link-page-half" style="width:300px;height:400px"><div class="link-page-content"><div class="link-slot"><img><a href="https://example.test/back-one">back</a></div><div class="link-slot"><img><a href="https://example.test/back-two">back</a></div></div></div></div>
      <div class="page-area js-page-area test-series-like-page" id="series-like" style="display:none;position:absolute;left:310px;top:0;width:300px;height:400px"><div class="page js-page series-like-page js-show-after-load" style="width:300px;height:400px"><div class="series-like-content"><p class="series-like-description">like</p><button class="series-like-button js-episode-like-button">like</button></div><div class="like-page-app-content"><p class="like-page-app-content-text">app</p><a class="like-page-app-content-link" href="https://comic-days.com/info/app"><img class="like-page-app-content-icon" alt="app"></a></div></div></div>
      <div class="page-area js-page-area" id="tail-ad" style="display:none;position:absolute;left:620px;top:0;width:300px;height:400px"><div class="page js-page page-ad js-page-ad" style="width:300px;height:400px"><div class="ad-nav-area-wrap page-content"><iframe></iframe><iframe></iframe></div></div></div>
      <div id="viewer-colophon" class="page-area js-page-area" style="display:none;position:absolute;left:930px;top:0;width:300px;height:400px"><div class="back-matter js-back-matter"><div class="back-matter-content"><img><img><img><img><img><img><img><img><img><img></div></div></div>
    </div>
  </div>
  <span class="js-viewer-slider-pagenum-now">1</span><span class="js-viewer-slider-pagenum-last">8</span>
  <button class="page-navigation-backward js-slide-backward" disabled>back</button>
  <button class="page-navigation-forward js-slide-forward">next</button>
</section>
<script>
  const now = document.querySelector('.js-viewer-slider-pagenum-now');
  const allAreas = () => document.querySelectorAll('.page-area.js-page-area');
  const show = (...ids) => { for (const area of allAreas()) area.style.display = 'none'; for (const id of ids) document.querySelector('#' + id).style.display = 'block'; };
  document.querySelector('.js-slide-forward').onclick = () => {
    const current = Number(now.textContent);
    const next = current === 1 ? 2 : current === 2 ? 4 : current === 4 ? 5 : 8;
    now.textContent = String(next);
    if (next === 2) show('body-two', 'body-three');
    if (next === 4) show('body-four');
    if (next === 5) show('back-half', 'series-like', 'tail-ad');
    if (next === 8) show('viewer-colophon');
  };
</script>
"""


def _recommendation_colophon_html(*, point_gettable: bool = False, recommendation_count: int = 20) -> str:
    point_image = '<img class="reading-completion-point-img">' if point_gettable else ""
    recommendation_images = ''.join(
        '<img class="days-viewer-colophon-recommend-thumb">'
        for _ in range(recommendation_count)
    )
    marker = ' point-gettable-episode' if point_gettable else ''
    return (
        f'<div id="viewer-colophon" class="page-area js-page-area{marker}" '
        'style="display:none;position:absolute;left:930px;top:0;width:300px;height:400px">'
        '<div class="back-matter js-back-matter"><div class="back-matter-content">'
        '<div class="viewer-colophon-info-wrapper"><div class="viewer-colophon-info">'
        f'{point_image}<p class="viewer-colophon-next-episode"><a href="/episode/2">next</a></p>'
        '</div></div>'
        '<aside class="days-viewer-colophon-recommend">'
        '<h3 class="days-viewer-colophon-recommend-title">recommend</h3>'
        '<ul class="days-viewer-colophon-recommend-list"></ul>'
        f'<div class="swiper">{recommendation_images}</div>'
        '</aside></div></div></div>'
    )


SERIES_LIKE_RECOMMENDATION_TAIL_HTML = SERIES_LIKE_TAIL_HTML.replace(
    '<div id="viewer-colophon" class="page-area js-page-area" style="display:none;position:absolute;left:930px;top:0;width:300px;height:400px"><div class="back-matter js-back-matter"><div class="back-matter-content"><img><img><img><img><img><img><img><img><img><img></div></div></div>',
    _recommendation_colophon_html(),
)

TWO_FRONT_SERIES_LIKE_TAIL_HTML = (
    FRONT_PREFIX_DOUBLE_TAIL_HTML.split("<script>", 1)[0]
    .replace(
        '      <div class="page-area js-page-area" id="tail-ad"',
        next(line for line in SERIES_LIKE_TAIL_HTML.splitlines() if 'id="series-like"' in line)
        + '\n      <div class="page-area js-page-area" id="tail-ad"',
    )
    .replace(
        next(line for line in FRONT_PREFIX_DOUBLE_TAIL_HTML.splitlines() if 'id="viewer-colophon"' in line),
        _recommendation_colophon_html(recommendation_count=10),
    )
    .replace('js-viewer-slider-pagenum-last">10', 'js-viewer-slider-pagenum-last">11')
    + """
<script>
  const now = document.querySelector('.js-viewer-slider-pagenum-now');
  const backward = document.querySelector('.js-slide-backward');
  const areas = [...document.querySelectorAll('.page-area.js-page-area')];
  const spreads = {
    1: ['front-one','front-two'], 3: ['body-one','body-two'], 5: ['body-three','body-four'],
    7: ['back-full','back-half'], 9: ['series-like','tail-ad'], 11: ['viewer-colophon'],
  };
  function show(slider) {
    now.textContent = slider;
    backward.disabled = slider === 1;
    for (const area of areas) {
      const index = spreads[slider].indexOf(area.id);
      Object.assign(area.style, {
        display: index < 0 ? 'none' : 'block', position: 'absolute',
        left: ((spreads[slider].length - 1 - index) * 310) + 'px',
        top: '40px', width: '300px', height: '400px',
      });
      Object.assign(area.firstElementChild.style, {width: '300px', height: '400px'});
    }
  }
  window.visitedSliders = [];
  document.querySelector('.js-slide-forward').onclick = () => {
    const current = Number(now.textContent);
    show(current + 2);
    window.visitedSliders.push(current + 2);
  };
  backward.onclick = () => show(Number(now.textContent) - 2);
  show(1);
</script>
"""
)


OFFSET_TAIL_HTML = (
    TAIL_HTML.replace(
        '<div class="image-container js-viewer-content is-spread"><canvas',
        '<div class="image-container js-viewer-content is-spread"><div class="page-area js-page-area" style="display:none"></div><canvas',
    )
    .replace(
        "window.__tailState = {sliderNow:17, sliderLast:21, colophon:false, complete:true, rows:[{areaIndex:16, renderReady:true, canvasIndex:0}]};",
        "window.__tailState = {sliderNow:17, sliderLast:21, colophon:false, complete:true, rows:[{areaIndex:17, renderReady:true, canvasIndex:0}]};",
    )
    .replace(
        "window.__tailState = {sliderNow:19, sliderLast:21, colophon:false, complete:false, rows:[]}",
        "window.__tailState = {sliderNow:20, sliderLast:21, colophon:false, complete:false, rows:[]}",
    )
    .replace("now.textContent = '19'", "now.textContent = '20'")
    .replace(
        "window.__tailState.sliderNow === 19",
        "window.__tailState.sliderNow === 20",
    )
)


POINT_GETTABLE_OFFSET_TAIL_HTML = OFFSET_TAIL_HTML.replace(
    'id="viewer-colophon" class="page-area js-page-area"',
    'id="viewer-colophon" class="page-area js-page-area point-gettable-episode"',
).replace(
    '<div class="back-matter-content">' + '<img>' * 10,
    '<div class="back-matter-content">' + '<img>' * 11,
)


DIRECT_TERMINAL_HTML = """
<section class="viewer js-viewer" data-json-url="https://comic-days.com/episode/1.json" style="position:relative;width:900px;height:400px">
  <div class="image-container js-viewer-content is-spread">
    AREAS
    <div class="page-area js-page-area" id="body-final"><canvas class="page-image js-page-image"></canvas></div>
    <div class="page-area js-page-area" style="display:none"><div class="page js-page back-link-page js-link-page js-back-link-page" style="width:300px;height:300px"><div class="link-page-content"><img><img></div></div></div>
    <div class="page-area js-page-area" style="display:none"><div class="page js-page page-ad js-page-ad" style="width:300px;height:300px"><div class="ad-nav-area-wrap page-content"><iframe></iframe><iframe></iframe></div></div></div>
    <div id="viewer-colophon" class="page-area js-page-area" style="display:none;width:300px;height:300px"><div class="back-matter js-back-matter"><div class="back-matter-content"><img><img><img><img><img><img><img><img><img><img></div></div></div>
  </div>
  <span class="js-viewer-slider-pagenum-now">20</span><span class="js-viewer-slider-pagenum-last">23</span>
  <button class="page-navigation-forward js-slide-forward">next</button>
</section>
<script>
  const now = document.querySelector('.js-viewer-slider-pagenum-now');
  const body = document.querySelector('#body-final');
  const colophon = document.querySelector('#viewer-colophon');
  document.querySelector('.js-slide-forward').onclick = () => { now.textContent = '22'; body.style.display = 'none'; colophon.style.display = 'block'; };
</script>
""".replace(
    "AREAS", "".join('<div class="page-area js-page-area" style="display:none"></div>' for _ in range(20))
)


PRODUCTION_HOOK_CASES = [
    pytest.param("legacy-even", HTML, 8, [(1, [1]), (3, [2, 3]), (5, [4])], id="legacy-even"),
    pytest.param("series-like-tail", SERIES_LIKE_TAIL_HTML, 8, [(1, [1]), (2, [2, 3]), (4, [4])], id="series-like-tail"),
    pytest.param(
        "series-like-recommendation-tail",
        SERIES_LIKE_RECOMMENDATION_TAIL_HTML,
        8,
        [(1, [1]), (2, [2, 3]), (4, [4])],
        id="series-like-recommendation-tail",
    ),
    pytest.param(
        "initial-double-spread",
        HTML.replace(
            'id="body-two" style="display:none;position:absolute;left:300px"',
            'id="body-two" style="display:block;position:absolute;left:300px"',
        ),
        8,
        [(1, [2, 1]), (3, [2, 3]), (5, [4])],
        id="initial-double-spread",
    ),
    pytest.param(
        "legacy-odd",
        HTML.replace('<div class="page-area js-page-area" id="body-four" style="display:none;position:absolute;left:300px"><canvas class="page-image js-page-image"></canvas></div>\n', ""),
        7,
        [(1, [1]), (3, [2, 3])],
        id="legacy-odd",
    ),
    pytest.param("leading-even", HTML, 7, [(1, [1]), (2, [2, 3]), (4, [4])], id="leading-even"),
    pytest.param(
        "leading-odd",
        HTML.replace('<div class="page-area js-page-area" id="body-four" style="display:none;position:absolute;left:300px"><canvas class="page-image js-page-image"></canvas></div>\n', ""),
        6,
        [(1, [1]), (2, [2, 3])],
        id="leading-odd",
    ),
]


async def _paint_sources(
    page,
    selector: str = "canvas.page-image",
    *,
    include_spacer: bool = False,
    tile_limit: int = 16,
    geometry: str | None = None,
    reset_canvas: bool = True,
) -> None:
    await page.evaluate(
        """async () => {
          const sourceCanvas = document.createElement('canvas'); sourceCanvas.width=10; sourceCanvas.height=8;
          const source = sourceCanvas.getContext('2d');
          source.fillStyle='#e22'; source.fillRect(0,0,5,5); source.fillStyle='#2e2'; source.fillRect(5,0,5,5);
          source.fillStyle='#22e'; source.fillRect(0,5,5,5); source.fillStyle='#ee2'; source.fillRect(5,5,5,5);
          const blob = await new Promise(resolve => sourceCanvas.toBlob(resolve, 'image/png'));
          const url = URL.createObjectURL(blob);
          await Promise.all([...document.querySelectorAll('SELECTOR')].map(canvas => new Promise(resolve => {
            const image = new Image(); image.onload = () => {
              const ctx=canvas.getContext('2d'); if (RESET_CANVAS) { canvas.width=10; canvas.height=8; }
              ctx.drawImage(image,0,0,10,8);
              const geometryMode = 'GEOMETRY_MODE';
              if (geometryMode === 'alpha-zero') ctx.globalAlpha = 0;
              let tileCount = 0;
              for (let destY=0; destY<4; destY++) for (let destX=0; destX<4; destX++) {
                if (tileCount++ >= TILE_LIMIT) break;
                let sourceX = destY*2; let sourceY = destX*2; let targetX = destX*2;
                if (geometryMode === 'duplicate' && tileCount === 16) targetX = 0;
                if (geometryMode === 'fractional' && tileCount === 16) targetX = 0.5;
                if (geometryMode === 'bad-source' && tileCount === 16) sourceX = 9;
                ctx.drawImage(image,sourceX,sourceY,2,2,targetX,destY*2,2,2);
              }
              if (INCLUDE_SPACER) ctx.drawImage(image,-1,-1,1,1);
              resolve();
            }; image.src=url;
          })));
        }""".replace("SELECTOR", selector).replace("INCLUDE_SPACER", "true" if include_spacer else "false").replace("TILE_LIMIT", str(tile_limit)).replace("RESET_CANVAS", "true" if reset_canvas else "false").replace("GEOMETRY_MODE", geometry or "")
    )


async def test_comicdays_adapter_browser_spread_end_and_ad_exclusion(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    await browser_page.goto("data:text/html,<html></html>")
    await browser_page.set_content(HTML)
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await _paint_sources(browser_page, "#body-one canvas")
    # The init script is installed before the synthetic navigation above; add
    # it once more so the test remains independent of Playwright page reuse.
    await browser_page.reload()
    await browser_page.set_content(HTML)
    await _paint_sources(browser_page, "#body-one canvas")
    await browser_page.evaluate("""() => {
      const now = document.querySelector('.js-viewer-slider-pagenum-now');
      const one = document.querySelector('#body-one');
      const two = document.querySelector('#body-two');
      const three = document.querySelector('#body-three');
      const back = document.querySelector('.js-slide-backward');
      now.textContent = '3'; one.style.display = 'none'; two.style.display = 'block'; three.style.display = 'block';
      back.disabled = false;
      back.onclick = () => { now.textContent = '1'; one.style.display = 'block'; two.style.display = 'none'; three.style.display = 'none'; back.disabled = true; };
    }""")
    await _paint_sources(browser_page, "#body-two canvas,#body-three canvas")
    await adapter.initialize(browser_page)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    assert (await adapter.get_content_identity(browser_page)).page_id == "1"
    captures = await adapter.capture_page(browser_page)
    assert captures is not None and len(captures) == 1
    assert captures[0].width == 10 and captures[0].height == 8
    await browser_page.evaluate("""() => {
      const canvas = document.querySelector('#body-one canvas');
      canvas.width = canvas.width; canvas.height = canvas.height;
    }""")
    assert await adapter.detect_state(browser_page) is PageState.LOADING
    with pytest.raises(LookupError):
        await adapter.capture_page(browser_page)
    await _paint_sources(browser_page, "#body-one canvas", tile_limit=4)
    assert await adapter.detect_state(browser_page) is PageState.LOADING
    await _paint_sources(browser_page, "#body-one canvas")
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    await adapter.get_content_identity(browser_page)
    assert await adapter.capture_page(browser_page) is not None
    await browser_page.evaluate("""() => {
      const canvas = document.querySelector('#body-one canvas');
      canvas.getContext('2d').fillRect(0, 0, 1, 1);
      document.querySelector('#body-two').innerHTML = '<canvas class="page-image js-page-image"></canvas>';
      document.querySelector('#body-three').innerHTML = '<canvas class="page-image js-page-image"></canvas>';
    }""")
    with pytest.raises(LookupError):
        await adapter.capture_page(browser_page)
    assert (await adapter.collect_debug_metadata(browser_page))["native"] is False
    await adapter.get_content_identity(browser_page)
    assert await adapter.capture_page(browser_page) is None
    assert await (await adapter.get_capture_targets(browser_page))[0].count() == 1
    await browser_page.evaluate("""() => {
      const now = document.querySelector('.js-viewer-slider-pagenum-now');
      now.textContent = '3'; document.querySelector('#body-one').style.display = 'none';
      document.querySelector('#body-two').style.display = 'block'; document.querySelector('#body-three').style.display = 'block';
    }""")
    with pytest.raises(LookupError):
        await adapter.get_capture_targets(browser_page)
    await browser_page.evaluate("""() => {
      const now = document.querySelector('.js-viewer-slider-pagenum-now');
      now.textContent = '1'; document.querySelector('#body-one').style.display = 'block';
      document.querySelector('#body-two').style.display = 'none'; document.querySelector('#body-three').style.display = 'none';
    }""")

    previous = await adapter.get_content_identity(browser_page)
    adapter.page_change_timeout_ms = 300
    unchanged = asyncio.create_task(adapter.wait_for_change(browser_page, previous))
    with pytest.raises(PageChangeTimeoutError):
        await unchanged
    adapter.page_change_timeout_ms = 10_000
    await adapter.go_next(browser_page)
    assert await adapter.detect_state(browser_page) is PageState.LOADING
    await _paint_sources(browser_page, "#body-two canvas", include_spacer=True)
    wait_task = asyncio.create_task(adapter.wait_for_change(browser_page, previous))
    await asyncio.sleep(0.25)
    assert not wait_task.done()
    assert await adapter.detect_state(browser_page) is PageState.LOADING
    await _paint_sources(browser_page, "#body-three canvas")
    await wait_task
    spread_identity = await adapter.get_content_identity(browser_page)
    assert spread_identity.page_id == "2,3"
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    spread = await adapter.capture_page(browser_page)
    assert spread is not None and len(spread) == 2
    assert [(item.width, item.height) for item in spread] == [(10, 8), (10, 8)]
    assert await (await adapter.get_capture_targets(browser_page))[0].count() == 1

    previous = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.AD
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.END

    monkeypatch.setattr(
        adapter_module,
        "parse_comicdays_episode_url",
        lambda url: "2" if "changed" in url else "1",
    )
    await browser_page.goto("data:text/html,<html>changed</html>")
    assert await adapter.detect_state(browser_page) is PageState.NEXT_CONTENT


@pytest.mark.parametrize(
    ("case", "jpeg_results", "png_results", "expected_mode", "expected_count", "expect_locator"),
    [
        ("all-jpeg", ["jpeg", "jpeg"], ["png", "png"], "jpeg", 2, False),
        ("one-jpeg-unsafe", ["jpeg", None], ["png", "png"], "reconstructed_png", 2, False),
        ("progressive-source", [None, None], ["png", "png"], "reconstructed_png", 2, False),
        ("unsupported-420", [None, None], ["png", "png"], "reconstructed_png", 2, False),
        ("unsupported-422", [None, None], ["png", "png"], "reconstructed_png", 2, False),
        ("metadata-changed", [None, None], ["png", "png"], "reconstructed_png", 2, False),
        ("png-one-unsafe", [None, None], ["png", None], "locator_fallback", 0, True),
    ],
)
async def test_comicdays_capture_spread_modes_are_atomic(
    browser_page,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    jpeg_results: list[str | None],
    png_results: list[str | None],
    expected_mode: str,
    expected_count: int,
    expect_locator: bool,
) -> None:
    """A two-area spread is captured wholly in one mode or remains uncaptured."""

    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    await browser_page.evaluate(
        """() => {
          document.querySelector('.js-viewer-slider-pagenum-now').textContent = '3';
          document.querySelector('#body-one').style.display = 'none';
          document.querySelector('#body-two').style.display = 'block';
          document.querySelector('#body-three').style.display = 'block';
        }"""
    )
    await _paint_sources(browser_page, "#body-two canvas,#body-three canvas")
    await adapter.get_content_identity(browser_page)

    def fake_result(kind: str) -> CaptureResult:
        return CaptureResult(
            data=kind.encode(),
            width=10,
            height=8,
            mime_type="image/jpeg" if kind == "jpeg" else "image/png",
            file_extension=".jpg" if kind == "jpeg" else ".png",
        )

    jpeg_iter = iter(jpeg_results)
    png_iter = iter(png_results)

    def next_capture(iterator):
        value = next(iterator, None)
        return fake_result(value) if value is not None else None

    monkeypatch.setattr(
        adapter_module,
        "reconstruct_jpeg",
        lambda _raw, _plan: next_capture(jpeg_iter),
    )
    monkeypatch.setattr(
        adapter_module,
        "reconstruct_png",
        lambda _raw, _plan: next_capture(png_iter),
    )
    captures = await adapter.capture_page(browser_page)
    if expect_locator:
        assert captures is None
        assert len(await adapter.get_capture_targets(browser_page)) == 2
    else:
        assert captures is not None and len(captures) == expected_count
        assert {capture.file_extension for capture in captures} == {
            ".jpg" if expected_mode == "jpeg" else ".png"
        }
    debug = await adapter.collect_debug_metadata(browser_page)
    assert debug.get("capture_mode") == expected_mode, case


@pytest.mark.parametrize("_family,case_html,slider_last,positions", PRODUCTION_HOOK_CASES)
async def test_comicdays_production_hook_covers_tail_family_and_body_parity(
    browser_page, _family: str, case_html: str, slider_last: int, positions: list[tuple[int, list[int]]]
) -> None:
    """The shipped hook selects complete single/double bodies for both layouts."""

    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(case_html)
    await _paint_sources(browser_page, "canvas.page-image")
    await browser_page.evaluate(
        """last => { document.querySelector('.js-viewer-slider-pagenum-last').textContent = String(last); }""",
        slider_last,
    )
    for slider, expected_areas in positions:
        await browser_page.evaluate(
            """expected => {
              document.querySelector('.js-viewer-slider-pagenum-now').textContent = String(expected.slider);
              for (const area of document.querySelectorAll('.page-area.js-page-area')) area.style.display = 'none';
              for (const index of expected.areas) {
                const area = document.querySelector(`#body-${index === 1 ? 'one' : index === 2 ? 'two' : index === 3 ? 'three' : 'four'}`);
                if (area) area.style.display = 'block';
              }
            }""",
            {"slider": slider, "areas": expected_areas},
        )
        state = await adapter._active(browser_page)
        assert state["complete"] is True
        assert [row["areaIndex"] for row in state["rows"]] == expected_areas
        captures = await adapter.capture_page(browser_page)
        assert captures is not None and len(captures) == len(expected_areas)


async def test_comicdays_production_hook_handles_front_prefix_and_two_back_tail(
    browser_page,
) -> None:
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(FRONT_PREFIX_TAIL_HTML)
    await _paint_sources(browser_page, "canvas.page-image")

    initial = await adapter._active(browser_page)
    assert initial["complete"] is False
    assert initial["reason"] == "front_link_prefix"
    assert initial["frontPrefix"] is True

    for slider, ids in [(2, ["body-one"]), (4, ["body-two", "body-three"]), (6, ["body-four"])]:
        if slider == 4:
            # The live viewer lazily unmounts earlier canvases while scrolling.
            # Body-area discovery must remain structural, not depend on the
            # first body canvas still being mounted.
            await browser_page.evaluate("document.querySelector('#body-one canvas').remove()")
        await browser_page.evaluate(
            """value => {
              document.querySelector('.js-viewer-slider-pagenum-now').textContent = String(value.slider);
              for (const area of document.querySelectorAll('.page-area')) area.style.display = 'none';
              for (const id of value.ids) document.getElementById(id).style.display = 'block';
            }""",
            {"slider": slider, "ids": ids},
        )
        state = await adapter._active(browser_page)
        assert state["complete"] is True
        expected_indices = {"body-one": 3, "body-two": 4, "body-three": 5, "body-four": 6}
        assert [row["areaIndex"] for row in state["rows"]] == [expected_indices[id] for id in ids]


@pytest.mark.parametrize("half_back_only,odd_body", [(False, False), (True, False), (True, True)])
@pytest.mark.parametrize("lazy_unmount", [False, True])
async def test_comicdays_front_prefix_normalizes_without_clicking_links_and_reaches_end(
    browser_page, monkeypatch: pytest.MonkeyPatch, half_back_only: bool, odd_body: bool,
    lazy_unmount: bool,
) -> None:
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(FRONT_PREFIX_TAIL_HTML)
    if half_back_only:
        await _use_dummy_two_front_leading_tail(browser_page, odd_body=odd_body)
    await _paint_sources(browser_page, "canvas.page-image")
    await browser_page.evaluate(
        """() => {
          window.__frontLinkClicks = 0;
          for (const link of document.querySelectorAll('.front-link-page a')) {
            link.addEventListener('click', () => { window.__frontLinkClicks += 1; });
          }
        }"""
    )

    adapter.page_change_timeout_ms = 500
    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)
    assert identity.page_number == 2
    assert identity.page_id == "3"
    assert await browser_page.evaluate("window.__frontLinkClicks") == 0
    if lazy_unmount:
        await browser_page.evaluate("document.querySelector('#body-one canvas').remove()")

    for expected_id in (("4,5",) if odd_body else ("4,5", "6")):
        previous = identity
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, previous)
        assert await adapter.detect_state(browser_page) is PageState.CONTENT
        identity = await adapter.get_content_identity(browser_page)
        assert identity.page_id == expected_id

    previous = identity
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.AD

    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.END


async def _use_dummy_two_front_leading_tail(page, *, odd_body=False):
    await page.evaluate("""() => {
      document.querySelector('#back-full').remove();
      document.querySelector('.js-viewer-slider-pagenum-last').textContent = '9';
      window.prefixForwardClicks = 0;
      document.querySelector('.js-slide-forward').onclick = () => {
        window.prefixForwardClicks++;
        const now = document.querySelector('.js-viewer-slider-pagenum-now');
        const next = ({1:2, 2:4, 4:6, 6:8, 8:9})[Number(now.textContent)];
        now.textContent = String(next);
        document.querySelector('.js-slide-backward').disabled = false;
        const groups = {2:['body-one'], 4:['body-two','body-three'],
                        6:['body-four'], 8:['back-half','tail-ad'], 9:['viewer-colophon']};
        document.querySelectorAll('.page-area').forEach(a => a.style.display = 'none');
        groups[next].forEach(id => document.getElementById(id).style.display = 'block');
      };
    }""")
    if odd_body:
        await page.evaluate("""() => {
          document.querySelector('#body-four').remove();
          document.querySelector('.js-viewer-slider-pagenum-last').textContent = '8';
          document.querySelector('.js-slide-forward').onclick = () => {
            window.prefixForwardClicks++;
            const now = document.querySelector('.js-viewer-slider-pagenum-now');
            const next = ({1:2, 2:4, 4:6, 6:8})[Number(now.textContent)];
            now.textContent = String(next);
            document.querySelector('.js-slide-backward').disabled = false;
            const groups = {2:['body-one'], 4:['body-two','body-three'],
                            6:['back-half','tail-ad'], 8:['viewer-colophon']};
            document.querySelectorAll('.page-area').forEach(a => a.style.display = 'none');
            groups[next].forEach(id => document.getElementById(id).style.display = 'block');
          };
        }""")


@pytest.mark.parametrize("odd_body", [False, True])
@pytest.mark.parametrize("mutation", [None,
    "document.querySelector('#dummy .page-dummy').appendChild(document.createElement('button'))",
    "document.querySelector('#front-two img').remove()",
    "document.querySelector('#body-two').appendChild(document.createElement('button'))",
    "document.querySelector('#back-half .link-slot').remove()",
    "document.querySelector('.js-viewer-slider-pagenum-last').textContent = '10'",
])
async def test_comicdays_dummy_two_front_leading_tail_requires_exact_structure(
    browser_page, monkeypatch, mutation, odd_body,
):
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.goto("data:text/html,<html></html>")
    await browser_page.set_content(FRONT_PREFIX_TAIL_HTML)
    await _use_dummy_two_front_leading_tail(browser_page, odd_body=odd_body)
    await _paint_sources(browser_page, "canvas.page-image")
    if mutation:
        await browser_page.evaluate(mutation)
    else:
        # Preserve structural identity across lazy unmount and shared-profile rewind.
        await browser_page.evaluate("""() => {
          document.querySelector('#body-two canvas').remove();
          document.querySelector('.js-viewer-slider-pagenum-now').textContent =
            document.querySelector('.js-viewer-slider-pagenum-last').textContent;
          document.querySelectorAll('.page-area').forEach(a => a.style.display = 'none');
          document.querySelector('#viewer-colophon').style.display = 'block';
          document.querySelector('.js-slide-backward').disabled = false;
        }""")
    # The positive case restores and settles the viewer through several real
    # browser round trips; 400 ms races the unchanged normalization deadline on
    # Windows. Keep malformed-layout denial on its short negative budget.
    adapter.page_change_timeout_ms = 1_000 if mutation is None else 150
    if mutation:
        assert (await adapter._active(browser_page)).get("frontPrefixMode") != "dummy-two-front-single"
        with pytest.raises(PageChangeTimeoutError):
            await adapter.initialize(browser_page)
        assert await browser_page.evaluate("window.prefixForwardClicks") == 0
    else:
        await adapter.initialize(browser_page)
        assert (await adapter.get_content_identity(browser_page)).page_id == "3"
        assert await browser_page.evaluate("window.prefixForwardClicks") == 1


async def _dummy_front_double_page(browser_page, monkeypatch, *, odd_body=False):
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(FRONT_PREFIX_TAIL_HTML)
    await browser_page.evaluate("""() => {
      document.querySelector('#front-two').remove(); document.querySelector('#back-full').remove();
      document.querySelector('.js-viewer-slider-pagenum-last').textContent = '8';
      document.querySelector('#body-four').style.cssText = 'display:none;position:absolute;left:300px';
      window.prefixForwardClicks = 0; window.frontLinkClicks = 0;
      document.querySelectorAll('.front-link-page a').forEach(a => a.onclick = () => window.frontLinkClicks++);
      document.querySelector('.js-slide-forward').onclick = () => {
        window.prefixForwardClicks++;
        const now = document.querySelector('.js-viewer-slider-pagenum-now');
        const next = ({1:2, 2:4, 4:6, 6:8})[Number(now.textContent)]; now.textContent = String(next);
        document.querySelector('.js-slide-backward').disabled = false;
        const groups = {2:['body-one','body-two'], 4:['body-three','body-four'],
                        6:['back-half','tail-ad'], 8:['viewer-colophon']};
        document.querySelectorAll('.page-area').forEach(a => a.style.display = 'none');
        groups[next].forEach(id => document.getElementById(id).style.display = 'block');
      };
      document.querySelector('.js-slide-backward').onclick = () => {
        document.querySelector('.js-viewer-slider-pagenum-now').textContent = '1';
        document.querySelectorAll('.page-area').forEach(a => a.style.display = 'none');
        ['dummy','front-one'].forEach(id => document.getElementById(id).style.display = 'block');
        document.querySelector('.js-slide-backward').disabled = true;
      };
    }""")
    if odd_body:
        await browser_page.evaluate("""() => {
          document.querySelector('#body-four').remove();
          document.querySelector('.js-viewer-slider-pagenum-last').textContent = '7';
          document.querySelector('.js-slide-forward').onclick = () => {
            window.prefixForwardClicks++;
            const now = document.querySelector('.js-viewer-slider-pagenum-now');
            const next = ({1:2, 2:4, 4:6})[Number(now.textContent)];
            now.textContent = String(next);
            document.querySelector('.js-slide-backward').disabled = false;
            const groups = {2:['body-one','body-two'], 4:['body-three','back-half'],
                            6:['tail-ad','viewer-colophon']};
            document.querySelectorAll('.page-area').forEach(a => a.style.display = 'none');
            groups[next].forEach(id => document.getElementById(id).style.display = 'block');
          };
        }""")
    await _paint_sources(browser_page, "canvas.page-image")
    return adapter


@pytest.mark.parametrize("lazy_unmount", [False, True])
@pytest.mark.parametrize("resume_at_end", [False, True])
@pytest.mark.parametrize("odd_body", [False, True])
async def test_comicdays_dummy_front_double_prefix_skips_only_prefix_and_reaches_end(
    browser_page, monkeypatch, lazy_unmount, resume_at_end, odd_body,
):
    adapter = await _dummy_front_double_page(browser_page, monkeypatch, odd_body=odd_body)
    initial = await adapter._active(browser_page)
    assert initial.get("reason") == "front_link_prefix"
    assert initial.get("frontPrefixMode") == "dummy-front-double"
    if resume_at_end:
        await browser_page.evaluate("""() => {
          const last = document.querySelector('.js-viewer-slider-pagenum-last').textContent;
          document.querySelector('.js-viewer-slider-pagenum-now').textContent = last;
          document.querySelectorAll('.page-area').forEach(a => a.style.display = 'none');
          document.querySelector('#viewer-colophon').style.display = 'block';
          document.querySelector('.js-slide-backward').disabled = false;
        }""")
    # A rewind followed by the prefix turn needs two real browser clicks.
    adapter.page_change_timeout_ms = 2_000
    await adapter.initialize(browser_page)
    adapter.page_change_timeout_ms = 500
    identity = await adapter.get_content_identity(browser_page)
    assert set(identity.page_id.split(",")) == {"2", "3"}
    assert await browser_page.evaluate("window.prefixForwardClicks") == 1
    assert await browser_page.evaluate("window.frontLinkClicks") == 0
    if lazy_unmount:
        await browser_page.evaluate("document.querySelector('#body-one canvas').remove()")
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    identity = await adapter.get_content_identity(browser_page)
    assert set(identity.page_id.split(",")) == ({"4"} if odd_body else {"4", "5"})
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, identity)
    if not odd_body:
        assert await adapter.detect_state(browser_page) is PageState.AD
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.END
    assert await browser_page.evaluate("window.frontLinkClicks") == 0


@pytest.mark.parametrize("mutation", [
    "document.querySelector('#dummy').appendChild(document.createElement('img'))",
    "document.querySelector('#dummy .page-dummy').appendChild(document.createElement('button'))",
    "document.querySelector('#front-one .page').appendChild(document.createElement('iframe'))",
    "document.querySelector('#body-one').appendChild(document.createElement('div'))",
    "document.querySelector('#back-half .link-page-content').appendChild(document.createElement('img'))",
    "document.querySelector('.js-viewer-slider-pagenum-last').textContent = '9'",
])
@pytest.mark.parametrize("odd_body", [False, True])
async def test_comicdays_malformed_dummy_front_prefix_never_advances(
    browser_page, monkeypatch, mutation, odd_body,
):
    adapter = await _dummy_front_double_page(browser_page, monkeypatch, odd_body=odd_body)
    await browser_page.evaluate(mutation)
    assert (await adapter._active(browser_page)).get("frontPrefixMode") != "dummy-front-double"
    adapter.page_change_timeout_ms = 150
    with pytest.raises(PageChangeTimeoutError):
        await adapter.initialize(browser_page)
    assert await browser_page.evaluate("window.prefixForwardClicks") == 0
    assert await browser_page.evaluate("window.frontLinkClicks") == 0


def _single_front_body_html(*, odd_last: bool) -> str:
    markup = "\n".join(
        line for line in FRONT_PREFIX_TAIL_HTML.split("<script>", 1)[0].splitlines()
        if 'id="dummy"' not in line and 'id="front-two"' not in line
    )
    markup = markup.replace(
        '      <div class="page-area js-page-area" id="back-full"',
        '      <div class="page-area js-page-area" id="body-five" style="display:none">'
        '<canvas class="page-image js-page-image"></canvas></div>\n'
        '      <div class="page-area js-page-area" id="back-full"',
    )
    return markup + """
    <script>
      const oddLast = __ODD_LAST__;
      const now = document.querySelector('.js-viewer-slider-pagenum-now');
      const forward = document.querySelector('.js-slide-forward');
      const backward = document.querySelector('.js-slide-backward');
      const root = document.querySelector('.js-viewer-content');
      const spreads = {
        1: ['front-one', 'body-one'], 3: ['body-two', 'body-three'],
        5: ['body-four', 'body-five'], 7: ['back-full', 'back-half'],
        9: ['tail-ad', 'viewer-colophon'],
      };
      const clipped = {7: 'back-full', 9: 'tail-ad'};
      if (oddLast) {
        document.querySelector('#body-five').remove();
        document.querySelector('.js-viewer-slider-pagenum-last').textContent = '9';
        root.style.cssText = 'position:relative;width:640px;height:320px;overflow:hidden';
        spreads[5] = ['body-four', 'back-full'];
        spreads[7] = ['back-half', 'tail-ad'];
        spreads[9] = ['viewer-colophon'];
      }
      window.forwardClicks = 0;
      window.frontLinkClicks = 0;
      window.showSpread = (slider) => {
        now.textContent = String(slider);
        backward.disabled = slider === 1;
        for (const area of root.children) {
          const index = spreads[slider].indexOf(area.id);
          if (oddLast) {
            const box = 'position:absolute;top:0;width:300px;height:300px';
            area.style.cssText = index >= 0 ? `${box};left:${320 - index * 310}px` :
              area.id === clipped[slider] ? `${box};left:-260px` : 'display:none';
            area.firstElementChild?.style.setProperty('width', '300px');
            area.firstElementChild?.style.setProperty('height', '300px');
          } else {
            area.style.display = index >= 0 ? 'block' : 'none';
          }
        }
      };
      forward.onclick = () => { window.forwardClicks++; showSpread(Number(now.textContent) + 2); };
      backward.onclick = () => showSpread(Number(now.textContent) - 2);
      document.querySelector('.front-link-page a').onclick = (event) => {
        event.preventDefault(); window.frontLinkClicks++;
      };
      showSpread(1);
    </script>
    """.replace("__ODD_LAST__", str(odd_last).lower())


async def _single_front_body_page(
    browser_page, monkeypatch: pytest.MonkeyPatch, *, odd_last: bool = False,
) -> ComicDaysAdapter:
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(_single_front_body_html(odd_last=odd_last))
    await _paint_sources(browser_page, "canvas.page-image")
    return adapter


@pytest.mark.parametrize("resumed", [False, True])
@pytest.mark.parametrize("odd_last", [False, True])
async def test_comicdays_single_front_with_first_body_preserves_every_page(
    browser_page, monkeypatch: pytest.MonkeyPatch, resumed: bool, odd_last: bool,
) -> None:
    adapter = await _single_front_body_page(browser_page, monkeypatch, odd_last=odd_last)
    if resumed:
        await browser_page.evaluate("""() => {
          showSpread(9);
          const first = document.querySelector('#body-one canvas');
          first.remove();
          const backward = document.querySelector('.js-slide-backward');
          const original = backward.onclick;
          backward.onclick = () => {
            original();
            if (document.querySelector('.js-viewer-slider-pagenum-now').textContent === '1') {
              document.querySelector('#body-one').append(first);
            }
          };
        }""")

    adapter.page_change_timeout_ms = 2_000
    await adapter.initialize(browser_page)
    assert await browser_page.evaluate("window.forwardClicks") == 0
    final_body = {"4"} if odd_last else {"4", "5"}
    for slider, indices in [(1, {"1"}), (3, {"2", "3"}), (5, final_body)]:
        assert await adapter.detect_state(browser_page) is PageState.CONTENT
        identity = await adapter.get_content_identity(browser_page)
        assert identity.page_number == slider
        assert set(identity.page_id.split(",")) == indices
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.AD
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.END
    assert await browser_page.evaluate("[window.forwardClicks, window.frontLinkClicks]") == [4, 0]


@pytest.mark.parametrize("mutation", [
    "document.querySelector('#body-one canvas').remove()",
    "document.querySelector('#front-one').append(document.createElement('iframe'))",
    "document.querySelector('#body-four').append(document.createElement('button'))",
    "document.querySelector('#back-full img').remove()",
    "document.querySelector('.js-viewer-slider-pagenum-last').textContent = '11'",
])
@pytest.mark.parametrize("odd_last", [False, True])
async def test_comicdays_single_front_with_first_body_rejects_unproven_start(
    browser_page, monkeypatch: pytest.MonkeyPatch, mutation: str, odd_last: bool,
) -> None:
    adapter = await _single_front_body_page(browser_page, monkeypatch, odd_last=odd_last)
    await browser_page.evaluate(mutation)
    adapter.page_change_timeout_ms = 250
    with pytest.raises(PageChangeTimeoutError):
        await adapter.initialize(browser_page)
    assert await browser_page.evaluate("[window.forwardClicks, window.frontLinkClicks]") == [0, 0]


@pytest.mark.parametrize("odd_last", [False, True])
async def test_comicdays_single_front_with_first_body_requires_tail_before_end(
    browser_page, monkeypatch: pytest.MonkeyPatch, odd_last: bool,
) -> None:
    adapter = await _single_front_body_page(browser_page, monkeypatch, odd_last=odd_last)
    await adapter.initialize(browser_page)
    await browser_page.evaluate("""() => {
      showSpread(5);
      document.querySelector('.js-slide-forward').onclick = () => showSpread(9);
    }""")
    identity = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)
    adapter.page_change_timeout_ms = 400
    with pytest.raises(PageChangeTimeoutError):
        await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is not PageState.END


async def _dummy_front_full_back_page(browser_page, monkeypatch, *, body_first=False) -> ComicDaysAdapter:
    adapter = await _single_front_body_page(browser_page, monkeypatch)
    await browser_page.evaluate("""() => {
      const root = document.querySelector('.js-viewer-content');
      root.insertAdjacentHTML('afterbegin', '<div id="dummy" class="page-area js-page-area"><div class="page-dummy js-page"></div></div>');
      root.style.cssText = 'position:relative;width:640px;height:320px;overflow:hidden';
      const now = document.querySelector('.js-viewer-slider-pagenum-now');
      const forward = document.querySelector('.js-slide-forward');
      const backward = document.querySelector('.js-slide-backward');
      const positions = [1, 2, 4, 6, 8, 10];
      const spreads = {
        1: ['dummy', 'front-one'], 2: ['body-one', 'body-two'],
        4: ['body-three', 'body-four'], 6: ['body-five', 'back-full'],
        8: ['back-half', 'tail-ad'], 10: ['viewer-colophon'],
      };
      const clipped = {1: 'body-one', 8: 'back-full', 10: 'tail-ad'};
      const widths = 'position:absolute;top:0;width:300px;height:300px';
      window.showSpread = (slider) => {
        now.textContent = String(slider);
        backward.disabled = slider === 1;
        for (const area of root.children) {
          const i = spreads[slider].indexOf(area.id);
          area.style.cssText = i >= 0 ? `${widths};left:${320 - i * 310}px` :
            area.id === clipped[slider] ? `${widths};left:-260px` : 'display:none';
          area.firstElementChild?.style.setProperty('width', '300px');
          area.firstElementChild?.style.setProperty('height', '300px');
        }
      };
      forward.onclick = () => { window.forwardClicks++; showSpread(positions[positions.indexOf(Number(now.textContent)) + 1]); };
      backward.onclick = () => showSpread(positions[positions.indexOf(Number(now.textContent)) - 1]);
      showSpread(1);
    }""")
    if body_first:
        await browser_page.evaluate("""() => {
          document.querySelector('#front-one').innerHTML = '<canvas class="page-image js-page-image"></canvas>';
          showSpread(1);
        }""")
        await _paint_sources(browser_page, "#front-one canvas")
    adapter.page_change_timeout_ms = 2_000
    return adapter


@pytest.mark.parametrize("resumed", [False, True])
@pytest.mark.parametrize("body_first", [False, True])
async def test_comicdays_dummy_front_full_back_preserves_body_and_reaches_end(
    browser_page, monkeypatch, resumed, body_first,
) -> None:
    adapter = await _dummy_front_full_back_page(browser_page, monkeypatch, body_first=body_first)
    if resumed:
        await browser_page.evaluate("""() => {
          showSpread(10);
          const canvas = document.querySelector('#body-one canvas');
          canvas.remove();
          const backward = document.querySelector('.js-slide-backward');
          const rewind = backward.onclick;
          backward.onclick = () => {
            rewind();
            if (backward.disabled) document.querySelector('#body-one').append(canvas);
          };
        }""")
    else:
        await browser_page.evaluate("""() => {
          const canvas = document.querySelector('#body-two canvas');
          canvas.remove();
          const forward = document.querySelector('.js-slide-forward');
          const turn = forward.onclick;
          forward.onclick = () => {
            turn();
            setTimeout(() => document.querySelector('#body-two').append(canvas), 300);
            forward.onclick = turn;
          };
        }""")
    await adapter.initialize(browser_page)
    assert await browser_page.evaluate("window.forwardClicks") == int(not body_first)
    steps = ([(1, "1")] if body_first else []) + [(2, "2,3"), (4, "4,5"), (6, "6")]
    for slider, area_ids in steps:
        assert await adapter.detect_state(browser_page) is PageState.CONTENT
        identity = await adapter.get_content_identity(browser_page)
        assert identity.page_number == slider
        assert identity.page_id == area_ids
        captures = await adapter.capture_page(browser_page)
        assert captures is not None and len(captures) == len(area_ids.split(","))
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.AD
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.END
    assert await browser_page.evaluate("[window.forwardClicks, window.frontLinkClicks]") == [5, 0]


async def _body_full_back_page(browser_page, monkeypatch) -> ComicDaysAdapter:
    adapter = await _dummy_front_full_back_page(browser_page, monkeypatch, body_first=True)
    await browser_page.evaluate("""() => {
      document.querySelector('#dummy').remove();
      document.querySelector('#body-five').remove();
      document.querySelector('.js-viewer-slider-pagenum-last').textContent = '9';
      const root=document.querySelector('.js-viewer-content');
      const now=document.querySelector('.js-viewer-slider-pagenum-now');
      const positions=[1,3,5,7,9];
      const spreads={1:['front-one','body-one'],3:['body-two','body-three'],
        5:['body-four','back-full'],7:['back-half','tail-ad'],9:['viewer-colophon']};
      window.showSpread=slider=>{
        now.textContent=String(slider);
        document.querySelector('.js-slide-backward').disabled=slider===1;
        for(const area of root.children){
          const i=spreads[slider].indexOf(area.id);
          area.style.cssText=i>=0?`position:absolute;top:0;width:300px;height:300px;left:${320-i*310}px`:'display:none';
        }
      };
      document.querySelector('.js-slide-forward').onclick=()=>{
        window.forwardClicks++;showSpread(positions[positions.indexOf(Number(now.textContent))+1]);
      };
      document.querySelector('.js-slide-backward').onclick=()=>showSpread(positions[positions.indexOf(Number(now.textContent))-1]);
      showSpread(1);
    }""")
    return adapter


@pytest.mark.parametrize("case", ["normal", "resumed", "delayed", "missing", "skip", "wrong-last", "skip-tail", "hidden-ad"])
async def test_comicdays_body_full_back_preserves_zero_based_body_and_tail(browser_page, monkeypatch, case):
    adapter = await _body_full_back_page(browser_page, monkeypatch)
    if case == "resumed":
        await browser_page.evaluate("showSpread(9)")
    if case in {"delayed", "missing"}:
        await browser_page.evaluate("""delayed=>{
          const canvas=document.querySelector('#front-one canvas');canvas.remove();
          if(delayed)setTimeout(()=>document.querySelector('#front-one').append(canvas),150);
        }""", case == "delayed")
    if case == "wrong-last":
        await browser_page.locator('.js-viewer-slider-pagenum-last').evaluate("n=>n.textContent='11'")
    adapter.page_change_timeout_ms = 250 if case in {"missing", "wrong-last"} else 3_000 if case == "resumed" else 800
    if case in {"missing", "wrong-last"}:
        with pytest.raises(PageChangeTimeoutError):await adapter.initialize(browser_page)
        assert await browser_page.evaluate('window.forwardClicks') == 0
        return
    await adapter.initialize(browser_page)
    adapter.page_change_timeout_ms = 800
    assert await browser_page.evaluate('window.forwardClicks') == 0
    for slider, ids in [(1,"0,1"),(3,"2,3"),(5,"4")]:
        identity = await adapter.get_content_identity(browser_page)
        assert (identity.page_number,identity.page_id) == (slider,ids)
        captures = await adapter.capture_page(browser_page)
        assert captures is not None and len(captures) == len(ids.split(','))
        if case == "skip" and slider == 1:
            await browser_page.evaluate("document.querySelector('.js-slide-forward').onclick=()=>showSpread(5)")
        if case == "skip-tail" and slider == 5:
            await browser_page.evaluate("document.querySelector('.js-slide-forward').onclick=()=>showSpread(9)")
        await adapter.go_next(browser_page)
        if case == "hidden-ad" and slider == 5:
            await browser_page.locator('#tail-ad').evaluate("n=>n.style.display='none'")
            with pytest.raises(PageChangeTimeoutError):await adapter.wait_for_change(browser_page,identity)
            assert await adapter.detect_state(browser_page) is not PageState.END
            return
        if (case == "skip" and slider == 1) or (case == "skip-tail" and slider == 5):
            with pytest.raises(PageChangeTimeoutError):await adapter.wait_for_change(browser_page,identity)
            assert await adapter.detect_state(browser_page) is not PageState.END
            return
        await adapter.wait_for_change(browser_page,identity)
    assert await adapter.detect_state(browser_page) is PageState.AD
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page,identity)
    assert await adapter.detect_state(browser_page) is PageState.END
    assert await browser_page.evaluate('[window.forwardClicks,window.frontLinkClicks]') == [4,0]


@pytest.mark.parametrize("startup", ["delayed", "missing", "skip"])
async def test_comicdays_dummy_body_first_waits_for_first_canvas_and_rejects_skips(
    browser_page, monkeypatch, startup,
) -> None:
    adapter = await _dummy_front_full_back_page(browser_page, monkeypatch, body_first=True)
    if startup != "skip":
        await browser_page.evaluate("""delayed => {
          const canvas = document.querySelector('#front-one canvas');
          canvas.remove();
          if (delayed) setTimeout(() => document.querySelector('#front-one').append(canvas), 150);
        }""", startup == "delayed")
    adapter.page_change_timeout_ms = 800 if startup == "delayed" else 250
    if startup == "missing":
        with pytest.raises(PageChangeTimeoutError):
            await adapter.initialize(browser_page)
    else:
        await adapter.initialize(browser_page)
        assert (await adapter.get_content_identity(browser_page)).page_id == "1"
    assert await browser_page.evaluate("window.forwardClicks") == 0
    if startup == "skip":
        identity = await adapter.get_content_identity(browser_page)
        await browser_page.evaluate("""() => {
          document.querySelector('.js-slide-forward').onclick = () => showSpread(4);
        }""")
        await adapter.go_next(browser_page)
        with pytest.raises(PageChangeTimeoutError, match="skipped a spread"):
            await adapter.wait_for_change(browser_page, identity)


@pytest.mark.parametrize("mutation", [None, "missing_body", "skip_tail", "hidden_ad", "wrong_last"])
async def test_comicdays_dummy_body_odd_count_preserves_body_and_tail(
    browser_page, monkeypatch, mutation,
) -> None:
    adapter = await _dummy_front_full_back_page(browser_page, monkeypatch, body_first=True)
    await browser_page.evaluate("""() => {
      document.querySelector('#body-five').remove();
      document.querySelector('.js-viewer-slider-pagenum-last').textContent = '9';
      const root = document.querySelector('.js-viewer-content');
      const now = document.querySelector('.js-viewer-slider-pagenum-now');
      const positions = [1, 2, 4, 6, 8];
      const spreads = {1: ['dummy', 'front-one'], 2: ['body-one', 'body-two'],
        4: ['body-three', 'body-four'], 6: ['back-full', 'back-half'],
        8: ['tail-ad', 'viewer-colophon']};
      window.showSpread = slider => {
        now.textContent = String(slider);
        document.querySelector('.js-slide-backward').disabled = slider === 1;
        for (const area of root.children) {
          const i = spreads[slider].indexOf(area.id);
          area.style.cssText = i >= 0 ? `position:absolute;top:0;width:300px;height:300px;left:${320-i*310}px` : 'display:none';
        }
      };
      document.querySelector('.js-slide-forward').onclick = () => {
        window.forwardClicks++; showSpread(positions[positions.indexOf(Number(now.textContent)) + 1]);
      };
      showSpread(1);
    }""")
    if mutation == "wrong_last":
        await browser_page.locator('.js-viewer-slider-pagenum-last').evaluate("n => n.textContent = '11'")
        adapter.page_change_timeout_ms = 250
        with pytest.raises(PageChangeTimeoutError):
            await adapter.initialize(browser_page)
        return
    await adapter.initialize(browser_page)
    assert await browser_page.evaluate('window.forwardClicks') == 0
    for slider, ids in [(1, "1"), (2, "2,3"), (4, "4,5")]:
        identity = await adapter.get_content_identity(browser_page)
        assert (identity.page_number, identity.page_id) == (slider, ids)
        assert await adapter.detect_state(browser_page) is PageState.CONTENT
        captures = await adapter.capture_page(browser_page)
        assert captures is not None and len(captures) == len(ids.split(','))
        if slider == 4 and mutation == "skip_tail":
            await browser_page.locator('.js-slide-forward').evaluate('n => n.onclick = () => showSpread(8)')
        if slider == 1 and mutation == "missing_body":
            await browser_page.locator('#body-two canvas').evaluate('n => n.remove()')
        await adapter.go_next(browser_page)
        adapter.page_change_timeout_ms = 800
        if (slider == 1 and mutation == "missing_body") or (slider == 4 and mutation == "skip_tail"):
            adapter.page_change_timeout_ms = 350
            with pytest.raises(PageChangeTimeoutError):
                await adapter.wait_for_change(browser_page, identity)
            assert await adapter.detect_state(browser_page) is not PageState.END
            return
        await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.AD
    await adapter.go_next(browser_page)
    if mutation == "hidden_ad":
        await browser_page.locator('#tail-ad').evaluate("n => n.style.display = 'none'")
        with pytest.raises(PageChangeTimeoutError):
            await adapter.wait_for_change(browser_page, identity)
        assert await adapter.detect_state(browser_page) is not PageState.END
        return
    await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.END
    assert await browser_page.evaluate('[window.forwardClicks, window.frontLinkClicks]') == [4, 0]


@pytest.mark.parametrize("mutation", [
    "document.querySelector('#dummy .page-dummy').appendChild(document.createElement('button'))",
    "document.querySelector('#front-one').appendChild(document.createElement('iframe'))",
    "document.querySelector('#body-five').appendChild(document.createElement('button'))",
    "document.querySelector('#back-full img').remove()",
    "document.querySelector('#tail-ad iframe').remove()",
    "document.querySelector('#body-one').style.left = '320px'",
    "document.querySelector('.js-viewer-slider-pagenum-last').textContent = '9'",
])
@pytest.mark.parametrize("body_first", [False, True])
async def test_comicdays_dummy_front_full_back_rejects_malformed_layout(
    browser_page, monkeypatch, mutation, body_first,
) -> None:
    adapter = await _dummy_front_full_back_page(browser_page, monkeypatch, body_first=body_first)
    await browser_page.evaluate(mutation)
    adapter.page_change_timeout_ms = 350
    with pytest.raises(PageChangeTimeoutError):
        await adapter.initialize(browser_page)
    assert await browser_page.evaluate("[window.forwardClicks, window.frontLinkClicks]") == [0, 0]


@pytest.mark.parametrize("body_first", [False, True])
async def test_comicdays_dummy_front_full_back_rejects_skipped_tail(browser_page, monkeypatch, body_first) -> None:
    adapter = await _dummy_front_full_back_page(browser_page, monkeypatch, body_first=body_first)
    await adapter.initialize(browser_page)
    await browser_page.evaluate("""() => {
      showSpread(6);
      document.querySelector('.js-slide-forward').onclick = () => showSpread(10);
    }""")
    identity = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)
    adapter.page_change_timeout_ms = 500
    with pytest.raises(PageChangeTimeoutError):
        await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is not PageState.END


async def _two_front_half_back_page(browser_page, monkeypatch) -> ComicDaysAdapter:
    adapter = await _single_front_body_page(browser_page, monkeypatch)
    await browser_page.evaluate("""() => {
      const root = document.querySelector('.js-viewer-content');
      const front = document.querySelector('#front-one');
      const secondFront = front.cloneNode(true);
      secondFront.id = 'front-two';
      secondFront.querySelector('a').onclick = front.querySelector('a').onclick;
      front.after(secondFront);
      document.querySelector('#back-full').remove();
      root.style.cssText = 'position:relative;width:640px;height:320px;overflow:hidden';
      const spreads = {
        1: ['front-one', 'front-two'], 3: ['body-one', 'body-two'],
        5: ['body-three', 'body-four'], 7: ['body-five', 'back-half'],
        9: ['tail-ad', 'viewer-colophon'],
      };
      const neighbors = {1: 'body-one', 9: 'back-half'};
      const geometry = 'position:absolute;top:0;width:300px;height:300px';
      const now = document.querySelector('.js-viewer-slider-pagenum-now');
      const backward = document.querySelector('.js-slide-backward');
      window.showSpread = (slider) => {
        now.textContent = String(slider);
        backward.disabled = slider === 1;
        for (const area of root.children) {
          const index = spreads[slider].indexOf(area.id);
          area.style.cssText = index >= 0 ? `${geometry};left:${320 - index * 310}px` :
            area.id === neighbors[slider] ? `${geometry};left:-260px` : 'display:none';
          area.firstElementChild?.style.setProperty('width', '300px');
          area.firstElementChild?.style.setProperty('height', '300px');
        }
      };
      showSpread(1);
    }""")
    adapter.page_change_timeout_ms = 2_000
    return adapter


@pytest.mark.parametrize("resumed", [False, True])
async def test_comicdays_two_front_half_back_preserves_body_and_reaches_end(
    browser_page, monkeypatch, resumed: bool,
) -> None:
    adapter = await _two_front_half_back_page(browser_page, monkeypatch)
    await browser_page.evaluate("""resumed => {
      if (resumed) showSpread(9);
      const bodies = [...document.querySelectorAll('canvas.page-image')].map(canvas => [canvas.parentElement, canvas]);
      for (const [, canvas] of bodies) canvas.remove();
      const forward = document.querySelector('.js-slide-forward');
      const turn = forward.onclick;
      forward.onclick = () => {
        turn();
        for (const [area, canvas] of bodies) {
          if (area.style.display !== 'none') {
            setTimeout(() => area.append(canvas), 250);
          } else {
            canvas.remove();
          }
        }
      };
    }""", resumed)
    await adapter.initialize(browser_page)
    assert await browser_page.evaluate("window.forwardClicks") == 1
    for slider, indices in [(3, "2,3"), (5, "4,5"), (7, "6")]:
        assert await adapter.detect_state(browser_page) is PageState.CONTENT
        identity = await adapter.get_content_identity(browser_page)
        assert (identity.page_number, identity.page_id) == (slider, indices)
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.END
    assert await browser_page.evaluate("[window.forwardClicks, window.frontLinkClicks]") == [4, 0]


@pytest.mark.parametrize("mutation", [
    "document.querySelector('#front-two').style.display = 'none'",
    "document.querySelector('#body-five').append(document.createElement('button'))",
    "document.querySelector('#back-half img').remove()",
])
async def test_comicdays_two_front_half_back_rejects_unproven_prefix(
    browser_page, monkeypatch, mutation: str,
) -> None:
    adapter = await _two_front_half_back_page(browser_page, monkeypatch)
    await browser_page.evaluate(mutation)
    adapter.page_change_timeout_ms = 350
    with pytest.raises(PageChangeTimeoutError):
        await adapter.initialize(browser_page)
    assert await browser_page.evaluate("[window.forwardClicks, window.frontLinkClicks]") == [0, 0]


@pytest.mark.parametrize("skip_last_body", [False, True])
async def test_comicdays_two_front_half_back_requires_last_body_and_visible_terminal_pair(
    browser_page, monkeypatch, skip_last_body: bool,
) -> None:
    adapter = await _two_front_half_back_page(browser_page, monkeypatch)
    await adapter.initialize(browser_page)
    await browser_page.evaluate("""skipLastBody => {
      showSpread(skipLastBody ? 5 : 7);
      document.querySelector('.js-slide-forward').onclick = () => {
        showSpread(9);
        if (!skipLastBody) document.querySelector('#tail-ad').style.display = 'none';
      };
    }""", skip_last_body)
    identity = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)
    adapter.page_change_timeout_ms = 500
    with pytest.raises(PageChangeTimeoutError):
        await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is not PageState.END


async def test_comicdays_two_front_double_prefix_normalizes_to_first_spread(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(FRONT_PREFIX_DOUBLE_TAIL_HTML)
    await _paint_sources(browser_page, "canvas.page-image")
    await browser_page.evaluate(
        """() => {
          window.__frontLinkClicks = 0;
          for (const link of document.querySelectorAll('.front-link-page a')) {
            link.addEventListener('click', () => { window.__frontLinkClicks += 1; });
          }
        }"""
    )

    initial = await adapter._active(browser_page)
    assert initial["complete"] is False
    assert initial["reason"] == "front_link_prefix"
    assert initial["frontPrefix"] is True
    assert initial["frontPrefixMode"] == "two-front-double"

    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)
    assert identity.page_number == 3
    assert set(identity.page_id.split(",")) == {"2", "3"}
    assert await browser_page.evaluate("window.__frontLinkClicks") == 0

    previous = identity
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    identity = await adapter.get_content_identity(browser_page)
    assert identity.page_number == 4
    assert set(identity.page_id.split(",")) == {"4", "5"}

    previous = identity
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.AD

    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.END
    assert await browser_page.evaluate("window.__frontLinkClicks") == 0


@pytest.mark.parametrize("missing_ad", [False, True])
async def test_comicdays_two_front_series_like_requires_both_tail_spreads(
    browser_page, monkeypatch: pytest.MonkeyPatch, missing_ad: bool
) -> None:
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(TWO_FRONT_SERIES_LIKE_TAIL_HTML)
    await _paint_sources(browser_page, "canvas.page-image")
    await browser_page.evaluate(
        """() => {
          window.nonbodyClicks = 0;
          for (const element of document.querySelectorAll('.image-container a, .image-container button')) {
            element.addEventListener('click', () => window.nonbodyClicks++);
          }
        }"""
    )
    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)
    assert identity.page_number == 3 and identity.page_id == "2,3"
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, identity)
    identity = await adapter.get_content_identity(browser_page)
    assert identity.page_number == 5 and identity.page_id == "4,5"

    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, identity)
    assert await adapter.detect_state(browser_page) is PageState.AD
    if missing_ad:
        await browser_page.evaluate(
            """() => document.querySelector('.js-slide-forward').addEventListener('click', () => {
              document.querySelector('#tail-ad').style.display = 'none';
            }, {once: true})"""
        )
        adapter.page_change_timeout_ms = 500
        await adapter.go_next(browser_page)
        with pytest.raises(PageChangeTimeoutError):
            await adapter.wait_for_change(browser_page, identity)
        assert await adapter.detect_state(browser_page) is PageState.LOADING
        assert await browser_page.evaluate("window.visitedSliders") == [3, 5, 7, 9]
    else:
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, identity)
        assert await adapter.detect_state(browser_page) is PageState.AD
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, identity)
        assert await adapter.detect_state(browser_page) is PageState.END
        assert await browser_page.evaluate("window.visitedSliders") == [3, 5, 7, 9, 11]
    assert await browser_page.evaluate("window.nonbodyClicks") == 0


async def test_comicdays_long_two_front_prefix_survives_lazy_unmount_and_reaches_end(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(LONG_FRONT_PREFIX_TAIL_HTML)
    await _paint_sources(browser_page, "canvas.page-image")
    await browser_page.evaluate(
        """() => {
          window.__frontLinkClicks = 0;
          for (const link of document.querySelectorAll('.front-link-page a')) {
            link.addEventListener('click', () => { window.__frontLinkClicks += 1; });
          }
        }"""
    )

    initial = await adapter._active(browser_page)
    assert initial["reason"] == "front_link_prefix"
    assert initial["frontPrefixMode"] == "two-front-double"

    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)
    assert identity.page_number == 3
    assert set(identity.page_id.split(",")) == {"2", "3"}

    for expected_ids in ({"16", "17"}, {"40", "41"}):
        previous = identity
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, previous)
        assert await adapter.detect_state(browser_page) is PageState.CONTENT
        identity = await adapter.get_content_identity(browser_page)
        assert set(identity.page_id.split(",")) == expected_ids

    # A partly clipped neighboring body area must not become a third selected page.
    await browser_page.evaluate(
        """() => {
          const partial = document.querySelector('#body-39');
          partial.style.display = 'block'; partial.style.left = '-290px';
        }"""
    )
    state = await adapter._active(browser_page)
    assert state["complete"] is True
    assert {row["areaIndex"] for row in state["rows"]} == {40, 41}

    previous = identity
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    identity = await adapter.get_content_identity(browser_page)
    assert identity.page_id == "42"

    previous = identity
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.AD

    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.END
    assert await browser_page.evaluate("window.__frontLinkClicks") == 0


@pytest.mark.parametrize("mutation", ["missing_front", "extra_front", "blank_prefix"])
async def test_comicdays_two_front_double_prefix_rejects_ambiguous_prefix(
    browser_page, mutation: str,
) -> None:
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(FRONT_PREFIX_DOUBLE_TAIL_HTML)
    if mutation == "missing_front":
        await browser_page.evaluate("document.querySelector('#front-two').remove()")
    elif mutation == "extra_front":
        await browser_page.evaluate(
            """() => document.querySelector('#body-one').insertAdjacentHTML(
              'beforebegin',
              '<div class="page-area js-page-area"><div class="page js-page front-link-page link-page js-link-page js-front-link-page link-page-full"><div class="link-page-content"><div class="link-slot"><img><a href="https://example.test/extra">front</a></div></div></div></div>'
            )"""
        )
    else:
        await browser_page.evaluate(
            """() => document.querySelector('#body-one').insertAdjacentHTML(
              'beforebegin',
              '<div class="page-area js-page-area"><div class="page js-page unknown-panel">unknown</div></div>'
            )"""
        )
    state = await adapter._active(browser_page)
    assert state["complete"] is False
    assert state["reason"] == "unknown_body_layout"


async def test_comicdays_front_prefix_rewinds_shared_state_before_advancing(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(FRONT_PREFIX_TAIL_HTML)
    await _paint_sources(browser_page, "canvas.page-image")
    await browser_page.evaluate(
        """() => {
          window.__frontLinkClicks = 0;
          for (const link of document.querySelectorAll('.front-link-page a')) {
            link.addEventListener('click', () => { window.__frontLinkClicks += 1; });
          }
          const now = document.querySelector('.js-viewer-slider-pagenum-now');
          now.textContent = '4';
          for (const area of document.querySelectorAll('.page-area')) area.style.display = 'none';
          document.querySelector('#body-two').style.display = 'block';
          document.querySelector('#body-three').style.display = 'block';
          document.querySelector('.js-slide-backward').disabled = false;
        }"""
    )

    await adapter.initialize(browser_page)
    identity = await adapter.get_content_identity(browser_page)
    assert identity.page_number == 2
    assert identity.page_id == "3"
    assert await browser_page.evaluate("window.__frontLinkClicks") == 0


@pytest.mark.parametrize("mutation", ["back_full", "back_half", "ad", "colophon"])
async def test_comicdays_front_prefix_tail_rejects_malformed_resources(
    browser_page, mutation: str,
) -> None:
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(FRONT_PREFIX_TAIL_HTML)
    await _paint_sources(browser_page, "canvas.page-image")
    adapter._episode_id = "1"
    await browser_page.evaluate(
        """() => {
          document.querySelector('.js-viewer-slider-pagenum-now').textContent = '6';
          for (const area of document.querySelectorAll('.page-area')) area.style.display = 'none';
          document.querySelector('#body-four').style.display = 'block';
        }""",
    )
    previous = await adapter.get_content_identity(browser_page)
    await browser_page.evaluate(
        """mutation => {
          if (mutation === 'back_full') document.querySelector('#back-full img').remove();
          if (mutation === 'back_half') document.querySelector('#back-half .link-slot').remove();
          if (mutation === 'ad') document.querySelector('#tail-ad .js-page-ad').append(document.createElement('span'));
          if (mutation === 'colophon') document.querySelector('#viewer-colophon .back-matter').append(document.createElement('span'));
        }""",
        mutation,
    )
    await adapter.go_next(browser_page)
    adapter.page_change_timeout_ms = 300
    with pytest.raises(PageChangeTimeoutError):
        await adapter.wait_for_change(browser_page, previous)


async def test_comicdays_initialize_rewinds_from_colophon_before_first_ready_spread(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch, initialize=False)
    await browser_page.evaluate("""() => {
      const now = document.querySelector('.js-viewer-slider-pagenum-now');
      const one = document.querySelector('#body-one');
      const end = document.querySelector('#viewer-colophon');
      const back = document.querySelector('.js-slide-backward');
      now.textContent = '7'; document.querySelector('.js-viewer-slider-pagenum-last').textContent = '8';
      one.style.display = 'none'; end.style.display = 'block';
      back.disabled = false;
      back.onclick = () => {
        now.textContent = '1'; one.style.display = 'block'; end.style.display = 'none'; back.disabled = true;
      };
    }""")
    await adapter.initialize(browser_page)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    identity = await adapter.get_content_identity(browser_page)
    assert identity.page_number == 1
    assert identity.page_id == "1"


async def test_comicdays_known_tail_ad_then_colophon_never_enters_tail_content(
    browser_page,
) -> None:
    await browser_page.set_content(TAIL_HTML)
    adapter = ComicDaysAdapter()
    adapter._episode_id = "1"
    previous = ContentIdentity(page_id="16,17", page_number=17, source_id="1", fingerprint="body")
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.AD
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.END


async def test_comicdays_active_requires_explicit_complete_flag(browser_page) -> None:
    await browser_page.set_content(TAIL_HTML)
    await browser_page.evaluate("() => { delete window.__tailState.complete; }")
    adapter = ComicDaysAdapter()
    adapter._episode_id = "1"
    state = await adapter._active(browser_page)
    assert state["rows"]
    assert state["complete"] is False
    assert state["ready"] is False




@pytest.mark.parametrize("ad_iframes", [2, 1])
async def test_comicdays_leading_area_tail_variant_reaches_end(browser_page, ad_iframes: int) -> None:
    await browser_page.set_content(OFFSET_TAIL_HTML)
    if ad_iframes == 1:
        await browser_page.evaluate("""() => {
          document.querySelector('.js-page-ad .ad-nav-area-wrap').innerHTML =
            '<div class="js-ad-container"><iframe></iframe></div><div class="js-ad-container"></div>';
        }""")
    adapter = ComicDaysAdapter()
    adapter._episode_id = "1"
    previous = ContentIdentity(page_id="17", page_number=17, source_id="1", fingerprint="body")
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.AD
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.END
    trace = (await adapter.collect_debug_metadata(browser_page))["transition_trace"]
    assert [event["phase"] for event in trace].count("click_returned") == 2
    assert [event["phase"] for event in trace].count("wait_completed") == 2
    ads = [event for event in trace if event["phase"] == "nonbody_observation"]
    assert any(event["tail_matches"] for event in ads)
    assert any(event["colophon_matches"] for event in ads)
    assert any(event["ads"][0]["iframeCount"] == ad_iframes for event in ads)


async def test_comicdays_series_like_tail_variant_reaches_end(browser_page) -> None:
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(SERIES_LIKE_TAIL_HTML)
    await _paint_sources(browser_page, "canvas.page-image")
    adapter._episode_id = "1"

    identity = await adapter.get_content_identity(browser_page)
    assert identity.page_id == "1"
    for expected_id in ("2,3", "4"):
        previous = identity
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, previous)
        assert await adapter.detect_state(browser_page) is PageState.CONTENT
        identity = await adapter.get_content_identity(browser_page)
        assert identity.page_id == expected_id

    previous = identity
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.AD
    assert adapter._last_transition_observation["tailVariant"] == "series-like-tail"

    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.END


async def test_comicdays_recommendation_colophon_is_known_terminal_shape(browser_page) -> None:
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(SERIES_LIKE_RECOMMENDATION_TAIL_HTML)
    await _paint_sources(browser_page, "canvas.page-image")
    adapter._episode_id = "1"

    identity = await adapter.get_content_identity(browser_page)
    for expected_id in ("2,3", "4"):
        previous = identity
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, previous)
        assert await adapter.detect_state(browser_page) is PageState.CONTENT
        identity = await adapter.get_content_identity(browser_page)
        assert identity.page_id == expected_id

    previous = identity
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.AD
    assert adapter._last_transition_observation["colophon"]["colophonShape"] == "standard-recommendation"

    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.END


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_marker",
        "extra_image",
        "extra_canvas",
        "extra_button",
        "extra_series_child",
    ],
)
async def test_comicdays_series_like_tail_requires_exact_shape(browser_page, mutation: str) -> None:
    await browser_page.goto("data:text/html,<html></html>")
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(SERIES_LIKE_TAIL_HTML)
    await browser_page.evaluate(
        """mutation => {
          const page = document.querySelector('#series-like .series-like-page');
          if (mutation === 'missing_marker') page.classList.remove('js-show-after-load');
          if (mutation === 'extra_image') page.querySelector('.series-like-content').append(document.createElement('img'));
          if (mutation === 'extra_canvas') page.querySelector('.series-like-content').append(document.createElement('canvas'));
          if (mutation === 'extra_button') page.querySelector('.series-like-content').append(document.createElement('button'));
          if (mutation === 'extra_series_child') page.append(document.createElement('span'));
        }""",
        mutation,
    )
    state = await adapter._active(browser_page)
    assert state["complete"] is False
    assert state["reason"] == "unknown_body_layout"


async def test_comicdays_point_gettable_colophon_variant_reaches_end(browser_page) -> None:
    await browser_page.set_content(POINT_GETTABLE_OFFSET_TAIL_HTML)
    await browser_page.evaluate(
        """() => {
          window.__forwardClicks = 0;
          document.querySelector('.js-slide-forward').addEventListener('click', () => {
            window.__forwardClicks += 1;
          });
        }""",
    )
    adapter = ComicDaysAdapter()
    adapter._episode_id = "1"
    previous = ContentIdentity(page_id="17", page_number=17, source_id="1", fingerprint="body")
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.AD
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.END
    assert await browser_page.evaluate("window.__forwardClicks") == 2


@pytest.mark.parametrize("mutation", ["missing_marker", "images10", "images12", "canvas", "iframe", "extra_child"])
async def test_comicdays_point_gettable_colophon_requires_exact_shape(
    browser_page, mutation: str,
) -> None:
    await browser_page.set_content(POINT_GETTABLE_OFFSET_TAIL_HTML)
    scripts = {
        "missing_marker": "document.querySelector('#viewer-colophon').classList.remove('point-gettable-episode')",
        "images10": "document.querySelector('#viewer-colophon .back-matter-content img').remove()",
        "images12": "document.querySelector('#viewer-colophon .back-matter-content').append(document.createElement('img'))",
        "canvas": "document.querySelector('#viewer-colophon .back-matter-content').append(document.createElement('canvas'))",
        "iframe": "document.querySelector('#viewer-colophon .back-matter-content').append(document.createElement('iframe'))",
        "extra_child": "document.querySelector('#viewer-colophon .back-matter').append(document.createElement('span'))",
    }
    await browser_page.evaluate(scripts[mutation])
    adapter = ComicDaysAdapter()
    adapter._episode_id = "1"
    adapter.page_change_timeout_ms = 200
    with pytest.raises(PageChangeTimeoutError):
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(
            browser_page,
            ContentIdentity(page_id="17", page_number=17, source_id="1", fingerprint="body"),
        )


async def test_comicdays_direct_colophon_terminal_variant_reaches_end(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The observed final-body-to-slider-22 transition is terminal directly."""

    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    await browser_page.goto("data:text/html,<html></html>")
    await browser_page.set_content(DIRECT_TERMINAL_HTML)
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(DIRECT_TERMINAL_HTML)
    await _paint_sources(browser_page, "#body-final canvas")
    adapter._episode_id = "1"
    previous = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.END


async def test_comicdays_known_tail_uses_actual_pre_advance_and_rejects_stall(
    browser_page,
) -> None:
    await browser_page.set_content(TAIL_HTML)
    adapter = ComicDaysAdapter()
    adapter._episode_id = "1"
    previous = ContentIdentity(page_id="16,17", page_number=17, source_id="1", fingerprint="body")
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is PageState.AD
    adapter.page_change_timeout_ms = 200
    await adapter.go_next(browser_page)
    await browser_page.evaluate("""() => {
      window.__tailState = {sliderNow:19, sliderLast:21, colophon:false, complete:false, rows:[]};
      document.querySelector('#viewer-colophon').style.display='none';
      document.querySelector('.js-back-link-page').style.left='0px';
      document.querySelector('.js-page-ad').style.left='310px';
      document.querySelector('.js-slide-forward').onclick = () => {};
    }""")
    with pytest.raises(PageChangeTimeoutError):
        await adapter.wait_for_change(browser_page, previous)


async def test_comicdays_nonbody_mismatched_slider_snapshot_resets_stability(
    browser_page, monkeypatch: pytest.MonkeyPatch,
) -> None:
    await browser_page.set_content(TAIL_HTML)
    adapter = ComicDaysAdapter()
    adapter._episode_id = "1"
    original = adapter._nonbody_observation

    async def mismatched(page, **kwargs):
        observation = await original(page, **kwargs)
        observation["sliderNow"] = int(observation["sliderNow"]) - 2
        return observation

    monkeypatch.setattr(adapter, "_nonbody_observation", mismatched)
    adapter.page_change_timeout_ms = 200
    with pytest.raises(PageChangeTimeoutError):
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(
            browser_page,
            ContentIdentity(page_id="16,17", page_number=17, source_id="1", fingerprint="body"),
        )
    trace = (await adapter.collect_debug_metadata(browser_page))["transition_trace"]
    assert trace[-1]["phase"] == "wait_failed"
    assert trace[-1]["error_type"] == "PageChangeTimeoutError"
    assert any(event["phase"] == "nonbody_observation" and not event["tail_matches"] for event in trace)


async def test_comicdays_colophon_without_validated_transition_is_not_end(browser_page) -> None:
    await browser_page.set_content(TAIL_HTML)
    await browser_page.evaluate("""() => {
      window.__tailState = {sliderNow:21, sliderLast:21, colophon:true, complete:false, rows:[]};
      document.querySelector('.js-viewer-slider-pagenum-now').textContent = '21';
      document.querySelector('#viewer-colophon').style.display='block';
      document.querySelector('#viewer-colophon').style.left='0px';
    }""")
    adapter = ComicDaysAdapter()
    adapter._episode_id = "1"
    assert await adapter.detect_state(browser_page) is not PageState.END


@pytest.mark.parametrize("mutation", ["unknown", "blank", "paid", "mixed", "unknown_area"])
async def test_comicdays_unknown_or_mixed_nonbody_tail_fails_closed(
    browser_page, mutation: str,
) -> None:
    await browser_page.set_content(TAIL_HTML)
    if mutation == "unknown":
        extra = '<div class="page js-page unknown-panel" style="position:absolute;left:620px;top:0;width:100px;height:100px"></div>'
    elif mutation == "blank":
        extra = '<div class="page js-page" style="position:absolute;left:620px;top:0;width:100px;height:100px"></div>'
    elif mutation == "paid":
        extra = '<div class="page js-page paid-panel" style="position:absolute;left:620px;top:0;width:100px;height:100px">購入して読む</div>'
    elif mutation == "mixed":
        extra = '<div class="page js-page" style="position:absolute;left:620px;top:0;width:100px;height:100px"><canvas></canvas></div>'
    else:
        extra = '<div class="page-area js-page-area" style="display:block;position:absolute;left:620px;top:0;width:100px;height:100px"></div>'
    await browser_page.locator("section.viewer.js-viewer").evaluate("(node, html) => node.insertAdjacentHTML('beforeend', html)", extra)
    adapter = ComicDaysAdapter()
    adapter._episode_id = "1"
    adapter.page_change_timeout_ms = 200
    with pytest.raises(PageChangeTimeoutError):
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(
            browser_page,
            ContentIdentity(page_id="16,17", page_number=17, source_id="1", fingerprint="body"),
        )


@pytest.mark.parametrize(
    "mutation",
    ["back_extra", "back_missing", "ad_extra", "colophon_extra", "resources1", "resources3", "blank", "unknown", "paid"],
)
async def test_comicdays_terminal_resource_shape_must_match_observation(
    browser_page, monkeypatch: pytest.MonkeyPatch, mutation: str,
) -> None:
    await browser_page.goto("data:text/html,<html></html>")
    await browser_page.set_content(DIRECT_TERMINAL_HTML)
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(DIRECT_TERMINAL_HTML)
    await _paint_sources(browser_page, "#body-final canvas")
    adapter._episode_id = "1"
    previous = await adapter.get_content_identity(browser_page)
    if mutation == "back_extra":
        script = "document.querySelector('.js-back-link-page').append(document.createElement('span'))"
    elif mutation == "back_missing":
        script = "document.querySelector('.js-back-link-page img').remove()"
    elif mutation == "ad_extra":
        script = "document.querySelector('.js-page-ad').append(document.createElement('span'))"
    elif mutation == "colophon_extra":
        script = "document.querySelector('#viewer-colophon .back-matter').append(document.createElement('span'))"
    elif mutation == "resources1":
        script = "document.querySelector('#viewer-colophon .back-matter-content img').remove()"
    elif mutation == "resources3":
        script = "document.querySelector('#viewer-colophon .back-matter-content').append(document.createElement('img'))"
    elif mutation == "blank":
        script = "document.querySelector('.image-container').insertAdjacentHTML('beforeend', '<div class=\"page-area js-page-area\" style=\"display:block;pointer-events:none;position:absolute;left:0;top:0;width:300px;height:300px\"></div>')"
    elif mutation == "unknown":
        script = "document.querySelector('.image-container').insertAdjacentHTML('beforeend', '<div class=\"page-area js-page-area\" style=\"display:block;pointer-events:none;position:absolute;left:0;top:0;width:300px;height:300px\"><div class=\"page js-page unknown-panel\"></div></div>')"
    else:
        script = "document.querySelector('.image-container').insertAdjacentHTML('beforeend', '<div class=\"page-area js-page-area\" style=\"display:block;pointer-events:none;position:absolute;left:0;top:0;width:300px;height:300px\"><div class=\"page js-page paid-panel\">paid</div></div>')"
    await browser_page.evaluate(script)
    await adapter.go_next(browser_page)
    adapter.page_change_timeout_ms = 200
    with pytest.raises(PageChangeTimeoutError):
        await adapter.wait_for_change(browser_page, previous)


@pytest.mark.parametrize("case_html", [TAIL_HTML, OFFSET_TAIL_HTML], ids=["legacy", "leading"])
@pytest.mark.parametrize(
    "mutation",
    ["back_img1", "back_img3", "ad_iframe1", "ad_iframe3",
     "ad_iframe1_container1", "ad_iframe1_container3", "ad_iframe3_container2",
     "ad_iframe0_container2"],
)
async def test_comicdays_both_tail_families_reject_wrong_resource_counts(
    browser_page, case_html: str, mutation: str,
) -> None:
    """The tail shape is positive evidence; resource cardinality is part of it."""

    await browser_page.set_content(case_html)
    if mutation == "back_img1":
        script = "document.querySelector('.js-back-link-page .link-page-content img').remove()"
    elif mutation == "back_img3":
        script = "document.querySelector('.js-back-link-page .link-page-content').append(document.createElement('img'))"
    elif mutation == "ad_iframe1":
        script = "document.querySelector('.js-page-ad .ad-nav-area-wrap iframe').remove()"
    elif "_container" in mutation:
        _, iframe_part, container_part = mutation.split("_")
        iframe_count = int(iframe_part.removeprefix("iframe"))
        container_count = int(container_part.removeprefix("container"))
        script = """(() => {
          const wrap = document.querySelector('.js-page-ad .ad-nav-area-wrap');
          wrap.innerHTML = '<iframe></iframe>'.repeat(IFRAMES) +
            '<div class="js-ad-container"></div>'.repeat(CONTAINERS);
        })()""".replace("IFRAMES", str(iframe_count)).replace("CONTAINERS", str(container_count))
    else:
        script = "document.querySelector('.js-page-ad .ad-nav-area-wrap').append(document.createElement('iframe'))"
    await browser_page.evaluate(script)
    adapter = ComicDaysAdapter()
    adapter._episode_id = "1"
    adapter.page_change_timeout_ms = 200
    previous = await adapter.get_content_identity(browser_page)
    with pytest.raises(PageChangeTimeoutError):
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, previous)


async def test_comicdays_transition_trace_is_bounded_redacted_and_reset(browser_page) -> None:
    adapter = ComicDaysAdapter()
    state = {
        "sliderNow": 1, "sliderLast": 20, "complete": True, "ready": True,
        "rows": [{"areaIndex": 1, "renderReady": True,
                  "base": {"sourceUrl": "https://example.test/private?token=secret"},
                  "mapping": [{"secret": "draw-data"}]}],
    }
    for _ in range(100):
        adapter._trace_active_transition(state, 0, 0)
    assert len(adapter._transition_trace) == 1
    before = adapter._transition_trace[-1]["signature_hash"]
    state["rows"][0]["rect"] = {"x": 10}
    adapter._trace_active_transition(state, 0, 0)
    assert adapter._transition_trace[-1]["signature_hash"] != before
    for stable in range(2, 100):
        adapter._trace_active_transition(state, stable, stable)
    assert len(adapter._transition_trace) == 3  # counts saturate at the decision threshold
    for value in range(100):
        state["sliderNow"] = value
        adapter._trace_active_transition(state, 0, 0)
    trace = (await adapter.collect_debug_metadata(browser_page))["transition_trace"]
    assert len(trace) == adapter.max_transition_trace_events
    assert trace[-1]["slider_now"] == 99
    assert "secret" not in json.dumps(trace)
    assert "draw-data" not in json.dumps(trace)
    adapter._trace_active_transition({"rows": None}, 0, 0)  # diagnostics tolerate malformed data
    await adapter.configure_run(browser_page, "direct")
    assert (await adapter.collect_debug_metadata(browser_page))["transition_trace"] == []


async def test_comicdays_transition_trace_preserves_outer_cancellation(
    browser_page, monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = ComicDaysAdapter()

    async def cancelled(*_args):
        raise asyncio.CancelledError

    monkeypatch.setattr(adapter, "_wait_for_change", cancelled)
    with pytest.raises(asyncio.CancelledError):
        await adapter.wait_for_change(browser_page, None)
    trace = (await adapter.collect_debug_metadata(browser_page))["transition_trace"]
    assert trace[-1]["phase"] == "wait_failed"
    assert trace[-1]["error_type"] == "CancelledError"


@pytest.mark.parametrize("slider", [16, 22])
async def test_comicdays_tail_slider_retrograde_or_out_of_range_fails_closed(
    browser_page, slider: int,
) -> None:
    await browser_page.set_content(TAIL_HTML)
    await browser_page.evaluate("(value) => { window.__tailState.sliderNow = value; }", slider)
    adapter = ComicDaysAdapter()
    adapter._episode_id = "1"
    adapter.page_change_timeout_ms = 200
    with pytest.raises(PageChangeTimeoutError):
        await adapter.go_next(browser_page)
        if slider == 16:
            await adapter.wait_for_change(
                browser_page,
                ContentIdentity(page_id="16,17", page_number=16, source_id="1", fingerprint="body"),
            )


async def test_comicdays_initialize_waits_for_delayed_first_ready_spread(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch, initialize=False)
    await browser_page.evaluate("""() => {
      document.querySelector('#body-one canvas').getContext('2d').clearRect(0, 0, 10, 8);
      const now = document.querySelector('.js-viewer-slider-pagenum-now');
      const one = document.querySelector('#body-one');
      const two = document.querySelector('#body-two');
      const three = document.querySelector('#body-three');
      const back = document.querySelector('.js-slide-backward');
      back.disabled = false;
      back.onclick = () => {
        now.textContent = '1'; one.style.display = 'block'; two.style.display = 'none'; three.style.display = 'none'; back.disabled = true;
      };
    }""")

    await _paint_sources(browser_page, "#body-two canvas,#body-three canvas")
    original_active = adapter._active
    calls = 0

    async def delayed_late_active(page, *, timeout_ms=None):
        nonlocal calls
        calls += 1
        state = await original_active(page, timeout_ms=timeout_ms)
        if calls == 3:
            await asyncio.sleep(0.2)
            await browser_page.evaluate("""() => {
              const now = document.querySelector('.js-viewer-slider-pagenum-now');
              now.textContent = '3'; document.querySelector('#body-one').style.display = 'none';
              document.querySelector('#body-two').style.display = 'block';
              document.querySelector('#body-three').style.display = 'block';
            }""")
            state = await original_active(page, timeout_ms=timeout_ms)
        elif calls > 3 and state.get("sliderNow") == 1 and state.get("ready") is not True:
            await _paint_sources(browser_page, "#body-one canvas", reset_canvas=False)
            state = await original_active(page, timeout_ms=timeout_ms)
        return state

    monkeypatch.setattr(adapter, "_active", delayed_late_active)
    await adapter.initialize(browser_page)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    identity = await adapter.get_content_identity(browser_page)
    assert identity.page_number == 1


async def test_comicdays_initialize_observation_respects_wall_deadline(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch, initialize=False)
    adapter.page_change_timeout_ms = 100
    original_active = adapter._active

    async def slow_active(page, *, timeout_ms=None):
        await asyncio.sleep(0.25)
        return await original_active(page, timeout_ms=timeout_ms)

    monkeypatch.setattr(adapter, "_active", slow_active)
    started = asyncio.get_running_loop().time()
    with pytest.raises(PageChangeTimeoutError):
        await adapter.initialize(browser_page)
    assert asyncio.get_running_loop().time() - started < 0.8


async def test_comicdays_initialize_bounds_cumulative_slow_rewind_locator_reads(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch, initialize=False)
    await browser_page.evaluate("""() => {
      const now = document.querySelector('.js-viewer-slider-pagenum-now');
      const one = document.querySelector('#body-one');
      const two = document.querySelector('#body-two');
      const three = document.querySelector('#body-three');
      const back = document.querySelector('.js-slide-backward');
      now.textContent = '3'; one.style.display = 'none'; two.style.display = 'block'; three.style.display = 'block';
      back.disabled = false;
      back.onclick = () => {
        now.textContent = '1'; one.style.display = 'block'; two.style.display = 'none'; three.style.display = 'none'; back.disabled = true;
      };
    }""")
    await _paint_sources(browser_page, "#body-two canvas,#body-three canvas")
    original_locator = browser_page.locator
    events: list[str] = []

    class SlowLocator:
        def __init__(self, locator) -> None:
            self.locator = locator

        async def count(self):
            events.append("count:start")
            try:
                await asyncio.sleep(0.25)
            except asyncio.CancelledError:
                events.append("count:cancelled")
                raise
            events.append("count:complete")
            return await self.locator.count()

        async def is_visible(self, **kwargs):
            events.append("visible:start")
            try:
                await asyncio.sleep(0.25)
            except asyncio.CancelledError:
                events.append("visible:cancelled")
                raise
            events.append("visible:complete")
            return await self.locator.is_visible(**kwargs)

        async def get_attribute(self, name, **kwargs):
            events.append("attribute:start")
            try:
                await asyncio.sleep(0.25)
            except asyncio.CancelledError:
                events.append("attribute:cancelled")
                raise
            events.append("attribute:complete")
            return await self.locator.get_attribute(name, **kwargs)

        async def inner_text(self, **kwargs):
            events.append("text:start")
            try:
                await asyncio.sleep(0.25)
            except asyncio.CancelledError:
                events.append("text:cancelled")
                raise
            events.append("text:complete")
            return await self.locator.inner_text(**kwargs)

        async def click(self, **kwargs):
            events.append("click:start")
            try:
                await asyncio.sleep(0.25)
            except asyncio.CancelledError:
                events.append("click:cancelled")
                raise
            events.append("click:complete")
            return await self.locator.click(**kwargs)

    def slow_locator(selector, *args, **kwargs):
        locator = original_locator(selector, *args, **kwargs)
        if "page-navigation-backward" in selector:
            return SlowLocator(locator)
        return locator

    monkeypatch.setattr(browser_page, "locator", slow_locator)
    adapter.page_change_timeout_ms = 100
    started = asyncio.get_running_loop().time()
    with pytest.raises(PageChangeTimeoutError):
        await adapter.initialize(browser_page)
    cancelled = [index for index, event in enumerate(events) if event.endswith(":cancelled")]
    assert cancelled, events
    first_cancelled = cancelled[0]
    assert not any(
        event.startswith(("attribute:", "text:", "click:"))
        for event in events[first_cancelled + 1 :]
    ), events
    assert asyncio.get_running_loop().time() - started < 0.8


@pytest.mark.parametrize("ambiguous", ["slider", "backward"])
async def test_comicdays_initialize_fails_bounded_for_ambiguous_resume(
    browser_page, monkeypatch: pytest.MonkeyPatch, ambiguous: str
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch, initialize=False)
    adapter.page_change_timeout_ms = 300
    await browser_page.evaluate(
        """ambiguous => {
          const now = document.querySelector('.js-viewer-slider-pagenum-now');
          const one = document.querySelector('#body-one');
          const end = document.querySelector('#viewer-colophon');
          const back = document.querySelector('.js-slide-backward');
          if (ambiguous === 'slider') now.textContent = '';
          else {
            now.textContent = '7'; document.querySelector('.js-viewer-slider-pagenum-last').textContent = '8';
            one.style.display = 'none'; end.style.display = 'block';
            back.disabled = false; back.onclick = () => {};
          }
        }""",
        ambiguous,
    )
    with pytest.raises(PageChangeTimeoutError):
        await adapter.initialize(browser_page)


@pytest.mark.parametrize("lost_click_result", [False, True])
async def test_comicdays_runner_browser_captures_spread_and_end(
    browser_page, monkeypatch: pytest.MonkeyPatch, tmp_path, lost_click_result
) -> None:
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    adapter = ComicDaysAdapter()
    lost = []
    if lost_click_result:
        original_click = Locator.click

        async def ambiguous_click(control, **kwargs):
            forward = "js-slide-forward" in (await control.get_attribute("class") or "")
            await original_click(control, **kwargs)
            if forward and not lost:
                lost.append(True)
                raise PlaywrightTimeoutError("synthetic lost forward completion")

        monkeypatch.setattr(Locator, "click", ambiguous_click)
    runner_url = "data:text/html," + quote(RUNNER_HTML)
    adapter.resolve_initial_navigation_url = lambda _source_url: runner_url  # type: ignore[method-assign]
    result = await CrawlerRunner(
        RunConfig(
            site="comicdays",
            source_url="https://comic-days.com/episode/1",
            output_dir=tmp_path / "runner-output",
            diagnostics_dir=tmp_path / "runner-diagnostics",
            access_strategy="direct",
            page_turn_delay_ms=0,
            max_pages=5,
            page_change_timeout_ms=3_000,
        )
    ).run(browser_page, adapter)
    assert result.stop_state is PageState.END
    assert bool(lost) is lost_click_result
    assert len(result.pages) == 4
    assert [page.identity.page_id for page in result.pages] == ["1", "2,3", "2,3", "4"]
    manifest = json.loads((tmp_path / "runner-output" / "manifest.json").read_text(encoding="utf-8"))
    assert [page["identity"]["page_id"] for page in manifest["pages"]] == ["1", "2,3", "2,3", "4"]
    assert [page.get("metadata", {}).get("part") for page in manifest["pages"]] == [None, 1, 2, None]
    package = package_crawl_output(
        tmp_path / "runner-output",
        adapter.get_output_metadata(),
        library_dir=tmp_path / "runner-library",
    )
    with zipfile.ZipFile(package.archive_path) as archive:
        assert len(archive.namelist()) == 4


async def test_comicdays_runner_returns_next_content_after_episode_url_change(
    browser_page, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    def episode_id(url: str) -> str | None:
        return "2" if "#episode2" in url else "1"

    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", episode_id)
    monkeypatch.setattr(
        adapter_module,
        "canonical_comicdays_episode_url",
        lambda url: f"https://comic-days.com/episode/{episode_id(url)}",
    )
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    adapter = ComicDaysAdapter()
    adapter.resolve_initial_navigation_url = lambda _source_url: "data:text/html," + quote(NEXT_CONTENT_HTML)  # type: ignore[method-assign]
    result = await CrawlerRunner(
        RunConfig(
            site="comicdays",
            source_url="https://comic-days.com/episode/1",
            output_dir=tmp_path / "next-output",
            diagnostics_dir=tmp_path / "next-diagnostics",
            access_strategy="direct",
            page_turn_delay_ms=0,
            max_pages=5,
            page_change_timeout_ms=1_000,
        )
    ).run(browser_page, adapter)
    assert result.stop_state is PageState.NEXT_CONTENT
    assert len(result.pages) == 1


async def test_comicdays_runner_detects_canonical_next_episode_and_old_viewer_removal(
    browser_page, monkeypatch: pytest.MonkeyPatch, tmp_path,
) -> None:
    """A real canonical navigation is NEXT_CONTENT only when the episode changes."""

    initial_url = "https://comic-days.com/episode/1"
    next_url = "https://comic-days.com/episode/2"
    initial_html = NEXT_CONTENT_HTML.replace(
        "history.pushState({}, '', '#episode2')",
        f"location.href = {next_url!r}",
    )
    next_html = "<html><body><h1>next episode</h1></body></html>"

    async def fulfill(route):
        body = initial_html if route.request.url == initial_url else next_html
        await route.fulfill(status=200, content_type="text/html", body=body)

    await browser_page.route("https://comic-days.com/episode/*", fulfill)

    def episode_id(url: str) -> str | None:
        if url.rstrip("/").endswith("/episode/1"):
            return "1"
        if url.rstrip("/").endswith("/episode/2"):
            return "2"
        return None

    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", episode_id)
    monkeypatch.setattr(
        adapter_module,
        "canonical_comicdays_episode_url",
        lambda url: f"https://comic-days.com/episode/{episode_id(url)}"
        if episode_id(url) is not None else url,
    )
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    adapter = ComicDaysAdapter()
    adapter.resolve_initial_navigation_url = lambda _source_url: initial_url  # type: ignore[method-assign]
    result = await CrawlerRunner(
        RunConfig(
            site="comicdays",
            source_url=initial_url,
            output_dir=tmp_path / "next-canonical-output",
            diagnostics_dir=tmp_path / "next-canonical-diagnostics",
            access_strategy="direct",
            page_turn_delay_ms=0,
            max_pages=5,
            page_change_timeout_ms=1_000,
        )
    ).run(browser_page, adapter)
    assert result.stop_state is PageState.NEXT_CONTENT
    assert len(result.pages) == 1
    assert browser_page.url == next_url
    assert await browser_page.locator("section.viewer.js-viewer").count() == 0
    assert await browser_page.locator(".js-viewer-slider-pagenum-now").count() == 0


async def test_comicdays_non_episode_redirect_is_not_next_content(
    browser_page, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An access/unknown redirect must remain bounded UNKNOWN/LOADING."""

    html = NEXT_CONTENT_HTML.replace(
        "history.pushState({}, '', '#episode2')",
        "location.href = 'https://comic-days.com/account/login'",
    )
    adapter = ComicDaysAdapter()
    await browser_page.goto("data:text/html,<html></html>")
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(html)
    await _paint_sources(browser_page, "canvas.page-image")
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    adapter._episode_id = "1"
    adapter.page_change_timeout_ms = 200
    previous = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)
    with pytest.raises(PageChangeTimeoutError):
        await adapter.wait_for_change(browser_page, previous)
    assert await adapter.detect_state(browser_page) is not PageState.NEXT_CONTENT


async def test_comicdays_discovery_browser_count_mismatch_yields_zero(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    page_html = '<link rel="alternate" href="https://comic-days.com/atom/series/42"><h1 class="series-header-title">Synthetic Work</h1>'
    await browser_page.route(
        "https://comic-days.com/episode/1",
        lambda route: route.fulfill(status=200, content_type="text/html", body=page_html),
    )

    entries = [{"episode_id": "1", "url": "https://comic-days.com/episode/1", "title": "第１話"}]

    async def atom(_page, _series: str, *, free_only: bool):
        return entries

    async def total(_page, _series: str, _episode: str) -> int:
        return 2

    monkeypatch.setattr(discovery_module, "fetch_comicdays_atom", atom)
    monkeypatch.setattr(discovery_module, "fetch_comicdays_listing_total", total)
    target = WatchlistTarget("key", "work", "comicdays", "https://comic-days.com/episode/1", "Synthetic Work")
    iterator = discovery_module.ComicDaysDiscoveryAdapter().iter_records(browser_page, target, "full")
    with pytest.raises(DiscoveryIncompleteError):
        await anext(iterator)


async def test_comicdays_discovery_browser_success_marks_free_subset(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    page_html = '<link rel="alternate" href="https://comic-days.com/atom/series/42"><h1 class="series-header-title">Synthetic Work</h1>'
    await browser_page.route(
        "https://comic-days.com/episode/1",
        lambda route: route.fulfill(status=200, content_type="text/html", body=page_html),
    )
    full = [
        {"episode_id": "3", "url": "https://comic-days.com/episode/3", "title": "Chapter 3"},
        {"episode_id": "2", "url": "https://comic-days.com/episode/2", "title": "Chapter 2"},
        {"episode_id": "1", "url": "https://comic-days.com/episode/1", "title": "Chapter 1"},
    ]
    free = [full[2]]

    async def atom(_page, _series: str, *, free_only: bool):
        return free if free_only else full

    async def total(_page, _series: str, _episode: str) -> int:
        return 3

    async def bulk(_page, _series: str, *, expected_total: int) -> list[dict]:
        assert expected_total == 3
        return [
            {
                "readable_product_id": episode_id,
                "viewer_uri": f"https://comic-days.com/episode/{episode_id}",
                "purchase_info": {
                    "can_read": episode_id == "1",
                    "is_free": episode_id == "1",
                    "has_rented_via_ticket": False,
                    "rentable_via_ticket": False,
                    "unavailable": False,
                    "has_purchased": False,
                    "has_rented_via_point": False,
                },
                "status": {
                    "is_support_ticket": False,
                    "buy_price": None if episode_id == "1" else 100,
                    "rental_price": None,
                    "rental_end_at": None,
                    "rental_term": None,
                },
            }
            for episode_id in ("3", "2", "1")
        ]

    monkeypatch.setattr(discovery_module, "fetch_comicdays_atom", atom)
    monkeypatch.setattr(discovery_module, "fetch_comicdays_listing_total", total)
    monkeypatch.setattr(discovery_module, "fetch_comicdays_readable_products", bulk)
    target = WatchlistTarget(
        "key",
        "work",
        "comicdays",
        "https://comic-days.com/episode/1",
        "Synthetic Work",
        discovery_scope=DiscoveryScope(
            from_url="https://comic-days.com/episode/2",
            through_url="https://comic-days.com/episode/1",
        ),
    )
    adapter = discovery_module.ComicDaysDiscoveryAdapter()
    rows = [row async for row in adapter.iter_records(browser_page, target, "full")]
    assert [row.source.external_id for row in rows] == ["2", "1"]
    assert [row.source.access_mode for row in rows] == ["paid", "free"]
    assert [row.source.global_display_position for row in rows] == [2, 1]
    inventory = adapter.complete_listing_inventory
    assert inventory is not None
    assert [
        (position.external_id, position.display_position, position.in_scope)
        for position in inventory.positions
    ] == [("3", 3, False), ("2", 2, True), ("1", 1, True)]


async def test_comicdays_discovery_browser_feed_identity_mismatch_yields_zero(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    page_html = '<link rel="alternate" href="https://comic-days.com/atom/series/42"><h1 class="series-header-title">Synthetic Work</h1>'
    await browser_page.route(
        "https://comic-days.com/episode/1",
        lambda route: route.fulfill(status=200, content_type="text/html", body=page_html),
    )
    wrong_full = [{"episode_id": "2", "url": "https://comic-days.com/episode/2", "title": "第２話"}]
    wrong_free = [{"episode_id": "1", "url": "https://comic-days.com/episode/1", "title": "第１話"}]

    async def atom(_page, _series: str, *, free_only: bool):
        return wrong_free if free_only else wrong_full

    async def total(_page, _series: str, _episode: str) -> int:
        return 1

    monkeypatch.setattr(discovery_module, "fetch_comicdays_atom", atom)
    monkeypatch.setattr(discovery_module, "fetch_comicdays_listing_total", total)
    target = WatchlistTarget("key", "work", "comicdays", "https://comic-days.com/episode/1", "Synthetic Work")
    iterator = discovery_module.ComicDaysDiscoveryAdapter().iter_records(browser_page, target, "full")
    with pytest.raises(DiscoveryIncompleteError):
        await anext(iterator)


async def _initialized_comicdays_adapter(
    browser_page,
    monkeypatch: pytest.MonkeyPatch,
    *,
    geometry: str | None = None,
    initialize: bool = True,
) -> ComicDaysAdapter:
    monkeypatch.setattr(adapter_module, "parse_comicdays_episode_url", lambda _url: "1")
    monkeypatch.setattr(adapter_module, "canonical_comicdays_episode_url", lambda _url: "https://comic-days.com/episode/1")
    monkeypatch.setattr(adapter_module, "_series_id_from_page", lambda _page: _completed("series"))
    await browser_page.goto("data:text/html,<html></html>")
    await browser_page.set_content(HTML)
    adapter = ComicDaysAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.reload()
    await browser_page.set_content(HTML)
    await _paint_sources(browser_page, "#body-one canvas", geometry=geometry)
    if initialize:
        await adapter.initialize(browser_page)
        await adapter.get_content_identity(browser_page)
    return adapter


@pytest.mark.parametrize("property_name", ["visibility", "opacity"])
async def test_comicdays_invisible_canvas_is_loading(
    browser_page, monkeypatch: pytest.MonkeyPatch, property_name: str
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    await browser_page.evaluate(
        "(name) => document.querySelector('#body-one canvas').style[name] = name === 'opacity' ? '0' : 'hidden'",
        property_name,
    )
    assert await adapter.detect_state(browser_page) is PageState.LOADING


async def test_comicdays_hidden_second_body_area_is_loading(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A delayed spread area cannot be reduced to a successful one-page capture."""

    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    await browser_page.evaluate(
        """() => {
          document.querySelector('#body-one').style.display = 'none';
          document.querySelector('#body-two').style.display = 'block';
          document.querySelector('#body-three').style.display = 'none';
          document.querySelector('.js-viewer-slider-pagenum-now').textContent = '3';
        }"""
    )
    await _paint_sources(browser_page, '#body-two canvas')
    assert await adapter.detect_state(browser_page) is PageState.LOADING


@pytest.mark.parametrize("mutation", ["area_removed", "canvas_removed", "ancestor_overflow"])
async def test_comicdays_incomplete_second_spread_part_is_loading(
    browser_page, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    await browser_page.evaluate(
        """mutation => {
          const now = document.querySelector('.js-viewer-slider-pagenum-now');
          now.textContent = '3';
          document.querySelector('#body-one').style.display = 'none';
          document.querySelector('#body-two').style.display = 'block';
          document.querySelector('#body-three').style.display = 'block';
          if (mutation === 'area_removed') document.querySelector('#body-three').remove();
          if (mutation === 'canvas_removed') document.querySelector('#body-three').innerHTML = '';
          if (mutation === 'ancestor_overflow') {
            const area = document.querySelector('#body-three');
            area.style.width = '1px'; area.style.overflow = 'hidden';
          }
        }""",
        mutation,
    )
    await _paint_sources(browser_page, '#body-two canvas,#body-three canvas')
    assert await adapter.detect_state(browser_page) is PageState.LOADING


@pytest.mark.parametrize("mutation", ["fill", "clip", "resize", "replace"])
async def test_comicdays_capture_fails_closed_when_generation_changes_during_snapshot(
    browser_page, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    operation = {
        "fill": "canvas.getContext('2d').fillRect(0, 0, 1, 1);",
        "clip": "canvas.getContext('2d').clip();",
        "resize": "canvas.width = canvas.width;",
        "replace": """void (async () => {
          const sourceCanvas = document.createElement('canvas'); sourceCanvas.width = 10; sourceCanvas.height = 8;
          const source = sourceCanvas.getContext('2d'); source.fillStyle = '#39c'; source.fillRect(0, 0, 10, 8);
          const blob = await new Promise(resolve => sourceCanvas.toBlob(resolve, 'image/png'));
          const image = new Image(); image.src = URL.createObjectURL(blob);
          await new Promise(resolve => { image.onload = resolve; });
          canvas.width = 10; canvas.height = 8;
          const ctx = canvas.getContext('2d'); ctx.drawImage(image, 0, 0, 10, 8);
          for (let destY = 0; destY < 4; destY++) for (let destX = 0; destX < 4; destX++)
            ctx.drawImage(image, destY * 2, destX * 2, 2, 2, destX * 2, destY * 2, 2, 2);
        })();""",
    }[mutation]
    await browser_page.evaluate(
        f"""() => {{
          const canvas = document.querySelector('#body-one canvas');
          const original = window.__comicDaysProductionCapture.snapshot;
          window.__comicDaysProductionCapture.snapshot = async ids => {{
            setTimeout(() => {{ {operation} }}, 10);
            await new Promise(resolve => setTimeout(resolve, 100));
            return original(ids);
          }};
        }}"""
    )
    with pytest.raises(LookupError):
        await adapter.capture_page(browser_page)
    assert (await adapter.collect_debug_metadata(browser_page))["native"] is False


async def test_comicdays_capture_rechecks_generation_after_jpeg_reconstruction(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    monkeypatch.setattr(
        adapter_module,
        "reconstruct_jpeg",
        lambda _raw, _plan: CaptureResult(data=b"jpeg", width=1, height=1, mime_type="image/jpeg", file_extension=".jpg"),
    )
    original_active = adapter._active
    calls = 0

    async def stale_after_reconstruction(page, *, timeout_ms=None):
        nonlocal calls
        calls += 1
        state = await original_active(page, timeout_ms=timeout_ms)
        if calls >= 3:
            rows = [dict(row) for row in state.get("rows", [])]
            for row in rows:
                if isinstance(row.get("base"), dict):
                    row["base"] = {**row["base"], "sourceId": "stale-after-dct"}
            state["rows"] = rows
        return state

    monkeypatch.setattr(adapter, "_active", stale_after_reconstruction)
    with pytest.raises(LookupError, match="JPEG reconstruction"):
        await adapter.capture_page(browser_page)
    assert calls >= 3
    assert (await adapter.collect_debug_metadata(browser_page))["native"] is False


async def test_comicdays_capture_rejects_same_size_source_replacement_before_fetch(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    await _paint_sources(browser_page, "#body-one canvas")
    with pytest.raises(LookupError):
        await adapter.capture_page(browser_page)
    assert (await adapter.collect_debug_metadata(browser_page))["native"] is False
    with pytest.raises(LookupError):
        await adapter.get_capture_targets(browser_page)


async def test_comicdays_persistent_mutation_survives_rolling_trace_eviction(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    await adapter.get_content_identity(browser_page)
    await browser_page.evaluate("""() => {
      const selected = document.querySelector('#body-one canvas');
      selected.getContext('2d').fillRect(0, 0, 1, 1);
      const other = document.querySelector('#body-two canvas');
      const ctx = other.getContext('2d');
      for (let index = 0; index < 6001; index++) ctx.fillRect(0, 0, 1, 1);
    }""")
    debug = await browser_page.evaluate("window.__comicDaysProductionCapture.debug()")
    assert debug["mutations"] <= 6000
    with pytest.raises(LookupError):
        await adapter.capture_page(browser_page)
    assert (await adapter.collect_debug_metadata(browser_page))["native"] is False
    await adapter.get_content_identity(browser_page)
    assert await adapter.capture_page(browser_page) is None
    assert await (await adapter.get_capture_targets(browser_page))[0].count() == 1

    await _paint_sources(browser_page, "#body-one canvas", reset_canvas=False)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    await adapter.get_content_identity(browser_page)
    assert await adapter.capture_page(browser_page) is not None
    assert (await adapter.collect_debug_metadata(browser_page))["native"] is True


@pytest.mark.parametrize("dimension", ["width", "height"])
async def test_comicdays_resize_mutation_trace_stays_bounded_and_recovers(
    browser_page, monkeypatch: pytest.MonkeyPatch, dimension: str
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    await browser_page.evaluate(
        """dimension => (async () => {
          const canvas = document.querySelector('#body-one canvas');
          const sourceCanvas = document.createElement('canvas');
          sourceCanvas.width = 10; sourceCanvas.height = 8;
          const source = sourceCanvas.getContext('2d');
          source.fillStyle = '#39c'; source.fillRect(0, 0, 10, 8);
          const blob = await new Promise(resolve => sourceCanvas.toBlob(resolve, 'image/png'));
          const image = new Image(); image.src = URL.createObjectURL(blob);
          await new Promise(resolve => { image.onload = resolve; });
          const ctx = canvas.getContext('2d');
          for (let index = 0; index < 6001; index++) {
            ctx.drawImage(image, 0, 0, 10, 8);
            canvas[dimension] = canvas[dimension];
          }
        })()""",
        dimension,
    )
    debug = await browser_page.evaluate("window.__comicDaysProductionCapture.debug()")
    assert debug["mutations"] <= 6000
    assert await adapter.detect_state(browser_page) is PageState.LOADING
    await _paint_sources(browser_page, "#body-one canvas", reset_canvas=False)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    await adapter.get_content_identity(browser_page)
    assert await adapter.capture_page(browser_page) is not None
    assert (await adapter.collect_debug_metadata(browser_page))["native"] is True


async def test_comicdays_clip_stays_unsafe_until_context_reset(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    await browser_page.evaluate("""() => {
      const ctx = document.querySelector('#body-one canvas').getContext('2d');
      ctx.clearRect(0, 0, 10, 8);
    }""")
    assert await adapter.detect_state(browser_page) is PageState.LOADING
    await browser_page.evaluate("""() => {
      document.querySelector('#body-one canvas').getContext('2d').clip();
    }""")
    await _paint_sources(browser_page, "#body-one canvas", reset_canvas=False)
    await browser_page.evaluate("""() => {
      document.querySelector('#body-one canvas').getContext('2d').clip();
    }""")
    assert await adapter.detect_state(browser_page) is PageState.LOADING
    with pytest.raises(LookupError):
        await adapter.capture_page(browser_page)
    assert (await adapter.collect_debug_metadata(browser_page))["native"] is False
    await browser_page.evaluate("""() => {
      const ctx = document.querySelector('#body-one canvas').getContext('2d');
      if (typeof ctx.reset !== 'function') throw new Error('CanvasRenderingContext2D.reset unavailable');
      ctx.reset();
    }""")
    assert await adapter.detect_state(browser_page) is PageState.LOADING
    await _paint_sources(browser_page, "#body-one canvas", reset_canvas=False)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    await adapter.get_content_identity(browser_page)
    assert await adapter.capture_page(browser_page) is not None
    assert (await adapter.collect_debug_metadata(browser_page))["native"] is True


async def test_comicdays_clip_after_completed_composition_uses_fallback(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    await browser_page.evaluate("""() => {
      document.querySelector('#body-one canvas').getContext('2d').clip();
    }""")
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    await adapter.get_content_identity(browser_page)
    assert await adapter.capture_page(browser_page) is None
    assert (await adapter.collect_debug_metadata(browser_page))["native"] is False
    assert await (await adapter.get_capture_targets(browser_page))[0].count() == 1


@pytest.mark.parametrize("reset_operation", ["clear", "reset"])
async def test_comicdays_destructive_reset_requires_redraw(
    browser_page, monkeypatch: pytest.MonkeyPatch, reset_operation: str
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    await browser_page.evaluate(
        """operation => {
          const ctx = document.querySelector('#body-one canvas').getContext('2d');
          if (operation === 'clear') ctx.clearRect(0, 0, 10, 8);
          else {
            if (typeof ctx.reset !== 'function') throw new Error('CanvasRenderingContext2D.reset unavailable');
            ctx.reset();
          }
        }""",
        reset_operation,
    )
    assert await adapter.detect_state(browser_page) is PageState.LOADING
    with pytest.raises(LookupError):
        await adapter.capture_page(browser_page)
    await _paint_sources(browser_page, "#body-one canvas", reset_canvas=False)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    await adapter.get_content_identity(browser_page)
    assert await adapter.capture_page(browser_page) is not None


@pytest.mark.parametrize("geometry", ["duplicate", "fractional", "bad-source", "alpha-zero"])
async def test_comicdays_browser_readiness_rejects_unsupported_or_suppressed_composition(
    browser_page, monkeypatch: pytest.MonkeyPatch, geometry: str
) -> None:
    adapter = await _initialized_comicdays_adapter(
        browser_page, monkeypatch, geometry=geometry, initialize=False
    )
    assert await adapter.detect_state(browser_page) is PageState.LOADING


async def test_comicdays_snapshot_aborts_stalled_response_body(
    browser_page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = await _initialized_comicdays_adapter(browser_page, monkeypatch)
    await browser_page.evaluate("""() => {
      window.__comicDaysBodySettled = false;
      window.__comicDaysOriginalFetch = window.fetch;
      window.__comicDaysOriginalTimer = window.setTimeout;
      window.fetch = async (url, options) => {
        if (!String(url).startsWith('blob:')) return window.__comicDaysOriginalFetch(url, options);
        return {
          ok: true,
          headers: { get: () => null },
          arrayBuffer: () => new Promise((resolve, reject) => {
            options.signal.addEventListener('abort', () => {
              window.__comicDaysBodySettled = true;
              reject(new DOMException('aborted', 'AbortError'));
            }, { once: true });
          })
        };
      };
      window.setTimeout = (callback, milliseconds, ...args) =>
        window.__comicDaysOriginalTimer(callback, Math.min(milliseconds, 30), ...args);
    }""")
    assert await adapter.capture_page(browser_page) is None
    assert (await adapter.collect_debug_metadata(browser_page))["native"] is False
    settled = await browser_page.evaluate("window.__comicDaysBodySettled")
    await browser_page.evaluate("""() => {
      window.fetch = window.__comicDaysOriginalFetch;
      window.setTimeout = window.__comicDaysOriginalTimer;
    }""")
    assert settled is True


async def _completed(value):
    return value
