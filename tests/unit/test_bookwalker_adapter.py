import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pytest

from screenshot_crawler.core.errors import (
    PageChangeTimeoutError,
    UnknownPageStateError,
    UnsupportedAccessStrategyError,
)
from screenshot_crawler.core.models import ContentIdentity
from screenshot_crawler.core.state import PageState
from screenshot_crawler.site_adapters.bookwalker.adapter import (
    BookWalkerAdapter,
    _refine_uniform_direct_mapping,
    clean_bookwalker_title,
    is_last_page_counter,
    split_bookwalker_title,
)
from screenshot_crawler.site_adapters.bookwalker.purchased_mapping import (
    PurchasedMapping,
    mapping_sha256,
)

PRODUCT_ID = "6de7534d-7022-481d-b2d3-05f03f384454"
PRODUCT_URL = f"https://bookwalker.jp/de{PRODUCT_ID}/"
VIEWER_BASE = "https://viewer.bookwalker.jp/03/21/viewer.html"


def _nonuniform_equal_frame_mapping(
    *,
    items: tuple[dict[str, int], ...] | None = None,
) -> PurchasedMapping:
    if items is None:
        items = (
            {"source_x": 0, "source_y": 0, "destination_x": 32, "destination_y": 0, "width": 32, "height": 32},
            {"source_x": 32, "source_y": 0, "destination_x": 0, "destination_y": 0, "width": 32, "height": 32},
            {"source_x": 0, "source_y": 32, "destination_x": 32, "destination_y": 32, "width": 32, "height": 8},
            {"source_x": 32, "source_y": 32, "destination_x": 0, "destination_y": 32, "width": 32, "height": 8},
        )
    return PurchasedMapping(
        mapping=items,
        source_dimensions=(64, 40),
        destination_dimensions=(64, 40),
        tile_dimensions=(32, 32),
        mapping_sha256=mapping_sha256(items),
        mapping_provenance="direct",
        coded_dimensions=(64, 40),
        visible_dimensions=(64, 40),
        tile_dimensions_uniform=False,
        tile_dimension_variants=((32, 8), (32, 32)),
    )


def test_uniform_refinement_preserves_parent_and_exactly_partitions_mcus() -> None:
    parent = _nonuniform_equal_frame_mapping()
    refinement = _refine_uniform_direct_mapping(parent)

    assert refinement is not None
    child = refinement.mapping
    assert parent.mapping == _nonuniform_equal_frame_mapping().mapping
    assert parent.mapping_sha256 == refinement.parent_mapping_sha256
    assert child.mapping_sha256 == refinement.refinement_mapping_sha256
    assert child.mapping_sha256 != parent.mapping_sha256
    assert child.tile_dimensions == (32, 8)
    assert child.tile_dimensions_uniform is True
    assert len(child.mapping) == 10
    assert all((item["width"], item["height"]) == (32, 8) for item in child.mapping)

    parent_cells = {
        (x, y, item["destination_x"] + (x - item["source_x"]), item["destination_y"] + (y - item["source_y"]))
        for item in parent.mapping
        for y in range(item["source_y"], item["source_y"] + item["height"], 8)
        for x in range(item["source_x"], item["source_x"] + item["width"], 8)
    }
    child_cells = {
        (x, y, item["destination_x"] + (x - item["source_x"]), item["destination_y"] + (y - item["source_y"]))
        for item in child.mapping
        for y in range(item["source_y"], item["source_y"] + item["height"], 8)
        for x in range(item["source_x"], item["source_x"] + item["width"], 8)
    }
    assert child_cells == parent_cells


@pytest.mark.parametrize(
    "mutation",
    ("bad_offset", "out_of_bounds", "allocation_limit", "scaled", "cropped"),
)
def test_uniform_refinement_rejects_unsafe_shapes(mutation: str) -> None:
    parent = _nonuniform_equal_frame_mapping()
    if mutation == "bad_offset":
        items = list(parent.mapping)
        items[0] = {**items[0], "source_x": 4}
        parent = _nonuniform_equal_frame_mapping(items=tuple(items))
    elif mutation == "out_of_bounds":
        items = list(parent.mapping)
        items[0] = {**items[0], "source_x": 40}
        parent = _nonuniform_equal_frame_mapping(items=tuple(items))
    elif mutation == "allocation_limit":
        item = {
            "source_x": 0,
            "source_y": 0,
            "destination_x": 0,
            "destination_y": 0,
            "width": 131080,
            "height": 8,
        }
        tail = {
            "source_x": 131080,
            "source_y": 0,
            "destination_x": 131080,
            "destination_y": 0,
            "width": 8,
            "height": 8,
        }
        items = (item, tail)
        parent = PurchasedMapping(
            mapping=items,
            source_dimensions=(131088, 8),
            destination_dimensions=(131088, 8),
            tile_dimensions=(131080, 8),
            mapping_sha256=mapping_sha256(items),
            mapping_provenance="direct",
            coded_dimensions=(131088, 8),
            visible_dimensions=(131088, 8),
            tile_dimensions_uniform=False,
            tile_dimension_variants=((8, 8), (131080, 8)),
        )
    elif mutation == "scaled":
        parent = replace(parent, mapping_provenance="scaled_canvas_source_1hop")
    else:
        parent = replace(parent, visible_dimensions=(64, 39))

    assert _refine_uniform_direct_mapping(parent) is None


