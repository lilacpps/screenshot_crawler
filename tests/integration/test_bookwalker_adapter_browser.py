import base64
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from PIL import Image
from playwright.async_api import Browser, Page

import screenshot_crawler.site_adapters.bookwalker.adapter as bookwalker_adapter_module
import screenshot_crawler.site_adapters.bookwalker.login as bookwalker_login_module
from screenshot_crawler.core.capture import CaptureResult
from screenshot_crawler.core.errors import PageChangeTimeoutError
from screenshot_crawler.core.fingerprint import fingerprint_bytes
from screenshot_crawler.core.models import ContentIdentity
from screenshot_crawler.core.resume import ResumeError
from screenshot_crawler.site_adapters.bookwalker.adapter import (
    _CROPPED_ONE_HOP_PIXEL_EXACT_COMPARISON_SCRIPT,
    _PIXEL_EXACT_COMPARISON_SCRIPT,
    BookWalkerAdapter,
    BookWalkerStrictEntryError,
)
from screenshot_crawler.site_adapters.bookwalker.login import (
    BookWalkerLoginError,
    login_bookwalker,
)
from screenshot_crawler.site_adapters.bookwalker.lossless_jpeg import (
    reconstruct_lossless_jpeg,
)
from screenshot_crawler.site_adapters.bookwalker.original_capture import candidate_from_jpeg
from screenshot_crawler.site_adapters.bookwalker.purchased_mapping import mapping_sha256

PRODUCT_ID = "6de7534d-7022-481d-b2d3-05f03f384454"
PRODUCT_URL = f"https://bookwalker.jp/de{PRODUCT_ID}/"
VIEWER_BASE = "https://viewer.bookwalker.jp/03/21/viewer.html"
FAST_STRICT_SETTLE_MS = 10
FAST_STRICT_POLL_INTERVAL_MS = 20

pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest_asyncio.fixture(loop_scope="module")
async def browser_page(integration_browser: Browser) -> Page:
    context = await integration_browser.new_context(viewport={"width": 800, "height": 600})
    page = await context.new_page()
    try:
        yield page
    finally:
        await page.close()
        await context.close()


def _viewer_html() -> str:
    return """
    <span id="pageSliderCounter">1 / 10</span>
    <div id="renderer">
      <div class="currentScreen">
        <canvas width="100" height="100" style="width:100px;height:100px" data-bookwalker-trace-id="synthetic-canvas"></canvas>
      </div>
    </div>
    <script>
      const canvas = document.querySelector('#renderer canvas');
      const context = canvas.getContext('2d');
      window.__bookwalkerCanvasIdentity = () => 'synthetic-canvas';
      window.__bookwalkerDirectOneHopGeometryState = () => ({
        canvasId: 'synthetic-canvas', contentVersion: 1,
      });
      context.fillStyle = 'rgb(20, 20, 20)';
      context.fillRect(0, 0, canvas.width, canvas.height);
    </script>
    """


def _control_html(
    *,
    action: str,
    text: str,
    entry: str,
    uuid: str | None = PRODUCT_ID,
    element: str = "a",
) -> str:
    uuid_attribute = f' data-uuid="{uuid}"' if uuid is not None else ""
    href = f'{VIEWER_BASE}?cid={PRODUCT_ID}&entry={entry}' if element == "a" else "#"
    return (
        f'<{element} data-action-label="{action}"{uuid_attribute} '
        f'href="{href}" target="_blank">{text}</{element}>'
    )


async def _goto_product(
    browser_page: Page, controls: str, *, product_url: str = PRODUCT_URL
) -> None:
    product_html = f"""
    <h1 class="t-c-product-main-data__title">作品</h1>
    <div id="js-read-check">{controls}</div>
    <div id="js-subscription-check"></div>
    """

    async def fulfill_product(route) -> None:
        if route.request.url == f"{PRODUCT_URL}?sample=2":
            destination = f"{VIEWER_BASE}?cid={PRODUCT_ID}&cty=1"
            await route.fulfill(content_type="text/html", body=(
                f"<script>location.href = {json.dumps(destination)};</script>"
            ))
            return
        await route.fulfill(content_type="text/html; charset=utf-8", body=product_html)

    async def fulfill_viewer(route) -> None:
        await route.fulfill(content_type="text/html", body=_viewer_html())

    await browser_page.route("https://bookwalker.jp/**", fulfill_product)
    await browser_page.route("https://viewer.bookwalker.jp/**", fulfill_viewer)
    await browser_page.goto(product_url)


async def _initialize_strict(
    browser_page: Page,
    strategy: str,
    controls: str,
    *,
    timeout_ms: int = 500,
    product_url: str = PRODUCT_URL,
    initial_settle_ms: int | None = None,
    poll_interval_ms: int | None = None,
) -> BookWalkerAdapter:
    await _goto_product(browser_page, controls, product_url=product_url)
    adapter = BookWalkerAdapter()
    adapter.read_link_wait_timeout_ms = timeout_ms
    if initial_settle_ms is not None:
        adapter.strict_entry_initial_settle_ms = initial_settle_ms
    if poll_interval_ms is not None:
        adapter.strict_candidate_poll_interval_ms = poll_interval_ms
    await adapter.configure_run(browser_page, strategy)  # type: ignore[arg-type]
    await adapter.initialize(browser_page)
    return adapter


@pytest.mark.parametrize("ink", ["blank", "sparse", "moved", "recolored"])
async def test_bookwalker_sparse_page_change_requires_stable_native_ink(
    browser_page: Page, ink: str
) -> None:
    # Artificial ink only: reproduce the retained 298/303 renderer dimensions,
    # where Chromium's 64x64 sample missed the real page's sparse text.
    await browser_page.set_content("""
      <span id="pageSliderCounter">298/303</span>
      <div id="renderer"><div class="currentScreen">
        <canvas width="2859" height="1479" style="width:800px;height:400px"></canvas>
      </div></div>
    """)
    await browser_page.evaluate("""ink => {
      const canvas = document.querySelector('canvas');
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = 'white'; ctx.fillRect(0, 0, canvas.width, canvas.height);
      if (ink !== 'blank') {
        ctx.fillStyle = 'black'; ctx.fillRect(1, 1, 1, 1);
      }
    }""", ink)
    sampled_ink = await browser_page.locator("canvas").evaluate("""canvas => {
      const probe = document.createElement('canvas'); probe.width = probe.height = 64;
      const ctx = probe.getContext('2d'); ctx.drawImage(canvas, 0, 0, 64, 64);
      return ctx.getImageData(0, 0, 64, 64).data.some(value => value < 245);
    }""")
    assert sampled_ink is False
    adapter = BookWalkerAdapter()
    adapter.page_change_timeout_ms = 900
    first = await adapter._canvas_signature(browser_page)
    assert first is not None
    assert first[1] == (0 if ink == "blank" else 1)
    assert (await adapter._initial_page_observation(browser_page))["signature"] == first
    if ink in {"moved", "recolored"}:
        await browser_page.evaluate("""ink => {
          setTimeout(() => {
            const ctx = document.querySelector('canvas').getContext('2d');
            ctx.fillStyle = 'white'; ctx.fillRect(1, 1, 1, 1);
            ctx.fillStyle = ink === 'recolored' ? 'red' : 'black';
            ctx.fillRect(ink === 'moved' ? 2 : 1, 1, 1, 1);
          }, 150);
        }""", ink)
    previous = ContentIdentity(page_id="297/303", page_number=297)
    if ink == "blank":
        with pytest.raises(PageChangeTimeoutError, match="did not finish loading"):
            await adapter.wait_for_change(browser_page, previous)
        assert adapter._last_render_ready_signature is None
    else:
        await adapter.wait_for_change(browser_page, previous)
        final = await adapter._canvas_signature(browser_page)
        assert final == adapter._last_render_ready_signature
        assert (await adapter._initial_page_observation(browser_page))["signature"] == final
        assert (final != first) is (ink in {"moved", "recolored"})


@pytest.mark.parametrize("paint_delay_ms", [150, 2300], ids=["fast-paint", "late-paint"])
async def test_bookwalker_initial_home_waits_for_new_pixels_after_counter(
    browser_page: Page, paint_delay_ms: int
) -> None:
    async def fulfill_viewer(route) -> None:
        await route.fulfill(content_type="text/html", body=_viewer_html())

    await browser_page.route("https://viewer.bookwalker.jp/**", fulfill_viewer)
    await browser_page.goto(f"{VIEWER_BASE}?cid={PRODUCT_ID}&entry=owned")
    await browser_page.evaluate(
        """
        () => {
          const counter = document.querySelector('#pageSliderCounter');
          const canvas = document.querySelector('#renderer canvas');
          const context = canvas.getContext('2d');
          const input = document.createElement('input');
          input.id = 'active-input';
          document.body.append(input);
          input.focus();
          window.__homePresses = 0;
          window.__paintScheduled = false;
          window.__paintDelayMs = __PAINT_DELAY_MS__;
          counter.textContent = '3 / 10';
          document.addEventListener('keydown', event => {
            if (event.key !== 'Home') return;
            window.__homePresses += 1;
            counter.textContent = '1 / 10';
            if (window.__paintScheduled) return;
            window.__paintScheduled = true;
            setTimeout(() => {
              context.fillStyle = 'rgb(30, 100, 200)';
              context.fillRect(0, 0, canvas.width, canvas.height);
            }, window.__paintDelayMs);
          });
        }
        """.replace("__PAINT_DELAY_MS__", str(paint_delay_ms))
    )

    adapter = BookWalkerAdapter()
    adapter.page_change_timeout_ms = 4_500
    await adapter.configure_run(browser_page, "auto")
    await adapter.initialize(browser_page)

    assert await browser_page.locator("#pageSliderCounter").inner_text() == "1 / 10"
    assert 1 <= await browser_page.evaluate("window.__homePresses") <= 2
    assert await browser_page.evaluate("window.__paintScheduled") is True
    assert await browser_page.evaluate("document.activeElement.id") != "active-input"


async def test_bookwalker_entry_only_does_not_rewind_reader_position(
    browser_page: Page,
) -> None:
    async def fulfill_viewer(route) -> None:
        await route.fulfill(content_type="text/html", body=_viewer_html())

    await browser_page.route("https://viewer.bookwalker.jp/**", fulfill_viewer)
    await browser_page.goto(f"{VIEWER_BASE}?cid={PRODUCT_ID}&entry=owned")
    await browser_page.evaluate(
        """
        () => {
          document.querySelector('#pageSliderCounter').textContent = '3 / 10';
          window.__homePresses = 0;
          document.addEventListener('keydown', event => {
            if (event.key === 'Home') window.__homePresses += 1;
          });
        }
        """
    )

    adapter = BookWalkerAdapter()
    adapter.page_change_timeout_ms = 2_500
    await adapter.configure_run(browser_page, "auto")
    await adapter.initialize_entry_only(browser_page)

    assert await browser_page.locator("#pageSliderCounter").inner_text() == "3 / 10"
    assert await browser_page.evaluate("window.__homePresses") == 0


