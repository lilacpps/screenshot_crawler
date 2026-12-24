"""Read public BookWalker metadata for an explicitly selected Work and volume."""

from dataclasses import dataclass
from pathlib import Path

from screenshot_crawler.site_adapters.bookwalker.access import bookwalker_access_profile
from screenshot_crawler.site_adapters.bookwalker.discovery import (
    BookWalkerDiscoveryAdapter,
    BookWalkerListedProduct,
    find_bookwalker_first_volume_candidates,
    normalize_bookwalker_series_title,
    parse_bookwalker_order,
)
from screenshot_crawler.watchlist.models import WatchlistTarget
from screenshot_crawler.watchlist.service import WatchlistService

from .frontmatter import confirm_bookwalker_mapping
from .inventory import FinalizationError, InputInventory
from .piccoma_reference import public_reference_session


@dataclass(frozen=True, slots=True)
class SeriesReference:
    url: str
    title: str
    digest: str
    products: tuple[BookWalkerListedProduct, ...]
    registered: bool

    def candidates(self, number: int) -> tuple[BookWalkerListedProduct, ...]:
        unnumbered = find_bookwalker_first_volume_candidates(list(self.products), self.title) if number == 1 else ()
        return tuple(product for product in self.products if not product.special and (
            parse_bookwalker_order(product.title)[0] == str(number) or product.external_id in unnumbered
        ))


def registered_series(watchlist: Path, work_key: str) -> tuple[str, ...]:
    adapter = BookWalkerDiscoveryAdapter()
    targets = WatchlistService(watchlist).read_document(require_file=True).targets
    return tuple(dict.fromkeys(
        resolved.discovery_url for target in targets
        if target.work_key == work_key and target.site == "bookwalker"
        and (resolved := adapter.resolve_registration_url(target.url)).discovery_url is not None
    ))


async def read_series(
    inventory: InputInventory, watchlist: Path, runtime: Path, url: str = "",
) -> SeriesReference:
    adapter = BookWalkerDiscoveryAdapter()
    saved = registered_series(watchlist, inventory.work.work_key)
    if not url:
        if len(saved) != 1:
            raise FinalizationError("BOOK☆WALKERのシリーズURLを指定してください")
        url = saved[0]
    canonical = adapter.resolve_registration_url(url).discovery_url
    if canonical is None or url != canonical:
        raise FinalizationError("BOOK☆WALKERの正規シリーズ一覧URLを指定してください")
    work = inventory.work
    async with public_reference_session(runtime, "bookwalker", bookwalker_access_profile()) as session:
        return await read_series_in_session(session, work, canonical, saved)


async def read_series_in_session(session, work, canonical, saved):
    adapter = BookWalkerDiscoveryAdapter()
    target = WatchlistTarget("frontmatter-preview", work.work_key, "bookwalker", canonical, work.title)
    preview, products, title = await session.observe(
        lambda page: adapter.preview_frontmatter_series(page, target),
    )
    return SeriesReference(canonical, title, preview.digest, tuple(products), canonical in saved)


async def select_product(
    inventory: InputInventory, reference: SeriesReference, runtime: Path,
    number: int, product_id: str, note: str, *, allow_volume_override: bool = False,
) -> dict:
    products = reference.products if allow_volume_override else reference.candidates(number)
    product = next((item for item in products if item.external_id == product_id), None)
    if product is None:
        raise FinalizationError("選択された商品を指定巻の公開一覧で確認できません")
    adapter = BookWalkerDiscoveryAdapter()
    async with public_reference_session(runtime, "bookwalker", bookwalker_access_profile()) as session:
        author = await session.observe(lambda page: adapter.preview_frontmatter_author(page, product))
    return confirmed_product(inventory, reference, number, product, author, note,
                             allow_volume_override=allow_volume_override)


def metadata_warnings(work, reference, author):
    """Public BookWalker metadata is authoritative for the reviewed mapping."""
    warnings = []
    if normalize_bookwalker_series_title(work.title) != normalize_bookwalker_series_title(reference.title):
        warnings.append(f"作品名が異なります：Work「{work.title}」／BOOK☆WALKER「{reference.title}」")
    expected = normalize_bookwalker_series_title(work.author)
    actual = normalize_bookwalker_series_title(author)
    if not actual:
        warnings.append("BOOK☆WALKERの公開著者は未取得です")
    elif not expected:
        warnings.append(f"Workの著者は未登録です。BOOK☆WALKERの公開著者「{author}」を使用します")
    elif expected != actual:
        warnings.append(f"著者が異なります：Work「{work.author}」／BOOK☆WALKER「{author}」")
    return tuple(warnings)


def confirmed_product(inventory, reference, number, product, author, note, *, allow_volume_override=False,
                      author_source_url=None):
    """Keep reviewed public metadata; local metadata differences are warnings."""
    entry = {
        **confirm_bookwalker_mapping(
            volume=number, product_id=product.external_id, url=product.url, title=product.title or "",
            confirmation_note=note, series_url=reference.url,
        ),
        "series_digest": reference.digest, "public_author": author,
        "public_series_title": reference.title, "metadata_authority": "bookwalker_public",
        "metadata_warnings": list(metadata_warnings(inventory.work, reference, author)),
    }
    if author_source_url is not None:
        entry.update(public_author_scope="representative_first_volume", public_author_source_url=author_source_url)
    if allow_volume_override and product not in reference.candidates(number):
        entry.update(volume_override=True, public_volume=parse_bookwalker_order(product.title)[0])
    return entry
