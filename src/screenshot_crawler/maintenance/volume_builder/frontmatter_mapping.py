"""Review all actual-volume/product assignments before any reader is opened."""

from dataclasses import dataclass

from screenshot_crawler.catalog.job_lock import CatalogJobLock
from screenshot_crawler.site_adapters.bookwalker.access import bookwalker_access_profile
from screenshot_crawler.site_adapters.bookwalker.discovery import BookWalkerDiscoveryAdapter

from .frontmatter import (
    current_mapping,
    load_frontmatter_state,
    merge_volume_starts,
    update_mappings,
)
from .frontmatter_reference import SeriesReference, confirmed_product, read_series
from .inventory import FinalizationError, FinalizationStale
from .piccoma_reference import public_reference_session


@dataclass(frozen=True, slots=True)
class MappingProposal:
    number: int
    product_id: str | None
    status: str
    saved: dict | None


def propose_mappings(plan, state, reference: SeriesReference | None):
    """Use exact title numbers, preserve current confirmations, leave ties unset."""
    result = []
    products = {product.external_id: product for product in reference.products} if reference else {}
    for number, source_id in sorted(merge_volume_starts(plan).items()):
        saved = current_mapping(plan, state, number, source_id)
        if saved and saved.get("status") == "confirmed":
            present = reference is None or saved["product_id"] in products
            result.append(MappingProposal(number, saved["product_id"] if present else None,
                                          "confirmed" if present else "missing", saved))
            continue
        candidates = reference.candidates(number) if reference else ()
        result.append(MappingProposal(
            number, candidates[0].external_id if len(candidates) == 1 else None,
            "suggested" if len(candidates) == 1 else "ambiguous" if candidates else "unmapped", saved,
        ))
    return tuple(result)


async def read_mapping_reference(root, plan, *, catalog, watchlist, runtime, url, check):
    with CatalogJobLock(catalog), CatalogJobLock(root / "frontmatter-browser"):
        check()
        reference = await read_series(plan.inventory, watchlist, runtime, url)
        check()
        return reference


async def read_mapping_authors(
    root, reference, selections, *, catalog, runtime, check=lambda: None, progress=lambda _text: None,
):
    """Read selected public authors for display before the operator approves."""
    products = {product.external_id: product for product in reference.products}
    ids = tuple(dict.fromkeys(value for value in selections.values() if value is not None))
    if any(product_id not in products for product_id in ids):
        raise FinalizationError("選択した商品を公開一覧で確認できません。再取得してください")
    authors = {}
    with CatalogJobLock(catalog), CatalogJobLock(root / "frontmatter-browser"):
        adapter = BookWalkerDiscoveryAdapter()
        async with public_reference_session(runtime, "bookwalker", bookwalker_access_profile()) as session:
            for product_id in ids:
                check()
                product = products[product_id]
                progress(f"{product.title} の公開著者を確認中…")
                authors[product_id] = await session.observe(
                    lambda page, item=product: adapter.preview_frontmatter_author(page, item),
                )
        check()
    return authors


async def confirm_mappings(
    root, plan, reference, selections, *, expected_token, catalog, runtime, note,
    check=lambda: None, progress=lambda _text: None, fresh_plan=None, expected_authors=None,
):
    """Validate all reviewed products, then publish one CAS; never partially save."""
    if not note.strip():
        raise FinalizationError("作品・版・巻対応の確認理由が必要です")
    starts = merge_volume_starts(plan)
    if not selections or any(type(number) is not int or number not in starts for number in selections):
        raise FinalizationError("対応を確定する話統合巻を選択してください")
    products = {product.external_id: product for product in reference.products}
    if any(product_id is not None and product_id not in products for product_id in selections.values()):
        raise FinalizationError("選択した商品を公開一覧で確認できません。再取得してください")
    with CatalogJobLock(catalog), CatalogJobLock(root / "frontmatter-browser"):
        state, token, _ = load_frontmatter_state(root, plan.inventory)
        if token != expected_token:
            raise FinalizationStale("対応表の表示後に巻頭設定が変わりました。再読込してください")
        # Reject collisions, including an unselected saved assignment, before any GET.
        ownership = {number: entry.get("product_id") for number, source_id in starts.items()
                     if (entry := current_mapping(plan, state, number, source_id))
                     and entry.get("status") == "confirmed"}
        ownership.update(selections)
        ids = [product_id for product_id in ownership.values() if product_id is not None]
        if len(ids) != len(set(ids)):
            raise FinalizationError("同じBOOK☆WALKER商品を複数巻に対応付けできません")
        entries = {}
        adapter = BookWalkerDiscoveryAdapter()
        async with public_reference_session(runtime, "bookwalker", bookwalker_access_profile()) as session:
            for number, product_id in sorted(selections.items()):
                check()
                saved = current_mapping(plan, state, number, starts[number])
                if product_id is None:
                    entries[number] = None
                elif saved and saved.get("status") == "confirmed" and saved.get("product_id") == product_id:
                    entries[number] = saved
                else:
                    product = products[product_id]
                    progress(f"実巻 {number} → {product.title} の公開書誌を確認中…")
                    author = await session.observe(lambda page, item=product: adapter.preview_frontmatter_author(page, item))
                    if expected_authors is not None and (
                        product_id not in expected_authors or author != expected_authors[product_id]
                    ):
                        raise FinalizationStale("確認画面の表示後に公開著者が変わりました。対応を確認し直してください")
                    entries[number] = confirmed_product(
                        plan.inventory, reference, number, product, author,
                        f"{note.strip()}（実巻 {number} → {product.title}）", allow_volume_override=True,
                    )
        check()
        current = fresh_plan() if fresh_plan is not None else plan
        if current.draft != plan.draft or current.inventory.layout_revision != plan.inventory.layout_revision:
            raise FinalizationStale("公開書誌の確認中に巻設定または入力が変わりました")
        update_mappings(root, current, entries, expected_token)
        return current
