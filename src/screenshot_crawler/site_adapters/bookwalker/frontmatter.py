"""Trial-only entry for the explicitly requested frontmatter operation."""

from screenshot_crawler.core.errors import UnknownPageStateError
from screenshot_crawler.site_adapters.bookwalker.adapter import BookWalkerAdapter
from screenshot_crawler.site_adapters.bookwalker.discovery import parse_bookwalker_product_url
from screenshot_crawler.site_adapters.bookwalker.original_capture import (
    native_png_pixel_exact_match,
)
from screenshot_crawler.site_adapters.bookwalker.reader_controls import ReaderControlKind


class BookWalkerFrontmatterAdapter(BookWalkerAdapter):
    """Reuse capture/rewind proofs without the ordinary auto-entry fallbacks."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.capture_mode = "native"

    async def capture_page(self, page):
        captures = await super().capture_page(page)
        if not captures:
            raise UnknownPageStateError("巻頭素材の元画像を検証できません。画面キャプチャには切り替えません")
        return captures

    async def _capture_original_jpegs(self, page, native_captures):
        candidates = await super()._capture_original_jpegs(page, native_captures)
        if candidates is None:
            return None
        proofs = []
        for native, candidate in zip(native_captures, candidates, strict=True):
            proof = await native_png_pixel_exact_match(
                page, native.data, candidate.data, candidate.mime_type,
            )
            proofs.append(proof)
        self._capture_debug["bookwalker_capture"]["original_match"]["full_pixel_comparisons"] = proofs
        if all(proof.get("available") is True and proof.get("exact") is True for proof in proofs):
            return candidates
        return None

    async def get_capture_targets(self, page):
        # Core also asks for targets after CaptureUnavailableError/timeouts.
        # Reject this route so it cannot reach canvas/Locator screenshots.
        raise UnknownPageStateError("巻頭素材は元画像取得が必要です。画面キャプチャには切り替えません")

    async def _press_initial_home(self, page):
        # The restored page and the cover can share one renderer. Start a new
        # capture window at the real navigation boundary, as ordinary turns do,
        # so old-position draws cannot be mistaken for a two-part cover.
        await self._clear_geometry_trace(page)
        await self._arm_native_capture(page)
        await page.evaluate("() => { window.__bookwalkerDirectOriginalEnabled = true; }")
        await super()._press_initial_home(page)

    def resolve_initial_navigation_url(self, source_url):
        product = parse_bookwalker_product_url(source_url)
        if product is None or product.url != source_url:
            raise UnknownPageStateError("巻頭素材には紐付けた正規商品URLが必要です")
        self._frontmatter_product_id = product.external_id
        return product.url

    def _strict_expected_kind(self):
        return ReaderControlKind.TRIAL

    async def _open_reader_from_product(self, page):
        await self._open_strict_reader_from_product(page)

    async def initialize(self, page):
        product = parse_bookwalker_product_url(page.url)
        if (product is None or product.url != page.url
                or product.external_id != getattr(self, "_frontmatter_product_id", None)):
            raise UnknownPageStateError("巻頭素材は紐付けたBOOK☆WALKER商品ページから準備してください")
        await super().initialize(page)