@pytest.mark.parametrize(("restored", "paint_delay", "layout_change"), [
    (restored, paint_delay, None)
    for restored in (2, 4, 6) for paint_delay in (40, 2300)
] + [
    (4, 40, "single_identical"),
] + [
    (6, 40, variation)
    for variation in (
        "identical", "cross_codec", "one_changed", "reversed", "dimensions", "spread_to_single",
        "single_identical", "single_cross_codec", "single_changed", "single_to_spread",
        "rendered", "repaint_once", "replacement_once", "repaint_again", "repaint_then_differs",
        "layout_during_capture", "position_during_capture", "signature_only",
        "settling_repaint", "settling_forever", "settling_position", "settling_layout",
        "settling_signature", "settling_version_regression",
        "late_repaint", "backward", "successor_resize",
    )
])
async def test_resume_rejoins_saved_group_without_home_and_waits_for_redraw(
    browser_page: Page, tmp_path: Path, restored: int, paint_delay: int, layout_change: str | None,
) -> None:
    async def fulfill(route):
        await route.fulfill(content_type="text/html", body=_viewer_html())

    await browser_page.route("https://viewer.bookwalker.jp/**", fulfill)
    await browser_page.goto(f"{VIEWER_BASE}?cid={PRODUCT_ID}")
    await browser_page.evaluate("""({restored, delay}) => {
      window.__position = restored;
      window.__version = 1;
      window.__keys = [];
      const canvas = document.querySelector('canvas');
      const ctx = canvas.getContext('2d');
      const counter = document.querySelector('#pageSliderCounter');
      const paint = p => {ctx.fillStyle = `rgb(${p*20},40,70)`; ctx.fillRect(0,0,100,100); window.__version++;};
      window.__bookwalkerDirectOneHopGeometryState = () => ({canvasId:'synthetic-canvas',contentVersion:window.__version});
      counter.textContent = `${restored} / 10`; paint(restored);
      document.addEventListener('keydown', e => {
        window.__keys.push(e.key);
        if (!['ArrowLeft','ArrowRight'].includes(e.key)) return;
        window.__position += e.key === 'ArrowLeft' ? 2 : -2;
        const p = window.__position;
        counter.textContent = `${p} / 10`;
        setTimeout(() => paint(p), delay);
      });
    }""", {"restored": restored, "delay": paint_delay})
    adapter = BookWalkerAdapter()
    adapter.capture_mode = "native"
    adapter.page_change_timeout_ms = 12_000
    adapter._initial_content_id = PRODUCT_ID
    checkpoint = {"cid": PRODUCT_ID, "current": 4, "total": 10, "layout": [100,100,100,100]}
    if layout_change is not None:
        checkpoint["layout"] = [100, 100, 100, 90]
    def jpeg(color: str) -> CaptureResult:
        data = io.BytesIO()
        Image.new("RGB", (4, 3), color).save(data, "JPEG")
        return CaptureResult(data.getvalue(), 4, 3, "image/jpeg", ".jpg")

    spread = (jpeg("red"), jpeg("blue"))
    expected = spread[:1] if layout_change and layout_change.startswith("single_") else spread
    saved_rows = []
    for index, part in enumerate(expected):
        name = f"page-{index + 1:04d}.jpg"
        (tmp_path / name).write_bytes(part.data)
        saved_rows.append({
            "file": name, "width": part.width, "height": part.height, "mime_type": part.mime_type,
            "fingerprint": fingerprint_bytes(part.data), "metadata": {
                "bookwalker_capture": {"returned_path": "reconstructed_jpeg"},
            },
        })
    adapter._capture_session = SimpleNamespace(
        checkpoint=checkpoint,
        directory=tmp_path,
        store=SimpleNamespace(
            manifest={"capture_groups": [{"start": 1, "end": len(expected)}]},
            pages=saved_rows,
        ),
    )
    captures_seen = []

    if layout_change and layout_change.startswith("settling_"):
        verify_boundary = adapter._verify_resume_native_group

        async def verify_settling(page, *args, **kwargs):
            await page.evaluate("""fault => {
              window.__settling = true;
              const timer = setInterval(() => {
                if (!['settling_signature', 'settling_version_regression'].includes(fault))
                  window.__version++;
              }, 60);
              if (fault !== 'settling_forever') setTimeout(() => {
                clearInterval(timer);
                window.__settling = false;
              }, 650);
              if (fault === 'settling_position') setTimeout(() => {
                document.querySelector('#pageSliderCounter').textContent = '6 / 10';
              }, 100);
              if (fault === 'settling_layout') setTimeout(() => {
                document.querySelector('canvas').style.height = '88px';
              }, 100);
              if (fault === 'settling_signature') setTimeout(() => {
                const ctx = document.querySelector('canvas').getContext('2d');
                ctx.fillStyle = 'yellow'; ctx.fillRect(0, 0, 60, 60);
              }, 100);
              if (fault === 'settling_version_regression') setTimeout(() => {
                window.__version--;
              }, 100);
            }""", layout_change)
            return await verify_boundary(page, *args, **kwargs)

        adapter._verify_resume_native_group = verify_settling
        if layout_change == "settling_forever":
            adapter.page_change_timeout_ms = 1_500

    async def capture_boundary(page):
        assert layout_change is not None
        assert await page.evaluate("window.__position") == 4
        captures_seen.append(True)
        if layout_change and layout_change.startswith("settling_"):
            assert await page.evaluate("window.__settling") is False
        debug = adapter._capture_debug["bookwalker_capture"]
        debug["returned_path"] = "rendered_canvas" if layout_change == "rendered" else "reconstructed_jpeg"
        if layout_change in {"cross_codec", "one_changed", "dimensions", "single_cross_codec", "single_changed"}:
            debug["returned_path"] = "native_lossless_webp"
            webp = []
            for index, part in enumerate(expected):
                with Image.open(io.BytesIO(part.data)) as encoded:
                    image = encoded.convert("RGBA")
                if (index, layout_change) in {(1, "one_changed"), (0, "single_changed")}:
                    pixel = image.getpixel((0, 0))
                    image.putpixel((0, 0), (pixel[0] ^ 1, *pixel[1:]))
                if index == 1 and layout_change == "dimensions":
                    image = image.crop((0, 0, 3, 3))
                data = io.BytesIO()
                image.save(data, "WEBP", lossless=True, exact=True)
                webp.append(CaptureResult(data.getvalue(), *image.size, "image/webp", ".webp"))
            return tuple(webp)
        if layout_change == "reversed":
            return expected[::-1]
        if layout_change == "spread_to_single":
            return expected[:1]
        if layout_change == "single_to_spread":
            return spread
        if layout_change == "repaint_again" or (
            layout_change in {"repaint_once", "repaint_then_differs"} and len(captures_seen) == 1
        ):
            await page.evaluate("window.__version++")
        if layout_change == "replacement_once" and len(captures_seen) == 1:
            await page.evaluate("window.__bookwalkerCanvasIdentity = () => 'replacement-canvas'")
        if layout_change == "repaint_then_differs" and len(captures_seen) == 2:
            return expected[0], jpeg("green")
        if layout_change == "layout_during_capture":
            await page.locator("canvas").evaluate("c => c.style.height = '88px'")
        if layout_change == "position_during_capture":
            await page.locator("#pageSliderCounter").evaluate("n => n.textContent = '6 / 10'")
        if layout_change == "signature_only":
            await page.locator("canvas").evaluate(
                "c => { const ctx = c.getContext('2d'); ctx.fillStyle = 'yellow'; ctx.fillRect(0, 0, 60, 60); }"
            )
        return expected

    adapter.capture_page = capture_boundary
    expected_error = {
        "one_changed": r"native pixels differ \(part=2\)", "reversed": r"native pixels differ \(part=1\)",
        "dimensions": r"native dimensions differ \(part=2\)",
        "spread_to_single": "native capture part count changed",
        "single_to_spread": "native capture part count changed",
        "single_changed": r"native pixels differ \(part=1\)",
        "rendered": "requires a fresh native capture group",
        "repaint_again": "changed during capture",
        "repaint_then_differs": r"native pixels differ \(part=2\)",
        "layout_during_capture": "changed during capture",
        "position_during_capture": "changed during capture",
        "signature_only": "changed during capture",
        "settling_forever": "verification unavailable",
        "settling_position": "changed before capture",
        "settling_layout": "changed before capture",
        "settling_signature": "changed before capture",
        "settling_version_regression": "changed before capture",
    }.get(layout_change)
    retried = layout_change in {
        "repaint_once", "replacement_once", "repaint_again", "repaint_then_differs",
    }
    restoration_keys = ["ArrowRight", "ArrowLeft"] if restored == 4 else ["ArrowRight"]
    if retried:
        restoration_keys.extend(["ArrowRight", "ArrowLeft"])
    if expected_error is not None:
        with pytest.raises(ResumeError, match=expected_error):
            await adapter._restore_capture_position(browser_page)
        assert len(captures_seen) == (
            0 if layout_change.startswith("settling_") else 2 if retried else 1
        )
        assert await browser_page.evaluate("window.__keys") == restoration_keys
        if layout_change in {"single_to_spread", "spread_to_single"}:
            boundary_debug = adapter._capture_debug["bookwalker_resume_boundary"]
            assert boundary_debug["saved_part_count"] == len(expected)
            assert boundary_debug["captured_part_count"] == 3 - len(expected)
        return

    await adapter._restore_capture_position(browser_page)
    checkpoint = await adapter.get_resume_checkpoint(browser_page)
    assert checkpoint["current"] == 4
    assert "Home" not in await browser_page.evaluate("window.__keys")
    assert await browser_page.evaluate("Array.from(document.querySelector('canvas').getContext('2d').getImageData(0,0,1,1).data)") == [80,40,70,255]
    assert len(captures_seen) == (2 if retried else int(layout_change is not None))
    if layout_change in {
        "identical", "cross_codec", "single_identical", "single_cross_codec", "repaint_once", "replacement_once",
        "settling_repaint",
    }:
        boundary_debug = adapter._capture_debug["bookwalker_resume_boundary"]
        assert boundary_debug["saved_part_count"] == boundary_debug["captured_part_count"] == len(expected)
        assert boundary_debug["comparison"] == (
            "decoded_rgba" if layout_change in {"cross_codec", "single_cross_codec"} else "file_sha256"
        )
        assert boundary_debug["settle_observations"] >= adapter.render_stable_checks + 1
        if layout_change == "settling_repaint":
            assert boundary_debug["settle_repaints"] > 0
        if retried:
            assert boundary_debug["repaint_retry"]["result"] == "redraw_retry"
            assert boundary_debug["repaint_retry"]["changed_fields"] == [
                "content_version" if layout_change == "repaint_once" else "canvas_id"
            ]
        identity = await adapter.get_content_identity(browser_page)
        await adapter.go_next(browser_page)
        await adapter.wait_for_change(browser_page, identity)
        assert await browser_page.evaluate("window.__keys") == [*restoration_keys, "ArrowLeft"]
        assert (await adapter.get_resume_checkpoint(browser_page))["current"] == 6
        assert adapter._resume_boundary_frame is None
    if layout_change == "late_repaint":
        await browser_page.evaluate("window.__version++")
        with pytest.raises(ResumeError, match="changed before advance"):
            await adapter.go_next(browser_page)
        assert await browser_page.evaluate("window.__keys") == ["ArrowRight"]
    if layout_change in {"backward", "successor_resize"}:
        await browser_page.evaluate("""fault => {
            document.addEventListener('keydown', event => {
                if (event.key !== 'ArrowLeft') return;
                if (fault === 'backward') window.__position = 0;
                else document.querySelector('canvas').style.height = '90px';
            }, true);
        }""", layout_change)
        identity = await adapter.get_content_identity(browser_page)
        await adapter.go_next(browser_page)
        with pytest.raises(ResumeError, match="did not preserve layout or reading order"):
            await adapter.wait_for_change(browser_page, identity)
        assert await browser_page.evaluate("window.__keys") == ["ArrowRight", "ArrowLeft"]