@pytest.mark.asyncio
async def test_bookwalker_configure_run_accepts_all_strategies() -> None:
    adapter = BookWalkerAdapter()
    page = object()

    for strategy in ("auto", "direct", "quota"):
        await adapter.configure_run(page, strategy)  # type: ignore[arg-type]
        assert adapter._access_strategy == strategy


@pytest.mark.asyncio
async def test_bookwalker_configure_run_rejects_unknown_strategy() -> None:
    with pytest.raises(UnsupportedAccessStrategyError, match="access_strategy='invalid'"):
        await BookWalkerAdapter().configure_run(object(), "invalid")  # type: ignore[arg-type]


def _initial_page_observation(
    current: int,
    total: int,
    content_id: str,
    signature: tuple[int, int],
    *,
    canvas_id: str = "synthetic-canvas",
    content_version: int = 1,
) -> dict[str, object]:
    return {
        "current": current,
        "total": total,
        "raw_counter": f"{current} / {total}",
        "content_id": content_id,
        "canvas": object(),
        "geometry": {
            "width": 1443,
            "height": 2048,
            "displayWidth": 722,
            "displayHeight": 1024,
            "actualCanvasId": canvas_id,
            "contentVersion": content_version,
            "connected": True,
        },
        "trace_id": "synthetic-canvas",
        "signature": signature,
    }


class _InitialPageKeyboard:
    def __init__(self) -> None:
        self.pressed: list[str] = []

    async def press(self, key: str) -> None:
        self.pressed.append(key)


class _InitialPage:
    def __init__(self) -> None:
        self.keyboard = _InitialPageKeyboard()

    async def wait_for_timeout(self, _milliseconds: int) -> None:
        return


def _observation_reader(observations):
    async def read(_page: object) -> dict[str, object]:
        return next(observations)

    return read


async def _focus_initial_viewer(_page: object) -> bool:
    return True


async def _focus_failed(_page: object) -> bool:
    return False


@pytest.mark.asyncio
async def test_bookwalker_initial_page_does_not_press_home_when_already_first() -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "book"
    page = _InitialPage()
    observations = iter(
        (
            _initial_page_observation(1, 10, "book", (1, 20)),
            _initial_page_observation(1, 10, "book", (1, 20)),
            _initial_page_observation(1, 10, "book", (1, 20)),
        )
    )
    adapter._initial_page_observation = _observation_reader(observations)  # type: ignore[method-assign]
    adapter._focus_viewer_for_initial_home = _focus_initial_viewer  # type: ignore[method-assign]
    ready_calls = 0

    async def ready(_page: object) -> None:
        nonlocal ready_calls
        ready_calls += 1
        adapter._last_render_ready_signature = (1, 20)

    adapter._wait_for_render_ready = ready  # type: ignore[method-assign]
    await adapter._ensure_initial_page_before_capture(page)  # type: ignore[arg-type]
    assert page.keyboard.pressed == []
    assert ready_calls == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("initial_current", [317, 322])
async def test_bookwalker_initial_page_rewinds_and_requires_new_canvas_signature(
    initial_current: int,
) -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "book"
    page = _InitialPage()
    observations = iter(
        (
            _initial_page_observation(initial_current, 322, "book", (10, 20)),
            _initial_page_observation(1, 322, "book", (10, 20)),
            _initial_page_observation(1, 322, "book", (11, 30)),
            _initial_page_observation(1, 322, "book", (11, 30)),
            _initial_page_observation(1, 322, "book", (11, 30)),
        )
    )
    adapter._initial_page_observation = _observation_reader(observations)  # type: ignore[method-assign]
    adapter._focus_viewer_for_initial_home = _focus_initial_viewer  # type: ignore[method-assign]

    async def ready(_page: object) -> None:
        adapter._last_render_ready_signature = (11, 30)

    adapter._wait_for_render_ready = ready  # type: ignore[method-assign]
    await adapter._ensure_initial_page_before_capture(page)  # type: ignore[arg-type]
    assert page.keyboard.pressed == ["Home"]


