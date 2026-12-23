from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest
import pytest_asyncio
from PIL import Image
from playwright.async_api import Browser, Page

from screenshot_crawler import cli
from screenshot_crawler.batch import BatchExecutor, BatchPlanner, CandidateExecutionError
from screenshot_crawler.batch.metrics import BatchMetricsWriter
from screenshot_crawler.catalog import CatalogService, ItemInput, SourceInput, SourceTargetInput
from screenshot_crawler.catalog.service import now_jst
from screenshot_crawler.core.errors import (
    PageChangeTimeoutError,
    UnknownPageStateError,
    UnsupportedAccessStrategyError,
)
from screenshot_crawler.core.models import RunConfig
from screenshot_crawler.core.runner import CrawlerRunner
from screenshot_crawler.core.state import PageState
from screenshot_crawler.discovery import DiscoveryAdapterRegistry
from screenshot_crawler.runtime_settings import SiteRuntimeSettings
from screenshot_crawler.site_adapters.kadocomi import KadocomiDiscoveryAdapter
from screenshot_crawler.site_adapters.kadocomi.adapter import KadocomiAdapter
from screenshot_crawler.site_adapters.kadocomi.native_capture import (
    NATIVE_CAPTURE_SCRIPT,
    NATIVE_OBSERVER_INIT_SCRIPT,
)
from screenshot_crawler.watchlist.models import WatchlistTarget
from screenshot_crawler.watchlist.reconcile import ScopeReconciler
from screenshot_crawler.watchlist.service import WatchlistService
from tests.helpers.acquisition_scope import synthetic_discovery_service

pytestmark = pytest.mark.asyncio(loop_scope="module")

WORK_ID = "KC_004915_S"
EPISODE_ID = "KC_0049150000400011_E"
WORK_URL = f"https://comic-walker.com/detail/{WORK_ID}"
EPISODE_URL = f"{WORK_URL}/episodes/{EPISODE_ID}"
WORK_TITLE = "\u592b\u5a66\u4ee5\u4e0a\u3001\u604b\u4eba\u672a\u6e80\u3002"
EPISODE_LABEL = "\u7b2c4\u8a71\u305d\u306e1"
SITE_SUFFIX = "\uFF5C\u30AB\u30C9\u30B3\u30DF (\u30B3\u30DF\u30C3\u30AF\u30A6\u30A9\u30FC\u30AB\u30FC)"
RIFF = b"RIFF"
DECEMBER_SHORT_AND_PR_LAYOUTS = {
    "direct_first_final_pr_bridge_with_recommendation": (14, 9, (7, 8)),
    "paired_first_final_pr_bridge": (17, 10, (8, 9)),
    "direct_first_pr_pair": (17, 10, (9,)),
    "direct_first_pr_pair_single": (1, 2, (1,)),
    "paired_first_pr_pair": (18, 10, (9,)),
    "paired_first_pr_pair_bridge_with_recommendation": (22, 13, (11, 12)),
    "direct_first_two_pr_pairs_end_bridge": (5, 6, (3, 4, 5)),
    "direct_first_two_pr_pairs_end_bridge_short": (1, 4, (1, 2, 3)),
    "direct_first_final_pr_two_pairs_double_end": (6, 6, (3, 4, 5)),
    "direct_first_final_pr_two_pairs_recommendation": (6, 6, (3, 4, 5)),
    "paired_first_final_pr_two_pairs_recommendation": (5, 5, (2, 3, 4)),
    "direct_first_final_pr_two_pairs_recommendation_short": (2, 4, (1, 2, 3)),
    "paired_first_final_pr_two_pairs_recommendation_short": (3, 4, (1, 2, 3)),
    "direct_first_two_pr_pairs": (1, 3, (1, 2)),
    "paired_first_two_pr_pairs": (4, 4, (2, 3)),
    "direct_first_final_pr_two_bridges": (6, 6, (3, 4, 5)),
    "paired_first_final_pr_two_bridges": (5, 5, (2, 3, 4)),
    "paired_first_final_pr_two_bridges_with_recommendation": (5, 5, (2, 3, 4)),
    "paired_first_mixed_final_with_recommendation": (5, 3, ()),
    "paired_short_with_recommendation": (2, 1, ()),
    "paired_short_double_end": (2, 1, ()),
    "direct_first_single_page_double_end": (1, 1, ()),
    "beginning_end_pr_pair_end_bridge": (14, 10, (8, 9)),
    "content_first_final_pr_pair_double_end": (2, 3, (1, 2)),
    "content_first_final_pr_pair_recommendation": (12, 8, (6, 7)),
    "beginning_end_final_pr_pair_recommendation": (13, 9, (7, 8)),
    "content_first_end_final_pr": (2, 2, ()),
    "content_first_pr_pair_end_bridge_singleton": (1, 3, (1, 2)),
    "content_first_pr_pair_end_bridge_six_spreads": (13, 10, (7, 8, 9)),
}
FINAL_PR_KEY_LAYOUTS = {
    "beginning_pr_final_pr", "content_first_final_pr", "content_first_end_final_pr",
    "paired_first_double_end", "paired_first_final_pr", "paired_first_final_pr_no_recommendation",
    "paired_first_pr_end", "direct_first_final_pr", "direct_first_final_pr_no_recommendation",
    "direct_first_pr_end", "direct_first_pr_secondary_end", "paired_first_pr_secondary_end",
}


@pytest_asyncio.fixture(loop_scope="module")
async def browser_page(integration_browser: Browser) -> Page:
    context = await integration_browser.new_context(viewport={"width": 800, "height": 600})
    page = await context.new_page()
    try:
        yield page
    finally:
        await page.close()
        await context.close()


def _webp(color: tuple[int, int, int, int], *, width: int = 16, height: int = 12) -> bytes:
    image = Image.new("RGBA", (width, height))
    image.putdata(
        [
            (
                (color[0] + x * 3) % 256,
                (color[1] + y * 5) % 256,
                color[2],
                color[3],
            )
            for y in range(height)
            for x in range(width)
        ]
    )
    output = io.BytesIO()
    image.save(output, format="WEBP", lossless=True, exact=True)
    return output.getvalue()


def _fixture_images(count: int) -> list[bytes]:
    return [
        _webp(((index * 37 + 17) % 256, (index * 71 + 29) % 256, (index * 113 + 43) % 256, 255 - index % 80))
        for index in range(count)
    ]


def _listing_html(*, episode_id: str = EPISODE_ID, deadline: str = "2099/10/14 11:00") -> str:
    heading = f"\u3010\u7b2c1\u8a71\u3011{WORK_TITLE}"
    og_title = f"{WORK_TITLE}{SITE_SUFFIX}"
    target_href = f"/detail/{WORK_ID}/episodes/{episode_id}?co=true&episodeType=first"
    return f"""<!doctype html><html><head><meta charset="utf-8">
      <meta property="og:title" content="{og_title}"></head><body>
      <h1>{heading}</h1>
      <div class="EpisodesTabContents_root__VrJZ1">
        <button type="button">\u51681\u8a71\u3092\u8868\u793a</button>
        <ul class="EpisodesTabContents_episodeList__cIDQz"></ul>
      </div>
      <script>
        document.querySelector('button').addEventListener('click', () => {{
          document.querySelector('ul').innerHTML = `<li><a href="{target_href}">
            <span>2026/10/07</span><time>2026\u5e7410\u670807\u65e5</time>
            <div class="EpisodeThumbnail_title__G1eWj">{EPISODE_LABEL}</div>
            <span>\u914d\u4fe1\u671f\u9650\uff1a{deadline}</span>
            <time datetime="{deadline.replace('/', '-')}:00.000">{deadline}</time>
          </a></li>`;
        }});
      </script></body></html>"""


