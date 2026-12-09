from __future__ import annotations

import asyncio
import base64
import json
import math
from dataclasses import replace
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import pytest
import pytest_asyncio
from PIL import Image, ImageChops, ImageDraw
from playwright.async_api import Browser, Page

import screenshot_crawler.site_adapters.piccoma.adapter as piccoma_adapter_module
import screenshot_crawler.site_adapters.piccoma.native_capture as piccoma_native_capture_module
from screenshot_crawler import cli
from screenshot_crawler.batch import (
    BatchExecutionError,
    BatchExecutor,
    BatchPlanner,
    CandidateExecutionError,
)
from screenshot_crawler.batch.quota_refresh import QuotaDiscoveryRefresh
from screenshot_crawler.catalog import (
    CatalogService,
    ItemInput,
    SourceInput,
    SourceTargetInput,
    WorkInput,
)
from screenshot_crawler.catalog.service import JST
from screenshot_crawler.core.diagnostics import write_diagnostics
from screenshot_crawler.core.errors import (
    AccessResourceUnavailableError,
    PageChangeTimeoutError,
    UnknownPageStateError,
    UnsupportedAccessStrategyError,
)
from screenshot_crawler.core.models import ContentIdentity
from screenshot_crawler.core.packaging import PackageResult, package_crawl_output
from screenshot_crawler.core.runner import RunResult
from screenshot_crawler.core.state import PageState
from screenshot_crawler.runtime_settings import SiteRuntimeSettings
from screenshot_crawler.site_adapters.piccoma.adapter import (
    PiccomaAdapter,
    _PiccomaTicketNavigationGuard,
)
from screenshot_crawler.site_adapters.piccoma.discovery import PiccomaEpisodeIdentity
from screenshot_crawler.site_adapters.piccoma.native_capture import (
    TRACE_INIT_SCRIPT,
    composite_replay_png_on_white,
    snapshot_native_trace,
    target_generation_signature,
    validate_white_paint_path,
)
from screenshot_crawler.site_adapters.registry import AdapterRegistry
from screenshot_crawler.site_policies import PiccomaSitePolicy, SitePolicyRegistry
from screenshot_crawler.watchlist.reconcile import ScopeReconciler
from screenshot_crawler.watchlist.service import WatchlistService

pytestmark = pytest.mark.asyncio(loop_scope="module")

PRODUCT_ID = "900"
EPISODE_ID = "101"
SOURCE_URL = f"https://piccoma.com/web/viewer/{PRODUCT_ID}/{EPISODE_ID}"
WORK_KEY = "caller-owned-opaque-work-key"
PAGE_WIDTH = 20
PAGE_HEIGHT = 30
PAGE_COLOR = (16, 40, 80)
NATIVE_WIDTH = 844
NATIVE_HEIGHT = 1200
NATIVE_SOURCE_URL = "https://pcm.kakaocdn.net/dna/a/b/c/i123.jpg?token=fixture"
CENTERED_1342 = {
    902: (809.234375, 1204), 903: (809.46875, 1203),
    904: (809.015625, 1201), 905: (809.234375, 1200),
    906: (809.453125, 1199), 907: (809, 1197),
    908: (809.203125, 1196), 909: (809.421875, 1195),
    910: (809.640625, 1194),
}
# Independent measured and synthetic expectations for actual-frame selection.
DYNAMIC_DISPLAYS = {
    (866, 1342, 777): (777.578125, 1205),
    (867, 1342, 775): (775.25, 1200),
    (776, 1200, 775): (775.34375, 1199),
    (898, 1342, 807): (807.65625, 1207),
    (900, 1342, 807): (807.4375, 1204),
    (901, 1342, 807): (807, 1202),
    (902, 1342, 807): (807.21875, 1201),
    (903, 1342, 807): (807.4375, 1200),
    (904, 1342, 807): (807.671875, 1199),
    (906, 1342, 807): (807.421875, 1196),
    (904, 1342, 808): (808.34375, 1200),
    (920, 1360, 811): (811.078125, 1199),
    (1000, 1540, 779): (779.21875, 1200),
    (1000, 1420, 845): (845.0625, 1200),
    (1341, 2086, 774): (774.640625, 1205),
    (883, 1342, 793): (793.515625, 1206),
    (884, 1342, 793): (793.09375, 1204),
    (885, 1342, 793): (793.328125, 1203),
    (886, 1342, 793): (793.5625, 1202),
    (887, 1342, 793): (793.140625, 1200),
    (888, 1342, 793): (793.375, 1199),
    (896, 1342, 793): (793.171875, 1188),
    (897, 1342, 793): (793.390625, 1187),
    (898, 1342, 793): (793.609375, 1186),
    (899, 1342, 793): (793.15625, 1184),
    (900, 1342, 793): (793.359375, 1183),
    (901, 1342, 793): (793.578125, 1182),
    (902, 1342, 793): (793.109375, 1180),
    (880, 1342, 793): (793.4375, 1210),
    (900, 1334, 809): (809.59375, 1200),
    (1500, 3000, 600): (600, 1200),
    (2500, 1500, 1600): (1600, 960),
    (1900, 2850, 800): (800, 1200),
    (549, 834, 791): (791.234375, 1202),
    (550, 834, 791): (791.359375, 1200),
    (551, 834, 791): (791.484375, 1198),
    (552, 834, 791): (791.59375, 1196),
    (200, 300, 800): (800, 1200),
    (20, 30, 800): (800, 1200),
    (844, 1200, 800): (800.390625, 1138),
    (1128, 1600, 844): (844.578125, 1198),
}
BATCH_NOW = datetime(2026, 10, 9, 12, tzinfo=JST)


@pytest_asyncio.fixture(loop_scope="module")
async def browser_page(integration_browser: Browser) -> Page:
    context = await integration_browser.new_context(viewport={"width": 800, "height": 600})
    page = await context.new_page()
    try:
        yield page
    finally:
        await page.close()
        await context.close()


def _listing_html(*, status: str = "free") -> str:
    if status == "free":
        marker, label = "PCM-epList_status_free", "&#165;0"
    elif status == "quota":
        marker, label = "PCM-epList_status_waitfree", "&#165;0"
    elif status in {"zero_plus", "binge"}:
        suffix = "zeroPlus" if status == "zero_plus" else "bingefree"
        marker, label = f"PCM-epList_status_waitfree PCM-epList_status_{suffix}", ""
    elif status == "campaign_paid":
        marker = "PCM-epList_status_point"
        label = ('<span class="PCM-reductionBalloon">Campaign</span>'
                 '<span class="js_point">18</span>'
                 '<span class="PCM-prdEp_point_off">60</span>')
    elif status.startswith("owned"):
        marker, label = "", '<span class="PCM-epList_status_buy">購入済み</span>'
        if status == "owned_hidden":
            label = label.replace('<span class=', '<span style="visibility:hidden" class=')
        elif status == "owned_duplicate":
            label += label
    elif status in {"granted", "expiring_grant", "malformed_grant"}:
        marker = "PCM-epList_status_waitfreeRead"
        label = {"granted": "閲覧期限 残り71時間",
                 "expiring_grant": "閲覧期限 残り1時間",
                 "malformed_grant": "閲覧期限 残り0時間"}[status]
    else:
        marker, label = "PCM-epList_status_point", "5"
    return f"""<!doctype html><html><body>
      <script>window._init_ = {{login: {str(status != 'owned_logged_out').lower()}}};</script>
      <main id="js_contentBody"><h1 class="PCM-headTitle_name">Fixture Work</h1>
      <div id="js_episodeList" class="PCM-list_asc">
        <a data-product_id="{PRODUCT_ID}" data-episode_id="{EPISODE_ID}">
          <span class="PCM-epList_ep"><span class="PCM-epList_title">Episode 1</span>
            <span class="PCM-epList_status {marker}"><span>{label}</span></span>
          </span>
        </a>
      </div></main>
    </body></html>"""


def _viewer_html(
    *,
    page_count: int = 3,
    initial_page: int = 1,
    resume_dialog: bool = False,
    resume_variant: str = "numeric",
    delayed_resume_ms: int = 0,
    unknown_dialog: bool = False,
    omit_page: int | None = None,
    incomplete_page: int | None = None,
    duplicate_page: int | None = None,
) -> str:
    wrappers = []
    for number in range(page_count, 0, -1):
        if number == omit_page:
            continue
        if number == incomplete_page:
            canvas = '<canvas width="0" height="0"></canvas>'
        else:
            canvas = f'<canvas width="{PAGE_WIDTH}" height="{PAGE_HEIGHT}"></canvas>'
        wrappers.append(
            f'<section id="p{number}" class="PCM-viewer2_pageWrapper'
            f'{" current" if number == initial_page else ""}">'
            f'<div class="PCM-viewer2_canvasWrapper loaded">{canvas}</div></section>'
        )
        if number == duplicate_page:
            wrappers.append(
                f'<section id="p{number}" class="PCM-viewer2_pageWrapper">'
                f'<div class="PCM-viewer2_canvasWrapper loaded">'
                f'<canvas width="{PAGE_WIDTH}" height="{PAGE_HEIGHT}"></canvas>'
                '</div></section>'
            )
    wrappers.insert(
        0,
        '<section id="last" class="PCM-viewer2_pageWrapper">'
        '<div id="js_viewerEnd" class="PCM-viewer2_endPage">'
        '<a class="js_first_page" href="#">First page</a>'
        '<a class="PCM-viewer2ReadBtn" href="/web/product/900/episodes">Next episode</a>'
        '</div></section>',
    )
    prompt = ""
    delayed_prompt = ""
    if resume_dialog:
        resume_texts = {
            "numeric": (
                "\u524d\u56de2\u30da\u30fc\u30b8\u3092\u8aad\u3093\u3067\u3044\u307e\u3057\u305f\u3002 "
                "2\u30da\u30fc\u30b8\u306b\u79fb\u52d5\u3057\u307e\u3059\u304b\uff1f"
            ),
            "last": (
                "\u524d\u56de\u6700\u5f8c\u306e\u30da\u30fc\u30b8\u3092 \u8aad\u3093\u3067\u3044\u307e\u3057\u305f\u3002 "
                "\u6700\u5f8c\u306e\u30da\u30fc\u30b8\u306b\u79fb\u52d5\u3057\u307e\u3059\u304b\uff1f"
            ),
            "mixed": (
                "\u524d\u56de\u6700\u5f8c\u306e\u30da\u30fc\u30b8\u3092 \u8aad\u3093\u3067\u3044\u307e\u3057\u305f\u3002 "
                "2\u30da\u30fc\u30b8\u306b\u79fb\u52d5\u3057\u307e\u3059\u304b\uff1f"
            ),
            "extra": (
                "\u524d\u56de\u6700\u5f8c\u306e\u30da\u30fc\u30b8\u3092 \u8aad\u3093\u3067\u3044\u307e\u3057\u305f\u3002 "
                "\u6700\u5f8c\u306e\u30da\u30fc\u30b8\u306b\u79fb\u52d5\u3057\u307e\u3059\u304b\uff1f "
                "\u7121\u6599"
            ),
        }
        resume_markup = f"""<div class="jconfirm-open PCM-pcmConfirm">
          <p>{resume_texts[resume_variant]}</p>
          <button data-action="resume">\u79fb\u52d5\u3059\u308b</button>
          <button data-action="cancel">\u30ad\u30e3\u30f3\u30bb\u30eb</button>
        </div>"""
        if delayed_resume_ms:
            delayed_prompt = (
                f"<script>setTimeout(()=>{{const wrapper=document.createElement('div');"
                f"wrapper.innerHTML={json.dumps(resume_markup)};"
                "const dialog=wrapper.firstElementChild;document.body.append(dialog);"
                "wireActions(dialog);},"
                f"{delayed_resume_ms});</script>"
            )
        else:
            prompt = resume_markup
    elif unknown_dialog:
        prompt = '<div class="jconfirm-open"><button data-action="login">Continue</button></div>'
    return f"""<!doctype html><html><head><style>
      html,body {{ margin:0; }}
      #js_frame {{ position:relative; width:{PAGE_WIDTH}px; height:{PAGE_HEIGHT}px; margin:0 auto; }}
      .PCM-viewer2_pageWrapper {{ position:absolute; inset:0; display:none; }}
      .PCM-viewer2_pageWrapper.current {{ display:block; }}
      .PCM-viewer2_canvasWrapper {{ width:{PAGE_WIDTH}px; height:{PAGE_HEIGHT}px; }}
      .PCM-viewer2_canvasWrapper canvas {{ display:block; }}
      #js_scrollTypeSing {{ position:fixed; z-index:101000; left:calc(50% - 5px); top:10px;
        width:10px; height:10px; background:rgba(32,32,32,.9); }}
      #js_scrollTypeSing > div {{ display:none; }}
      .jconfirm-open {{ position:fixed; inset:0; z-index:200000; background:#fff; }}
    </style></head><body class="PCM-viewer2 PCM-stt_horizontal PCM-prop_scroll_l">
      <div id="react_ViewerApp"><div id="js_frame" class="PCM-viewer2_frame">
        <div id="react_PageListApp" class="PCM-viewer2_wrapper">{''.join(wrappers)}</div>
      </div><div id="js_scrollTypeSing" class="PCM-viewer2_scrollTypeSign PCM-viewer2_scrollTypeSign_sh PCM-viewer2_scrollTypeSign_show">
        <div class="PCM-viewer2_scrollTypeSign_v"><img alt="\u30bf\u30c6\u8aad\u307f"></div>
        <div class="PCM-viewer2_scrollTypeSign_h"><img class="PCM-viewer2_scrollTypeSign_l" alt="\u30e8\u30b3\u8aad\u307f"><img class="PCM-viewer2_scrollTypeSign_r" alt="\u30e8\u30b3\u8aad\u307f"></div>
      </div>{prompt}{delayed_prompt}</div>
      <button class="PCM-viewer2_pagingBtn_prev" onclick="step(-1)">Previous</button>
      <button class="PCM-viewer2_pagingBtn_next" onclick="step(1)">Next</button>
      <script>
        window.forbiddenClicks = 0;
        window.resumeClicks = 0;
        window.cancelClicks = 0;
        function wireActions(root) {{
          root.querySelectorAll('.PCM-viewer2ReadBtn').forEach(node =>
            node.addEventListener('click', () => window.forbiddenClicks++));
          root.querySelectorAll('[data-action="resume"]').forEach(node =>
            node.addEventListener('click', () => window.resumeClicks++));
          root.querySelectorAll('[data-action="cancel"]').forEach(node =>
            node.addEventListener('click', () => {{ window.cancelClicks++; node.parentElement.remove(); }}));
          root.querySelectorAll('[data-action="login"]').forEach(node =>
            node.addEventListener('click', () => window.forbiddenClicks++));
        }}
        wireActions(document);
        function step(direction) {{
          const active = document.querySelector('#react_PageListApp .PCM-viewer2_pageWrapper.current');
          if (!active) return;
          const match = active.id.match(/^p([0-9]+)$/);
          let nextId;
          if (!match && direction < 0) nextId = 'p{page_count}';
          else if (!match) return;
          else {{
            const number = Number(match[1]);
            if (direction > 0 && number === {page_count}) nextId = 'last';
            else nextId = 'p' + (number + direction);
          }}
          const target = document.getElementById(nextId);
          if (!target) return;
          active.classList.remove('current'); target.classList.add('current');
          document.body.classList.toggle('PCM-viewer2_last', nextId === 'last');
        }}
        window.piccomaStep = step;
        const canvas = document.querySelector('#p1 canvas');
        if (canvas && canvas.width > 0) {{
          const ctx = canvas.getContext('2d');
          ctx.fillStyle = 'rgb({PAGE_COLOR[0]},{PAGE_COLOR[1]},{PAGE_COLOR[2]})';
          ctx.fillRect(0,0,canvas.width,canvas.height);
          const image = new Image();
          image.onload = () => {{ ctx.drawImage(image,0,0,canvas.width,canvas.height); canvas.dataset.drawn='true'; }};
          image.src = 'https://pcm.kakaocdn.net/fixture/body.png';
        }}
      </script>
    </body></html>"""


def _synthetic_png() -> bytes:
    output = BytesIO()
    Image.new("RGB", (PAGE_WIDTH, PAGE_HEIGHT), PAGE_COLOR).save(output, format="PNG")
    return output.getvalue()