@pytest.mark.asyncio
@pytest.mark.parametrize("replace_before_ready", [False, True])
async def test_bookwalker_initial_page_allows_pre_ready_repaint_before_stable_join(
    replace_before_ready: bool,
) -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "book"
    page = _InitialPage()
    observations = iter(
        (
            _initial_page_observation(317, 322, "book", (10, 20)),
            _initial_page_observation(
                1,
                322,
                "book",
                (11, 30),
                canvas_id="candidate-canvas" if replace_before_ready else "synthetic-canvas",
                content_version=2 if replace_before_ready else 1,
            ),
            _initial_page_observation(
                1,
                322,
                "book",
                (12, 40),
                canvas_id="stable-canvas" if replace_before_ready else "synthetic-canvas",
                content_version=3 if replace_before_ready else 1,
            ),
            _initial_page_observation(
                1,
                322,
                "book",
                (12, 40),
                canvas_id="stable-canvas" if replace_before_ready else "synthetic-canvas",
                content_version=3 if replace_before_ready else 1,
            ),
        )
    )
    adapter._initial_page_observation = _observation_reader(observations)  # type: ignore[method-assign]
    adapter._focus_viewer_for_initial_home = _focus_initial_viewer  # type: ignore[method-assign]

    async def ready(_page: object) -> None:
        adapter._last_render_ready_signature = (12, 40)

    adapter._wait_for_render_ready = ready  # type: ignore[method-assign]
    await adapter._ensure_initial_page_before_capture(page)  # type: ignore[arg-type]
    assert page.keyboard.pressed == ["Home"]


@pytest.mark.asyncio
async def test_bookwalker_initial_page_rejects_render_ready_signature_mismatch() -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "book"
    page = _InitialPage()
    observations = iter(
        (
            _initial_page_observation(317, 322, "book", (10, 20)),
            _initial_page_observation(1, 322, "book", (11, 30)),
            _initial_page_observation(1, 322, "book", (12, 40)),
            _initial_page_observation(1, 322, "book", (12, 40)),
        )
    )
    adapter._initial_page_observation = _observation_reader(observations)  # type: ignore[method-assign]
    adapter._focus_viewer_for_initial_home = _focus_initial_viewer  # type: ignore[method-assign]

    async def ready(_page: object) -> None:
        adapter._last_render_ready_signature = (11, 30)

    adapter._wait_for_render_ready = ready  # type: ignore[method-assign]
    with pytest.raises(UnknownPageStateError, match="stable first page"):
        await adapter._ensure_initial_page_before_capture(page)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_bookwalker_initial_page_rejects_counter_ahead_of_pixels_and_ignored_home() -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "book"
    adapter.page_change_timeout_ms = 120
    page = _InitialPage()
    initial = _initial_page_observation(317, 322, "book", (10, 20))
    tail = _initial_page_observation(1, 322, "book", (10, 20))
    observations = iter((initial, tail))

    async def read_tail(_page: object) -> dict[str, object]:
        try:
            return next(observations)
        except StopIteration:
            return tail

    adapter._initial_page_observation = read_tail  # type: ignore[method-assign]
    adapter._focus_viewer_for_initial_home = _focus_initial_viewer  # type: ignore[method-assign]

    with pytest.raises(UnknownPageStateError, match="stable first page"):
        await adapter._ensure_initial_page_before_capture(page)  # type: ignore[arg-type]
    assert page.keyboard.pressed == ["Home", "Home"]


@pytest.mark.asyncio
async def test_bookwalker_initial_page_rejects_content_change_during_home() -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "book"
    page = _InitialPage()
    observations = iter(
        (
            _initial_page_observation(317, 322, "book", (10, 20)),
            _initial_page_observation(1, 322, "other-book", (11, 30)),
        )
    )
    adapter._initial_page_observation = _observation_reader(observations)  # type: ignore[method-assign]
    adapter._focus_viewer_for_initial_home = _focus_initial_viewer  # type: ignore[method-assign]

    with pytest.raises(UnknownPageStateError, match="identity changed"):
        await adapter._ensure_initial_page_before_capture(page)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_bookwalker_initial_page_rejects_focus_failure_before_home() -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "book"
    page = _InitialPage()
    adapter._initial_page_observation = _observation_reader(
        iter((_initial_page_observation(3, 10, "book", (10, 20)),))
    )  # type: ignore[method-assign]
    adapter._focus_viewer_for_initial_home = _focus_failed  # type: ignore[method-assign]

    with pytest.raises(UnknownPageStateError, match="could not be focused"):
        await adapter._ensure_initial_page_before_capture(page)  # type: ignore[arg-type]
    assert page.keyboard.pressed == []