def _reader_html(
    images: list[bytes],
    *,
    include_end: bool = True,
    reverse_spread: bool = False,
    skip_to_end: bool = False,
    computed_direction: str = "ltr",
    reader_layout: str = "paired",
    mixed_fault: str | None = None,
    mixed_key_behavior: str = "advance",
    beginning_fault: str | None = None,
    beginning_key_behavior: str = "advance",
    first_pr_fault: str | None = None,
    final_pr_fault: str | None = None,
    final_pr_key_behavior: str = "advance",
    final_pr_mutate_during_capture: bool = False,
    include_legacy_pr: bool = False,
    metadata_fault: str | None = None,
) -> str:
    image_data = [base64.b64encode(image).decode("ascii") for image in images]
    if reader_layout == "direct_first_two_pr_pairs_end_bridge_short":
        reader_layout = "direct_first_two_pr_pairs_end_bridge"
    bridge_recommendation = reader_layout == "direct_first_pr_end_with_recommendation"
    if bridge_recommendation or reader_layout == "direct_first_pr_end_single_page":
        reader_layout = "direct_first_pr_end"
    beginning_secondary_end = reader_layout in {
        "beginning_end_final_pr_bridge", "beginning_end_pr_pair_bridge", "beginning_end_pr_pair_end_bridge",
        "beginning_end_final_pr_pair_recommendation",
    }
    final_pr_pair_with_recommendation = reader_layout in {
        "content_first_final_pr_pair_recommendation", "beginning_end_final_pr_pair_recommendation",
    }
    single_pr_pair_bridge = final_pr_pair_with_recommendation or reader_layout in {
        "content_first_pr_pair_bridge", "beginning_end_pr_pair_bridge",
        "direct_first_pr_pair", "direct_first_pr_pair_single", "paired_first_pr_pair",
    }
    two_pr_bridges = reader_layout in {
        "direct_first_two_pr_pairs", "paired_first_two_pr_pairs", "direct_first_final_pr_two_bridges",
        "paired_first_final_pr_two_bridges", "paired_first_final_pr_two_bridges_with_recommendation",
    } or "two_pairs" in reader_layout or reader_layout == "direct_first_two_pr_pairs_end_bridge"
    if reader_layout == "content_first_end_final_pr":
        pages = [
            {"images": [0], "end_numbers": ["1"]},
            {"images": [1], "final_pr": True},
            {"images": [], "end_numbers": ["1", "2"]},
            {"images": [], "trailing": True},
        ]
        if final_pr_fault == "first_end_wrong_owner":
            pages[1]["end_numbers"] = pages[0].pop("end_numbers")
        elif final_pr_fault == "content_at_end":
            pages[2]["images"] = [0]
        elif final_pr_fault == "secondary_missing":
            pages[3]["trailing"] = False
    elif reader_layout == "content_first_final_pr_pair_double_end":
        pages = [
            {"images": [0], "end_numbers": ["1"]},
            {"images": [1], "pr_numbers": ["2"]},
            {"images": [], "pr_numbers": ["1", "2"]},
            {"images": [], "end_numbers": ["1", "2"]},
            {"images": [], "end_numbers": ["1", "2"]},
        ]
        if final_pr_fault == "first_end_missing":
            pages[0]["end_numbers"] = []
        elif final_pr_fault == "wrong_number":
            pages[2]["pr_numbers"] = ["2", "1"]
        elif final_pr_fault == "content_at_bridge":
            pages[2]["images"] = [0]
        elif final_pr_fault == "wrong_end":
            pages[-1]["end_numbers"] = ["1"]
    elif two_pr_bridges:
        direct = reader_layout.startswith("direct_first_")
        end_bridge = reader_layout == "direct_first_two_pr_pairs_end_bridge"
        two_pairs = "two_pairs" in reader_layout
        final_pr = not end_bridge and reader_layout not in {"direct_first_two_pr_pairs", "paired_first_two_pr_pairs"}
        pages = [{"images": [0]}] if direct else []
        pages.extend(
            {"images": [i, i + 1]} for i in range(int(direct), len(images) - int(final_pr), 2)
        )
        if final_pr:
            pages.append({"images": [len(images) - 1], "pr_numbers": ["2"]})
        pages.extend([
            {"images": [], "pr_numbers": ["1", "2"]},
            {"images": [], "pr_numbers": ["1"] if final_pr else ["1", "2"],
             "end_numbers": ["2"] if final_pr else []},
            {"images": [], "end_numbers": ["1", "2"]},
        ])
        if two_pairs:
            pages[-2] = {"images": [], "pr_numbers": ["1", "2"]}
        if end_bridge:
            pages.insert(-1, {"images": [], "pr_numbers": ["1"], "end_numbers": ["2"]})
        if reader_layout.endswith("_two_pairs_double_end"):
            pages.append({"images": [], "end_numbers": ["1", "2"]})
        elif (not final_pr and not end_bridge) or "recommendation" in reader_layout:
            pages.append({"images": [], "trailing": True})
        pr_rows = [i for i, row in enumerate(pages) if row.get("pr_numbers")]
        if final_pr_fault == "missing_pr":
            pages[pr_rows[0]]["pr_numbers"].pop()
        elif final_pr_fault == "duplicate_pr":
            pages[pr_rows[0]]["pr_numbers"].append("2")
        elif final_pr_fault == "wrong_owner":
            pages[pr_rows[0] - 1]["pr_numbers"] = pages[pr_rows[0]].pop("pr_numbers")
        elif final_pr_fault == "content_at_last_bridge":
            pages[pr_rows[-1]]["images"] = [0]
        elif final_pr_fault == "wrong_end":
            next(row for row in reversed(pages) if row.get("end_numbers"))["end_numbers"] = ["2", "1"]
        elif final_pr_fault == "secondary_missing":
            pages[-1]["trailing"] = False
        elif final_pr_fault == "extra_after_end":
            pages.append({"images": []})
        elif final_pr_fault == "wrong_number":
            first_bridge = next(row for row in pages if row.get("pr_numbers") and not row["images"])
            first_bridge["pr_numbers"][0] = "3"
        elif final_pr_fault == "content_at_recommendation":
            pages[-1]["images"] = [0]
    elif reader_layout in {"paired_short_with_recommendation", "paired_short_double_end"}:
        pages = [
            {"images": [0, 1]},
            {"images": [], "end_numbers": ["1", "2"]},
            (
                {"images": [], "end_numbers": ["1", "2"]}
                if reader_layout == "paired_short_double_end" else {"images": [], "trailing": True}
            ),
        ]
    elif reader_layout == "paired":
        pages = [
            {"images": [0]},
            {"images": [1, 2]},
            {"images": [], "end_numbers": ["1", "2"] if include_end else []},
            {"images": [], "trailing": True},
        ]
    elif reader_layout in {"paired_first_double_end", "paired_first_final_pr", "paired_first_final_pr_no_recommendation"}:
        if len(images) < 3 or len(images) % 2 != 1:
            raise ValueError("paired-first double END requires pairs and a final singleton")
        pages = [
            {"images": [index, index + 1]}
            for index in range(0, len(images) - 1, 2)
        ]
        pages.extend([
            {"images": [len(images) - 1], "final_pr": True},
            {"images": [], "end_numbers": ["1", "2"] if include_end else []},
            {"images": [], "end_numbers": ["1", "2"] if include_end else []},
        ])
        if reader_layout == "paired_first_final_pr_no_recommendation":
            pages.pop()
        elif reader_layout == "paired_first_final_pr":
            pages[-1] = {"images": [], "trailing": True}
        if final_pr_fault == "second_end_missing":
            pages[-1]["end_numbers"] = []
        elif final_pr_fault == "second_end_wrong_number":
            pages[-1]["end_numbers"] = ["2", "1"]
        elif final_pr_fault == "secondary_extra":
            pages[-1]["trailing"] = True
        elif final_pr_fault == "content_at_second_end":
            pages[-1]["images"] = [0]
        elif final_pr_fault == "final_slot_missing":
            pages[-2 if reader_layout == "paired_first_final_pr_no_recommendation" else -3]["images"] = []
        elif final_pr_fault == "first_singleton":
            pages[0]["images"] = [0]
        elif final_pr_fault == "extra_after_end":
            pages.append({"images": []})
        if reader_layout == "paired_first_final_pr_no_recommendation":
            if final_pr_fault == "final_pair":
                pages[-2]["images"].append(0)
            elif final_pr_fault == "missing_end":
                pages[-1]["end_numbers"] = []
            elif final_pr_fault == "wrong_end":
                pages[-1]["end_numbers"] = ["2", "1"]
            elif final_pr_fault == "content_at_end":
                pages[-1]["images"] = [0]
            elif final_pr_fault == "secondary_extra":
                pages[-1]["trailing"] = True
    elif reader_layout in {
        "direct_first_pr_pair_double_end", "direct_first_pr_pair_recommendation",
        "direct_first_final_pr_bridge_no_recommendation",
        "direct_first_final_pr_bridge_with_recommendation", "paired_first_final_pr_bridge",
        "direct_first_pr_pair", "direct_first_pr_pair_single", "paired_first_pr_pair",
        "direct_first_final_pr_bridge_secondary_end", "content_first_final_pr_bridge",
        "content_first_final_pr_bridge_no_recommendation", "beginning_end_final_pr_bridge",
        "content_first_pr_pair_bridge", "beginning_end_pr_pair_bridge",
        "content_first_pr_pair_end_bridge", "beginning_end_pr_pair_end_bridge",
        "content_first_pr_pair_end_bridge_singleton", "content_first_pr_pair_end_bridge_six_spreads",
        "content_first_final_pr_pair_recommendation", "beginning_end_final_pr_pair_recommendation",
        "direct_first_pr_pair_bridge", "direct_first_pr_pair_bridge_single",
        "direct_first_pr_pair_bridge_with_recommendation", "paired_first_pr_pair_bridge",
        "paired_first_pr_pair_bridge_with_recommendation",
    }:
        content_first_bridge = reader_layout.startswith("content_first_final_pr_bridge")
        beginning_end_bridge = reader_layout == "beginning_end_final_pr_bridge"
        content_first_pr_pair = (
            reader_layout.startswith("content_first_pr_pair_")
            or reader_layout == "content_first_final_pr_pair_recommendation"
        )
        two_pr_bridge = (
            content_first_bridge or beginning_end_bridge or reader_layout.startswith("direct_first_final_pr_bridge")
            or reader_layout == "paired_first_final_pr_bridge"
        )
        final_singleton = two_pr_bridge or final_pr_pair_with_recommendation or reader_layout in {
            "direct_first_pr_pair_double_end", "direct_first_pr_pair_recommendation",
        }
        if beginning_end_bridge and (len(images) < 3 or len(images) % 2 != 1):
            raise ValueError("beginning END bridge requires body pairs and a final singleton")
        if reader_layout == "beginning_end_pr_pair_bridge" and (len(images) < 2 or len(images) % 2):
            raise ValueError("beginning END with a PR pair requires paired body pages")
        if two_pr_bridge and not beginning_end_bridge and reader_layout != "paired_first_final_pr_bridge" and (len(images) < 4 or len(images) % 2):
            raise ValueError("final-PR bridge requires first/final singletons and middle pairs")
        direct = reader_layout.startswith("direct_first_")
        first_singleton = direct or content_first_bridge or content_first_pr_pair
        pages = [{"images": [0]}] if first_singleton else []
        if beginning_secondary_end:
            pages.append({"images": []})
        if content_first_bridge or content_first_pr_pair:
            pages[0]["end_numbers"] = ["1"]
        pages.extend({"images": [i, i + 1]} for i in range(int(first_singleton), len(images) - int(final_singleton), 2))
        if final_singleton:
            pages.append({"images": [len(images) - 1], "pr_numbers": ["2"]})
            pages.append(
                {"images": [], "pr_numbers": ["1"], "end_numbers": ["2"]}
                if two_pr_bridge
                else {"images": [], "pr_numbers": ["1", "2"]}
            )
        elif single_pr_pair_bridge:
            pages.append({"images": [], "pr_numbers": ["1", "2"]})
        else:
            pages.extend([
                {"images": [], "pr_numbers": ["1", "2"]},
                {"images": [], "pr_numbers": ["1"], "end_numbers": ["2"]},
            ])
        if reader_layout == "content_first_pr_pair_end_bridge_six_spreads":
            pages.insert(-1, {"images": [], "pr_numbers": ["1", "2"]})
        if reader_layout != "direct_first_final_pr_bridge_secondary_end":
            pages.append({"images": [], "end_numbers": ["1", "2"]})
        if single_pr_pair_bridge or (
            final_singleton and not beginning_end_bridge and not reader_layout.endswith("_no_recommendation")
            and reader_layout != "paired_first_final_pr_bridge"
        ):
            pages.append({"images": [], "end_numbers": ["1", "2"]} if reader_layout.endswith("double_end") else {"images": [], "trailing": True})
        if reader_layout in {"direct_first_pr_pair_bridge_with_recommendation",
                             "paired_first_pr_pair_bridge_with_recommendation"}:
            pages.append({"images": [], "trailing": True})
            if final_pr_fault == "secondary_missing":
                pages[-1]["trailing"] = False
            elif final_pr_fault == "secondary_wrong_owner":
                pages[-1]["trailing"] = False
                pages[-2]["trailing"] = True
            elif final_pr_fault == "secondary_wrong_number":
                pages[-1]["secondary_number"] = 'data-n="1"'
            elif final_pr_fault == "content_at_recommendation":
                pages[-1]["images"] = [0]
        if reader_layout in {
            "direct_first_final_pr_bridge_with_recommendation", "direct_first_pr_pair",
            "direct_first_pr_pair_single", "paired_first_pr_pair",
        }:
            if final_pr_fault == "secondary_missing":
                pages[-1]["trailing"] = False
            elif final_pr_fault == "secondary_wrong_owner":
                pages[-1]["trailing"] = False
                pages[-2]["trailing"] = True
            elif final_pr_fault == "secondary_wrong_number":
                pages[-1]["secondary_number"] = 'data-n="1"'
            elif final_pr_fault == "secondary_outside":
                pages[-1]["secondary_left"] = 800
            elif final_pr_fault == "content_at_recommendation":
                pages[-1]["images"] = [0]
        pr_rows = [i for i, row in enumerate(pages) if row.get("pr_numbers")]
        if final_pr_fault == "missing_pr":
            pages[pr_rows[0]]["pr_numbers"].pop()
        elif final_pr_fault == "duplicate_pr":
            pages[pr_rows[0]]["pr_numbers"].append("2")
        elif final_pr_fault == "wrong_number":
            pages[pr_rows[0]]["pr_numbers"][0] = "3"
        elif final_pr_fault == "wrong_owner":
            pages[pr_rows[0] - 1]["pr_numbers"] = pages[pr_rows[0]].pop("pr_numbers")
        elif final_pr_fault == "content_at_bridge":
            pages[next(i for i in pr_rows if not pages[i]["images"])]["images"] = [0]
        elif final_pr_fault == "content_at_last_bridge":
            pages[pr_rows[-1]]["images"] = [0]
        elif final_pr_fault == "wrong_end":
            if reader_layout == "direct_first_final_pr_bridge_secondary_end":
                pages[-2]["end_numbers"] = ["1"]
            else:
                pages[next(i for i, row in enumerate(pages) if row.get("end_numbers") == ["1", "2"])]["end_numbers"] = ["2", "1"]
        elif final_pr_fault == "extra_slide":
            pages.append({"images": []})
        elif final_pr_fault == "secondary_extra":
            pages[-1]["trailing"] = True
        elif final_pr_fault == "extra_pr_pair":
            pages.insert(pr_rows[-1], {"images": [], "pr_numbers": ["1", "2"]})
        if reader_layout in {
            "direct_first_final_pr_bridge_with_recommendation", "paired_first_final_pr_bridge",
        }:
            if final_pr_fault == "final_pair":
                pages[pr_rows[0]]["images"].append(0)
            elif final_pr_fault == "first_singleton":
                pages[0]["images"] = [0]
            elif final_pr_fault == "unobserved_recommendation":
                pages.append({"images": [], "trailing": True})
        if content_first_bridge or content_first_pr_pair:
            if final_pr_fault == "first_end_missing":
                pages[0]["end_numbers"] = []
            elif final_pr_fault == "first_end_wrong_owner":
                pages[1]["end_numbers"] = pages[0].pop("end_numbers")
            elif final_pr_fault == "secondary_missing":
                pages[-1]["trailing"] = False
            elif final_pr_fault == "final_pair":
                pages[pr_rows[0]]["images"].append(0)
        if reader_layout in {"beginning_end_pr_pair_bridge", "beginning_end_final_pr_pair_recommendation"}:
            if final_pr_fault == "secondary_missing":
                pages[-1]["trailing"] = False
            elif final_pr_fault == "secondary_duplicate":
                pages[-1]["trailing_count"] = 2
            elif final_pr_fault == "secondary_wrong_number":
                pages[-1]["secondary_number"] = 'data-n="1"'
            elif final_pr_fault == "secondary_outside":
                pages[-1]["secondary_left"] = 800
        if final_pr_pair_with_recommendation and final_pr_fault == "secondary_zero_height":
            pages[-1]["secondary_height"] = 0
        if reader_layout == "direct_first_final_pr_bridge_secondary_end":
            if final_pr_fault == "secondary_missing":
                pages[-1]["trailing"] = False
            elif final_pr_fault == "secondary_duplicate":
                pages[-1]["trailing_count"] = 2
            elif final_pr_fault == "secondary_wrong_owner":
                pages[-1]["trailing"] = False
                pages[-2]["trailing"] = True
            elif final_pr_fault == "secondary_wrong_number":
                pages[-1]["secondary_number"] = 'data-n="1"'
            elif final_pr_fault == "secondary_outside":
                pages[-1]["secondary_left"] = 800
            elif final_pr_fault == "final_missing":
                pages[-3]["images"] = []
            elif final_pr_fault == "final_pair":
                pages[-3]["images"].append(0)
            elif final_pr_fault == "duplicate_main":
                pages[-2]["end_numbers"] = ["2", "2"]
    elif reader_layout in {"direct_first_paired_end", "direct_first_single_page", "direct_first_paired_end_no_recommendation", "paired_first_paired_end"}:
        paired_first = reader_layout == "paired_first_paired_end"
        pages = [] if paired_first else [{"images": [0]}]
        pages.extend({"images": [i, i + 1]} for i in range(0 if paired_first else 1, len(images), 2))
        pages.append({"images": [], "end_numbers": ["1", "2"] if include_end else []})
        if reader_layout not in {"direct_first_paired_end_no_recommendation", "paired_first_paired_end"}:
            pages.append({"images": [], "trailing": True})
        if final_pr_fault == "content_at_end":
            pages[-2]["images"] = [0]
        elif final_pr_fault == "secondary_missing":
            pages[-1]["trailing"] = False
        elif final_pr_fault == "secondary_duplicate":
            pages[-1]["trailing_count"] = 2
        elif final_pr_fault == "secondary_outside":
            pages[-1]["secondary_left"] = 800
        elif final_pr_fault == "content_at_second_end":
            pages[-1]["images"] = [0]
        elif final_pr_fault == "final_singleton":
            pages[-3]["images"] = [len(images) - 1]
        elif final_pr_fault == "extra_after_end":
            pages.append({"images": []})
    elif reader_layout in {"direct_first_double_end", "direct_first_single_page_double_end"}:
        if not images or len(images) % 2 != 1:
            raise ValueError("direct-first double END requires a first singleton and optional pairs")
        pages = [{"images": [0]}]
        pages.extend({"images": [i, i + 1]} for i in range(1, len(images), 2))
        pages.extend([
            {"images": [], "end_numbers": ["1", "2"] if include_end else []},
            {"images": [], "end_numbers": ["1", "2"] if include_end else []},
        ])
        if final_pr_fault == "second_end_missing":
            pages[-1]["end_numbers"] = []
        elif final_pr_fault == "second_end_wrong_number":
            pages[-1]["end_numbers"] = ["2", "1"]
        elif final_pr_fault == "content_at_end":
            pages[-2]["images"] = [0]
        elif final_pr_fault == "content_at_second_end":
            pages[-1]["images"] = [0]
        elif final_pr_fault == "final_singleton":
            pages[-3]["images"] = [len(images) - 1]
        elif final_pr_fault == "extra_after_end":
            pages.append({"images": []})
    elif reader_layout in {"paired_first_pr_end", "direct_first_pr_end", "direct_first_pr_secondary_end", "paired_first_pr_secondary_end"}:
        direct_first = reader_layout.startswith("direct_first_")
        if len(images) < (1 if direct_first else 2) or len(images) % 2 != int(direct_first):
            raise ValueError("paired-first PR/END requires paired content")
        pages = [{"images": [0]}] if direct_first else []
        pages.extend({"images": [i, i + 1]} for i in range(int(direct_first), len(images), 2))
        pages.extend([
            {"images": [], "final_pr": True, "end_numbers": ["2"]},
            {"images": [], "end_numbers": ["1", "2"]},
        ])
        if reader_layout in {"direct_first_pr_secondary_end", "paired_first_pr_secondary_end"}:
            pages[-1] = {"images": [], "trailing": True}
            if final_pr_fault == "secondary_wrong_number":
                pages[-1]["secondary_number"] = 'data-n="1"'
            elif final_pr_fault == "secondary_outside":
                pages[-1]["secondary_left"] = 800
        if final_pr_fault == "content_at_bridge":
            pages[-2]["images"] = [0]
        elif final_pr_fault == "content_at_end":
            pages[-1]["images"] = [0]
        elif final_pr_fault == "bridge_end_missing":
            pages[-2]["end_numbers"] = []
        elif final_pr_fault == "bridge_end_wrong_number":
            pages[-2]["end_numbers"] = ["1"]
        elif final_pr_fault == "first_singleton":
            pages[0]["images"] = [0]
        elif final_pr_fault == "extra_after_end":
            pages.append({"images": []})
        elif final_pr_fault == "secondary_missing":
            pages[-1]["trailing"] = False
        elif final_pr_fault == "secondary_duplicate":
            pages[-1]["trailing_count"] = 2
        elif final_pr_fault == "secondary_wrong_owner":
            pages[-1]["trailing"] = False
            pages[-2]["trailing"] = True
        elif final_pr_fault == "final_singleton":
            pages[-3]["images"] = [len(images) - 1]
        if bridge_recommendation:
            pages.append({"images": [], "trailing": final_pr_fault != "secondary_missing"})
            if final_pr_fault == "secondary_wrong_number":
                pages[-1]["secondary_number"] = 'data-n="1"'
    elif reader_layout == "beginning_pr":
        if len(images) < 2 or len(images) % 2:
            raise ValueError("beginning PR fixture requires nonempty paired content")
        pages = [{"images": [], "beginning_pr": True}]
        pages.extend(
            {"images": [index, index + 1]}
            for index in range(0, len(images), 2)
        )
        pages.extend(
            [
                {"images": [], "end_numbers": ["1", "2"] if include_end else []},
                {"images": [], "trailing": True},
            ]
        )
    elif reader_layout == "beginning_pr_final_pr":
        if len(images) < 3 or len(images) % 2 != 1:
            raise ValueError("beginning/final PR fixture requires paired spreads and one final page")
        pages = [{"images": [], "beginning_pr": True}]
        pages.extend(
            {"images": [index, index + 1]}
            for index in range(0, len(images) - 1, 2)
        )
        pages.extend(
            [
                {"images": [len(images) - 1], "final_pr": True},
                {"images": [], "end_numbers": ["1", "2"] if include_end else []},
                {"images": [], "trailing": True},
            ]
        )
        if final_pr_fault == "final_slot_missing":
            pages[-3]["images"] = []
        elif final_pr_fault in {"secondary_missing", "secondary_duplicate", "secondary_wrong_owner"}:
            if final_pr_fault == "secondary_missing":
                pages[-1]["trailing"] = False
            elif final_pr_fault == "secondary_duplicate":
                pages[-1]["trailing_count"] = 2
            else:
                pages[-1]["trailing"] = False
                pages[-2]["trailing"] = True
        elif final_pr_fault == "content_at_recommendation":
            pages[-1]["images"] = [len(images)]
        elif final_pr_fault == "extra_after_recommendation":
            pages.append({"images": []})
    elif reader_layout in {"content_first_final_pr", "direct_first_final_pr", "direct_first_final_pr_no_recommendation"}:
        if len(images) < 4 or len(images) % 2 != 0:
            raise ValueError("content-first final PR fixture requires a first/final page and paired middle")
        pages = [{"images": [0]}]
        pages.extend(
            {"images": [index, index + 1]}
            for index in range(1, len(images) - 1, 2)
        )
        pages.extend(
            [
                {"images": [len(images) - 1], "final_pr": True},
                {"images": [], "end_numbers": ["1", "2"] if include_end else []},
                {"images": [], "trailing": True},
            ]
        )
        if final_pr_fault == "final_slot_missing":
            pages[-3]["images"] = []
        elif final_pr_fault in {"secondary_missing", "secondary_duplicate", "secondary_wrong_owner"}:
            if final_pr_fault == "secondary_missing":
                pages[-1]["trailing"] = False
            elif final_pr_fault == "secondary_duplicate":
                pages[-1]["trailing_count"] = 2
            else:
                pages[-1]["trailing"] = False
                pages[-2]["trailing"] = True
        elif final_pr_fault == "content_at_recommendation":
            pages[-1]["images"] = [len(images)]
        elif final_pr_fault == "extra_after_recommendation":
            pages.append({"images": []})
        elif final_pr_fault == "secondary_outside":
            pages[-1]["secondary_left"] = 10000
        if reader_layout == "direct_first_final_pr_no_recommendation":
            pages.pop()
            if final_pr_fault == "content_at_end":
                pages[-1]["images"] = [0]
            elif final_pr_fault == "missing_end":
                pages[-1]["end_numbers"] = []
            elif final_pr_fault == "wrong_end":
                pages[-1]["end_numbers"] = ["2", "1"]
            elif final_pr_fault == "extra_after_end":
                pages.append({"images": []})
    elif reader_layout in {
        "mixed_final",
        "mixed_final_with_recommendation",
        "direct_first_mixed_final",
        "direct_first_mixed_final_with_recommendation",
        "paired_first_mixed_final",
        "paired_first_mixed_final_with_recommendation",
        "direct_first_secondary_end",
        "paired_first_secondary_end",
        "beginning_pr_mixed_final",
    }:
        mixed_slot_count = len(images) - (
            1 if mixed_fault in {"content_at_end", "content_at_recommendation"} else 0
        )
        if reader_layout.startswith("paired_first_") or reader_layout == "beginning_pr_mixed_final":
            pages = [] if reader_layout.startswith("paired_first_") else [{"images": [], "beginning_pr": True}]
            first_pair_index = 0
        else:
            pages = [{"images": [0]}]
            first_pair_index = 1
        pages.extend(
            {"images": [index, index + 1]}
            for index in range(first_pair_index, mixed_slot_count - 1, 2)
        )
        pages.extend(
            [
                {"images": [mixed_slot_count - 1], "end_numbers": ["2"]},
                {"images": [], "end_numbers": ["1", "2"]},
            ]
        )
        if reader_layout in {"direct_first_secondary_end", "paired_first_secondary_end"}:
            pages[-1] = {"images": [], "trailing": True}
        if reader_layout.endswith("_with_recommendation"):
            pages.append({"images": [], "trailing": True})
        final_page_index = -3 if reader_layout.endswith("with_recommendation") else -2
        end_page_index = final_page_index + 1
        if mixed_fault == "missing_marker":
            pages[final_page_index]["end_numbers"] = []
        elif mixed_fault == "moved_marker":
            pages[final_page_index - 1]["end_numbers"] = ["2"]
            pages[final_page_index]["end_numbers"] = []
        elif mixed_fault == "duplicate_marker":
            pages[final_page_index]["end_numbers"] = ["2", "2"]
        elif mixed_fault == "wrong_marker_n":
            pages[final_page_index]["end_numbers"] = ["1"]
        elif mixed_fault == "content_at_end":
            end_page_index = -2 if reader_layout.endswith("with_recommendation") else -1
            pages[end_page_index]["images"] = [mixed_slot_count]
        elif mixed_fault == "final_slot_missing":
            pages[final_page_index]["images"] = []
        elif mixed_fault == "extra_slide":
            pages.append({"images": []})
        elif mixed_fault == "missing_terminal_pair":
            pages[end_page_index]["end_numbers"] = ["2"]
        elif mixed_fault == "secondary_missing":
            pages[-1]["trailing"] = False
        elif mixed_fault == "secondary_duplicate":
            pages[-1]["trailing_count"] = 2
        elif mixed_fault == "secondary_wrong_owner":
            pages[-1]["trailing"] = False
            pages[-2]["trailing"] = True
        elif mixed_fault == "content_at_recommendation":
            pages[-1]["images"] = [mixed_slot_count]
        elif mixed_fault == "extra_after_recommendation":
            pages.append({"images": []})
        if mixed_fault == "missing_end":
            end_page_index = -2 if reader_layout.endswith("with_recommendation") else -1
            pages[end_page_index - 1]["end_numbers"] = []
            pages[end_page_index]["end_numbers"] = []
    else:
        raise ValueError(f"unknown reader fixture layout: {reader_layout}")
    has_empty_beginning = beginning_secondary_end or reader_layout in {
        "beginning_pr", "beginning_pr_mixed_final", "beginning_pr_final_pr",
    }
    page_markup = []
    for index, page in enumerate(pages):
        active = " is-active" if index == 0 else ""
        canvas_markup = []
        for slot_index, image_index in enumerate(page["images"]):
            if len(page["images"]) == 1:
                left = 350
            else:
                left = 35 if (slot_index == 0) == reverse_spread else 350
            canvas_markup.append(
                f'<div class="_pageCanvasWrapper_k9w27_25" data-type="contents" '
                f'style="position:absolute;left:{left}px;top:30px">'
                f'<canvas class="_root_bx4cr_1" data-image="{image_index}"></canvas></div>'
            )
        marker_markup = "".join(
            '<div class="_endOfBookWrapper_k9w27_34" data-type="end-of-book" '
            f'data-n="{number}" style="position:absolute;left:{marker_index * 42}px;top:0;'
            'width:36px;height:36px"></div>'
            for marker_index, number in enumerate(page.get("end_numbers", []))
        )
        if reader_layout.startswith("direct_first_") and index == 0:
            direct = '<canvas class="_root_bx4cr_1" data-type="contents" data-image="0" style="position:absolute;left:350px;top:30px"></canvas>'
            if beginning_fault == "missing_root":
                canvas_markup = [direct]
            else:
                root_class = "unknown" if beginning_fault == "wrong_class" else "_root_1w5tt_1"
                wrapper = (f'<div class="{root_class}" data-type="beginning" '
                           'style="position:absolute;left:0;top:0;width:700px;height:400px">')
                canvas_markup = [wrapper + direct + '</div>']
                if beginning_fault == "duplicate_root":
                    canvas_markup.append(wrapper + '</div>')
                elif beginning_fault == "duplicate_canvas":
                    canvas_markup.append(direct)
        if reader_layout.startswith("direct_first_") and index == 1 and beginning_fault == "direct_later":
            canvas_markup[0] = canvas_markup[0].replace('data-image="1"', 'data-type="contents" data-image="1"')
        beginning_markup = ""
        if beginning_secondary_end and index == 0:
            marker = ""
            if beginning_fault != "missing_marker":
                number = ' data-n="1"' if beginning_fault == "numbered_marker" else ""
                visibility = "visibility:hidden;" if beginning_fault == "hidden_marker" else ""
                height = 0 if beginning_fault == "zero_height" else 36
                marker = (
                    '<div class="_endOfBook_1w5tt_50" data-type="end-of-book"'
                    f'{number} style="{visibility}width:36px;height:{height}px"></div>'
                )
            beginning_markup = (
                '<div class="_root_1w5tt_1" data-type="beginning" '
                'style="width:700px;height:400px">'
                + ("" if beginning_fault == "outside_root" else marker)
                + "</div>"
            )
            if beginning_fault == "outside_root":
                beginning_markup += marker
        if reader_layout in {"beginning_pr", "beginning_pr_mixed_final", "beginning_pr_final_pr"} and index == 0:
            if beginning_fault not in {"unknown_empty", "missing_root"}:
                pr_markup = ""
                if beginning_fault not in {"missing_pr", "wrong_owner"}:
                    pr_type = "unknown" if beginning_fault == "wrong_type" else "pr"
                    pr_class = (
                        "_endOfBookWrapper_k9w27_34"
                        if beginning_fault == "wrong_class"
                        else "_endOfBook_1w5tt_50"
                    )
                    number = ' data-n="1"' if beginning_fault == "wrong_number" else ""
                    pr_markup = (
                        f'<div class="{pr_class}" data-type="{pr_type}"{number} '
                        'style="position:absolute;left:0;top:0;width:80px;height:400px"></div>'
                    )
                    if beginning_fault == "duplicate_pr":
                        pr_markup += (
                            '<div class="_endOfBook_1w5tt_50" data-type="pr" '
                            'style="position:absolute;left:80px;top:0;width:80px;height:400px"></div>'
                        )
                beginning_markup = (
                    '<div class="_root_1w5tt_1" data-type="beginning" '
                    'style="position:absolute;left:0;top:0;width:700px;height:400px">'
                    + pr_markup
                    + "</div>"
                )
                if beginning_fault == "duplicate_root":
                    beginning_markup += (
                        '<div class="_root_1w5tt_1" data-type="beginning" '
                        'style="position:absolute;left:0;top:0;width:700px;height:400px">'
                        '<div class="_endOfBook_1w5tt_50" data-type="pr" '
                        'style="position:absolute;left:0;top:0;width:80px;height:400px"></div></div>'
                    )
            elif beginning_fault == "missing_root":
                beginning_markup = (
                    '<div class="_endOfBook_1w5tt_50" data-type="pr" '
                    'style="position:absolute;left:0;top:0;width:80px;height:400px"></div>'
                )
        if reader_layout in {"beginning_pr", "beginning_pr_mixed_final", "beginning_pr_final_pr"} and index == 1 and beginning_fault == "wrong_owner":
            beginning_markup += (
                '<div class="_endOfBook_1w5tt_50" data-type="pr" '
                'style="position:absolute;left:0;top:0;width:80px;height:400px"></div>'
            )
        for number in page.get("pr_numbers", []):
            marker_markup += (
                '<div class="_endOfBookWrapper_k9w27_34" data-type="pr" '
                f'data-n="{number}" style="position:absolute;left:0;top:0;width:36px;height:36px"></div>'
            )
        if reader_layout == "content_first_final_pr" and first_pr_fault != "missing":
            first_owner = 1 if first_pr_fault == "wrong_owner" else 0
            if index == first_owner:
                first_class = (
                    "_endOfBook_1w5tt_50"
                    if first_pr_fault == "wrong_class"
                    else "_endOfBookWrapper_k9w27_34"
                )
                first_type = "unknown" if first_pr_fault == "wrong_type" else "pr"
                first_number = "2" if first_pr_fault == "wrong_number" else "1"
                first_markup = (
                    f'<div class="{first_class}" data-type="{first_type}" data-n="{first_number}" '
                    'style="position:absolute;left:0;top:0;width:36px;height:36px"></div>'
                )
                marker_markup += first_markup * (2 if first_pr_fault == "duplicate" else 1)
        if reader_layout.startswith("mixed_final") and index == 0:
            marker_markup += (
                '<div class="_endOfBookWrapper_k9w27_34" data-type="pr" '
                'data-n="1" style="position:absolute;left:0;top:0;width:36px;height:36px"></div>'
            )
        if include_legacy_pr and index == 0:
            marker_markup += (
                '<div class="_endOfBookWrapper_k9w27_34" data-type="pr" data-n="1" '
                'style="position:absolute;left:0;top:0;width:36px;height:36px"></div>'
            )
        if reader_layout in FINAL_PR_KEY_LAYOUTS:
            final_content_index = next(
                (i for i, row in enumerate(pages) if row.get("final_pr")), len(pages) - 3
            )
            owns_final_pr = index == final_content_index
            if final_pr_fault == "final_pr_wrong_owner":
                owns_final_pr = index == final_content_index - 1
            if owns_final_pr and final_pr_fault != "final_pr_missing":
                final_pr_class = (
                    "_endOfBook_1w5tt_50"
                    if final_pr_fault == "final_pr_wrong_class"
                    else "_endOfBookWrapper_k9w27_34"
                )
                final_pr_type = "unknown" if final_pr_fault == "final_pr_wrong_type" else "pr"
                final_pr_number = (
                    ("2" if final_pr_fault == "final_pr_wrong_number" else "1")
                    if reader_layout in {"paired_first_pr_end", "direct_first_pr_end", "direct_first_pr_secondary_end", "paired_first_pr_secondary_end"}
                    else ("1" if final_pr_fault == "final_pr_wrong_number" else "2")
                )
                final_pr_markup = (
                    f'<div class="{final_pr_class}" data-type="{final_pr_type}" '
                    f'data-n="{final_pr_number}" '
                    'style="position:absolute;left:0;top:0;width:36px;height:36px"></div>'
                )
                marker_markup += final_pr_markup
                if final_pr_fault == "final_pr_duplicate":
                    marker_markup += final_pr_markup
        trailing_count = page.get("trailing_count", 1 if page.get("trailing") else 0)
        trailing_markup = (
            '<a href="/detail/other-work">Related work</a>'
            + "".join(
                '<div class="_root_1w5tt_1" data-type="end">'
                '<div class="_endOfBook_1w5tt_50" data-type="end-of-book" '
                f'{page.get("secondary_number", "")} '
                f'style="position:absolute;left:{page.get("secondary_left", 0)}px;top:0;'
                f'width:36px;height:{page.get("secondary_height", 36)}px"></div></div>'
                for _ in range(trailing_count)
            )
            if trailing_count
            else ""
        )
        page_markup.append(
            f'<div class="splide__slide{active}" data-slide="{index}">'
            + "".join(canvas_markup)
            + beginning_markup
            + marker_markup
            + trailing_markup
            + (
                ""
                if has_empty_beginning and index == 0
                else '<div class="_cover_bx4cr_11" data-turn="next"></div>'
            )
            + "</div>"
        )
    episode_heading = f"\u3010{EPISODE_LABEL}\u3011{WORK_TITLE}"
    episode_title = f"{episode_heading}{SITE_SUFFIX}"
    if metadata_fault == "delayed":
        document_title = ""
        og_title = ""
    else:
        document_title = episode_title
        og_title = f"{episode_title} wrong" if metadata_fault == "og_mismatch" else episode_title
    heading_markup = (
        ""
        if metadata_fault in {"missing_heading", "delayed"}
        else f"<h1>{episode_heading}</h1>"
    )
    dialog_markup = (
        '<div role="dialog" style="position:fixed;inset:0;z-index:100">access</div>'
        if metadata_fault == "dialog"
        else ""
    )
    is_mixed_layout = "mixed_final" in reader_layout or reader_layout in {
        "direct_first_secondary_end", "paired_first_secondary_end",
    }
    mixed_end_index = len(pages) - (2 if reader_layout.endswith("with_recommendation") else 1)
    mixed_final_content_index = mixed_end_index - 1
    final_pr_content_index = next(
        (i for i, row in enumerate(pages) if row.get("final_pr")), len(pages) - 3
    )
    final_pr_mutation_script = (
        "const originalArrayBuffer = Blob.prototype.arrayBuffer; let changedFinalPr = false; "
        "Blob.prototype.arrayBuffer = async function(...args) { "
        "const active = document.querySelector('.splide__slide.is-active'); "
        "const marker = active?.querySelector('div[data-type=pr][data-n=\\\"2\\\"]'); "
        "if (marker && !changedFinalPr) { changedFinalPr = true; marker.style.left = '4px'; } "
        "return Reflect.apply(originalArrayBuffer, this, args); };"
        if final_pr_mutate_during_capture
        else ""
    )
    if reader_layout in {"paired_first_pr_end", "direct_first_pr_end", "direct_first_pr_secondary_end", "paired_first_pr_secondary_end"} and final_pr_mutate_during_capture:
        final_pr_mutation_script = final_pr_mutation_script.replace(
            "const marker = active?.querySelector('div[data-type=pr][data-n=\\\"2\\\"]');",
            "const marker = document.querySelector('div[data-type=pr]');",
        )
    sequence_indexes = [i for i, row in enumerate(pages) if row.get("pr_numbers")]
    sequence_script = ""
    if two_pr_bridges or "pr_pair" in reader_layout or reader_layout in {
        "direct_first_final_pr_bridge_no_recommendation",
        "direct_first_final_pr_bridge_with_recommendation", "paired_first_final_pr_bridge",
        "direct_first_final_pr_bridge_secondary_end", "content_first_final_pr_bridge",
        "content_first_final_pr_bridge_no_recommendation", "beginning_end_final_pr_bridge",
    }:
        sequence_script = f"""
        document.addEventListener('keydown', event => {{
          if (event.key !== 'ArrowLeft' || event.__kadocomiEntryHandled) return;
          const index = slides.findIndex(slide => slide.classList.contains('is-active'));
          if (!{json.dumps(sequence_indexes)}.includes(index)) return;
          window.__sequenceKeyCounts ??= {{}};
          window.__sequenceKeyCounts[index] = (window.__sequenceKeyCounts[index] || 0) + 1;
          const fault = {json.dumps(final_pr_fault)};
          const stage = {json.dumps(sequence_indexes)}.indexOf(index);
          if ((fault === 'first_none' && stage === 0) || (fault === 'second_none' && stage === 1) ||
              (fault === 'third_none' && stage === 2)) return;
          const skip = (fault === 'first_skip' && stage === 0) || (fault === 'second_skip' && stage === 1) ||
            (fault === 'third_skip' && stage === 2);
          slides[index].classList.remove('is-active');
          slides[(index + (skip ? 2 : 1)) % slides.length].classList.add('is-active');
        }});
        """
    delayed_metadata_script = (
        f"setTimeout(() => {{ document.title = {json.dumps(episode_title)}; "
        "document.querySelector('meta[property=\\\"og:title\\\"]')?.setAttribute('content', "
        f"{json.dumps(episode_title)}); const h1 = document.createElement('h1'); "
        f"h1.textContent = {json.dumps(episode_heading)}; document.body.prepend(h1); }}, 300);"
        if metadata_fault == "delayed"
        else ""
    )
    return f"""<!doctype html><html><head><meta charset="utf-8">
      <title>{document_title}</title><meta property="og:title" content="{og_title}">
      <style>
        body {{ margin:0; }}
        ._mainScreen_191o7_1 {{ position:relative;width:800px;height:600px; }}
        .splide._root_1542n_1 {{ position:absolute;left:40px;top:40px;width:700px;height:400px;direction:{computed_direction}; }}
        .splide__slide {{ position:absolute;left:0;top:0;width:700px;height:400px;visibility:hidden; }}
        .splide__slide.is-active {{ visibility:visible;z-index:2; }}
        ._root_bx4cr_1 {{ width:16px;height:12px; }}
        ._cover_bx4cr_11 {{ position:absolute;left:0;top:0;width:80px;height:100%;z-index:5; }}
      </style></head><body>
      {heading_markup}{dialog_markup}<div class="_mainScreen_191o7_1">
        <div class="splide _root_1542n_1 splide--rtl">{''.join(page_markup)}</div>
      </div>
      <script>
        const imageBytes = {json.dumps(image_data)};
        const root = document.querySelector('.splide._root_1542n_1');
        const slides = [...root.querySelectorAll('.splide__slide')];
        for (const canvas of root.querySelectorAll('canvas._root_bx4cr_1')) {{
          const bytes = Uint8Array.from(atob(imageBytes[Number(canvas.dataset.image)]), c => c.charCodeAt(0));
          const blob = new Blob([bytes], {{type:'image/webp'}});
          const url = URL.createObjectURL(blob);
          const image = new Image();
          image.onload = () => {{
            canvas.width = image.naturalWidth;
            canvas.height = image.naturalHeight;
            canvas.getContext('2d').drawImage(image, 0, 0);
          }};
          image.src = url;
        }}
        root.addEventListener('click', event => {{
          if (!event.target.closest('._cover_bx4cr_11')) return;
          const index = slides.findIndex(slide => slide.classList.contains('is-active'));
          if ({str(two_pr_bridges).lower()} && {json.dumps(sequence_indexes)}.includes(index)) return;
          if ({str(single_pr_pair_bridge and final_pr_fault == 'skip_bridge').lower()} &&
              index === {len(pages) - 4}) {{
            slides[index].classList.remove('is-active');
            slides[index + 2].classList.add('is-active');
          }} else if ({str(skip_to_end).lower()} && index === 0) {{
            slides[index].classList.remove('is-active');
            slides[{2 if reader_layout == 'paired' else mixed_end_index}].classList.add('is-active');
          }} else if (({str(is_mixed_layout).lower()} && index === {mixed_final_content_index}) ||
                     ({str(reader_layout in {'beginning_pr_final_pr', 'content_first_final_pr', 'paired_first_double_end', 'paired_first_final_pr', 'paired_first_final_pr_no_recommendation', 'paired_first_pr_end', 'direct_first_final_pr', 'direct_first_final_pr_no_recommendation', 'direct_first_pr_end', 'direct_first_pr_secondary_end', 'paired_first_pr_secondary_end'}).lower()} && index === {final_pr_content_index})) {{
            return;
          }} else if (index >= 0 && index + 1 < slides.length) {{
            slides[index].classList.remove('is-active');
            slides[index + 1].classList.add('is-active');
          }}
        }});
        if ({str(reader_layout.startswith('direct_first_') or has_empty_beginning).lower()}) {{
          document.addEventListener('keydown', event => {{
            if (event.key !== 'ArrowLeft') return;
            const index = slides.findIndex(slide => slide.classList.contains('is-active'));
            if (index !== 0) return;
            event.__kadocomiEntryHandled = true;
            window.__beginningKeyCount = (window.__beginningKeyCount || 0) + 1;
            const behavior = {json.dumps(beginning_key_behavior)};
            if (behavior === 'advance') {{
              slides[0].classList.remove('is-active');
              slides[1].classList.add('is-active');
            }} else if (behavior === 'skip') {{
              slides[0].classList.remove('is-active');
              slides[2].classList.add('is-active');
            }} else if (behavior === 'end') {{
              slides[0].classList.remove('is-active');
              slides[slides.length - 1].classList.add('is-active');
            }} else if (behavior === 'inventory_change') {{
              slides[0].querySelector('div[data-type="beginning"]')?.remove();
              slides[0].classList.remove('is-active');
              slides[1].classList.add('is-active');
            }}
          }});
        }}
        if ({str(is_mixed_layout).lower()}) {{
          document.addEventListener('keydown', event => {{
            if (event.key !== 'ArrowLeft') return;
            const index = slides.findIndex(slide => slide.classList.contains('is-active'));
            if (index !== {mixed_final_content_index}) return;
            const behavior = {json.dumps(mixed_key_behavior)};
            if (behavior === 'advance') {{
              slides[index].classList.remove('is-active');
              slides[{mixed_end_index}].classList.add('is-active');
            }} else if (behavior === 'skip') {{
              slides[index].classList.remove('is-active');
              slides[0].classList.add('is-active');
            }}
          }});
        }}
        if ({str(reader_layout in FINAL_PR_KEY_LAYOUTS).lower()}) {{
          document.addEventListener('keydown', event => {{
            if (event.key !== 'ArrowLeft' || event.__kadocomiEntryHandled) return;
            const index = slides.findIndex(slide => slide.classList.contains('is-active'));
            if (index !== {final_pr_content_index}) return;
            window.__finalPrKeyCount = (window.__finalPrKeyCount || 0) + 1;
            const behavior = {json.dumps(final_pr_key_behavior)};
            if (behavior === 'advance') {{
              slides[index].classList.remove('is-active');
              slides[index + 1].classList.add('is-active');
            }} else if (behavior === 'skip') {{
              slides[index].classList.remove('is-active');
              slides[{"(index + 2) % slides.length" if reader_layout in {"direct_first_final_pr_no_recommendation", "direct_first_pr_secondary_end", "paired_first_pr_secondary_end", "paired_first_final_pr_no_recommendation"} else "index + 2"}].classList.add('is-active');
            }}
          }});
        }}
        {sequence_script}
        {final_pr_mutation_script}
        {delayed_metadata_script}
      </script></body></html>"""