def _synthetic_tile_jpeg(*, page_salt: int = 0, width: int = NATIVE_WIDTH, height: int = NATIVE_HEIGHT) -> bytes:
    columns = (width + 49) // 50
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    for row in range((height + 49) // 50):
        for column in range(columns):
            left, top = column * 50, row * 50
            tile_width = min(50, width - left)
            index = row * columns + column
            color = (
                (index * 37 + page_salt * 23) % 256,
                (index * 71 + page_salt * 41) % 256,
                (index * 113 + page_salt * 67) % 256,
            )
            draw.rectangle((left, top, left + tile_width - 1, top + 49), fill=color)
    output = BytesIO()
    image.save(output, format="JPEG", quality=95, subsampling=0)
    return output.getvalue()


def _native_viewer_html(
    *,
    extra_paint: bool = False,
    overlay_sibling: bool = False,
    width: int = NATIVE_WIDTH,
    height: int = NATIVE_HEIGHT,
    left_offset: float = 0,
    transition_delay_ms: int | None = None,
    overscan: bool | None = None,
    scaled_frame_width: int | None = None,
) -> str:
    columns = (width + 49) // 50
    draw_count = columns * ((height + 49) // 50)
    # A permutation must cover every source tile even for newly admitted grids.
    # In particular, stride 5 repeats columns in a 20-column fixture.
    top_stride = next(n for n in (37, 31, 17, 7, 1) if math.gcd(n, draw_count - columns) == 1)
    bottom_stride = next(n for n in (5, 7, 11, 1) if math.gcd(n, columns) == 1)
    centered = scaled_frame_width is not None or (height == 1342 and width in CENTERED_1342)
    scaled = centered or (width, height) in {(1350, 1920), (1125, 1600), (1128, 1600), (1441, 2048), (1884, 2819)}
    overscan = (width, height) == (763, 1200) if overscan is None else overscan
    frame_width, frame_height = (764, 1200) if overscan else (843, 1200) if scaled else (width, height)
    display_width, display_height = (764.265625, 1202) if overscan else (843.046875, 1199) if scaled else (width, height)
    if centered:
        frame_width = scaled_frame_width if scaled_frame_width is not None else 809
        display_width, display_height = (DYNAMIC_DISPLAYS[(width, height, frame_width)]
                                         if scaled_frame_width is not None else CENTERED_1342[width])
    elif (width, height) == (1441, 2048):
        frame_width, display_width, display_height = 844, 844.328125, 1200
    elif (width, height) == (1884, 2819):
        frame_width, display_width, display_height = 801, 801.3125, 1199
    elif (width, height) == (1128, 1600):
        # CSS layout quantizes this fixture to 1/64 px; choose the nearest
        # representable width inside the live profile's existing 0.01px band.
        frame_width, display_width, display_height = 845, 845.296875, 1199
    top_offset = (-1 if overscan else (1200 - display_height) / 2 if centered
                  else 0.5 if scaled and height != 2048 else 0)
    canvas_markup = '<canvas width="300" height="150"></canvas>'
    if scaled or overscan:
        canvas_markup = '<div class="PCM-viewer2_zoomPageContent"><div class="PCM-viewer2_canvas_wrap">' + canvas_markup + '</div></div>'
    transition_script = "" if transition_delay_ms is None else f"""
        const second=document.getElementById('p1').cloneNode(true);
        second.id='p2';second.classList.remove('current');
        second.querySelector('.PCM-viewer2_canvasWrapper').classList.add('loaded');
        document.getElementById('react_PageListApp').append(second);
        window.step=()=>{{
          document.getElementById('p1').classList.remove('current');
          second.classList.add('current');second.style.transform='translateX(-{frame_width+10}px)';
          if ({transition_delay_ms} >= 0) setTimeout(()=>second.style.transform='none',{transition_delay_ms});
        }};
    """
    extra = "ctx.clearRect(0, 0, 1, 1);" if extra_paint else ""
    overlay = '<div class="fixtureOverlay"></div>' if overlay_sibling else ""
    return f"""<!doctype html><html><head><style>
      html,body {{ margin:0; }}
      #js_frame {{ position:relative; left:{left_offset}px; width:{frame_width}px; height:{frame_height}px; margin:0 auto; }}
      #react_PageListApp {{ position:absolute; inset:0; }}
      .PCM-viewer2_pageWrapper {{ position:absolute; inset:0; display:none; }}
      .PCM-viewer2_pageWrapper.current {{ display:block; }}
      .PCM-viewer2_canvasWrapper {{ position:absolute; inset:0; width:{frame_width}px; height:{frame_height}px; }}
      .PCM-viewer2_zoomPageWrap {{ position:absolute;left:0;top:{top_offset}px; width:{frame_width}px; height:{display_height}px; background:rgb(255,255,255); }}
      .PCM-viewer2_zoomPageContent,.PCM-viewer2_canvas_wrap {{ width:{frame_width}px;height:{display_height}px; }}
      .PCM-viewer2_canvasWrapper canvas {{ display:block; width:{display_width}px; height:{display_height}px; }}
      .fixtureOverlay {{ position:absolute; inset:0; z-index:2; background:rgb(255,0,0); }}
      #js_scrollTypeSing {{ position:fixed; left:0; top:0; width:10px; height:10px; }}
      #js_scrollTypeSing > div {{ display:none; }}
      .PCM-viewer2_pagingBtn_next {{ position:fixed; left:10px; top:20px; }}
      .PCM-viewer2_pagingBtn_prev {{ position:fixed; left:10px; top:50px; }}
    </style></head><body class="PCM-viewer2 PCM-stt_horizontal PCM-prop_scroll_l">
      <div id="react_ViewerApp"><div id="js_frame" class="PCM-viewer2_frame">
       <section id="react_PageListApp">
        <section id="last" class="PCM-viewer2_pageWrapper"><div id="js_viewerEnd" class="PCM-viewer2_endPage"></div></section>
        <section id="p1" class="PCM-viewer2_pageWrapper current">
          <div class="PCM-viewer2_canvasWrapper"><div class="PCM-viewer2_zoomPageWrap">
            {canvas_markup}{overlay}
          </div></div>
        </section>
       </section>
      </div>
      <div id="js_scrollTypeSing" class="PCM-viewer2_scrollTypeSign PCM-viewer2_scrollTypeSign_sh PCM-viewer2_scrollTypeSign_show">
        <div class="PCM-viewer2_scrollTypeSign_v"><img alt="タテ読み"></div>
        <div class="PCM-viewer2_scrollTypeSign_h"><img class="PCM-viewer2_scrollTypeSign_l" alt="ヨコ読み"><img class="PCM-viewer2_scrollTypeSign_r" alt="ヨコ読み"></div>
      </div></div>
      <button class="PCM-viewer2_pagingBtn_prev" onclick="step(-1)">Previous</button>
      <button class="PCM-viewer2_pagingBtn_next" onclick="step(1)">Next</button>
      <script>
        window.forbiddenClicks=0;
        document.querySelectorAll('button').forEach(button=>
          button.addEventListener('click',()=>window.forbiddenClicks++));
        const canvas=document.querySelector('#p1 canvas');
        const wrapper=document.querySelector('#p1 .PCM-viewer2_canvasWrapper');
        const ctx=canvas.getContext('2d');
        canvas.width={width}; canvas.height={height};
        {transition_script}
        const image=new Image();
        window.__piccomaFixtureImage=image;
        image.onload=()=>{{
          {extra}
          for(let destination=0;destination<{draw_count};destination++){{
            const source={str(scaled).lower()} ? (destination < {draw_count-columns}
              ? (destination*{top_stride})%{draw_count-columns}
              : {draw_count-columns} + ((destination-{draw_count-columns})*{bottom_stride})%{columns})
              : (destination*37)%{draw_count};
            const dc=destination%{columns}, dr=Math.floor(destination/{columns});
            const sc=source%{columns}, sr=Math.floor(source/{columns});
            const dx=dc*50, dy=dr*50, sx=sc*50, sy=sr*50;
            const dw=Math.min(50,{width}-dx), sw=Math.min(50,{width}-sx);
            ctx.drawImage(image,sx,sy,sw,Math.min(50,{height}-sy)+0.01,dx,dy,dw,Math.min(50,{height}-dy));
          }}
          wrapper.classList.add('loaded');
          canvas.dataset.drawn='true';
        }};
        image.src={json.dumps(NATIVE_SOURCE_URL)};
      </script>
    </body></html>"""


def _native_batch_viewer_html(*, page_count: int = 3) -> str:
    wrappers = []
    for number in range(page_count, 0, -1):
        current = " current" if number == 1 else ""
        loaded = " loaded" if number == 1 else ""
        wrappers.append(
            f'<section id="p{number}" class="PCM-viewer2_pageWrapper{current}">'
            f'<div class="PCM-viewer2_canvasWrapper{loaded}">'
            f'<div class="PCM-viewer2_zoomPageWrap"><canvas '
            "</canvas>"
            "</div></div></section>"
        )
    wrappers.insert(
        0,
        '<section id="last" class="PCM-viewer2_pageWrapper">'
        '<div id="js_viewerEnd" class="PCM-viewer2_endPage"></div></section>',
    )
    return f"""<!doctype html><html><head><style>
      html,body {{ margin:0; }}
      #js_frame {{ position:relative; width:{NATIVE_WIDTH}px; height:{NATIVE_HEIGHT}px; margin:0 auto; }}
      #react_PageListApp {{ position:absolute; inset:0; }}
      .PCM-viewer2_pageWrapper {{ position:absolute; inset:0; display:none; }}
      .PCM-viewer2_pageWrapper.current {{ display:block; }}
      .PCM-viewer2_canvasWrapper,.PCM-viewer2_zoomPageWrap {{ position:absolute; inset:0;
        width:{NATIVE_WIDTH}px; height:{NATIVE_HEIGHT}px; }}
      .PCM-viewer2_zoomPageWrap {{ background:rgb(255,255,255); }}
      .PCM-viewer2_canvasWrapper canvas {{ display:block; width:{NATIVE_WIDTH}px; height:{NATIVE_HEIGHT}px; }}
      #js_scrollTypeSing {{ position:fixed; left:0; top:0; width:10px; height:10px; }}
      #js_scrollTypeSing > div {{ display:none; }}
      .PCM-viewer2_pagingBtn_next {{ position:fixed; left:10px; top:20px; }}
      .PCM-viewer2_pagingBtn_prev {{ position:fixed; left:10px; top:50px; }}
    </style></head><body class="PCM-viewer2 PCM-stt_horizontal PCM-prop_scroll_l">
      <div id="react_ViewerApp"><div id="js_frame" class="PCM-viewer2_frame">
       <section id="react_PageListApp">{''.join(wrappers)}</section>
      </div>
      <div id="js_scrollTypeSing" class="PCM-viewer2_scrollTypeSign PCM-viewer2_scrollTypeSign_sh PCM-viewer2_scrollTypeSign_show">
        <div class="PCM-viewer2_scrollTypeSign_v"><img alt="\u30bf\u30c6\u8aad\u307f"></div>
        <div class="PCM-viewer2_scrollTypeSign_h"><img class="PCM-viewer2_scrollTypeSign_l" alt="\u30e8\u30b3\u8aad\u307f"><img class="PCM-viewer2_scrollTypeSign_r" alt="\u30e8\u30b3\u8aad\u307f"></div>
      </div></div>
      <button class="PCM-viewer2_pagingBtn_prev" onclick="step(-1)">Previous</button>
      <button class="PCM-viewer2_pagingBtn_next" onclick="step(1)">Next</button>
      <script>
        window.forbiddenClicks=0;
        function drawPage(number) {{
          const canvas=document.querySelector(`#p${{number}} canvas`);
          const wrapper=document.querySelector(`#p${{number}} .PCM-viewer2_canvasWrapper`);
          const context=canvas.getContext('2d');
          canvas.width={NATIVE_WIDTH}; canvas.height={NATIVE_HEIGHT};
          const image=new Image();
          image.onload=()=>{{
            for(let destination=0;destination<408;destination++){{
              const source=(destination*37)%408;
              const dc=destination%17, dr=Math.floor(destination/17);
              const sc=source%17, sr=Math.floor(source/17);
              const dx=dc*50, dy=dr*50, sx=sc*50, sy=sr*50;
              const dw=Math.min(50,{NATIVE_WIDTH}-dx), sw=Math.min(50,{NATIVE_WIDTH}-sx);
              context.drawImage(image,sx,sy,sw,50.01,dx,dy,dw,50);
            }}
            wrapper.classList.add('loaded');
            canvas.dataset.drawn='true';
          }};
          image.src=`https://pcm.kakaocdn.net/dna/a/b/c/i${{number}}.jpg?fixture=${{number}}`;
        }}
        function step(direction) {{
          const active=document.querySelector('#react_PageListApp .PCM-viewer2_pageWrapper.current');
          const match=active?.id.match(/^p([0-9]+)$/);
          let nextId;
          if(!match && direction<0) nextId='p{page_count}';
          else if(!match) return;
          else {{
            const number=Number(match[1]);
            if(direction>0 && number==={page_count}) nextId='last';
            else nextId='p'+(number+direction);
          }}
          const next=document.getElementById(nextId);
          if(!next) return;
          active.classList.remove('current'); next.classList.add('current');
          document.body.classList.toggle('PCM-viewer2_last',nextId==='last');
          if(direction>0 && nextId!=='last') drawPage(Number(nextId.slice(1)));
        }}
        window.piccomaStep=step;
        drawPage(1);
      </script>
    </body></html>"""


async def _start_native_fixture(
    adapter: PiccomaAdapter,
    page: Page,
    *,
    extra_paint: bool = False,
    overlay_sibling: bool = False,
    width: int = NATIVE_WIDTH,
    height: int = NATIVE_HEIGHT,
    left_offset: float = 0,
    transition_delay_ms: int | None = None,
    overscan: bool | None = None,
    scaled_frame_width: int | None = None,
) -> None:
    body = _synthetic_tile_jpeg(width=width, height=height)

    async def route_handler(route: object) -> None:
        request = route.request  # type: ignore[attr-defined]
        url = request.url
        path = url.split("?", 1)[0]
        if path == NATIVE_SOURCE_URL.split("?", 1)[0]:
            await route.fulfill(status=200, body=body, content_type="image/jpeg")  # type: ignore[attr-defined]
        elif path.endswith(f"/web/product/{PRODUCT_ID}/episodes"):
            await route.fulfill(status=200, body=_listing_html(), content_type="text/html; charset=utf-8")  # type: ignore[attr-defined]
        elif path.endswith(f"/web/viewer/{PRODUCT_ID}/{EPISODE_ID}"):
            await route.fulfill(
                status=200,
                body=_native_viewer_html(
                    extra_paint=extra_paint,
                    overlay_sibling=overlay_sibling,
                    width=width,
                    height=height,
                    left_offset=left_offset,
                    transition_delay_ms=transition_delay_ms,
                    overscan=overscan,
                    scaled_frame_width=scaled_frame_width,
                ),
                content_type="text/html; charset=utf-8",
            )  # type: ignore[attr-defined]
        else:
            await route.fulfill(status=404, body="missing")  # type: ignore[attr-defined]

    await page.route("**/*", route_handler)
    listing_url = await _configure(adapter, page)
    await page.goto(listing_url, wait_until="commit")
    await adapter.initialize(page)
    await page.wait_for_function("document.querySelector('#p1 canvas')?.dataset.drawn === 'true'")


async def _override_device_pixel_ratio(page: Page, value: float) -> None:
    await page.evaluate(
        "value => Object.defineProperty(window, 'devicePixelRatio', "
        "{configurable: true, get: () => value})",
        value,
    )


@pytest.mark.parametrize("delay", [700, -1])
@pytest.mark.parametrize(("width", "height", "left_offset"), [
    (w, h, 0) for w, h in [(763, 1200), (764, 1200), (842, 1200), (844, 1200), (1350, 1920), (1125, 1600), (1128, 1600), (1441, 2048), (902, 1342), (905, 1342), (907, 1342), (910, 1342), (898, 1342), (887, 1342), (901, 1342), (550, 834), (552, 834)]
] + [(866, 1342, -1 / 3)])
async def test_piccoma_transition_waits_in_frame_and_preserves_failure_diagnostics(
    browser_page: Page, tmp_path: Path, delay: int, width: int, height: int, left_offset: float
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page, width=width, height=height, transition_delay_ms=delay,
                                scaled_frame_width=777 if width == 866 else 807 if width == 898 else 793 if width in {887, 901} else 791 if width in {550, 552} else None)
    adapter.page_change_timeout_ms = 1200
    previous = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)
    if left_offset:
        await browser_page.locator("#p2 .PCM-viewer2_zoomPageWrap").evaluate(
            "(node, offset)=>node.style.left=offset+'px'", left_offset
        )
    if delay < 0:
        with pytest.raises(PageChangeTimeoutError) as error:
            await adapter.wait_for_change(browser_page, previous)
        metadata = await adapter.collect_debug_metadata(browser_page)
        failure = metadata["piccoma_body_wait_failure"]
        assert failure["requested_page_id"] == "p2"
        assert failure["expected_page_id_at_start"] == "p1"
        assert failure["advance_from"] == 1
        assert failure["error_type"] == "PageChangeTimeoutError"
        assert failure["error_message"] == str(error.value)
        assert failure["sample_count"] >= 3
        assert len(failure["samples"]) == min(
            failure["sample_count"], piccoma_adapter_module.MAX_BODY_WAIT_DIAGNOSTIC_SAMPLES
        )
        assert failure["sample_count"] > len(failure["samples"])
        final = failure["samples"][-1]
        assert final["stable_samples"] == 0
        assert final["active_ids"] == ["p2"]
        assert final["viewport"] == [1904, 1200, 1]
        canvas = final["pages"][0]["canvas"]
        assert (canvas["width"], canvas["height"]) == (width, height)
        assert canvas["loaded"] is True and canvas["inFrame"] is False
        assert canvas["rect"][0] < final["frame_rect"][0]
        assert canvas["rect"][0] == pytest.approx(
            final["frame_rect"][0] - final["frame_rect"][2] - 10 + left_offset, abs=0.01
        )

        # A later diagnostics screenshot may see a settled page; the stored
        # failure-time samples must remain unchanged and reach metadata.json.
        await browser_page.locator("#p2").evaluate("node=>node.style.transform='none'")
        settled = await adapter._reader_snapshot(browser_page)
        assert adapter._page_row(settled, "p2")["canvas"]["inFrame"] is (width not in {552, 763, 866, 898, 901, 902, 910})
        await write_diagnostics(
            browser_page, tmp_path, metadata={"adapter_debug": metadata}, error=error.value
        )
        saved = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
        assert saved["adapter_debug"]["piccoma_body_wait_failure"] == failure
        await adapter.wait_for_change(browser_page, previous)
    else:
        await adapter.wait_for_change(browser_page, previous)
        settled = await adapter._reader_snapshot(browser_page)
        assert adapter._page_row(settled, "p2")["canvas"]["inFrame"] is (width not in {552, 763, 866, 898, 901, 902, 910})
    assert (await adapter.get_content_identity(browser_page)).page_id == "p2"
    assert "piccoma_body_wait_failure" not in await adapter.collect_debug_metadata(browser_page)
    assert await browser_page.evaluate("window.forbiddenClicks") == 1


@pytest.mark.parametrize(("width", "height", "fault", "scaled_frame_width"), [
    (w, h, fault, None) for w, h, fault in [
    (width, height, fault)
    for width, height in ((1350, 1920), (1125, 1600), (1128, 1600), (1441, 2048), (1884, 2819), (763, 1200), (902, 1342), (905, 1342), (907, 1342), (910, 1342))
    for fault in (None, "observed_left_offset", "unknown_left_offset", "async_left_offset", "unknown_paint_role", "paint_gap", "wrong_scale", "async_paint_change", "encoder_failure", "source_budget_exhausted")
    if width not in {763, 902} or fault not in {"observed_left_offset", "async_left_offset"}
] + [(width, height, fault) for width, height in ((763, 1200), (1128, 1600), (1441, 2048), (1884, 2819), (902, 1342), (905, 1342), (907, 1342), (910, 1342))
     for fault in ("missing_source", "late_source_ambiguity")] + [(1128, 1600, "extra_paint"), (1441, 2048, "extra_paint"), (1884, 2819, "extra_paint"), (902, 1342, "extra_paint")] + [(width, 1342, None) for width in (903, 904, 906, 908, 909)]
] + [
    (w, h, fault, frame) for w, h, frame in DYNAMIC_DISPLAYS
    for fault in ((None, "missing_source", "late_source_ambiguity", "extra_paint",
                   "encoder_failure", "source_budget_exhausted", "paint_gap",
                   "async_paint_change", "wrong_scale", "frame_change")
                  if (w, h, frame) in {(898, 1342, 807), (903, 1342, 807), (887, 1342, 793), (901, 1342, 793), (550, 834, 791), (552, 834, 791)}
                  else (None,))
] + [(w, h, fault, 775) for w, h in ((867, 1342), (776, 1200)) for fault in (
    "width_rounding", "width_rounding_excess", "async_width_rounding",
)] + [(866, 1342, fault, 777) for fault in (
    "observed_left_offset", "unknown_left_offset", "async_left_offset", "missing_source", "extra_paint",
)])
async def test_piccoma_scaled_high_resolution_preserves_canvas_rgba(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch, fault: str | None,
    width: int, height: int, scaled_frame_width: int | None,
) -> None:
    adapter = PiccomaAdapter()
    if width == 1884:
        monkeypatch.setitem(globals(), "NATIVE_SOURCE_URL", NATIVE_SOURCE_URL.replace(".jpg?", ".jpeg?"))
    await _start_native_fixture(adapter, browser_page, width=width, height=height,
                                extra_paint=fault == "extra_paint", scaled_frame_width=scaled_frame_width)
    if (scaled_frame_width is not None or width in {763, 1128, 1441, 1884, *CENTERED_1342}) and fault not in {None, "encoder_failure"}:
        async def forbidden_screenshot(_target):
            raise AssertionError("native-only pages must never use screenshot fallback")
        monkeypatch.setattr(piccoma_adapter_module, "capture_locator", forbidden_screenshot)
    if fault in {"observed_left_offset", "unknown_left_offset", "async_left_offset"}:
        await browser_page.locator(".PCM-viewer2_zoomPageWrap").evaluate(
            "(node, offset) => node.style.left = offset + 'px'",
            -0.2 if fault == "unknown_left_offset" else -1 / 3,
        )
    # A long scaled episode must keep native output beyond the ordinary 64 MB
    # budget, but still stop at its own finite budget.
    budget = (piccoma_adapter_module.MAX_NATIVE_EPISODE_BYTES if width == 763
              else piccoma_adapter_module.MAX_SCALED_NATIVE_EPISODE_BYTES)
    adapter._native_bytes_read = (
        budget
        if fault == "source_budget_exhausted"
        else 0 if width == 763 else piccoma_adapter_module.MAX_NATIVE_EPISODE_BYTES
    )
    if fault in {"width_rounding", "width_rounding_excess"}:
        await browser_page.locator("#p1 canvas").evaluate(
            "(node, width) => node.style.width = width + 'px'",
            DYNAMIC_DISPLAYS[(width, height, 775)][0]
            + (1 / 64 if fault == "width_rounding" else 2 / 64),
        )
    elif fault == "frame_change":
        await browser_page.locator("#js_frame").evaluate("n=>n.style.width='808px'")
    elif fault == "unknown_paint_role":
        await browser_page.locator(".PCM-viewer2_canvas_wrap").evaluate("n=>n.className='unknown'")
    elif fault == "paint_gap":
        await browser_page.locator(".PCM-viewer2_canvas_wrap").evaluate("n=>n.style.width='800px'")
    elif fault == "wrong_scale":
        await browser_page.locator("canvas").evaluate("n=>n.style.height='1198px'")
    elif fault in {"async_paint_change", "async_left_offset", "async_width_rounding"}:
        evaluate = piccoma_native_capture_module._bounded_evaluate
        async def mutate_after_replay(subject, expression, argument=None, *, timeout_seconds):
            result = await evaluate(subject, expression, argument, timeout_seconds=timeout_seconds)
            if "NativeCapture.replay" in expression:
                if fault == "async_width_rounding":
                    await browser_page.locator("#p1 canvas").evaluate(
                        "(node, width) => node.style.width = width + 'px'",
                        DYNAMIC_DISPLAYS[(width, height, 775)][0] + 1 / 64,
                    )
                elif fault == "async_left_offset":
                    await browser_page.locator(".PCM-viewer2_zoomPageWrap").evaluate("n=>n.style.left='0px'")
                else:
                    await browser_page.locator(".PCM-viewer2_canvas_wrap").evaluate("n=>n.style.width='800px'")
            return result
        monkeypatch.setattr(piccoma_native_capture_module, "_bounded_evaluate", mutate_after_replay)
    elif fault == "encoder_failure":
        def fail_encoder(*_args, **_kwargs):
            raise piccoma_native_capture_module.NativeCaptureUnavailable("webp_codec_unavailable")
        monkeypatch.setattr(piccoma_native_capture_module, "encode_lossless_webp", fail_encoder)
    elif fault == "missing_source":
        async def missing_source(_url):
            return []
        monkeypatch.setattr(adapter, "_responses_for_native_url", missing_source)
    elif fault == "late_source_ambiguity":
        async def ambiguous_source(*_args):
            return "source_response_became_ambiguous"
        monkeypatch.setattr(piccoma_adapter_module, "validate_native_capture_still_current", ambiguous_source)
    if fault not in {None, "encoder_failure", "observed_left_offset", "width_rounding"}:
        with pytest.raises(UnknownPageStateError) as error:
            await adapter.capture_page(browser_page)
        if fault == "async_left_offset":
            assert "changed" in str(error.value)
        if fault == "source_budget_exhausted":
            assert adapter._capture_fallback_reason == "episode_source_byte_budget_exhausted"
            assert "native_fallback=episode_source_byte_budget_exhausted" in str(error.value)
            assert f"expected={width}x{height}" in str(error.value)
        if fault == "extra_paint":
            assert adapter._capture_fallback_reason == (
                "trace_missing_or_overflow" if width == 1884 else "unsupported_target_operation_count"
            )
        return
    captures = await adapter.capture_page(browser_page)
    assert captures is not None and len(captures) == 1
    captured = captures[0]
    assert (captured.width, captured.height, captured.mime_type) == (width, height, "image/png" if fault == "encoder_failure" else "image/webp")
    metadata = (await adapter.collect_debug_metadata(browser_page))["piccoma_capture"]
    assert metadata["source_native"] is True
    assert metadata["source_backdrop"] == "canvas_alpha_preserved"
    assert metadata["fallback_reason"] is None
    assert metadata["method"] == ("native_tile_replay_png" if fault == "encoder_failure" else "native_tile_replay_lossless_webp")
    assert metadata["encoding_fallback_reason"] == ("webp_codec_unavailable" if fault == "encoder_failure" else None)
    with Image.open(BytesIO(captured.data)) as image:
        assert image.mode in {"RGB", "RGBA"}
        native = image.convert("RGBA")

    # Independent browser rendering of the original tainted canvas at 1:1,
    # after production capture. Only QA presentation changes; no canvas paint.
    snapshot = await adapter._reader_snapshot(browser_page)
    guide = await adapter._hide_reading_guide(browser_page, snapshot)
    try:
        await browser_page.set_viewport_size({"width": max(1904, width + 400), "height": height})
        # Integer origin avoids Locator rounding for odd native widths; keep
        # the fixture's fixed reader controls outside the reference image.
        await browser_page.locator("#js_frame").evaluate("node=>node.style.margin='0 0 0 200px'")
        await browser_page.locator("#p1 canvas").evaluate("""(canvas, [width, height]) => {
          for (let node=canvas;node;node=node.parentElement) {
            node.style.background='transparent';
            if (node.id==='react_ViewerApp') break;
            node.style.width=width+'px';node.style.height=height+'px';
            node.style.top='0px';node.style.left='0px';
          }
        }""", [width, height])
        reference = await browser_page.locator("#p1 canvas").screenshot(omit_background=True)
    finally:
        await adapter._restore_reading_guide(browser_page, guide)
    with Image.open(BytesIO(reference)) as rendered:
        assert rendered.size == (width, height)
        assert ImageChops.difference(native, rendered.convert("RGBA")).getbbox(alpha_only=False) is None


@pytest.mark.parametrize("timed_out", [False, True])
@pytest.mark.parametrize(("width", "height"), [(763, 1200), (775, 1200), (1128, 1600), (1441, 2048), (1884, 2819), (902, 1342), (907, 1342), (898, 1342), (887, 1342), (550, 834)])
async def test_piccoma_native_only_core_fallback_never_saves_a_screenshot(
    browser_page: Page, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, timed_out: bool, width: int, height: int
) -> None:
    import screenshot_crawler.core.runner as runner_module
    from screenshot_crawler.core.models import RunConfig

    await _start_native_fixture(PiccomaAdapter(), browser_page, width=width, height=height,
                                scaled_frame_width=807 if width == 898 else 793 if width == 887 else 791 if width == 550 else None)
    adapter = PiccomaAdapter()
    await adapter.configure_target_identity(f"{PRODUCT_ID}:{EPISODE_ID}", WORK_KEY)

    async def unavailable_capture(_page):
        if timed_out:
            adapter._mark_capture_stage("source_body_read")
            await asyncio.Event().wait()

    async def forbidden_screenshot(_target):
        raise AssertionError("Core must not screenshot a page requiring native proof")

    monkeypatch.setattr(
        adapter, "_capture_verified_page" if timed_out else "capture_page", unavailable_capture
    )
    monkeypatch.setattr(adapter, "get_capture_timeout_ms", lambda _default_ms: 10)
    monkeypatch.setattr(runner_module, "capture_locator", forbidden_screenshot)
    config = RunConfig(site="piccoma", source_url=SOURCE_URL,
                       output_dir=tmp_path / "crawl", diagnostics_dir=tmp_path / "diagnostics",
                       adapter_timeout_grace_ms=0)

    error_type = PageChangeTimeoutError if timed_out else UnknownPageStateError
    message = "native capture timed out" if timed_out else "requires verified native capture"
    with pytest.raises(error_type, match=message):
        await runner_module.CrawlerRunner(config).run(browser_page, adapter)
    diagnostics = json.loads((config.diagnostics_dir / "metadata.json").read_text(encoding="utf-8"))
    assert diagnostics["error_type"] == error_type.__name__
    interruption = diagnostics["adapter_debug"].get("piccoma_capture_interruption")
    if timed_out:
        assert interruption["page_id"] == "p1"
        assert interruption["stage"] == "source_body_read"
        assert interruption["elapsed_ms"] > 0
        timing = diagnostics["adapter_debug"]["piccoma_capture_timing"]
        assert timing["failure_stage"] == "source_body_read"
        assert timing["outcome"] == "cancelled"
        assert timing["stages_ms"]["source_body_read"] > 0
    else:
        assert interruption is None
    manifest = json.loads((config.output_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["pages"] == []
    assert not list(config.output_dir.glob("page-*"))
    if timed_out and width == 1884:
        original_url = browser_page.url
        await browser_page.evaluate("url=>history.replaceState(null,'',url)", SOURCE_URL + "?changed=1")
        with pytest.raises(UnknownPageStateError, match="reader identity changed"):
            await adapter.get_capture_targets(browser_page)
        await browser_page.evaluate("url=>history.replaceState(null,'',url)", original_url)
        # A deadline does not override a subsequently invalid target geometry.
        await browser_page.locator("#p1 canvas").evaluate("n=>n.style.height='1198px'")
        with pytest.raises(UnknownPageStateError, match="supported viewport"):
            await adapter.get_capture_targets(browser_page)


@pytest.mark.parametrize(("width", "left_offset"), [(757, 0), (763, 0), (764, -1 / 3), (773, 0), (775, 0), (777, 0), (800, 0), (801, 0), (842, 0), (844, 0)])
async def test_piccoma_native_tile_replay_matches_clean_rendered_canvas(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
    width: int,
    left_offset: float,
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page, width=width, left_offset=left_offset,
                                overscan=False)
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    if piccoma_native_capture_module.is_additional_ordinary_size(width, NATIVE_HEIGHT):
        with pytest.raises(UnknownPageStateError, match="requires verified native capture"):
            await adapter.get_capture_targets(browser_page)
    else:
        targets = await adapter.get_capture_targets(browser_page)
        assert len(targets) == 1 and await targets[0].count() == 1
    canvas = browser_page.locator("#p1 canvas")
    real_bounded_evaluate = piccoma_native_capture_module._bounded_evaluate
    snapshot_json_results: list[object] = []

    async def record_snapshot_json(subject, expression, argument=None, *, timeout_seconds):
        result = await real_bounded_evaluate(
            subject, expression, argument, timeout_seconds=timeout_seconds
        )
        if expression == piccoma_native_capture_module.SNAPSHOT_JSON_EXPRESSION:
            snapshot_json_results.append(result)
        return result

    monkeypatch.setattr(
        piccoma_native_capture_module, "_bounded_evaluate", record_snapshot_json
    )

    captures = await adapter.capture_page(browser_page)

    assert len(snapshot_json_results) == 6
    assert all(isinstance(result, str) for result in snapshot_json_results)
    restored_snapshots = [
        piccoma_native_capture_module._decode_native_snapshot_json(result)
        for result in snapshot_json_results
    ]
    assert all(snapshot is not None for snapshot in restored_snapshots)
    assert all(snapshot["events"][0]["options"] is None for snapshot in restored_snapshots)

    assert captures is not None and len(captures) == 1
    captured = captures[0]
    assert (captured.width, captured.height) == (width, NATIVE_HEIGHT)
    assert captured.mime_type == "image/webp"
    assert captured.file_extension == ".webp"
    metadata = await adapter.collect_debug_metadata(browser_page)
    assert metadata["piccoma_capture"] == {
        "method": "native_tile_replay_lossless_webp",
        "source_native": True,
        "source_mime": "image/jpeg",
        "source_backdrop": "verified_solid_white",
        "fallback_reason": None,
        "encoding_fallback_reason": None,
        "output_format": "image/webp",
        "output_lossless": True,
        "page_count": 1,
        "access_strategy": "auto",
        "viewport": [1904, 1200],
    }
    assert await canvas.evaluate(
        "node => { try { node.toDataURL('image/png'); return false; } "
        "catch (error) { return error.name === 'SecurityError'; } }"
    ) is True

    snapshot = await adapter._reader_snapshot(browser_page)
    guide_style = await adapter._hide_reading_guide(browser_page, snapshot)
    try:
        if left_offset:
            # Reproduce the failing Locator bounds, then align only the QA
            # reference after production capture to compare native RGB pixels.
            fractional = await canvas.screenshot(animations="disabled")
            with Image.open(BytesIO(fractional)) as image:
                assert image.size == (width + 1, NATIVE_HEIGHT)
            await browser_page.locator("#js_frame").evaluate("node => node.style.left = '0px'")
        if width % 2:
            # Align only the post-capture QA reference, whose centered odd
            # width otherwise expands fractional Locator bounds by one pixel.
            fractional = await canvas.screenshot(animations="disabled")
            with Image.open(BytesIO(fractional)) as image:
                assert image.size == (width + 1, NATIVE_HEIGHT)
            await browser_page.locator("#js_frame").evaluate("node => node.style.margin = '0 0 0 200px'")
        expected = await canvas.screenshot(animations="disabled")
    finally:
        await adapter._restore_reading_guide(browser_page, guide_style)
    with (
        Image.open(BytesIO(captured.data)) as native_image,
        Image.open(BytesIO(expected)) as rendered_image,
    ):
        native_rgb = native_image.convert("RGB")
        rendered_rgb = rendered_image.convert("RGB")
        assert ImageChops.difference(native_rgb, rendered_rgb).getbbox() is None
        different = rendered_rgb.copy()
        pixel = different.getpixel((0, 0))
        different.putpixel((0, 0), ((pixel[0] + 1) % 256, pixel[1], pixel[2]))
        assert ImageChops.difference(rendered_rgb, different).getbbox() is not None
    assert await browser_page.evaluate("window.forbiddenClicks") == 0
    assert await browser_page.locator("#js_scrollTypeSing").evaluate(
        "node => getComputedStyle(node).display"
    ) != "none"


async def test_piccoma_snapshot_json_rejects_unsupported_javascript_values(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page)
    canvas = browser_page.locator("#p1 canvas")

    rejected = await canvas.evaluate(
        """canvas => {
          const api = window.__piccomaNativeCapture;
          const original = api.snapshot;
          const cases = ['undefined', 'nonfinite', 'negative_zero', 'function',
            'symbol', 'bigint', 'sparse_array', 'custom_object', 'cycle', 'accessor',
            'oversized'];
          const results = [];
          for (const kind of cases) {
            api.snapshot = node => {
              const value = original(node);
              const event = value.events[0];
              if (kind === 'undefined') event.options = undefined;
              if (kind === 'nonfinite') event.options = NaN;
              if (kind === 'negative_zero') event.options = -0;
              if (kind === 'function') event.options = () => null;
              if (kind === 'symbol') event.options = Symbol('unsupported');
              if (kind === 'bigint') event.options = 1n;
              if (kind === 'sparse_array') { const items = []; items.length = 1; event.options = items; }
              if (kind === 'custom_object') event.options = new Date(0);
              if (kind === 'cycle') { const item = {}; item.self = item; event.options = item; }
              if (kind === 'oversized') event.transportProbe = 'x'.repeat(8388609);
              if (kind === 'accessor') Object.defineProperty(event, 'options', {
                enumerable: true, configurable: true, get: () => null
              });
              return value;
            };
            try { api.snapshotJson(canvas); results.push(false); }
            catch (_) { results.push(true); }
            finally { api.snapshot = original; }
          }
          return results;
        }"""
    )

    assert rejected == [True] * 11


async def test_piccoma_snapshot_json_preserves_escaped_and_unicode_strings(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page)
    canvas = browser_page.locator("#p1 canvas")
    raw = await canvas.evaluate(
        r"""canvas => {
          const api = window.__piccomaNativeCapture;
          const original = api.snapshot;
          api.snapshot = node => {
            const value = original(node);
            value.events[0].transportProbe = 'quote" slash\\ newline\n nul\u0000 emoji \u{1F600} lone \uD800';
            return value;
          };
          try { return api.snapshotJson(canvas); }
          finally { api.snapshot = original; }
        }"""
    )

    restored = piccoma_native_capture_module._decode_native_snapshot_json(raw)

    assert restored is not None
    assert restored["events"][0]["transportProbe"] == 'quote" slash\\ newline\n nul\u0000 emoji 😀 lone \ud800'


@pytest.mark.parametrize("corrupt_checkpoint", [3, 4, 5, 6])
async def test_piccoma_snapshot_json_corruption_fails_closed_without_core_fallback(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
    corrupt_checkpoint: int,
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page)
    real_bounded_evaluate = piccoma_native_capture_module._bounded_evaluate
    snapshot_count = 0
    fallback_called = False

    async def corrupt_snapshot_checkpoint(subject, expression, argument=None, *, timeout_seconds):
        nonlocal snapshot_count
        result = await real_bounded_evaluate(
            subject, expression, argument, timeout_seconds=timeout_seconds
        )
        if expression == piccoma_native_capture_module.SNAPSHOT_JSON_EXPRESSION:
            snapshot_count += 1
            if snapshot_count == corrupt_checkpoint:
                return '{"id":"ambiguous-root"}'
        return result

    async def reject_core_fallback(_target):
        nonlocal fallback_called
        fallback_called = True
        raise AssertionError("JSON transport failure must not reach Core fallback")

    monkeypatch.setattr(
        piccoma_native_capture_module, "_bounded_evaluate", corrupt_snapshot_checkpoint
    )
    monkeypatch.setattr(piccoma_adapter_module, "capture_locator", reject_core_fallback)

    with pytest.raises(UnknownPageStateError):
        await adapter.capture_page(browser_page)

    assert snapshot_count == corrupt_checkpoint
    assert fallback_called is False


async def test_piccoma_snapshot_serializer_error_fails_closed_without_core_fallback(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page)
    await browser_page.evaluate(
        """() => {
          const api = window.__piccomaNativeCapture;
          const original = api.snapshot;
          let snapshots = 0;
          api.snapshot = node => {
            const value = original(node);
            snapshots++;
            if (snapshots === 3) value.events[0].options = undefined;
            return value;
          };
        }"""
    )
    fallback_called = False

    async def reject_core_fallback(_target):
        nonlocal fallback_called
        fallback_called = True
        raise AssertionError("Serializer failure must not reach Core fallback")

    monkeypatch.setattr(piccoma_adapter_module, "capture_locator", reject_core_fallback)

    with pytest.raises(UnknownPageStateError):
        await adapter.capture_page(browser_page)

    assert fallback_called is False


async def test_piccoma_capture_accepts_unchanged_observed_near_one_dpr(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page)
    observed_dpr = 1 + 2**-25
    await _override_device_pixel_ratio(browser_page, observed_dpr)

    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    captures = await adapter.capture_page(browser_page)

    assert captures is not None and len(captures) == 1
    assert captures[0].mime_type == "image/webp"
    metadata = await adapter.collect_debug_metadata(browser_page)
    assert metadata["piccoma_capture"]["source_native"] is True


async def test_piccoma_capture_rejects_dpr_change_within_supported_band(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page)
    await _override_device_pixel_ratio(browser_page, 1 + 2**-25)
    real_capture = piccoma_adapter_module.capture_native_tile_replay

    async def change_dpr_after_materialization(*args, **kwargs):
        result = await real_capture(*args, **kwargs)
        await _override_device_pixel_ratio(browser_page, 1 - 2**-25)
        return result

    monkeypatch.setattr(
        piccoma_adapter_module,
        "capture_native_tile_replay",
        change_dpr_after_materialization,
    )
    with pytest.raises(UnknownPageStateError, match="page changed during capture"):
        await adapter.capture_page(browser_page)


@pytest.mark.parametrize("width", [775, NATIVE_WIDTH])
async def test_piccoma_native_capture_keeps_png_when_lossless_webp_encode_fails(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch, width: int
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page, width=width)

    def fail_encoder(*_args, **_kwargs):
        raise piccoma_native_capture_module.NativeCaptureUnavailable(
            "webp_codec_unavailable"
        )

    monkeypatch.setattr(
        piccoma_native_capture_module, "encode_lossless_webp", fail_encoder
    )
    captures = await adapter.capture_page(browser_page)

    assert captures is not None and len(captures) == 1
    captured = captures[0]
    assert captured.mime_type == "image/png"
    assert captured.file_extension == ".png"
    metadata = await adapter.collect_debug_metadata(browser_page)
    assert metadata["piccoma_capture"]["method"] == "native_tile_replay_png"
    assert metadata["piccoma_capture"]["source_native"] is True
    assert metadata["piccoma_capture"]["encoding_fallback_reason"] == "webp_codec_unavailable"
    assert metadata["piccoma_capture"]["output_format"] == "image/png"
    assert metadata["piccoma_capture"]["output_lossless"] is True


async def test_piccoma_capture_metadata_resets_across_pages_and_failed_capture(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = PiccomaAdapter()
    await _route_fixture(browser_page, native=True)
    listing_url = await _configure(adapter, browser_page)
    await browser_page.goto(listing_url, wait_until="commit")
    await adapter.initialize(browser_page)

    real_encoder = piccoma_native_capture_module.encode_lossless_webp

    def fail_encoder(*_args, **_kwargs):
        raise piccoma_native_capture_module.NativeCaptureUnavailable(
            "webp_codec_unavailable"
        )

    monkeypatch.setattr(
        piccoma_native_capture_module, "encode_lossless_webp", fail_encoder
    )
    first = await adapter.capture_page(browser_page)
    assert first is not None and first[0].mime_type == "image/png"
    first_metadata = (await adapter.collect_debug_metadata(browser_page))["piccoma_capture"]
    assert first_metadata["encoding_fallback_reason"] == "webp_codec_unavailable"
    assert first_metadata["output_format"] == "image/png"

    monkeypatch.setattr(
        piccoma_native_capture_module, "encode_lossless_webp", real_encoder
    )
    previous = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    await browser_page.locator("#p2 canvas").evaluate(
        "canvas => canvas.getContext('2d').clearRect(0, 0, 1, 1)"
    )
    second = await adapter.capture_page(browser_page)
    assert second is not None and second[0].mime_type == "image/png"
    second_metadata = (await adapter.collect_debug_metadata(browser_page))["piccoma_capture"]
    assert second_metadata["method"] == "core_canvas_or_locator_png"
    assert second_metadata["fallback_reason"] == "unsupported_target_operation_count"
    assert second_metadata["encoding_fallback_reason"] is None
    assert second_metadata["output_format"] == "image/png"
    assert second_metadata["output_lossless"] is True

    previous = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    third = await adapter.capture_page(browser_page)
    assert third is not None and third[0].mime_type == "image/webp"
    third_metadata = (await adapter.collect_debug_metadata(browser_page))["piccoma_capture"]
    assert third_metadata["method"] == "native_tile_replay_lossless_webp"
    assert third_metadata["encoding_fallback_reason"] is None
    assert third_metadata["output_format"] == "image/webp"
    assert third_metadata["output_lossless"] is True

    await browser_page.evaluate(
        """() => {
          document.querySelector('#p3').classList.remove('current');
          document.querySelector('#p2').classList.add('current');
        }"""
    )
    with pytest.raises(UnknownPageStateError):
        await adapter.capture_page(browser_page)
    failed_metadata = (await adapter.collect_debug_metadata(browser_page))["piccoma_capture"]
    assert failed_metadata["method"] == "not_captured"
    assert failed_metadata["encoding_fallback_reason"] is None
    assert failed_metadata["output_format"] is None
    assert failed_metadata["output_lossless"] is None


@pytest.mark.parametrize("width", [775, NATIVE_WIDTH])
async def test_piccoma_native_revalidation_fallback_clears_encoding_metadata(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch, width: int
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page, width=width)

    async def reject_native_result(*_args, **_kwargs):
        return "test_native_revalidation_failed"

    monkeypatch.setattr(
        piccoma_adapter_module,
        "validate_native_capture_still_current",
        reject_native_result,
    )
    if width == 775:
        with pytest.raises(UnknownPageStateError, match="requires verified native capture"):
            await adapter.capture_page(browser_page)
    else:
        captures = await adapter.capture_page(browser_page)
        assert captures is not None and len(captures) == 1
        assert captures[0].mime_type == "image/png"
        assert captures[0].file_extension == ".png"
    metadata = await adapter.collect_debug_metadata(browser_page)
    piccoma_capture = metadata["piccoma_capture"]
    assert piccoma_capture["method"] == ("native_tile_replay_lossless_webp" if width == 775 else "core_canvas_or_locator_png")
    assert piccoma_capture["source_native"] is (width == 775)
    assert piccoma_capture["fallback_reason"] == "test_native_revalidation_failed"
    assert piccoma_capture["encoding_fallback_reason"] is None
    assert piccoma_capture["output_format"] == (None if width == 775 else "image/png")


async def test_piccoma_core_png_fallback_rejects_webp_result(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page, extra_paint=True)
    source = Image.new("RGB", (NATIVE_WIDTH, NATIVE_HEIGHT), (17, 33, 65))
    png = BytesIO()
    source.save(png, format="PNG")
    webp = piccoma_native_capture_module.encode_lossless_webp(
        png.getvalue(), width=NATIVE_WIDTH, height=NATIVE_HEIGHT
    )

    async def return_webp_for_core_fallback(_locator):
        return webp

    monkeypatch.setattr(
        piccoma_adapter_module, "capture_locator", return_webp_for_core_fallback
    )
    with pytest.raises(UnknownPageStateError, match="format or dimensions"):
        await adapter.capture_page(browser_page)


async def test_piccoma_native_capture_stops_if_target_changes_after_webp_materialization(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page)
    capture_native = piccoma_adapter_module.capture_native_tile_replay

    async def materialize_then_reset(*args, **kwargs):
        result = await capture_native(*args, **kwargs)
        await browser_page.locator("#p1 canvas").evaluate(
            "canvas => canvas.width = canvas.width"
        )
        return result

    monkeypatch.setattr(
        piccoma_adapter_module, "capture_native_tile_replay", materialize_then_reset
    )
    with pytest.raises(UnknownPageStateError, match="canvas changed during capture"):
        await adapter.capture_page(browser_page)


@pytest.mark.parametrize("width", [775, NATIVE_WIDTH])
async def test_piccoma_native_tile_replay_uses_screenshot_when_target_has_extra_paint(
    browser_page: Page,
    width: int,
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page, extra_paint=True, width=width)

    if width == 775:
        # Width admission alone cannot authorize native capture or a screenshot.
        with pytest.raises(UnknownPageStateError, match="requires verified native capture"):
            await adapter.capture_page(browser_page)
    else:
        captures = await adapter.capture_page(browser_page)
        assert captures is not None and len(captures) == 1
        assert (captures[0].width, captures[0].height) == (width, NATIVE_HEIGHT)
    metadata = await adapter.collect_debug_metadata(browser_page)
    assert metadata["piccoma_capture"]["method"] == ("not_captured" if width == 775 else "core_canvas_or_locator_png")
    assert metadata["piccoma_capture"]["source_native"] is False
    assert metadata["piccoma_capture"]["fallback_reason"] == "unsupported_target_operation_count"
    assert await browser_page.evaluate("window.forbiddenClicks") == 0


async def test_piccoma_native_replay_falls_back_for_visible_overlapping_sibling(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page, overlay_sibling=True)

    captures = await adapter.capture_page(browser_page)

    assert captures is not None and len(captures) == 1
    metadata = await adapter.collect_debug_metadata(browser_page)
    assert metadata["piccoma_capture"]["method"] == "core_canvas_or_locator_png"
    assert metadata["piccoma_capture"]["source_native"] is False
    assert metadata["piccoma_capture"]["fallback_reason"] == "white_backdrop_unproven"
    with Image.open(BytesIO(captures[0].data)).convert("RGB") as screenshot:
        assert screenshot.getpixel((0, 0)) == (255, 0, 0)


async def test_piccoma_screenshot_fallback_stops_if_target_resets_during_capture(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page, extra_paint=True)
    real_capture = piccoma_adapter_module.capture_locator

    async def reset_before_screenshot(locator: object):
        await browser_page.locator("#p1 canvas").evaluate(
            "canvas => canvas.width = canvas.width"
        )
        return await real_capture(locator)  # type: ignore[arg-type]

    monkeypatch.setattr(piccoma_adapter_module, "capture_locator", reset_before_screenshot)
    with pytest.raises(UnknownPageStateError, match="canvas changed during capture"):
        await adapter.capture_page(browser_page)


async def test_piccoma_fallback_monitors_untraced_canvas_generation(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = PiccomaAdapter()
    await _start(adapter, browser_page)
    await browser_page.evaluate(
        "window.__piccomaNativeCapture.retire(document.querySelector('#p1 canvas'))"
    )
    target = await adapter.get_capture_target(browser_page)
    baseline = await snapshot_native_trace(browser_page, target)
    assert baseline is not None and baseline["events"] == []
    assert baseline["retired"] is True
    real_capture = piccoma_adapter_module.capture_locator

    async def reset_before_screenshot(locator: object):
        await browser_page.locator("#p1 canvas").evaluate(
            "canvas => canvas.width = canvas.width"
        )
        return await real_capture(locator)  # type: ignore[arg-type]

    monkeypatch.setattr(piccoma_adapter_module, "capture_locator", reset_before_screenshot)
    with pytest.raises(UnknownPageStateError, match="canvas changed during capture"):
        await adapter.capture_page(browser_page)


@pytest.mark.parametrize(
    "reset_kind", ["property", "namespace", "attr_value", "detached_named_map"]
)
async def test_piccoma_native_replay_stops_on_same_value_canvas_reset(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch, reset_kind: str
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page)
    await browser_page.evaluate(
        """resetKind => {
          const api = window.__piccomaNativeCapture;
          const original = api.replay;
          api.replay = async (...args) => {
            const result = await original(...args);
            const canvas = document.querySelector('#p1 canvas');
            if (resetKind === 'property') canvas.width = canvas.width;
            else if (resetKind === 'namespace')
              canvas.setAttributeNS(null, 'width', String(canvas.width));
            else if (resetKind === 'attr_value')
              canvas.getAttributeNode('width').value = String(canvas.width);
            else {
              const parent = canvas.parentElement;
              canvas.remove();
              await new Promise(resolve => setTimeout(resolve, 0));
              const copiedWidth = canvas.getAttributeNode('width').cloneNode();
              canvas.attributes.setNamedItem(copiedWidth);
              parent.append(canvas);
            }
            return result;
          };
        }""",
        reset_kind,
    )
    fallback_calls = 0

    async def unexpected_fallback(_locator: object):
        nonlocal fallback_calls
        fallback_calls += 1
        raise AssertionError("active target reset must not fall back to a screenshot")

    monkeypatch.setattr(piccoma_adapter_module, "capture_locator", unexpected_fallback)
    with pytest.raises(UnknownPageStateError, match="changed during source-native capture"):
        await adapter.capture_page(browser_page)
    assert fallback_calls == 0


async def test_piccoma_named_node_map_remove_named_item_ns_preserves_native_result(
    browser_page: Page,
) -> None:
    native_result = await browser_page.evaluate(
        """() => {
          const namespace = 'urn:piccoma-test';
          const div = document.createElement('div');
          div.setAttributeNS(namespace, 'test:mark', 'value');
          const removed = NamedNodeMap.prototype.removeNamedItemNS.call(
            div.attributes, namespace, 'mark'
          );
          return {
            name: removed.name,
            localName: removed.localName,
            namespaceURI: removed.namespaceURI,
            value: removed.value,
            remains: div.hasAttributeNS(namespace, 'mark'),
          };
        }"""
    )

    await browser_page.evaluate(TRACE_INIT_SCRIPT)
    hooked_result = await browser_page.evaluate(
        """() => {
          const namespace = 'urn:piccoma-test';
          const div = document.createElement('div');
          div.setAttributeNS(namespace, 'test:mark', 'value');
          const removed = div.attributes.removeNamedItemNS(namespace, 'mark');
          return {
            name: removed.name,
            localName: removed.localName,
            namespaceURI: removed.namespaceURI,
            value: removed.value,
            remains: div.hasAttributeNS(namespace, 'mark'),
          };
        }"""
    )

    assert hooked_result == native_result


async def test_piccoma_native_replay_falls_back_when_source_reloads_same_url(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page)
    await browser_page.evaluate(
        """() => {
          const api = window.__piccomaNativeCapture;
          const original = api.replay;
          api.replay = async (...args) => {
            const result = await original(...args);
            const image = window.__piccomaFixtureImage;
            image.onload = null;
            image.src = image.src;
            return result;
          };
        }"""
    )

    captures = await adapter.capture_page(browser_page)

    assert captures is not None and len(captures) == 1
    metadata = await adapter.collect_debug_metadata(browser_page)
    assert metadata["piccoma_capture"]["method"] == "core_canvas_or_locator_png"
    assert metadata["piccoma_capture"]["source_native"] is False
    assert metadata["piccoma_capture"]["fallback_reason"] == "source_generation_changed_during_replay"
    assert (captures[0].width, captures[0].height) == (NATIVE_WIDTH, NATIVE_HEIGHT)
    assert await browser_page.evaluate("window.forbiddenClicks") == 0


async def test_piccoma_native_trace_eviction_releases_heavy_canvas_references(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page)
    await browser_page.evaluate(
        """() => {
          const image = window.__piccomaFixtureImage;
          for (let index = 0; index < 16; index++) {
            const canvas = document.createElement('canvas');
            canvas.width = 2;
            canvas.height = 2;
            document.body.append(canvas);
            canvas.getContext('2d').drawImage(image, 0, 0);
          }
        }"""
    )
    target = await adapter.get_capture_target(browser_page)
    evicted = await snapshot_native_trace(browser_page, target)
    assert evicted is not None
    assert evicted["retained"] is False
    assert evicted["retired"] is True
    assert evicted["events"] == []
    assert evicted["sourceStates"] == []
    baseline = target_generation_signature(evicted)
    assert baseline is not None

    await target.evaluate("canvas => canvas.width = canvas.width")
    changed = await snapshot_native_trace(browser_page, target)
    assert target_generation_signature(changed) != baseline


@pytest.mark.parametrize("release_completed", [False, True])
async def test_piccoma_global_trace_overflow_keeps_only_lightweight_generations(
    browser_page: Page, release_completed: bool,
) -> None:
    adapter = PiccomaAdapter()
    await _start_native_fixture(adapter, browser_page)
    pressure_script = """releaseCompleted => {
          const count = Math.ceil(window.__piccomaNativeCapture.limits.total / 500) + 1;
          for (let index = 0; index < count; index++) {
            const canvas = document.createElement('canvas');
            canvas.width = 2; canvas.height = 2;
            document.body.append(canvas);
            const context = canvas.getContext('2d');
            for (let event = 0; event < 500; event++) context.fillRect(0, 0, 1, 1);
            if (releaseCompleted) {
              window.__piccomaNativeCapture.retire(canvas);
              // Retirement is idempotent; repeating it must not free others' budget.
              window.__piccomaNativeCapture.retire(canvas);
            }
          }
        }"""
    await browser_page.evaluate(pressure_script, release_completed)
    if release_completed:
        target = await adapter.get_capture_target(browser_page)
        snapshot = await snapshot_native_trace(browser_page, target)
        assert snapshot["totalOverflow"] is False
        assert snapshot["retired"] is False
        assert len(snapshot["events"]) == 411
        captured = (await adapter.capture_page(browser_page))[0]
        assert captured.mime_type == "image/webp"
        assert adapter._capture_fallback_reason is None
        # The same live limit must still trip after completed-page reuse, even
        # though the lifetime event count has already exceeded it once.
        await browser_page.evaluate(pressure_script, False)
    await browser_page.evaluate(
        """() => {
          const canvas = document.createElement('canvas');
          document.body.append(canvas);
          canvas.getContext('2d').fillRect(0, 0, 1, 1);
          window.__piccomaPostOverflowCanvas = canvas;
        }"""
    )
    post_overflow = browser_page.locator("canvas").last
    snapshot = await snapshot_native_trace(browser_page, post_overflow)
    assert snapshot is not None
    assert snapshot["totalOverflow"] is True
    assert snapshot["retired"] is True
    assert snapshot["events"] == []
    assert snapshot["sourceStates"] == []
    baseline = target_generation_signature(snapshot)
    assert baseline is not None

    await post_overflow.evaluate("canvas => canvas.height = canvas.height")
    changed = await snapshot_native_trace(browser_page, post_overflow)
    assert target_generation_signature(changed) != baseline


async def test_piccoma_white_composite_matches_fractional_partial_alpha_browser_pixels(
    browser_page: Page,
) -> None:
    await browser_page.set_content(
        """<!doctype html><html><body style="margin:0;background:white">
          <canvas id="target" width="16" height="16" style="display:block"></canvas>
        </body></html>"""
    )
    target = browser_page.locator("#target")
    raw_data_url = await target.evaluate(
        """canvas => {
          const source = document.createElement('canvas');
          source.width = 3; source.height = 3;
          const sourceContext = source.getContext('2d');
          const pixels = sourceContext.createImageData(3, 3);
          for (let y = 0; y < 3; y++) for (let x = 0; x < 3; x++) {
            const offset = (y * 3 + x) * 4;
            pixels.data[offset] = 177; pixels.data[offset + 1] = 19;
            pixels.data[offset + 2] = 91;
            pixels.data[offset + 3] = [0, 128, 255][x];
          }
          sourceContext.putImageData(pixels, 0, 0);
          const context = canvas.getContext('2d');
          context.drawImage(source, 0, 0, 3, 3, 0.25, 0.25, 15.5, 15.5);
          return canvas.toDataURL('image/png');
        }"""
    )
    raw_png = base64.b64decode(raw_data_url.split(",", 1)[1])
    with Image.open(BytesIO(raw_png)) as image:
        alpha = image.getchannel("A")
        assert alpha.getextrema()[0] < 255
        assert alpha.getextrema()[1] == 255
        assert any(0 < value < 255 for value in alpha.tobytes())
    screenshot = await target.screenshot(animations="disabled")
    composited = composite_replay_png_on_white(raw_png, width=16, height=16)
    with (
        Image.open(BytesIO(screenshot)) as browser_pixels,
        Image.open(BytesIO(composited)) as native_pixels,
    ):
        browser_rgb = browser_pixels.convert("RGB")
        native_rgb = native_pixels.convert("RGB")
        assert ImageChops.difference(browser_rgb, native_rgb).getbbox() is None


async def test_piccoma_white_backdrop_gate_rejects_background_clip_text_for_partial_alpha(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.set_content(
        """<!doctype html><html><body style="margin:0;background:rgb(255,0,0)">
          <div id="cover" style="width:16px;height:16px;background:white;
              background-clip:text;color:transparent">
            <canvas id="target" width="16" height="16" style="display:block"></canvas>
          </div>
        </body></html>"""
    )
    await browser_page.evaluate(TRACE_INIT_SCRIPT)
    target = browser_page.locator("#target")
    png_data_url = await target.evaluate(
        """canvas => {
          const ctx = canvas.getContext('2d');
          const pixels = ctx.createImageData(16, 16);
          for (let y = 0; y < 16; y++) for (let x = 0; x < 16; x++) {
            const offset = (y * 16 + x) * 4;
            pixels.data[offset] = 30; pixels.data[offset + 1] = 60;
            pixels.data[offset + 2] = 90; pixels.data[offset + 3] = x < 8 ? 0 : 128;
          }
          ctx.putImageData(pixels, 0, 0);
          return canvas.toDataURL('image/png');
        }"""
    )
    raw_png = base64.b64decode(png_data_url.split(",", 1)[1])
    paint = await target.evaluate(
        "canvas => window.__piccomaNativeCapture.paintSnapshot(canvas)"
    )
    assert paint["ancestors"][1]["backgroundClip"] == "text"
    assert not validate_white_paint_path(paint, width=16, height=16)

    locator_png = await target.screenshot(animations="disabled")
    assumed_white = composite_replay_png_on_white(raw_png, width=16, height=16)
    with (
        Image.open(BytesIO(locator_png)) as rendered,
        Image.open(BytesIO(assumed_white)) as white_composite,
    ):
        assert ImageChops.difference(
            rendered.convert("RGB"), white_composite.convert("RGB")
        ).getbbox() is not None


async def _configure(adapter: PiccomaAdapter, page: Page, *, mode: str = "auto") -> str:
    await adapter.prepare_page(page)
    await adapter.configure_run(page, mode)  # manual CLI defaults to auto
    await adapter.configure_target_identity(f"{PRODUCT_ID}:{EPISODE_ID}", WORK_KEY)
    return adapter.resolve_initial_navigation_url(SOURCE_URL)


async def _route_fixture(
    page: Page,
    *,
    status: str = "free",
    viewer_options: dict[str, object] | None = None,
    viewer_redirect: str | None = None,
    native: bool = False,
) -> dict[str, int]:
    counts = {"viewer": 0, "next_episode": 0, "jpeg": 0}
    body = _synthetic_png()

    async def route_handler(route: object) -> None:
        request = route.request  # type: ignore[attr-defined]
        path = request.url.split("?", 1)[0]
        if native and path.startswith("https://pcm.kakaocdn.net/dna/a/b/c/i") and path.endswith(".jpg"):
            image_name = path.rsplit("/", 1)[-1]
            page_salt = int(image_name[1:-4])
            counts["jpeg"] += 1
            await route.fulfill(
                status=200,
                body=_synthetic_tile_jpeg(page_salt=page_salt),
                content_type="image/jpeg",
            )  # type: ignore[attr-defined]
        elif path.startswith("https://pcm.kakaocdn.net/"):
            await route.fulfill(status=200, body=body, content_type="image/png")  # type: ignore[attr-defined]
        elif path.endswith(f"/web/product/{PRODUCT_ID}/episodes"):
            await route.fulfill(status=200, body=_listing_html(status=status), content_type="text/html; charset=utf-8")  # type: ignore[attr-defined]
        elif path.endswith(f"/web/viewer/{PRODUCT_ID}/{EPISODE_ID}"):
            counts["viewer"] += 1
            final_url = viewer_redirect or (
                f"https://piccoma.com/web/viewer/s/{PRODUCT_ID}/{EPISODE_ID}"
                if status in {"granted", "owned"} else None
            )
            body_html = _native_batch_viewer_html() if native else _viewer_html(**(viewer_options or {}))
            if final_url:
                # Model the final reader URL locally. Playwright does not
                # route the follow-up of a fulfilled HTTP redirect, so a 302
                # fixture would accidentally depend on the external site.
                body_html = body_html.replace(
                    "<head>",
                    f"<head><script>history.replaceState(null,'',{json.dumps(final_url)});</script>",
                    1,
                )
            await route.fulfill(
                status=200, body=body_html, content_type="text/html; charset=utf-8"
            )  # type: ignore[attr-defined]
        elif path.startswith("https://piccoma.com/web/viewer/"):
            await route.fulfill(
                status=200,
                body=_native_batch_viewer_html() if native else _viewer_html(**(viewer_options or {})),
                content_type="text/html; charset=utf-8",
            )  # type: ignore[attr-defined]
        else:
            await route.fulfill(status=404, body="missing")  # type: ignore[attr-defined]

    await page.route("**/*", route_handler)
    return counts


async def _start(
    adapter: PiccomaAdapter,
    page: Page,
    *,
    status: str = "free",
    viewer_options: dict[str, object] | None = None,
    viewer_redirect: str | None = None,
    mode: str = "auto",
) -> dict[str, int]:
    counts = await _route_fixture(
        page,
        status=status,
        viewer_options=viewer_options,
        viewer_redirect=viewer_redirect,
    )
    listing_url = await _configure(adapter, page, mode=mode)
    await page.goto(listing_url, wait_until="commit")
    await adapter.initialize(page)
    return counts


async def test_piccoma_auto_preflight_routes_only_exact_free_and_normalizes_to_p1(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    counts = await _start(
        adapter,
        browser_page,
        viewer_options={"initial_page": 2, "resume_dialog": True},
    )

    assert counts["viewer"] == 1
    assert browser_page.url == SOURCE_URL
    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    assert await adapter.get_content_identity(browser_page) == ContentIdentity(
        page_id="p1", page_number=1, source_id=f"{PRODUCT_ID}:{EPISODE_ID}"
    )
    assert await browser_page.evaluate("window.resumeClicks") == 0
    assert await browser_page.evaluate("window.cancelClicks") == 1
    assert await browser_page.evaluate("window.forbiddenClicks") == 0


async def test_piccoma_delayed_exact_resume_prompt_is_handled_safely(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _start(
        adapter,
        browser_page,
        viewer_options={
            "initial_page": 2,
            "resume_dialog": True,
            "delayed_resume_ms": 250,
        },
    )

    assert await adapter._current_id(browser_page) == "p1"
    assert await browser_page.evaluate("window.cancelClicks") == 1
    assert await browser_page.evaluate("window.resumeClicks") == 0
    assert await browser_page.evaluate("window.forbiddenClicks") == 0


async def test_piccoma_exact_last_page_resume_prompt_is_cancelled_safely(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _start(
        adapter,
        browser_page,
        viewer_options={
            "initial_page": 3,
            "resume_dialog": True,
            "resume_variant": "last",
        },
    )

    assert await adapter._current_id(browser_page) == "p1"
    assert await browser_page.evaluate("window.cancelClicks") == 1
    assert await browser_page.evaluate("window.resumeClicks") == 0
    assert await browser_page.evaluate("window.forbiddenClicks") == 0


@pytest.mark.parametrize("resume_variant", ["mixed", "extra"])
async def test_piccoma_near_miss_last_page_resume_prompt_fails_closed(
    browser_page: Page, resume_variant: str
) -> None:
    adapter = PiccomaAdapter()
    await _route_fixture(
        browser_page,
        viewer_options={
            "resume_dialog": True,
            "resume_variant": resume_variant,
        },
    )
    listing_url = await _configure(adapter, browser_page)
    await browser_page.goto(listing_url, wait_until="commit")

    with pytest.raises(UnknownPageStateError, match="resume prompt"):
        await adapter.initialize(browser_page)
    assert await browser_page.evaluate("window.cancelClicks") == 0
    assert await browser_page.evaluate("window.resumeClicks") == 0
    assert await browser_page.evaluate("window.forbiddenClicks") == 0


@pytest.mark.parametrize(
    "status", ["quota", "zero_plus", "binge", "paid", "campaign_paid", "expiring_grant"]
)
async def test_piccoma_stale_nonfree_listing_never_enters_viewer(
    browser_page: Page, status: str
) -> None:
    adapter = PiccomaAdapter()
    counts = await _route_fixture(browser_page, status=status)
    listing_url = await _configure(adapter, browser_page, mode="direct")
    await browser_page.goto(listing_url, wait_until="commit")

    with pytest.raises(AccessResourceUnavailableError):
        await adapter.initialize(browser_page)
    assert counts["viewer"] == 0
    assert browser_page.url == listing_url


def _ticket_listing_html(
    kind: str,
    *,
    granted: bool = False,
    product_id: str = PRODUCT_ID,
    episode_id: str = EPISODE_ID,
) -> str:
    if granted:
        status_classes = "PCM-epList_status_waitfreeRead"
        status_label = "\u95b2\u89a7\u671f\u9650 \u6b8b\u308a71\u6642\u9593"
        user_access = "require"
    else:
        marker = {
            "waitfree": "PCM-epList_status_waitfree",
            "zero_plus": "PCM-epList_status_waitfree PCM-epList_status_zeroPlus",
            "binge_free": "PCM-epList_status_waitfree PCM-epList_status_bingefree",
        }[kind]
        status_classes = marker
        status_label = "\u00a50"
        user_access = "require"
    return f"""<!doctype html><html><body>
      <main id="js_contentBody"><h1 class="PCM-headTitle_name">Fixture Work</h1>
      <div id="js_episodeList" class="PCM-list_asc">
        <a href="#" data-product_id="{product_id}" data-episode_id="{episode_id}"
           data-user_access="{user_access}">
          <span class="PCM-epList_status {status_classes}">{status_label}</span>
        </a>
      </div></main>
      <script>
        window._init_ = {{login: true}};
        document.querySelector('#js_episodeList a').addEventListener('click', async event => {{
          event.preventDefault();
          if (window.ticketExternalPostBeforeAccess) {{
            try {{
              await fetch('https://analytics.tiktok.com/api/v2/pixel/act', {{
                method:'POST', mode:'no-cors', body:'fixture-event'
              }});
            }} catch (_) {{}}
          }}
          if (window.ticketExternalIframePostBeforeAccess) {{
            const tracker = document.createElement('iframe');
            tracker.name = 'piccoma-external-tracker';
            document.body.appendChild(tracker);
            const form = document.createElement('form');
            form.method = 'POST';
            form.action = 'https://p.clarity.ms/collect';
            form.target = tracker.name;
            const field = document.createElement('input');
            field.name = 'event'; field.value = 'fixture';
            form.appendChild(field); document.body.appendChild(form); form.submit();
            await new Promise(resolve => setTimeout(resolve, 30));
          }}
          const fields = new URLSearchParams({{
            current_episode_id: window.ticketCurrentEpisodeContext, episode_id: '{episode_id}',
            product_id: (window.ticketRequestProductId || '{product_id}'),
            referrer_type: 'episode'
          }});
          const response = await fetch('/web/user/access', {{method:'POST', body:fields}});
          const payload = await response.json();
          if (window.ticketDuplicateAccessRequest) {{
            void fetch('/web/user/access', {{method:'POST', body:fields}}).catch(() => {{}});
            await new Promise(resolve => setTimeout(resolve, 50));
          }}
          if (window.ticketIframeNavigationAttempt) {{
            const frame = document.createElement('iframe');
            frame.src = '/web/product/{product_id}/point/{episode_id}';
            document.body.appendChild(frame);
            await new Promise(resolve => setTimeout(resolve, 50));
          }}
          if (window.ticketPopupAttempt) window.open('/web/product/{product_id}/point/{episode_id}');
          if (window.ticketRedirectOnStatus && payload.status === 21300) {{
            location.href = '/web/product/{product_id}/point/{episode_id}'; return;
          }}
          const modal = document.createElement('div');
          modal.className = 'jconfirm-open PCM-pcmConfirm';
          modal.innerHTML = window.ticketModalMarkup;
          document.body.appendChild(modal);
        }});
      </script>
    </body></html>"""


def _ticket_home_html(
    kind: str,
    *,
    activated: bool,
    daily_ready: bool,
    zero_plus_count: int = 6,
    binge_count: int = 30,
    post_zero_plus_delta: int = 0,
    post_binge_delta: int = 0,
) -> str:
    server = "2026-11-18 06:00:00"
    charge = "2026-11-17 06:00:00" if daily_ready else "2026-11-18 20:00:00"
    if activated and kind == "waitfree":
        charge = "2026-11-19 06:00:00"
    if activated:
        zero_plus_count -= post_zero_plus_delta
        binge_count -= post_binge_delta
    zero_plus_text = (
        f"{zero_plus_count}/6\u679a\uff082\u6642\u9593\u6bce\u306b\u56de\u5fa9\uff09 "
        "0\u679a\uff08\u30d7\u30ec\u30bc\u30f3\u30c8\uff09"
    )
    binge_text = (
        f"{binge_count}/30\u679a\uff081\u4f5c\u54c1\u3067\u4f7f\u7528\u53ef\u80fd\uff09"
    )
    return f"""<!doctype html><html><body>
      <main id="js_contentBody"><h1 class="PCM-headTitle_name">Fixture Work</h1>
      <div id="js_freeChargeBar" class="PCM-chargeBar_waitfree"
        data-server_time="{server}" data-charge_time="{charge}"
        data-charge_duration="82800"></div>
      <div class="PCM-freeplusStatusBar">{zero_plus_text}</div>
      <div class="PCM-bingefreeStatusBar">{binge_text}</div>
      </main></body></html>"""


@pytest.mark.parametrize(
    ("resource", "kind", "daily", "stock", "expected", "malformed"),
    [
        ("work_ticket", "waitfree", True, 6, 1, False),
        ("work_ticket", "waitfree", False, 6, 0, False),
        ("work_ticket", "zero_plus", True, 2, 3, False),
        ("work_ticket", "zero_plus", False, 2, 2, False),
        ("work_ticket", "zero_plus", False, 0, 0, False),
        ("binge_ticket", "binge_free", False, 2, 2, False),
        ("binge_ticket", "binge_free", False, 0, 0, False),
        ("binge_ticket", "binge_free", True, 2, 0, False),
        ("work_ticket", "binge_free", False, 30, 0, False),
        ("binge_ticket", "zero_plus", False, 6, 0, False),
        ("work_ticket", "zero_plus", False, 2, 0, True),
        ("binge_ticket", "binge_free", False, 2, 0, True),
        ("piccoma_ticket_auto", "waitfree", False, 6, 0, False),
        ("piccoma_ticket_auto", "waitfree", True, 6, 1, False),
        ("piccoma_ticket_auto", "zero_plus", False, 0, 0, False),
        ("piccoma_ticket_auto", "zero_plus", True, 2, 3, False),
        ("piccoma_ticket_auto", "binge_free", False, 2, 2, False),
        ("piccoma_ticket_auto", "binge_free", True, 2, 3, False),
        ("piccoma_ticket_auto", "zero_plus", False, 2, 0, True),
        ("piccoma_ticket_auto", "binge_free", False, 2, 0, True),
    ],
)
@pytest.mark.parametrize("combined", [False, True], ids=["single", "combined"])
async def test_piccoma_work_grant_snapshot_bounds_pool_without_episode_attempts(
    browser_page: Page, resource: str, kind: str, daily: bool, stock: int,
    expected: int, malformed: bool, combined: bool,
) -> None:
    listing = _ticket_listing_html(kind)
    marker = {
        "waitfree": "", "zero_plus": "PCM-epList_status_zeroPlus",
        "binge_free": "PCM-epList_status_bingefree",
    }[kind]
    extra_rows = "".join(
        f'<a data-product_id="{PRODUCT_ID}" data-episode_id="{episode}" data-user_access="require">'
        f'<span class="PCM-epList_status PCM-epList_status_waitfree {marker}">¥0</span></a>'
        for episode in ("102", "103", "104")
    )
    listing = listing.replace("</div></main>", extra_rows + "</div></main>")
    home = _ticket_home_html(
        kind, activated=False, daily_ready=daily, zero_plus_count=stock, binge_count=stock,
    )
    if malformed:
        home = home.replace("PCM-freeplusStatusBar", "unknown-freeplus").replace(
            "PCM-bingefreeStatusBar", "unknown-binge"
        )
    requests: list[tuple[str, str]] = []

    async def route_handler(route) -> None:
        path = urlsplit(route.request.url).path
        requests.append((route.request.method, path))
        body = listing if path.endswith("/episodes") else home
        assert path in {f"/web/product/{PRODUCT_ID}", f"/web/product/{PRODUCT_ID}/episodes"}
        await route.fulfill(status=200, body=body, content_type="text/html; charset=utf-8")

    await browser_page.route("**/*", route_handler)
    candidates = tuple(
        SimpleNamespace(
            source_id=index, site="piccoma", work_id=7, quota_resource=resource,
            locator=f"https://piccoma.com/web/viewer/{PRODUCT_ID}/{episode}",
            external_id=f"{PRODUCT_ID}:{episode}",
        )
        for index, episode in enumerate(("101", "102", "103", "104"), start=1)
    )
    adapter = PiccomaAdapter()

    async def resolve():
        if not combined:
            return await adapter.resolve_access_resource_candidates(browser_page, candidates, resource)
        pools = {name: tuple(SimpleNamespace(**{**vars(c), "quota_resource": name}) for c in candidates)
                 for name in dict.fromkeys((resource, "work_ticket", "binge_ticket"))}
        results = await adapter.resolve_access_resource_pools(browser_page, pools)
        assert results.keys() == pools.keys()
        return results[resource]

    if malformed:
        with pytest.raises(UnknownPageStateError, match="balance"):
            await resolve()
    else:
        result = await resolve()
        assert result.selected_source_ids == tuple(range(1, expected + 1))
        assert len(result.skipped_source_reasons) == 4 - expected
    assert requests.count(("GET", f"/web/product/{PRODUCT_ID}")) == 1
    assert requests.count(("GET", f"/web/product/{PRODUCT_ID}/episodes")) == 1
    assert all(method == "GET" and "/viewer/" not in path for method, path in requests)


async def _route_ticket_batch_fixture(page: Page) -> dict[str, int]:
    counts = {"access_posts": 0, "body_match": 0, "viewer_gets": 0, "jpeg": 0}
    activated = False
    image_fallback = _synthetic_png()
    action_handler = (
        "window.confirmationClicks++; "
        "sessionStorage.setItem('ticketClicks', window.confirmationClicks); "
        f"location.href='/web/viewer/{PRODUCT_ID}/{EPISODE_ID}'"
    )
    confirmation = (
        '<p class="ticket-confirmation">「待てば¥0」チャージ中です。 '
        '¥0+券で読みますか︖ 保有¥０+券： 6枚</p>'
        '<button class="btn-free-plus-ticket" onclick="'
        f'{action_handler}">¥0+券で読む</button>'
        '<button class="ticket-cancel">キャンセル</button>'
    )
    await page.add_init_script(
        "window.ticketModalMarkup = " + json.dumps(confirmation, ensure_ascii=False) + ";"
        + "window.ticketExternalPostBeforeAccess = true;"
        + "window.ticketExternalIframePostBeforeAccess = true;"
        + "window.ticketCurrentEpisodeContext = '12345';"
        + "window.confirmationClicks = Number(sessionStorage.getItem('ticketClicks') || 0);"
    )

    async def route_handler(route: object) -> None:
        nonlocal activated
        request = route.request  # type: ignore[attr-defined]
        parsed = urlsplit(request.url)
        method = request.method.upper()
        if parsed.hostname == "pcm.kakaocdn.net":
            if parsed.path.endswith(".jpg"):
                page_number = int(parsed.path.rsplit("/", 1)[-1][1:-4])
                counts["jpeg"] += 1
                await route.fulfill(  # type: ignore[attr-defined]
                    status=200,
                    body=_synthetic_tile_jpeg(page_salt=page_number),
                    content_type="image/jpeg",
                )
            else:
                await route.fulfill(  # type: ignore[attr-defined]
                    status=200, body=image_fallback, content_type="image/png"
                )
            return
        if parsed.hostname not in {"piccoma.com", "www.piccoma.com"}:
            if method not in {"GET", "HEAD", "OPTIONS"}:
                counts["external_mutations_reached"] = (
                    counts.get("external_mutations_reached", 0) + 1
                )
            await route.abort()  # type: ignore[attr-defined]
            return
        if parsed.path == "/web/user/access" and method == "POST":
            counts["access_posts"] += 1
            fields = parse_qs(request.post_data or "", keep_blank_values=True)
            if (
                set(fields)
                == {"current_episode_id", "episode_id", "product_id", "referrer_type"}
                and fields.get("product_id") == [PRODUCT_ID]
                and fields.get("episode_id") == [EPISODE_ID]
                and len(fields.get("current_episode_id", ())) == 1
                and fields.get("current_episode_id") != [EPISODE_ID]
                and len(fields.get("referrer_type", ())) == 1
            ):
                counts["body_match"] += 1
            await route.fulfill(  # type: ignore[attr-defined]
                status=200, body=json.dumps({"status": 24000}), content_type="application/json"
            )
        elif parsed.path == f"/web/product/{PRODUCT_ID}/episodes":
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body=_ticket_listing_html("zero_plus", granted=activated),
                content_type="text/html; charset=utf-8",
            )
        elif parsed.path == f"/web/product/{PRODUCT_ID}":
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body=_ticket_home_html(
                    "zero_plus",
                    activated=activated,
                    daily_ready=False,
                    zero_plus_count=6,
                    post_zero_plus_delta=1,
                ),
                content_type="text/html; charset=utf-8",
            )
        elif parsed.path == f"/web/viewer/{PRODUCT_ID}/{EPISODE_ID}":
            counts["viewer_gets"] += 1
            activated = True
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body=_native_batch_viewer_html(),
                content_type="text/html; charset=utf-8",
            )
        else:
            await route.fulfill(status=404, body="missing")  # type: ignore[attr-defined]

    await page.route("**/*", route_handler)
    return counts


async def _prepare_ticket_fixture(
    page: Page,
    monkeypatch: pytest.MonkeyPatch,
    *,
    kind: str,
    status_code: int,
    daily_ready: bool,
    zero_plus_count: int = 6,
    binge_count: int = 30,
    modal_extra: str = "",
    modal_zero_plus_count: int = 6,
    modal_binge_work_count: int = 30,
    action_navigates: bool = True,
    redirect_on_status: bool = False,
    request_product_id: str = PRODUCT_ID,
    current_episode_context: str = EPISODE_ID,
    external_post_before_access: bool = False,
    external_iframe_post_before_access: bool = False,
    login: bool = True,
    duplicate_access_request: bool = False,
    iframe_navigation_attempt: bool = False,
    popup_attempt: bool = False,
    purchase_post_on_affirmative: bool = False,
    post_zero_plus_delta: int | None = None,
    post_binge_delta: int | None = None,
    quota_resource: str = "piccoma_ticket_auto",
) -> tuple[PiccomaAdapter, dict[str, int], list[object], list[object], str]:
    if post_zero_plus_delta is None:
        post_zero_plus_delta = int(kind == "zero_plus")
    if post_binge_delta is None:
        post_binge_delta = int(kind == "binge_free")
    button_class = {
        "waitfree": "btn-waitfree",
        "zero_plus": "btn-free-plus-ticket",
        "binge_free": "btn-bingefree-ticket",
    }[kind]
    button_label = {
        "waitfree": "\uff62\u5f85\u3066\u3070\u00a50\uff63\u3067\u8aad\u3080",
        "zero_plus": "\u00a50+\u5238\u3067\u8aad\u3080",
        "binge_free": "\u7206\u8aad\u307f\u00a50\u5238\u3067\u8aad\u3080",
    }[kind]
    modal_text = {
        "waitfree": "\u300c\u5f85\u3066\u3070\u00a50\u300d\u3067\u8aad\u307f\u307e\u3059\u304b\uff1f",
        "zero_plus": (
            "\u300c\u5f85\u3066\u3070\u00a50\u300d\u30c1\u30e3\u30fc\u30b8\u4e2d\u3067\u3059\u3002 "
            "\u00a50+\u5238\u3067\u8aad\u307f\u307e\u3059\u304b\ufe16 "
            f"\u4fdd\u6709\u00a5\uff10+\u5238\uff1a {modal_zero_plus_count}\u679a"
        ),
        "binge_free": (
            "\u300c\u5f85\u3066\u3070\u00a50\u300d\u30c1\u30e3\u30fc\u30b8\u4e2d\u3067\u3059\u3002 "
            "\u7206\u8aad\u307f\u00a50\u5238\u3067\u8aad\u307f\u307e\u3059\u304b\uff1f "
            "\u4fdd\u6709\u7206\u8aad\u307f\u00a50\u5238\uff1a100\u679a "
            f"\u3053\u306e\u4f5c\u54c1\u3067\u3042\u3068{modal_binge_work_count}\u679a\u4f7f\u3048\u307e\u3059"
        ),
    }[kind]
    action_handler = (
        "event.preventDefault(); "
        f"fetch('/web/product/{PRODUCT_ID}/point/{EPISODE_ID}', {{method:'POST'}})"
        f".then(() => {{ if(window.ticketActionNavigates) location.href='/web/viewer/{PRODUCT_ID}/{EPISODE_ID}'; }})"
        ".catch(() => {});"
        if purchase_post_on_affirmative
        else f"if(window.ticketActionNavigates) location.href='/web/viewer/{PRODUCT_ID}/{EPISODE_ID}';"
    )
    modal_markup = (
        f'<p class="ticket-confirmation">{modal_text}{modal_extra}</p>'
        f'<button class="{button_class}" onclick="window.confirmationClicks++; '
        "sessionStorage.setItem('ticketClicks', window.confirmationClicks); "
        f'{action_handler}">'
        f'{button_label}</button>'
        '<button class="ticket-cancel">\u30ad\u30e3\u30f3\u30bb\u30eb</button>'
    )
    counts = {"access_posts": 0, "body_match": 0, "viewer_gets": 0}
    activated = False
    attempts: list[object] = []
    grants: list[object] = []
    adapter = PiccomaAdapter()
    await adapter.prepare_page(page)
    await adapter.configure_run(page, "quota")
    await adapter.configure_quota_resource(page, quota_resource)
    await adapter.configure_target_identity(f"{PRODUCT_ID}:{EPISODE_ID}", WORK_KEY)
    adapter.resolve_initial_navigation_url(SOURCE_URL)
    adapter.set_access_attempt_observer(attempts.append)
    adapter.set_confirmed_access_grant_observer(grants.append)

    async def skip_reader(_page, _identity, *, allow_personal_reader, response):
        assert allow_personal_reader is True
        assert response is not None and response.status == 200

    monkeypatch.setattr(adapter, "_prepare_reader_after_entry", skip_reader)

    await page.add_init_script(
        "window.ticketModalMarkup = " + json.dumps(modal_markup) + ";"
        + "window.ticketActionNavigates = " + json.dumps(action_navigates) + ";"
        + "window.ticketRedirectOnStatus = " + json.dumps(redirect_on_status) + ";"
        + "window.ticketRequestProductId = " + json.dumps(request_product_id) + ";"
        + "window.ticketCurrentEpisodeContext = " + json.dumps(current_episode_context) + ";"
        + "window.ticketExternalPostBeforeAccess = " + json.dumps(external_post_before_access) + ";"
        + "window.ticketExternalIframePostBeforeAccess = " + json.dumps(external_iframe_post_before_access) + ";"
        + "window.ticketDuplicateAccessRequest = " + json.dumps(duplicate_access_request) + ";"
        + "window.ticketIframeNavigationAttempt = " + json.dumps(iframe_navigation_attempt) + ";"
        + "window.ticketPopupAttempt = " + json.dumps(popup_attempt) + ";"
        + "window.confirmationClicks = Number(sessionStorage.getItem('ticketClicks') || 0);"
        + "window._init_ = {login: " + json.dumps(login) + "};"
    )

    async def route_handler(route: object) -> None:
        nonlocal activated
        request = route.request  # type: ignore[attr-defined]
        parsed = urlsplit(request.url)
        if parsed.hostname != "piccoma.com":
            if request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
                counts["external_mutations_reached"] = (
                    counts.get("external_mutations_reached", 0) + 1
                )
            await route.abort()  # type: ignore[attr-defined]
            return
        if parsed.path == "/web/user/access" and request.method == "POST":
            counts["access_posts"] += 1
            body = parse_qs(request.post_data or "")
            if (
                body.get("product_id") == [PRODUCT_ID]
                and body.get("episode_id") == [EPISODE_ID]
                and len(body.get("current_episode_id", ())) == 1
                and set(body) == {"product_id", "episode_id", "current_episode_id", "referrer_type"}
            ):
                counts["body_match"] += 1
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body=json.dumps({"status": status_code}),
                content_type="application/json",
            )
        elif parsed.path == f"/web/product/{PRODUCT_ID}/episodes":
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body=_ticket_listing_html(
                    kind,
                    granted=activated,
                ),
                content_type="text/html; charset=utf-8",
            )
        elif parsed.path == f"/web/product/{PRODUCT_ID}":
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body=_ticket_home_html(
                    kind,
                    activated=activated,
                    daily_ready=daily_ready,
                    zero_plus_count=zero_plus_count,
                    binge_count=binge_count,
                    post_zero_plus_delta=post_zero_plus_delta,
                    post_binge_delta=post_binge_delta,
                ),
                content_type="text/html; charset=utf-8",
            )
        elif parsed.path == f"/web/viewer/{PRODUCT_ID}/{EPISODE_ID}":
            counts["viewer_gets"] += 1
            activated = True
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body="<!doctype html><html><body>viewer fixture</body></html>",
                content_type="text/html; charset=utf-8",
            )
        elif parsed.path == f"/web/product/{PRODUCT_ID}/point/{EPISODE_ID}":
            if request.method == "POST":
                counts["purchase_posts"] = counts.get("purchase_posts", 0) + 1
                await route.fulfill(  # type: ignore[attr-defined]
                    status=200,
                    body="{}",
                    content_type="application/json",
                )
                return
            counts["purchase_gets"] = counts.get("purchase_gets", 0) + 1
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body="<!doctype html><html><body>purchase fixture</body></html>",
                content_type="text/html; charset=utf-8",
            )
        else:
            await route.abort()  # type: ignore[attr-defined]

    await page.route("**/*", route_handler)
    listing_url = f"https://piccoma.com/web/product/{PRODUCT_ID}/episodes"
    await page.goto(listing_url, wait_until="domcontentloaded")
    return adapter, counts, attempts, grants, listing_url


@pytest.mark.parametrize(
    ("kind", "status_code", "daily_ready", "resource"),
    [
        ("waitfree", 21000, True, "piccoma_ticket_auto"),
        ("zero_plus", 24000, False, "piccoma_ticket_auto"),
        ("binge_free", 25000, False, "piccoma_ticket_auto"),
        ("waitfree", 21000, True, "work_ticket"),
        ("zero_plus", 24000, False, "work_ticket"),
        ("binge_free", 25000, False, "binge_ticket"),
    ],
)
async def test_piccoma_ticket_entry_uses_one_confirmed_native_kind(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    status_code: int,
    daily_ready: bool,
    resource: str,
) -> None:
    adapter, counts, attempts, grants, _listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind=kind,
        status_code=status_code,
        daily_ready=daily_ready,
        quota_resource=resource,
    )
    await adapter.initialize(browser_page)

    assert counts == {"access_posts": 1, "body_match": 1, "viewer_gets": 1}
    assert await browser_page.evaluate("window.confirmationClicks") == 1
    assert [value.status for value in attempts] == ["attempting", "confirmed"]
    assert [value.resource_kind for value in attempts] == [kind, kind]
    assert len(grants) == 1 and grants[0].external_id == f"{PRODUCT_ID}:{EPISODE_ID}"
    assert adapter.get_access_consumption().consumed is True
    assert adapter.get_access_consumption().resource == resource