@pytest.mark.asyncio
async def test_bookwalker_initial_page_bounds_slow_observation() -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "book"
    adapter.page_change_timeout_ms = 20
    page = _InitialPage()

    async def slow_observation(_page: object) -> dict[str, object]:
        await asyncio.sleep(0.2)
        return _initial_page_observation(3, 10, "book", (10, 20))

    adapter._initial_page_observation = slow_observation  # type: ignore[method-assign]
    with pytest.raises(UnknownPageStateError, match="exceeded its deadline"):
        await adapter._ensure_initial_page_before_capture(page)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_bookwalker_initial_page_rejects_late_first_paint_after_home() -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "book"
    adapter.page_change_timeout_ms = 20
    page = _InitialPage()
    initial = _initial_page_observation(3, 10, "book", (10, 20))
    observations = iter((initial,))

    async def late_observation(_page: object) -> dict[str, object]:
        try:
            return next(observations)
        except StopIteration:
            await asyncio.sleep(0.2)
            return _initial_page_observation(1, 10, "book", (10, 20))

    adapter._initial_page_observation = late_observation  # type: ignore[method-assign]
    adapter._focus_viewer_for_initial_home = _focus_initial_viewer  # type: ignore[method-assign]
    with pytest.raises(UnknownPageStateError, match="rewind observation exceeded"):
        await adapter._ensure_initial_page_before_capture(page)  # type: ignore[arg-type]
    assert page.keyboard.pressed == ["Home"]


@pytest.mark.asyncio
async def test_bookwalker_initial_page_rejects_canvas_replacement_after_stable_frame() -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "book"
    page = _InitialPage()
    first = _initial_page_observation(3, 10, "book", (10, 20))
    candidate = _initial_page_observation(1, 10, "book", (11, 30))
    replacement = _initial_page_observation(1, 10, "book", (11, 30))
    replacement["geometry"] = {
        **replacement["geometry"],
        "actualCanvasId": "replacement-canvas",
    }
    stale = _initial_page_observation(1, 10, "book", (10, 20))
    observations = iter((first, stale, candidate, candidate, replacement))

    async def read_replacement(_page: object) -> dict[str, object]:
        try:
            return next(observations)
        except StopIteration:
            return replacement

    adapter._initial_page_observation = read_replacement  # type: ignore[method-assign]
    adapter._focus_viewer_for_initial_home = _focus_initial_viewer  # type: ignore[method-assign]

    async def ready(_page: object) -> None:
        adapter._last_render_ready_signature = (11, 30)

    adapter._wait_for_render_ready = ready  # type: ignore[method-assign]
    with pytest.raises(UnknownPageStateError, match="stable first page"):
        await adapter._ensure_initial_page_before_capture(page)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_bookwalker_terminal_native_artifact_roles_are_position_specific() -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "synthetic"
    page = object()
    counter = (321, 322, "321 / 322")
    artifact = {
        "width": 960,
        "height": 1280,
        "rgbaSha256": "f20c0701d0333b77bc99d092849846c1bd1ad28dbfc3481bf69d4e0f4cd1ccb5",
    }

    async def read_counter(_page: object) -> tuple[int, int, str]:
        return counter

    async def get_target(_page: object) -> object:
        return object()

    async def native_artifact(_page: object, _canvas: object) -> dict[str, object]:
        return artifact

    adapter._read_page_counter_pair = read_counter  # type: ignore[method-assign]
    adapter.get_capture_target = get_target  # type: ignore[method-assign]
    adapter._native_terminal_artifact = native_artifact  # type: ignore[method-assign]

    matched, debug = await adapter._terminal_ad_state(page)  # type: ignore[arg-type]
    assert matched
    assert debug["role"] == "notice"

    counter = (322, 322, "322 / 322")
    matched, debug = await adapter._terminal_ad_state(page)  # type: ignore[arg-type]
    assert not matched
    assert debug["reason"] == "unknown native artifact or role mismatch"


