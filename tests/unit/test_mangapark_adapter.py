from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from screenshot_crawler.core.capture import capture_png_bytes
from screenshot_crawler.core.errors import UnknownPageStateError
from screenshot_crawler.site_adapters.mangapark import MangaParkAdapter
from screenshot_crawler.site_adapters.mangapark.adapter import _prefer_lossless_webp

pytestmark = pytest.mark.asyncio

WORK_URL = "https://manga-park.com/title/31705"
SOURCE_URL = f"{WORK_URL}#chapter-383001"


async def test_configured_native_identity_preserves_arbitrary_catalog_work_key() -> None:
    adapter = MangaParkAdapter()

    await adapter.configure_target_identity("31705:383001", "cestas-validation")

    assert adapter.resolve_initial_navigation_url(SOURCE_URL) == WORK_URL
    assert adapter._work_key == "cestas-validation"


async def test_source_first_identity_is_checked_against_both_native_ids() -> None:
    adapter = MangaParkAdapter()
    adapter.resolve_initial_navigation_url(SOURCE_URL)

    await adapter.configure_target_identity("31705:383001", "manual-work-key")

    assert adapter._work_key == "manual-work-key"


@pytest.mark.parametrize(
    ("configured_id", "source_url", "source_first"),
    [
        ("31705:383001", "https://manga-park.com/title/99999#chapter-383001", False),
        ("31705:99999", SOURCE_URL, False),
        ("31705:383001", "https://manga-park.com/title/99999#chapter-383001", True),
        ("31705:99999", SOURCE_URL, True),
    ],
)
async def test_source_and_catalog_native_id_mismatch_fails_in_either_order(
    configured_id: str, source_url: str, source_first: bool
) -> None:
    adapter = MangaParkAdapter()
    if source_first:
        adapter.resolve_initial_navigation_url(source_url)
        with pytest.raises(UnknownPageStateError, match="differs"):
            await adapter.configure_target_identity(configured_id, "independent-work-key")
    else:
        await adapter.configure_target_identity(configured_id, "independent-work-key")
        with pytest.raises(UnknownPageStateError, match="differs"):
            adapter.resolve_initial_navigation_url(source_url)


async def test_malformed_catalog_native_identity_is_rejected() -> None:
    adapter = MangaParkAdapter()

    with pytest.raises(UnknownPageStateError, match="identity is malformed"):
        await adapter.configure_target_identity("31705:0", "manual-work-key")


async def test_output_metadata_uses_observed_work_chapter_order_and_genre() -> None:
    adapter = MangaParkAdapter()
    adapter._work_title = "Synthetic Work"
    adapter._episode_title = "Synthetic chapter"
    adapter._episode_order = "7"

    assert adapter.get_output_metadata() == {
        "title": "Synthetic Work - Synthetic chapter",
        "order": "7",
        "genre": "漫画",
    }


async def test_lossless_webp_preserves_all_rgba_channels() -> None:
    expected = bytes((237, 19, 128, 0, 37, 219, 142, 127, 9, 120, 250, 255))
    png = BytesIO()
    with Image.frombytes("RGBA", (3, 1), expected) as source:
        source.save(png, format="PNG")

    (result,) = _prefer_lossless_webp((capture_png_bytes(png.getvalue()),))

    assert result.mime_type == "image/webp"
    assert result.file_extension == ".webp"
    assert (result.width, result.height) == (3, 1)
    assert result.data[8:16] == b"WEBPVP8L"
    with Image.open(BytesIO(result.data)) as decoded:
        assert decoded.convert("RGBA").tobytes() == expected