async def test_piccoma_exhausted_secondary_tickets_skip_without_opening_modal(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, counts, attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="zero_plus",
        status_code=24000,
        daily_ready=False,
        zero_plus_count=0,
    )
    with pytest.raises(AccessResourceUnavailableError, match="before_click"):
        await adapter.initialize(browser_page)

    assert counts["access_posts"] == 0
    assert await browser_page.evaluate("window.confirmationClicks") == 0
    assert browser_page.url == listing_url
    assert [(value.resource_kind, value.status) for value in attempts] == [
        ("zero_plus", "not_attempted")
    ]
    assert adapter.get_access_consumption().consumed is False


@pytest.mark.parametrize(
    ("kind", "daily_ready", "status_code", "resource", "expected_error", "expected_posts"),
    [
        ("binge_free", False, 25000, "work_ticket", AccessResourceUnavailableError, 0),
        ("zero_plus", False, 25000, "work_ticket", UnknownPageStateError, 1),
        ("binge_free", True, 25000, "work_ticket", UnknownPageStateError, 1),
        ("zero_plus", False, 24000, "binge_ticket", AccessResourceUnavailableError, 0),
    ],
    ids=[
        "work-resource-binge-no-action",
        "row-marker-mismatch",
        "daily-status-mismatch",
        "binge-resource-zero-plus-no-action",
    ],
)
async def test_piccoma_grant_resource_rejects_unselected_kind_after_coherence_checks(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    daily_ready: bool,
    status_code: int,
    resource: str,
    expected_error: type[Exception],
    expected_posts: int,
) -> None:
    adapter, counts, attempts, grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind=kind,
        status_code=status_code,
        daily_ready=daily_ready,
        quota_resource=resource,
    )
    with pytest.raises(expected_error):
        await adapter.initialize(browser_page)

    assert counts["access_posts"] == expected_posts
    assert counts["viewer_gets"] == 0
    assert await browser_page.evaluate("window.confirmationClicks") == 0
    assert browser_page.url == listing_url
    assert grants == []
    assert adapter.get_access_consumption().consumed is False
    if not expected_posts:
        assert [(value.resource_kind, value.status) for value in attempts] == [
            (kind, "not_attempted")
        ]
    else:
        assert attempts == []