@pytest.mark.asyncio
@pytest.mark.parametrize("oversized_cover", [False, True])
async def test_bookwalker_diagnostics_are_bounded_and_redacted(tmp_path, monkeypatch, oversized_cover) -> None:
    monkeypatch.setenv("BOOKWALKER_DIAGNOSTICS_DIR", str(tmp_path))
    adapter = BookWalkerAdapter()
    await adapter.configure_run(object(), "direct")  # type: ignore[arg-type]
    payload = {
            "url": "https://example.invalid/?signed-secret=1",
            "headers": {"authorization": "secret"},
            "safe": "kept",
        }
    if oversized_cover:
        payload["unrelated_large_debug"] = ["x" * 512] * 300
        payload["cover_geometry"] = {"renderer_operations": {
            "available": True, "events": [{"operation": "fillRect", "native_returned": True,
                "url": "https://example.invalid/?signed-secret=1"}],
        }}
    adapter._append_diagnostic(payload)
    paths = list(tmp_path.glob("run-*.jsonl"))
    assert len(paths) == 1
    record = json.loads(paths[0].read_text(encoding="utf-8"))
    if oversized_cover:
        assert record["kind"] == "cover_renderer_operations"
        assert record["cover_geometry"]["renderer_operations"]["events"] == [
            {"operation": "fillRect", "native_returned": True},
        ]
        assert "unrelated_large_debug" not in record
        assert paths[0].stat().st_size < 128 * 1024
    else:
        assert record["safe"] == "kept"
    assert "url" not in record
    assert "headers" not in record

    adapter._diagnostic_max_records = 1
    adapter._append_diagnostic({"kind": "record-limit"})
    assert len(paths[0].read_text(encoding="utf-8").splitlines()) == 1
    adapter._diagnostic_max_records = 256
    adapter._diagnostic_max_bytes = paths[0].stat().st_size
    adapter._append_diagnostic({"kind": "byte-limit"})
    assert len(paths[0].read_text(encoding="utf-8").splitlines()) == 1

    broken = tmp_path / "diagnostics-directory"
    broken.mkdir()
    adapter._diagnostic_max_bytes = 4 * 1024 * 1024
    adapter._diagnostics_path = broken
    open_attempts: list[Path] = []
    original_open = Path.open

    def traced_open(self: Path, *args, **kwargs):
        if self == broken:
            open_attempts.append(self)
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", traced_open)
    before_records = adapter._diagnostics_records
    adapter._append_diagnostic({"kind": "write-failure"})
    assert open_attempts == [broken]
    assert adapter._diagnostics_records == before_records


@pytest.mark.asyncio
async def test_bookwalker_wait_retries_an_unchanged_terminal_ad_identity() -> None:
    class FakeKeyboard:
        async def press(self, _key: str) -> None:
            return

    class FakePage:
        keyboard = FakeKeyboard()

        async def wait_for_timeout(self, _milliseconds: int) -> None:
            return

    adapter = BookWalkerAdapter()
    adapter.page_change_timeout_ms = 300
    adapter.advance_retry_interval_ms = 0
    adapter.advance_retry_count = 1
    page = FakePage()
    identity = ContentIdentity(page_id="321/322", page_number=321, source_id="book")
    changed = False

    async def detect_state(_page: object) -> PageState:
        return PageState.CONTENT if changed else PageState.AD

    async def get_identity(_page: object) -> ContentIdentity:
        return identity if not changed else ContentIdentity(
            page_id="322/322", page_number=322, source_id="book"
        )

    async def press_arrow(_page: object) -> None:
        nonlocal changed
        changed = True

    adapter.detect_state = detect_state  # type: ignore[method-assign]
    adapter.get_content_identity = get_identity  # type: ignore[method-assign]
    adapter._press_left_arrow = press_arrow  # type: ignore[method-assign]
    adapter._click_left_edge = press_arrow  # type: ignore[method-assign]
    adapter._wait_for_render_ready = press_arrow  # type: ignore[method-assign]
    adapter._terminal_skip_identity = identity

    await adapter.wait_for_change(page, identity)  # type: ignore[arg-type]
    assert changed


@pytest.mark.asyncio
async def test_bookwalker_wait_does_not_accept_terminal_identity_after_ad_demotes_to_content() -> None:
    class FakePage:
        async def wait_for_timeout(self, _milliseconds: int) -> None:
            return

    adapter = BookWalkerAdapter()
    adapter.page_change_timeout_ms = 300
    adapter.advance_retry_interval_ms = 0
    adapter.advance_retry_count = 1
    page = FakePage()
    skipped = ContentIdentity(page_id="321/322", page_number=321, source_id="book")
    current = skipped
    states = iter((PageState.AD, PageState.CONTENT, PageState.CONTENT))
    changed = False

    async def detect_state(_page: object) -> PageState:
        return next(states, PageState.CONTENT)

    async def get_identity(_page: object) -> ContentIdentity:
        return current

    async def press_arrow(_page: object) -> None:
        nonlocal current, changed
        changed = True
        current = ContentIdentity(page_id="322/322", page_number=322, source_id="book")

    adapter.detect_state = detect_state  # type: ignore[method-assign]
    adapter.get_content_identity = get_identity  # type: ignore[method-assign]
    adapter._press_left_arrow = press_arrow  # type: ignore[method-assign]
    adapter._click_left_edge = press_arrow  # type: ignore[method-assign]
    adapter._wait_for_render_ready = press_arrow  # type: ignore[method-assign]
    adapter._terminal_skip_identity = skipped

    await adapter.wait_for_change(page, None)  # type: ignore[arg-type]
    assert changed