def _native_capture_html(
    webp_b64: str, *, fault: str | None = None, legacy_pr: bool = False
) -> str:
    transform = "context.setTransform(1,0,0,1,1,0);" if fault == "transform" else ""
    delay_array_buffer = (
        "const originalArrayBuffer = blob.arrayBuffer.bind(blob);"
        "blob.arrayBuffer = async () => { await new Promise(resolve => setTimeout(resolve, 10));"
        "context.fillRect(0,0,1,1); return originalArrayBuffer(); };"
        if fault == "mutate"
        else "const originalArrayBuffer = blob.arrayBuffer.bind(blob);"
        "blob.arrayBuffer = async () => { await new Promise(resolve => setTimeout(resolve, 10));"
        "const pr = document.querySelector('[data-type=pr]');"
        "pr.style.width = '64px'; pr.style.backgroundColor = 'rgb(1,2,3)';"
        "pr.setAttribute('data-n', '9'); return originalArrayBuffer(); };"
        if fault == "unused_pr_mutate"
        else ""
    )
    pr_markup = (
        '<div class="_endOfBookWrapper_k9w27_34" data-type="pr" data-n="1" '
        'style="position:absolute;left:0;top:0;width:36px;height:36px"></div>'
        if legacy_pr
        else ""
    )
    return f"""<!doctype html><html><body>
      <div class="_mainScreen_191o7_1"><div class="splide _root_1542n_1 splide--rtl">
        <div class="splide__slide is-active"><div class="_pageCanvasWrapper_k9w27_25" data-type="contents"><canvas class="_root_bx4cr_1"></canvas></div>{pr_markup}</div>
        <div class="splide__slide"><div class="_endOfBookWrapper_k9w27_34" data-type="end-of-book" data-n="1"></div><div class="_endOfBookWrapper_k9w27_34" data-type="end-of-book" data-n="2"></div></div>
      </div></div><script>
        const bytes = Uint8Array.from(atob({json.dumps(webp_b64)}), c => c.charCodeAt(0));
        const blob = new Blob([bytes], {{type:'image/webp'}});
        const url = URL.createObjectURL(blob);
        const canvas = document.querySelector('._pageCanvasWrapper_k9w27_25[data-type="contents"] canvas._root_bx4cr_1');
        const context = canvas.getContext('2d');
        const image = new Image();
        {delay_array_buffer}
        image.onload = () => {{ canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
          {transform}context.drawImage(image,0,0); }};
        image.src=url;
        window.__testSourceBlob = blob;
        window.__testSourceUrl = url;
        window.__testCanvas = canvas;
        window.__testContext = context;
      </script></body></html>"""


def _reader_build_html(html: str, reader_build: str) -> str:
    if reader_build == "legacy":
        return html
    assert reader_build in {"20261118", "20261220"}
    # Observed public-reader classes; the synthetic sources remain unchanged.
    for old, new in (
        ("_mainScreen_191o7_1", "_mainScreen_1omf6_1"),
        ("_root_1542n_1", "_root_uhrbw_1"),
        ("_root_bx4cr_1", "_root_1ncjq_21"),
        ("_cover_bx4cr_11", "_cover_1ncjq_33"),
        ("_root_1w5tt_1", "_root_1iarr_1"),
        ("_endOfBook_1w5tt_50", "_endOfBook_1iarr_51"),
    ):
        html = html.replace(old, new)
    if reader_build == "20261220":
        html = html.replace("_root_1ncjq_21", "_root_122tk_21")
        html = html.replace("_cover_1ncjq_33", "_cover_122tk_33")
    return html


async def _install_reader_routes(
    page: Page,
    images: list[bytes],
    *,
    listed_episode_id: str = EPISODE_ID,
    deadline: str = "2099/10/14 11:00",
    client_navigate_foreign_episode: bool = False,
    include_end: bool = True,
    reverse_spread: bool = False,
    skip_to_end: bool = False,
    computed_direction: str = "ltr",
    reader_layout: str = "paired",
    reader_build: str = "legacy",
    mixed_fault: str | None = None,
    mixed_key_behavior: str = "advance",
    beginning_fault: str | None = None,
    beginning_key_behavior: str = "advance",
    first_pr_fault: str | None = None,
    final_pr_fault: str | None = None,
    final_pr_key_behavior: str = "advance",
    final_pr_mutate_during_capture: bool = False,
    include_legacy_pr: bool = False,
    metadata_fault: str | None = None,
    episode_status: int = 200,
    http_error_with_viewer: bool = False,
    nonrender: bool = False,
) -> None:
    listing = _listing_html(episode_id=listed_episode_id, deadline=deadline)
    viewer = _reader_html(
        images,
        include_end=include_end,
        reverse_spread=reverse_spread,
        skip_to_end=skip_to_end,
        computed_direction=computed_direction,
        reader_layout=reader_layout,
        mixed_fault=mixed_fault,
        mixed_key_behavior=mixed_key_behavior,
        beginning_fault=beginning_fault,
        beginning_key_behavior=beginning_key_behavior,
        first_pr_fault=first_pr_fault,
        final_pr_fault=final_pr_fault,
        final_pr_key_behavior=final_pr_key_behavior,
        final_pr_mutate_during_capture=final_pr_mutate_during_capture,
        include_legacy_pr=include_legacy_pr,
        metadata_fault=metadata_fault,
    )
    viewer = _reader_build_html(viewer, reader_build)

    async def fulfill(route) -> None:
        path = urlsplit(route.request.url).path
        if path == f"/detail/{WORK_ID}":
            await route.fulfill(status=200, body=listing, content_type="text/html; charset=utf-8")
        elif path == f"/detail/{WORK_ID}/episodes/{EPISODE_ID}":
            if client_navigate_foreign_episode:
                foreign_url = f"{WORK_URL}/episodes/KC_0049150000400012_E"
                await route.fulfill(
                    status=200,
                    body=(
                        "<!doctype html><html><body><script>"
                        f"location.replace({json.dumps(foreign_url)});"
                        "</script></body></html>"
                    ),
                    content_type="text/html; charset=utf-8",
                )
                return
            if episode_status != 200 and not http_error_with_viewer:
                await route.fulfill(status=episode_status, body="unavailable")
                return
            if nonrender:
                episode_heading = f"\u3010{EPISODE_LABEL}\u3011{WORK_TITLE}"
                episode_title = f"{episode_heading}{SITE_SUFFIX}"
                body = (
                    "<!doctype html><html><head><title>"
                    + episode_title
                    + '</title><meta property="og:title" content="'
                    + episode_title
                    + '"></head><body><h1>'
                    + episode_heading
                    + "</h1></body></html>"
                )
                await route.fulfill(status=200, body=body, content_type="text/html; charset=utf-8")
                return
            await route.fulfill(
                status=episode_status,
                body=viewer,
                content_type="text/html; charset=utf-8",
            )
        elif path.startswith(f"/detail/{WORK_ID}/episodes/"):
            await route.fulfill(status=200, body=viewer, content_type="text/html; charset=utf-8")
        else:
            await route.fulfill(status=404, body="not found")

    await page.route("https://comic-walker.com/**", fulfill)