async def test_piccoma_ticket_modal_with_paid_copy_never_consumes(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, counts, _attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="zero_plus",
        status_code=24000,
        daily_ready=False,
        modal_extra=" \u30b3\u30a4\u30f3\u3067\u8cfc\u5165\u3057\u307e\u3059\u304b\uff1f",
    )
    with pytest.raises(UnknownPageStateError, match="modal balance"):
        await adapter.initialize(browser_page)

    assert counts["access_posts"] == 1
    assert counts["viewer_gets"] == 0
    assert await browser_page.evaluate("window.confirmationClicks") == 0
    assert browser_page.url == listing_url


@pytest.mark.parametrize("status_code", [29999, 21260, 21270])
async def test_piccoma_unknown_ticket_status_never_consumes(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
) -> None:
    adapter, counts, _attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="zero_plus",
        status_code=status_code,
        daily_ready=False,
    )
    with pytest.raises(UnknownPageStateError, match="unknown status"):
        await adapter.initialize(browser_page)

    assert counts["access_posts"] == 1
    assert counts["viewer_gets"] == 0
    assert await browser_page.evaluate("window.confirmationClicks") == 0
    assert browser_page.url == listing_url


async def test_piccoma_known_unapproved_offer_status_skips_without_consumption(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, counts, attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="zero_plus",
        status_code=21220,
        daily_ready=False,
    )
    with pytest.raises(AccessResourceUnavailableError, match="before_click"):
        await adapter.initialize(browser_page)

    assert counts["access_posts"] == 1
    assert counts["body_match"] == 1
    assert counts["viewer_gets"] == 0
    assert await browser_page.evaluate("window.confirmationClicks") == 0
    assert {value.status for value in attempts} == {"not_attempted"}
    assert {value.resource_kind for value in attempts} == {"waitfree", "zero_plus"}
    assert browser_page.url == listing_url