def test_bookwalker_diagnostics_redact_secret_values_and_unsupported_repr() -> None:
    safe = BookWalkerAdapter._safe_diagnostic_value(
        {
            "authorization": "Bearer private",
            "payload": "data:image/png;base64,secret",
            "safe": "known native artifact",
            "object": object(),
        }
    )
    assert safe == {
        "payload": "<redacted>",
        "safe": "known native artifact",
        "object": "<unsupported>",
    }


def test_bookwalker_batch_anchor_failure_diagnostics_are_bounded_and_sanitized(
    monkeypatch,
) -> None:
    adapter = BookWalkerAdapter()
    adapter._initial_content_id = "synthetic-book"
    selection = {
        "bookIdentity": "synthetic-book", "counter": "315/350",
        "geometryToken": "opaque-private-generation", "targetContentVersion": 1,
        "cookie": "private-cookie", "payload": "data:image/png;base64,private",
    }
    calls = [
        {"canvasId": "renderer", "traceOperationIndex": index, "sourceContentVersion": 5}
        for index in (10, 20)
    ]
    probe = {
        "available": False, "reason": "batch common renderer stamp changed",
        "parts": [
            {**selection, "targetContentVersion": version,
             "selected": {**adapter._p4b_selected_expected(call), "url": "private-url"}}
            for call, version in zip(calls, (2, 3), strict=True)
        ],
    }
    for stage in ("initial_join", "failure_recheck", "discarded"):
        adapter._record_batch_initial_anchor_failure(stage, "stamp changed", selection, calls, probe)
    failure = adapter._capture_debug["bookwalker_capture"]["batch_initial_anchor_failure"]
    assert [row["stage"] for row in failure["checks"]] == ["initial_join", "failure_recheck"]
    first = failure["checks"][0]
    assert first["probe_reason"] == "batch common renderer stamp changed"
    assert first["common"] is None
    assert first["changed_between_parts"] == ["targetContentVersion"]
    assert first["parts"][0]["changed_from_selection"] == ["targetContentVersion"]
    encoded = json.dumps(failure)
    assert "private" not in encoded
    assert "geometryToken" not in encoded  # It did not change; no token values are retained.

    def broken_diagnostics(_value):
        raise RuntimeError("diagnostic-only failure")

    monkeypatch.setattr(adapter, "_safe_diagnostic_value", broken_diagnostics)
    adapter._record_batch_initial_anchor_failure("ignored", "ignored", selection, calls, probe)
    assert len(failure["checks"]) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "returned_path", ["original_jpeg", "direct_original_jpeg", "reconstructed_jpeg"]
)
async def test_bookwalker_diagnostics_omit_middle_page_jpeg_successes(
    tmp_path, monkeypatch, returned_path: str
) -> None:
    monkeypatch.setenv("BOOKWALKER_DIAGNOSTICS_DIR", str(tmp_path))

    class CounterLocator:
        async def inner_text(self, timeout: int) -> str:
            del timeout
            return "42 / 322"

    class FakePage:
        def locator(self, _selector: str) -> CounterLocator:
            return CounterLocator()

    adapter = BookWalkerAdapter()
    await adapter.configure_run(FakePage(), "direct")  # type: ignore[arg-type]
    adapter._capture_debug["bookwalker_capture"] = {
        "returned_path": returned_path,
        "failure_reason": None,
    }
    await adapter._persist_capture_diagnostic(FakePage())  # type: ignore[arg-type]

    assert adapter._diagnostics_omitted_successes == 1
    assert not list(tmp_path.glob("run-*.jsonl"))


def test_bookwalker_content_id_from_url() -> None:
    url = "https://viewer.bookwalker.jp/03/30/viewer.html?cid=abc-123&cty=0"
    assert BookWalkerAdapter.content_id_from_url(url) == "abc-123"