@pytest.mark.parametrize("change", ["redraw", "continuous_redraw", "position", "layout"])
async def test_checkpoint_frame_join_handles_same_page_repaint(
    browser_page: Page, change: str,
) -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = PRODUCT_ID
    adapter.page_change_timeout_ms = 3_000
    await adapter.prepare_page(browser_page)

    async def fulfill(route):
        await route.fulfill(content_type="text/html", body="""
          <span id="pageSliderCounter">39 / 342</span>
          <div id="renderer"><div class="currentScreen">
            <canvas width="100" height="100" style="width:100px;height:100px"></canvas>
          </div></div>
          <script>
            window.repaint = () => {
              const context = document.querySelector('canvas').getContext('2d');
              context.fillStyle = 'rgb(20,40,60)';
              context.fillRect(0,0,100,100);
            };
            window.repaint();
          </script>
        """)

    await browser_page.route("https://viewer.bookwalker.jp/**", fulfill)
    await browser_page.goto(f"{VIEWER_BASE}?cid={PRODUCT_ID}")
    observe = adapter._initial_page_observation
    calls = 0

    async def race(page):
        nonlocal calls
        value = await observe(page)
        calls += 1
        if calls == 1 or change == "continuous_redraw":
            await page.evaluate("""change => {
              window.repaint();
              if (change === 'position') document.querySelector('#pageSliderCounter').textContent = '41 / 342';
              if (change === 'layout') document.querySelector('canvas').style.width = '101px';
            }""", change)
        return value

    adapter._initial_page_observation = race
    if change == "redraw":
        checkpoint = await adapter.get_resume_checkpoint(browser_page)
        assert checkpoint == {
            "cid": PRODUCT_ID, "current": 39, "total": 342,
            "layout": [100, 100, 100, 100],
        }
        assert calls == 4
    else:
        with pytest.raises(ResumeError, match="checkpoint frame is not stable"):
            await adapter.get_resume_checkpoint(browser_page)
        assert calls == (6 if change == "continuous_redraw" else 2)
    debug = (await adapter.collect_debug_metadata(browser_page))["bookwalker_checkpoint"]
    assert debug["reason"] == {
        "redraw": "stable", "continuous_redraw": "frame_changed",
        "position": "boundary_changed", "layout": "boundary_changed",
    }[change]
    if change == "continuous_redraw":
        assert debug["changed_fields"] == ["content_version"]
    assert await browser_page.locator("#pageSliderCounter").inner_text() == (
        "41 / 342" if change == "position" else "39 / 342"
    )


async def test_reconstructed_jpeg_matches_expected_native_pixels_in_browser(
    browser_page: Page,
) -> None:
    source = Image.new("RGB", (32, 32))
    for y in range(32):
        for x in range(32):
            source.putpixel(
                (x, y),
                ((x * 17 + y * 3) % 256, (x * 5 + y * 19) % 256, (x * 11 + y * 7) % 256),
            )
    jpeg_buffer = io.BytesIO()
    source.save(jpeg_buffer, format="JPEG", quality=90, subsampling=0, progressive=False)
    jpeg_bytes = jpeg_buffer.getvalue()

    native_buffer = io.BytesIO()
    Image.open(io.BytesIO(jpeg_bytes)).convert("RGBA").save(native_buffer, format="PNG")
    native_bytes = native_buffer.getvalue()
    mapping = [
        {
            "source_x": x,
            "source_y": y,
            "destination_x": x,
            "destination_y": y,
            "width": 16,
            "height": 16,
        }
        for y in range(0, 32, 16)
        for x in range(0, 32, 16)
    ]
    result = reconstruct_lossless_jpeg(
        jpeg_bytes,
        {
            "source_dimensions": {"width": 32, "height": 32},
            "target_dimensions": {"width": 32, "height": 32},
            "tile_dimensions": {"width": 16, "height": 16},
            "mapping_sha256": mapping_sha256(mapping),
            "mapping": mapping,
        },
    )
    assert result.success
    assert result.data is not None

    await browser_page.goto("data:text/html,<html></html>")
    comparison = await browser_page.evaluate(
        _PIXEL_EXACT_COMPARISON_SCRIPT,
        {
            "reconstructed": "data:image/jpeg;base64,"
            + base64.b64encode(result.data).decode("ascii"),
            "native": "data:image/png;base64,"
            + base64.b64encode(native_bytes).decode("ascii"),
        },
    )
    assert comparison == {
        "available": True,
        "dimensions_equal": True,
        "exact": True,
        "differing_pixel_count": 0,
        "max_channel_difference": 0,
    }


@pytest.mark.parametrize("candidate_host", (
    "bw-bv-epubs.bookwalker.jp",
    "viewer-epubs-ptrial.bookwalker.jp",
), ids=("purchased", "maruyomi"))
async def test_nonuniform_right_bottom_crop_matches_draw_time_native_snapshot(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
    candidate_host: str,
) -> None:
    """Exercise coded S=40x40 to visible V=37x36 in a real browser canvas."""

    monkeypatch.setenv("BOOKWALKER_FINAL_PIXEL_VERIFY", "0")
    source = Image.new("RGB", (40, 40))
    for y in range(40):
        for x in range(40):
            source.putpixel(
                (x, y),
                ((x * 13 + y * 5) % 256, (x * 7 + y * 17) % 256, (x * 19 + y * 3) % 256),
            )
    jpeg_buffer = io.BytesIO()
    source.save(jpeg_buffer, format="JPEG", quality=90, subsampling=0, progressive=False)
    jpeg_bytes = jpeg_buffer.getvalue()
    jpeg_data_url = "data:image/jpeg;base64," + base64.b64encode(jpeg_bytes).decode("ascii")

    columns = ((0, 16), (16, 16), (32, 8))
    rows = ((0, 16), (16, 16), (32, 8))
    source_cells = [
        (source_x, source_y, width, height)
        for source_y, height in rows
        for source_x, width in columns
    ]
    destination_cells = [
        (16, 0, 16, 16), (0, 0, 16, 16), (32, 0, 8, 16),
        (0, 16, 16, 16), (16, 16, 16, 16), (32, 16, 8, 16),
        (0, 32, 16, 8), (16, 32, 16, 8), (32, 32, 8, 8),
    ]
    mapping = [
        {
            "source_x": source_x,
            "source_y": source_y,
            "destination_x": destination_x,
            "destination_y": destination_y,
            "width": width,
            "height": height,
        }
        for (source_x, source_y, width, height),
        (destination_x, destination_y, _destination_width, _destination_height)
        in zip(source_cells, destination_cells, strict=True)
    ]
    assert any(
        item["source_x"] != item["destination_x"]
        or item["source_y"] != item["destination_y"]
        for item in mapping
    )
    result = reconstruct_lossless_jpeg(
        jpeg_bytes,
        {
            "source_dimensions": {"width": 40, "height": 40},
            "target_dimensions": {"width": 37, "height": 36},
            "tile_dimensions": {"width": 16, "height": 16},
            "mapping_sha256": mapping_sha256(mapping),
            "mapping": mapping,
        },
    )
    assert result.success
    assert (result.width, result.height) == (37, 36)
    assert result.coefficient_validation["mismatched_coefficients"] == 0
    assert result.coefficient_validation["quantization_tables_equal"] is True
    assert result.coefficient_validation[
        "component_quantization_selectors_equal"
    ] is True

    adapter = BookWalkerAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.goto(
        "data:text/html,<div id='renderer'><div class='currentScreen'>"
        "<canvas width='1200' height='600'></canvas></div></div>"
        "<span id='pageSliderCounter'>2/3</span>"
    )
    native_data_url = await browser_page.evaluate(
        """
        async ({jpeg, mapping}) => {
          const image = new Image();
          image.src = jpeg;
          await image.decode();
          const source = await createImageBitmap(image);
          const target = document.createElement('canvas');
          target.width = 37;
          target.height = 36;
          const targetContext = target.getContext('2d');
          targetContext.clearRect(0, 0, 37, 36);
          for (const item of mapping) {
            targetContext.drawImage(
              source,
              item.source_x, item.source_y, item.width, item.height,
              item.destination_x, item.destination_y, item.width, item.height,
            );
          }
          const renderer = document.querySelector('#renderer canvas');
          renderer.getContext('2d').drawImage(target, 0, 0, 37, 36, 0, 0, 370, 360);
          return target.toDataURL('image/png');
        }
        """,
        {"jpeg": jpeg_data_url, "mapping": mapping},
    )
    native_bytes = base64.b64decode(native_data_url.split(",", 1)[1])
    candidate = candidate_from_jpeg(
        jpeg_bytes, url=f"https://{candidate_host}/page.jpeg", sequence=1,
    )
    assert candidate is not None
    adapter._original_candidates.add(candidate)
    captures = await adapter.capture_page(browser_page)
    assert captures is not None and len(captures) == 1
    assert captures[0].mime_type == "image/jpeg"
    assert captures[0].data == result.data
    assert (captures[0].width, captures[0].height) == (37, 36)
    debug = (await adapter.collect_debug_metadata(browser_page))["bookwalker_capture"]
    assert debug["returned_path"] == "reconstructed_jpeg"
    shadow = debug["lossless_shadow"]
    assert shadow["output_used"] is True
    part = shadow["parts"][0]
    assert part["candidate_count_full_exact"] == 1
    assert part["raw_jpeg_exact"] is True
    assert part["coefficient_exact"] is True
    assert part["native_pixel_exact"] is True
    assert part["native_pixel_comparison"]["differing_pixel_count"] == 0
    comparison = await adapter._browser_pixel_exact(
        browser_page, result.data, native_bytes
    )
    assert comparison == {
        "available": True,
        "dimensions_equal": True,
        "exact": True,
        "differing_pixel_count": 0,
        "max_channel_difference": 0,
    }