async def test_piccoma_direct_purchase_redirect_is_blocked_before_document_request(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, counts, attempts, _grants, _listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="zero_plus",
        status_code=21300,
        daily_ready=False,
        redirect_on_status=True,
    )
    with pytest.raises(UnknownPageStateError, match="JSON is malformed"):
        await adapter.initialize(browser_page)

    guard = adapter._ticket_navigation_guard
    assert guard is not None and guard.blocked_navigation_count == 1
    assert counts.get("purchase_gets", 0) == 0
    assert counts["viewer_gets"] == 0
    assert browser_page.url != f"https://piccoma.com/web/product/{PRODUCT_ID}/point/{EPISODE_ID}"
    assert attempts and {value.status for value in attempts} == {"not_attempted"}
    assert {value.reason for value in attempts} == {
        "eligibility_navigation_blocked_before_affirmative"
    }


async def test_piccoma_unbound_access_request_never_reaches_ticket_modal(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(piccoma_adapter_module, "TICKET_ELIGIBILITY_TIMEOUT_MS", 100)
    adapter, counts, _attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="waitfree",
        status_code=21000,
        daily_ready=True,
        request_product_id="901",
    )
    with pytest.raises(UnknownPageStateError, match="eligibility exchange"):
        await adapter.initialize(browser_page)

    guard = adapter._ticket_navigation_guard
    assert counts["access_posts"] == 0
    assert counts["body_match"] == 0
    assert counts["viewer_gets"] == 0
    assert guard is not None and guard.blocked_access_request_count == 1
    assert await browser_page.evaluate("window.confirmationClicks") == 0
    assert browser_page.url == listing_url