def _wait_for_foreign_client_navigation(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    """Synchronize the client-navigation fixture and return goto's original 200 response."""
    original_goto = page.goto
    initial_responses = []
    foreign_url = f"{WORK_URL}/episodes/KC_0049150000400012_E"

    def record_initial_response(response) -> None:
        request = response.request
        if (
            request.is_navigation_request()
            and request.resource_type == "document"
            and request.frame == page.main_frame
            and response.url == EPISODE_URL
        ):
            initial_responses.append(response)

    page.on("response", record_initial_response)

    async def goto_and_wait_for_foreign(url: str, *args, **kwargs):
        response = await original_goto(url, *args, **kwargs)
        if url == EPISODE_URL:
            await page.wait_for_url(
                foreign_url,
                wait_until="domcontentloaded",
                timeout=5_000,
            )
            await page.wait_for_load_state("domcontentloaded", timeout=5_000)
            if not initial_responses:
                raise AssertionError("the synthetic initial HTTP 200 response was not observed")
            response = initial_responses[0]
        return response

    monkeypatch.setattr(page, "goto", goto_and_wait_for_foreign)


def _watch_main_document_requests(page: Page) -> list[str]:
    urls: list[str] = []

    def record(request) -> None:
        if (
            request.is_navigation_request()
            and request.resource_type == "document"
            and request.frame == page.main_frame
        ):
            urls.append(request.url)

    page.on("request", record)
    return urls


async def _run_native_capture_fixture(
    page: Page,
    webp: bytes,
    *,
    fault: str | None = None,
    legacy_pr: bool = False,
    direct_first: bool = False,
    reader_build: str = "legacy",
):
    await page.add_init_script(NATIVE_OBSERVER_INIT_SCRIPT)
    url = "https://kadocomi-native-fixture.test/reader"
    html = _native_capture_html(
        base64.b64encode(webp).decode("ascii"), fault=fault, legacy_pr=legacy_pr
    )
    if direct_first:
        html = html.replace(
            '<div class="_pageCanvasWrapper_k9w27_25" data-type="contents"><canvas class="_root_bx4cr_1"></canvas></div>',
            '<canvas class="_root_bx4cr_1" data-type="contents"></canvas>',
        ).replace(
            "document.querySelector('._pageCanvasWrapper_k9w27_25[data-type=\"contents\"] canvas._root_bx4cr_1')",
            "document.querySelector('canvas._root_bx4cr_1')",
        )
    html = _reader_build_html(html, reader_build)

    async def fulfill(route) -> None:
        await route.fulfill(status=200, body=html, content_type="text/html; charset=utf-8")

    await page.route(url, fulfill)
    await page.goto(url, wait_until="domcontentloaded")
    await page.wait_for_function(
        "window.__kadocomiNativeCaptureV1?.snapshot()?.slideRows?.[0]?.contentCanvases?.[0]?.last?.complete === true"
    )
    snapshot = await page.evaluate("window.__kadocomiNativeCaptureV1.snapshot()")
    slot = snapshot["slideRows"][0]["contentSlots"][0]
    return slot


@pytest.mark.parametrize(
    "fault", [None, "wrong_blob", "mutate", "transform", "unused_pr_mutate"]
)
@pytest.mark.parametrize("direct_first", [False, True])
@pytest.mark.parametrize("reader_build", ["legacy", "20261118", "20261220"])
async def test_kadocomi_native_capture_requires_source_mapping_and_stable_full_frame(
    browser_page: Page, fault: str | None, direct_first: bool, reader_build: str
) -> None:
    original = _webp((30, 90, 150, 177))
    wrong = _webp((190, 20, 30, 255))
    slot = await _run_native_capture_fixture(
        browser_page,
        original,
        fault=fault,
        legacy_pr=fault == "unused_pr_mutate",
        direct_first=direct_first,
        reader_build=reader_build,
    )
    if fault == "wrong_blob":
        await browser_page.evaluate(
            """wrong => {
              const entry = window.__kadocomiNativeCaptureV1.blobs.get(window.__testSourceUrl);
              entry.blob = new Blob([Uint8Array.from(atob(wrong), c => c.charCodeAt(0))], {type:'image/webp'});
              entry.size = entry.blob.size;
            }""",
            base64.b64encode(wrong).decode("ascii"),
        )
    draw_reference = await browser_page.evaluate(
        """() => {
          const last = window.__kadocomiNativeCaptureV1.draws.get(window.__testCanvas).last;
          return {sourceIsImage:last.sourceIsImage, hasImageReference:Object.hasOwn(last, 'image')};
        }"""
    )
    assert draw_reference == {"sourceIsImage": True, "hasImageReference": False}
    if fault is None:
        await browser_page.evaluate("""() => {
          const getContext = HTMLCanvasElement.prototype.getContext;
          HTMLCanvasElement.prototype.getContext = function(...args) {
            const context = Reflect.apply(getContext, this, args);
            if (!this.isConnected && args[0] === '2d') {
              window.__scratchContextAttributes = context.getContextAttributes();
            }
            return context;
          };
        }""")
    raw = await browser_page.evaluate(
        NATIVE_CAPTURE_SCRIPT,
        {
            "expectedSlots": [slot],
            "maxBytes": 4 * 1024 * 1024,
            "maxPixels": 20_000_000,
            "maxTotalPixels": 8_000_000,
        },
    )

    if fault in {None, "unused_pr_mutate"}:
        assert raw["ok"] is True
        assert base64.b64decode(raw["captures"][0]["data"]) == original
        assert raw["captures"][0]["mimeType"] == "image/webp"
        if fault is None:
            assert await browser_page.evaluate("window.__scratchContextAttributes") == await browser_page.evaluate(
                "window.__testContext.getContextAttributes()"
            )
    else:
        assert raw["ok"] is False
        assert raw["reason"] in {
            "pixel_mismatch_or_canvas_changed",
            "draw_state_unsupported",
            "canvas_mutated_after_image_draw",
            "canvas_or_draw_changed",
            "canvas_changed_after_async_read",
        }


@pytest.mark.parametrize(
    "fault",
    ["duplicate_screen", "duplicate_root", "unknown_screen", "unknown_root",
     "unknown_canvas", "unknown_beginning"],
)
@pytest.mark.parametrize("reader_build", ["20261118", "20261220"])
async def test_kadocomi_updated_reader_rejects_unknown_or_ambiguous_dom(
    browser_page: Page, fault: str, reader_build: str
) -> None:
    await _install_reader_routes(
        browser_page, _fixture_images(6),
        reader_layout="direct_first_final_pr_no_recommendation", reader_build=reader_build,
    )
    adapter = KadocomiAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.goto(adapter.resolve_initial_navigation_url(EPISODE_URL))
    await adapter.initialize(browser_page)
    await browser_page.evaluate(
        """fault => {
          const screen = document.querySelector('._mainScreen_1omf6_1');
          const root = screen.querySelector('.splide._root_uhrbw_1');
          if (fault === 'duplicate_screen') {
            const extra = document.createElement('div');
            extra.className = '_mainScreen_191o7_1';
            document.body.appendChild(extra);
          } else if (fault === 'duplicate_root') {
            const extra = document.createElement('div');
            extra.className = 'splide _root_1542n_1';
            screen.appendChild(extra);
          } else if (fault === 'unknown_screen') screen.className = '_mainScreen_unknown_1';
          else if (fault === 'unknown_root') root.classList.replace('_root_uhrbw_1', '_root_unknown_1');
          else if (fault === 'unknown_canvas') {
            root.querySelector('canvas').className = '_root_unknown_1';
          } else root.querySelector('[data-type="beginning"]').className = '_root_unknown_1';
        }""",
        fault,
    )
    with pytest.raises(UnknownPageStateError):
        adapter._validate_inventory(await adapter._snapshot(browser_page))


@pytest.mark.parametrize(
    ("computed_direction", "reader_build"),
    [("ltr", "legacy"), ("rtl", "legacy"), ("rtl", "20261118"), ("rtl", "20261220")],
)
@pytest.mark.parametrize(
    "reader_layout", [
        "paired",
        "mixed_final",
        "mixed_final_with_recommendation",
        "beginning_pr",
        "beginning_pr_mixed_final",
        "beginning_pr_final_pr",
        "content_first_final_pr",
        "paired_first_double_end",
        "paired_first_final_pr",
        "paired_first_final_pr_no_recommendation",
        "paired_first_pr_end",
        "direct_first_final_pr",
        "direct_first_final_pr_no_recommendation",
        "direct_first_pr_end",
        "direct_first_pr_secondary_end",
        "paired_first_pr_secondary_end",
        "direct_first_double_end",
        "direct_first_mixed_final",
        "direct_first_mixed_final_with_recommendation",
        "paired_first_mixed_final",
        "direct_first_paired_end",
        "direct_first_single_page",
        "direct_first_paired_end_no_recommendation",
        "paired_first_paired_end",
        "direct_first_secondary_end",
        "paired_first_secondary_end",
        "direct_first_final_pr_bridge_secondary_end",
        "content_first_final_pr_bridge",
        "content_first_final_pr_bridge_no_recommendation",
        "beginning_end_final_pr_bridge",
        "content_first_pr_pair_bridge",
        "beginning_end_pr_pair_bridge",
        "content_first_pr_pair_end_bridge",
        "direct_first_pr_pair_double_end",
        "direct_first_pr_pair_recommendation",
        "direct_first_pr_pair_bridge",
        "direct_first_pr_pair_bridge_single",
        "direct_first_pr_pair_bridge_with_recommendation",
        "paired_first_pr_pair_bridge",
        *DECEMBER_SHORT_AND_PR_LAYOUTS,
    ]
)
async def test_kadocomi_runner_captures_right_to_left_spread_and_requires_explicit_end(
    browser_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    computed_direction: str,
    reader_build: str,
    reader_layout: str,
) -> None:
    from screenshot_crawler.site_adapters.kadocomi import discovery

    monkeypatch.setattr(discovery, "SETTLEMENT_INTERVAL_MS", 5)
    monkeypatch.setattr(discovery, "SETTLEMENT_TIMEOUT_SECONDS", 1.0)
    image_count = {
        "paired": 3,
        "mixed_final": 38,
        "mixed_final_with_recommendation": 20,
        "beginning_pr": 18,
        "beginning_pr_mixed_final": 11,
        "beginning_pr_final_pr": 11,
        "content_first_final_pr": 14,
        "paired_first_double_end": 17,
        "paired_first_final_pr": 21,
        "paired_first_final_pr_no_recommendation": 7,
        "paired_first_pr_end": 16,
        "direct_first_final_pr": 20,
        "direct_first_final_pr_no_recommendation": 6,
        "direct_first_pr_end": 15,
        "direct_first_pr_secondary_end": 11,
        "paired_first_pr_secondary_end": 8,
        "direct_first_double_end": 15,
        "direct_first_mixed_final": 18,
        "direct_first_mixed_final_with_recommendation": 16,
        "paired_first_mixed_final": 15,
        "direct_first_paired_end": 17,
        "direct_first_single_page": 1,
        "direct_first_paired_end_no_recommendation": 15,
        "paired_first_paired_end": 10,
        "direct_first_secondary_end": 16,
        "paired_first_secondary_end": 9,
        "direct_first_final_pr_bridge_secondary_end": 40,
        "content_first_final_pr_bridge": 8,
        "content_first_final_pr_bridge_no_recommendation": 8,
        "beginning_end_final_pr_bridge": 11,
        "content_first_pr_pair_bridge": 11,
        "beginning_end_pr_pair_bridge": 8,
        "content_first_pr_pair_end_bridge": 7,
        "direct_first_pr_pair_double_end": 6,
        "direct_first_pr_pair_recommendation": 6,
        "direct_first_pr_pair_bridge": 5,
        "direct_first_pr_pair_bridge_single": 1,
        "direct_first_pr_pair_bridge_with_recommendation": 19,
        "paired_first_pr_pair_bridge": 4,
        **{name: case[0] for name, case in DECEMBER_SHORT_AND_PR_LAYOUTS.items()},
    }[reader_layout]
    images = _fixture_images(image_count)
    delayed_beginning_geometry = (
        reader_layout == "beginning_end_final_pr_bridge" and reader_build == "20261118"
    )
    delayed_recommendation_geometry = reader_build == "20261118" and reader_layout in {
        "direct_first_final_pr", "direct_first_paired_end",
        "content_first_end_final_pr",
        "content_first_final_pr_pair_recommendation", "beginning_end_final_pr_pair_recommendation",
    }
    await _install_reader_routes(
        browser_page,
        images,
        computed_direction=computed_direction,
        reader_build=reader_build,
        reader_layout=reader_layout,
        beginning_fault="zero_height" if delayed_beginning_geometry else None,
    )
    main_document_urls = _watch_main_document_requests(browser_page)
    adapter = KadocomiAdapter()
    marker_heights: list[float] = []
    if delayed_beginning_geometry or delayed_recommendation_geometry:
        original_snapshot = adapter._snapshot
        marker_index = -1 if delayed_recommendation_geometry else 0
        marker = browser_page.locator('div[data-type="end-of-book"]:not([data-n])').nth(marker_index)

        async def snapshot_during_marker_render(page: Page, *, include_nodes: bool = False):
            snapshot = await original_snapshot(page, include_nodes=include_nodes)
            if snapshot.get("activeIndex") == 0:
                if delayed_recommendation_geometry and not marker_heights:
                    await marker.evaluate("node => { node.style.height = '0px'; }")
                    snapshot = await original_snapshot(page, include_nodes=include_nodes)
                height = snapshot["secondaryEndMarkers"][marker_index]["box"]["height"]
                marker_heights.append(height)
                if height == 0:
                    await marker.evaluate("node => { node.style.height = '36px'; }")
            return snapshot

        monkeypatch.setattr(adapter, "_snapshot", snapshot_during_marker_render)
    result = await CrawlerRunner(
        RunConfig(
            site="kadocomi",
            source_url=f"{EPISODE_URL}?co=true&episodeType=first",
            output_dir=tmp_path / "output",
            diagnostics_dir=tmp_path / "diagnostics",
            access_strategy="direct",
            page_turn_delay_ms=0,
            max_pages=50,
        )
    ).run(browser_page, adapter)

    assert result.stop_state is PageState.END
    if delayed_beginning_geometry or delayed_recommendation_geometry:
        assert marker_heights[:3] == [0, 36, 36]
    assert main_document_urls == [EPISODE_URL]
    assert len(result.pages) == len(images)
    assert [page.file_extension for page in result.pages] == [".webp"] * len(images)
    assert [page.mime_type for page in result.pages] == ["image/webp"] * len(images)
    assert [(tmp_path / "output" / page.file).read_bytes() for page in result.pages] == images
    assert adapter.get_output_metadata() == {"title": WORK_TITLE, "order": EPISODE_LABEL}
    final_snapshot = await browser_page.evaluate(
        "window.__kadocomiNativeCaptureV1.snapshot()"
    )
    if reader_layout in DECEMBER_SHORT_AND_PR_LAYOUTS:
        _, end_index, key_indexes = DECEMBER_SHORT_AND_PR_LAYOUTS[reader_layout]
        assert final_snapshot["activeIndex"] == end_index
        assert [row["active"] for row in final_snapshot["slideRows"]] == [
            index == end_index for index in range(len(final_snapshot["slideRows"]))
        ]
        assert key_indexes == () or await browser_page.evaluate("window.__sequenceKeyCounts") == {
            str(index): 1 for index in key_indexes
        }
        if reader_layout in {
            "direct_first_final_pr_bridge_with_recommendation", "paired_first_final_pr_bridge",
            "direct_first_pr_pair", "direct_first_pr_pair_single", "paired_first_pr_pair",
        }:
            expected_layout = reader_layout.removesuffix("_with_recommendation").removesuffix("_single")
            assert adapter._reader_layout == expected_layout
            assert final_snapshot["markerSlideIndexes"] == (
                [end_index - 1, end_index, end_index]
                if "final_pr_bridge" in reader_layout else [end_index, end_index]
            )
            assert final_snapshot["secondaryEndMarkerSlideIndexes"] == (
                [] if reader_layout == "paired_first_final_pr_bridge" else [end_index + 1]
            )
        if "two_pairs" in reader_layout or reader_layout.startswith("direct_first_two_pr_pairs_end_bridge"):
            assert adapter._reader_layout == reader_layout.removesuffix("_short")
            if reader_layout.endswith("double_end"):
                assert final_snapshot["markerSlideIndexes"] == [end_index, end_index, end_index + 1, end_index + 1]
                assert final_snapshot["secondaryEndMarkerSlideIndexes"] == []
            elif "recommendation" in reader_layout:
                assert final_snapshot["markerSlideIndexes"] == [end_index, end_index]
                assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [end_index + 1]
            else:
                assert final_snapshot["markerSlideIndexes"] == [end_index - 1, end_index, end_index]
                assert final_snapshot["secondaryEndMarkerSlideIndexes"] == []
        if reader_layout == "paired_first_pr_pair_bridge_with_recommendation":
            assert adapter._reader_layout == "paired_first_pr_pair_bridge"
            assert final_snapshot["markerSlideIndexes"] == [12, 13, 13]
            assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [14]
        if reader_layout == "beginning_end_pr_pair_end_bridge":
            assert await browser_page.evaluate("window.__beginningKeyCount") == 1
            assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [0]
            assert final_snapshot["markerSlideIndexes"] == [9, 10, 10]
        elif reader_layout == "content_first_final_pr_pair_double_end":
            assert final_snapshot["markerSlideIndexes"] == [0, 3, 3, 4, 4]
        elif reader_layout == "content_first_end_final_pr":
            assert final_snapshot["markerSlideIndexes"] == [0, 2, 2]
            assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [3]
            assert await browser_page.evaluate("window.__finalPrKeyCount") == 1
        elif reader_layout == "content_first_final_pr_pair_recommendation":
            assert final_snapshot["markerSlideIndexes"] == [0, 8, 8]
            assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [9]
        elif reader_layout == "beginning_end_final_pr_pair_recommendation":
            assert await browser_page.evaluate("window.__beginningKeyCount") == 1
            assert final_snapshot["markerSlideIndexes"] == [9, 9]
            assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [0, 10]
        if reader_layout == "direct_first_single_page_double_end":
            assert adapter._reader_layout == "direct_first_double_end"
            assert final_snapshot["markerSlideIndexes"] == [1, 1, 2, 2]
            assert final_snapshot["markerNumbers"] == ["1", "2", "1", "2"]
            assert await browser_page.evaluate("window.__beginningKeyCount") == 1
    elif reader_layout in {"paired", "beginning_pr"}:
        if reader_layout == "beginning_pr":
            assert len(final_snapshot["slideRows"]) == 12
            assert final_snapshot["activeIndex"] == 10
            assert final_snapshot["markerSlideIndexes"] == [10, 10]
            assert final_snapshot["markerNumbers"] == ["1", "2"]
            assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [11]
            assert [len(row["contentSlots"]) for row in final_snapshot["slideRows"]] == [
                0,
                *([2] * 9),
                0,
                0,
            ]
            assert final_snapshot["beginningMarkerCount"] == 1
            assert final_snapshot["beginningMarkers"][0]["dataType"] == "beginning"
            assert final_snapshot["beginningMarkers"][0]["slideIndex"] == 0
            assert final_snapshot["beginningMarkers"][0]["prMarkerCount"] == 1
            assert final_snapshot["prMarkerCount"] == 1
            assert final_snapshot["prMarkers"][0]["dataType"] == "pr"
            assert final_snapshot["prMarkers"][0]["dataN"] is None
            assert final_snapshot["prMarkers"][0]["beginningOwnerIndex"] == 0
            assert final_snapshot["slideRows"][11]["active"] is False
        else:
            assert len(final_snapshot["slideRows"]) == 4
            assert final_snapshot["activeIndex"] == 2
            assert final_snapshot["markerSlideIndexes"] == [2, 2]
            assert final_snapshot["markerNumbers"] == ["1", "2"]
            assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [3]
    elif reader_layout == "beginning_pr_final_pr":
        assert len(final_snapshot["slideRows"]) == 9
        assert final_snapshot["activeIndex"] == 7
        assert final_snapshot["markerSlideIndexes"] == [7, 7]
        assert final_snapshot["markerNumbers"] == ["1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [8]
        assert [len(row["contentSlots"]) for row in final_snapshot["slideRows"]] == [
            0, 2, 2, 2, 2, 2, 1, 0, 0
        ]
        assert final_snapshot["beginningMarkerCount"] == 1
        assert final_snapshot["prMarkerCount"] == 2
        assert final_snapshot["prMarkers"][0]["beginningOwnerIndex"] == 0
        assert final_snapshot["prMarkers"][1]["beginningOwnerIndex"] == -1
        assert final_snapshot["prMarkers"][1]["dataN"] == "2"
        assert final_snapshot["slideRows"][8]["active"] is False
    elif reader_layout == "direct_first_final_pr_no_recommendation":
        assert adapter._reader_layout == "direct_first_final_pr"
        assert final_snapshot["activeIndex"] == 4
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [1, 2, 2, 1, 0]
        assert final_snapshot["markerSlideIndexes"] == [4, 4]
        assert final_snapshot["secondaryEndMarkers"] == []
        assert final_snapshot["prMarkers"][0]["dataN"] == "2"
        assert final_snapshot["prMarkers"][0]["slideIndex"] == 3
    elif reader_layout == "direct_first_final_pr":
        assert final_snapshot["directFirstContent"] is True
        assert final_snapshot["directFirstBeginningOwnerIndex"] == 0
        assert final_snapshot["activeIndex"] == 11
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [1, *([2] * 9), 1, 0, 0]
        assert final_snapshot["beginningMarkers"][0]["prMarkerCount"] == 0
        assert final_snapshot["slideRows"][12]["active"] is False
    elif reader_layout == "direct_first_final_pr_bridge_secondary_end":
        assert adapter._reader_layout == reader_layout
        assert final_snapshot["activeIndex"] == 22
        assert final_snapshot["markerSlideIndexes"] == [21]
        assert final_snapshot["markerNumbers"] == ["2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [22]
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [1, *([2] * 19), 1, 0, 0]
        assert [(m["dataN"], m["slideIndex"]) for m in final_snapshot["prMarkers"]] == [("2", 20), ("1", 21)]
        assert await browser_page.evaluate("window.__sequenceKeyCounts") == {"20": 1, "21": 1}
    elif reader_layout == "beginning_end_final_pr_bridge":
        assert adapter._reader_layout == reader_layout
        assert final_snapshot["activeIndex"] == 8
        assert final_snapshot["markerSlideIndexes"] == [7, 8, 8]
        assert final_snapshot["markerNumbers"] == ["2", "1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [0]
        assert final_snapshot["secondaryEndMarkers"][0]["beginningOwnerIndex"] == 0
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [0, 2, 2, 2, 2, 2, 1, 0, 0]
        assert await browser_page.evaluate("window.__beginningKeyCount") == 1
        assert await browser_page.evaluate("window.__sequenceKeyCounts") == {"6": 1, "7": 1}
    elif reader_layout.startswith("content_first_final_pr_bridge"):
        has_recommendation = not reader_layout.endswith("_no_recommendation")
        assert adapter._reader_layout == "content_first_final_pr_bridge"
        assert final_snapshot["activeIndex"] == 6
        assert final_snapshot["markerSlideIndexes"] == [0, 5, 6, 6]
        assert final_snapshot["markerNumbers"] == ["1", "2", "1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == ([7] if has_recommendation else [])
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [
            1, 2, 2, 2, 1, 0, 0, *([0] if has_recommendation else []),
        ]
        assert await browser_page.evaluate("window.__sequenceKeyCounts") == {"4": 1, "5": 1}
    elif reader_layout == "content_first_pr_pair_bridge":
        assert adapter._reader_layout == reader_layout
        assert final_snapshot["activeIndex"] == 7
        assert final_snapshot["markerSlideIndexes"] == [0, 7, 7]
        assert final_snapshot["markerNumbers"] == ["1", "1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [8]
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [1, 2, 2, 2, 2, 2, 0, 0, 0]
        assert await browser_page.evaluate("window.__sequenceKeyCounts") == {"6": 1}
    elif reader_layout == "beginning_end_pr_pair_bridge":
        assert adapter._reader_layout == reader_layout
        assert final_snapshot["activeIndex"] == 6
        assert final_snapshot["markerSlideIndexes"] == [6, 6]
        assert final_snapshot["markerNumbers"] == ["1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [0, 7]
        assert [m["beginningOwnerIndex"] for m in final_snapshot["secondaryEndMarkers"]] == [0, -1]
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [0, 2, 2, 2, 2, 0, 0, 0]
        assert await browser_page.evaluate("window.__beginningKeyCount") == 1
        assert await browser_page.evaluate("window.__sequenceKeyCounts") == {"5": 1}
    elif reader_layout == "direct_first_pr_pair_bridge_with_recommendation":
        assert adapter._reader_layout == "direct_first_pr_pair_bridge"
        assert final_snapshot["activeIndex"] == 12
        assert final_snapshot["markerSlideIndexes"] == [11, 12, 12]
        assert final_snapshot["markerNumbers"] == ["2", "1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [13]
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [1, *([2] * 9), 0, 0, 0, 0]
        assert final_snapshot["slideRows"][13]["active"] is False
        assert await browser_page.evaluate("window.__sequenceKeyCounts") == {"10": 1, "11": 1}
    elif reader_layout == "content_first_pr_pair_end_bridge":
        assert adapter._reader_layout == reader_layout
        assert final_snapshot["activeIndex"] == 6
        assert final_snapshot["markerSlideIndexes"] == [0, 5, 6, 6]
        assert final_snapshot["markerNumbers"] == ["1", "2", "1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == []
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [1, 2, 2, 2, 0, 0, 0]
        assert await browser_page.evaluate("window.__sequenceKeyCounts") == {"4": 1, "5": 1}
    elif "pr_pair" in reader_layout:
        assert adapter._reader_layout == reader_layout.removesuffix("_single")
        assert final_snapshot["activeIndex"] == adapter._end_slide_index
        assert len(final_snapshot["prMarkers"]) == 3
        assert all(not row["active"] for row in final_snapshot["slideRows"][adapter._end_slide_index + 1:])
        counts = await browser_page.evaluate("window.__sequenceKeyCounts")
        assert len(counts) == 2 and set(counts.values()) == {1}
    elif reader_layout in {"direct_first_secondary_end", "paired_first_secondary_end"}:
        end_index = 9 if reader_layout == "direct_first_secondary_end" else 5
        assert adapter._reader_layout == reader_layout
        assert final_snapshot["activeIndex"] == end_index
        assert final_snapshot["markerSlideIndexes"] == [end_index - 1]
        assert final_snapshot["markerNumbers"] == ["2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [end_index]
    elif reader_layout in {"direct_first_paired_end_no_recommendation", "paired_first_paired_end"}:
        end_index = 8 if reader_layout.startswith("direct_first") else 5
        assert adapter._reader_layout == reader_layout.removesuffix("_no_recommendation")
        assert final_snapshot["activeIndex"] == end_index
        assert final_snapshot["markerSlideIndexes"] == [end_index, end_index]
        assert final_snapshot["secondaryEndMarkers"] == []
    elif reader_layout in {"direct_first_mixed_final", "direct_first_mixed_final_with_recommendation", "paired_first_mixed_final"}:
        direct = reader_layout.startswith("direct_first_")
        end_index = (9 if reader_layout.endswith("with_recommendation") else 10) if direct else 8
        assert adapter._reader_layout == reader_layout.removesuffix("_with_recommendation")
        assert final_snapshot["activeIndex"] == end_index
        assert final_snapshot["markerSlideIndexes"] == [end_index - 1, end_index, end_index]
        assert final_snapshot["markerNumbers"] == ["2", "1", "2"]
        assert final_snapshot["directFirstContent"] is direct
        assert final_snapshot["prMarkers"] == []
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == (
            [end_index + 1] if reader_layout.endswith("with_recommendation") else []
        )
    elif reader_layout in {"direct_first_paired_end", "direct_first_single_page"}:
        end_index = 9 if reader_layout == "direct_first_paired_end" else 1
        assert adapter._reader_layout == "direct_first_paired_end"
        assert final_snapshot["activeIndex"] == end_index
        assert final_snapshot["directFirstContent"] is True
        assert final_snapshot["prMarkers"] == []
        assert final_snapshot["markerSlideIndexes"] == [end_index, end_index]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [end_index + 1]
        assert final_snapshot["slideRows"][end_index + 1]["active"] is False
    elif reader_layout == "direct_first_double_end":
        assert adapter._reader_layout == "direct_first_double_end"
        assert final_snapshot["directFirstContent"] is True
        assert final_snapshot["directFirstBeginningOwnerIndex"] == 0
        assert final_snapshot["activeIndex"] == 8
        assert final_snapshot["markerSlideIndexes"] == [8, 8, 9, 9]
        assert final_snapshot["markerNumbers"] == ["1", "2", "1", "2"]
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [1, *([2] * 7), 0, 0]
        assert final_snapshot["beginningMarkers"][0]["prMarkerCount"] == 0
        assert final_snapshot["prMarkers"] == []
        assert final_snapshot["secondaryEndMarkers"] == []
        assert final_snapshot["slideRows"][9]["active"] is False
    elif reader_layout == "paired_first_pr_secondary_end":
        assert adapter._reader_layout == reader_layout
        assert final_snapshot["activeIndex"] == 5
        assert final_snapshot["markerSlideIndexes"] == [4]
        assert final_snapshot["markerNumbers"] == ["2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [5]
        assert final_snapshot["beginningMarkers"] == []
        assert final_snapshot["directFirstContent"] is False
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [2, 2, 2, 2, 0, 0]
        assert [(m["dataN"], m["slideIndex"]) for m in final_snapshot["prMarkers"]] == [("1", 4)]
        assert await browser_page.evaluate("window.__finalPrKeyCount") == 1
    elif reader_layout == "direct_first_pr_secondary_end":
        assert adapter._reader_layout == reader_layout
        assert final_snapshot["activeIndex"] == 7
        assert final_snapshot["markerSlideIndexes"] == [6]
        assert final_snapshot["markerNumbers"] == ["2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [7]
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [1, *([2] * 5), 0, 0]
        assert [(m["dataN"], m["slideIndex"]) for m in final_snapshot["prMarkers"]] == [("1", 6)]
        assert await browser_page.evaluate("window.__finalPrKeyCount") == 1
    elif reader_layout == "direct_first_pr_end":
        assert final_snapshot["directFirstContent"] is True
        assert final_snapshot["directFirstBeginningOwnerIndex"] == 0
        assert final_snapshot["beginningMarkers"][0]["prMarkerCount"] == 0
        assert final_snapshot["activeIndex"] == 9
        assert final_snapshot["markerSlideIndexes"] == [8, 9, 9]
        assert final_snapshot["markerNumbers"] == ["2", "1", "2"]
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [1, *([2] * 7), 0, 0]
        assert [(m["dataN"], m["slideIndex"]) for m in final_snapshot["prMarkers"]] == [("1", 8)]
        assert await browser_page.evaluate("window.__finalPrKeyCount") == 1
    elif reader_layout == "paired_first_pr_end":
        assert final_snapshot["activeIndex"] == 9
        assert final_snapshot["markerSlideIndexes"] == [8, 9, 9]
        assert final_snapshot["markerNumbers"] == ["2", "1", "2"]
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [*([2] * 8), 0, 0]
        assert [(m["dataN"], m["slideIndex"]) for m in final_snapshot["prMarkers"]] == [("1", 8)]
    elif reader_layout == "paired_first_final_pr_no_recommendation":
        assert adapter._reader_layout == "paired_first_final_pr"
        assert final_snapshot["activeIndex"] == 4
        assert final_snapshot["markerSlideIndexes"] == [4, 4]
        assert final_snapshot["markerNumbers"] == ["1", "2"]
        assert final_snapshot["secondaryEndMarkers"] == []
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [2, 2, 2, 1, 0]
        assert [(m["dataN"], m["slideIndex"]) for m in final_snapshot["prMarkers"]] == [("2", 3)]
        assert await browser_page.evaluate("window.__finalPrKeyCount") == 1
    elif reader_layout == "paired_first_final_pr":
        assert final_snapshot["activeIndex"] == 11
        assert final_snapshot["markerSlideIndexes"] == [11, 11]
        assert [len(r["contentSlots"]) for r in final_snapshot["slideRows"]] == [*([2] * 10), 1, 0, 0]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [12]
        assert final_snapshot["slideRows"][12]["active"] is False
    elif reader_layout == "paired_first_double_end":
        assert final_snapshot["activeIndex"] == 9
        assert final_snapshot["markerSlideIndexes"] == [9, 9, 10, 10]
        assert final_snapshot["markerNumbers"] == ["1", "2", "1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == []
        assert [len(row["contentSlots"]) for row in final_snapshot["slideRows"]] == [
            *([2] * 8), 1, 0, 0,
        ]
        assert final_snapshot["beginningMarkerCount"] == 0
        assert final_snapshot["prMarkerCount"] == 1
        assert [(marker["dataN"], marker["slideIndex"])
                for marker in final_snapshot["prMarkers"]] == [("2", 8)]
        assert final_snapshot["slideRows"][10]["active"] is False
    elif reader_layout == "content_first_final_pr":
        assert len(final_snapshot["slideRows"]) == 10
        assert final_snapshot["activeIndex"] == 8
        assert final_snapshot["markerSlideIndexes"] == [8, 8]
        assert final_snapshot["markerNumbers"] == ["1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [9]
        assert [len(row["contentSlots"]) for row in final_snapshot["slideRows"]] == [
            1, 2, 2, 2, 2, 2, 2, 1, 0, 0
        ]
        assert final_snapshot["beginningMarkerCount"] == 0
        assert final_snapshot["prMarkerCount"] == 2
        assert [(marker["dataType"], marker["dataN"], marker["slideIndex"])
                for marker in final_snapshot["prMarkers"]] == [("pr", "1", 0), ("pr", "2", 7)]
        assert final_snapshot["slideRows"][9]["active"] is False
    elif reader_layout == "mixed_final":
        assert len(final_snapshot["slideRows"]) == 21
        assert final_snapshot["activeIndex"] == 20
        assert final_snapshot["markerSlideIndexes"] == [19, 20, 20]
        assert final_snapshot["markerNumbers"] == ["2", "1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == []
        assert len(final_snapshot["slideRows"][19]["contentSlots"]) == 1
    elif reader_layout == "beginning_pr_mixed_final":
        assert len(final_snapshot["slideRows"]) == 8
        assert final_snapshot["activeIndex"] == 7
        assert final_snapshot["markerSlideIndexes"] == [6, 7, 7]
        assert final_snapshot["markerNumbers"] == ["2", "1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == []
        assert [len(row["contentSlots"]) for row in final_snapshot["slideRows"]] == [
            0, 2, 2, 2, 2, 2, 1, 0
        ]
        assert final_snapshot["beginningMarkerCount"] == 1
        assert final_snapshot["beginningMarkers"][0]["slideIndex"] == 0
        assert final_snapshot["prMarkerCount"] == 1
        assert final_snapshot["prMarkers"][0]["beginningOwnerIndex"] == 0
    else:
        assert len(final_snapshot["slideRows"]) == 13
        assert final_snapshot["activeIndex"] == 11
        assert final_snapshot["markerSlideIndexes"] == [10, 11, 11]
        assert final_snapshot["markerNumbers"] == ["2", "1", "2"]
        assert final_snapshot["secondaryEndMarkerSlideIndexes"] == [12]
        assert len(final_snapshot["slideRows"][10]["contentSlots"]) == 1
        assert final_snapshot["slideRows"][12]["active"] is False
        assert final_snapshot["endMarkerCount"] == 3
    assert final_snapshot["slideRows"][-1]["contentSlots"] == []
    assert len(list((tmp_path / "output").glob("page-*.webp"))) == len(images)


@pytest.mark.parametrize("pr_count", [1, 3])
async def test_kadocomi_legacy_paired_layout_keeps_unrelated_pr_outside_capture_contract(
    browser_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pr_count: int,
) -> None:
    from screenshot_crawler.site_adapters.kadocomi import discovery

    monkeypatch.setattr(discovery, "SETTLEMENT_INTERVAL_MS", 5)
    monkeypatch.setattr(discovery, "SETTLEMENT_TIMEOUT_SECONDS", 1.0)
    images = _fixture_images(3)
    await _install_reader_routes(browser_page, images, include_legacy_pr=True)
    await browser_page.add_init_script(f"""
        document.addEventListener('DOMContentLoaded', () => {{
            const marker = document.querySelector('div[data-type="pr"]');
            for (let i = 1; i < {pr_count}; i++) marker.parentElement.append(marker.cloneNode(true));
        }});
    """)
    result = await CrawlerRunner(
        RunConfig(
            site="kadocomi",
            source_url=EPISODE_URL,
            output_dir=tmp_path / "output",
            diagnostics_dir=tmp_path / "diagnostics",
            access_strategy="direct",
            page_turn_delay_ms=0,
            max_pages=10,
        )
    ).run(browser_page, KadocomiAdapter())

    assert result.stop_state is PageState.END
    assert [(tmp_path / "output" / page.file).read_bytes() for page in result.pages] == images


async def test_kadocomi_runner_waits_for_delayed_same_page_metadata(
    browser_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from screenshot_crawler.site_adapters.kadocomi import adapter as kadocomi_adapter

    monkeypatch.setattr(kadocomi_adapter, "METADATA_READY_TIMEOUT_SECONDS", 2.0)
    images = _fixture_images(3)
    await _install_reader_routes(browser_page, images, metadata_fault="delayed")
    main_document_urls = _watch_main_document_requests(browser_page)

    adapter = KadocomiAdapter()
    result = await CrawlerRunner(
        RunConfig(
            site="kadocomi",
            source_url=EPISODE_URL,
            output_dir=tmp_path / "output",
            diagnostics_dir=tmp_path / "diagnostics",
            access_strategy="direct",
            page_turn_delay_ms=0,
            max_pages=10,
        )
    ).run(browser_page, adapter)

    assert result.stop_state is PageState.END
    assert len(result.pages) == len(images)
    assert main_document_urls == [EPISODE_URL]
    assert adapter.get_output_metadata() == {"title": WORK_TITLE, "order": EPISODE_LABEL}


@pytest.mark.parametrize(
    "scenario",
    [
        "http_404",
        "http_500_with_viewer",
        "nonrender",
        "missing_heading",
        "og_mismatch",
        "dialog",
        "foreign_client_navigation",
        "missing_end",
        "reverse_spread",
        "skip_slide",
        "mixed_missing_marker",
        "mixed_moved_marker",
        "mixed_duplicate_marker",
        "mixed_wrong_marker_n",
        "mixed_content_at_end",
        "mixed_extra_slide",
        "mixed_missing_terminal_pair",
        "mixed_reverse_spread",
        "mixed_final_no_arrow",
        "mixed_rec_missing_marker",
        "mixed_rec_duplicate_marker",
        "mixed_rec_wrong_owner",
        "mixed_rec_content",
        "mixed_rec_extra_slide",
        "mixed_rec_final_no_arrow",
        "beginning_unknown_empty",
        "beginning_missing_root",
        "beginning_missing_pr",
        "beginning_wrong_owner",
        "beginning_wrong_type",
        "beginning_wrong_class",
        "beginning_wrong_number",
        "beginning_duplicate_pr",
        "beginning_duplicate_root",
        "beginning_no_arrow",
        "beginning_skip",
        "beginning_inventory_change",
        "beginning_mixed_unknown_empty",
        "beginning_mixed_missing_pr",
        "beginning_mixed_wrong_owner",
        "beginning_mixed_duplicate_pr",
        "beginning_mixed_no_arrow",
        "beginning_mixed_skip",
        "beginning_mixed_inventory_change",
        "beginning_mixed_missing_final_slot",
        "beginning_mixed_missing_final_marker",
        "beginning_mixed_wrong_final_marker",
        "beginning_mixed_final_no_arrow",
        "beginning_mixed_early_end",
        "beginning_final_pr_missing_beginning_pr",
        "beginning_final_pr_duplicate_beginning_pr",
        "beginning_final_pr_entry_no_arrow",
        "beginning_final_pr_entry_skip",
        "beginning_final_pr_missing_final_pr",
        "beginning_final_pr_duplicate_final_pr",
        "beginning_final_pr_wrong_final_owner",
        "beginning_final_pr_wrong_final_class",
        "beginning_final_pr_wrong_final_number",
        "beginning_final_pr_wrong_final_type",
        "beginning_final_pr_missing_recommendation",
        "beginning_final_pr_duplicate_recommendation",
        "beginning_final_pr_wrong_recommendation_owner",
        "beginning_final_pr_content_at_recommendation",
        "beginning_final_pr_extra_slide",
        "beginning_final_pr_final_no_arrow",
        "beginning_final_pr_final_skip",
        "beginning_final_pr_async_mutation",
        "content_first_final_pr_first_missing",
        "content_first_final_pr_first_duplicate",
        "content_first_final_pr_first_wrong_owner",
        "content_first_final_pr_first_wrong_class",
        "content_first_final_pr_first_wrong_number",
        "content_first_final_pr_first_wrong_type",
        "content_first_final_pr_final_missing",
        "content_first_final_pr_final_duplicate",
        "content_first_final_pr_final_wrong_owner",
        "content_first_final_pr_final_wrong_class",
        "content_first_final_pr_final_wrong_number",
        "content_first_final_pr_final_wrong_type",
        "content_first_final_pr_rec_missing",
        "content_first_final_pr_rec_duplicate",
        "content_first_final_pr_rec_wrong_owner",
        "content_first_final_pr_rec_content",
        "content_first_final_pr_rec_extra_slide",
        "content_first_final_pr_final_no_arrow",
        "content_first_final_pr_final_skip",
        "content_first_final_pr_async_mutation",
    ],
)
async def test_kadocomi_runner_fails_closed_without_claiming_a_complete_run(
    browser_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
) -> None:
    from screenshot_crawler.site_adapters.kadocomi import adapter as kadocomi_adapter
    from screenshot_crawler.site_adapters.kadocomi import discovery

    monkeypatch.setattr(discovery, "SETTLEMENT_INTERVAL_MS", 5)
    monkeypatch.setattr(discovery, "SETTLEMENT_TIMEOUT_SECONDS", 1.0)
    mixed = scenario.startswith("mixed_")
    mixed_rec = scenario.startswith("mixed_rec_")
    beginning_mixed = scenario.startswith("beginning_mixed_")
    beginning_final_pr = scenario.startswith("beginning_final_pr_")
    content_first_final_pr = scenario.startswith("content_first_final_pr_")
    beginning = scenario.startswith("beginning_")
    image_count = (
        21
        if scenario == "mixed_rec_content"
        else 20
        if mixed_rec
        else 11
        if beginning_mixed
        or beginning_final_pr
        else 14
        if content_first_final_pr
        else 39
        if scenario == "mixed_content_at_end"
        else 38
        if mixed
            else 18
            if beginning
        else 3
    )
    images = _fixture_images(image_count)
    options: dict[str, object] = {}
    if scenario == "http_404":
        options["episode_status"] = 404
    elif scenario == "http_500_with_viewer":
        options["episode_status"] = 500
        options["http_error_with_viewer"] = True
    elif scenario == "nonrender":
        options["nonrender"] = True
    elif scenario in {"missing_heading", "og_mismatch", "dialog"}:
        options["metadata_fault"] = scenario
    elif scenario == "foreign_client_navigation":
        options["client_navigate_foreign_episode"] = True
    elif scenario == "missing_end":
        options["include_end"] = False
    elif scenario == "reverse_spread":
        options["reverse_spread"] = True
    elif scenario == "skip_slide":
        options["skip_to_end"] = True
    if content_first_final_pr:
        options["reader_layout"] = "content_first_final_pr"
        suffix = scenario.removeprefix("content_first_final_pr_")
        if suffix.startswith("first_"):
            options["first_pr_fault"] = {
                "first_missing": "missing",
                "first_duplicate": "duplicate",
                "first_wrong_owner": "wrong_owner",
                "first_wrong_class": "wrong_class",
                "first_wrong_number": "wrong_number",
                "first_wrong_type": "wrong_type",
            }[suffix]
        elif suffix.startswith("final_") and suffix not in {"final_no_arrow", "final_skip"}:
            options["final_pr_fault"] = {
                "final_missing": "final_pr_missing",
                "final_duplicate": "final_pr_duplicate",
                "final_wrong_owner": "final_pr_wrong_owner",
                "final_wrong_class": "final_pr_wrong_class",
                "final_wrong_number": "final_pr_wrong_number",
                "final_wrong_type": "final_pr_wrong_type",
            }[suffix]
        elif suffix.startswith("rec_"):
            options["final_pr_fault"] = {
                "rec_missing": "secondary_missing",
                "rec_duplicate": "secondary_duplicate",
                "rec_wrong_owner": "secondary_wrong_owner",
                "rec_content": "content_at_recommendation",
                "rec_extra_slide": "extra_after_recommendation",
            }[suffix]
        elif suffix == "final_no_arrow":
            options["final_pr_key_behavior"] = "none"
        elif suffix == "final_skip":
            options["final_pr_key_behavior"] = "skip"
        elif suffix == "async_mutation":
            options["final_pr_mutate_during_capture"] = True
    elif beginning_final_pr:
        options["reader_layout"] = "beginning_pr_final_pr"
        suffix = scenario.removeprefix("beginning_final_pr_")
        if suffix == "entry_no_arrow":
            options["beginning_key_behavior"] = "none"
        elif suffix == "entry_skip":
            options["beginning_key_behavior"] = "skip"
        elif suffix in {"missing_beginning_pr", "duplicate_beginning_pr"}:
            options["beginning_fault"] = "missing_pr" if suffix == "missing_beginning_pr" else "duplicate_pr"
        elif suffix in {
            "missing_final_pr", "duplicate_final_pr", "wrong_final_owner",
            "wrong_final_class", "wrong_final_number", "wrong_final_type",
        }:
            options["final_pr_fault"] = {
                "missing_final_pr": "final_pr_missing",
                "duplicate_final_pr": "final_pr_duplicate",
                "wrong_final_owner": "final_pr_wrong_owner",
                "wrong_final_class": "final_pr_wrong_class",
                "wrong_final_number": "final_pr_wrong_number",
                "wrong_final_type": "final_pr_wrong_type",
            }[suffix]
        elif suffix in {
            "missing_recommendation", "duplicate_recommendation",
            "wrong_recommendation_owner", "content_at_recommendation", "extra_slide",
        }:
            options["final_pr_fault"] = {
                "missing_recommendation": "secondary_missing",
                "duplicate_recommendation": "secondary_duplicate",
                "wrong_recommendation_owner": "secondary_wrong_owner",
                "content_at_recommendation": "content_at_recommendation",
                "extra_slide": "extra_after_recommendation",
            }[suffix]
        elif suffix == "final_no_arrow":
            options["final_pr_key_behavior"] = "none"
        elif suffix == "final_skip":
            options["final_pr_key_behavior"] = "skip"
        elif suffix == "async_mutation":
            options["final_pr_mutate_during_capture"] = True
    elif beginning_mixed:
        options["reader_layout"] = "beginning_pr_mixed_final"
        if scenario == "beginning_mixed_no_arrow":
            options["beginning_key_behavior"] = "none"
        elif scenario == "beginning_mixed_skip":
            options["beginning_key_behavior"] = "skip"
        elif scenario == "beginning_mixed_inventory_change":
            options["beginning_key_behavior"] = "inventory_change"
        elif scenario == "beginning_mixed_final_no_arrow":
            options["mixed_key_behavior"] = "none"
        elif scenario in {
            "beginning_mixed_missing_final_slot",
            "beginning_mixed_missing_final_marker",
            "beginning_mixed_wrong_final_marker",
            "beginning_mixed_early_end",
        }:
            options["mixed_fault"] = {
                "beginning_mixed_missing_final_slot": "final_slot_missing",
                "beginning_mixed_missing_final_marker": "missing_marker",
                "beginning_mixed_wrong_final_marker": "wrong_marker_n",
                "beginning_mixed_early_end": "missing_end",
            }[scenario]
        else:
            options["beginning_fault"] = scenario.removeprefix("beginning_mixed_")
    elif mixed_rec:
        options["reader_layout"] = "mixed_final_with_recommendation"
        recommendation_faults = {
            "mixed_rec_missing_marker": "secondary_missing",
            "mixed_rec_duplicate_marker": "secondary_duplicate",
            "mixed_rec_wrong_owner": "secondary_wrong_owner",
            "mixed_rec_content": "content_at_recommendation",
            "mixed_rec_extra_slide": "extra_after_recommendation",
        }
        if scenario in recommendation_faults:
            options["mixed_fault"] = recommendation_faults[scenario]
        elif scenario == "mixed_rec_final_no_arrow":
            options["mixed_key_behavior"] = "none"
    elif mixed:
        options["reader_layout"] = "mixed_final"
        if scenario.startswith("mixed_") and scenario not in {"mixed_reverse_spread", "mixed_final_no_arrow"}:
            options["mixed_fault"] = scenario.removeprefix("mixed_")
        if scenario == "mixed_reverse_spread":
            options["reverse_spread"] = True
        elif scenario == "mixed_final_no_arrow":
            options["mixed_key_behavior"] = "none"
    elif beginning:
        options["reader_layout"] = "beginning_pr"
        if scenario == "beginning_no_arrow":
            options["beginning_key_behavior"] = "none"
        elif scenario == "beginning_skip":
            options["beginning_key_behavior"] = "skip"
        elif scenario == "beginning_inventory_change":
            options["beginning_key_behavior"] = "inventory_change"
        else:
            options["beginning_fault"] = scenario.removeprefix("beginning_")
    await _install_reader_routes(browser_page, images, **options)
    if scenario == "foreign_client_navigation":
        _wait_for_foreign_client_navigation(browser_page, monkeypatch)
    if scenario in {"missing_end", "nonrender"}:
        monkeypatch.setattr(kadocomi_adapter, "VIEWER_READY_TIMEOUT_SECONDS", 0.2)
    if scenario in {"missing_heading", "og_mismatch", "dialog"}:
        monkeypatch.setattr(kadocomi_adapter, "METADATA_READY_TIMEOUT_SECONDS", 0.2)
    if scenario in {
        "mixed_final_no_arrow",
        "mixed_rec_final_no_arrow",
        "beginning_no_arrow",
        "beginning_mixed_no_arrow",
        "beginning_mixed_final_no_arrow",
        "beginning_final_pr_entry_no_arrow",
        "beginning_final_pr_final_no_arrow",
        "content_first_final_pr_final_no_arrow",
    }:
        monkeypatch.setattr(kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 2.0)
    output_dir = tmp_path / scenario / "output"
    runner = CrawlerRunner(
        RunConfig(
            site="kadocomi",
            source_url=f"{EPISODE_URL}?co=true&episodeType=first",
            output_dir=output_dir,
            diagnostics_dir=tmp_path / scenario / "diagnostics",
            access_strategy="direct",
            page_turn_delay_ms=0,
            max_pages=50,
        )
    )

    expected_error = (
        PageChangeTimeoutError
        if scenario in {
            "missing_end",
            "nonrender",
            "mixed_final_no_arrow",
            "mixed_rec_final_no_arrow",
            "beginning_no_arrow",
            "beginning_mixed_no_arrow",
            "beginning_mixed_final_no_arrow",
            "beginning_mixed_early_end",
            "beginning_final_pr_entry_no_arrow",
            "beginning_final_pr_final_no_arrow",
            "content_first_final_pr_final_no_arrow",
        }
        else UnknownPageStateError
    )
    with pytest.raises(expected_error):
        await runner.run(browser_page, KadocomiAdapter())

    if scenario == "skip_slide":
        manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
        assert len(manifest["pages"]) == 1
        assert manifest["pages"][0]["file"] == "page-0001.webp"
        assert "status" not in manifest
        assert list(output_dir.glob("page-*.webp")) == [output_dir / "page-0001.webp"]
    elif scenario in {
        "mixed_final_no_arrow",
        "mixed_rec_final_no_arrow",
        "beginning_mixed_final_no_arrow",
        "beginning_final_pr_final_no_arrow",
        "beginning_final_pr_final_skip",
        "content_first_final_pr_final_no_arrow",
        "content_first_final_pr_final_skip",
    }:
        manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
        assert len(manifest["pages"]) == image_count
        assert "status" not in manifest
        assert len(list(output_dir.glob("page-*.webp"))) == image_count
    elif scenario in {
        "beginning_final_pr_async_mutation",
        "content_first_final_pr_async_mutation",
    }:
        manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
        assert len(manifest["pages"]) == image_count - 1
        assert "status" not in manifest
        assert len(list(output_dir.glob("page-*.webp"))) == image_count - 1
        assert await browser_page.locator(
            '.splide__slide.is-active [data-type="pr"][data-n="2"]'
        ).evaluate("node => node.style.left") == "4px"
    else:
        assert list(output_dir.glob("page-*.webp")) == []
        assert not (output_dir / "manifest.json").exists()


async def test_kadocomi_catalog_target_requires_canonical_query_free_episode_url() -> None:
    adapter = KadocomiAdapter()
    await adapter.configure_target_identity(
        f"{WORK_ID}:{EPISODE_ID}", f"kadocomi:{WORK_ID}"
    )

    assert adapter.resolve_initial_navigation_url(EPISODE_URL) == EPISODE_URL
    with pytest.raises(UnknownPageStateError, match="canonical query-free"):
        adapter.resolve_initial_navigation_url(
            f"{EPISODE_URL}?co=true&episodeType=first"
        )


async def _seed_kadocomi_batch_candidate(
    browser_page: Page,
    tmp_path: Path,
    monkeypatch,
    *,
    reader_layout: str = "paired",
    reader_build: str = "legacy",
):
    from screenshot_crawler.site_adapters.kadocomi import discovery

    monkeypatch.setattr(discovery, "SETTLEMENT_INTERVAL_MS", 5)
    monkeypatch.setattr(discovery, "SETTLEMENT_TIMEOUT_SECONDS", 1.0)
    image_count = {
        "direct_first_pr_end_with_recommendation": 3,
        "direct_first_pr_end_single_page": 1,
        "direct_first_final_pr_bridge_no_recommendation": 8,
        "paired": 3,
        "mixed_final": 38,
        "mixed_final_with_recommendation": 20,
        "beginning_pr": 18,
        "beginning_pr_mixed_final": 11,
        "beginning_pr_final_pr": 11,
        "content_first_final_pr": 14,
        "paired_first_double_end": 17,
        "paired_first_final_pr": 21,
        "paired_first_final_pr_no_recommendation": 7,
        "paired_first_pr_end": 16,
        "direct_first_final_pr": 20,
        "direct_first_final_pr_no_recommendation": 6,
        "direct_first_pr_end": 15,
        "direct_first_pr_secondary_end": 11,
        "paired_first_pr_secondary_end": 8,
        "direct_first_double_end": 15,
        "direct_first_mixed_final": 18,
        "direct_first_mixed_final_with_recommendation": 16,
        "paired_first_mixed_final": 15,
        "direct_first_paired_end": 17,
        "direct_first_single_page": 1,
        "direct_first_paired_end_no_recommendation": 15,
        "paired_first_paired_end": 10,
        "direct_first_secondary_end": 16,
        "paired_first_secondary_end": 9,
        "direct_first_final_pr_bridge_secondary_end": 40,
        "content_first_final_pr_bridge": 8,
        "content_first_final_pr_bridge_no_recommendation": 8,
        "beginning_end_final_pr_bridge": 11,
        "content_first_pr_pair_bridge": 11,
        "beginning_end_pr_pair_bridge": 8,
        "content_first_pr_pair_end_bridge": 7,
        "direct_first_pr_pair_double_end": 6,
        "direct_first_pr_pair_recommendation": 6,
        "direct_first_pr_pair_bridge": 5,
        "direct_first_pr_pair_bridge_single": 1,
        "paired_first_pr_pair_bridge": 4,
        **{name: case[0] for name, case in DECEMBER_SHORT_AND_PR_LAYOUTS.items()},
    }[reader_layout]
    images = _fixture_images(image_count)
    await _install_reader_routes(
        browser_page, images, reader_layout=reader_layout, reader_build=reader_build
    )
    catalog = CatalogService(tmp_path / "catalog.sqlite")
    registry = DiscoveryAdapterRegistry()
    registry.register("kadocomi", KadocomiDiscoveryAdapter)
    target = WatchlistTarget(
        key="kadocomi-batch-test",
        work_key=f"kadocomi:{WORK_ID}",
        site="kadocomi",
        url=WORK_URL,
        label=WORK_TITLE,
    )
    discovery = await synthetic_discovery_service(catalog, registry).discover(
        browser_page, target, "full"
    )
    assert discovery.complete is True and discovery.observed_count == 1

    watchlist = WatchlistService(tmp_path / "watchlist.yaml")
    watchlist.add(
        key=target.key,
        work_key=target.work_key,
        site=target.site,
        url=target.url,
        label=target.label,
    )
    reconciler = ScopeReconciler(watchlist, catalog)
    preview = reconciler.preview(target.work_key)
    assert preview.ready, preview.blockers
    reconciler.apply(preview)

    policies = cli._batch_policy_registry()
    plan = BatchPlanner(catalog, policies, watchlist=watchlist).plan(
        site="kadocomi", now=now_jst()
    )
    assert len(plan.candidates) == 1
    candidate = plan.candidates[0]
    assert candidate.locator == EPISODE_URL
    assert candidate.external_id == f"{WORK_ID}:{EPISODE_ID}"
    assert candidate.access_strategy == "direct"
    assert candidate.consumes_quota is False and candidate.quota_resource is None
    executor = BatchExecutor(
        catalog,
        policies,
        cli._batch_adapter_registry({}),
        watchlist=watchlist,
        library_dir=tmp_path / "library",
        runtime_settings=SiteRuntimeSettings(page_turn_delay_ms=0),
    )
    return catalog, plan, candidate, executor, images


@pytest.mark.parametrize(
    "reader_layout",
    [
        "paired",
        "mixed_final",
        "mixed_final_with_recommendation",
        "beginning_pr",
        "beginning_pr_mixed_final",
        "beginning_pr_final_pr",
        "content_first_final_pr",
        "paired_first_double_end",
        "paired_first_final_pr",
        "paired_first_final_pr_no_recommendation",
        "paired_first_pr_end",
        "direct_first_final_pr",
        "direct_first_final_pr_no_recommendation",
        "direct_first_pr_end",
        "direct_first_pr_secondary_end",
        "paired_first_pr_secondary_end",
        "direct_first_double_end",
        "direct_first_mixed_final",
        "direct_first_mixed_final_with_recommendation",
        "paired_first_mixed_final",
        "direct_first_paired_end",
        "direct_first_single_page",
        "direct_first_paired_end_no_recommendation",
        "paired_first_paired_end",
        "direct_first_secondary_end",
        "paired_first_secondary_end",
        "direct_first_final_pr_bridge_secondary_end",
        "content_first_final_pr_bridge",
        "content_first_final_pr_bridge_no_recommendation",
        "beginning_end_final_pr_bridge",
        "content_first_pr_pair_bridge",
        "beginning_end_pr_pair_bridge",
        "content_first_pr_pair_end_bridge",
        "direct_first_pr_pair_double_end",
        "direct_first_pr_pair_recommendation",
        "direct_first_pr_pair_bridge",
        "direct_first_pr_pair_bridge_single",
        "paired_first_pr_pair_bridge",
        "direct_first_pr_end_with_recommendation",
        "direct_first_pr_end_single_page",
        "direct_first_final_pr_bridge_no_recommendation",
        *DECEMBER_SHORT_AND_PR_LAYOUTS,
    ],
)
@pytest.mark.parametrize("reader_build", ["legacy", "20261118", "20261220"])
async def test_kadocomi_batch_discovers_captures_packages_and_completes(
    browser_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reader_layout: str,
    reader_build: str,
) -> None:
    catalog, _plan, candidate, executor, images = await _seed_kadocomi_batch_candidate(
        browser_page, tmp_path, monkeypatch,
        reader_layout=reader_layout, reader_build=reader_build,
    )
    main_document_urls = _watch_main_document_requests(browser_page)

    result = await executor.execute_candidate(
        browser_page,
        candidate,
        output_root=tmp_path / "batch-output",
        library_dir=tmp_path / "library",
        max_pages=50,
        now=now_jst(),
    )

    item = catalog.get_item(candidate.item_id)
    source = catalog.get_source(candidate.source_id)
    run = catalog.get_crawl_run(result.crawl_run_id)
    artifacts = catalog.list_artifacts(item_id=item.id)
    work = catalog.get_work(item.work_id)
    assert result.stop_reason == "end" and result.page_count == len(images)
    assert main_document_urls == [EPISODE_URL]
    if reader_layout in DECEMBER_SHORT_AND_PR_LAYOUTS:
        terminal = await browser_page.evaluate("window.__kadocomiNativeCaptureV1.snapshot()")
        assert terminal["activeIndex"] == DECEMBER_SHORT_AND_PR_LAYOUTS[reader_layout][1]
    if reader_layout in {
        "direct_first_pr_end_with_recommendation", "direct_first_pr_end_single_page",
        "direct_first_final_pr_bridge_no_recommendation",
    }:
        terminal = await browser_page.evaluate("window.__kadocomiNativeCaptureV1.snapshot()")
        end_index = {
            "direct_first_pr_end_with_recommendation": 3,
            "direct_first_pr_end_single_page": 2,
            "direct_first_final_pr_bridge_no_recommendation": 6,
        }[reader_layout]
        assert terminal["activeIndex"] == end_index
        assert terminal["markerSlideIndexes"] == [end_index - 1, end_index, end_index]
        assert await browser_page.evaluate("window.__beginningKeyCount") == 1
        if reader_layout == "direct_first_final_pr_bridge_no_recommendation":
            assert await browser_page.evaluate("window.__sequenceKeyCounts") == {"4": 1, "5": 1}
        else:
            assert await browser_page.evaluate("window.__finalPrKeyCount") == 1
    assert item.status == "completed" and item.completed_at is not None
    assert work.title == WORK_TITLE
    assert item.order_label == EPISODE_LABEL
    assert source.available is True and source.access_mode == "free"
    assert source.quota_started_at is None and source.access_granted_until is None
    assert source.display_position is None
    assert run.status == "succeeded" and run.stop_reason == "end" and run.page_count == len(images)
    assert run.locator_snapshot == EPISODE_URL
    assert run.external_id_snapshot == f"{WORK_ID}:{EPISODE_ID}"
    assert len(artifacts) == 1
    assert (artifacts[0].format, artifacts[0].state) == ("zip", "present")
    assert result.archive_path.is_file()
    assert WORK_TITLE in result.archive_path.name
    assert EPISODE_LABEL in result.archive_path.name
    with ZipFile(result.archive_path) as archive:
        members = archive.namelist()
        assert members == [f"page-{index:04d}.webp" for index in range(1, len(images) + 1)]
        assert [archive.read(member) for member in members] == images
        for member in members:
            with Image.open(io.BytesIO(archive.read(member))) as image:
                assert image.format == "WEBP"
                assert image.size == (16, 12)
    status = json.loads(result.status_path.read_text(encoding="utf-8"))
    assert status["status"] == "completed" and status["page_count"] == len(images)
    second_plan = BatchPlanner(
        catalog,
        executor.policies,
        watchlist=WatchlistService(tmp_path / "watchlist.yaml"),
    ).plan(
        site="kadocomi", now=now_jst()
    )
    assert all(entry.item_id != item.id for entry in second_plan.candidates)
    assert any(entry.item_id == item.id and entry.reason == "completed" for entry in second_plan.skipped)


@pytest.mark.parametrize(
    "failure",
    [
        "http_404",
        "http_500_with_viewer",
        "nonrender",
        "foreign_client_navigation",
        "missing_end",
        "mixed_missing_marker",
        "mixed_final_no_arrow",
        "mixed_rec_final_no_arrow",
        "beginning_missing_pr",
        "beginning_wrong_owner",
        "beginning_no_arrow",
        "beginning_skip",
        "beginning_mixed_final_no_arrow",
        "beginning_final_pr_missing_final_pr",
        "beginning_final_pr_wrong_final_owner",
        "beginning_final_pr_missing_recommendation",
        "beginning_final_pr_entry_skip",
        "beginning_final_pr_final_no_arrow",
        "beginning_final_pr_final_skip",
        "beginning_final_pr_async_mutation",
        "double_end_final_pr_missing",
        "double_end_final_pr_wrong_owner",
        "double_end_final_pr_wrong_class",
        "double_end_final_pr_wrong_type",
        "double_end_final_pr_wrong_number",
        "double_end_final_pr_duplicate",
        "double_end_second_end_missing",
        "double_end_second_end_wrong_number",
        "double_end_secondary_extra",
        "double_end_content_at_second_end",
        "double_end_final_slot_missing",
        "double_end_first_singleton",
        "double_end_extra_after_end",
        "double_end_none",
        "double_end_skip",
        "double_end_async_mutation",
        *[f"bridge_{fault}" for fault in (
            "final_pr_missing", "final_pr_wrong_owner", "final_pr_wrong_number",
            "final_pr_duplicate", "bridge_end_missing", "bridge_end_wrong_number",
            "content_at_bridge", "content_at_end", "first_singleton", "extra_after_end",
            "none", "skip", "async_mutation", "early_end",
        )],
        *[f"paired_final_{fault}" for fault in (
            "final_pr_missing", "final_pr_wrong_owner", "final_pr_wrong_number",
            "final_pr_duplicate", "first_singleton", "content_at_second_end",
            "extra_after_end", "final_slot_missing", "none", "skip", "async_mutation",
        )],
        *[f"direct_first_{fault}" for fault in (
            "missing_root", "wrong_class", "duplicate_root", "duplicate_canvas", "direct_later", "entry_none", "entry_skip",
            "final_pr_missing", "final_pr_wrong_number", "final_pr_wrong_owner", "async_mutation", "secondary_outside",
        )],
        *[f"direct_no_rec_{fault}" for fault in (
            "missing_root", "duplicate_canvas", "final_pr_missing", "final_pr_wrong_number",
            "final_pr_wrong_owner", "final_pr_duplicate", "final_slot_missing", "async_mutation",
            "missing_end", "wrong_end", "content_at_end", "extra_after_end", "none", "skip",
        )],
        *[f"secondary_{style}_{fault}" for style in ("direct", "paired") for fault in (
            "missing_marker", "moved_marker", "duplicate_marker", "wrong_marker_n",
            "secondary_missing", "secondary_duplicate", "content_at_recommendation", "extra_after_recommendation",
        )],
        *[f"sequence_{layout}_{fault}" for layout in (
            "direct_first_final_pr_bridge_with_recommendation", "paired_first_final_pr_bridge",
            "direct_first_pr_pair", "paired_first_pr_pair",
        ) for fault in (
            "missing_pr", "duplicate_pr", "wrong_number", "wrong_owner", "content_at_bridge",
            "wrong_end", "extra_slide", "first_none", "first_skip", "async_pr",
        )],
        *[f"sequence_{layout}_{fault}" for layout in (
            "direct_first_final_pr_bridge_with_recommendation", "direct_first_pr_pair", "paired_first_pr_pair",
        ) for fault in (
            "secondary_missing", "secondary_wrong_owner", "secondary_wrong_number",
            "secondary_outside", "content_at_recommendation",
        )],
        *[f"sequence_{layout}_{fault}" for layout in (
            "direct_first_final_pr_bridge_with_recommendation", "paired_first_final_pr_bridge",
        ) for fault in ("second_none", "second_skip")],
        "sequence_paired_first_final_pr_bridge_first_singleton",
        "sequence_paired_first_final_pr_bridge_unobserved_recommendation",
        "sequence_paired_first_final_pr_bridge_final_pair",
        "sequence_direct_first_final_pr_bridge_with_recommendation_final_pair",
        *[f"sequence_{layout}_{fault}" for layout in (
            "direct_first_pr_pair_double_end", "direct_first_pr_pair_recommendation",
            "direct_first_final_pr_bridge_secondary_end",
            "direct_first_pr_pair_bridge", "paired_first_pr_pair_bridge",
            "paired_first_pr_pair_bridge_with_recommendation",
        ) for fault in (
            "missing_pr", "duplicate_pr", "wrong_number", "wrong_owner", "content_at_bridge",
            "wrong_end", "extra_slide", "first_none", "first_skip", "second_none", "second_skip", "async_pr",
        )],
        *[f"sequence_direct_first_final_pr_bridge_secondary_end_{fault}" for fault in (
            "secondary_missing", "secondary_duplicate", "secondary_wrong_owner",
            "secondary_wrong_number", "secondary_outside", "final_missing", "final_pair", "duplicate_main",
        )],
        *[f"sequence_{layout}_{fault}" for layout in (
            "direct_first_pr_pair_bridge_with_recommendation",
            "paired_first_pr_pair_bridge_with_recommendation",
        ) for fault in (
            "secondary_missing", "secondary_wrong_owner", "secondary_wrong_number",
            "content_at_recommendation", "extra_slide", "second_skip",
        ) if layout.startswith("direct_") or fault not in {"extra_slide", "second_skip"}],
        "sequence_direct_first_two_pr_pairs_wrong_number",
        "sequence_direct_first_two_pr_pairs_second_none",
        *[f"sequence_paired_first_two_pr_pairs_{fault}" for fault in (
            "wrong_number", "content_at_recommendation", "first_none", "second_none",
        )],
        "sequence_direct_first_single_page_double_end_entry_skip",
        "sequence_direct_first_final_pr_two_bridges_second_skip",
        *[f"sequence_{layout}_{fault}" for layout in (
            "direct_first_two_pr_pairs_end_bridge", "direct_first_final_pr_two_pairs_double_end",
            "direct_first_final_pr_two_pairs_recommendation", "paired_first_final_pr_two_pairs_recommendation",
        ) for fault in (
            "missing_pr", "duplicate_pr", "wrong_owner", "wrong_number", "content_at_last_bridge",
            "wrong_end", "extra_after_end", "first_skip", "second_skip", "third_skip", "third_none",
        )],
        "sequence_direct_first_final_pr_two_pairs_recommendation_secondary_missing",
        "sequence_paired_first_final_pr_two_pairs_recommendation_content_at_recommendation",
        "sequence_paired_first_final_pr_two_bridges_with_recommendation_content_at_recommendation",
        *[f"sequence_content_first_final_pr_bridge_{fault}" for fault in (
            "first_end_missing", "first_end_wrong_owner", "wrong_end", "wrong_owner",
            "secondary_missing", "final_pair", "content_at_bridge",
            "first_none", "first_skip", "second_none", "second_skip", "async_pr",
        )],
        *[f"sequence_content_first_final_pr_bridge_no_recommendation_{fault}" for fault in (
            "wrong_end", "secondary_extra", "extra_slide", "second_skip",
        )],
        *[f"sequence_direct_first_final_pr_bridge_no_recommendation_{fault}" for fault in (
            "wrong_number", "wrong_owner", "content_at_bridge", "first_skip", "second_none",
        )],
        "short_direct_pr_end_entry_skip",
        "direct_pr_end_recommendation_missing",
        "direct_pr_end_recommendation_numbered",
        *[f"sequence_beginning_end_final_pr_bridge_{fault}" for fault in (
            "entry_missing_marker", "entry_numbered_marker", "entry_outside_root", "entry_hidden_marker",
            "entry_zero_height", "entry_none", "entry_skip", "wrong_end", "first_skip", "second_skip",
        )],
        *[f"sequence_content_first_pr_pair_bridge_{fault}" for fault in (
            "first_end_missing", "wrong_end", "wrong_owner", "duplicate_pr", "secondary_missing",
            "content_at_bridge", "skip_bridge", "first_none", "first_skip", "async_pr",
        )],
        *[f"sequence_beginning_end_pr_pair_bridge_{fault}" for fault in (
            "entry_missing_marker", "entry_outside_root", "entry_numbered_marker", "entry_hidden_marker", "entry_skip",
            "wrong_owner", "content_at_bridge", "secondary_missing", "secondary_duplicate", "secondary_wrong_number",
            "secondary_outside", "skip_bridge", "first_none", "first_skip",
        )],
        *[f"sequence_content_first_pr_pair_end_bridge_{fault}" for fault in (
            "first_end_missing", "first_end_wrong_owner", "duplicate_pr", "wrong_owner",
            "content_at_bridge", "wrong_end", "secondary_extra", "extra_slide",
            "first_none", "first_skip", "second_none", "second_skip",
        )],
        *[f"sequence_content_first_end_final_pr_{fault}" for fault in (
            "first_end_wrong_owner", "final_pr_wrong_number", "content_at_end", "secondary_missing", "final_skip",
        )],
        *[f"sequence_content_first_pr_pair_end_bridge_singleton_{fault}" for fault in (
            "content_at_last_bridge", "extra_pr_pair", "second_skip",
        )],
        *[f"sequence_content_first_pr_pair_end_bridge_six_spreads_{fault}" for fault in (
            "duplicate_pr", "content_at_last_bridge", "third_skip",
        )],
        *[f"sequence_beginning_end_pr_pair_end_bridge_{fault}" for fault in (
            "entry_missing_marker", "entry_outside_root", "entry_skip", "wrong_owner",
            "content_at_bridge", "first_skip", "second_none",
        )],
        *[f"sequence_content_first_final_pr_pair_double_end_{fault}" for fault in (
            "first_end_missing", "wrong_number", "content_at_bridge", "wrong_end",
            "first_skip", "second_skip",
        )],
        *[f"sequence_content_first_final_pr_pair_recommendation_{fault}" for fault in (
            "first_end_missing", "wrong_owner", "final_pair", "secondary_missing", "second_skip",
            "secondary_zero_height",
        )],
        *[f"sequence_beginning_end_final_pr_pair_recommendation_{fault}" for fault in (
            "entry_missing_marker", "entry_outside_root", "entry_skip", "wrong_number",
            "content_at_bridge", "secondary_duplicate", "secondary_outside", "first_skip", "second_none",
        )],
        *[f"direct_mixed_{fault}" for fault in (
            "missing_root", "duplicate_root", "entry_none", "entry_skip", "missing_marker",
            "wrong_number", "content_at_end", "extra_after_end", "none", "skip", "unexpected_pr", "async_pr",
        )],
        *[f"direct_mixed_rec_{fault}" for fault in (
            "missing_root", "missing_marker", "wrong_number", "content_at_end",
            "secondary_missing", "secondary_duplicate", "secondary_wrong_owner",
            "content_at_recommendation", "extra_after_recommendation", "none", "skip",
            "unexpected_pr", "async_pr",
        )],
        *[f"paired_mixed_{fault}" for fault in (
            "missing_marker", "wrong_number", "content_at_end", "extra_after_end", "none", "skip", "unexpected_pr",
        )],
        *[f"direct_paired_{fault}" for fault in (
            "missing_root", "duplicate_canvas", "entry_skip", "content_at_end", "secondary_missing",
            "secondary_duplicate", "secondary_outside", "content_at_second_end", "extra_after_end", "unexpected_pr", "async_pr",
            "final_none", "final_skip",
        )],
        *[f"direct_double_{fault}" for fault in (
            "missing_root", "wrong_class", "duplicate_root", "duplicate_canvas", "direct_later",
            "entry_none", "entry_skip", "early_end", "second_end_missing",
            "second_end_wrong_number", "content_at_end", "content_at_second_end",
            "final_singleton", "extra_after_end", "unexpected_pr", "async_pr",
            "final_none", "final_skip",
        )],
        *[f"direct_bridge_{fault}" for fault in (
            "missing_root", "wrong_class", "duplicate_root", "duplicate_canvas", "direct_later",
            "entry_none", "entry_skip", "final_pr_missing", "final_pr_wrong_owner",
            "final_pr_wrong_number", "final_pr_duplicate", "bridge_end_missing",
            "bridge_end_wrong_number", "content_at_bridge", "content_at_end", "extra_after_end",
            "none", "skip", "async_mutation", "early_end",
        )],
        *[f"{prefix}{fault}" for prefix in ("pr_secondary_", "paired_pr_secondary_") for fault in (
            "missing_root", "duplicate_canvas", "entry_skip", "early_end",
            "final_pr_missing", "final_pr_wrong_owner", "final_pr_wrong_class",
            "final_pr_wrong_type", "final_pr_wrong_number", "final_pr_duplicate",
            "bridge_end_missing", "bridge_end_wrong_number", "content_at_bridge",
            "content_at_end", "extra_after_end", "final_singleton",
            "secondary_missing", "secondary_duplicate", "secondary_wrong_owner",
            "secondary_wrong_number", "secondary_outside",
            "none", "skip", "async_mutation",
        ) if prefix == "pr_secondary_" or fault not in {"missing_root", "duplicate_canvas", "entry_skip"}],
        "paired_pr_secondary_first_singleton",
        "paired_pr_secondary_reverse_spread",
        *[f"paired_no_rec_{fault}" for fault in (
            "first_singleton", "final_slot_missing", "final_pair", "missing_end",
            "wrong_end", "content_at_end", "extra_after_end", "secondary_extra",
            "final_pr_missing", "final_pr_wrong_owner", "final_pr_wrong_class",
            "final_pr_wrong_type", "final_pr_wrong_number", "final_pr_duplicate",
            "none", "skip", "async_mutation", "early_end", "reverse_spread",
        )],
    ],
)
async def test_kadocomi_batch_runtime_failures_leave_item_pending_without_zip(
    browser_page: Page,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    from screenshot_crawler.site_adapters.kadocomi import adapter as kadocomi_adapter

    catalog, _plan, candidate, executor, images = await _seed_kadocomi_batch_candidate(
        browser_page, tmp_path, monkeypatch
    )
    await browser_page.unroute_all()
    options: dict[str, object] = {}
    if failure == "short_direct_pr_end_entry_skip":
        images = _fixture_images(1)
        options.update(reader_layout="direct_first_pr_end_single_page", beginning_key_behavior="skip")
    elif failure.startswith("direct_pr_end_recommendation_"):
        images = _fixture_images(3)
        options.update(
            reader_layout="direct_first_pr_end_with_recommendation",
            final_pr_fault="secondary_missing" if failure.endswith("_missing") else "secondary_wrong_number",
        )
    elif failure.startswith("paired_no_rec_"):
        suffix = failure.removeprefix("paired_no_rec_")
        images = _fixture_images(5)
        options["reader_layout"] = "paired_first_final_pr_no_recommendation"
        options["reader_build"] = "20261118"
        monkeypatch.setattr(kadocomi_adapter, "VIEWER_READY_TIMEOUT_SECONDS", 0.7)
        monkeypatch.setattr(kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 0.7)
        if suffix in {"none", "skip"}:
            options["final_pr_key_behavior"] = suffix
        elif suffix == "async_mutation":
            options["final_pr_mutate_during_capture"] = True
        elif suffix == "early_end":
            options["skip_to_end"] = True
        elif suffix == "reverse_spread":
            options["reverse_spread"] = True
        else:
            options["final_pr_fault"] = suffix
    elif failure.startswith(("pr_secondary_", "paired_pr_secondary_")):
        paired = failure.startswith("paired_")
        suffix = failure.removeprefix("paired_").removeprefix("pr_secondary_")
        images = _fixture_images(4 if paired else 5)
        options["reader_layout"] = "paired_first_pr_secondary_end" if paired else "direct_first_pr_secondary_end"
        options["reader_build"] = "20261118"
        monkeypatch.setattr(kadocomi_adapter, "VIEWER_READY_TIMEOUT_SECONDS", 0.8)
        monkeypatch.setattr(kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 0.8)
        if suffix in {"missing_root", "duplicate_canvas"}:
            options["beginning_fault"] = suffix
        elif paired and suffix == "early_end":
            options["skip_to_end"] = True
        elif suffix == "reverse_spread":
            options["reverse_spread"] = True
        elif suffix in {"entry_skip", "early_end"}:
            options["beginning_key_behavior"] = "skip" if suffix == "entry_skip" else "end"
        elif suffix in {"none", "skip"}:
            options["final_pr_key_behavior"] = suffix
        elif suffix == "async_mutation":
            options["final_pr_mutate_during_capture"] = True
        else:
            options["final_pr_fault"] = suffix
    elif failure.startswith("secondary_"):
        style = "direct" if failure.startswith("secondary_direct_") else "paired"
        suffix = failure.removeprefix(f"secondary_{style}_")
        options["reader_layout"] = f"{style}_first_secondary_end"
        options["mixed_fault"] = suffix
        images = _fixture_images((4 if style == "direct" else 3) + int(suffix == "content_at_recommendation"))
        monkeypatch.setattr(kadocomi_adapter, "VIEWER_READY_TIMEOUT_SECONDS", 0.8)
    elif failure.startswith("sequence_"):
        layout = next(name for name in sorted((
            *DECEMBER_SHORT_AND_PR_LAYOUTS,
            "direct_first_pr_pair_double_end", "direct_first_pr_pair_recommendation",
            "direct_first_final_pr_bridge_secondary_end", "direct_first_final_pr_bridge_no_recommendation",
            "content_first_final_pr_bridge_no_recommendation", "content_first_final_pr_bridge",
            "beginning_end_final_pr_bridge", "content_first_pr_pair_bridge", "beginning_end_pr_pair_bridge",
            "content_first_pr_pair_end_bridge",
            "direct_first_pr_pair_bridge_with_recommendation",
            "direct_first_pr_pair_bridge", "paired_first_pr_pair_bridge",
        ), key=len, reverse=True) if failure.startswith(f"sequence_{name}_"))
        suffix = failure.removeprefix(f"sequence_{layout}_")
        options["reader_layout"] = layout
        if layout == "paired_first_pr_pair_bridge_with_recommendation":
            options["reader_build"] = "20261220"
        if layout in DECEMBER_SHORT_AND_PR_LAYOUTS:
            images = _fixture_images(DECEMBER_SHORT_AND_PR_LAYOUTS[layout][0])
        elif layout in {"beginning_end_final_pr_bridge", "content_first_pr_pair_bridge"}:
            images = _fixture_images(11)
        elif layout.startswith("content_first_final_pr_bridge") or layout == "beginning_end_pr_pair_bridge":
            images = _fixture_images(8)
        elif layout == "content_first_pr_pair_end_bridge":
            images = _fixture_images(7)
        elif layout in {
            "direct_first_pr_pair_double_end", "direct_first_pr_pair_recommendation",
            "direct_first_final_pr_bridge_secondary_end", "direct_first_final_pr_bridge_no_recommendation",
        }:
            images = _fixture_images(6)
        else:
            images = _fixture_images(5 if layout.startswith("direct_first_") else 4)
        if suffix in {"entry_none", "entry_skip"}:
            options["beginning_key_behavior"] = suffix.removeprefix("entry_")
        elif suffix.startswith("entry_"):
            options["beginning_fault"] = suffix.removeprefix("entry_")
        elif layout == "content_first_end_final_pr" and suffix == "final_skip":
            options["final_pr_key_behavior"] = "skip"
        elif suffix != "async_pr":
            options["final_pr_fault"] = suffix
        monkeypatch.setattr(
            kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 2.0 if suffix == "third_skip" else 0.8,
        )
        monkeypatch.setattr(
            kadocomi_adapter, "VIEWER_READY_TIMEOUT_SECONDS", 2.0 if suffix == "entry_zero_height" else 0.8
        )
    elif failure.startswith(("direct_mixed_", "paired_mixed_", "direct_paired_")):
        prefix = next(p for p in ("direct_mixed_rec_", "direct_mixed_", "paired_mixed_", "direct_paired_") if failure.startswith(p))
        options["reader_layout"] = {"direct_mixed_rec_": "direct_first_mixed_final_with_recommendation", "direct_mixed_": "direct_first_mixed_final", "paired_mixed_": "paired_first_mixed_final", "direct_paired_": "direct_first_paired_end"}[prefix]
        suffix = failure.removeprefix(prefix)
        images = _fixture_images((4 if prefix.startswith("direct_mixed_") else (3 if prefix == "paired_mixed_" else 5)) + int(prefix == "direct_mixed_rec_" and suffix in {"content_at_end", "content_at_recommendation"}))
        if suffix.startswith("entry_"):
            options["beginning_key_behavior"] = suffix.removeprefix("entry_")
        elif suffix in {"missing_root", "duplicate_root", "duplicate_canvas"}:
            options["beginning_fault"] = suffix
        elif suffix in {"none", "skip"}:
            options["mixed_key_behavior"] = suffix
        elif prefix != "direct_paired_" and suffix not in {"unexpected_pr", "async_pr"}:
            options["mixed_fault"] = {"wrong_number": "wrong_marker_n", "extra_after_end": "extra_slide"}.get(suffix, suffix)
        elif suffix not in {"unexpected_pr", "async_pr", "final_none", "final_skip"}:
            options["final_pr_fault"] = suffix
        monkeypatch.setattr(kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 0.5)
    elif failure.startswith("direct_double_"):
        images = _fixture_images(5)
        options["reader_layout"] = "direct_first_double_end"
        suffix = failure.removeprefix("direct_double_")
        if suffix.startswith("entry_"):
            options["beginning_key_behavior"] = suffix.removeprefix("entry_")
        elif suffix == "early_end":
            options["beginning_key_behavior"] = "end"
        elif suffix in {"missing_root", "wrong_class", "duplicate_root", "duplicate_canvas", "direct_later"}:
            options["beginning_fault"] = suffix
        elif suffix not in {"unexpected_pr", "async_pr", "final_none", "final_skip"}:
            options["final_pr_fault"] = suffix
        monkeypatch.setattr(kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 0.5)
    elif failure.startswith("direct_no_rec_"):
        images = _fixture_images(6)
        options["reader_layout"] = "direct_first_final_pr_no_recommendation"
        suffix = failure.removeprefix("direct_no_rec_")
        monkeypatch.setattr(kadocomi_adapter, "VIEWER_READY_TIMEOUT_SECONDS", 0.5)
        monkeypatch.setattr(kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 0.5)
        if suffix in {"missing_root", "duplicate_canvas"}:
            options["beginning_fault"] = suffix
        elif suffix in {"none", "skip"}:
            options["final_pr_key_behavior"] = suffix
        elif suffix == "async_mutation":
            options["final_pr_mutate_during_capture"] = True
        else:
            options["final_pr_fault"] = suffix
    elif failure.startswith(("direct_first_", "direct_bridge_")):
        bridge = failure.startswith("direct_bridge_")
        images = _fixture_images(5 if bridge else 4)
        options["reader_layout"] = "direct_first_pr_end" if bridge else "direct_first_final_pr"
        suffix = failure.removeprefix("direct_bridge_" if bridge else "direct_first_")
        if suffix.startswith("entry_"):
            options["beginning_key_behavior"] = suffix.removeprefix("entry_")
            monkeypatch.setattr(kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 0.5)
        elif suffix in {"missing_root", "wrong_class", "duplicate_root", "duplicate_canvas", "direct_later"}:
            options["beginning_fault"] = suffix
        elif suffix == "async_mutation":
            options["final_pr_mutate_during_capture"] = True
        elif bridge and suffix in {"none", "skip"}:
            options["final_pr_key_behavior"] = suffix
            monkeypatch.setattr(kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 0.5)
        elif bridge and suffix == "early_end":
            options["beginning_key_behavior"] = "end"
        else:
            options["final_pr_fault"] = suffix
    elif failure.startswith(("double_end_", "bridge_", "paired_final_")):
        prefix, layout, count = next(
            (prefix, layout, count) for prefix, layout, count in (
                ("double_end_", "paired_first_double_end", 3),
                ("bridge_", "paired_first_pr_end", 4),
                ("paired_final_", "paired_first_final_pr", 3),
            ) if failure.startswith(prefix)
        )
        images = _fixture_images(count)
        options["reader_layout"] = layout
        suffix = failure.removeprefix(prefix)
        if suffix in {"none", "skip"}:
            options["final_pr_key_behavior"] = suffix
            monkeypatch.setattr(kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 0.5)
        elif suffix == "async_mutation":
            options["final_pr_mutate_during_capture"] = True
        elif suffix == "early_end":
            options["skip_to_end"] = True
        else:
            options["final_pr_fault"] = suffix
    elif failure.startswith("beginning_final_pr_"):
        images = _fixture_images(11)
        options["reader_layout"] = "beginning_pr_final_pr"
        suffix = failure.removeprefix("beginning_final_pr_")
        if suffix in {"missing_final_pr", "wrong_final_owner", "missing_recommendation"}:
            options["final_pr_fault"] = {
                "missing_final_pr": "final_pr_missing",
                "wrong_final_owner": "final_pr_wrong_owner",
                "missing_recommendation": "secondary_missing",
            }[suffix]
        elif suffix == "entry_skip":
            options["beginning_key_behavior"] = "skip"
        elif suffix == "final_no_arrow":
            options["final_pr_key_behavior"] = "none"
        elif suffix == "final_skip":
            options["final_pr_key_behavior"] = "skip"
        elif suffix == "async_mutation":
            options["final_pr_mutate_during_capture"] = True
    elif failure.startswith("beginning_mixed_"):
        images = _fixture_images(11)
        options["reader_layout"] = "beginning_pr_mixed_final"
    elif failure.startswith("mixed_rec_"):
        images = _fixture_images(20)
        options["reader_layout"] = "mixed_final_with_recommendation"
    elif failure.startswith("mixed_"):
        images = _fixture_images(38)
        options["reader_layout"] = "mixed_final"
    elif failure.startswith("beginning_"):
        images = _fixture_images(18)
        options["reader_layout"] = "beginning_pr"
    if failure == "http_404":
        options["episode_status"] = 404
    elif failure == "http_500_with_viewer":
        options["episode_status"] = 500
        options["http_error_with_viewer"] = True
    elif failure == "nonrender":
        options["nonrender"] = True
        monkeypatch.setattr(kadocomi_adapter, "VIEWER_READY_TIMEOUT_SECONDS", 0.2)
    elif failure == "foreign_client_navigation":
        options["client_navigate_foreign_episode"] = True
    elif failure == "missing_end":
        options["include_end"] = False
        monkeypatch.setattr(kadocomi_adapter, "VIEWER_READY_TIMEOUT_SECONDS", 0.2)
    elif failure == "mixed_missing_marker":
        options["mixed_fault"] = "missing_marker"
    elif failure in {
        "mixed_final_no_arrow",
        "mixed_rec_final_no_arrow",
        "beginning_mixed_final_no_arrow",
        "beginning_final_pr_final_no_arrow",
    }:
        if failure == "beginning_final_pr_final_no_arrow":
            options["final_pr_key_behavior"] = "none"
        else:
            options["mixed_key_behavior"] = "none"
        monkeypatch.setattr(kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 2.0)
    elif failure.startswith("beginning_"):
        if failure == "beginning_no_arrow":
            options["beginning_key_behavior"] = "none"
            monkeypatch.setattr(kadocomi_adapter, "PAGE_CHANGE_TIMEOUT_SECONDS", 2.0)
        elif failure == "beginning_skip":
            options["beginning_key_behavior"] = "skip"
        else:
            options["beginning_fault"] = failure.removeprefix("beginning_")
    await _install_reader_routes(browser_page, images, **options)
    if failure.startswith(("direct_double_", "direct_mixed_", "paired_mixed_", "direct_paired_", "sequence_")) and suffix in {"unexpected_pr", "async_pr", "final_none", "final_skip"}:
        script = {
            "unexpected_pr": """document.querySelectorAll('.splide__slide')[2].insertAdjacentHTML('beforeend',
                '<div class="_endOfBookWrapper_k9w27_34" data-type="pr" data-n="2" style="width:30px;height:30px"></div>');""",
            "async_pr": """const originalArrayBuffer = Blob.prototype.arrayBuffer;
                let mutated = false;
                Blob.prototype.arrayBuffer = async function(...args) {
                    if (mutated) return Reflect.apply(originalArrayBuffer, this, args);
                    mutated = true;
                    document.querySelectorAll('.splide__slide')[2].insertAdjacentHTML('beforeend',
                        '<div class="_endOfBookWrapper_k9w27_34" data-type="pr" data-n="2" style="width:30px;height:30px"></div>');
                    return Reflect.apply(originalArrayBuffer, this, args);
                };""",
            "final_none": """document.addEventListener('click', event => {
                if (document.querySelectorAll('.splide__slide')[2].classList.contains('is-active'))
                    event.stopImmediatePropagation();
                }, true);""",
            "final_skip": """document.addEventListener('click', event => {
                const slides = document.querySelectorAll('.splide__slide');
                if (slides[2].classList.contains('is-active')) {
                    event.stopImmediatePropagation();
                    slides[2].classList.remove('is-active'); slides[4].classList.add('is-active');
                }
                }, true);""",
        }[suffix]
        await browser_page.add_init_script("document.addEventListener('DOMContentLoaded', () => {" + script + "});")
    if failure == "foreign_client_navigation":
        _wait_for_foreign_client_navigation(browser_page, monkeypatch)
    main_document_urls = _watch_main_document_requests(browser_page)

    with pytest.raises(CandidateExecutionError) as candidate_error:
        await executor.execute_candidate(
            browser_page,
            candidate,
            output_root=tmp_path / "batch-output",
            library_dir=tmp_path / "library",
            max_pages=50,
            now=now_jst(),
        )

    item = catalog.get_item(candidate.item_id)
    assert item.status == "pending" and item.completed_at is None
    assert catalog.list_artifacts(item_id=item.id) == []
    runs = catalog.list_crawl_runs(item_id=item.id)
    assert len(runs) == 1 and runs[0].status == "failed"
    assert list((tmp_path / "library").rglob("*.zip")) == []
    if failure == "sequence_content_first_end_final_pr_final_skip":
        assert await browser_page.evaluate("window.__finalPrKeyCount") == 1
    if failure == "sequence_content_first_pr_pair_end_bridge_singleton_second_skip":
        assert await browser_page.evaluate("window.__sequenceKeyCounts") == {"1": 1, "2": 1}
    if failure == "sequence_content_first_pr_pair_end_bridge_six_spreads_third_skip":
        assert await browser_page.evaluate("window.__sequenceKeyCounts") == {"7": 1, "8": 1, "9": 1}
    if failure.startswith("sequence_") and suffix in {"first_none", "second_none", "third_none"}:
        counts = await browser_page.evaluate("window.__sequenceKeyCounts")
        assert set(counts.values()) == {1}
    if failure.startswith((
        "sequence_direct_first_final_pr_bridge_with_recommendation_", "sequence_paired_first_final_pr_bridge_",
        "sequence_direct_first_pr_pair_", "sequence_paired_first_pr_pair_",
        "sequence_direct_first_final_pr_bridge_secondary_end_", "sequence_content_first_final_pr_bridge_",
        "sequence_beginning_end_final_pr_bridge_", "sequence_content_first_pr_pair_bridge_",
        "sequence_beginning_end_pr_pair_bridge_", "sequence_content_first_pr_pair_end_bridge_",
        "sequence_beginning_end_pr_pair_end_bridge_", "sequence_content_first_final_pr_pair_double_end_",
        "sequence_content_first_final_pr_pair_recommendation_", "sequence_beginning_end_final_pr_pair_recommendation_",
    )) and suffix in {"first_skip", "second_skip"}:
        assert set((await browser_page.evaluate("window.__sequenceKeyCounts")).values()) == {1}
    if failure.startswith((
        "sequence_beginning_end_final_pr_bridge_entry_", "sequence_beginning_end_pr_pair_bridge_entry_",
        "sequence_beginning_end_pr_pair_end_bridge_entry_",
        "sequence_beginning_end_final_pr_pair_recommendation_entry_",
    )):
        keys = await browser_page.evaluate("window.__beginningKeyCount || 0")
        assert keys == int(suffix in {"entry_none", "entry_skip"})
    if failure == "sequence_beginning_end_final_pr_bridge_entry_zero_height":
        assert "beginning secondary END still has zero height" in str(candidate_error.value)
    if failure == "sequence_content_first_final_pr_pair_recommendation_secondary_zero_height":
        assert "recommendation secondary END geometry did not settle" in str(candidate_error.value)
        diagnostic = json.loads((candidate_error.value.diagnostics_dir / "metadata.json").read_text(encoding="utf-8"))
        capture = diagnostic["adapter_debug"]["kadocomi_capture"]
        assert capture["secondary_end_repolls"] == kadocomi_adapter.SECONDARY_END_LAYOUT_REPOLLS
    if failure == "sequence_beginning_end_final_pr_pair_recommendation_secondary_outside":
        assert "secondary END marker number or geometry is invalid" in str(candidate_error.value)
    if failure in {"direct_first_secondary_outside", "direct_paired_secondary_outside"}:
        assert "recommendation secondary END geometry did not settle" in str(candidate_error.value)
        assert await browser_page.evaluate("window.__beginningKeyCount || 0") == 0
        diagnostic = json.loads((candidate_error.value.diagnostics_dir / "metadata.json").read_text(encoding="utf-8"))
        capture = diagnostic["adapter_debug"]["kadocomi_capture"]
        assert capture["secondary_end_repolls"] == kadocomi_adapter.SECONDARY_END_LAYOUT_REPOLLS
        (box,) = capture["secondary_end_boxes"]
        assert box["x"] > box["slideWidth"]
    if failure in {"sequence_content_first_pr_pair_bridge_skip_bridge", "sequence_beginning_end_pr_pair_bridge_skip_bridge"}:
        end_index = "6" if failure.startswith("sequence_beginning_end") else "7"
        assert await browser_page.evaluate("window.__sequenceKeyCounts") is None
        assert await browser_page.locator(".splide__slide.is-active").get_attribute("data-slide") == end_index
    if failure in {"bridge_none", "direct_bridge_none", "pr_secondary_none", "pr_secondary_skip"}:
        assert await browser_page.evaluate("window.__finalPrKeyCount") == 1
    if failure in {"pr_secondary_none", "pr_secondary_skip", "paired_pr_secondary_none", "paired_pr_secondary_skip"}:
        assert await browser_page.evaluate("window.__finalPrKeyCount") == 1
        snapshot = await browser_page.evaluate("window.__kadocomiNativeCaptureV1.snapshot()")
        bridge_index = 2 if failure.startswith("paired_") else 3
        assert snapshot["activeIndex"] == (bridge_index if failure.endswith("_none") else 0)
    if failure in {"paired_no_rec_none", "paired_no_rec_skip"}:
        assert await browser_page.evaluate("window.__finalPrKeyCount") == 1
        snapshot = await browser_page.evaluate("window.__kadocomiNativeCaptureV1.snapshot()")
        assert snapshot["activeIndex"] == (2 if failure.endswith("_none") else 0)
    if failure in {"direct_no_rec_none", "direct_no_rec_skip"}:
        assert await browser_page.evaluate("window.__finalPrKeyCount") == 1
        snapshot = await browser_page.evaluate("window.__kadocomiNativeCaptureV1.snapshot()")
        assert snapshot["activeIndex"] == (3 if failure.endswith("_none") else 0)
    expected_navigation_paths = (
        [EPISODE_URL, f"{WORK_URL}/episodes/KC_0049150000400012_E"]
        if failure == "foreign_client_navigation"
        else [EPISODE_URL]
    )
    assert main_document_urls == expected_navigation_paths


@pytest.mark.parametrize("failure", ["inventory", "dialog", "cleanup"])
async def test_kadocomi_batch_isolates_verified_episode_inventory_failure(
    browser_page: Page, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    catalog, _, first, executor, _ = await _seed_kadocomi_batch_candidate(
        browser_page, tmp_path, monkeypatch,
    )
    later_item = catalog.create_item(ItemInput(order_label="999", order_key="999"), work_id=first.work_id)
    later_episode = "KC_0049150009900011_E"
    later_url = f"{WORK_URL}/episodes/{later_episode}"
    later_source = catalog.create_source(
        SourceInput("kadocomi", f"{WORK_ID}:{later_episode}", discovery_key=first.discovery_key,
                    available=True, access_mode="free"), item_id=later_item.id,
    )
    catalog.create_source_target(SourceTargetInput("web", later_url), source_id=later_source.id)
    plan = BatchPlanner(
        catalog, executor.policies, watchlist=WatchlistService(tmp_path / "watchlist.yaml"),
    ).plan(site="kadocomi")
    assert [entry.item_id for entry in plan.candidates] == [first.item_id, later_item.id]

    pages = []

    class Session:
        async def new_page(self):
            page = await browser_page.context.new_page()
            pages.append(page)
            if len(pages) == 1:
                await _install_reader_routes(
                    page, _fixture_images(6), reader_layout="direct_first_final_pr_bridge_secondary_end",
                    reader_build="20261118", final_pr_fault="wrong_number" if failure != "dialog" else None,
                    metadata_fault="dialog" if failure == "dialog" else None,
                )
            else:
                await _install_reader_routes(page, _fixture_images(3))
            return page

        async def close_page(self, page):
            if failure != "cleanup":
                await page.close()

    args = SimpleNamespace(
        output_root=tmp_path / "o", library_dir=tmp_path / "library", max_pages=10,
        max_same_content=3, failed_item_ids=set(),
    )
    metrics = BatchMetricsWriter(tmp_path / "m", site="kadocomi")
    try:
        operation = cli._execute_batch_candidates(
            args, Session(), executor, plan.candidates, phase="fixture", metrics=metrics,
            inter_candidate_delay_ms=0,
        )
        if failure == "inventory":
            assert await operation == (2, True)
            assert args.failed_item_ids == {first.item_id} and len(pages) == 2
            assert catalog.get_item(later_item.id).status == "completed"
            with ZipFile(catalog.list_artifacts(item_id=later_item.id)[0].locator) as archive:
                assert [archive.read(name) for name in archive.namelist()] == _fixture_images(3)
        else:
            with pytest.raises(CandidateExecutionError) as caught:
                await operation
            assert type(caught.value.__cause__) is UnknownPageStateError
            assert args.failed_item_ids == set() and len(pages) == 1
            assert catalog.list_crawl_runs(item_id=later_item.id) == []
        metrics.finish()
    finally:
        metrics.close()
        for page in pages:
            if not page.is_closed():
                await page.close()

    first_runs = catalog.list_crawl_runs(item_id=first.item_id)
    assert len(first_runs) == 1 and first_runs[0].status == "failed"
    assert catalog.get_item(first.item_id).status == "pending"
    assert catalog.list_artifacts(item_id=first.item_id) == []
    rows = [json.loads(line) for line in metrics.path.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["retry_count"] == 0 and rows[-1]["candidates_failed"] == 1
    recorded = next(row for row in rows if row.get("result") == "failed")
    assert recorded["crawl_run_id"] == first_runs[0].id
    if failure == "dialog":
        assert recorded["error_type"] == "UnknownPageStateError"
        return
    assert recorded["error_type"] == "UnknownPageStateError"
    diagnostics = Path(recorded["diagnostics_dir"])
    details = json.loads((diagnostics / "metadata.json").read_text(encoding="utf-8"))
    diagnostic = details["adapter_debug"]["kadocomi_capture"]
    assert diagnostic["mode"] == "initial_inventory_failed"
    assert diagnostic["inventory"]["content_counts"] == [1, 2, 2, 1, 0, 0]
    assert diagnostic["inventory"]["pr"] == [["?", 3], ["1", 4]]
    assert details["saved_pages"] == 0
    assert "inventory=" in (diagnostics / "error.txt").read_text(encoding="utf-8")


async def test_kadocomi_adapter_rejects_auto_quota_and_locator_fallback(browser_page: Page) -> None:
    adapter = KadocomiAdapter()
    with pytest.raises(UnsupportedAccessStrategyError):
        await adapter.configure_run(browser_page, "auto")
    with pytest.raises(UnsupportedAccessStrategyError):
        await adapter.configure_run(browser_page, "quota")
    with pytest.raises(UnsupportedAccessStrategyError):
        await adapter.configure_quota_resource(browser_page, "ticket")
    with pytest.raises(UnknownPageStateError, match="screenshot fallback"):
        await adapter.get_capture_targets(browser_page)