async def test_cropped_one_hop_replay_matches_intermediate_and_final_roi(
    browser_page: Page,
) -> None:
    source = Image.new("RGB", (40, 40))
    for y in range(40):
        for x in range(40):
            source.putpixel((x, y), ((x * 9 + y * 3) % 256, (x * 5 + y * 11) % 256, (x * 17 + y) % 256))
    jpeg_buffer = io.BytesIO()
    source.save(jpeg_buffer, format="JPEG", quality=90, subsampling=0, progressive=False)
    jpeg_bytes = jpeg_buffer.getvalue()
    mapping = [
        {"source_x": sx, "source_y": sy, "destination_x": sx, "destination_y": sy,
         "width": sw, "height": sh}
        for sy, sh in ((0, 16), (16, 16), (32, 8))
        for sx, sw in ((0, 16), (16, 16), (32, 8))
    ]
    # Use the production DCT path to obtain the visible A frame (37x36).
    result = reconstruct_lossless_jpeg(jpeg_bytes, {
        "source_dimensions": {"width": 40, "height": 40},
        "target_dimensions": {"width": 37, "height": 36},
        "tile_dimensions": {"width": 16, "height": 16},
        "mapping_sha256": mapping_sha256(mapping), "mapping": mapping,
    })
    assert result.success and result.data is not None
    reconstructed = "data:image/jpeg;base64," + base64.b64encode(result.data).decode("ascii")
    await browser_page.goto("data:text/html,<html></html>")
    artifacts = await browser_page.evaluate(
        """
        async jpeg => {
          const image = new Image(); image.src = jpeg; await image.decode();
          const a = document.createElement('canvas'); a.width = 37; a.height = 36;
          const ac = a.getContext('2d'); ac.drawImage(image, 0, 0);
          const b = document.createElement('canvas'); b.width = 18; b.height = 18;
          const bc = b.getContext('2d'); bc.imageSmoothingEnabled = true; bc.imageSmoothingQuality = 'high';
          bc.drawImage(a, 0, 0, 37, 36, 0, 0, 18, 18);
          const final = document.createElement('canvas'); final.width = 14; final.height = 12;
          const fc = final.getContext('2d'); fc.imageSmoothingEnabled = true; fc.imageSmoothingQuality = 'high';
          fc.drawImage(b, 0, 0, 17.5, 18, 2, 1, 10, 10);
          const roi = document.createElement('canvas'); roi.width = 10; roi.height = 10;
          roi.getContext('2d').drawImage(final, 2, 1, 10, 10, 0, 0, 10, 10);
          return {intermediate: b.toDataURL('image/png'), finalTarget: roi.toDataURL('image/png')};
        }
        """,
        reconstructed,
    )
    comparison = await browser_page.evaluate(
        _CROPPED_ONE_HOP_PIXEL_EXACT_COMPARISON_SCRIPT,
        {
            "reconstructed": reconstructed,
            "sourceSnapshot": reconstructed,
            "intermediate": artifacts["intermediate"],
            "finalTarget": artifacts["finalTarget"],
            "copySourceRect": {"x": 0, "y": 0, "width": 37, "height": 36},
            "copyDestination": {"x": 0, "y": 0, "width": 18, "height": 18},
            "finalSourceRect": {"x": 0, "y": 0, "width": 17.5, "height": 18},
            "finalDestination": {"x": 2, "y": 1, "width": 10, "height": 10},
            "finalCanvasDimensions": {"width": 14, "height": 12},
            "intermediateDimensions": {"width": 18, "height": 18},
            "copySmoothingEnabled": True,
            "copySmoothingQuality": "high",
            "finalSmoothingEnabled": True,
            "finalSmoothingQuality": "high",
        },
    )
    assert comparison["available"] is True
    assert comparison["exact"] is True
    assert comparison["intermediate"]["differing_pixel_count"] == 0
    assert comparison["final"]["differing_pixel_count"] == 0

    snapshot_handles = await browser_page.evaluate_handle(
        """
        async urls => {
          async function canvasFor(url) {
            const response = await fetch(url);
            const bitmap = await createImageBitmap(await response.blob());
            const canvas = document.createElement('canvas');
            canvas.width = bitmap.width; canvas.height = bitmap.height;
            canvas.getContext('2d').drawImage(bitmap, 0, 0);
            bitmap.close();
            return canvas;
          }
          return {
            source: await canvasFor(urls.source),
            full: await canvasFor(urls.intermediate),
            target: await canvasFor(urls.finalTarget),
          };
        }
        """,
        {
            "source": reconstructed,
            "intermediate": artifacts["intermediate"],
            "finalTarget": artifacts["finalTarget"],
        },
    )
    source_handle = await snapshot_handles.get_property("source")
    handle_comparison = await browser_page.evaluate(
        _CROPPED_ONE_HOP_PIXEL_EXACT_COMPARISON_SCRIPT,
        {
            "reconstructed": reconstructed,
            "sourceSnapshot": None,
            "sourceSnapshotHandle": source_handle,
            "intermediate": None,
            "finalTarget": None,
            "snapshotHandles": snapshot_handles,
            "copySourceRect": {"x": 0, "y": 0, "width": 37, "height": 36},
            "copyDestination": {"x": 0, "y": 0, "width": 18, "height": 18},
            "finalSourceRect": {"x": 0, "y": 0, "width": 17.5, "height": 18},
            "finalDestination": {"x": 2, "y": 1, "width": 10, "height": 10},
            "finalCanvasDimensions": {"width": 14, "height": 12},
            "intermediateDimensions": {"width": 18, "height": 18},
            "copySmoothingEnabled": True,
            "copySmoothingQuality": "high",
            "finalSmoothingEnabled": True,
            "finalSmoothingQuality": "high",
        },
    )
    assert handle_comparison == comparison
    await source_handle.dispose()
    await snapshot_handles.dispose()


async def test_native_auxiliary_snapshots_pin_without_eager_png_roundtrip(
    browser_page: Page,
) -> None:
    adapter = BookWalkerAdapter()
    await adapter.prepare_page(browser_page)
    await browser_page.goto("data:text/html,<html></html>")
    await browser_page.evaluate(
        """
        async () => {
          const sourceCanvas = document.createElement('canvas');
          sourceCanvas.width = 4; sourceCanvas.height = 4;
          const sourceContext = sourceCanvas.getContext('2d');
          sourceContext.fillStyle = 'rgb(10, 20, 30)';
          sourceContext.fillRect(0, 0, 4, 4);
          window.__bookwalkerTestSourceCanvas = sourceCanvas;
          const source = await createImageBitmap(sourceCanvas);
          const full = document.createElement('canvas');
          full.width = 4; full.height = 4;
          full.getContext('2d').fillStyle = 'rgb(40, 50, 60)';
          full.getContext('2d').fillRect(0, 0, 4, 4);
          const target = document.createElement('canvas');
          target.width = 2; target.height = 2;
          target.getContext('2d').fillStyle = 'rgb(70, 80, 90)';
          target.getContext('2d').fillRect(0, 0, 2, 2);
          window.__bookwalkerNativeSourceObjects.set('test-source', source);
          window.__bookwalkerNativeSnapshots.set('test-full', full);
          window.__bookwalkerNativeSnapshots.set('test-target', target);
          window.__bookwalkerTestToDataUrlCount = 0;
          const original = HTMLCanvasElement.prototype.toDataURL;
          window.__bookwalkerTestOriginalToDataURL = original;
          HTMLCanvasElement.prototype.toDataURL = function(...args) {
            window.__bookwalkerTestToDataUrlCount += 1;
            return original.apply(this, args);
          };
        }
        """
    )
    selected = [{
        "sourceId": "test-source", "snapshotId": None,
        "fullSourceSnapshotId": "test-full", "targetSnapshotId": "test-target",
        "sourceConstructor": "ImageBitmap",
        "sourceRect": {"x": 0, "y": 0, "width": 4, "height": 4},
        "source": {"constructor": "ImageBitmap", "width": 4, "height": 4},
    }]
    old_measurement = await browser_page.evaluate(
        """
        items => items.map(item => {
          const source = window.__bookwalkerMaterializeNativeSourceCrop?.(item);
          const full = item.fullSourceSnapshotId == null ? null
            : window.__bookwalkerMaterializeNativeSourceCrop?.({
                ...item, sourceConstructor: 'HTMLCanvasElement',
                snapshotId: item.fullSourceSnapshotId,
              });
          const target = item.targetSnapshotId == null ? null
            : window.__bookwalkerMaterializeNativeSourceCrop?.({
                ...item, sourceConstructor: 'HTMLCanvasElement',
                snapshotId: item.targetSnapshotId,
              });
          return {
            source: source?.dataUrl || null,
            full: full?.dataUrl || null,
            target: target?.dataUrl || null,
          };
        })
        """,
        selected,
    )
    assert len(old_measurement) == 1
    old_urls = old_measurement[0]
    assert all(isinstance(old_urls[key], str) for key in ("source", "full", "target"))
    old_transfer = sum(len(old_urls[key]) for key in ("source", "full", "target"))
    assert await browser_page.evaluate("window.__bookwalkerTestToDataUrlCount") == 3
    await browser_page.evaluate("window.__bookwalkerTestToDataUrlCount = 0")
    materialized = await adapter._materialize_native_source_crops(browser_page, selected)
    assert await browser_page.evaluate("window.__bookwalkerTestToDataUrlCount") == 1
    assert materialized[0]["sourceCropPng"].startswith("data:image/png")
    assert materialized[0]["fullSourcePng"] is None
    assert materialized[0]["targetCropPng"] is None
    assert len(adapter._capture_snapshot_handles) == 1
    new_transfer = len(materialized[0]["sourceCropPng"])
    assert new_transfer < old_transfer
    snapshot_handle = materialized[0]["_bookwalker_aux_snapshot_handle"]
    before = await browser_page.evaluate(
        """
        ({snapshots, index}) => ({
          full: snapshots[index].full.toDataURL('image/png'),
          target: snapshots[index].target.toDataURL('image/png'),
        })
        """,
        {"snapshots": snapshot_handle, "index": materialized[0]["_bookwalker_aux_snapshot_index"]},
    )
    assert before["full"].startswith("data:image/png")
    assert before["target"].startswith("data:image/png")
    await browser_page.evaluate(
        """
        () => {
          window.__bookwalkerNativeSnapshots.clear();
          const context = window.__bookwalkerTestSourceCanvas.getContext('2d');
          context.fillStyle = 'rgb(0, 0, 0)';
          context.fillRect(0, 0, 4, 4);
        }
        """
    )
    after = await browser_page.evaluate(
        """
        ({snapshots, index}) => ({
          full: snapshots[index].full.toDataURL('image/png'),
          target: snapshots[index].target.toDataURL('image/png'),
        })
        """,
        {"snapshots": snapshot_handle, "index": materialized[0]["_bookwalker_aux_snapshot_index"]},
    )
    assert after["full"] == before["full"]
    assert after["target"] == before["target"]
    assert await browser_page.evaluate("window.__bookwalkerTestToDataUrlCount") == 5
    await adapter._dispose_capture_snapshot_handles()
    assert adapter._capture_snapshot_handles == []
    await browser_page.evaluate(
        "() => { HTMLCanvasElement.prototype.toDataURL = window.__bookwalkerTestOriginalToDataURL; }"
    )