async def test_piccoma_unrelated_binary_post_is_blocked_without_body_decoding(
    browser_page: Page,
) -> None:
    fixture_mutations = 0

    async def local_fixture(route: object) -> None:
        nonlocal fixture_mutations
        request = route.request  # type: ignore[attr-defined]
        parsed = urlsplit(request.url)
        if request.method.upper() == "POST":
            fixture_mutations += 1
            await route.fulfill(status=200, body="{}")  # type: ignore[attr-defined]
        elif parsed.path == f"/web/product/{PRODUCT_ID}/episodes":
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body="<!doctype html><html><body>local listing fixture</body></html>",
                content_type="text/html; charset=utf-8",
            )
        else:
            await route.abort()  # type: ignore[attr-defined]

    await browser_page.route("**/*", local_fixture)
    await browser_page.goto(
        f"https://piccoma.com/web/product/{PRODUCT_ID}/episodes",
        wait_until="domcontentloaded",
    )
    guard = _PiccomaTicketNavigationGuard(
        browser_page,
        PiccomaEpisodeIdentity(product_id=PRODUCT_ID, episode_id=EPISODE_ID),
    )
    await guard.install()
    guard.begin_eligibility()
    try:
        fetch_result = await browser_page.evaluate(
            """async () => {
              const body = new Blob([
                new Uint8Array([0x1f, 0x8b, 0x08, 0x00, 0xff, 0x00])
              ], {type: 'application/octet-stream'});
              try {
                await fetch('/web/product/900/point/101', {method: 'POST', body});
                return 'unexpected-response';
              } catch (_) {
                return 'blocked';
              }
            }"""
        )
        assert fetch_result == "blocked"
        assert fixture_mutations == 0
        assert guard.blocked_mutating_request_count == 1
        assert guard.eligibility_invalid is True

        class BinaryRequest:
            method = "POST"
            url = f"https://piccoma.com/web/product/{PRODUCT_ID}/point/{EPISODE_ID}"

            @property
            def post_data(self) -> str:
                raise UnicodeDecodeError(
                    "utf-8", b"\x1f\x8b", 1, 2, "invalid continuation byte"
                )

        class BinaryResponse:
            request = BinaryRequest()

        assert not PiccomaAdapter._is_target_access_response(
            BinaryResponse(),
            PiccomaEpisodeIdentity(product_id=PRODUCT_ID, episode_id=EPISODE_ID),
        )
    finally:
        await guard.remove_after_verified_entry()


async def test_piccoma_duplicate_eligibility_post_is_blocked_before_second_request(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, counts, _attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="waitfree",
        status_code=21000,
        daily_ready=True,
        duplicate_access_request=True,
    )
    with pytest.raises(UnknownPageStateError, match="unexpected request or navigation"):
        await adapter.initialize(browser_page)

    guard = adapter._ticket_navigation_guard
    assert counts["access_posts"] == 1
    assert guard is not None and guard.blocked_access_request_count == 1
    assert await browser_page.evaluate("window.confirmationClicks") == 0
    assert browser_page.url == listing_url


@pytest.mark.parametrize("attempt", ["iframe", "popup"])
async def test_piccoma_rejects_unapproved_frame_or_popup_before_ticket_click(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
    attempt: str,
) -> None:
    adapter, counts, _attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="waitfree",
        status_code=21000,
        daily_ready=True,
        iframe_navigation_attempt=attempt == "iframe",
        popup_attempt=attempt == "popup",
    )
    with pytest.raises(UnknownPageStateError):
        await adapter.initialize(browser_page)

    guard = adapter._ticket_navigation_guard
    assert guard is not None
    if attempt == "iframe":
        assert guard.blocked_subframe_count == 1
    else:
        assert await guard.popup_was_attempted() is True
    assert counts.get("purchase_gets", 0) == 0
    assert counts["viewer_gets"] == 0
    assert await browser_page.evaluate("window.confirmationClicks") == 0
    assert browser_page.url == listing_url


async def test_piccoma_zero_plus_requires_exactly_one_ticket_debit(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, counts, attempts, grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="zero_plus",
        status_code=24000,
        daily_ready=False,
        post_zero_plus_delta=2,
    )
    with pytest.raises(UnknownPageStateError, match="balance change"):
        await adapter.initialize(browser_page)

    assert counts["viewer_gets"] == 1
    assert len(grants) == 1
    assert [value.status for value in attempts] == ["attempting", "unknown"]
    assert adapter.get_access_consumption().consumed is False
    assert browser_page.url == f"https://piccoma.com/web/viewer/{PRODUCT_ID}/{EPISODE_ID}"
    assert listing_url.endswith("/episodes")


async def test_piccoma_daily_ticket_rejects_a_concurrent_zero_plus_debit(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, counts, _attempts, grants, _listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="waitfree",
        status_code=21000,
        daily_ready=True,
        post_zero_plus_delta=1,
    )
    with pytest.raises(UnknownPageStateError, match="balance change"):
        await adapter.initialize(browser_page)

    assert counts["viewer_gets"] == 1
    assert len(grants) == 1
    assert adapter.get_access_consumption().consumed is False


async def test_piccoma_modal_ticket_balance_must_match_fresh_product_state(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, counts, _attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="zero_plus",
        status_code=24000,
        daily_ready=False,
        modal_zero_plus_count=5,
    )
    with pytest.raises(UnknownPageStateError, match="modal balance"):
        await adapter.initialize(browser_page)

    assert counts["viewer_gets"] == 0
    assert await browser_page.evaluate("window.confirmationClicks") == 0
    assert browser_page.url == listing_url


async def test_piccoma_ticket_kind_is_rechecked_before_click_after_dom_replacement(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, counts, _attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="waitfree",
        status_code=21000,
        daily_ready=True,
    )
    original = adapter._click_verified_ticket_button

    async def replace_button_before_click(page, modal, kind, evidence, guard, *, record_attempt):
        await modal.locator("button.btn-waitfree").evaluate(
            "button => { button.className = 'btn-gift-ticket'; button.textContent = 'ギフト券で読む'; }"
        )
        await original(
            page, modal, kind, evidence, guard, record_attempt=record_attempt
        )

    monkeypatch.setattr(adapter, "_click_verified_ticket_button", replace_button_before_click)
    with pytest.raises(UnknownPageStateError, match="confirmation changed"):
        await adapter.initialize(browser_page)

    assert counts["viewer_gets"] == 0
    assert await browser_page.evaluate("window.confirmationClicks") == 0
    assert browser_page.url == listing_url


async def test_piccoma_uncertain_viewer_navigation_is_recorded_once_and_not_retried(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(piccoma_adapter_module, "TICKET_ACTION_TIMEOUT_MS", 100)
    adapter, counts, attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="waitfree",
        status_code=21000,
        daily_ready=True,
        action_navigates=False,
    )
    with pytest.raises(UnknownPageStateError, match="outcome is unknown|viewer navigation is unknown"):
        await adapter.initialize(browser_page)

    assert counts["access_posts"] == 1
    assert counts["viewer_gets"] == 0
    assert await browser_page.evaluate("window.confirmationClicks") == 1
    assert [value.status for value in attempts] == ["attempting", "unknown"]
    assert browser_page.url == listing_url


async def test_piccoma_attempt_sink_failure_prevents_affirmative_click(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, counts, _attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="waitfree",
        status_code=21000,
        daily_ready=True,
    )
    def fail_before_action(_observation):
        raise RuntimeError("durable sink unavailable")
    adapter.set_access_attempt_observer(fail_before_action)
    with pytest.raises(RuntimeError, match="durable sink unavailable"):
        await adapter.initialize(browser_page)

    assert counts["viewer_gets"] == 0
    assert await browser_page.evaluate("window.confirmationClicks") == 0
    assert browser_page.url == listing_url


@pytest.mark.parametrize(
    ("family", "grant_only"),
    [
        ("daily_per_work", True),
        ("shared_zero_plus_refill", True),
        ("grant_all_work_then_binge", True),
        ("binge_reset_and_account_empty", False),
    ],
)
async def test_piccoma_batch_rechecks_ticket_state_for_sequential_candidates(
    browser_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    family: str,
    grant_only: bool,
) -> None:
    """Exercise normal/grant-only stock through Planner, CLI loop and native entry."""
    monkeypatch.setattr(piccoma_adapter_module, "TICKET_ACTION_TIMEOUT_MS", 1_500)

    def target(
        product: str,
        episode: str,
        work: str,
        position: int,
        kind: str,
        status: int,
        *,
        daily_ready: bool,
        binge_work: int = 30,
        binge_account_before: int | None = None,
    ) -> dict[str, object]:
        return {
            "product": product,
            "episode": episode,
            "work": work,
            "position": position,
            "kind": kind,
            "status": status,
            "daily_ready": daily_ready,
            "binge_work": binge_work,
            "binge_account_before": binge_account_before,
        }

    if family == "daily_per_work":
        steps = [
            target("910", "101", "work-a", 1, "waitfree", 21000, daily_ready=True),
            target("910", "102", "work-a", 2, "zero_plus", 24000, daily_ready=True),
            target("911", "201", "work-b", 1, "waitfree", 21000, daily_ready=True),
        ]
        initial_zero_plus = 1
        initial_binge_account = 100
        replay: list[dict[str, object]] = []
        expected_clicks = [1, 1, 1]
    elif family == "shared_zero_plus_refill":
        steps = [
            target("920", "301", "work-a", 1, "zero_plus", 24000, daily_ready=False),
            target("921", "401", "work-b", 1, "zero_plus", 24000, daily_ready=False),
        ]
        initial_zero_plus = 1
        initial_binge_account = 100
        replay = [dict(steps[1])]
        expected_clicks = [1, 0, 1]
    elif family == "grant_all_work_then_binge":
        steps = [
            target("940", "301", "work-a", 1, "waitfree", 21000, daily_ready=True),
            target("940", "302", "work-a", 2, "zero_plus", 24000, daily_ready=False),
            target("940", "303", "work-a", 3, "binge_free", 25000,
                   daily_ready=False, binge_work=30),
        ]
        initial_zero_plus = 1
        initial_binge_account = 100
        replay = [dict(steps[2])]
        expected_clicks = [1, 1, 0, 1]
    else:
        steps = [
            target("930", "501", "work-a", 1, "binge_free", 25000,
                   daily_ready=False, binge_work=1),
            target("930", "502", "work-a", 2, "binge_free", 25000,
                   daily_ready=False, binge_work=1),
            target("931", "601", "work-b", 1, "binge_free", 25000,
                   daily_ready=False, binge_work=30, binge_account_before=0),
        ]
        initial_zero_plus = 6
        initial_binge_account = 100
        replay = [dict(steps[1])]
        expected_clicks = [1, 0, 0, 1]

    all_calls = [*steps, *replay]
    products = tuple(dict.fromkeys(str(value["product"]) for value in steps))
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    works: dict[str, object] = {}
    sources: dict[str, object] = {}
    for spec in steps:
        product = str(spec["product"])
        work_key = str(spec["work"])
        if work_key not in works:
            work = catalog.create_work(
                WorkInput(work_key=f"sequence-{family}-{work_key}", title=f"Fixture {work_key}")
            )
            works[work_key] = work
            watchlist.add(
                key=product,
                work_key=work.work_key,
                site="piccoma",
                url=f"https://piccoma.com/web/product/{product}",
                label=f"Fixture {work_key}",
            )
        work = works[work_key]
        product_id = str(spec["product"])
        episode_id = str(spec["episode"])
        item = catalog.create_item(
            ItemInput(
                item_title=f"Episode {episode_id}",
                order_key=f"{int(spec['position']):02d}",
                order_label=f"Episode {episode_id}",
            ),
            work_id=work.id,
        )
        source = catalog.create_source(
            SourceInput(
                site="piccoma",
                external_id=f"{product_id}:{episode_id}",
                discovery_key=product_id,
                access_mode="quota",
                available=True,
                display_position=int(spec["position"]),
            ),
            item_id=item.id,
        )
        catalog.create_source_target(
            SourceTargetInput(
                backend="web",
                locator=f"https://piccoma.com/web/viewer/{product_id}/{episode_id}",
            ),
            source_id=source.id,
        )
        sources[f"{product_id}:{episode_id}"] = source
    for work in works.values():
        preview = ScopeReconciler(watchlist, catalog).preview(work.work_key)
        assert preview.ready, preview.blockers
        ScopeReconciler(watchlist, catalog).apply(preview)

    policies = SitePolicyRegistry()
    policies.register("piccoma", PiccomaSitePolicy)
    adapters = AdapterRegistry()
    adapters.register("piccoma", PiccomaAdapter)
    planner = BatchPlanner(catalog, policies, watchlist=watchlist)
    selected_plan = planner.plan(
        site="piccoma",
        selected_keys=products,
        now=BATCH_NOW,
        **(
            {
                "quota_resource": PiccomaSitePolicy.WORK_TICKET_RESOURCE,
                "output_mode": "grant_only",
            }
            if grant_only else {}
        ),
    )
    expected_ids = [f"{spec['product']}:{spec['episode']}" for spec in steps]
    assert [candidate.external_id for candidate in selected_plan.candidates] == expected_ids
    assert all(candidate.quota_limit is None for candidate in selected_plan.candidates)
    expected_resource = (
        PiccomaSitePolicy.WORK_TICKET_RESOURCE if grant_only
        else PiccomaSitePolicy.TICKET_RESOURCE
    )
    assert {candidate.quota_resource for candidate in selected_plan.candidates} == {
        expected_resource
    }

    state: dict[str, object] = {
        "daily_ready": {},
        "zero_plus": initial_zero_plus,
        "binge_account": initial_binge_account,
        "binge_work": {},
        "grants": set(),
        "pending_viewer": set(),
    }
    daily_by_product = state["daily_ready"]
    binge_by_product = state["binge_work"]
    assert isinstance(daily_by_product, dict) and isinstance(binge_by_product, dict)
    for spec in steps:
        daily_by_product.setdefault(str(spec["product"]), bool(spec["daily_ready"]))
        binge_by_product.setdefault(str(spec["product"]), int(spec["binge_work"]))

    modal_clicks: list[tuple[str, int]] = []
    affirmative_gets: dict[int, int] = {}
    button_clicks: dict[int, int] = {}
    attempts_by_index: dict[int, list[object]] = {}
    source_snapshots: dict[int, tuple[object, object]] = {}
    listing_reads: dict[int, int] = {}
    home_reads: dict[int, list[tuple[bool, int, int, int]]] = {}
    access_requests: list[tuple[str, str, bool, int]] = []
    viewer_ids: list[str] = []
    page_step: dict[int, int] = {}
    current_step = {"index": 0}

    button_class = {
        "waitfree": "btn-waitfree",
        "zero_plus": "btn-free-plus-ticket",
        "binge_free": "btn-bingefree-ticket",
    }
    button_label = {
        "waitfree": "\uff62\u5f85\u3066\u3070\xa50\uff63\u3067\u8aad\u3080",
        "zero_plus": "¥0+券で読む",
        "binge_free": "爆読み¥0券で読む",
    }

    async def sequence_route(route: object) -> None:
        request = route.request  # type: ignore[attr-defined]
        parsed = urlsplit(request.url)
        index = current_step["index"]
        spec = all_calls[index]
        product_id = str(spec["product"])
        episode_id = str(spec["episode"])
        identity = f"{product_id}:{episode_id}"
        path_parts = parsed.path.strip("/").split("/")
        method = request.method.upper()
        if parsed.hostname not in {"piccoma.com", "www.piccoma.com"}:
            await route.abort()  # type: ignore[attr-defined]
        elif parsed.path == "/web/user/access" and method == "POST":
            fields = parse_qs(request.post_data or "", keep_blank_values=True)
            exact_target = (
                set(fields)
                == {"current_episode_id", "episode_id", "product_id", "referrer_type"}
                and fields.get("product_id") == [product_id]
                and fields.get("episode_id") == [episode_id]
                and len(fields.get("current_episode_id", ())) == 1
                and len(fields.get("referrer_type", ())) == 1
            )
            access_requests.append((identity, str(spec["kind"]), exact_target, index))
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body=json.dumps({"status": int(spec["status"])}),
                content_type="application/json",
            )
            if exact_target:
                pending = state["pending_viewer"]
                assert isinstance(pending, set)
                pending.add((identity, index))
        elif len(path_parts) == 4 and path_parts[:2] == ["web", "product"] and path_parts[3] == "episodes":
            assert parsed.path == f"/web/product/{spec['product']}/episodes"
            listing_reads[index] = listing_reads.get(index, 0) + 1
            grants = state["grants"]
            assert isinstance(grants, set)
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body=_ticket_listing_html(
                    str(spec["kind"]),
                    granted=identity in grants,
                    product_id=product_id,
                    episode_id=episode_id,
                ),
                content_type="text/html; charset=utf-8",
            )
        elif len(path_parts) == 3 and path_parts[:2] == ["web", "product"]:
            assert parsed.path == f"/web/product/{spec['product']}"
            daily = bool(daily_by_product[product_id])
            zero_plus = int(state["zero_plus"])
            binge_work = int(binge_by_product[product_id])
            account = int(state["binge_account"])
            home_reads.setdefault(index, []).append((daily, zero_plus, binge_work, account))
            await route.fulfill(  # type: ignore[attr-defined]
                status=200,
                body=_ticket_home_html(
                    str(spec["kind"]),
                    activated=False,
                    daily_ready=daily,
                    zero_plus_count=zero_plus,
                    binge_count=binge_work,
                ),
                content_type="text/html; charset=utf-8",
            )
        elif len(path_parts) == 4 and path_parts[:2] == ["web", "viewer"]:
            viewer_identity = f"{path_parts[2]}:{path_parts[3]}"
            assert viewer_identity == identity
            pending = state["pending_viewer"]
            assert isinstance(pending, set)
            assert (viewer_identity, index) in pending
            pending.remove((viewer_identity, index))
            affirmative_gets[index] = affirmative_gets.get(index, 0) + 1
            state_grants = state["grants"]
            assert isinstance(state_grants, set)
            state_grants.add(identity)
            viewer_ids.append(identity)
            kind = str(spec["kind"])
            if kind == "waitfree":
                daily_by_product[product_id] = False
            elif kind == "zero_plus":
                state["zero_plus"] = int(state["zero_plus"]) - 1
            else:
                binge_by_product[product_id] = int(binge_by_product[product_id]) - 1
                state["binge_account"] = int(state["binge_account"]) - 1
            await route.fulfill(  # type: ignore[attr-defined]
                status=200, body="<!doctype html><html><body>fixture viewer</body></html>",
                content_type="text/html; charset=utf-8",
            )
        else:
            await route.fulfill(status=404, body="missing")  # type: ignore[attr-defined]

    class SequenceSession:
        def __init__(self) -> None:
            self.next_index = 0

        async def new_page(self) -> Page:
            index = self.next_index
            self.next_index += 1
            current_step["index"] = index
            spec = all_calls[index]
            if spec["binge_account_before"] is not None:
                state["binge_account"] = int(spec["binge_account_before"])
            page = await browser_page.context.new_page()
            page_step[id(page)] = index
            await page.route("**/*", sequence_route)
            async def record_button_click(_source: object, attempt_index: int = index) -> None:
                button_clicks[attempt_index] = button_clicks.get(attempt_index, 0) + 1

            await page.expose_binding("record_ticket_button_click", record_button_click)
            kind = str(spec["kind"])
            if kind == "waitfree":
                modal_text = "「待てば¥0」で読みますか？"
            elif kind == "zero_plus":
                modal_text = (
                    "「待てば¥0」チャージ中です。 ¥0+券で読みますか︖ "
                    f"保有¥０+券： {int(state['zero_plus'])}枚"
                )
            else:
                modal_text = (
                    "「待てば¥0」チャージ中です。 爆読み¥0券で読みますか？ "
                    f"保有爆読み¥0券：{int(state['binge_account'])}枚 "
                    f"この作品であと{int(binge_by_product[str(spec['product'])])}枚使えます"
                )
            product_id = str(spec["product"])
            episode_id = str(spec["episode"])
            markup = (
                f'<p class="ticket-confirmation">{modal_text}</p>'
                f'<button class="{button_class[kind]}">{button_label[kind]}</button>'
                '<button class="ticket-cancel">\u30ad\u30e3\u30f3\u30bb\u30eb</button>'
            )
            await page.add_init_script(
                "window.ticketModalMarkup = " + json.dumps(markup, ensure_ascii=False) + ";"
                + "window.ticketCurrentEpisodeContext = " + json.dumps(episode_id) + ";"
                + "window.ticketRequestProductId = " + json.dumps(product_id) + ";"
                + "window.confirmationClicks = window.confirmationClicks || 0;"
            )
            await page.add_init_script(
                "document.addEventListener('click', async event => {"
                f"if (event.target instanceof Element && "
                f"event.target.closest('button.{button_class[kind]}')) {{"
                "window.confirmationClicks++; await window.record_ticket_button_click(); "
                f"window.location.href = '/web/viewer/{product_id}/{episode_id}';"
                "}});"
            )
            return page

        async def close_page(self, page: Page) -> None:
            index = page_step[id(page)]
            click_count = button_clicks.get(index, 0)
            identity = f"{all_calls[index]['product']}:{all_calls[index]['episode']}"
            modal_clicks.append((identity, click_count))
            persisted = catalog.get_source(sources[identity].id)
            source_snapshots[index] = (
                persisted.access_granted_until,
                persisted.quota_started_at,
            )
            await page.close()

    session = SequenceSession()
    no_reader_capture: list[str] = []

    async def skip_reader(
        _adapter: PiccomaAdapter,
        _page: Page,
        identity: PiccomaEpisodeIdentity,
        *,
        allow_personal_reader: bool,
        response: object,
    ) -> None:
        assert allow_personal_reader is True
        assert response is not None
        no_reader_capture.append(identity.external_id)

    monkeypatch.setattr(PiccomaAdapter, "_prepare_reader_after_entry", skip_reader)

    class SequenceRunner:
        def __init__(self, config: object) -> None:
            self.config = config

        async def run(self, _page: Page, _adapter: PiccomaAdapter) -> RunResult:
            config = self.config
            await _adapter.prepare_page(_page)
            await _adapter.configure_run(_page, config.access_strategy)
            await _adapter.configure_quota_resource(_page, config.quota_resource)
            await _page.goto(
                _adapter.resolve_initial_navigation_url(config.source_url),
                wait_until="commit",
            )
            await _adapter.initialize(_page)
            return RunResult(
                pages=(),
                stop_state=PageState.END,
                stop_reason="entry_confirmed" if grant_only else "end",
                entry_confirmed=grant_only,
            )

    package_count = 0

    def package_stub(
        output_dir: Path,
        metadata: dict[str, str],
        *,
        library_dir: str | Path,
        explicit_metadata: dict[str, str],
        artifact_prefix: str | None = None,
        artifact_disambiguator: str | None = None,
    ) -> PackageResult:
        nonlocal package_count
        del artifact_prefix, artifact_disambiguator
        package_count += 1
        archive_path = Path(library_dir) / f"sequence-{package_count}.zip"
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(archive_path, "w") as archive:
            archive.writestr("sequence.txt", "synthetic sequence boundary only")
        return PackageResult(
            archive_path=archive_path,
            title=metadata.get("title") or "Fixture",
            genre=metadata.get("genre") or "Fixture",
            volume=explicit_metadata.get("order"),
            author=metadata.get("author"),
            status_path=output_dir / "status.json",
        )

    attempts: list[object] = []

    def record_attempt(observation: object) -> None:
        attempts.append(observation)
        attempts_by_index.setdefault(current_step["index"], []).append(observation)

    executor = BatchExecutor(
        catalog,
        policies,
        adapters,
        watchlist=watchlist,
        library_dir=tmp_path / "library",
        runtime_settings=SiteRuntimeSettings(page_turn_delay_ms=0),
        runner_factory=SequenceRunner,  # type: ignore[arg-type]
        package_function=package_stub,
        access_attempt_sink=record_attempt,
    )
    args = cli._parser().parse_args(["batch", "run", "--site", "piccoma"])
    args.output_root = tmp_path / "batch-output"
    args.library_dir = tmp_path / "library"
    args.max_pages = 1
    args.max_same_content = 1
    args.keep_open = False

    attempted, should_continue = await cli._execute_batch_candidates(
        args,
        session,  # type: ignore[arg-type]
        executor,
        selected_plan.candidates,
        phase="Piccoma sequence fixture",
        inter_candidate_delay_ms=0,
        grant_only=grant_only,
    )
    assert attempted == len(steps)
    assert should_continue is True

    if family == "shared_zero_plus_refill":
        blocked_id = "921:401"
        state["zero_plus"] = 1  # a fresh external refill before a later normal Batch
        selected_key = ("921",)
    elif family == "binge_reset_and_account_empty":
        blocked_id = "930:502"
        binge_by_product["930"] = 30  # the site UI now reports a fresh weekly reset
        state["binge_account"] = 100
        selected_key = ("930",)
    elif family == "grant_all_work_then_binge":
        blocked_id = "940:303"
        selected_key = ("940",)
    else:
        blocked_id = ""
        selected_key = ()

    retry_candidates = []
    if blocked_id:
        blocked_source = sources[blocked_id]
        prior_runs = catalog.list_crawl_runs(source_id=blocked_source.id)
        assert len(prior_runs) == 1
        no_action_run = prior_runs[0]
        assert no_action_run.status == "failed", (home_reads, access_requests, attempts, modal_clicks)
        assert no_action_run.error_type == "PiccomaTicketNoActionError"
        assert no_action_run.error_message == "piccoma_ticket_unavailable_before_click"
        assert no_action_run.stop_reason == "piccoma_ticket_unavailable_before_click"
        assert no_action_run.finished_at is not None

        retry_resource = (
            PiccomaSitePolicy.BINGE_TICKET_RESOURCE
            if family == "grant_all_work_then_binge"
            else PiccomaSitePolicy.WORK_TICKET_RESOURCE
        )
        retry_plan = planner.plan(
            site="piccoma",
            selected_keys=selected_key,
            now=BATCH_NOW,
            **(
                {
                    "quota_resource": retry_resource,
                    "output_mode": "grant_only",
                }
                if grant_only else {}
            ),
        )
        retry_candidates = [
            candidate for candidate in retry_plan.candidates
            if candidate.external_id == blocked_id
        ]
        assert len(retry_candidates) == 1
        assert retry_candidates[0].access_strategy == "quota"
        assert retry_candidates[0].consumes_quota is True
        retried, retry_continue = await cli._execute_batch_candidates(
            args,
            session,  # type: ignore[arg-type]
            executor,
            retry_candidates,
            phase="Piccoma fresh-stock retry fixture",
            inter_candidate_delay_ms=0,
            grant_only=grant_only,
        )
        assert retried == 1 and retry_continue is True

    assert modal_clicks == [
        (f"{spec['product']}:{spec['episode']}", expected_clicks[index])
        for index, spec in enumerate(all_calls)
    ]
    assert [affirmative_gets.get(index, 0) for index in range(len(all_calls))] == expected_clicks
    assert no_reader_capture == [
        identity for identity, clicks in modal_clicks if clicks == 1
    ]
    assert len(viewer_ids) == sum(expected_clicks)
    if grant_only:
        assert package_count == 0
        assert not list((tmp_path / "library").glob("*.zip"))
        assert all(catalog.get_item(source.item_id).status == "pending" for source in sources.values())
    else:
        assert package_count == sum(expected_clicks)
        for identity, source in sources.items():
            expected_status = "completed" if identity in state["grants"] else "pending"
            assert catalog.get_item(source.item_id).status == expected_status

    for index, spec in enumerate(all_calls):
        identity = f"{spec['product']}:{spec['episode']}"
        assert listing_reads.get(index, 0) >= 2
        assert len(home_reads.get(index, ())) >= 1
        events = attempts_by_index.get(index, [])
        if modal_clicks[index][1] == 1:
            assert [value.status for value in events] == ["attempting", "confirmed"]
            assert {value.resource_kind for value in events} == {str(spec["kind"])}
            source = sources[identity]
            grant_until, quota_started_at = source_snapshots[index]
            assert grant_until is not None
            assert quota_started_at is not None
        else:
            assert [value.status for value in events] == ["not_attempted"]
            source = sources[identity]
            grant_until, quota_started_at = source_snapshots[index]
            assert grant_until is None
            assert quota_started_at is None

    assert len(access_requests) == sum(
        1 for _, clicks in modal_clicks if clicks == 1
    ) + (1 if family == "binge_reset_and_account_empty" else 0)
    assert all(exact_target for _identity, _kind, exact_target, _index in access_requests)
    if family == "daily_per_work":
        assert [identity for identity, _kind, _exact, _index in access_requests] == [
            "910:101", "910:102", "911:201"
        ]
        assert home_reads[0][0][0] is True and home_reads[0][-1][0] is False
        assert home_reads[1][0][0] is False
        assert home_reads[2][0][0] is True and home_reads[2][-1][0] is False
    elif family == "shared_zero_plus_refill":
        assert [identity for identity, _kind, _exact, _index in access_requests] == [
            "920:301", "921:401"
        ]
        assert home_reads[0][0][1] == 1 and home_reads[0][-1][1] == 0
        assert home_reads[1][0][1] == 0
        assert home_reads[2][0][1] == 1 and home_reads[2][-1][1] == 0
    elif family == "grant_all_work_then_binge":
        assert [identity for identity, _kind, _exact, _index in access_requests] == [
            "940:301", "940:302", "940:303"
        ]
        assert [kind for _identity, kind, _exact, _index in access_requests] == [
            "waitfree", "zero_plus", "binge_free"
        ]
        assert home_reads[0][0][0] is True and home_reads[0][-1][0] is False
        assert home_reads[1][0][1] == 1 and home_reads[1][-1][1] == 0
        assert home_reads[2][0][2] == 30
        assert home_reads[3][0][2] == 30 and home_reads[3][-1][2] == 29
    else:
        assert [identity for identity, _kind, _exact, _index in access_requests] == [
            "930:501", "931:601", "930:502"
        ]
        assert home_reads[0][0][2] == 1 and home_reads[0][-1][2] == 0
        assert home_reads[1][0][2] == 0
        assert home_reads[2][0][2] == 30 and home_reads[2][-1][2] == 30
        assert home_reads[3][0][2] == 30 and home_reads[3][-1][2] == 29
        assert home_reads[2][0][3] == 0