def test_bookwalker_content_id_from_product_url() -> None:
    url = "https://bookwalker.jp/de6de7534d-7022-481d-b2d3-05f03f384454/"
    assert (
        BookWalkerAdapter.content_id_from_url(url)
        == "6de7534d-7022-481d-b2d3-05f03f384454"
    )


def test_bookwalker_page_counter_parser() -> None:
    assert BookWalkerAdapter.parse_page_counter("3 / 120") == (3, "3 / 120")
    assert BookWalkerAdapter.parse_page_counter("") == (None, None)


def test_bookwalker_last_page_counter() -> None:
    assert is_last_page_counter("59 / 59")
    assert not is_last_page_counter("58 / 59")


@pytest.mark.asyncio
async def test_bookwalker_go_next_uses_arrow_left() -> None:
    class FakeKeyboard:
        def __init__(self) -> None:
            self.pressed: list[str] = []

        async def press(self, key: str) -> None:
            self.pressed.append(key)

    class FakePage:
        def __init__(self) -> None:
            self.keyboard = FakeKeyboard()

    adapter = BookWalkerAdapter()
    page = FakePage()
    armed = False

    async def is_last_page(_page: object) -> bool:
        return False

    async def arm_capture(_page: object) -> None:
        nonlocal armed
        armed = True

    adapter._is_last_page_counter = is_last_page  # type: ignore[method-assign]
    adapter._arm_native_capture = arm_capture  # type: ignore[method-assign]

    await adapter.go_next(page)  # type: ignore[arg-type]

    assert armed
    assert page.keyboard.pressed == ["ArrowLeft"]


@pytest.mark.asyncio
async def test_bookwalker_wait_for_change_uses_click_after_arrow_stalls() -> None:
    class FakePage:
        async def wait_for_timeout(self, _milliseconds: int) -> None:
            return

    adapter = BookWalkerAdapter()
    adapter.page_change_timeout_ms = 400
    adapter.advance_retry_count = 1
    adapter.advance_retry_interval_ms = 200
    page = FakePage()
    previous = ContentIdentity(page_id="1/60", page_number=1, source_id="source")
    current = previous
    click_count = 0

    async def detect_state(_page: object) -> PageState:
        return PageState.CONTENT

    async def get_identity(_page: object) -> ContentIdentity:
        return current

    async def is_last_page(_page: object) -> bool:
        return False

    async def render_ready(_page: object) -> None:
        return

    async def click_fallback(_page: object) -> None:
        nonlocal current, click_count
        click_count += 1
        current = ContentIdentity(
            page_id="2/60", page_number=2, source_id="source"
        )

    adapter.detect_state = detect_state  # type: ignore[method-assign]
    adapter.get_content_identity = get_identity  # type: ignore[method-assign]
    adapter._is_last_page_counter = is_last_page  # type: ignore[method-assign]
    adapter._wait_for_render_ready = render_ready  # type: ignore[method-assign]
    adapter._click_left_edge = click_fallback  # type: ignore[method-assign]

    await adapter.wait_for_change(page, previous)  # type: ignore[arg-type]

    assert click_count == 1
    assert current.page_id == "2/60"


@pytest.mark.asyncio
async def test_bookwalker_wait_for_change_times_out_after_fallback() -> None:
    class FakePage:
        async def wait_for_timeout(self, _milliseconds: int) -> None:
            return

    adapter = BookWalkerAdapter()
    adapter.page_change_timeout_ms = 200
    adapter.advance_retry_count = 1
    adapter.advance_retry_interval_ms = 100
    page = FakePage()
    identity = ContentIdentity(page_id="1/60", page_number=1, source_id="source")
    click_count = 0

    async def detect_state(_page: object) -> PageState:
        return PageState.CONTENT

    async def get_identity(_page: object) -> ContentIdentity:
        return identity

    async def is_last_page(_page: object) -> bool:
        return False

    async def click_fallback(_page: object) -> None:
        nonlocal click_count
        click_count += 1

    adapter.detect_state = detect_state  # type: ignore[method-assign]
    adapter.get_content_identity = get_identity  # type: ignore[method-assign]
    adapter._is_last_page_counter = is_last_page  # type: ignore[method-assign]
    adapter._click_left_edge = click_fallback  # type: ignore[method-assign]

    with pytest.raises(PageChangeTimeoutError):
        await adapter.wait_for_change(page, identity)  # type: ignore[arg-type]

    assert click_count == 1