async def test_cropped_one_hop_pixel_gate_rejects_each_bad_stage(
    browser_page: Page,
) -> None:
    def data_url(rgb: tuple[int, int, int]) -> str:
        image = Image.new("RGB", (1, 1), rgb)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")

    await browser_page.goto("data:text/html,<html></html>")
    common = {
        "reconstructed": data_url((20, 40, 60)),
        "sourceSnapshot": data_url((20, 40, 60)),
        "copySourceRect": {"x": 0, "y": 0, "width": 1, "height": 1},
        "copyDestination": {"x": 0, "y": 0, "width": 1, "height": 1},
        "finalSourceRect": {"x": 0, "y": 0, "width": 1, "height": 1},
        "finalDestination": {"x": 0, "y": 0, "width": 1, "height": 1},
        "finalCanvasDimensions": {"width": 1, "height": 1},
        "intermediateDimensions": {"width": 1, "height": 1},
        "copySmoothingEnabled": False,
        "copySmoothingQuality": "low",
        "finalSmoothingEnabled": False,
        "finalSmoothingQuality": "low",
    }

    async def compare(intermediate: str, final_target: str) -> dict[str, object]:
        return await browser_page.evaluate(
            _CROPPED_ONE_HOP_PIXEL_EXACT_COMPARISON_SCRIPT,
            {**common, "intermediate": intermediate, "finalTarget": final_target},
        )

    async def compare_with_handles(
        reconstructed: str,
        source_snapshot: str,
        intermediate: str,
        final_target: str,
    ) -> dict[str, object]:
        handles = await browser_page.evaluate_handle(
            """
            async urls => {
              async function canvasFor(url) {
                const response = await fetch(url);
                const bitmap = await createImageBitmap(await response.blob());
                const canvas = document.createElement('canvas');
                canvas.width = bitmap.width; canvas.height = bitmap.height;
                canvas.getContext('2d').drawImage(bitmap, 0, 0);
                bitmap.close();
                return canvas;
              }
              return {
                source: await canvasFor(urls.source),
                full: await canvasFor(urls.intermediate),
                target: await canvasFor(urls.finalTarget),
              };
            }
            """,
            {
                "source": source_snapshot,
                "intermediate": intermediate,
                "finalTarget": final_target,
            },
        )
        source_handle = await handles.get_property("source")
        try:
            return await browser_page.evaluate(
                _CROPPED_ONE_HOP_PIXEL_EXACT_COMPARISON_SCRIPT,
                {
                    **common,
                    "reconstructed": reconstructed,
                    "sourceSnapshot": None,
                    "sourceSnapshotHandle": source_handle,
                    "intermediate": None,
                    "finalTarget": None,
                    "snapshotHandles": handles,
                },
            )
        finally:
            await source_handle.dispose()
            await handles.dispose()

    exact = await compare(data_url((20, 40, 60)), data_url((20, 40, 60)))
    assert exact["available"] is True
    assert exact["dimensions_equal"] is True
    assert exact["exact"] is True

    alpha_buffer = io.BytesIO()
    Image.new("RGBA", (1, 1), (20, 40, 60, 128)).save(alpha_buffer, format="PNG")
    alpha_url = "data:image/png;base64," + base64.b64encode(alpha_buffer.getvalue()).decode("ascii")
    alpha_old = await browser_page.evaluate(
        _CROPPED_ONE_HOP_PIXEL_EXACT_COMPARISON_SCRIPT,
        {
            **common,
            "reconstructed": alpha_url,
            "sourceSnapshot": alpha_url,
            "intermediate": alpha_url,
            "finalTarget": alpha_url,
        },
    )
    handles = await browser_page.evaluate_handle(
        """
        async url => {
          const response = await fetch(url);
          const bitmap = await createImageBitmap(await response.blob());
          const makeCanvas = () => {
            const canvas = document.createElement('canvas'); canvas.width = 1; canvas.height = 1;
            canvas.getContext('2d').drawImage(bitmap, 0, 0); return canvas;
          };
          const source = makeCanvas(); const full = makeCanvas(); const target = makeCanvas();
          bitmap.close();
          return {source, full, target};
        }
        """,
        alpha_url,
    )
    source_handle = await handles.get_property("source")
    alpha_new = await browser_page.evaluate(
        _CROPPED_ONE_HOP_PIXEL_EXACT_COMPARISON_SCRIPT,
        {
            **common,
            "reconstructed": alpha_url,
            "sourceSnapshot": None,
            "sourceSnapshotHandle": source_handle,
            "intermediate": None,
            "finalTarget": None,
            "snapshotHandles": handles,
        },
    )
    assert alpha_new == alpha_old
    await source_handle.dispose()
    await handles.dispose()

    transparent_buffer = io.BytesIO()
    Image.new("RGBA", (1, 1), (20, 40, 60, 0)).save(transparent_buffer, format="PNG")
    transparent_url = "data:image/png;base64," + base64.b64encode(transparent_buffer.getvalue()).decode("ascii")
    transparent_old = await browser_page.evaluate(
        _CROPPED_ONE_HOP_PIXEL_EXACT_COMPARISON_SCRIPT,
        {
            **common,
            "reconstructed": transparent_url,
            "sourceSnapshot": transparent_url,
            "intermediate": transparent_url,
            "finalTarget": transparent_url,
        },
    )
    transparent_handles = await browser_page.evaluate_handle(
        """
        async url => {
          const response = await fetch(url);
          const bitmap = await createImageBitmap(await response.blob());
          const makeCanvas = () => {
            const canvas = document.createElement('canvas'); canvas.width = 1; canvas.height = 1;
            canvas.getContext('2d').drawImage(bitmap, 0, 0); return canvas;
          };
          const source = makeCanvas(); const full = makeCanvas(); const target = makeCanvas();
          bitmap.close(); return {source, full, target};
        }
        """,
        transparent_url,
    )
    transparent_source = await transparent_handles.get_property("source")
    transparent_new = await browser_page.evaluate(
        _CROPPED_ONE_HOP_PIXEL_EXACT_COMPARISON_SCRIPT,
        {
            **common,
            "reconstructed": transparent_url,
            "sourceSnapshot": None,
            "sourceSnapshotHandle": transparent_source,
            "intermediate": None,
            "finalTarget": None,
            "snapshotHandles": transparent_handles,
        },
    )
    assert transparent_new == transparent_old
    await transparent_source.dispose()
    await transparent_handles.dispose()

    intermediate_mismatch = await compare(data_url((21, 40, 60)), data_url((20, 40, 60)))
    intermediate_mismatch_new = await compare_with_handles(
        common["reconstructed"], common["sourceSnapshot"],
        data_url((21, 40, 60)), data_url((20, 40, 60)),
    )
    assert intermediate_mismatch_new == intermediate_mismatch
    assert intermediate_mismatch["available"] is True
    assert intermediate_mismatch["dimensions_equal"] is True
    assert intermediate_mismatch["exact"] is False
    assert intermediate_mismatch["final"]["available"] is False

    final_mismatch = await compare(data_url((20, 40, 60)), data_url((20, 41, 60)))
    final_mismatch_new = await compare_with_handles(
        common["reconstructed"], common["sourceSnapshot"],
        data_url((20, 40, 60)), data_url((20, 41, 60)),
    )
    assert final_mismatch_new == final_mismatch
    assert final_mismatch["available"] is True
    assert final_mismatch["dimensions_equal"] is True
    assert final_mismatch["exact"] is False
    assert final_mismatch["final"]["exact"] is False

    source_mismatch = await browser_page.evaluate(
        _CROPPED_ONE_HOP_PIXEL_EXACT_COMPARISON_SCRIPT,
        {
            **common,
            "reconstructed": data_url((21, 40, 60)),
            "sourceSnapshot": data_url((20, 40, 60)),
            "intermediate": data_url((21, 40, 60)),
            "finalTarget": data_url((21, 40, 60)),
        },
    )
    source_mismatch_new = await compare_with_handles(
        data_url((21, 40, 60)), data_url((20, 40, 60)),
        data_url((21, 40, 60)), data_url((21, 40, 60)),
    )
    assert source_mismatch_new == source_mismatch
    assert source_mismatch["available"] is True
    assert source_mismatch["exact"] is False
    assert source_mismatch["source"]["exact"] is False
    assert source_mismatch["intermediate"]["available"] is False

    unavailable = await compare(data_url((20, 40, 60)), "")
    assert unavailable["available"] is False
    assert unavailable["exact"] is False

    missing_canvas_dimensions = dict(common)
    missing_canvas_dimensions.pop("finalCanvasDimensions")
    missing_canvas_dimensions.update({
        "intermediate": data_url((20, 40, 60)),
        "finalTarget": data_url((20, 40, 60)),
    })
    missing_dimensions_result = await browser_page.evaluate(
        _CROPPED_ONE_HOP_PIXEL_EXACT_COMPARISON_SCRIPT,
        missing_canvas_dimensions,
    )
    assert missing_dimensions_result["available"] is False
    assert missing_dimensions_result["exact"] is False


async def test_bookwalker_strict_quota_clicks_only_maruyomi(browser_page: Page) -> None:
    controls = """
    <a data-action-label="trial_reading" href="https://viewer.bookwalker.jp/trial">試し読み</a>
    """ + _control_html(action="read_maruyomi", text="10分まる読み", entry="quota")
    await _initialize_strict(
        browser_page,
        "quota",
        controls,
        initial_settle_ms=FAST_STRICT_SETTLE_MS,
        poll_interval_ms=FAST_STRICT_POLL_INTERVAL_MS,
    )
    assert "entry=quota" in browser_page.url


async def _goto_login_redirect_product(
    browser_page: Page,
    *,
    login_redirects_to_viewer: bool,
    product_request_count: list[int],
    login_destination: str | None = None,
    reader_destination: str = "https://member.bookwalker.jp/login",
    login_mount_delay_ms: int = 0,
) -> None:
    viewer_url = f"{VIEWER_BASE}?cid={PRODUCT_ID}&entry=quota"
    destination = login_destination or viewer_url
    login_form = """
    <form id="login-form" onsubmit="event.preventDefault();">
      <input type="email" name="email">
      <input type="password" name="password">
      <button type="submit">ログイン</button>
    </form>
    """
    if login_redirects_to_viewer:
        login_form = f"""
        <form id="login-form" onsubmit="
          event.preventDefault();
          window.name = document.querySelector('[name=email]').value;
          window.location.href = '{destination}';
        ">
          <input type="email" name="email">
          <input type="password" name="password">
          <button type="submit">ログイン</button>
        </form>
        """
    product_html = f"""
    <h1 class="t-c-product-main-data__title">作品</h1>
    <div id="js-read-check">
      <a data-action-label="read_maruyomi" data-uuid="{PRODUCT_ID}"
         href="{reader_destination}">10分まる読み</a>
    </div>
    <div id="js-subscription-check"></div>
    """

    async def fulfill_product(route) -> None:
        product_request_count[0] += 1
        await route.fulfill(content_type="text/html", body=product_html)

    async def fulfill_login(route) -> None:
        body = login_form
        if login_mount_delay_ms:
            body = (
                "<!doctype html><body><script>"
                f"setTimeout(() => {{ document.body.innerHTML = {json.dumps(login_form)}; }}, "
                f"{login_mount_delay_ms});"
                "</script></body>"
            )
        await route.fulfill(content_type="text/html", body=body)

    async def fulfill_viewer(route) -> None:
        await route.fulfill(content_type="text/html", body=_viewer_html())

    await browser_page.route("https://bookwalker.jp/**", fulfill_product)
    await browser_page.route("https://member.bookwalker.jp/**", fulfill_login)
    await browser_page.route("https://viewer.bookwalker.jp/**", fulfill_viewer)
    await browser_page.goto(PRODUCT_URL)


async def test_bookwalker_quota_login_redirect_submits_once_and_uses_viewer(
    browser_page: Page,
) -> None:
    product_request_count = [0]
    await _goto_login_redirect_product(
        browser_page,
        login_redirects_to_viewer=True,
        product_request_count=product_request_count,
    )
    adapter = BookWalkerAdapter(
        auto_login_email="reader@example.test",
        auto_login_password="password-not-logged",
    )
    adapter.read_link_wait_timeout_ms = 500
    adapter.strict_entry_initial_settle_ms = FAST_STRICT_SETTLE_MS
    adapter.strict_candidate_poll_interval_ms = FAST_STRICT_POLL_INTERVAL_MS
    await adapter.configure_run(browser_page, "quota")
    await adapter.initialize(browser_page)

    assert browser_page.url == f"{VIEWER_BASE}?cid={PRODUCT_ID}&entry=quota"
    assert await browser_page.evaluate("window.name") == "reader@example.test"
    assert product_request_count == [1]
    assert adapter._auto_login_attempted


async def test_bookwalker_quota_waits_for_delayed_login_form_mount(
    browser_page: Page,
) -> None:
    product_request_count = [0]
    await _goto_login_redirect_product(
        browser_page,
        login_redirects_to_viewer=True,
        product_request_count=product_request_count,
        login_mount_delay_ms=300,
    )
    adapter = BookWalkerAdapter(
        auto_login_email="reader@example.test",
        auto_login_password="password-not-logged",
    )
    adapter.read_link_wait_timeout_ms = 500
    adapter.strict_entry_initial_settle_ms = FAST_STRICT_SETTLE_MS
    adapter.strict_candidate_poll_interval_ms = FAST_STRICT_POLL_INTERVAL_MS
    adapter.strict_entry_destination_poll_interval_ms = 20
    await adapter.configure_run(browser_page, "quota")
    await adapter.initialize(browser_page)

    assert browser_page.url == f"{VIEWER_BASE}?cid={PRODUCT_ID}&entry=quota"
    assert await browser_page.evaluate("window.name") == "reader@example.test"
    assert product_request_count == [1]