async def test_piccoma_affirmative_purchase_post_is_blocked_before_network(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(piccoma_adapter_module, "TICKET_ACTION_TIMEOUT_MS", 100)
    adapter, counts, attempts, _grants, listing_url = await _prepare_ticket_fixture(
        browser_page,
        monkeypatch,
        kind="waitfree",
        status_code=21000,
        daily_ready=True,
        purchase_post_on_affirmative=True,
    )
    with pytest.raises(UnknownPageStateError, match="may have been dispatched"):
        await adapter.initialize(browser_page)

    guard = adapter._ticket_navigation_guard
    assert guard is not None and guard.blocked_mutating_request_count == 1
    assert counts.get("purchase_posts", 0) == 0
    assert counts["viewer_gets"] == 0
    assert await browser_page.evaluate("window.confirmationClicks") == 1
    assert [value.status for value in attempts] == ["attempting", "unknown"]
    assert browser_page.url == listing_url


async def test_piccoma_closed_owner_cleanup_still_removes_context_route(
    browser_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    guard = _PiccomaTicketNavigationGuard(
        browser_page,
        PiccomaEpisodeIdentity(product_id=PRODUCT_ID, episode_id=EPISODE_ID),
    )
    await guard.install()
    browser_page.remove_listener("close", guard._on_owner_close)
    await browser_page.close()

    async def closed_page_unroute_fails(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("closed page")

    monkeypatch.setattr(browser_page, "unroute", closed_page_unroute_fails)
    await guard._remove_routes()

    assert guard._page_route_installed is False
    assert guard._context_route_installed is False


@pytest.mark.parametrize(
    "status", ["malformed_grant", "owned_hidden", "owned_duplicate", "owned_logged_out"],
)
async def test_piccoma_ambiguous_access_never_enters_viewer(browser_page: Page, status: str) -> None:
    adapter = PiccomaAdapter()
    counts = await _route_fixture(browser_page, status=status)
    listing_url = await _configure(adapter, browser_page, mode="direct")
    await browser_page.goto(listing_url, wait_until="commit")
    with pytest.raises(UnknownPageStateError, match="ambiguous"):
        await adapter.initialize(browser_page)
    assert counts["viewer"] == 0


@pytest.mark.parametrize(
    ("status", "redirect"),
    [
        ("free", "https://piccoma.com/web/viewer/s/900/101"),
        ("granted", "https://piccoma.com/web/viewer/s/900/999"),
        ("granted", "https://piccoma.com/web/viewer/s/901/101"),
        ("granted", "https://piccoma.com/web/viewer/s/900/101?extra=1"),
        ("owned", "https://piccoma.com/web/viewer/s/901/101"),
    ],
)
async def test_piccoma_personal_reader_redirect_requires_fresh_access_and_exact_identity(
    browser_page: Page, status: str, redirect: str
) -> None:
    adapter = PiccomaAdapter()
    await _route_fixture(browser_page, status=status, viewer_redirect=redirect)
    listing_url = await _configure(adapter, browser_page, mode="direct")
    await browser_page.goto(listing_url, wait_until="commit")
    with pytest.raises(UnknownPageStateError, match="redirected outside"):
        await adapter.initialize(browser_page)


@pytest.mark.parametrize(
    "viewer_options",
    [
        {"unknown_dialog": True},
        {"omit_page": 2},
        {"duplicate_page": 2},
    ],
)
async def test_piccoma_unknown_dialog_or_incomplete_page_sequence_fails_closed(
    browser_page: Page, viewer_options: dict[str, object]
) -> None:
    adapter = PiccomaAdapter()
    adapter.page_change_timeout_ms = 100
    await _route_fixture(browser_page, viewer_options=viewer_options)
    listing_url = await _configure(adapter, browser_page)
    await browser_page.goto(listing_url, wait_until="commit")

    with pytest.raises(UnknownPageStateError):
        await adapter.initialize(browser_page)
    assert await browser_page.evaluate("window.forbiddenClicks") == 0
    assert await browser_page.evaluate("window.resumeClicks") == 0


async def test_piccoma_incomplete_active_canvas_readiness_times_out_safely(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    adapter.page_change_timeout_ms = 100
    await _route_fixture(browser_page, viewer_options={"incomplete_page": 1})
    listing_url = await _configure(adapter, browser_page)
    await browser_page.goto(listing_url, wait_until="commit")

    with pytest.raises(PageChangeTimeoutError):
        await adapter.initialize(browser_page)


@pytest.mark.parametrize(
    ("selector", "property_name", "value"),
    [
        ("#p1 canvas", "opacity", "0"),
        ("#p1", "opacity", "0"),
        ("#p1 canvas", "visibility", "hidden"),
        ("#p1 canvas", "display", "none"),
        ("#js_frame", "visibility", "hidden"),
        ("#js_frame", "display", "none"),
    ],
)
async def test_piccoma_hidden_canvas_or_ancestor_is_unknown_and_never_captured(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
    selector: str,
    property_name: str,
    value: str,
) -> None:
    adapter = PiccomaAdapter()
    await _start(adapter, browser_page)
    await browser_page.locator(selector).evaluate(
        "(node, setting) => node.style.setProperty(setting.property, setting.value)",
        {"property": property_name, "value": value},
    )

    assert await adapter.detect_state(browser_page) is PageState.UNKNOWN
    capture_calls = 0

    async def unexpected_capture(_locator: object):
        nonlocal capture_calls
        capture_calls += 1
        raise AssertionError("hidden canvas must be rejected before capture")

    monkeypatch.setattr(piccoma_adapter_module, "capture_locator", unexpected_capture)
    with pytest.raises(UnknownPageStateError, match="ready"):
        await adapter.capture_page(browser_page)
    assert capture_calls == 0


@pytest.mark.parametrize("selector", ["#p1 canvas", "#js_frame"])
async def test_piccoma_visibility_change_during_capture_fails_after_capture(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
    selector: str,
) -> None:
    adapter = PiccomaAdapter()
    await _start(adapter, browser_page)
    real_capture = piccoma_adapter_module.capture_locator

    async def hide_after_capture(locator: object):
        result = await real_capture(locator)  # type: ignore[arg-type]
        await browser_page.locator(selector).evaluate(
            "node => node.style.setProperty('opacity', '0')"
        )
        return result

    monkeypatch.setattr(piccoma_adapter_module, "capture_locator", hide_after_capture)
    with pytest.raises(UnknownPageStateError, match="changed during capture"):
        await adapter.capture_page(browser_page)


@pytest.mark.parametrize(
    ("advance_to_middle", "unexpected_page"),
    [(False, "p2"), (True, "p3"), (True, "p1")],
)
async def test_piccoma_unapproved_cursor_jump_or_rewind_is_unknown(
    browser_page: Page,
    advance_to_middle: bool,
    unexpected_page: str,
) -> None:
    adapter = PiccomaAdapter()
    await _start(adapter, browser_page)
    if advance_to_middle:
        prior = await adapter.get_content_identity(browser_page)
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, prior)
        assert adapter._expected_page_id == "p2"

    await browser_page.evaluate(
        """target => {
          for (const page of document.querySelectorAll(
            '#react_PageListApp .PCM-viewer2_pageWrapper'
          )) page.classList.toggle('current', page.id === target);
        }""",
        unexpected_page,
    )
    assert await adapter.detect_state(browser_page) is PageState.UNKNOWN
    with pytest.raises(UnknownPageStateError):
        await adapter.get_content_identity(browser_page)
    with pytest.raises(UnknownPageStateError):
        await adapter.capture_page(browser_page)


async def test_piccoma_redirect_to_wrong_composite_target_fails_closed(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _route_fixture(
        browser_page,
        viewer_redirect="https://piccoma.com/web/viewer/900/999",
    )
    listing_url = await _configure(adapter, browser_page)
    await browser_page.goto(listing_url, wait_until="commit")

    with pytest.raises(UnknownPageStateError, match="redirected"):
        await adapter.initialize(browser_page)
    assert browser_page.url.endswith("/web/viewer/900/999")


async def test_piccoma_steps_contiguous_pages_then_requires_explicit_end(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _start(adapter, browser_page)
    assert adapter._page_count == 3

    identities = []
    for number in (1, 2, 3):
        assert await adapter.detect_state(browser_page) is PageState.CONTENT
        previous = await adapter.get_content_identity(browser_page)
        identities.append(previous.page_id)
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, previous)
        if number < 3:
            assert await adapter._current_id(browser_page) == f"p{number + 1}"
        else:
            assert await adapter._current_id(browser_page) == "last"
            assert await adapter.detect_state(browser_page) is PageState.END
    assert identities == ["p1", "p2", "p3"]
    assert await browser_page.evaluate("window.forbiddenClicks") == 0


async def test_piccoma_capture_uses_core_rendered_png_and_excludes_known_guide(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _start(adapter, browser_page)
    await browser_page.wait_for_function("document.querySelector('#p1 canvas')?.dataset.drawn === 'true'")
    tainted = await browser_page.locator("#p1 canvas").evaluate(
        "canvas => { try { canvas.toDataURL('image/png'); return false; } catch (error) { return error.name === 'SecurityError'; } }"
    )
    assert tainted is True

    captured_display_states: list[str] = []
    real_capture = piccoma_adapter_module.capture_locator

    async def inspect_capture(locator: object):
        display = await browser_page.locator("#js_scrollTypeSing").evaluate(
            "node => getComputedStyle(node).display"
        )
        captured_display_states.append(display)
        return await real_capture(locator)  # type: ignore[arg-type]

    adapter_module_capture = piccoma_adapter_module.capture_locator
    piccoma_adapter_module.capture_locator = inspect_capture  # type: ignore[assignment]
    try:
        captures = await adapter.capture_page(browser_page)
    finally:
        piccoma_adapter_module.capture_locator = adapter_module_capture

    assert captures is not None and len(captures) == 1
    result = captures[0]
    assert result.mime_type == "image/png"
    assert result.file_extension == ".png"
    assert (result.width, result.height) == (PAGE_WIDTH, PAGE_HEIGHT)
    assert captured_display_states == ["none"]
    assert await browser_page.locator("#js_scrollTypeSing").evaluate(
        "node => getComputedStyle(node).display"
    ) != "none"
    image = Image.open(BytesIO(result.data)).convert("RGB")
    assert image.size == (PAGE_WIDTH, PAGE_HEIGHT)
    assert image.getpixel((PAGE_WIDTH // 2, PAGE_HEIGHT // 2)) == PAGE_COLOR
    assert await browser_page.evaluate("window.forbiddenClicks") == 0


async def test_piccoma_settled_known_guide_classes_remain_safe_to_exclude(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await _start(adapter, browser_page)
    previous = await adapter.get_content_identity(browser_page)
    await adapter.go_next(browser_page)
    await adapter.wait_for_change(browser_page, previous)
    await browser_page.locator("#js_scrollTypeSing").evaluate(
        """node => {
          node.classList.remove(
            'PCM-viewer2_scrollTypeSign_sh',
            'PCM-viewer2_scrollTypeSign_show'
          );
        }"""
    )

    assert await adapter.detect_state(browser_page) is PageState.CONTENT
    captures = await adapter.capture_page(browser_page)
    assert captures is not None and len(captures) == 1
    assert captures[0].mime_type == "image/png"


@pytest.mark.parametrize(
    "mutation",
    [
        "node => node.querySelector('.PCM-viewer2_scrollTypeSign_h').append(document.createElement('button'))",
        "node => node.append(document.createTextNode('Sign in'))",
        """node => {
          const text = document.createElement('span');
          text.textContent = 'Access';
          node.append(text);
        }""",
    ],
)
async def test_piccoma_unknown_guide_structure_is_not_hidden_or_captured(
    browser_page: Page, mutation: str
) -> None:
    adapter = PiccomaAdapter()
    await _start(adapter, browser_page)
    await browser_page.locator("#js_scrollTypeSing").evaluate(mutation)

    with pytest.raises(UnknownPageStateError, match="guide"):
        await adapter.capture_page(browser_page)
    assert await browser_page.locator("#js_scrollTypeSing").evaluate(
        "node => getComputedStyle(node).display"
    ) != "none"


async def test_piccoma_work_key_is_opaque_and_quota_requires_known_resource(
    browser_page: Page,
) -> None:
    adapter = PiccomaAdapter()
    await adapter.configure_target_identity("900:101", WORK_KEY)
    assert adapter._work_key == WORK_KEY
    with pytest.raises(UnsupportedAccessStrategyError):
        await adapter.configure_quota_resource(browser_page, "work_ticket")
    await adapter.configure_run(browser_page, "quota")
    for resource in ("piccoma_ticket_auto", "work_ticket", "binge_ticket"):
        await adapter.configure_quota_resource(browser_page, resource)
    with pytest.raises(UnsupportedAccessStrategyError):
        await adapter.configure_quota_resource(browser_page, "unknown_ticket")


def _piccoma_batch_setup(
    tmp_path: Path,
    *,
    manual_grant: bool = False,
    owned: bool = False,
    quota_auto: bool = False,
    quota_resource: str | None = None,
    adapter: PiccomaAdapter | None = None,
):
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    work = catalog.create_work(
        WorkInput(
            work_key=WORK_KEY,
            title="Fixture Work",
            author="Fixture Author",
            genre="Fixture Genre",
        )
    )
    item = catalog.create_item(
        ItemInput(item_title="Episode 1", order_label="Episode 1"),
        work_id=work.id,
    )
    source = catalog.create_source(
        SourceInput(
            site="piccoma",
            external_id=f"{PRODUCT_ID}:{EPISODE_ID}",
            discovery_key=PRODUCT_ID,
            access_mode=(
                "quota"
                if manual_grant or quota_auto or quota_resource is not None
                else "owned" if owned else "free"
            ),
            access_granted_until=(BATCH_NOW + timedelta(hours=70)) if manual_grant else None,
            available=True,
            display_position=3,
        ),
        item_id=item.id,
    )
    target = catalog.create_source_target(
        SourceTargetInput(backend="web", locator=SOURCE_URL),
        source_id=source.id,
    )
    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    watchlist.add(
        key=PRODUCT_ID,
        work_key=WORK_KEY,
        site="piccoma",
        url=f"https://piccoma.com/web/product/{PRODUCT_ID}",
        label="Fixture Work",
    )
    reconciler = ScopeReconciler(watchlist, catalog)
    preview = reconciler.preview(WORK_KEY)
    assert preview.ready, preview.blockers
    reconciler.apply(preview)
    policies = SitePolicyRegistry()
    policies.register("piccoma", PiccomaSitePolicy)
    adapters = AdapterRegistry()
    adapters.register("piccoma", (lambda: adapter) if adapter is not None else PiccomaAdapter)
    planner = BatchPlanner(catalog, policies, watchlist=watchlist)
    candidate = planner.plan(
        site="piccoma",
        now=BATCH_NOW,
        allow_quota_access=quota_auto,
        **(
            {"quota_resource": quota_resource, "output_mode": "grant_only"}
            if quota_resource is not None else {}
        ),
    ).candidates[0]
    return catalog, work, item, source, target, policies, adapters, candidate


@pytest.mark.parametrize("retry_fails", [False, True])
async def test_piccoma_native_timeout_retries_same_grant_once_without_screenshot(
    browser_page: Page, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, retry_fails: bool,
) -> None:
    from screenshot_crawler.batch.metrics import BatchMetricsWriter
    from screenshot_crawler.core.runner import CrawlerRunner

    monkeypatch.setattr("screenshot_crawler.batch.executor.now_jst", lambda: BATCH_NOW)
    catalog, _work, item, source, _target, policies, adapters, candidate = (
        _piccoma_batch_setup(tmp_path, manual_grant=True)
    )
    created, pages, closed, events = [], [], [], []

    class DeadlineAdapter(PiccomaAdapter):
        def get_capture_timeout_ms(self, default_ms):
            if len(created) == 1 or retry_fails:
                return 10
            return super().get_capture_timeout_ms(default_ms)

        async def _capture_verified_page(self, page):
            if len(created) == 1 or retry_fails:
                self._mark_capture_stage("replay")
                await asyncio.Event().wait()
            return await super()._capture_verified_page(page)

    def make_adapter():
        adapter = DeadlineAdapter()
        created.append(adapter)
        return adapter

    adapters = AdapterRegistry()
    adapters.register("piccoma", make_adapter)

    class DeadlineRunner(CrawlerRunner):
        def __init__(self, config):
            super().__init__(replace(config, adapter_timeout_grace_ms=0))

    jpeg = _synthetic_tile_jpeg(width=20, height=30)

    async def route_handler(route):
        assert route.request.method in {"GET", "HEAD"}, "Retry must never redeem a ticket"
        path = route.request.url.split("?", 1)[0]
        if path == NATIVE_SOURCE_URL.split("?", 1)[0]:
            await route.fulfill(status=200, body=jpeg, content_type="image/jpeg")
        elif path.endswith(f"/web/product/{PRODUCT_ID}/episodes"):
            await route.fulfill(status=200, body=_listing_html(status="granted"), content_type="text/html; charset=utf-8")
        elif path == SOURCE_URL:
            html = _native_viewer_html(
                width=20, height=30, scaled_frame_width=800,
            ).replace("</body>", """<script>window.step=direction=>{
              if(direction!==1)return;
              document.getElementById('p1').classList.remove('current');
              document.getElementById('last').classList.add('current');
              document.body.classList.add('PCM-viewer2_last');
            };</script></body>""")
            await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
        else:
            await route.fulfill(status=404, body="missing")

    class Session:
        async def new_page(self):
            page = await browser_page.context.new_page()
            pages.append(page)
            await page.route("**/*", route_handler)
            return page

        async def close_page(self, page):
            closed.append(page)
            await page.close()

    executor = BatchExecutor(
        catalog, policies, adapters, runner_factory=DeadlineRunner,
        watchlist=WatchlistService(tmp_path / "watchlist.yaml"),
        library_dir=tmp_path / "library", runtime_settings=SiteRuntimeSettings(page_turn_delay_ms=0),
    )
    args = SimpleNamespace(
        output_root=tmp_path / "batch-output", library_dir=tmp_path / "library",
        max_pages=1, max_same_content=2, keep_open=False,
        event_sink=lambda name, **fields: events.append((name, fields)),
    )
    metrics = BatchMetricsWriter(tmp_path / "metrics", site="piccoma")
    try:
        operation = cli._execute_batch_candidates(
            args, Session(), executor, [candidate], phase="test", metrics=metrics,
            inter_candidate_delay_ms=0,
        )
        assert await operation == (1, True)
        metrics.finish()
    finally:
        metrics.close()
    assert len(created) == len(pages) == len(closed) == 2
    assert all(page.is_closed() for page in pages)
    runs = catalog.list_crawl_runs(source_id=source.id)
    assert [run.status for run in runs] == ["failed", "failed" if retry_fails else "succeeded"]
    assert [run.access_strategy for run in runs] == ["direct", "direct"]
    assert runs[0].error_type == "PageChangeTimeoutError"
    if retry_fails:
        assert runs[1].error_type == "PageChangeTimeoutError"
        assert "native capture timed out" in (runs[1].error_message or "")
    finished = [fields for event, fields in events if event == "candidate_finished"]
    assert [fields["result"] for fields in finished] == ["failed" if retry_fails else "succeeded"]
    assert catalog.get_item(item.id).status == ("pending" if retry_fails else "completed")
    assert len(catalog.list_artifacts(item_id=item.id)) == (0 if retry_fails else 1)
    assert catalog.get_source(source.id).quota_started_at is None
    assert len([event for event, _ in events if event == "candidate_retry"]) == 1
    summary = json.loads(metrics.path.read_text(encoding="utf-8").splitlines()[-1])
    assert summary["retry_count"] == 1
    assert summary["candidates_completed"] == (0 if retry_fails else 1)
    assert summary["candidates_failed"] == (1 if retry_fails else 0)


@pytest.mark.parametrize("access_mode", ["free", "quota", "owned"])
async def test_piccoma_batch_executor_captures_manifest_packages_zip_and_completes(
    browser_page: Page, tmp_path: Path, access_mode: str
) -> None:
    manual_grant = access_mode == "quota"
    catalog, work, item, source, target, policies, adapters, candidate = (
        _piccoma_batch_setup(tmp_path, manual_grant=manual_grant, owned=access_mode == "owned")
    )
    assert candidate.access_strategy == "direct" and not candidate.consumes_quota
    route_counts = await _route_fixture(
        browser_page, native=True, status="granted" if manual_grant else access_mode
    )
    manifest_snapshots: list[dict[str, object]] = []

    def package_with_manifest_copy(output_dir, metadata, **kwargs):
        manifest_snapshots.append(
            json.loads((Path(output_dir) / "manifest.json").read_text(encoding="utf-8"))
        )
        return package_crawl_output(output_dir, metadata, **kwargs)

    executor = BatchExecutor(
        catalog,
        policies,
        adapters,
        watchlist=WatchlistService(tmp_path / "watchlist.yaml"),
        library_dir=tmp_path / "library",
        package_function=package_with_manifest_copy,
        runtime_settings=SiteRuntimeSettings(page_turn_delay_ms=0),
    )
    result = await executor.execute_candidate(
        browser_page,
        candidate,
        output_root=tmp_path / "batch-output",
        library_dir=tmp_path / "library",
        max_pages=3,
        now=BATCH_NOW,
    )

    assert route_counts["viewer"] == 1
    assert route_counts["jpeg"] == 3
    assert result.stop_reason == "end"
    assert browser_page.url == (
        SOURCE_URL if access_mode == "free"
        else f"https://piccoma.com/web/viewer/s/{PRODUCT_ID}/{EPISODE_ID}"
    )
    assert result.page_count == 3
    assert result.archive_path.is_file()
    assert len(manifest_snapshots) == 1
    manifest = manifest_snapshots[0]
    assert manifest["source_url"] == SOURCE_URL
    assert manifest["site"] == "piccoma"
    assert manifest["content_context"]["work_id"] == WORK_KEY
    pages = manifest["pages"]
    assert [page["sequence"] for page in pages] == [1, 2, 3]
    assert [page["identity"]["page_id"] for page in pages] == ["p1", "p2", "p3"]
    assert [page["identity"]["page_number"] for page in pages] == [1, 2, 3]
    assert all(page["identity"]["source_id"] == f"{PRODUCT_ID}:{EPISODE_ID}" for page in pages)
    assert [Path(page["file"]).suffix for page in pages] == [".webp"] * 3, [
        {"file": page["file"], "metadata": page.get("metadata")}
        for page in pages
    ]
    assert [page["mime_type"] for page in pages] == ["image/webp"] * 3
    assert [page["file_extension"] for page in pages] == [".webp"] * 3
    assert all(
        page["metadata"]["piccoma_capture"]["method"]
        == "native_tile_replay_lossless_webp"
        and page["metadata"]["piccoma_capture"]["output_lossless"] is True
        and page["metadata"]["piccoma_capture"]["source_native"] is True
        for page in pages
    )
    with ZipFile(result.archive_path) as archive:
        assert archive.namelist() == [page["file"] for page in pages]
        assert all(name.endswith(".webp") for name in archive.namelist())
        for page_path in archive.namelist():
            with Image.open(BytesIO(archive.read(page_path))) as image:
                assert image.format == "WEBP"
                assert image.size == (NATIVE_WIDTH, NATIVE_HEIGHT)

    updated_item = catalog.get_item(item.id)
    assert updated_item.status == "completed"
    assert updated_item.completed_at is not None
    run = catalog.get_crawl_run(result.crawl_run_id)
    assert run.status == "succeeded"
    assert run.stop_reason == "end"
    assert run.page_count == 3
    assert (run.source_id, run.target_id) == (source.id, target.id)
    artifacts = catalog.list_artifacts(crawl_run_id=result.crawl_run_id)
    assert len(artifacts) == 1
    assert artifacts[0].id == result.artifact_id
    assert (artifacts[0].format, artifacts[0].state) == ("zip", "present")
    status = json.loads(result.status_path.read_text(encoding="utf-8"))
    assert status["status"] == "completed"
    assert status["page_count"] == 3
    persisted_source = catalog.get_source(source.id)
    assert persisted_source.access_mode == access_mode
    assert persisted_source.quota_started_at is None
    assert persisted_source.access_granted_until == source.access_granted_until
    assert catalog.get_quota_resource_state(
        work.id, site="piccoma", resource="work_ticket"
    ) is None


@pytest.mark.parametrize(
    "grant_only", [False, True], ids=["normal-capture", "grant-only-entry"]
)
async def test_piccoma_quota_batch_blocks_external_tracking_then_captures_one_episode(
    browser_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    grant_only: bool,
) -> None:
    adapter = PiccomaAdapter()
    catalog, _work, item, source, target, policies, adapters, candidate = (
        _piccoma_batch_setup(
            tmp_path,
            quota_auto=not grant_only,
            quota_resource=(
                PiccomaSitePolicy.WORK_TICKET_RESOURCE if grant_only else None
            ),
            adapter=adapter,
        )
    )
    counts = await _route_ticket_batch_fixture(browser_page)
    guards: list[_PiccomaTicketNavigationGuard] = []
    original_install = _PiccomaTicketNavigationGuard.install

    async def capture_guard(guard: _PiccomaTicketNavigationGuard) -> None:
        guards.append(guard)
        await original_install(guard)

    monkeypatch.setattr(_PiccomaTicketNavigationGuard, "install", capture_guard)
    attempts: list[object] = []
    executor = BatchExecutor(
        catalog,
        policies,
        adapters,
        watchlist=WatchlistService(tmp_path / "watchlist.yaml"),
        library_dir=tmp_path / "library",
        runtime_settings=SiteRuntimeSettings(page_turn_delay_ms=0),
        access_attempt_sink=attempts.append,
    )

    if grant_only:
        result = await executor.execute_grant_only_candidate(
            browser_page,
            candidate,
            output_root=tmp_path / "batch-output",
            max_pages=3,
            now=BATCH_NOW,
        )
    else:
        result = await executor.execute_candidate(
            browser_page,
            candidate,
            output_root=tmp_path / "batch-output",
            library_dir=tmp_path / "library",
            max_pages=3,
            now=BATCH_NOW,
        )

    assert len(guards) == 1
    assert guards[0].blocked_external_mutating_request_count == 2
    assert guards[0].eligibility_invalid is False
    assert guards[0].access_request_count == 1
    assert counts["access_posts"] == 1
    assert counts["body_match"] == 1
    assert counts.get("external_mutations_reached", 0) == 0
    assert counts["viewer_gets"] == 1
    assert await browser_page.evaluate("window.confirmationClicks") == 1
    assert [(value.status, value.resource_kind) for value in attempts] == [
        ("attempting", "zero_plus"),
        ("confirmed", "zero_plus"),
    ]
    assert browser_page.url == SOURCE_URL
    assert catalog.get_source(source.id).access_granted_until is not None
    run = catalog.get_crawl_run(result.crawl_run_id)
    assert run.status == "succeeded"
    assert (run.source_id, run.target_id) == (source.id, target.id)
    if grant_only:
        assert result.resource == PiccomaSitePolicy.WORK_TICKET_RESOURCE
        assert result.resource_consumed is True
        assert result.stop_reason == "entry_confirmed"
        assert run.stop_reason == "entry_confirmed" and run.page_count == 0
        assert catalog.get_item(item.id).status == "pending"
        assert catalog.list_artifacts(item_id=item.id) == []
        assert list((tmp_path / "library").rglob("*.zip")) == []
        files = [path for path in (tmp_path / "batch-output").rglob("*") if path.is_file()]
        assert files and {path.name for path in files} == {"entry_trace.json"}
    else:
        assert counts["jpeg"] == 3
        assert result.stop_reason == "end"
        assert result.page_count == 3
        assert result.archive_path.is_file()
        with ZipFile(result.archive_path) as archive:
            assert len(archive.namelist()) == 3
            assert all(name.endswith(".webp") for name in archive.namelist())
        assert catalog.get_item(item.id).status == "completed"


@pytest.mark.parametrize("mode", ["grant-only", "normal-batch", "grant-all"])
async def test_piccoma_work_grant_resolves_stock_before_actual_runner_entry(
    browser_page: Page, tmp_path: Path, mode: str,
) -> None:
    grant_only = mode != "normal-batch"
    catalog, _work, item, source, _target, policies, adapters, candidate = (
        _piccoma_batch_setup(
            tmp_path, quota_resource="work_ticket" if grant_only else "piccoma_ticket_auto"
        )
    )
    counts = await _route_ticket_batch_fixture(browser_page)
    attempts: list[object] = []
    executor = BatchExecutor(
        catalog, policies, adapters,
        watchlist=WatchlistService(tmp_path / "watchlist.yaml"),
        library_dir=tmp_path / "library",
        runtime_settings=SiteRuntimeSettings(page_turn_delay_ms=0),
        access_attempt_sink=attempts.append,
    )
    lifecycle: list[str] = []

    class Session:
        async def new_page(self):
            lifecycle.append("new")
            return browser_page

        async def close_page(self, page):
            assert page is browser_page
            lifecycle.append("close")

    args = SimpleNamespace(
            site="piccoma",
            output_root=tmp_path / "batch-output", max_pages=3,
            library_dir=tmp_path / "library", max_same_content=3, keep_open=False,
    )
    if mode == "grant-all":
        planner = BatchPlanner(catalog, policies, watchlist=executor.watchlist,
                               library_dir=tmp_path / "library")
        resources = ("work_ticket", "binge_ticket")
        plans = {resource: planner.plan(site="piccoma", quota_resource=resource,
                                       output_mode="grant_only") for resource in resources}
        metrics = SimpleNamespace(record_planned_skips=lambda _skips: None,
                                  record_local_skip=lambda *_args, **_kwargs: None,
                                  start_candidate=lambda _candidate: None,
                                  finish_candidate=lambda **_kwargs: None)
        processed = await cli._execute_work_resource_grants(
            args, Session(), executor, planner, plans, inter_candidate_delay_ms=0,
            metrics=metrics, warning_seen=set(),
        )
        keep_going = True
    else:
        execute = cli._execute_work_grants if grant_only else cli._execute_batch_candidates
        processed, keep_going = await execute(
            args, Session(), executor, [candidate], phase="grant-only:work_ticket",
            inter_candidate_delay_ms=0,
            **({} if grant_only else {"resolve_quota_per_work": True}),
        )
    assert (processed, keep_going) == (1, True)
    assert lifecycle == ["new", "close", "new", "close"]
    assert counts["access_posts"] == counts["viewer_gets"] == 1
    assert [value.status for value in attempts] == ["attempting", "confirmed"]
    assert catalog.get_source(source.id).quota_started_at is not None
    assert catalog.get_source(source.id).access_granted_until is not None
    assert catalog.get_item(item.id).status == ("pending" if grant_only else "completed")
    artifacts = catalog.list_artifacts(item_id=item.id)
    if grant_only:
        assert artifacts == []
        assert not list((tmp_path / "batch-output").rglob("*.webp"))
    else:
        assert len(artifacts) == 1
        with ZipFile(artifacts[0].locator) as archive:
            assert len(archive.namelist()) == 3
            assert archive.testzip() is None


@pytest.mark.parametrize("live_status", ["free", "granted", "owned"])
@pytest.mark.parametrize("resource", ["work_ticket", "binge_ticket"])
async def test_piccoma_grant_only_skips_if_target_became_directly_readable(
    browser_page: Page,
    tmp_path: Path,
    live_status: str,
    resource: str,
) -> None:
    catalog, _work, item, source, _target, policies, adapters, candidate = (
        _piccoma_batch_setup(
            tmp_path,
            quota_resource=resource,
        )
    )
    route_counts = await _route_fixture(browser_page, status=live_status)
    access_attempts: list[object] = []
    executor = BatchExecutor(
        catalog,
        policies,
        adapters,
        watchlist=WatchlistService(tmp_path / "watchlist.yaml"),
        library_dir=tmp_path / "library",
        runtime_settings=SiteRuntimeSettings(page_turn_delay_ms=0),
        access_attempt_sink=access_attempts.append,
    )

    class OnePageSession:
        async def new_page(self) -> Page:
            return browser_page

        async def close_page(self, _page: Page) -> None:
            return None

    args = cli._parser().parse_args(["batch", "run", "--site", "piccoma"])
    args.output_root = tmp_path / "batch-output"
    args.library_dir = tmp_path / "library"
    args.max_pages = 3
    args.max_same_content = 1
    args.keep_open = False
    refresh = QuotaDiscoveryRefresh(catalog, executor.watchlist)
    executor.quota_discovery_refresh = refresh
    attempted, should_continue = await cli._execute_batch_candidates(
        args,
        OnePageSession(),  # type: ignore[arg-type]
        executor,
        [candidate],
        phase="Piccoma fresh-access race fixture",
        inter_candidate_delay_ms=0,
        grant_only=True,
    )

    assert attempted == 1 and should_continue is True
    assert bool(refresh.pending) == (live_status == "free")
    assert route_counts["viewer"] == 0
    assert await browser_page.evaluate("window.confirmationClicks || 0") == 0
    assert browser_page.url.endswith(f"/web/product/{PRODUCT_ID}/episodes")
    assert access_attempts == []
    persisted = catalog.get_source(source.id)
    assert persisted.quota_started_at is None
    if live_status == "granted":
        assert persisted.access_granted_until is not None
    else:
        assert persisted.access_granted_until is None
    run = catalog.list_crawl_runs(source_id=source.id)[0]
    assert run.status == "failed"
    assert run.error_type == "PiccomaTicketNoActionError"
    assert catalog.get_item(item.id).status == "pending"
    assert catalog.list_artifacts(item_id=item.id) == []
    assert list((tmp_path / "library").rglob("*.zip")) == []


@pytest.mark.parametrize("failure", ["stale_free", "stale_grant", "wrong_id", "redirect"])
async def test_piccoma_batch_failures_never_package_complete_or_mutate_resources(
    browser_page: Page, tmp_path: Path, failure: str
) -> None:
    catalog, work, item, source, _target, policies, adapters, candidate = (
        _piccoma_batch_setup(tmp_path, manual_grant=failure == "stale_grant")
    )
    if failure in {"stale_free", "stale_grant"}:
        route_counts = await _route_fixture(browser_page, status="quota")
    elif failure == "redirect":
        route_counts = await _route_fixture(
            browser_page,
            viewer_redirect="https://piccoma.com/web/viewer/900/999",
        )
    else:
        route_counts = await _route_fixture(browser_page)
        candidate = replace(candidate, external_id="900:999")
    executor = BatchExecutor(
        catalog,
        policies,
        adapters,
        watchlist=WatchlistService(tmp_path / "watchlist.yaml"),
        library_dir=tmp_path / "library",
        runtime_settings=SiteRuntimeSettings(page_turn_delay_ms=0),
    )

    if failure in {"stale_free", "stale_grant"}:
        with pytest.raises(AccessResourceUnavailableError, match="no verified free access"):
            await executor.execute_candidate(
                browser_page,
                candidate,
                output_root=tmp_path / "batch-output",
                library_dir=tmp_path / "library",
                now=BATCH_NOW,
            )
        assert route_counts["viewer"] == 0
    elif failure == "wrong_id":
        with pytest.raises(BatchExecutionError, match="stale batch candidate.*external_id"):
            await executor.execute_candidate(
                browser_page,
                candidate,
                output_root=tmp_path / "batch-output",
                library_dir=tmp_path / "library",
                now=BATCH_NOW,
            )
        assert route_counts["viewer"] == 0
    else:
        with pytest.raises(CandidateExecutionError, match="redirected outside the target episode"):
            await executor.execute_candidate(
                browser_page,
                candidate,
                output_root=tmp_path / "batch-output",
                library_dir=tmp_path / "library",
                now=BATCH_NOW,
            )
        assert route_counts["viewer"] == 1

    assert list((tmp_path / "library").rglob("*.zip")) == []
    assert catalog.get_item(item.id).status == "pending"
    assert catalog.list_artifacts(item_id=item.id) == []
    source_after = catalog.get_source(source.id)
    assert source_after.access_mode == source.access_mode
    assert source_after.quota_started_at is None
    assert source_after.access_granted_until == source.access_granted_until
    assert catalog.get_quota_resource_state(
        work.id, site="piccoma", resource="work_ticket"
    ) is None
    runs = catalog.list_crawl_runs()
    if failure == "wrong_id":
        assert runs == []
    else:
        assert len(runs) == 1
        assert runs[0].status == "failed"