@pytest.mark.asyncio
async def test_bookwalker_wait_for_change_alternates_click_and_arrow_retries() -> None:
    class FakePage:
        async def wait_for_timeout(self, _milliseconds: int) -> None:
            return

    adapter = BookWalkerAdapter()
    adapter.page_change_timeout_ms = 700
    adapter.advance_retry_count = 3
    adapter.advance_retry_interval_ms = 100
    page = FakePage()
    identity = ContentIdentity(page_id="1/60", page_number=1, source_id="source")
    actions: list[str] = []

    async def detect_state(_page: object) -> PageState:
        return PageState.CONTENT

    async def get_identity(_page: object) -> ContentIdentity:
        return identity

    async def is_last_page(_page: object) -> bool:
        return False

    async def click_fallback(_page: object) -> None:
        actions.append("click")

    async def press_arrow(_page: object) -> None:
        actions.append("arrow")

    adapter.detect_state = detect_state  # type: ignore[method-assign]
    adapter.get_content_identity = get_identity  # type: ignore[method-assign]
    adapter._is_last_page_counter = is_last_page  # type: ignore[method-assign]
    adapter._click_left_edge = click_fallback  # type: ignore[method-assign]
    adapter._press_left_arrow = press_arrow  # type: ignore[method-assign]

    with pytest.raises(PageChangeTimeoutError):
        await adapter.wait_for_change(page, identity)  # type: ignore[arg-type]

    assert actions == ["click", "arrow", "click"]


def test_bookwalker_read_link_score_prefers_owned_reader_over_trial() -> None:
    content_id = "6de7534d-7022-481d-b2d3-05f03f384454"
    trial = {
        "text": "試し読み",
        "action": "trial_reading",
        "href": "https://bookwalker.jp/item/?sample=1",
        "uuid": content_id,
    }
    owned = {
        "text": "読む",
        "action": "reading",
        "href": "https://viewer.bookwalker.jp/03/21/viewer.html?cid=" + content_id,
        "uuid": content_id,
    }

    assert BookWalkerAdapter.score_read_link(owned, content_id) > (
        BookWalkerAdapter.score_read_link(trial, content_id)
    )


def test_bookwalker_read_link_score_recognizes_ten_minute_reading() -> None:
    candidate = {
        "text": "10分まる読み",
        "action": "subscription_reading",
        "href": "https://viewer.bookwalker.jp/viewer.html",
        "uuid": "content-id",
    }

    assert BookWalkerAdapter.score_read_link(candidate, "content-id") >= 260


def test_bookwalker_read_link_candidate_recognizes_actual_japanese_labels() -> None:
    candidate = {
        "text": "10\u5206\u307e\u308b\u8aad\u307f",
        "action": None,
        "href": "",
    }

    assert BookWalkerAdapter.is_read_link_candidate(candidate)


def test_bookwalker_read_link_candidate_excludes_cover_and_check_links() -> None:
    assert not BookWalkerAdapter.is_read_link_candidate(
        {"text": "", "action": "cover", "href": "?sample=1"}
    )
    assert not BookWalkerAdapter.is_read_link_candidate(
        {"text": "", "action": "check", "href": "https://member.bookwalker.jp/"}
    )
    assert BookWalkerAdapter.is_read_link_candidate(
        {"text": "10分まる読み", "action": "subscription_reading", "href": ""}
    )
    assert BookWalkerAdapter.is_read_link_candidate(
        {"text": "", "action": "read_maruyomi", "href": ""}
    )


@pytest.mark.parametrize("tag", ["電子特別版", "期間限定", "期間限定無料", "購入特典", "特典"])
def test_bookwalker_title_removes_campaign_tag_and_formats_volume(tag) -> None:
    assert clean_bookwalker_title(f"作品名4【{tag}】") == "作品名4"
    assert split_bookwalker_title(f"作品名4【{tag}】") == ("作品名", "第04巻")


def test_bookwalker_title_uses_three_digits_for_large_series() -> None:
    assert split_bookwalker_title("作品名1", series_count=100) == ("作品名", "第001巻")
    assert split_bookwalker_title("作品名100") == ("作品名", "第100巻")


def test_bookwalker_title_without_volume_is_preserved() -> None:
    assert split_bookwalker_title("作品名【期間限定】") == ("作品名", None)


@pytest.mark.parametrize("number", [1, 2, 10, 11, 12, 16, 101])
def test_bookwalker_bracketed_title_keeps_the_complete_volume_number(number) -> None:
    title = f"【架空作品】 {number}【電子特別版】"
    assert clean_bookwalker_title(title) == f"【架空作品】 {number}"
    assert split_bookwalker_title(title) == ("【架空作品】", f"第{number:02d}巻")
    assert split_bookwalker_title(str(number)) == (str(number), None)