async def test_bookwalker_quota_login_redirect_without_credentials_fails_explicitly(
    browser_page: Page,
) -> None:
    product_request_count = [0]
    await _goto_login_redirect_product(
        browser_page,
        login_redirects_to_viewer=True,
        product_request_count=product_request_count,
    )
    adapter = BookWalkerAdapter()
    adapter.read_link_wait_timeout_ms = 500
    adapter.strict_entry_initial_settle_ms = FAST_STRICT_SETTLE_MS
    adapter.strict_candidate_poll_interval_ms = FAST_STRICT_POLL_INTERVAL_MS
    await adapter.configure_run(browser_page, "quota")

    with pytest.raises(
        BookWalkerLoginError,
        match="BookWalker auto-login is required but BOOKWALKER_EMAIL / BOOKWALKER_PASSWORD are not configured",
    ):
        await adapter.initialize(browser_page)
    assert product_request_count == [1]


async def test_bookwalker_quota_login_form_remaining_fails_without_retry(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bookwalker_login_module, "_LOGIN_RESULT_TIMEOUT_MS", 20)
    product_request_count = [0]
    await _goto_login_redirect_product(
        browser_page,
        login_redirects_to_viewer=False,
        product_request_count=product_request_count,
    )
    adapter = BookWalkerAdapter(
        auto_login_email="reader@example.test",
        auto_login_password="password-not-logged",
    )
    adapter.read_link_wait_timeout_ms = 500
    adapter.strict_entry_initial_settle_ms = FAST_STRICT_SETTLE_MS
    adapter.strict_candidate_poll_interval_ms = FAST_STRICT_POLL_INTERVAL_MS
    await adapter.configure_run(browser_page, "quota")

    with pytest.raises(BookWalkerLoginError, match="login form is still visible"):
        await adapter.initialize(browser_page)
    assert product_request_count == [1]
    assert adapter._auto_login_attempted


async def test_bookwalker_quota_login_unexpected_redirect_fails_safe(
    browser_page: Page,
) -> None:
    product_request_count = [0]
    await _goto_login_redirect_product(
        browser_page,
        login_redirects_to_viewer=True,
        product_request_count=product_request_count,
        login_destination=PRODUCT_URL,
    )
    adapter = BookWalkerAdapter(
        auto_login_email="reader@example.test",
        auto_login_password="password-not-logged",
    )
    adapter.read_link_wait_timeout_ms = 500
    adapter.strict_entry_initial_settle_ms = FAST_STRICT_SETTLE_MS
    adapter.strict_candidate_poll_interval_ms = FAST_STRICT_POLL_INTERVAL_MS
    await adapter.configure_run(browser_page, "quota")

    with pytest.raises(BookWalkerStrictEntryError, match="did not reach the target viewer"):
        await adapter.initialize(browser_page)
    assert adapter._auto_login_attempted


async def test_bookwalker_quota_unknown_destination_fails_at_entry(
    browser_page: Page,
) -> None:
    product_request_count = [0]
    await _goto_login_redirect_product(
        browser_page,
        login_redirects_to_viewer=False,
        product_request_count=product_request_count,
        reader_destination="https://bookwalker.jp/unexpected/",
    )
    adapter = BookWalkerAdapter()
    adapter.read_link_wait_timeout_ms = 500
    adapter.strict_entry_initial_settle_ms = FAST_STRICT_SETTLE_MS
    adapter.strict_candidate_poll_interval_ms = FAST_STRICT_POLL_INTERVAL_MS
    adapter.navigation_wait_timeout_ms = 150
    adapter.strict_entry_destination_poll_interval_ms = 20
    await adapter.configure_run(browser_page, "quota")

    with pytest.raises(
        BookWalkerStrictEntryError,
        match="destination did not resolve to viewer or login form",
    ):
        await adapter.initialize(browser_page)
    assert product_request_count == [2]


