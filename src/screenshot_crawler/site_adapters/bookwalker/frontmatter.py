"""Trial-only entry for the explicitly requested frontmatter operation."""

import asyncio
from urllib.parse import parse_qs, urlparse

from screenshot_crawler.core.errors import UnknownPageStateError
from screenshot_crawler.site_adapters.bookwalker.adapter import BookWalkerAdapter
from screenshot_crawler.site_adapters.bookwalker.discovery import parse_bookwalker_product_url
from screenshot_crawler.site_adapters.bookwalker.original_capture import (
    native_png_pixel_exact_match,
)
from screenshot_crawler.site_adapters.bookwalker.reader_controls import ReaderControlKind


def trial_redirect_content_id(proof: object, product_url: str) -> str | None:
    """Accept only the observed two-302 trial route, including its product backlink."""
    product = parse_bookwalker_product_url(product_url)
    if product is None or product.url != product_url or not isinstance(proof, dict):
        return None
    try:
        if proof['product_url'] != product_url:
            return None
        first, middle, last = proof['documents']
        viewer_url = proof['viewer_url']
        viewer = urlparse(viewer_url)
        args = parse_qs(viewer.query, keep_blank_values=True, strict_parsing=True)
        if (viewer.scheme != 'https' or viewer.netloc != 'viewer.bookwalker.jp'
                or viewer.path != '/03/30/viewer.html' or viewer.params or viewer.fragment
                or set(args) != {'cid', 'cty'} or args['cty'] != ['2'] or len(args['cid']) != 1):
            return None
        content_id = args['cid'][0]
        target = parse_bookwalker_product_url(f'https://bookwalker.jp/de{content_id}/')
        if target is None or target.external_id != content_id or content_id == product.external_id:
            return None
        api = urlparse(middle['url'])
        api_args = parse_qs(api.query, keep_blank_values=True, strict_parsing=True)
        if (api.scheme != 'https' or api.netloc != 'viewer.bookwalker.jp'
                or api.path != '/browserWebApi/03/view' or api.params or api.fragment
                or api_args != {'cid': [content_id], 'backUrl': [product_url]}):
            return None
        if (first != {'url': product_url + '?sample=1', 'status': 302, 'location': middle['url']}
                or middle != {'url': middle['url'], 'status': 302, 'location': viewer_url}
                or last != {'url': viewer_url, 'status': 200, 'location': None}):
            return None
        return content_id
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


class BookWalkerFrontmatterAdapter(BookWalkerAdapter):
    """Reuse capture/rewind proofs without the ordinary auto-entry fallbacks."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.capture_mode = "native"
        self.trial_redirect = None

    def _entry_content_ids_match(self, actual, expected):
        if super()._entry_content_ids_match(actual, expected):
            return True
        product_id = getattr(self, '_frontmatter_product_id', None)
        product_url = f'https://bookwalker.jp/de{product_id}/'
        redirected = trial_redirect_content_id(self.trial_redirect, product_url)
        if (redirected is not None and expected == product_id and actual == redirected
                and self._initial_content_id in {product_id, redirected}):
            # All subsequent capture/rewind proofs bind to the actual viewer CID.
            self._initial_content_id = redirected
            return True
        return False

    async def _activate_reader_control(self, page, link):
        self.trial_redirect = None
        product_url = f'https://bookwalker.jp/de{getattr(self, "_frontmatter_product_id", None)}/'
        metadata = await self._reader_control_metadata(link)
        if (metadata.get('action') != 'trial_reading'
                or metadata.get('href') != product_url + '?sample=1'
                or metadata.get('uuid') != self._frontmatter_product_id):
            return await super()._activate_reader_control(page, link)
        requests = []

        def record(request):
            if request.is_navigation_request() and request.frame == page.main_frame and len(requests) < 8:
                requests.append(request)

        page.on('request', record)
        try:
            await super()._activate_reader_control(page, link)
            if urlparse(page.url).path == '/browserWebApi/03/view':
                await page.wait_for_url('https://viewer.bookwalker.jp/03/30/viewer.html?*',
                                        timeout=self.navigation_wait_timeout_ms)
            final = next((request for request in reversed(requests) if request.url == page.url), None)
            chain = []
            while final is not None and len(chain) < 4:
                chain.append(final)
                final = final.redirected_from
            if len(chain) != 3 or final is not None:
                return
            documents = []
            for request in reversed(chain):
                if (request.method != 'GET' or not request.is_navigation_request()
                        or request.frame != page.main_frame):
                    return
                response = await asyncio.wait_for(request.response(), timeout=5)
                if response is None or response.from_service_worker:
                    return
                documents.append({'url': request.url, 'status': response.status,
                                  'location': response.headers.get('location')})
            proof = {'product_url': product_url, 'viewer_url': page.url, 'documents': documents}
            if trial_redirect_content_id(proof, product_url) is not None:
                self.trial_redirect = proof
        finally:
            page.remove_listener('request', record)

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
        self.trial_redirect = None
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
