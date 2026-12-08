from __future__ import annotations

import asyncio
import base64
import copy
import struct
import zlib
from io import BytesIO

import pytest
from PIL import Image

from screenshot_crawler.core.capture import CaptureResult, capture_png_bytes
from screenshot_crawler.core.errors import CaptureUnavailableError, UnknownPageStateError
from screenshot_crawler.site_adapters.bookwalker import adapter as adapter_module
from screenshot_crawler.site_adapters.bookwalker.adapter import (
    _DRAW_TRACE_SCRIPT,
    _MATERIALIZE_NATIVE_SOURCE_SCRIPT,
    _SELECTED_COMPLETED_MAPPINGS_COMPACT_SCRIPT,
    BookWalkerAdapter,
    _capture_from_data_url,
    _encode_native_lossless_webp,
    _native_call_is_safe,
    _p4b_stable_batch_fallback_authority,
    _p4b_stable_current_fallback_authority,
    _trace_payload_stats,
    parse_bookwalker_final_pixel_verify,
    parse_bookwalker_lossless_jpeg_output,
)
from screenshot_crawler.site_adapters.bookwalker.lossless_jpeg import LosslessJpegResult
from screenshot_crawler.site_adapters.bookwalker.native_capture import (
    select_native_draw_calls,
)
from screenshot_crawler.site_adapters.bookwalker.original_capture import candidate_from_jpeg
from screenshot_crawler.site_adapters.bookwalker.purchased_mapping import (
    MAPPING_PROVEN,
    MappingAnalysis,
    PurchasedMapping,
    ScaledCanvasSourceCandidate,
    validate_scaled_canvas_source_analysis,
)

PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x04\x00\x00\x00\xb5\x1c\x0c\x02"
    b"\x00\x00\x00\x0bIDAT\x08\xd7c\x9a\xc0\xf0\x1f\x00\x05\x01\x01\x02"
    b"\x1b\xc9\x8d\x00\x00\x00\x00IEND\xaeB`\x82"
)

_blue_png_buffer = BytesIO()
Image.new("RGBA", (1, 1), (0, 0, 255, 255)).save(_blue_png_buffer, format="PNG")
PNG_BLUE_1X1 = _blue_png_buffer.getvalue()
JPEG_1X1 = (
    b"\xff\xd8\xff\xe0\x00\x04\x00\x00"
    b"\xff\xc0\x00\x11\x08\x00\x01\x00\x01\x03"
    b"\x01\x11\x00\x02\x11\x00\x03\x11\x00\xff\xd9"
)


@pytest.mark.parametrize("constructor", ["ImageBitmap", "HTMLCanvasElement", "HTMLImageElement", None])
@pytest.mark.parametrize("mutation", [None, "missing_key", "source_id", "operation", "destination", "canvas_snapshot"])
def test_batch_anchor_distinguishes_direct_bitmap_from_incomplete_canvas_proof(constructor, mutation):
    call = {
        "canvasId": "renderer", "traceOperationIndex": 12, "traceEpoch": 1,
        "sourceId": "actual-object", "source": {"constructor": constructor},
        "sourceCanvasId": None, "sourceContentVersion": None,
        "fullSourceSnapshotId": None, "targetSnapshotId": None,
        "targetContentVersionAfter": 7,
        "sourceRect": {"x": 0, "y": 0, "width": 1441, "height": 2048},
        "destination": {"x": 388, "y": 0, "width": 1041, "height": 1479},
    }
    selected = BookWalkerAdapter._p4b_selected_expected(call)
    if mutation == "missing_key":
        del selected["sourceCanvasId"]
    elif mutation == "source_id":
        selected["sourceId"] = "other-object"
    elif mutation == "operation":
        selected["operationIndex"] += 1
    elif mutation == "destination":
        selected["destination"] = {**selected["destination"], "x": 389}
    elif mutation == "canvas_snapshot":
        selected["fullSourceSnapshotId"] = "unexpected-snapshot"
    mismatches = BookWalkerAdapter._p4b_selected_mismatches(call, selected)
    assert bool(mismatches) is (constructor != "ImageBitmap" or mutation is not None)


def _png_bytes(image: Image.Image, **save_kwargs: object) -> bytes:
    output = BytesIO()
    image.save(output, format="PNG", **save_kwargs)
    return output.getvalue()


@pytest.mark.parametrize("mode", ["RGB", "RGBA", "P"])
def test_native_png_fallback_webp_round_trip_is_rgba_exact(mode: str) -> None:
    if mode == "P":
        image = Image.new("P", (2, 1))
        image.putpalette([10, 20, 30, 200, 100, 50] + [0] * 762)
        image.putdata([0, 1])
        image.info["transparency"] = 0
    else:
        image = Image.new(mode, (2, 1), (10, 20, 30, 90) if mode == "RGBA" else (10, 20, 30))
    png = _png_bytes(image)
    capture = capture_png_bytes(png)

    converted, debug = _encode_native_lossless_webp((capture,))

    assert converted[0].mime_type == "image/webp"
    assert converted[0].file_extension == ".webp"
    assert debug["used"] is True
    with Image.open(BytesIO(png)) as expected, Image.open(BytesIO(converted[0].data)) as actual:
        assert actual.size == expected.size
        assert actual.convert("RGBA").tobytes() == expected.convert("RGBA").tobytes()


def test_native_png_fallback_webp_keeps_high_precision_png() -> None:
    image = Image.new("I", (2, 1))
    image.putdata([0, 65535])
    capture = capture_png_bytes(_png_bytes(image))

    converted, debug = _encode_native_lossless_webp((capture,))

    assert converted == (capture,)
    assert debug["used"] is False
    assert debug["reason"] == "native_png_high_precision_unsupported"


@pytest.mark.parametrize("mode", ["RGB", "RGBA"])
def test_native_png_fallback_webp_rejects_16bit_ihdr_without_mutating_png(
    mode: str,
) -> None:
    png = bytearray(_png_bytes(Image.new(mode, (2, 1), 12)))
    png[24] = 16
    png[29:33] = struct.pack(">I", zlib.crc32(png[12:29]) & 0xFFFFFFFF)
    capture = capture_png_bytes(bytes(png))

    converted, debug = _encode_native_lossless_webp((capture,))

    assert converted == (capture,)
    assert converted[0].data == bytes(png)
    assert debug["reason"] == "native_png_high_precision_unsupported"