async def test_bookwalker_quota_without_login_form_does_not_call_auto_login(
    browser_page: Page,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unexpected_auto_login(*_args, **_kwargs) -> None:
        pytest.fail("auto-login should not run for an active session")

    monkeypatch.setattr(
        bookwalker_adapter_module,
        "submit_bookwalker_login_form",
        unexpected_auto_login,
    )
    controls = _control_html(action="read_maruyomi", text="10分まる読み", entry="quota")
    await _initialize_strict(
        browser_page,
        "quota",
        controls,
        initial_settle_ms=FAST_STRICT_SETTLE_MS,
        poll_interval_ms=FAST_STRICT_POLL_INTERVAL_MS,
    )
    assert "entry=quota" in browser_page.url


async def test_bookwalker_standalone_login_helper_keeps_cta_entry(
    browser_page: Page,
) -> None:
    viewer_url = f"{VIEWER_BASE}?cid={PRODUCT_ID}"
    home_html = '<a href="https://member.bookwalker.jp/login">ログイン</a>'
    login_html = f"""
    <form onsubmit="
      event.preventDefault();
      window.name = document.querySelector('[name=email]').value;
      window.location.href = '{viewer_url}';
    ">
      <input type="email" name="email">
      <input type="password" name="password">
      <button type="submit">ログイン</button>
    </form>
    """

    async def fulfill_home(route) -> None:
        await route.fulfill(content_type="text/html", body=home_html)

    async def fulfill_login(route) -> None:
        await route.fulfill(content_type="text/html", body=login_html)

    async def fulfill_viewer(route) -> None:
        await route.fulfill(content_type="text/html", body=_viewer_html())

    await browser_page.route("https://bookwalker.jp/", fulfill_home)
    await browser_page.route("https://bookwalker.jp/**", fulfill_home)
    await browser_page.route("https://member.bookwalker.jp/**", fulfill_login)
    await browser_page.route("https://viewer.bookwalker.jp/**", fulfill_viewer)
    await browser_page.goto("https://bookwalker.jp/")
    await browser_page.set_content(home_html)
    await login_bookwalker(
        browser_page,
        email="reader@example.test",
        password="password-not-logged",
        home_url="https://bookwalker.jp/",
    )

    assert browser_page.url == viewer_url
    assert await browser_page.evaluate("window.name") == "reader@example.test"


async def test_bookwalker_strict_direct_clicks_only_owned(browser_page: Page) -> None:
    controls = """
    <a data-action-label="trial_reading" href="https://viewer.bookwalker.jp/trial">試し読み</a>
    """ + _control_html(action="reading", text="読む", entry="owned")
    await _initialize_strict(
        browser_page,
        "direct",
        controls,
        initial_settle_ms=FAST_STRICT_SETTLE_MS,
        poll_interval_ms=FAST_STRICT_POLL_INTERVAL_MS,
    )
    assert "entry=owned" in browser_page.url


async def test_bookwalker_strict_direct_clicks_purchased_owned_control(
    browser_page: Page,
) -> None:
    controls = _control_html(
        action="read_purchased", text="読む", entry="owned-purchased"
    )
    await _initialize_strict(
        browser_page,
        "direct",
        controls,
        initial_settle_ms=FAST_STRICT_SETTLE_MS,
        poll_interval_ms=FAST_STRICT_POLL_INTERVAL_MS,
    )
    assert "entry=owned-purchased" in browser_page.url


async def test_bookwalker_strict_direct_allows_owned_without_control_uuid(
    browser_page: Page,
) -> None:
    controls = _control_html(
        action="reading", text="読む", entry="owned", uuid=None
    )
    await _initialize_strict(
        browser_page,
        "direct",
        controls,
        initial_settle_ms=FAST_STRICT_SETTLE_MS,
        poll_interval_ms=FAST_STRICT_POLL_INTERVAL_MS,
    )
    assert "entry=owned" in browser_page.url


def _free_control_html() -> str:
    return (f'<a data-action-label="read_free" data-uuid="{PRODUCT_ID}" '
            f'href="{PRODUCT_URL}?sample=2">無料で読む</a>')


async def test_bookwalker_strict_free_uses_only_same_product_public_entry(browser_page: Page) -> None:
    controls = (_free_control_html()
                + _control_html(action="trial_reading", text="試し読み", entry="trial")
                + _control_html(action="read_maruyomi", text="10分まる読み", entry="quota"))
    await _initialize_strict(
        browser_page, "direct", controls, initial_settle_ms=FAST_STRICT_SETTLE_MS,
        poll_interval_ms=FAST_STRICT_POLL_INTERVAL_MS,
    )
    assert browser_page.url == f"{VIEWER_BASE}?cid={PRODUCT_ID}&cty=1"


@pytest.mark.parametrize("fault", ["quota", "duplicate", "owned", "hidden", "other-product", "expired"])
async def test_bookwalker_strict_free_never_uses_ambiguous_or_unproven_entry(browser_page: Page, fault: str):
    controls = _free_control_html()
    strategy = "direct"
    if fault == "quota":
        strategy = "quota"
    elif fault == "duplicate":
        controls += _free_control_html()
    elif fault == "owned":
        controls += _control_html(action="reading", text="読む", entry="owned")
    elif fault == "hidden":
        controls = f'<div style="display:none">{controls}</div>'
    elif fault == "other-product":
        controls = controls.replace(PRODUCT_ID, "00000000-0000-0000-0000-000000000001")
    else:
        controls = _control_html(action="trial_reading", text="試し読み", entry="trial")
    with pytest.raises(BookWalkerStrictEntryError):
        await _initialize_strict(
            browser_page, strategy, controls, timeout_ms=150,
            initial_settle_ms=FAST_STRICT_SETTLE_MS,
            poll_interval_ms=FAST_STRICT_POLL_INTERVAL_MS,
        )
    assert browser_page.url == PRODUCT_URL


@pytest.mark.parametrize("destination", ["trial", "trial-cty", "missing-cty", "duplicate-cty", "other-product", "missing-cid", "duplicate-cid"])
async def test_bookwalker_free_rejects_unproven_viewer(browser_page: Page, destination: str):
    await _goto_product(browser_page, _free_control_html())
    query = {"trial": f"cid={PRODUCT_ID}&cty=1&sample=1",
             "trial-cty": f"cid={PRODUCT_ID}&cty=2", "missing-cty": f"cid={PRODUCT_ID}",
             "duplicate-cty": f"cid={PRODUCT_ID}&cty=1&cty=1",
             "other-product": "cid=00000000-0000-0000-0000-000000000001&cty=1",
             "missing-cid": "cty=1", "duplicate-cid": f"cid={PRODUCT_ID}&cid={PRODUCT_ID}&cty=1"}[destination]

    async def redirect(route):
        await route.fulfill(content_type="text/html", body=(
            f"<script>location.href = {json.dumps(f'{VIEWER_BASE}?{query}')};</script>"
        ))

    await browser_page.route(f"{PRODUCT_URL}?sample=2", redirect)
    adapter = BookWalkerAdapter()
    adapter.strict_entry_initial_settle_ms = FAST_STRICT_SETTLE_MS
    adapter.strict_candidate_poll_interval_ms = FAST_STRICT_POLL_INTERVAL_MS
    await adapter.configure_run(browser_page, "direct")
    with pytest.raises(BookWalkerStrictEntryError):
        await adapter.initialize(browser_page)
    assert browser_page.url == f"{VIEWER_BASE}?{query}"


async def test_bookwalker_free_rechecks_control_before_click(browser_page: Page, monkeypatch):
    await _goto_product(browser_page, _free_control_html())
    adapter = BookWalkerAdapter()
    adapter.strict_entry_initial_settle_ms = FAST_STRICT_SETTLE_MS
    adapter.strict_candidate_poll_interval_ms = FAST_STRICT_POLL_INTERVAL_MS
    find = adapter._find_strict_read_link

    async def change_after_settle(page, kind):
        link, metadata = await find(page, kind)
        await link.evaluate("e => e.setAttribute('data-action-label', 'read_maruyomi')")
        return link, metadata

    monkeypatch.setattr(adapter, "_find_strict_read_link", change_after_settle)
    await adapter.configure_run(browser_page, "direct")
    with pytest.raises(BookWalkerStrictEntryError, match="changed before activation"):
        await adapter.initialize(browser_page)
    assert browser_page.url == PRODUCT_URL


async def test_bookwalker_strict_direct_rejects_maruyomi_only(
    browser_page: Page,
) -> None:
    controls = _control_html(action="read_maruyomi", text="10分まる読み", entry="quota")
    with pytest.raises(BookWalkerStrictEntryError, match="expected kind='owned'"):
        await _initialize_strict(browser_page, "direct", controls, timeout_ms=150)
    assert browser_page.url == PRODUCT_URL


async def test_bookwalker_strict_direct_multiple_owned_controls_fail(
    browser_page: Page,
) -> None:
    controls = (
        _control_html(action="reading", text="読む", entry="owned-a")
        + _control_html(action="reading", text="読む", entry="owned-b")
    )
    with pytest.raises(
        BookWalkerStrictEntryError, match="matching control was not stably unique"
    ):
        await _initialize_strict(browser_page, "direct", controls)
    assert browser_page.url == PRODUCT_URL


@pytest.mark.parametrize("strategy", ["direct", "quota"])
async def test_bookwalker_strict_trial_only_fails_before_click(
    browser_page: Page, strategy: str
) -> None:
    controls = _control_html(action="trial_reading", text="試し読み", entry="trial")
    with pytest.raises(BookWalkerStrictEntryError, match="observed kinds=trial"):
        await _initialize_strict(browser_page, strategy, controls, timeout_ms=150)
    assert browser_page.url == PRODUCT_URL


@pytest.mark.parametrize("strategy", ["direct", "quota"])
async def test_bookwalker_strict_subscription_only_fails(
    browser_page: Page, strategy: str
) -> None:
    controls = _control_html(
        action="subscription_reading", text="読み放題で読む", entry="subscription"
    )
    with pytest.raises(BookWalkerStrictEntryError):
        await _initialize_strict(browser_page, strategy, controls, timeout_ms=150)
    assert browser_page.url == PRODUCT_URL


@pytest.mark.parametrize("strategy", ["direct", "quota"])
async def test_bookwalker_strict_generic_viewer_only_fails(
    browser_page: Page, strategy: str
) -> None:
    controls = '<a href="https://viewer.bookwalker.jp/generic"></a>'
    with pytest.raises(BookWalkerStrictEntryError):
        await _initialize_strict(browser_page, strategy, controls, timeout_ms=150)
    assert browser_page.url == PRODUCT_URL


async def test_bookwalker_strict_wrong_strategy_does_not_fallback(browser_page: Page) -> None:
    controls = _control_html(action="reading", text="読む", entry="owned")
    with pytest.raises(BookWalkerStrictEntryError, match="expected kind='maruyomi'"):
        await _initialize_strict(browser_page, "quota", controls, timeout_ms=150)
    assert browser_page.url == PRODUCT_URL


async def test_bookwalker_strict_multiple_matching_controls_fail(browser_page: Page) -> None:
    controls = (
        _control_html(action="read_maruyomi", text="10分まる読み", entry="quota-a")
        + _control_html(action="read_maruyomi", text="10分まる読み", entry="quota-b")
    )
    with pytest.raises(
        BookWalkerStrictEntryError, match="matching control was not stably unique"
    ):
        await _initialize_strict(browser_page, "quota", controls)
    assert browser_page.url == PRODUCT_URL


async def test_bookwalker_strict_waits_for_transient_duplicate_to_settle(
    browser_page: Page,
) -> None:
    controls = (
        _control_html(action="read_maruyomi", text="10分まる読み", entry="old")
        + _control_html(action="read_maruyomi", text="10分まる読み", entry="new")
    )
    await _goto_product(browser_page, controls)
    stable_control = _control_html(
        action="read_maruyomi", text="10分まる読み", entry="stable"
    )
    await browser_page.locator("#js-read-check").evaluate(
        """
        (element, html) => setTimeout(() => { element.innerHTML = html; }, 350)
        """,
        stable_control,
    )

    adapter = BookWalkerAdapter()
    await adapter.configure_run(browser_page, "quota")
    await adapter.initialize(browser_page)
    assert "entry=stable" in browser_page.url


async def test_bookwalker_strict_overlapping_scopes_count_same_element_once(
    browser_page: Page,
) -> None:
    quota_url = f"{VIEWER_BASE}?cid={PRODUCT_ID}&entry=quota"
    await _goto_product(
        browser_page,
        f"""
        <div id="js-read-check-book-cover-main-button">
          <div id="js-read-check">
            <a data-action-label="read_maruyomi" href="{quota_url}" target="_blank">10分まる読み</a>
          </div>
        </div>
        """,
    )
    adapter = BookWalkerAdapter()
    await adapter.configure_run(browser_page, "quota")
    await adapter.initialize(browser_page)
    assert "entry=quota" in browser_page.url


async def test_bookwalker_strict_waits_for_delayed_maruyomi(browser_page: Page) -> None:
    controls = _control_html(action="trial_reading", text="試し読み", entry="trial")
    await _goto_product(browser_page, controls)
    quota_url = f"{VIEWER_BASE}?cid={PRODUCT_ID}&entry=quota"
    await browser_page.locator("#js-read-check").evaluate(
        f"""
        element => setTimeout(() => {{
          element.insertAdjacentHTML(
            'beforeend',
            '<a data-action-label="read_maruyomi" href="{quota_url}" target="_blank">10分まる読み</a>'
          );
        }}, 300)
        """
    )
    adapter = BookWalkerAdapter()
    await adapter.configure_run(browser_page, "quota")
    await adapter.initialize(browser_page)
    assert "entry=quota" in browser_page.url


async def test_bookwalker_strict_uuid_mismatch_is_excluded(browser_page: Page) -> None:
    controls = _control_html(
        action="read_maruyomi",
        text="10分まる読み",
        entry="wrong-uuid",
        uuid="00000000-0000-0000-0000-000000000000",
    )
    with pytest.raises(BookWalkerStrictEntryError):
        await _initialize_strict(browser_page, "quota", controls, timeout_ms=150)
    assert browser_page.url == PRODUCT_URL


@pytest.mark.parametrize(
    ("strategy", "control"),
    [
        (
            "direct",
            _control_html(action="reading", text="読む", entry="owned", uuid=None),
        ),
        (
            "quota",
            _control_html(
                action="read_maruyomi", text="10分まる読み", entry="quota", uuid=None
            ),
        ),
    ],
)
async def test_bookwalker_strict_requires_product_identity_before_candidates(
    browser_page: Page, strategy: str, control: str
) -> None:
    invalid_product_url = "https://bookwalker.jp/deabcdef-/"
    with pytest.raises(BookWalkerStrictEntryError, match="product identity"):
        await _initialize_strict(
            browser_page,
            strategy,
            control,
            product_url=invalid_product_url,
            timeout_ms=150,
        )
    assert browser_page.url == invalid_product_url


async def test_bookwalker_strict_uuid_comparison_is_case_insensitive(
    browser_page: Page,
) -> None:
    uppercase_product_url = f"https://bookwalker.jp/de{PRODUCT_ID.upper()}/"
    controls = _control_html(
        action="reading", text="読む", entry="owned", uuid=PRODUCT_ID
    )
    await _initialize_strict(
        browser_page,
        "direct",
        controls,
        product_url=uppercase_product_url,
        initial_settle_ms=FAST_STRICT_SETTLE_MS,
        poll_interval_ms=FAST_STRICT_POLL_INTERVAL_MS,
    )
    assert "entry=owned" in browser_page.url


async def test_bookwalker_auto_trial_fallback_still_navigates(browser_page: Page) -> None:
    controls = _control_html(action="trial_reading", text="試し読み", entry="trial")
    await _initialize_strict(
        browser_page,
        "auto",
        controls,
        timeout_ms=300,
        initial_settle_ms=FAST_STRICT_SETTLE_MS,
        poll_interval_ms=FAST_STRICT_POLL_INTERVAL_MS,
    )
    assert "entry=trial" in browser_page.url


async def test_bookwalker_strict_rejects_already_viewer_url(browser_page: Page) -> None:
    async def fulfill_viewer(route) -> None:
        await route.fulfill(content_type="text/html", body=_viewer_html())

    await browser_page.route("https://viewer.bookwalker.jp/**", fulfill_viewer)
    await browser_page.goto(f"{VIEWER_BASE}?cid={PRODUCT_ID}")
    adapter = BookWalkerAdapter()
    await adapter.configure_run(browser_page, "direct")
    with pytest.raises(BookWalkerStrictEntryError, match="already in a viewer"):
        await adapter.initialize(browser_page)


async def test_bookwalker_keeps_first_page_cover_spread_as_one_target(
    browser_page: Page,
) -> None:
    await browser_page.set_content(
        """
        <span id="pageSliderCounter">1 / 10</span>
        <div id="renderer">
          <div class="currentScreen">
            <canvas width="2000" height="1000" style="width:2000px;height:1000px"></canvas>
          </div>
        </div>
        """
    )
    await browser_page.evaluate(
        """
        () => {
          const canvas = document.querySelector('canvas');
          canvas.dataset.bookwalkerTraceId = 'cover';
          window.__bookwalkerDrawCalls = [
            {canvasId: 'cover', destination: [200, 0, 600, 1000]},
            {canvasId: 'cover', destination: [1200, 0, 600, 1000]},
          ];
        }
        """
    )

    targets = await BookWalkerAdapter().get_capture_targets(browser_page)

    assert len(targets) == 1
    assert await targets[0].evaluate(
        "element => ({width: element.width, height: element.height})"
    ) == {"width": 1600, "height": 1000}


@pytest.mark.parametrize(
    "transition",
    ["clean", "clear", "reset", "spread", "white_border", "missing_boundary",
     "clipped_clear", "transformed_clear", "missing_current", "wrong_epoch",
     "delayed_redraw", "counter_during_recheck"],
)
async def test_bookwalker_crops_first_page_cover_to_draw_geometry(
    browser_page: Page, transition: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    await browser_page.evaluate(bookwalker_adapter_module._DRAW_TRACE_SCRIPT)
    await browser_page.set_content(
        """
        <span id="pageSliderCounter">1 / 10</span>
        <div id="renderer">
          <div class="currentScreen">
            <canvas width="1904" height="985" style="width:1904px;height:985px"></canvas>
          </div>
        </div>
        """
    )
    await browser_page.evaluate(
        """
        mode => {
          const canvas = document.querySelector('canvas');
          canvas.width = 1904; canvas.height = 985;
          const ctx = canvas.getContext('2d');
          const previous = document.createElement('canvas');
          previous.width = 739; previous.height = 983;
          previous.getContext('2d').fillRect(0, 0, 739, 983);
          const cover = document.createElement('canvas');
          cover.width = 695; cover.height = 983;
          const source = cover.getContext('2d');
          source.fillStyle = 'white'; source.fillRect(0, 0, 695, 983);
          source.fillStyle = 'rgb(20,40,60)';
          source.fillRect(mode === 'white_border' ? 30 : 0, 0,
                          mode === 'white_border' ? 635 : 695, 983);
          if (mode !== 'clean') {
            ctx.drawImage(previous, 952, 0);
            if (mode === 'reset') canvas.width = 1904;
            else {
              if (mode === 'clipped_clear') {
                ctx.beginPath(); ctx.rect(0, 0, 100, 100); ctx.clip();
              }
              if (mode === 'transformed_clear') ctx.translate(10, 0);
              ctx.clearRect(0, 0, 1904, 985);
              if (mode === 'transformed_clear') ctx.resetTransform();
            }
          }
          ctx.fillStyle = 'white'; ctx.fillRect(0, 0, 1904, 985);
          window.__drawFreshCover = () => ctx.drawImage(cover, 605, 0);
          if (!['missing_current', 'delayed_redraw', 'counter_during_recheck'].includes(mode)) {
            if (mode === 'spread') {
              ctx.drawImage(cover, 213, 0); ctx.drawImage(cover, 996, 0);
            } else window.__drawFreshCover();
          }
          if (mode === 'missing_boundary') {
            delete window.__bookwalkerTransformTrace.activeSegments[canvas.dataset.bookwalkerTraceId];
          }
          if (mode === 'wrong_epoch') window.__bookwalkerDrawCalls.at(-1).traceEpoch += 1;
        }
        """,
        transition,
    )
    waits = []
    original_wait = browser_page.wait_for_timeout

    async def settle(milliseconds):
        waits.append(milliseconds)
        await original_wait(milliseconds)
        if transition == "delayed_redraw":
            await browser_page.evaluate("window.__drawFreshCover()")
        elif transition == "counter_during_recheck":
            await browser_page.locator('#pageSliderCounter').evaluate("n => n.textContent = '2/10'")

    monkeypatch.setattr(browser_page, "wait_for_timeout", settle)
    adapter = BookWalkerAdapter()
    if transition in {
        "missing_boundary", "clipped_clear", "transformed_clear", "missing_current",
        "wrong_epoch", "counter_during_recheck",
    }:
        with pytest.raises(bookwalker_adapter_module.UnknownPageStateError):
            await adapter.get_capture_targets(browser_page)
        assert waits == [50]
        assert await browser_page.locator('canvas[data-bookwalker-capture-run]').count() == 0
        if transition != "counter_during_recheck":
            # UNKNOWN must also escape the optional native-capture boundary;
            # Core must not receive None and save an old union crop instead.
            waits.clear()
            with pytest.raises(bookwalker_adapter_module.UnknownPageStateError):
                await adapter.capture_page(browser_page)
            assert waits == [50]
            assert adapter._capture_debug["bookwalker_capture"]["failure_reason"] is not None
        return
    targets = await adapter.get_capture_targets(browser_page)
    assert len(targets) == 1
    assert await targets[0].evaluate(
        "element => ({width: element.width, height: element.height})"
    ) == {"width": 1478 if transition == "spread" else 695, "height": 983}
    assert waits == ([50] if transition == "delayed_redraw" else [])
    debug = (await adapter.collect_debug_metadata(browser_page))["bookwalker_capture"]["cover_geometry"]
    assert debug["reason"] == "current cover frame"
    assert debug["selected_count"] == (2 if transition == "spread" else 1)
    if transition != "clean":
        assert debug["recorded_count"] > debug["selected_count"]  # History is retained, not erased.
    if transition == "white_border":
        assert await targets[0].evaluate("c => [...c.getContext('2d').getImageData(0,0,1,1).data]") == [255,255,255,255]
    # Exercise native selection too: a single fresh cover no longer takes the
    # union fallback just because a stale body draw is still in the ledger.
    if transition in {"clear", "reset", "white_border"}:
        captures = await adapter.capture_page(browser_page)
        assert captures is not None and len(captures) == 1
        assert Image.open(io.BytesIO(captures[0].data)).size == (695, 983)
        assert adapter._capture_debug["bookwalker_capture"]["native_selection"]["box_count"] == 1


@pytest.mark.parametrize(
    "mode", ["fill_background", "clear_background", "reader_failure", "failed_native", "truncated", "canvas_eviction",
             "recorder_failure", "state_changes"],
)
async def test_bookwalker_cover_renderer_diagnostics_record_execution_without_changing_capture(
    browser_page: Page, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    monkeypatch.setenv("BOOKWALKER_DIAGNOSTICS_DIR", str(tmp_path))
    adapter = BookWalkerAdapter()
    await adapter.configure_run(browser_page, "direct")
    await browser_page.evaluate(bookwalker_adapter_module._DRAW_TRACE_SCRIPT)
    await browser_page.set_content(
        '<span id="pageSliderCounter">347/355</span><div id="renderer">'
        '<div class="currentScreen"><canvas></canvas></div></div>'
    )
    await browser_page.evaluate("""mode => {
      const c=document.querySelector('#renderer canvas');c.width=1904;c.height=985;
      const ctx=c.getContext('2d');
      const old=document.createElement('canvas');old.width=739;old.height=983;
      old.getContext('2d').fillRect(0,0,739,983);
      const cover=document.createElement('canvas');cover.width=695;cover.height=983;
      cover.getContext('2d').fillStyle='rgb(20,40,60)';
      cover.getContext('2d').fillRect(0,0,695,983);
      ctx.drawImage(old,952,0);
      document.querySelector('#pageSliderCounter').textContent='1/355';
      if(mode!=='fill_background')ctx.clearRect(0,0,1904,985);
      if(mode==='state_changes') {
        ctx.save();ctx.translate(3,0);ctx.globalAlpha=0.5;
        ctx.globalCompositeOperation='copy';ctx.filter='blur(1px)';
      }
      ctx.fillStyle='white';ctx.fillRect(0,0,1904,985);
      if(mode==='state_changes')ctx.restore();
      for(let i=0;i<3;i++)ctx.drawImage(cover,605,0);
      if(mode==='recorder_failure') {
        Object.defineProperty(ctx,'fillStyle',{get(){throw new Error('synthetic recorder failure');}});
        ctx.drawImage(cover,605,0);
      }
      if(mode==='failed_native') {
        try { ctx.drawImage(document.createElement('div'),0,0,695,983); } catch(error) {}
      }
      if(mode==='truncated') for(let i=0;i<160;i++)ctx.fillRect(0,984,1,1);
      if(mode==='reader_failure') window.__bookwalkerCoverRendererDiagnostics=()=>{throw new Error('synthetic');};
      if(mode==='canvas_eviction') for(let i=0;i<5;i++) {
        const extra=document.createElement('canvas');extra.width=20;extra.height=20;
        document.querySelector('#renderer').appendChild(extra);
        extra.getContext('2d').fillRect(0,0,20,20);
      }
    }""", mode)
    if mode == "canvas_eviction":
        result = await browser_page.locator('#renderer .currentScreen canvas').evaluate(
            "c => window.__bookwalkerCoverRendererDiagnostics(c)"
        )
        assert result["available"] is False
        assert result["truncated"] is True and result["evicted_canvases"] > 0
        return
    captures = await adapter.capture_page(browser_page)
    if mode in {"fill_background", "failed_native"}:
        # A failed extra native call can affect the existing optional selection;
        # diagnostics must keep that behavior rather than grant capture authority.
        if captures is None:
            targets = await adapter.get_capture_targets(browser_page)
            assert await targets[0].evaluate('c => [c.width,c.height]') == (
                [1086,983] if mode == "fill_background" else [1300,983]
            )
            await adapter.cleanup_capture_targets(browser_page)
    else:
        assert captures is not None and len(captures) == 1
        assert Image.open(io.BytesIO(captures[0].data)).size == (695,983)
    debug = (await adapter.collect_debug_metadata(browser_page))["bookwalker_capture"]
    ledger = debug["cover_geometry"]["renderer_operations"]
    if mode == "reader_failure":
        assert ledger["available"] is False
        assert debug["cover_geometry"]["renderer_operations_refresh_failed"] is True
        return
    assert ledger["available"] is True
    assert ledger["stopped"] is True
    assert len(ledger["events"]) <= ledger["event_limit"] == 64
    if mode == "recorder_failure":
        assert ledger["truncated"] is True and ledger["recording_failures"] > 0
    elif mode == "truncated":
        assert ledger["truncated"] is True and ledger["evicted_events"] > 0
    else:
        assert ledger["truncated"] is False
        events = ledger["events"]
        assert any(e["operation"] == "canvas_dimension_reset" and e["native_returned"] for e in events)
        prior = next(e for e in events if e["operation"] == "drawImage")
        assert prior["counter_before"] == "347/355" and prior["native_returned"] is True
        background = next(e for e in events if e["operation"] == "fillRect")
        assert background["native_returned"] is True
        assert background["fill_style"] == "#ffffff"
        assert background["arguments"] == [0,0,1904,985]
        assert background["arguments_primitive_finite"] is True
        assert background["counter_before"] == "1/355"
        assert background["context_safety_before"]["knownNoClip"] is True
        assert background["content_version_after"] > background["content_version_before"]
        assert background["global_alpha"] == (0.5 if mode == "state_changes" else 1)
        assert background["composite"] == ("copy" if mode == "state_changes" else "source-over")
        assert background["filter"] == ("blur(1px)" if mode == "state_changes" else "none")
        assert background["transform_before"]["e"] == (3 if mode == "state_changes" else 0)
        if mode == "failed_native":
            assert any(e["operation"] == "drawImage" and not e["native_returned"] for e in events)
    count = ledger["observed_count"]
    await browser_page.locator('#renderer .currentScreen canvas').evaluate(
        "c => c.getContext('2d').fillRect(0,0,1,1)"
    )
    stopped = await browser_page.locator('#renderer .currentScreen canvas').evaluate(
        "c => window.__bookwalkerCoverRendererDiagnostics(c)"
    )
    assert stopped["observed_count"] == count
    assert adapter._diagnostics_path is not None
    rows = [json.loads(line) for line in adapter._diagnostics_path.read_text().splitlines()]
    assert rows[-1]["cover_geometry"]["renderer_operations"] == ledger
    if mode == "fill_background":
        assert rows[-1]["returned_path"] == "rendered_canvas"
        assert rows[-1]["cover_geometry"]["collection_phase"] == "rendered_fallback_complete"


async def test_bookwalker_crops_cover_from_pixels_when_geometry_is_missing(
    browser_page: Page,
) -> None:
    await browser_page.set_content(
        """
        <span id="pageSliderCounter">1 / 10</span>
        <div id="renderer">
          <div class="currentScreen">
            <canvas width="2000" height="1000" style="width:2000px;height:1000px"></canvas>
          </div>
        </div>
        """
    )
    await browser_page.locator("canvas").evaluate(
        "element => {"
        " const context = element.getContext('2d');"
        " context.fillStyle = 'rgb(20, 20, 20)';"
        " context.fillRect(700, 0, 600, 1000);"
        "}"
    )

    targets = await BookWalkerAdapter().get_capture_targets(browser_page)

    assert len(targets) == 1
    assert await targets[0].evaluate(
        "element => ({width: element.width, height: element.height})"
    ) == {"width": 600, "height": 1000}