@pytest.mark.parametrize("failure", ["encode", "decode", "pixel"])
def test_native_png_fallback_webp_is_all_or_none_on_verification_failure(
    monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    first = capture_png_bytes(PNG_BLUE_1X1)
    second = capture_png_bytes(PNG_BLUE_1X1)
    original_save = Image.Image.save
    original_open = adapter_module.Image.open
    original_tobytes = Image.Image.tobytes
    open_count = 0
    tobytes_count = 0

    if failure == "encode":
        def fail_save(self: Image.Image, fp: object, *args: object, **kwargs: object) -> None:
            if kwargs.get("format") == "WEBP":
                raise OSError("synthetic_webp_encode_failure")
            original_save(self, fp, *args, **kwargs)

        monkeypatch.setattr(Image.Image, "save", fail_save)
    elif failure == "decode":
        def fail_decode(fp: object, *args: object, **kwargs: object) -> Image.Image:
            nonlocal open_count
            open_count += 1
            if open_count == 2:
                raise OSError("synthetic_webp_decode_failure")
            return original_open(fp, *args, **kwargs)

        monkeypatch.setattr(adapter_module.Image, "open", fail_decode)
    else:
        def mismatch_tobytes(self: Image.Image, *args: object, **kwargs: object) -> bytes:
            nonlocal tobytes_count
            tobytes_count += 1
            data = original_tobytes(self, *args, **kwargs)
            if tobytes_count == 2:
                return bytes([data[0] ^ 1]) + data[1:]
            return data

        monkeypatch.setattr(Image.Image, "tobytes", mismatch_tobytes)

    converted, debug = _encode_native_lossless_webp((first, second))

    assert converted == (first, second)
    assert debug["used"] is False
    assert debug["parts"] == []


def test_native_png_fallback_webp_keeps_all_png_when_second_part_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = capture_png_bytes(PNG_BLUE_1X1)
    second = capture_png_bytes(PNG_BLUE_1X1)
    original_save = Image.Image.save
    save_count = 0

    def fail_second_save(
        self: Image.Image, fp: object, *args: object, **kwargs: object
    ) -> None:
        nonlocal save_count
        if kwargs.get("format") == "WEBP":
            save_count += 1
            if save_count == 2:
                raise OSError("synthetic_second_part_encode_failure")
        original_save(self, fp, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", fail_second_save)

    converted, debug = _encode_native_lossless_webp((first, second))

    assert converted == (first, second)
    assert debug["used"] is False
    assert debug["reason"] == "native_webp_encode_failed"
    assert debug["parts"] == []


@pytest.fixture(params=(
    "bw-bv-epubs.bookwalker.jp",
    "viewer-epubs-ptrial.bookwalker.jp",
), ids=("purchased", "maruyomi"))
def reconstruction_host(request: pytest.FixtureRequest) -> str:
    return request.param


EMPTY_COMPACT_PAYLOAD = {
    "transportVersion": 1,
    "compactMappings": [],
    "retainedCompletedMappingCount": 0,
    "retainedCompletedTileRecordCount": 0,
    "activeSegmentCount": 0,
    "activeTileRecordCount": 0,
    "droppedCompletedMappingCount": 0,
    "droppedActiveSegmentCount": 0,
    "requestedMappingCount": 0,
    "returnedCompletedMappingCount": 0,
    "returnedTileRecordCount": 0,
    "missingMappingCount": 0,
    "compactSourceTableCount": 0,
    "compactTargetTableCount": 0,
    "compactTransformTableCount": 0,
    "compactCompositeTableCount": 0,
    "compactFilterTableCount": 0,
}


def _safe_call() -> dict:
    return {
        "source": {"constructor": "ImageBitmap", "width": 960, "height": 1280},
        "transform": {"a": 1, "b": 0, "c": 0, "d": 1, "e": 0, "f": 0},
        "globalCompositeOperation": "source-over",
        "filter": "none",
        "snapshotError": None,
    }


def test_capture_png_bytes_reads_dimensions() -> None:
    result = capture_png_bytes(PNG_1X1)

    assert (result.width, result.height) == (1, 1)


def test_native_data_url_is_decoded_to_capture_result() -> None:
    result = _capture_from_data_url(
        "data:image/png;base64," + base64.b64encode(PNG_1X1).decode("ascii")
    )

    assert result.data == PNG_1X1
    assert (result.width, result.height) == (1, 1)


def test_native_data_url_rejects_non_png() -> None:
    try:
        _capture_from_data_url("data:image/jpeg;base64,AAAA")
    except CaptureUnavailableError:
        pass
    else:
        raise AssertionError("non-PNG data URL must be rejected")


def test_native_safety_rejects_transform_composite_filter_and_copy_error() -> None:
    for field, value in (
        ("transform", {"a": 1, "b": 0, "c": 1, "d": 1, "e": 0, "f": 0}),
        ("globalCompositeOperation", "multiply"),
        ("filter", "blur(1px)"),
        ("snapshotError", "copy failed"),
    ):
        call = _safe_call()
        call[field] = value
        assert not _native_call_is_safe(call)


def test_native_safety_accepts_identity_source_over_without_filter() -> None:
    assert _native_call_is_safe(_safe_call())


@pytest.mark.parametrize(
    "field,value",
    [
        ("transform", {"a": 1, "b": 0, "c": 1, "d": 1, "e": 0, "f": 0}),
        ("globalAlpha", 0.5),
        ("globalCompositeOperation", "multiply"),
        ("filter", "blur(1px)"),
    ],
)
def test_direct_one_hop_draw_safety_fails_closed(field: str, value: object) -> None:
    record = {
        "transform": {"a": 1, "b": 0, "c": 0, "d": 1, "e": 0, "f": 0},
        "globalAlpha": 1,
        "globalCompositeOperation": "source-over",
        "filter": "none",
    }
    record[field] = value
    assert BookWalkerAdapter._direct_draw_is_safe(record) is False


def test_native_safety_accepts_purchased_viewer_canvas_sources() -> None:
    call = _safe_call()
    call["source"]["constructor"] = "HTMLCanvasElement"
    call["snapshotId"] = "snapshot-1"
    assert _native_call_is_safe(call)


def test_native_safety_rejects_other_non_image_sources() -> None:
    for constructor in ("HTMLImageElement", "OffscreenCanvas", None):
        call = _safe_call()
        call["source"]["constructor"] = constructor
        assert not _native_call_is_safe(call)


def test_native_safety_rejects_canvas_without_snapshot() -> None:
    call = _safe_call()
    call["source"]["constructor"] = "HTMLCanvasElement"
    assert _native_call_is_safe(call) is False


def test_deferred_materialization_materializes_snapshot_or_source_reference() -> None:
    assert "__bookwalkerMaterializeNativeSourceCrop" in _MATERIALIZE_NATIVE_SOURCE_SCRIPT
    assert "snapshotId" in _DRAW_TRACE_SCRIPT
    assert "sourceConstructor" in _DRAW_TRACE_SCRIPT
    assert "sourceCanvasId" in _DRAW_TRACE_SCRIPT
    assert "nonImageBitmapDraws" in _DRAW_TRACE_SCRIPT
    assert "MAX_NON_IMAGE_BITMAP_DRAW_RECORDS" in _DRAW_TRACE_SCRIPT
    assert "retainedCompletedMappingSummaries" in _SELECTED_COMPLETED_MAPPINGS_COMPACT_SCRIPT
    assert "globalAlpha" in _DRAW_TRACE_SCRIPT
    assert "clearRect" in _DRAW_TRACE_SCRIPT
    assert "putImageData" in _DRAW_TRACE_SCRIPT


def test_native_selection_rejects_one_source_for_two_spread_parts() -> None:
    first = _native_call_fixture()
    second = _native_call_fixture()
    second["destination"] = {"x": 100, "y": 0, "width": 100, "height": 100}
    assert (
        select_native_draw_calls(
            [first, second],
            canvas_id="content",
            canvas_width=200,
            canvas_height=100,
            boxes=[
                {"x": 0, "y": 0, "width": 100, "height": 100},
                {"x": 100, "y": 0, "width": 100, "height": 100},
            ],
        )
        is None
    )


def test_native_selection_allows_repeated_source_when_snapshots_were_saved() -> None:
    first = _native_call_fixture()
    second = _native_call_fixture()
    first["source"]["constructor"] = "HTMLCanvasElement"
    second["source"]["constructor"] = "HTMLCanvasElement"
    first["snapshotId"] = "snapshot-1"
    second["destination"] = {"x": 100, "y": 0, "width": 100, "height": 100}
    second["snapshotId"] = "snapshot-2"
    selected = select_native_draw_calls(
        [first, second],
        canvas_id="content",
        canvas_width=200,
        canvas_height=100,
        boxes=[
            {"x": 0, "y": 0, "width": 100, "height": 100},
            {"x": 100, "y": 0, "width": 100, "height": 100},
        ],
    )
    assert selected is not None


def test_native_selection_debug_reports_normalization_and_ambiguity() -> None:
    debug: dict[str, object] = {}
    first = _native_call_fixture()
    second = _native_call_fixture()
    second["sourceId"] = "page-2"
    selected = select_native_draw_calls(
        [first, second],
        canvas_id="content",
        canvas_width=200,
        canvas_height=100,
        boxes=[{"x": 0, "y": 0, "width": 100, "height": 100}],
        selection_debug=debug,
    )
    assert selected is None
    assert debug == {
        "draw_call_count": 2,
        "canvas_draw_call_count": 2,
        "normalized_candidate_count": 2,
        "normalized_rejected_count": 0,
        "box_count": 1,
        "outcome": "rejected",
        "rejection_branch": "ambiguous_source_id",
        "rejection_box_index": 0,
    }

    boundary_debug: dict[str, object] = {}
    boundary = _native_call_fixture()
    boundary["destination"] = {
        "x": 0,
        "y": 0,
        "width": 99.5,
        "height": 100,
    }
    assert (
        select_native_draw_calls(
            [boundary],
            canvas_id="content",
            canvas_width=200,
            canvas_height=100,
            boxes=[{"x": 0, "y": 0, "width": 100, "height": 100}],
            selection_debug=boundary_debug,
        )
        is not None
    )
    assert boundary_debug["normalized_candidate_count"] == 1
    assert boundary_debug["outcome"] == "selected"


class _FakeCanvas:
    async def element_handle(self) -> None:
        return None

    async def get_attribute(self, name: str) -> str | None:
        assert name == "data-bookwalker-trace-id"
        return "content"

    async def evaluate(self, _expression: str) -> dict[str, int]:
        return {"width": 100, "height": 100}


class _FakeLocator:
    async def count(self) -> int:
        return 0

    async def evaluate_all(self, _expression: str) -> None:
        return None


class _FakePage:
    def __init__(self, calls: list[dict]) -> None:
        self.calls = calls
        self.geometry_cleared = False
        self.native_cleared = False
        self.materialize_count = 0
        self.last_handle: _FakeHandle | None = None

    async def evaluate(self, expression: str, *_args: object) -> object:
        if "__bookwalkerNativeDrawCalls" in expression and ".filter" in expression:
            return self.calls
        if "__bookwalkerMaterializeNativeSourceCrop" in expression:
            self.materialize_count += 1
            payload = _args[0]
            return [
                {
                    "dataUrl": (
                        "data:image/png;base64,"
                        + base64.b64encode(PNG_1X1).decode()
                    ),
                    "error": None,
                }
                for _item in payload  # type: ignore[union-attr]
            ]
        if "__bookwalkerNativeCaptureEnabled = false" in expression:
            self.native_cleared = True
        if "__bookwalkerDrawCalls = []" in expression:
            self.geometry_cleared = True
        return None

    async def evaluate_handle(self, _expression: str, payload: object) -> _FakeHandle:
        self.materialize_count += 1
        items = payload if isinstance(payload, list) else []
        self.last_handle = _FakeHandle([
            {
                "dataUrl": "data:image/png;base64," + base64.b64encode(PNG_1X1).decode(),
                "error": None,
                "fullSourceSnapshotId": item.get("fullSourceSnapshotId") if isinstance(item, dict) else None,
                "targetSnapshotId": item.get("targetSnapshotId") if isinstance(item, dict) else None,
            }
            for item in items
        ])
        return self.last_handle

    def locator(self, _selector: str) -> _FakeLocator:
        return _FakeLocator()


class _FakeHandle:
    def __init__(self, value: object) -> None:
        self.value = value
        self.disposed = False

    async def get_property(self, name: str) -> _FakeHandle | None:
        if isinstance(self.value, list):
            try:
                return _FakeHandle(self.value[int(name)])
            except (IndexError, ValueError):
                return None
        if isinstance(self.value, dict):
            return _FakeHandle(self.value.get(name))
        return None

    async def evaluate(self, _expression: str) -> object:
        return self.value

    async def dispose(self) -> None:
        self.disposed = True


class _TestBookWalkerAdapter(BookWalkerAdapter):
    async def get_capture_target(self, page: _FakePage) -> _FakeCanvas:
        return _FakeCanvas()

    async def _page_draw_rectangles(
        self, page: _FakePage, canvas: _FakeCanvas
    ) -> list[dict[str, int]]:
        return [{"x": 0, "y": 0, "width": 100, "height": 100}]


@pytest.mark.asyncio
@pytest.mark.parametrize("renderer_exact", [True, False])
async def test_capture_window_final_join_requires_current_token_identity_and_roi(
    monkeypatch: pytest.MonkeyPatch,
    renderer_exact: bool,
) -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "synthetic-book"

    class Page:
        def __init__(self, exact: bool) -> None:
            self.exact = exact

        async def evaluate(self, _expression: str, *_args: object) -> dict[str, object]:
            return {"available": True, "exact": self.exact}

    selected = [{
        "captureWindowToken": "window-7",
        "captureWindowRetained": True,
        "pageCounter": "2/3",
        "bookIdentity": "synthetic-book",
        "traceEpoch": 4,
    }]
    result = await adapter._capture_window_final_join(
        Page(renderer_exact), selected, {"selected": {}}, object(), object()
    )
    assert result["required"] is True
    assert result["exact"] is renderer_exact

    async def stale_page(_self: object, _expression: str, *_args: object) -> dict[str, object]:
        return {"available": False, "exact": False, "reason": "capture window identity changed"}

    monkeypatch.setattr(Page, "evaluate", stale_page)
    stale = await adapter._capture_window_final_join(
        Page(renderer_exact), selected, {"selected": {}}, object(), object()
    )
    assert stale["exact"] is False
    assert stale["reason"] == "capture window identity changed"


def _native_call_fixture(*, constructor: str | None = "ImageBitmap") -> dict:
    return {
        "canvasId": "content",
        "sourceId": "page-1",
        "source": {"constructor": constructor, "width": 1, "height": 1},
        "sourceRect": {"x": 0, "y": 0, "width": 1, "height": 1},
        "destination": {"x": 0, "y": 0, "width": 100, "height": 100},
        "transform": {"a": 1, "b": 0, "c": 0, "d": 1, "e": 0, "f": 0},
        "globalCompositeOperation": "source-over",
        "filter": "none",
        "snapshotId": None,
        "snapshotError": None,
    }


@pytest.mark.parametrize(
    "mutation",
    [None, "bookIdentity", "counter", "actualCanvasId", "geometryToken", "traceEpoch",
     "resetEpoch", "canvasWidth", "unsafe", "observer", "missing_part", "selected_tuple",
     "one_version_only", "regressed_version", "bool_version", "unavailable"],
)
def test_initial_batch_retry_requires_only_observed_version_changes(mutation) -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "book"
    before = {
        "traceId": "2", "actualCanvasId": "2", "bookIdentity": "book", "counter": "97/350",
        "geometryToken": "epoch", "traceEpoch": 105, "resetEpoch": 2,
        "canvasWidth": 1904, "canvasHeight": 985, "connected": True,
        "geometryHistoryIncomplete": False, "observerFlushed": True,
        "observerAvailable": True, "observerTakeRecordsAvailable": True, "unknownMutation": False,
        "geometryVersion": 148, "targetContentVersion": 1079,
    }
    after = {**before, "geometryVersion": 150, "targetContentVersion": 1094}
    calls = [
        {
            "canvasId": "2", "traceOperationIndex": index + 10, "traceEpoch": 105,
            "sourceId": "source", "sourceCanvasId": "source-canvas", "sourceContentVersion": 3,
            "fullSourceSnapshotId": f"source-{index}", "targetSnapshotId": f"target-{index}",
            "targetContentVersionAfter": 1080 + index,
            "sourceRect": {"x": 0, "y": 0, "width": 600, "height": 600},
            "destination": {"x": index * 600, "y": 0, "width": 600, "height": 600},
        }
        for index in range(2)
    ]
    if mutation in {"bookIdentity", "counter", "actualCanvasId", "geometryToken"}:
        after[mutation] = "different"
    elif mutation in {"traceEpoch", "resetEpoch", "canvasWidth"}:
        after[mutation] += 1
    elif mutation == "unsafe":
        before["unknownMutation"] = after["unknownMutation"] = True
    elif mutation == "observer":
        before["observerAvailable"] = after["observerAvailable"] = False
    elif mutation == "one_version_only":
        after["geometryVersion"] = before["geometryVersion"]
    elif mutation == "regressed_version":
        after["targetContentVersion"] = 1078
    elif mutation == "bool_version":
        after["targetContentVersion"] = True
    parts = [{**after, "selected": adapter._p4b_selected_expected(call)} for call in calls]
    probe = {"available": mutation != "unavailable", "common": after, "parts": parts}
    if mutation == "missing_part":
        parts.pop()
    if mutation == "selected_tuple":
        parts[1]["selected"]["sourceContentVersion"] += 1
    assert adapter._initial_batch_redraw_retry_allowed(before, calls, probe) is (mutation is None)


def test_executed_clear_promotion_requires_single_native_selection() -> None:
    assert adapter_module._strict_executed_clear_capture_allowed(1, 1) is True
    assert adapter_module._strict_executed_clear_capture_allowed(2, 2) is False
    assert adapter_module._strict_executed_clear_capture_allowed(2, 1) is False
    assert adapter_module._strict_executed_clear_capture_allowed(1, 2) is False


def test_executed_clear_batch_promotion_requires_exact_two_anchor() -> None:
    assert adapter_module._strict_executed_clear_batch_capture_allowed(
        2, 2, {"available": True, "common": {}, "parts": [{}, {}]}
    ) is True
    assert adapter_module._strict_executed_clear_batch_capture_allowed(
        1, 1, {"available": True, "common": {}, "parts": [{}, {}]}
    ) is False


def test_p4b_batch_selection_requires_two_nonoverlapping_destinations() -> None:
    left = {"destination": {"x": 0, "y": 0, "width": 10, "height": 10}}
    right = {"destination": {"x": 10, "y": 0, "width": 10, "height": 10}}
    overlap = {"destination": {"x": 9, "y": 0, "width": 10, "height": 10}}
    adapter = BookWalkerAdapter()
    assert adapter._p4b_exact_two_nonoverlap([left, right]) is True
    assert adapter._p4b_exact_two_nonoverlap([left, overlap]) is False
    assert adapter._p4b_exact_two_nonoverlap([left]) is False
    assert adapter_module._strict_executed_clear_batch_capture_allowed(
        2, 2, {"available": False, "common": {}, "parts": [{}, {}]}
    ) is False


async def test_native_success_clears_geometry_but_failure_keeps_fallback_trace() -> None:
    success_page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()

    result = await adapter.capture_page(success_page)  # type: ignore[arg-type]

    assert result is not None
    assert result[0].mime_type == "image/webp"
    assert result[0].file_extension == ".webp"
    assert success_page.native_cleared
    assert success_page.geometry_cleared

    failure_page = _FakePage([_native_call_fixture(constructor="HTMLImageElement")])
    result = await adapter.capture_page(failure_page)  # type: ignore[arg-type]

    assert result is None
    assert failure_page.native_cleared
    assert not failure_page.geometry_cleared

    await adapter.cleanup_capture_targets(failure_page)  # type: ignore[arg-type]
    assert failure_page.geometry_cleared


@pytest.mark.parametrize('width,height', [(1, 1), (0.5, 1), (1, 0.5), (0.5, 0.5)])
async def test_native_source_png_is_materialized_only_for_selected_calls(width, height) -> None:
    call = _native_call_fixture()
    call['sourceRect'].update(width=width, height=height)
    page = _FakePage([call])
    adapter = _TestBookWalkerAdapter()

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result is not None
    assert (result[0].width, result[0].height) == (1, 1)
    assert result[0].mime_type == 'image/webp'
    assert page.materialize_count == 1


async def test_terminal_materialization_does_not_pin_auxiliary_handles() -> None:
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()
    result = await adapter._materialize_native_source_crops(
        page, [_native_call_fixture()], pin_auxiliary=False
    )
    assert result and result[0]["sourceCropPng"]
    assert adapter._capture_snapshot_handles == []


async def test_snapshot_handle_cleanup_releases_all_and_preserves_cancellation() -> None:
    class CancelOnDispose:
        def __init__(self) -> None:
            self.disposed = False

        async def dispose(self) -> None:
            self.disposed = True
            raise asyncio.CancelledError

    class NormalDispose:
        def __init__(self) -> None:
            self.disposed = False

        async def dispose(self) -> None:
            self.disposed = True

    cancelled = CancelOnDispose()
    normal = NormalDispose()
    adapter = _TestBookWalkerAdapter()
    adapter._capture_snapshot_handles = [cancelled, normal]
    with pytest.raises(asyncio.CancelledError):
        await adapter._dispose_capture_snapshot_handles()
    assert cancelled.disposed is True
    assert normal.disposed is True
    assert adapter._capture_snapshot_handles == []


@pytest.mark.parametrize("error_type", [asyncio.CancelledError, RuntimeError])
async def test_capture_cleanup_releases_handles_when_native_cleanup_raises(
    error_type: type[BaseException],
) -> None:
    class CleanupRaisingAdapter(_TestBookWalkerAdapter):
        async def _clear_native_capture(self, _page: _FakePage) -> None:
            raise error_type("injected native cleanup failure")

    page = _FakePage([_native_call_fixture()])
    adapter = CleanupRaisingAdapter()
    with pytest.raises(error_type, match="injected native cleanup failure"):
        await adapter.capture_page(page)  # type: ignore[arg-type]
    assert page.last_handle is not None
    assert page.last_handle.disposed is True
    assert adapter._capture_snapshot_handles == []


async def test_direct_cover_path_respects_original_jpeg_capture_flag() -> None:
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()
    adapter.enable_original_jpeg_capture = False

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result is not None
    assert result[0].mime_type == "image/webp"
    assert adapter._capture_debug["bookwalker_capture"]["returned_path"] == (
        "native_lossless_webp"
    )


async def test_native_webp_encode_failure_keeps_native_png_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()

    def fail_webp(captures: tuple[CaptureResult, ...]) -> tuple[tuple[CaptureResult, ...], dict[str, object]]:
        return captures, {
            "attempted": True,
            "used": False,
            "reason": "synthetic_webp_encode_failure",
            "elapsed_ms": 1.0,
        }

    monkeypatch.setattr(adapter_module, "_encode_native_lossless_webp", fail_webp)

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result is not None
    assert result[0].mime_type == "image/png"
    debug = adapter._capture_debug["bookwalker_capture"]
    assert debug["returned_path"] == "native_png"
    assert debug["native_webp"]["reason"] == "synthetic_webp_encode_failure"


async def test_canvas_source_snapshot_is_materialized_after_selection() -> None:
    call = _native_call_fixture(constructor="HTMLCanvasElement")
    call["snapshotId"] = "snapshot-1"
    page = _FakePage([call])
    adapter = _TestBookWalkerAdapter()

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result is not None
    assert page.materialize_count == 1


async def test_canvas_mode_returns_none_without_touching_native_capture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BOOKWALKER_CAPTURE_MODE", "canvas")
    monkeypatch.setenv("BOOKWALKER_LOSSLESS_JPEG_OUTPUT", "1")
    page = _FakePage([])
    adapter = _TestBookWalkerAdapter()
    _add_reconstruction_candidate(adapter)
    reconstruction_called = False

    async def unexpected_reconstruction(*_args: object) -> object:
        nonlocal reconstruction_called
        reconstruction_called = True
        return None

    monkeypatch.setattr(
        adapter,
        "_evaluate_lossless_reconstruction",
        unexpected_reconstruction,
    )

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result is None
    assert page.materialize_count == 0
    assert reconstruction_called is False
    debug = await adapter.collect_debug_metadata(page)  # type: ignore[arg-type]
    assert debug["bookwalker_capture"]["returned_path"] == "rendered_canvas"
    assert debug["bookwalker_capture"]["lossless_shadow"]["output_used"] is False


@pytest.mark.asyncio
async def test_existing_original_jpeg_wins_before_lossless_shadow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BOOKWALKER_LOSSLESS_JPEG_OUTPUT", raising=False)
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()
    original = CaptureResult(b"original-jpeg", 1, 1, "image/jpeg", ".jpg")
    shadow_called = False

    async def original_capture(_page: object, _native: tuple[CaptureResult, ...]) -> tuple[CaptureResult, ...]:
        return (original,)

    async def shadow(*_args: object) -> dict[str, object]:
        nonlocal shadow_called
        shadow_called = True
        return {}

    monkeypatch.setattr(adapter, "_capture_original_jpegs", original_capture)
    monkeypatch.setattr(adapter, "_evaluate_lossless_reconstruction", shadow)

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result == (original,)
    assert shadow_called is False
    debug = await adapter.collect_debug_metadata(page)  # type: ignore[arg-type]
    assert debug["bookwalker_capture"]["returned_path"] == "original_jpeg"
    assert debug["bookwalker_capture"]["lossless_shadow"]["output_enabled"] is True
    assert debug["bookwalker_capture"]["lossless_shadow"]["output_used"] is False
    assert debug["bookwalker_capture"]["timing_ms"]["original_jpeg_match_ms"] >= 0


@pytest.mark.asyncio
async def test_supported_direct_original_jpeg_is_returned_byte_for_byte(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
) -> None:
    monkeypatch.delenv("BOOKWALKER_LOSSLESS_JPEG_OUTPUT", raising=False)
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()
    candidate = candidate_from_jpeg(
        JPEG_1X1,
        url=f"https://{reconstruction_host}/page.jpeg",
        sequence=1,
    )
    assert candidate is not None
    adapter._original_candidates.add(candidate)

    async def fake_signature(
        _page: object,
        _data: bytes,
        _mime_type: str,
    ) -> str:
        return "same-image"

    shadow_called = False

    async def shadow(*_args: object) -> dict[str, object]:
        nonlocal shadow_called
        shadow_called = True
        return {}

    monkeypatch.setattr(adapter_module, "image_signature", fake_signature)
    monkeypatch.setattr(adapter, "_evaluate_lossless_reconstruction", shadow)

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result is not None
    assert result[0].data == candidate.data
    assert result[0].mime_type == "image/jpeg"
    assert result[0].file_extension == ".jpg"
    assert shadow_called is False
    debug = await adapter.collect_debug_metadata(page)  # type: ignore[arg-type]
    assert debug["bookwalker_capture"]["returned_path"] == "original_jpeg"
    assert (
        debug["bookwalker_capture"]["original_match"]["original_attempt_count"]
        == 1
    )
    assert (
        debug["bookwalker_capture"]["original_match"]["original_retry_wait_count"]
        == 0
    )
    assert debug["bookwalker_capture"]["timing_ms"]["original_retry_wait_ms"] == 0


def _add_reconstruction_candidate(
    adapter: BookWalkerAdapter, host: str = "bw-bv-epubs.bookwalker.jp",
) -> None:
    candidate = candidate_from_jpeg(
        JPEG_1X1,
        url=f"https://{host}/page.jpeg",
        sequence=1,
    )
    assert candidate is not None
    adapter._original_candidates.add(candidate)


def _evaluation(
    adapter: BookWalkerAdapter,
    captures: tuple[CaptureResult, ...] | None,
    *,
    spread_ready: bool,
) -> adapter_module.LosslessReconstructionEvaluation:
    return adapter_module.LosslessReconstructionEvaluation(
        debug={
            "attempted": True,
            "spread_ready": spread_ready,
            "output_enabled": adapter.lossless_jpeg_output_enabled,
            "output_used": False,
            "parts": [],
        },
        captures=captures,
    )


def _stable_atomic_proof(*, exact: bool, reason: str) -> dict[str, object]:
    anchor = {
        "traceId": "content",
        "actualCanvasId": "content",
        "bookIdentity": "book-1",
        "counter": "1/1",
        "geometryToken": "geometry-1",
        "traceEpoch": 1,
        "geometryVersion": 1,
        "resetEpoch": 1,
        "canvasWidth": 960,
        "canvasHeight": 1280,
        "targetContentVersion": 2,
        "connected": True,
        "geometryHistoryIncomplete": False,
        "unknownMutation": False,
        "observerAvailable": True,
        "observerTakeRecordsAvailable": True,
        "observerFlushed": True,
        "selected": {
            "canvasId": "content",
            "operationIndex": 1,
            "sourceId": "source-1",
            "sourceCanvasId": "source-canvas-1",
            "traceEpoch": 1,
            "sourceRect": {"x": 0, "y": 0, "width": 960, "height": 1280},
            "destination": {"x": 0, "y": 0, "width": 960, "height": 1280},
            "sourceContentVersion": 2,
            "fullSourceSnapshotId": "snapshot-source",
            "targetSnapshotId": "snapshot-target",
            "targetContentVersionAfter": 2,
        },
    }
    return {
        "available": True,
        "exact": exact,
        "reason": reason,
        "current": {
            "available": True,
            "dimensions_equal": True,
            "exact": exact,
            "differing_pixel_count": 0 if exact else 1,
            "max_channel_difference": 0 if exact else 1,
        },
        "before": anchor,
        "after": anchor.copy(),
    }


def _redraw_anchor(operation_index: int) -> dict[str, object]:
    selected = {
        "canvasId": "content",
        "operationIndex": operation_index,
        "sourceId": "page-1",
        "sourceCanvasId": "source-canvas",
        "traceEpoch": 1,
        "sourceRect": {"x": 0, "y": 0, "width": 1, "height": 1},
        "destination": {"x": 0, "y": 0, "width": 100, "height": 100},
        "sourceContentVersion": 2,
        "fullSourceSnapshotId": "snapshot-source",
        "targetSnapshotId": "snapshot-target",
        "targetContentVersionAfter": 2,
    }
    return {
        "traceId": "content",
        "actualCanvasId": "content",
        "bookIdentity": "book-1",
        "counter": "1/1",
        "geometryToken": "geometry-1",
        "traceEpoch": 1,
        "connected": True,
        "geometryHistoryIncomplete": False,
        "unknownMutation": False,
        "observerAvailable": True,
        "observerTakeRecordsAvailable": True,
        "observerFlushed": True,
        "selected": selected,
    }


class _RedrawHandle:
    def __init__(self, anchor: dict[str, object]) -> None:
        self.anchor = anchor

    async def evaluate(self, expression: str, operation_index: int) -> object:
        del operation_index
        if expression == adapter_module._BOOKWALKER_NATIVE_ANCHOR_SCRIPT:
            return self.anchor
        raise AssertionError("unexpected handle evaluation")


class _RedrawCanvas:
    def __init__(self, handle: _RedrawHandle) -> None:
        self.handle = handle

    async def element_handle(self) -> _RedrawHandle:
        return self.handle

    async def get_attribute(self, name: str) -> str | None:
        assert name == "data-bookwalker-trace-id"
        return "content"

    async def evaluate(self, _expression: str) -> dict[str, int]:
        return {"width": 100, "height": 100}


class _RedrawPage:
    def __init__(self, calls: list[dict[str, object]]) -> None:
        self.calls = calls
        self.same_identity_checks = 0

    async def evaluate(self, expression: str, *_args: object) -> object:
        if "original === current" in expression:
            self.same_identity_checks += 1
            return True
        if "__bookwalkerNativeDrawCalls" in expression and ".filter" in expression:
            return self.calls
        return None


def _redraw_part(proof: dict[str, object]) -> dict[str, object]:
    exact_stage = {
        "available": True,
        "dimensions_equal": True,
        "exact": True,
        "differing_pixel_count": 0,
        "max_channel_difference": 0,
    }
    comparison = {
        "available": True,
        "dimensions_equal": True,
        "exact": True,
        "source": dict(exact_stage),
        "intermediate": dict(exact_stage),
        "final": dict(exact_stage),
        "p4b_atomic_current_roi": proof,
    }
    return {
        "candidate_count_full_exact": 1,
        "strict_mcu_aligned": True,
        "quantization_tables_equal": True,
        "mapping_proven": True,
        "raw_jpeg_exact": True,
        "coefficient_exact": True,
        "component_quantization_selectors_equal": True,
        "native_pixel_exact": True,
        "executed_clear_provenance": True,
        "cropped_chain_pixel_comparison": comparison,
        "cropped_chain_pixel_exact": True,
    }


async def _no_original_capture(
    _page: object,
    _native: tuple[CaptureResult, ...],
) -> None:
    return None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure_reason",
    ["current capture target identity changed", "atomic current ROI comparison failed"],
)
async def test_strict_executed_clear_identity_change_aborts_without_stale_png(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
    failure_reason: str,
) -> None:
    """A strict proof failure must not fall through to the old native image."""
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()
    _add_reconstruction_candidate(adapter, reconstruction_host)
    monkeypatch.setattr(adapter, "_capture_original_jpegs", _no_original_capture)
    async def no_direct(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(
        adapter,
        "_capture_direct_one_hop_original_jpeg",
        no_direct,
    )
    evaluation = _evaluation(adapter, None, spread_ready=False)
    evaluation.debug["parts"] = [{
        "executed_clear_provenance": True,
        "cropped_chain_pixel_comparison": {
            "p4b_atomic_current_roi": {
                "exact": False,
                "reason": failure_reason,
            },
        },
    }]

    async def evaluate(*_args: object, **_kwargs: object) -> adapter_module.LosslessReconstructionEvaluation:
        adapter._p4b_atomic_proof_active = True
        return evaluation

    monkeypatch.setattr(adapter, "_evaluate_lossless_reconstruction", evaluate)

    with pytest.raises(UnknownPageStateError):
        await adapter.capture_page(page)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_strict_executed_clear_stable_proof_failure_keeps_png_fallback(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
) -> None:
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()
    _add_reconstruction_candidate(adapter, reconstruction_host)
    monkeypatch.setattr(adapter, "_capture_original_jpegs", _no_original_capture)

    async def no_direct(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(adapter, "_capture_direct_one_hop_original_jpeg", no_direct)
    evaluation = _evaluation(adapter, None, spread_ready=False)
    evaluation.debug["parts"] = [{
        "executed_clear_provenance": True,
        "cropped_chain_pixel_comparison": {
            "p4b_atomic_current_roi": _stable_atomic_proof(
                exact=True, reason="stable JPEG proof unavailable"
            ),
        },
    }]

    async def evaluate(*_args: object, **_kwargs: object) -> adapter_module.LosslessReconstructionEvaluation:
        adapter._p4b_atomic_proof_active = True
        return evaluation

    monkeypatch.setattr(adapter, "_evaluate_lossless_reconstruction", evaluate)
    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result is not None
    assert result[0].mime_type == "image/webp"


def test_strict_png_fallback_requires_exact_current_roi_and_association() -> None:
    proof = _stable_atomic_proof(exact=True, reason="stable JPEG proof unavailable")
    assert _p4b_stable_current_fallback_authority(proof) is True
    proof["current"]["exact"] = False
    assert _p4b_stable_current_fallback_authority(proof) is False


def test_strict_batch_png_fallback_requires_both_current_rois_and_common_frame() -> None:
    part = _stable_atomic_proof(exact=True, reason="stable JPEG proof unavailable")
    proof = {
        "available": True,
        "exact": True,
        "before": [part["before"], copy.deepcopy(part["before"])],
        "after": [part["after"], copy.deepcopy(part["after"])],
        "current": [part["current"], copy.deepcopy(part["current"])],
    }
    assert _p4b_stable_batch_fallback_authority(proof) is True
    proof["current"][1]["exact"] = False
    assert _p4b_stable_batch_fallback_authority(proof) is False
    proof["current"][1]["exact"] = True
    proof["after"][0]["counter"] = "2/2"
    assert _p4b_stable_batch_fallback_authority(proof) is False
    proof = _stable_atomic_proof(exact=True, reason="stable JPEG proof unavailable")
    proof["before"]["selected"]["canvasId"] = "other-canvas"
    assert _p4b_stable_current_fallback_authority(proof) is False


@pytest.mark.asyncio
async def test_strict_redraw_reselection_guard_allows_only_one_attempt() -> None:
    adapter = _TestBookWalkerAdapter()
    adapter._p4b_atomic_proof_active = True
    adapter._p4b_redraw_attempted = True
    first = _evaluation(adapter, None, spread_ready=False)
    first.debug["parts"] = [{
        "cropped_chain_pixel_comparison": {
            "p4b_atomic_current_roi": {
                "exact": False,
                "reason": "initial renderer anchor changed",
            },
        },
    }]

    result = await adapter._maybe_reselect_lossless_reconstruction(
        _FakePage([]),
        first,
        (CaptureResult(PNG_1X1, 1, 1),),
        [_native_call_fixture()],
        p4b_initial_anchor=None,
        p4b_renderer_handle=None,
    )

    assert result is first


@pytest.mark.asyncio
async def test_strict_redraw_fallback_uses_fresh_native_buffer(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
) -> None:
    """A stable second proof failure must not return the pre-redraw PNG."""
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()
    _add_reconstruction_candidate(adapter, reconstruction_host)
    monkeypatch.setattr(adapter, "_capture_original_jpegs", _no_original_capture)

    async def no_direct(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(adapter, "_capture_direct_one_hop_original_jpeg", no_direct)
    first = _evaluation(adapter, None, spread_ready=False)

    async def evaluate(*_args: object, **_kwargs: object) -> adapter_module.LosslessReconstructionEvaluation:
        adapter._p4b_atomic_proof_active = True
        return first

    fresh = CaptureResult(b"fresh-redraw-png", 1, 1)
    second = _evaluation(adapter, None, spread_ready=False)
    second.debug["parts"] = [{
        "executed_clear_provenance": True,
        "cropped_chain_pixel_comparison": {
            "p4b_atomic_current_roi": _stable_atomic_proof(
                exact=True, reason="current DOM ROI exact"
            ),
        },
    }]

    async def reselect(*_args: object, **_kwargs: object) -> adapter_module.LosslessReconstructionEvaluation:
        adapter._p4b_redraw_native_captures = (fresh,)
        adapter._p4b_redraw_selected_draw_calls = [_native_call_fixture()]
        return second

    monkeypatch.setattr(adapter, "_evaluate_lossless_reconstruction", evaluate)
    monkeypatch.setattr(adapter, "_maybe_reselect_lossless_reconstruction", reselect)

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result is not None
    assert result[0].data == fresh.data


def _redraw_proof(
    anchor: dict[str, object], *, exact: bool, reason: str
) -> dict[str, object]:
    current = {
        "available": True,
        "dimensions_equal": True,
        "exact": exact,
        "differing_pixel_count": 0 if exact else 1,
        "max_channel_difference": 0 if exact else 1,
    }
    return {
        "available": True,
        "exact": exact,
        "reason": reason,
        "current": current,
        "before": anchor,
        "after": copy.deepcopy(anchor),
    }


def _redraw_calls() -> tuple[dict[str, object], dict[str, object]]:
    old_call = _native_call_fixture()
    old_call.update({
        "canvasId": "content",
        "sourceCanvasId": "source-canvas",
        "traceEpoch": 1,
        "traceOperationIndex": 10,
        "sourceContentVersion": 2,
        "fullSourceSnapshotId": "snapshot-source",
        "targetSnapshotId": "snapshot-target",
        "targetContentVersionAfter": 2,
        "source": {
            "constructor": "ImageBitmap",
            "width": 1,
            "height": 1,
            "contentVersion": 2,
        },
        "sourceRect": {"x": 0, "y": 0, "width": 1, "height": 1},
        "destination": {"x": 0, "y": 0, "width": 100, "height": 100},
    })
    new_call = copy.deepcopy(old_call)
    new_call["traceOperationIndex"] = 11
    return old_call, new_call


@pytest.mark.asyncio
async def test_production_redraw_driver_returns_fresh_png_after_stable_jpeg_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = _TestBookWalkerAdapter()
    adapter._p4b_atomic_proof_active = True
    adapter._initial_content_id = "book-1"
    old_call, new_call = _redraw_calls()
    initial = _redraw_anchor(10)
    handle = _RedrawHandle(_redraw_anchor(11))
    page = _RedrawPage([new_call])
    canvas = _RedrawCanvas(handle)
    first = _evaluation(adapter, None, spread_ready=False)
    first_part = _redraw_part(
        _redraw_proof(initial, exact=False, reason="initial renderer anchor changed")
    )
    first.debug["parts"] = [first_part]
    second = _evaluation(adapter, None, spread_ready=False)
    second.debug["parts"] = [_redraw_part(
        _redraw_proof(_redraw_anchor(11), exact=True, reason="stable JPEG proof unavailable")
    )]
    evaluate_calls = 0

    async def evaluate(*_args: object, **_kwargs: object) -> adapter_module.LosslessReconstructionEvaluation:
        nonlocal evaluate_calls
        evaluate_calls += 1
        return second

    async def materialize(*_args: object, **_kwargs: object) -> list[dict[str, object]]:
        return [{**new_call, "sourceCropPng": "data:image/png;base64," + base64.b64encode(PNG_BLUE_1X1).decode()}]

    async def get_canvas(_page: object) -> _RedrawCanvas:
        return canvas

    monkeypatch.setattr(adapter, "get_capture_target", get_canvas)
    monkeypatch.setattr(adapter, "_materialize_native_source_crops", materialize)
    monkeypatch.setattr(adapter, "_evaluate_lossless_reconstruction", evaluate)
    result = await adapter._maybe_reselect_lossless_reconstruction(
        page, first, (CaptureResult(PNG_1X1, 1, 1),), [old_call],
        p4b_initial_anchor=initial, p4b_renderer_handle=handle,
    )
    assert result is second
    assert evaluate_calls == 1
    assert adapter._p4b_redraw_native_captures is not None
    assert adapter._p4b_redraw_native_captures[0].data == PNG_BLUE_1X1
    assert adapter._p4b_redraw_native_captures[0].data != PNG_1X1
    assert adapter._p4b_redraw_selected_draw_calls == [new_call]
    assert adapter._p4b_redraw_selected_draw_calls[0]["traceOperationIndex"] == 11
    assert page.same_identity_checks == 1


@pytest.mark.asyncio
async def test_p4b_current_roi_rejects_selected_snapshot_identity_mismatch() -> None:
    adapter = _TestBookWalkerAdapter()
    adapter._initial_content_id = "book-1"
    _old_call, selected_call = _redraw_calls()
    initial = _redraw_anchor(selected_call["traceOperationIndex"])
    selected_call["targetSnapshotId"] = "other-target"
    proof = await adapter._p4b_current_roi_atomic_proof(
        _RedrawPage([selected_call]),
        selected_call,
        initial,
        _RedrawHandle(initial),
        1,
    )
    assert proof["available"] is False
    assert proof["reason"] == "selected native snapshot identity mismatch"


@pytest.mark.asyncio
async def test_production_redraw_driver_aborts_second_race_after_two_total_evaluations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = _TestBookWalkerAdapter()
    adapter._p4b_atomic_proof_active = True
    adapter._initial_content_id = "book-1"
    old_call, new_call = _redraw_calls()
    initial = _redraw_anchor(10)
    handle = _RedrawHandle(_redraw_anchor(11))
    page = _RedrawPage([new_call])
    canvas = _RedrawCanvas(handle)
    first = _evaluation(adapter, None, spread_ready=False)
    first.debug["parts"] = [_redraw_part(
        _redraw_proof(initial, exact=False, reason="initial renderer anchor changed")
    )]
    second = _evaluation(adapter, None, spread_ready=False)
    second.debug["parts"] = [_redraw_part(
        _redraw_proof(_redraw_anchor(11), exact=False, reason="initial renderer anchor changed")
    )]
    evaluate_calls = 0

    async def evaluate(*_args: object, **_kwargs: object) -> adapter_module.LosslessReconstructionEvaluation:
        nonlocal evaluate_calls
        evaluate_calls += 1
        return second

    async def materialize(*_args: object, **_kwargs: object) -> list[dict[str, object]]:
        return [{**new_call, "sourceCropPng": "data:image/png;base64," + base64.b64encode(PNG_1X1).decode()}]

    async def get_canvas(_page: object) -> _RedrawCanvas:
        return canvas

    monkeypatch.setattr(adapter, "get_capture_target", get_canvas)
    monkeypatch.setattr(adapter, "_materialize_native_source_crops", materialize)
    monkeypatch.setattr(adapter, "_evaluate_lossless_reconstruction", evaluate)
    with pytest.raises(UnknownPageStateError, match="changed identity again"):
        await adapter._maybe_reselect_lossless_reconstruction(
            page, first, (CaptureResult(PNG_1X1, 1, 1),), [old_call],
            p4b_initial_anchor=initial, p4b_renderer_handle=handle,
        )
    assert evaluate_calls == 1
    assert adapter._p4b_redraw_attempted is True


@pytest.mark.asyncio
async def test_production_redraw_driver_aborts_missing_initial_proof_without_rpc(
) -> None:
    adapter = _TestBookWalkerAdapter()
    adapter._p4b_atomic_proof_active = True
    adapter._initial_content_id = "book-1"
    old_call, _new_call = _redraw_calls()
    initial = _redraw_anchor(10)
    first = _evaluation(adapter, None, spread_ready=False)
    missing_part = _redraw_part(
        _redraw_proof(initial, exact=False, reason="initial renderer anchor changed")
    )
    missing_part["mapping_proven"] = False
    first.debug["parts"] = [missing_part]
    page = _RedrawPage([])
    with pytest.raises(UnknownPageStateError, match="complete initial immutable proof"):
        await adapter._maybe_reselect_lossless_reconstruction(
            page, first, (CaptureResult(PNG_1X1, 1, 1),), [old_call],
            p4b_initial_anchor=initial, p4b_renderer_handle=_RedrawHandle(initial),
        )
    assert page.same_identity_checks == 0


@pytest.mark.asyncio
async def test_unsupported_host_skips_reconstruction_and_explains_native_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()
    _add_reconstruction_candidate(adapter, "viewer-epubs-trial.bookwalker.jp")
    monkeypatch.setattr(adapter, "_capture_original_jpegs", _no_original_capture)

    async def unexpected_evaluation(*_args: object) -> None:
        pytest.fail("an unverified response host must not start reconstruction")

    monkeypatch.setattr(adapter, "_evaluate_lossless_reconstruction", unexpected_evaluation)
    result = await adapter.capture_page(page)  # type: ignore[arg-type]
    assert result is not None and result[0].mime_type == "image/webp"
    debug = (await adapter.collect_debug_metadata(page))["bookwalker_capture"]  # type: ignore[arg-type]
    assert debug["returned_path"] == "native_lossless_webp"
    assert debug["lossless_shadow"]["attempted"] is False
    assert debug["lossless_shadow"]["reason"] == (
        "no JPEG candidates from supported reconstruction hosts"
    )


@pytest.mark.asyncio
async def test_lossless_output_switch_off_keeps_verified_shadow_native_png(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
) -> None:
    monkeypatch.setenv("BOOKWALKER_LOSSLESS_JPEG_OUTPUT", "0")
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()
    _add_reconstruction_candidate(adapter, reconstruction_host)
    monkeypatch.setattr(adapter, "_capture_original_jpegs", _no_original_capture)
    reconstructed = CaptureResult(
        b"verified-reconstructed-jpeg", 1, 1, "image/jpeg", ".jpg"
    )

    async def evaluate(*_args: object) -> adapter_module.LosslessReconstructionEvaluation:
        return _evaluation(adapter, (reconstructed,), spread_ready=True)

    monkeypatch.setattr(
        adapter,
        "_evaluate_lossless_reconstruction",
        evaluate,
    )

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result is not None
    assert result is not None and result[0].mime_type == "image/webp"
    debug = await adapter.collect_debug_metadata(page)  # type: ignore[arg-type]
    shadow = debug["bookwalker_capture"]["lossless_shadow"]
    assert debug["bookwalker_capture"]["returned_path"] == "native_lossless_webp"
    assert shadow["output_enabled"] is False
    assert shadow["output_used"] is False
    assert result[0].mime_type == "image/webp"


@pytest.mark.asyncio
async def test_lossless_output_switch_returns_verified_bytes_without_reencoding(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
) -> None:
    monkeypatch.delenv("BOOKWALKER_LOSSLESS_JPEG_OUTPUT", raising=False)
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()
    _add_reconstruction_candidate(adapter, reconstruction_host)
    monkeypatch.setattr(adapter, "_capture_original_jpegs", _no_original_capture)
    verified_bytes = b"unique-verified-reconstructed-jpeg"
    reconstructed = CaptureResult(verified_bytes, 1, 1, "image/jpeg", ".jpg")

    async def evaluate(*_args: object) -> adapter_module.LosslessReconstructionEvaluation:
        return _evaluation(adapter, (reconstructed,), spread_ready=True)

    monkeypatch.setattr(
        adapter,
        "_evaluate_lossless_reconstruction",
        evaluate,
    )

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result == (reconstructed,)
    assert result[0].data == verified_bytes
    assert result[0].mime_type == "image/jpeg"
    assert result[0].file_extension == ".jpg"
    assert (result[0].width, result[0].height) == (1, 1)
    debug = await adapter.collect_debug_metadata(page)  # type: ignore[arg-type]
    assert debug["bookwalker_capture"]["returned_path"] == "reconstructed_jpeg"
    shadow = debug["bookwalker_capture"]["lossless_shadow"]
    assert shadow["output_enabled"] is True
    assert shadow["output_used"] is True
    assert {
        "native_materialization_ms",
        "original_jpeg_match_ms",
        "lossless_evaluation_total_ms",
        "capture_total_ms",
        "capture_unaccounted_ms",
    } <= debug["bookwalker_capture"]["timing_ms"].keys()


@pytest.mark.asyncio
async def test_lossless_output_spread_is_all_or_none(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
) -> None:
    monkeypatch.setenv("BOOKWALKER_LOSSLESS_JPEG_OUTPUT", "1")
    first = _native_call_fixture(constructor="HTMLCanvasElement")
    first["snapshotId"] = "snapshot-1"
    second = _native_call_fixture(constructor="HTMLCanvasElement")
    second["snapshotId"] = "snapshot-2"
    second["destination"] = {"x": 100, "y": 0, "width": 100, "height": 100}

    class SpreadAdapter(_TestBookWalkerAdapter):
        async def get_capture_target(self, _page: _FakePage) -> _FakeCanvas:
            class SpreadCanvas(_FakeCanvas):
                async def evaluate(self, _expression: str) -> dict[str, int]:
                    return {"width": 200, "height": 100}

            return SpreadCanvas()

        async def _page_draw_rectangles(
            self, _page: _FakePage, _canvas: _FakeCanvas
        ) -> list[dict[str, int]]:
            return [
                {"x": 0, "y": 0, "width": 100, "height": 100},
                {"x": 100, "y": 0, "width": 100, "height": 100},
            ]

        async def _is_first_page(self, _page: _FakePage) -> bool:
            return False

    page = _FakePage([first, second])
    adapter = SpreadAdapter()
    _add_reconstruction_candidate(adapter, reconstruction_host)
    monkeypatch.setattr(adapter, "_capture_original_jpegs", _no_original_capture)
    jpeg_captures = (
        CaptureResult(b"jpeg-right", 1, 1, "image/jpeg", ".jpg"),
        CaptureResult(b"jpeg-left", 1, 1, "image/jpeg", ".jpg"),
    )

    async def evaluate(*_args: object) -> adapter_module.LosslessReconstructionEvaluation:
        return _evaluation(adapter, jpeg_captures, spread_ready=True)

    monkeypatch.setattr(
        adapter,
        "_evaluate_lossless_reconstruction",
        evaluate,
    )

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result == jpeg_captures
    assert [capture.data for capture in result] == [b"jpeg-right", b"jpeg-left"]

    page = _FakePage([first, second])
    adapter = SpreadAdapter()
    _add_reconstruction_candidate(adapter, reconstruction_host)
    monkeypatch.setattr(adapter, "_capture_original_jpegs", _no_original_capture)
    partial = _evaluation(adapter, (jpeg_captures[0],), spread_ready=False)

    async def evaluate_partial(
        *_args: object,
    ) -> adapter_module.LosslessReconstructionEvaluation:
        return partial

    monkeypatch.setattr(adapter, "_evaluate_lossless_reconstruction", evaluate_partial)

    fallback = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert fallback is not None
    assert len(fallback) == 2
    assert all(capture.mime_type == "image/webp" for capture in fallback)
    debug = await adapter.collect_debug_metadata(page)  # type: ignore[arg-type]
    assert debug["bookwalker_capture"]["returned_path"] == "native_lossless_webp"
    assert debug["bookwalker_capture"]["lossless_shadow"]["output_used"] is False


@pytest.mark.asyncio
async def test_cropped_chain_pixel_gate_failure_returns_native_png(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
) -> None:
    monkeypatch.setenv("BOOKWALKER_LOSSLESS_JPEG_OUTPUT", "1")
    page = _FakePage([_native_call_fixture()])
    adapter = _TestBookWalkerAdapter()
    _add_reconstruction_candidate(adapter, reconstruction_host)
    monkeypatch.setattr(adapter, "_capture_original_jpegs", _no_original_capture)

    evaluation = _evaluation(adapter, None, spread_ready=False)
    evaluation.debug["parts"] = [{
        "mapping_provenance": "scaled_canvas_source_1hop",
        "cropped_chain_pixel_exact": False,
        "reason": "browser chain comparison failed",
    }]

    async def evaluate(*_args: object) -> adapter_module.LosslessReconstructionEvaluation:
        return evaluation

    monkeypatch.setattr(adapter, "_evaluate_lossless_reconstruction", evaluate)

    result = await adapter.capture_page(page)  # type: ignore[arg-type]

    assert result is not None
    assert result[0].mime_type == "image/webp"
    debug = await adapter.collect_debug_metadata(page)  # type: ignore[arg-type]
    assert debug["bookwalker_capture"]["returned_path"] == "native_lossless_webp"
    assert debug["bookwalker_capture"]["lossless_shadow"]["spread_ready"] is False


@pytest.mark.asyncio
async def test_lossless_shadow_spread_readiness_is_all_or_none(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
) -> None:
    monkeypatch.setenv("BOOKWALKER_FINAL_PIXEL_VERIFY", "1")
    class ShadowPage:
        async def evaluate(self, _expression: str, *_args: object) -> dict[str, object]:
            return dict(EMPTY_COMPACT_PAYLOAD)

    async def async_value(value: object) -> object:
        return value

    mapping = PurchasedMapping(
        mapping=(
            {
                "source_x": 0,
                "source_y": 0,
                "destination_x": 0,
                "destination_y": 0,
                "width": 8,
                "height": 8,
            },
        ),
        source_dimensions=(8, 8),
        destination_dimensions=(8, 8),
        tile_dimensions=(8, 8),
        imagebitmap_source_id="bitmap-1",
        mapping_sha256="mapping-1",
    )
    ready = MappingAnalysis(
        MAPPING_PROVEN,
        "ready",
        mapping,
        mapping_source="completed_segment",
    )
    unsupported = MappingAnalysis("MAPPING_UNAVAILABLE", "unsupported")
    analyses = iter((ready, unsupported))

    def fake_analysis(_trace: object, _draw: object) -> MappingAnalysis:
        return next(analyses)

    async def fake_match(*_args: object, **_kwargs: object) -> dict[str, object]:
        return {"available": True, "exact": True}

    async def fake_signature(*_args: object, **_kwargs: object) -> str:
        return "signature"

    async def fake_pixels(*_args: object, **_kwargs: object) -> dict[str, object]:
        return {"available": True, "dimensions_equal": True, "exact": True}

    def fake_reconstruct(*_args: object, **_kwargs: object) -> LosslessJpegResult:
        return LosslessJpegResult(
            data=b"reconstructed",
            width=8,
            height=8,
            tile_dimensions=(8, 8),
            mcu_dimensions=(8, 8),
            mapping_sha256="mapping-1",
            coefficient_validation={
                "mismatched_blocks": 0,
                "mismatched_coefficients": 0,
                "quantization_tables_equal": True,
            },
            available=True,
        )

    monkeypatch.setattr(adapter_module, "analyze_purchased_mapping", fake_analysis)
    monkeypatch.setattr(adapter_module, "image_signature", fake_signature)
    monkeypatch.setattr(adapter_module, "imagebitmap_signature", fake_signature)
    monkeypatch.setattr(adapter_module, "imagebitmap_pixel_exact_match", fake_match)
    monkeypatch.setattr(adapter_module, "reconstruct_lossless_jpeg", fake_reconstruct)
    adapter = BookWalkerAdapter()
    adapter._browser_pixel_exact = fake_pixels  # type: ignore[method-assign]
    candidate = candidate_from_jpeg(
        JPEG_1X1,
        url=f"https://{reconstruction_host}/page.jpeg",
        sequence=1,
    )
    assert candidate is not None
    candidate.width = 8
    candidate.height = 8
    adapter._original_candidates.add(candidate)

    result = await adapter._evaluate_lossless_reconstruction(
        ShadowPage(),
        (CaptureResult(PNG_1X1, 1, 1), CaptureResult(PNG_1X1, 1, 1)),
        [{"part": 1, "mappingId": "mapping-1"}, {"part": 2, "mappingId": "mapping-2"}],
    )

    assert len(result["parts"]) == 2
    assert result["parts"][0]["native_pixel_exact"] is True
    assert result["parts"][0]["final_pixel_verify_enabled"] is True
    assert result["parts"][0]["final_pixel_compare_performed"] is True
    assert result["parts"][1]["mapping_proven"] is False
    assert result["spread_ready"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("env_value", "final_exact", "expected_ready"),
    [
        (None, None, True),
        ("1", True, True),
        ("1", False, False),
    ],
    ids=["final-verify-off", "final-verify-exact", "final-verify-mismatch"],
)
async def test_lossless_shadow_prefilters_candidates_before_full_resolution(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
    env_value: str | None,
    final_exact: bool | None,
    expected_ready: bool,
) -> None:
    if env_value is None:
        monkeypatch.delenv("BOOKWALKER_FINAL_PIXEL_VERIFY", raising=False)
    else:
        monkeypatch.setenv("BOOKWALKER_FINAL_PIXEL_VERIFY", env_value)
    class ShadowPage:
        async def evaluate(self, _expression: str, *_args: object) -> dict[str, object]:
            return dict(EMPTY_COMPACT_PAYLOAD)

    async def async_value(value: object) -> object:
        return value

    mapping = PurchasedMapping(
        mapping=(
            {
                "source_x": 0,
                "source_y": 0,
                "destination_x": 0,
                "destination_y": 0,
                "width": 8,
                "height": 8,
            },
        ),
        source_dimensions=(8, 8),
        destination_dimensions=(8, 8),
        tile_dimensions=(8, 8),
        imagebitmap_source_id="bitmap-1",
        mapping_sha256="mapping-1",
    )
    ready = MappingAnalysis(
        MAPPING_PROVEN,
        "ready",
        mapping,
        mapping_source="completed_segment",
    )
    full_resolution_calls: list[bytes] = []

    def fake_analysis(_trace: object, _draw: object) -> MappingAnalysis:
        return ready

    async def fake_signature(_page: object, data: bytes, _mime_type: str) -> str:
        return "match" if data.endswith(b"candidate-31") else "other"

    async def fake_imagebitmap_signature(_page: object, _source_id: str) -> str:
        return "match"

    async def fake_full_match(_page: object, data: bytes, _source_id: str) -> dict[str, object]:
        full_resolution_calls.append(data)
        return {"available": True, "exact": data.endswith(b"candidate-31")}

    final_pixel_calls = 0

    async def fake_native_pixels(*_args: object, **_kwargs: object) -> dict[str, object]:
        nonlocal final_pixel_calls
        final_pixel_calls += 1
        if final_exact is None:
            pytest.fail("final browser pixel comparison must be skipped")
        return {
            "available": True,
            "dimensions_equal": True,
            "exact": final_exact,
        }

    def fake_reconstruct(*_args: object, **_kwargs: object) -> LosslessJpegResult:
        return LosslessJpegResult(
            data=b"reconstructed",
            width=8,
            height=8,
            tile_dimensions=(8, 8),
            mcu_dimensions=(8, 8),
            mapping_sha256="mapping-1",
            coefficient_validation={
                "mismatched_blocks": 0,
                "mismatched_coefficients": 0,
                "quantization_tables_equal": True,
            },
            available=True,
        )

    monkeypatch.setattr(adapter_module, "analyze_purchased_mapping", fake_analysis)
    monkeypatch.setattr(adapter_module, "image_signature", fake_signature)
    monkeypatch.setattr(
        adapter_module,
        "imagebitmap_signature",
        fake_imagebitmap_signature,
    )
    monkeypatch.setattr(
        adapter_module,
        "imagebitmap_pixel_exact_match",
        fake_full_match,
    )
    monkeypatch.setattr(adapter_module, "reconstruct_lossless_jpeg", fake_reconstruct)
    adapter = BookWalkerAdapter()
    adapter._browser_pixel_exact = fake_native_pixels  # type: ignore[method-assign]

    for index in range(32):
        candidate = candidate_from_jpeg(
            JPEG_1X1 + f"candidate-{index:02d}".encode(),
            url=f"https://{reconstruction_host}/page.jpeg",
            sequence=index + 1,
        )
        assert candidate is not None
        if index >= 30:
            candidate.width = 8
            candidate.height = 8
        else:
            candidate.width = 2
            candidate.height = 2
        adapter._original_candidates.add(candidate)

    result = await adapter._evaluate_lossless_reconstruction(
        ShadowPage(),
        (CaptureResult(PNG_1X1, 8, 8),),
        [{"part": 1, "mappingId": "mapping-1"}],
    )

    part = result["parts"][0]
    assert part["candidate_count_total"] == 32
    assert part["candidate_count_dimension_match"] == 2
    assert part["candidate_count_signature_match"] == 1
    assert part["full_resolution_comparison_count"] == 1
    assert part["candidate_count_full_exact"] == 1
    assert len(full_resolution_calls) == 1
    assert result["spread_ready"] is expected_ready
    assert result.captures is not None if expected_ready else result.captures is None
    assert result["final_pixel_verify_enabled"] is (env_value is not None)
    assert result["final_pixel_compare_performed"] is (env_value is not None)
    assert final_pixel_calls == (1 if env_value is not None else 0)
    if env_value is None:
        assert part["final_pixel_verify_enabled"] is False
        assert part["final_pixel_compare_performed"] is False
        assert part["native_pixel_exact"] is None
        assert "native_pixel_comparison" not in part
        assert part["timing_ms"]["final_browser_pixel_compare_ms"] == 0.0
    else:
        assert part["final_pixel_verify_enabled"] is True
        assert part["final_pixel_compare_performed"] is True
        assert part["native_pixel_exact"] is final_exact
        assert "native_pixel_comparison" in part
    assert {
        "evaluation_total",
        "trace_fetch_ms",
        "trace_decode_ms",
        "trace_python_analysis_ms",
        "mapping_analysis",
        "imagebitmap_signature",
        "candidate_signature_total",
        "raw_full_resolution_compare",
        "lossless_reconstruction",
        "final_browser_pixel_compare",
        "measured_component_total_ms",
        "unaccounted_ms",
    } <= result["timing_ms"].keys()
    assert {
        "mapping_analysis_ms",
        "imagebitmap_signature_ms",
        "candidate_signature_ms_total",
        "raw_full_resolution_compare_ms",
        "lossless_reconstruction_ms",
        "final_browser_pixel_compare_ms",
    } <= part["timing_ms"].keys()
    assert all(
        isinstance(value, (int, float))
        for value in result["timing_ms"].values()
    )
    assert all(
        isinstance(result["timing_ms"][key], (int, float))
        and result["timing_ms"][key] >= 0
        for key in result["timing_ms"]
        if key != "unaccounted_ms"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("selectors_equal", "pixel_result", "final_verify", "mixed_spread", "expected_ready"),
    [
        (True, {"available": True, "dimensions_equal": True, "exact": True}, None, False, True),
        (False, {"available": True, "dimensions_equal": True, "exact": True}, None, False, False),
        (True, {"available": False, "dimensions_equal": False, "exact": False}, None, False, False),
        (True, {"available": True, "dimensions_equal": True, "exact": False}, None, False, False),
        (True, {"available": True, "dimensions_equal": True, "exact": True}, None, True, False),
    ],
    ids=["pixel-required-when-final-flag-off", "selectors-required", "pixel-unavailable", "pixel-mismatch", "mixed-spread"],
)
async def test_nonuniform_direct_refinement_requires_codec_and_native_proof(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
    selectors_equal: bool,
    pixel_result: dict[str, object],
    final_verify: str | None,
    mixed_spread: bool,
    expected_ready: bool,
) -> None:
    if final_verify is None:
        monkeypatch.delenv("BOOKWALKER_FINAL_PIXEL_VERIFY", raising=False)
    else:
        monkeypatch.setenv("BOOKWALKER_FINAL_PIXEL_VERIFY", final_verify)

    class ShadowPage:
        async def evaluate(self, _expression: str, *_args: object) -> dict[str, object]:
            return dict(EMPTY_COMPACT_PAYLOAD)

    async def async_value(value: object) -> object:
        return value

    mapping = PurchasedMapping(
        mapping=(
            {"source_x": 0, "source_y": 0, "destination_x": 0, "destination_y": 0, "width": 16, "height": 16},
            {"source_x": 0, "source_y": 16, "destination_x": 0, "destination_y": 16, "width": 16, "height": 8},
        ),
        source_dimensions=(16, 24),
        destination_dimensions=(16, 24),
        tile_dimensions=(16, 16),
        imagebitmap_source_id="bitmap-1",
        mapping_sha256="parent-mapping",
        mapping_provenance="direct",
        coded_dimensions=(16, 24),
        visible_dimensions=(16, 24),
        tile_dimensions_uniform=False,
        tile_dimension_variants=((16, 8), (16, 16)),
    )
    ready = MappingAnalysis(
        MAPPING_PROVEN, "ready", mapping, mapping_source="completed_segment"
    )
    unavailable = MappingAnalysis(
        "MAPPING_UNAVAILABLE", "synthetic second spread part failed",
        mapping_source="completed_segment",
    )
    analyses = iter((ready, unavailable)) if mixed_spread else None
    monkeypatch.setattr(
        adapter_module,
        "analyze_purchased_mapping",
        lambda *_args: next(analyses) if analyses is not None else ready,
    )
    monkeypatch.setattr(adapter_module, "image_signature", lambda *_args: async_value("sig"))
    monkeypatch.setattr(adapter_module, "imagebitmap_signature", lambda *_args: async_value("sig"))
    monkeypatch.setattr(
        adapter_module,
        "imagebitmap_pixel_exact_match",
        lambda *_args: async_value({"available": True, "exact": True}),
    )

    reconstruct_mappings: list[PurchasedMapping] = []

    def fake_reconstruct(*args: object, **_kwargs: object) -> LosslessJpegResult:
        assert isinstance(args[1], PurchasedMapping)
        reconstruct_mappings.append(args[1])
        return LosslessJpegResult(
            data=b"refined-jpeg",
            width=16,
            height=24,
            tile_dimensions=(16, 8),
            mcu_dimensions=(8, 8),
            mapping_sha256="child-mapping",
            coefficient_validation={
                "mismatched_blocks": 0,
                "mismatched_coefficients": 0,
                "quantization_tables_equal": True,
                "component_quantization_selectors_equal": selectors_equal,
            },
            available=True,
        )

    monkeypatch.setattr(adapter_module, "reconstruct_lossless_jpeg", fake_reconstruct)
    adapter = BookWalkerAdapter()
    adapter._browser_pixel_exact = lambda *_args, **_kwargs: async_value(pixel_result)  # type: ignore[method-assign]
    candidate = candidate_from_jpeg(
        JPEG_1X1,
        url=f"https://{reconstruction_host}/page.jpeg",
        sequence=1,
    )
    assert candidate is not None
    candidate.width = 16
    candidate.height = 24
    adapter._original_candidates.add(candidate)

    native = (CaptureResult(PNG_1X1, 16, 24),) * (2 if mixed_spread else 1)
    draw_calls = [{"part": 1, "mappingId": "mapping-1"}]
    if mixed_spread:
        draw_calls.append({"part": 2, "mappingId": "mapping-2"})
    result = await adapter._evaluate_lossless_reconstruction(
        ShadowPage(),
        native,
        draw_calls,
    )

    part = result["parts"][0]
    assert part["uniform_refinement_used"] is True
    assert part["uniform_refinement_parent_mapping_sha256"] == "parent-mapping"
    assert part["uniform_refinement_mapping_sha256"]
    assert part["uniform_refinement_mapping_sha256"] != "parent-mapping"
    assert len(reconstruct_mappings) == 1
    assert reconstruct_mappings[0].tile_dimensions == (16, 8)
    assert reconstruct_mappings[0].mapping_sha256 == part["uniform_refinement_mapping_sha256"]
    assert reconstruct_mappings[0].mapping_sha256 != mapping.mapping_sha256
    assert part["final_pixel_compare_performed"] is True
    if mixed_spread:
        assert len(result["parts"]) == 2
        assert result["parts"][1]["mapping_proven"] is False
    assert result["spread_ready"] is expected_ready


@pytest.mark.asyncio
async def test_nonuniform_cropped_mapping_keeps_legacy_codec_input(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
) -> None:
    monkeypatch.delenv("BOOKWALKER_FINAL_PIXEL_VERIFY", raising=False)

    class ShadowPage:
        async def evaluate(self, _expression: str, *_args: object) -> dict[str, object]:
            return dict(EMPTY_COMPACT_PAYLOAD)

    async def async_value(value: object) -> object:
        return value

    mapping = PurchasedMapping(
        mapping=(
            {"source_x": 0, "source_y": 0, "destination_x": 0, "destination_y": 0, "width": 16, "height": 16},
            {"source_x": 0, "source_y": 16, "destination_x": 0, "destination_y": 0, "width": 16, "height": 8},
        ),
        source_dimensions=(16, 24),
        destination_dimensions=(16, 16),
        tile_dimensions=(16, 16),
        imagebitmap_source_id="bitmap-cropped",
        mapping_sha256="cropped-parent",
        mapping_provenance="direct",
        coded_dimensions=(16, 24),
        visible_dimensions=(16, 16),
        tile_dimensions_uniform=False,
        tile_dimension_variants=((16, 8), (16, 16)),
    )
    analysis = MappingAnalysis(
        MAPPING_PROVEN, "ready", mapping, mapping_source="completed_segment"
    )
    monkeypatch.setattr(adapter_module, "analyze_purchased_mapping", lambda *_args: analysis)
    monkeypatch.setattr(adapter_module, "image_signature", lambda *_args: async_value("sig"))
    monkeypatch.setattr(adapter_module, "imagebitmap_signature", lambda *_args: async_value("sig"))
    monkeypatch.setattr(
        adapter_module,
        "imagebitmap_pixel_exact_match",
        lambda *_args: async_value({"available": True, "exact": True}),
    )
    reconstructed_mappings: list[PurchasedMapping] = []

    def fake_reconstruct(*args: object, **_kwargs: object) -> LosslessJpegResult:
        assert isinstance(args[1], PurchasedMapping)
        reconstructed_mappings.append(args[1])
        return LosslessJpegResult(
            data=b"cropped-jpeg",
            width=16,
            height=16,
            tile_dimensions=(16, 16),
            mcu_dimensions=(8, 8),
            mapping_sha256="cropped-parent",
            coefficient_validation={
                "mismatched_blocks": 0,
                "mismatched_coefficients": 0,
                "quantization_tables_equal": True,
                "component_quantization_selectors_equal": True,
            },
            available=True,
        )

    monkeypatch.setattr(adapter_module, "reconstruct_lossless_jpeg", fake_reconstruct)
    adapter = BookWalkerAdapter()
    adapter._browser_pixel_exact = lambda *_args, **_kwargs: async_value(  # type: ignore[method-assign]
        {"available": True, "dimensions_equal": True, "exact": True}
    )
    candidate = candidate_from_jpeg(
        JPEG_1X1,
        url=f"https://{reconstruction_host}/page.jpeg",
        sequence=1,
    )
    assert candidate is not None
    candidate.width = 16
    candidate.height = 24
    adapter._original_candidates.add(candidate)

    result = await adapter._evaluate_lossless_reconstruction(
        ShadowPage(),
        (CaptureResult(PNG_1X1, 16, 16),),
        [{"part": 1, "mappingId": "cropped-mapping"}],
    )

    assert result["spread_ready"] is True
    assert len(reconstructed_mappings) == 1
    assert reconstructed_mappings[0].mapping == mapping.mapping
    assert reconstructed_mappings[0].mapping_sha256 == mapping.mapping_sha256
    assert reconstructed_mappings[0].tile_dimensions_uniform is False
    assert result["parts"][0]["uniform_refinement_used"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("final_verify", "final_exact", "expected_ready"),
    [
        (None, None, True),
        ("1", True, True),
        ("1", False, False),
    ],
    ids=["default-off", "scaled-diagnostic-exact", "scaled-diagnostic-mismatch"],
)
async def test_scaled_source_uses_one_batched_upstream_fetch_and_source_dimensions(
    monkeypatch: pytest.MonkeyPatch,
    final_verify: str | None,
    final_exact: bool | None,
    expected_ready: bool,
) -> None:
    if final_verify is None:
        monkeypatch.delenv("BOOKWALKER_FINAL_PIXEL_VERIFY", raising=False)
    else:
        monkeypatch.setenv("BOOKWALKER_FINAL_PIXEL_VERIFY", final_verify)

    class ShadowPage:
        def __init__(self) -> None:
            self.evaluate_calls = 0

        async def evaluate(self, _expression: str, *_args: object) -> dict[str, object]:
            self.evaluate_calls += 1
            return dict(EMPTY_COMPACT_PAYLOAD)

    mapping = PurchasedMapping(
        mapping=({
            "source_x": 0, "source_y": 0,
            "destination_x": 0, "destination_y": 0,
            "width": 8, "height": 8,
        },),
        source_dimensions=(8, 8),
        destination_dimensions=(8, 8),
        tile_dimensions=(8, 8),
        imagebitmap_source_id="bitmap-1",
        renderer_canvas_id="canvas-b",
        source_canvas_id="canvas-a",
        renderer_draw_operation_index=10,
        renderer_geometry_classification="PURE_RENDERER_SCALE",
        renderer_source_rect={"x": 0, "y": 0, "width": 8, "height": 8},
        renderer_destination={"x": 0, "y": 0, "width": 4, "height": 4},
        renderer_target_dimensions=(4, 4),
        mapping_id="mapping-upstream",
        mapping_sha256="mapping-1",
    )
    downstream = MappingAnalysis(
        "MAPPING_UNAVAILABLE", "completed segment has no tile draws",
        mapping_source="completed_segment", mapping_id="mapping-downstream",
        renderer_operation_index=12, segment_tile_count=0,
        segment_overflow=False, completed_mapping_evicted=False,
        unsafe_operation_count=1,
        unsafe_operation_types=("non_image_bitmap_draw",),
        source_canvas_id="canvas-b", renderer_canvas_id="canvas-renderer",
    )
    upstream = MappingAnalysis(
        MAPPING_PROVEN, "complete source/destination bijection", mapping=mapping,
        mapping_source="completed_segment", mapping_id="mapping-upstream",
        renderer_operation_index=10, mapping_provenance="direct",
    )
    candidate = ScaledCanvasSourceCandidate(
        upstream_mapping_id="mapping-upstream", copy_operation_index=10,
        source_canvas_id="canvas-a", target_canvas_id="canvas-b",
        source_dimensions=(8, 8), target_dimensions=(4, 4),
        source_rect={"x": 0, "y": 0, "width": 8, "height": 8},
        destination={"x": 0, "y": 0, "width": 4, "height": 4},
        transform={"a": 1, "b": 0, "c": 0, "d": 1, "e": 0, "f": 0},
        global_alpha=1, global_composite_operation="source-over", filter="none",
        image_smoothing_enabled=True, image_smoothing_quality="high",
    )
    analyses = iter((downstream, upstream))
    monkeypatch.setattr(
        adapter_module, "analyze_purchased_mapping",
        lambda *_args, **_kwargs: next(analyses),
    )
    monkeypatch.setattr(
        adapter_module, "resolve_scaled_canvas_source_candidate",
        lambda *_args, **_kwargs: candidate,
    )
    monkeypatch.setattr(
        adapter_module, "validate_scaled_canvas_source_analysis",
        lambda *_args, **_kwargs: True,
    )

    async def async_value(value: object) -> object:
        return value

    monkeypatch.setattr(
        adapter_module, "image_signature",
        lambda *_args: async_value("same"),
    )
    monkeypatch.setattr(
        adapter_module, "imagebitmap_signature",
        lambda *_args: async_value("same"),
    )
    monkeypatch.setattr(
        adapter_module, "imagebitmap_pixel_exact_match",
        lambda *_args: async_value({"available": True, "exact": True}),
    )
    monkeypatch.setattr(
        adapter_module, "reconstruct_lossless_jpeg",
        lambda *_args: LosslessJpegResult(
            data=b"scaled-jpeg", width=8, height=8,
            tile_dimensions=(8, 8), mcu_dimensions=(8, 8),
            mapping_sha256="mapping-1",
            coefficient_validation={
                "mismatched_blocks": 0,
                "mismatched_coefficients": 0,
                "quantization_tables_equal": True,
            }, available=True,
        ),
    )
    adapter = BookWalkerAdapter()
    scaled_pixel_calls = 0

    async def fake_scaled_pixel_compare(*_args: object, **_kwargs: object) -> dict[str, object]:
        nonlocal scaled_pixel_calls
        scaled_pixel_calls += 1
        if final_exact is None:
            pytest.fail("scaled diagnostic must remain disabled by default")
        return {
            "available": True,
            "dimensions_equal": True,
            "exact": final_exact,
            "differing_pixel_count": 0 if final_exact else 1,
            "max_channel_difference": 0 if final_exact else 1,
        }

    adapter._browser_scaled_source_pixel_exact = fake_scaled_pixel_compare  # type: ignore[method-assign]
    candidate_jpeg = candidate_from_jpeg(
        JPEG_1X1,
        url="https://bw-bv-epubs.bookwalker.jp/page.jpeg",
        sequence=1,
    )
    assert candidate_jpeg is not None
    candidate_jpeg.width = 8
    candidate_jpeg.height = 8
    adapter._original_candidates.add(candidate_jpeg)
    page = ShadowPage()
    result = await adapter._evaluate_lossless_reconstruction(
        page, (CaptureResult(PNG_1X1, 4, 4),), [{"mappingId": "mapping-downstream"}]
    )

    assert page.evaluate_calls == 2
    assert (result.captures is not None) is expected_ready
    if expected_ready:
        assert result.captures is not None
        assert (result.captures[0].width, result.captures[0].height) == (8, 8)
    part = result["parts"][0]
    assert part["mapping_provenance"] == "scaled_canvas_source_1hop"
    assert part["upstream_mapping_id"] == "mapping-upstream"
    assert part["reconstructed_source_dimensions_match"] is True
    assert part["reconstructed_dimensions_match"] is False
    assert part["final_pixel_compare_performed"] is (final_verify is not None)
    assert part["native_pixel_exact"] is final_exact
    assert scaled_pixel_calls == (1 if final_verify is not None else 0)
    assert result["timing_ms"]["trace_fetch_ms"] == (
        result["timing_ms"]["selected_trace_fetch_ms"]
        + result["timing_ms"]["upstream_trace_fetch_ms"]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure_stage", "expected_ready"),
    [
        (None, True),
        ("source", False),
        ("intermediate", False),
        ("final", False),
        ("unavailable", False),
        ("dimensions", False),
    ],
    ids=["all-three-exact", "source-mismatch", "intermediate-mismatch",
         "final-mismatch", "comparison-unavailable", "dimensions-mismatch"],
)
async def test_cropped_one_hop_evaluation_requires_all_three_intrinsic_gates(
    monkeypatch: pytest.MonkeyPatch,
    failure_stage: str | None,
    expected_ready: bool,
) -> None:
    monkeypatch.setenv("BOOKWALKER_LOSSLESS_JPEG_OUTPUT", "1")
    monkeypatch.setenv("BOOKWALKER_FINAL_PIXEL_VERIFY", "0")

    class ShadowPage:
        async def evaluate(self, expression: str, *_args: object) -> object:
            if "__bookwalkerMaterializeNativeSourceCrop" in expression:
                return {"dataUrl": "data:image/png;base64,source-a", "error": None}
            return dict(EMPTY_COMPACT_PAYLOAD)

        async def evaluate_handle(self, _expression: str, _snapshot_id: object) -> object:
            class Handle:
                async def evaluate(self, _expression: str) -> bool:
                    return True

                async def dispose(self) -> None:
                    return None

            return Handle()

    mapping = PurchasedMapping(
        mapping=({
            "source_x": 0, "source_y": 0,
            "destination_x": 0, "destination_y": 0,
            "width": 8, "height": 8,
        },),
        source_dimensions=(8, 8),
        destination_dimensions=(8, 7),
        coded_dimensions=(8, 8),
        visible_dimensions=(8, 7),
        tile_dimensions=(8, 8),
        imagebitmap_source_id="bitmap-1",
        source_canvas_id="canvas-a",
        renderer_canvas_id="canvas-b",
        renderer_draw_operation_index=10,
        renderer_geometry_classification="PURE_RENDERER_SCALE",
        renderer_source_rect={"x": 0, "y": 0, "width": 8, "height": 8},
        renderer_destination={"x": 0, "y": 0, "width": 4, "height": 4},
        renderer_target_dimensions=(4, 4),
        source_snapshot_id="snapshot-a",
        mapping_id="mapping-upstream",
        mapping_sha256="mapping-1",
    )
    downstream = MappingAnalysis(
        "MAPPING_UNAVAILABLE", "completed segment has no tile draws",
        mapping_source="completed_segment", mapping_id="mapping-downstream",
        renderer_operation_index=12, segment_tile_count=0,
        segment_overflow=False, completed_mapping_evicted=False,
        unsafe_operation_count=1,
        unsafe_operation_types=("non_image_bitmap_draw",),
        source_canvas_id="canvas-b", renderer_canvas_id="canvas-renderer",
    )
    upstream = MappingAnalysis(
        MAPPING_PROVEN, "complete source/destination bijection", mapping=mapping,
        mapping_source="completed_segment", mapping_id="mapping-upstream",
        mapping_provenance="direct",
    )
    candidate = ScaledCanvasSourceCandidate(
        upstream_mapping_id="mapping-upstream", copy_operation_index=10,
        source_canvas_id="canvas-a", target_canvas_id="canvas-b",
        source_dimensions=(8, 8), target_dimensions=(4, 4),
        source_rect={"x": 0, "y": 0, "width": 8, "height": 8},
        destination={"x": 0, "y": 0, "width": 4, "height": 4},
        transform={"a": 1, "b": 0, "c": 0, "d": 1, "e": 0, "f": 0},
        global_alpha=1, global_composite_operation="source-over", filter="none",
        image_smoothing_enabled=True, image_smoothing_quality="high",
    )
    analyses = iter((downstream, upstream))
    monkeypatch.setattr(
        adapter_module, "analyze_purchased_mapping",
        lambda *_args, **_kwargs: next(analyses),
    )
    monkeypatch.setattr(
        adapter_module, "resolve_scaled_canvas_source_candidate",
        lambda *_args, **_kwargs: candidate,
    )
    monkeypatch.setattr(
        adapter_module, "validate_scaled_canvas_source_analysis",
        lambda *_args, **_kwargs: True,
    )

    async def same_signature(*_args: object, **_kwargs: object) -> str:
        return "same"

    async def exact_match(*_args: object, **_kwargs: object) -> dict[str, object]:
        return {"available": True, "exact": True}

    monkeypatch.setattr(adapter_module, "image_signature", same_signature)
    monkeypatch.setattr(adapter_module, "imagebitmap_signature", same_signature)
    monkeypatch.setattr(adapter_module, "imagebitmap_pixel_exact_match", exact_match)
    monkeypatch.setattr(
        adapter_module,
        "reconstruct_lossless_jpeg",
        lambda *_args: LosslessJpegResult(
            data=b"scaled-jpeg", width=8, height=7,
            tile_dimensions=(8, 8), mcu_dimensions=(8, 8),
            mapping_sha256="mapping-1",
            coefficient_validation={
                "mismatched_blocks": 0,
                "mismatched_coefficients": 0,
                "quantization_tables_equal": True,
                "component_quantization_selectors_equal": True,
            }, available=True,
        ),
    )
    adapter = BookWalkerAdapter()

    def stage_result(name: str) -> dict[str, object]:
        stage = {
            "available": True,
            "dimensions_equal": True,
            "exact": True,
            "differing_pixel_count": 0,
            "max_channel_difference": 0,
        }
        if failure_stage == name:
            stage["exact"] = False
            stage["differing_pixel_count"] = 1
        if failure_stage == "unavailable" and name == "intermediate":
            stage["available"] = False
        if failure_stage == "dimensions" and name == "final":
            stage["dimensions_equal"] = False
        return stage

    async def cropped_compare(*_args: object, **_kwargs: object) -> dict[str, object]:
        source = stage_result("source")
        intermediate = stage_result("intermediate")
        final = stage_result("final")
        return {
            "available": all(item["available"] is True for item in (source, intermediate, final)),
            "dimensions_equal": all(item["dimensions_equal"] is True for item in (source, intermediate, final)),
            "exact": all(item["exact"] is True for item in (source, intermediate, final)),
            "source": source, "intermediate": intermediate, "final": final,
        }

    adapter._browser_cropped_one_hop_pixel_exact = cropped_compare  # type: ignore[method-assign]
    candidate_jpeg = candidate_from_jpeg(
        JPEG_1X1,
        url="https://bw-bv-epubs.bookwalker.jp/page.jpeg",
        sequence=1,
    )
    assert candidate_jpeg is not None
    candidate_jpeg.width = 8
    candidate_jpeg.height = 8
    adapter._original_candidates.add(candidate_jpeg)
    result = await adapter._evaluate_lossless_reconstruction(
        ShadowPage(), (CaptureResult(PNG_1X1, 4, 4),), [{"mappingId": "mapping-downstream"}],
    )
    assert result["spread_ready"] is expected_ready
    assert result["parts"][0]["final_pixel_compare_performed"] is True
    assert result["parts"][0]["cropped_chain_pixel_exact"] is expected_ready


def test_cropped_mapping_cannot_be_used_as_one_hop_upstream() -> None:
    mapping = PurchasedMapping(
        mapping=(
            {
                "source_x": 0,
                "source_y": 0,
                "destination_x": 0,
                "destination_y": 0,
                "width": 8,
                "height": 16,
            },
        ),
        source_dimensions=(8, 16),
        destination_dimensions=(8, 15),
        coded_dimensions=(8, 16),
        visible_dimensions=(8, 15),
        tile_dimensions=(8, 8),
        mapping_id="cropped-upstream",
        source_canvas_id="canvas-a",
        renderer_canvas_id="canvas-b",
        renderer_draw_operation_index=10,
        renderer_target_dimensions=(8, 15),
        renderer_geometry_classification="PURE_RENDERER_SCALE",
        renderer_source_rect={"x": 0, "y": 0, "width": 8, "height": 16},
        renderer_destination={"x": 0, "y": 0, "width": 8, "height": 15},
    )
    analysis = MappingAnalysis(
        MAPPING_PROVEN,
        "complete source/destination bijection",
        mapping=mapping,
        mapping_source="completed_segment",
        mapping_id="cropped-upstream",
    )
    candidate = ScaledCanvasSourceCandidate(
        upstream_mapping_id="cropped-upstream",
        copy_operation_index=10,
        source_canvas_id="canvas-a",
        target_canvas_id="canvas-b",
        source_dimensions=(8, 16),
        target_dimensions=(8, 15),
        source_rect={"x": 0, "y": 0, "width": 8, "height": 16},
        destination={"x": 0, "y": 0, "width": 8, "height": 15},
        transform={"a": 1, "b": 0, "c": 0, "d": 1, "e": 0, "f": 0},
        global_alpha=1,
        global_composite_operation="source-over",
        filter="none",
        image_smoothing_enabled=True,
        image_smoothing_quality="high",
    )

    assert not validate_scaled_canvas_source_analysis(analysis, candidate)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pixel_result", "expected_ready"),
    [
        (
            {"available": True, "dimensions_equal": True, "exact": True},
            True,
        ),
        (
            {"available": True, "dimensions_equal": True, "exact": False},
            False,
        ),
        (
            {"available": False, "dimensions_equal": False, "exact": True},
            False,
        ),
        (
            {"available": True, "dimensions_equal": False, "exact": True},
            False,
        ),
    ],
    ids=["exact", "mismatch", "unavailable", "dimensions-mismatch"],
)
async def test_cropped_mapping_requires_intrinsic_pixel_gate_even_when_flag_off(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
    pixel_result: dict[str, object],
    expected_ready: bool,
) -> None:
    monkeypatch.delenv("BOOKWALKER_FINAL_PIXEL_VERIFY", raising=False)

    class ShadowPage:
        async def evaluate(self, _expression: str, *_args: object) -> dict[str, object]:
            return dict(EMPTY_COMPACT_PAYLOAD)

    mapping = PurchasedMapping(
        mapping=(
            {
                "source_x": 0,
                "source_y": 0,
                "destination_x": 0,
                "destination_y": 0,
                "width": 8,
                "height": 16,
            },
        ),
        source_dimensions=(8, 16),
        destination_dimensions=(8, 15),
        coded_dimensions=(8, 16),
        visible_dimensions=(8, 15),
        tile_dimensions=(8, 8),
        tile_dimensions_uniform=True,
        tile_dimension_variants=((8, 8),),
        imagebitmap_source_id="bitmap-cropped",
        mapping_sha256="mapping-cropped",
    )
    ready = MappingAnalysis(
        MAPPING_PROVEN,
        "ready",
        mapping,
        mapping_source="completed_segment",
    )

    async def async_value(value: object) -> object:
        return value

    monkeypatch.setattr(adapter_module, "analyze_purchased_mapping", lambda *_args: ready)
    monkeypatch.setattr(
        adapter_module,
        "image_signature",
        lambda *_args: async_value("signature"),
    )
    monkeypatch.setattr(
        adapter_module,
        "imagebitmap_signature",
        lambda *_args: async_value("signature"),
    )
    monkeypatch.setattr(
        adapter_module,
        "imagebitmap_pixel_exact_match",
        lambda *_args: async_value({"available": True, "exact": True}),
    )
    monkeypatch.setattr(
        adapter_module,
        "reconstruct_lossless_jpeg",
        lambda *_args: LosslessJpegResult(
            data=b"cropped-reconstructed",
            width=8,
            height=15,
            tile_dimensions=(8, 8),
            mcu_dimensions=(8, 8),
            mapping_sha256="mapping-cropped",
            coefficient_validation={
                "mismatched_blocks": 0,
                "mismatched_coefficients": 0,
                "quantization_tables_equal": True,
                "component_quantization_selectors_equal": True,
            },
            available=True,
        ),
    )
    adapter = BookWalkerAdapter()

    async def fake_pixels(*_args: object, **_kwargs: object) -> dict[str, object]:
        return dict(pixel_result)

    adapter._browser_pixel_exact = fake_pixels  # type: ignore[method-assign]
    candidate = candidate_from_jpeg(
        JPEG_1X1,
        url=f"https://{reconstruction_host}/page.jpeg",
        sequence=1,
    )
    assert candidate is not None
    candidate.width = 8
    candidate.height = 16
    adapter._original_candidates.add(candidate)

    result = await adapter._evaluate_lossless_reconstruction(
        ShadowPage(),
        (CaptureResult(PNG_1X1, 8, 15),),
        [{"part": 1, "mappingId": "mapping-cropped"}],
    )

    part = result["parts"][0]
    assert part["final_pixel_verify_enabled"] is False
    assert part["final_pixel_compare_performed"] is True
    assert part["native_pixel_dimensions_equal"] is pixel_result["dimensions_equal"]
    assert part["native_pixel_exact"] is expected_ready
    assert result["spread_ready"] is expected_ready


@pytest.mark.asyncio
async def test_intrinsic_pixel_compare_exception_fails_closed() -> None:
    class FailingPage:
        async def evaluate(self, _expression: str, *_args: object) -> object:
            raise RuntimeError("synthetic browser comparison failure")

    result = await BookWalkerAdapter()._browser_pixel_exact(
        FailingPage(), b"reconstructed", PNG_1X1
    )

    assert result == {
        "available": False,
        "exact": False,
        "reason": "browser comparison failed",
    }


@pytest.mark.asyncio
async def test_cropped_chain_pixel_compare_exception_fails_closed() -> None:
    class FailingPage:
        async def evaluate(self, _expression: str, *_args: object) -> object:
            raise RuntimeError("synthetic browser chain comparison failure")

    candidate = ScaledCanvasSourceCandidate(
        upstream_mapping_id="upstream",
        copy_operation_index=1,
        source_canvas_id="canvas-a",
        target_canvas_id="canvas-b",
        source_dimensions=(8, 8),
        target_dimensions=(4, 4),
        source_rect={"x": 0, "y": 0, "width": 8, "height": 8},
        destination={"x": 0, "y": 0, "width": 4, "height": 4},
        transform={"a": 1, "b": 0, "c": 0, "d": 1, "e": 0, "f": 0},
        global_alpha=1,
        global_composite_operation="source-over",
        filter="none",
        image_smoothing_enabled=True,
        image_smoothing_quality="high",
    )
    result = await BookWalkerAdapter()._browser_cropped_one_hop_pixel_exact(
        FailingPage(),
        b"reconstructed",
        {
            "fullSourcePng": "data:image/png;base64,source",
            "targetCropPng": "data:image/png;base64,target",
            "canvasWidth": 4,
            "canvasHeight": 4,
            "sourceRect": {"x": 0, "y": 0, "width": 1, "height": 1},
            "destination": {"x": 0, "y": 0, "width": 1, "height": 1},
            "imageSmoothingEnabled": True,
            "imageSmoothingQuality": "high",
        },
        candidate,
        None,
        "data:image/png;base64,source-a",
    )

    assert result == {
        "available": False,
        "exact": False,
        "reason": "browser chain comparison failed",
    }


def test_trace_payload_stats_count_bounded_records() -> None:
    stats = _trace_payload_stats(
        {
            "completedMappings": [
                {"tileDraws": [{}, {}]},
                {"tileDraws": [{}]},
            ],
            "activeSegments": {
                "canvas-1": {"tileDraws": [{}, {}, {}]},
                "canvas-2": {"tileDraws": []},
            },
            "droppedCompletedMappingCount": 4,
            "droppedActiveSegmentCount": 2,
        }
    )

    assert stats == {
        "trace_completed_mapping_count": 2,
        "trace_completed_tile_record_count": 3,
        "trace_active_segment_count": 2,
        "trace_active_tile_record_count": 3,
        "trace_dropped_completed_mapping_count": 4,
        "trace_dropped_active_segment_count": 2,
        "trace_requested_mapping_count": 0,
        "trace_returned_mapping_count": 0,
        "trace_returned_tile_record_count": 0,
        "trace_missing_mapping_count": 0,
        "trace_compact_source_table_count": 0,
        "trace_compact_target_table_count": 0,
        "trace_compact_transform_table_count": 0,
        "trace_compact_composite_table_count": 0,
        "trace_compact_filter_table_count": 0,
    }


def test_trace_payload_stats_keeps_retained_counts_separate_from_selected_counts() -> None:
    stats = _trace_payload_stats(
        {
            "completedMappings": [{"tileDraws": [{}]}],
            "retainedCompletedMappingCount": 4,
            "retainedCompletedTileRecordCount": 400,
            "activeSegmentCount": 2,
            "activeTileRecordCount": 20,
            "droppedCompletedMappingCount": 3,
            "droppedActiveSegmentCount": 1,
            "requestedMappingCount": 1,
            "returnedCompletedMappingCount": 1,
            "returnedTileRecordCount": 100,
            "missingMappingCount": 0,
            "compactSourceTableCount": 1,
            "compactTargetTableCount": 1,
            "compactTransformTableCount": 1,
            "compactCompositeTableCount": 1,
            "compactFilterTableCount": 1,
        }
    )

    assert stats["trace_completed_mapping_count"] == 4
    assert stats["trace_completed_tile_record_count"] == 400
    assert stats["trace_returned_mapping_count"] == 1
    assert stats["trace_returned_tile_record_count"] == 100
    assert stats["trace_requested_mapping_count"] == 1
    assert stats["trace_compact_source_table_count"] == 1
    assert stats["trace_compact_target_table_count"] == 1
    assert stats["trace_compact_transform_table_count"] == 1
    assert stats["trace_compact_composite_table_count"] == 1
    assert stats["trace_compact_filter_table_count"] == 1


@pytest.mark.asyncio
async def test_lossless_shadow_trace_unavailable_keeps_timing_metadata() -> None:
    class MissingTracePage:
        async def evaluate(self, _expression: str) -> object:
            raise RuntimeError("trace unavailable")

    adapter = BookWalkerAdapter()
    result = await adapter._evaluate_lossless_reconstruction(
        MissingTracePage(),
        (CaptureResult(PNG_1X1, 8, 8),),
        [{"part": 1, "mappingId": "mapping-1"}],
    )

    assert result["spread_ready"] is False
    assert result["trace_completed_mapping_count"] == 0
    assert result["timing_ms"]["trace_fetch_ms"] >= 0
    assert isinstance(result["timing_ms"]["unaccounted_ms"], (int, float))


@pytest.mark.asyncio
async def test_lossless_shadow_without_mapping_id_fails_closed_without_full_trace_fetch() -> None:
    class UnexpectedTraceFetchPage:
        def __init__(self) -> None:
            self.evaluate_calls = 0

        async def evaluate(self, _expression: str, *_args: object) -> object:
            self.evaluate_calls += 1
            raise AssertionError("mapping-id-unavailable path must not fetch full trace")

    page = UnexpectedTraceFetchPage()
    result = await BookWalkerAdapter()._evaluate_lossless_reconstruction(
        page,
        (CaptureResult(PNG_1X1, 8, 8),),
        [{"part": 1}],
    )

    assert result["spread_ready"] is False
    assert result["reason"] == "selected renderer draw mapping identity unavailable"
    assert result["trace_fetch_mode"] == "selected_completed_mappings_compact_v1"
    assert page.evaluate_calls == 0


@pytest.mark.asyncio
async def test_lossless_shadow_full_resolution_ambiguity_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
) -> None:
    class ShadowPage:
        async def evaluate(self, _expression: str, *_args: object) -> dict[str, object]:
            return dict(EMPTY_COMPACT_PAYLOAD)

    mapping = PurchasedMapping(
        mapping=(
            {
                "source_x": 0,
                "source_y": 0,
                "destination_x": 0,
                "destination_y": 0,
                "width": 8,
                "height": 8,
            },
        ),
        source_dimensions=(8, 8),
        destination_dimensions=(8, 8),
        tile_dimensions=(8, 8),
        imagebitmap_source_id="bitmap-1",
        mapping_sha256="mapping-1",
    )
    ready = MappingAnalysis(MAPPING_PROVEN, "ready", mapping)
    reconstruct_called = False

    def fake_reconstruct(*_args: object, **_kwargs: object) -> LosslessJpegResult:
        nonlocal reconstruct_called
        reconstruct_called = True
        raise AssertionError("ambiguous candidates must not reconstruct")

    async def fake_signature(*_args: object, **_kwargs: object) -> str:
        return "same"

    async def fake_full_match(*_args: object, **_kwargs: object) -> dict[str, object]:
        return {"available": True, "exact": True}

    monkeypatch.setattr(adapter_module, "analyze_purchased_mapping", lambda *_args: ready)
    monkeypatch.setattr(adapter_module, "image_signature", fake_signature)
    monkeypatch.setattr(adapter_module, "imagebitmap_signature", fake_signature)
    monkeypatch.setattr(adapter_module, "imagebitmap_pixel_exact_match", fake_full_match)
    monkeypatch.setattr(adapter_module, "reconstruct_lossless_jpeg", fake_reconstruct)
    adapter = BookWalkerAdapter()
    candidate_one = candidate_from_jpeg(
        JPEG_1X1 + b"one",
        url=f"https://{reconstruction_host}/one.jpeg",
        sequence=1,
    )
    candidate_two = candidate_from_jpeg(
        JPEG_1X1 + b"two",
        url=f"https://{reconstruction_host}/two.jpeg",
        sequence=2,
    )
    assert candidate_one is not None and candidate_two is not None
    candidate_one.width = candidate_two.width = 8
    candidate_one.height = candidate_two.height = 8
    adapter._original_candidates.add(candidate_one)
    adapter._original_candidates.add(candidate_two)

    result = await adapter._evaluate_lossless_reconstruction(
        ShadowPage(),
        (CaptureResult(PNG_1X1, 8, 8),),
        [{"part": 1, "mappingId": "mapping-1"}],
    )

    part = result["parts"][0]
    assert part["candidate_count_signature_match"] == 2
    assert part["full_resolution_comparison_count"] == 2
    assert part["candidate_count_full_exact"] == 2
    assert part["raw_jpeg_exact"] is False
    assert result["spread_ready"] is False
    assert reconstruct_called is False


@pytest.mark.asyncio
async def test_lossless_shadow_signature_mismatch_skips_full_resolution(
    monkeypatch: pytest.MonkeyPatch,
    reconstruction_host: str,
) -> None:
    class ShadowPage:
        async def evaluate(self, _expression: str, *_args: object) -> dict[str, object]:
            return dict(EMPTY_COMPACT_PAYLOAD)

    mapping = PurchasedMapping(
        mapping=(
            {
                "source_x": 0,
                "source_y": 0,
                "destination_x": 0,
                "destination_y": 0,
                "width": 8,
                "height": 8,
            },
        ),
        source_dimensions=(8, 8),
        destination_dimensions=(8, 8),
        tile_dimensions=(8, 8),
        imagebitmap_source_id="bitmap-1",
        mapping_sha256="mapping-1",
    )
    candidate = candidate_from_jpeg(
        JPEG_1X1 + b"candidate",
        url=f"https://{reconstruction_host}/page.jpeg",
        sequence=1,
    )
    assert candidate is not None
    candidate.width = 8
    candidate.height = 8
    adapter = BookWalkerAdapter()
    adapter._original_candidates.add(candidate)
    full_resolution_calls = 0

    async def fake_signature(*_args: object, **_kwargs: object) -> str:
        return "candidate-signature"

    async def fake_imagebitmap_signature(*_args: object, **_kwargs: object) -> str:
        return "different-imagebitmap-signature"

    async def fake_full_match(*_args: object, **_kwargs: object) -> dict[str, object]:
        nonlocal full_resolution_calls
        full_resolution_calls += 1
        return {"available": True, "exact": True}

    monkeypatch.setattr(
        adapter_module,
        "analyze_purchased_mapping",
        lambda *_args: MappingAnalysis(MAPPING_PROVEN, "ready", mapping),
    )
    monkeypatch.setattr(adapter_module, "image_signature", fake_signature)
    monkeypatch.setattr(
        adapter_module,
        "imagebitmap_signature",
        fake_imagebitmap_signature,
    )
    monkeypatch.setattr(
        adapter_module,
        "imagebitmap_pixel_exact_match",
        fake_full_match,
    )

    result = await adapter._evaluate_lossless_reconstruction(
        ShadowPage(),
        (CaptureResult(PNG_1X1, 8, 8),),
        [{"part": 1, "mappingId": "mapping-1"}],
    )

    part = result["parts"][0]
    assert part["candidate_count_dimension_match"] == 1
    assert part["candidate_count_signature_match"] == 0
    assert part["full_resolution_comparison_count"] == 0
    assert full_resolution_calls == 0
    assert result["spread_ready"] is False


def test_invalid_capture_mode_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOOKWALKER_CAPTURE_MODE", "unexpected")

    with pytest.raises(ValueError, match="BOOKWALKER_CAPTURE_MODE"):
        BookWalkerAdapter()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, True),
        ("1", True),
        ("true", True),
        ("yes", True),
        ("on", True),
        ("0", False),
        ("false", False),
        ("no", False),
        ("off", False),
    ],
)
def test_lossless_output_switch_parser(value: str | None, expected: bool) -> None:
    assert parse_bookwalker_lossless_jpeg_output(value) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, False),
        ("1", True),
        ("true", True),
        ("yes", True),
        ("on", True),
        ("0", False),
        ("false", False),
        ("no", False),
        ("off", False),
    ],
)
def test_final_pixel_verify_switch_parser(
    value: str | None,
    expected: bool,
) -> None:
    assert parse_bookwalker_final_pixel_verify(value) is expected


def test_final_pixel_verify_defaults_off_and_rejects_invalid_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BOOKWALKER_FINAL_PIXEL_VERIFY", raising=False)
    assert BookWalkerAdapter().final_pixel_verify_enabled is False

    monkeypatch.setenv("BOOKWALKER_FINAL_PIXEL_VERIFY", "maybe")
    with pytest.raises(ValueError, match="BOOKWALKER_FINAL_PIXEL_VERIFY"):
        BookWalkerAdapter()


def test_lossless_output_switch_defaults_on_and_rejects_invalid_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BOOKWALKER_LOSSLESS_JPEG_OUTPUT", raising=False)
    assert BookWalkerAdapter().lossless_jpeg_output_enabled is True

    monkeypatch.setenv("BOOKWALKER_LOSSLESS_JPEG_OUTPUT", "maybe")
    with pytest.raises(ValueError, match="BOOKWALKER_LOSSLESS_JPEG_OUTPUT"):
        BookWalkerAdapter()
