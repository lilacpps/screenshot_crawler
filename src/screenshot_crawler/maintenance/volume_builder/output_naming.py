"""Read or reuse public bibliographic evidence for the default folder name."""

from screenshot_crawler.site_adapters.bookwalker.discovery import parse_bookwalker_order

from .frontmatter import current_mapping, load_frontmatter_state, merge_volume_starts
from .frontmatter_mapping import read_mapping_authors, read_mapping_reference
from .inventory import FinalizationError, FinalizationStale
from .planner import OutputNaming


def _reviewed_numbering(root, plan, reference):
    """Use complete saved product assignments, never listing position."""
    state, _, _ = load_frontmatter_state(root, plan.inventory)
    products = {product.external_id: product for product in reference.products if not product.special}
    numbered = {}
    for number, source_id in merge_volume_starts(plan).items():
        saved = current_mapping(plan, state, number, source_id)
        if (saved and saved.get("status") == "confirmed"
                and saved.get("series_url") == reference.url
                and saved.get("series_digest") == reference.digest
                and saved.get("product_id") in products):
            numbered[number] = products[saved["product_id"]]
    ids = [product.external_id for product in numbered.values()]
    if (not numbered or sorted(numbered) != list(range(1, len(products) + 1))
            or len(ids) != len(set(ids)) or set(ids) != set(products)):
        raise FinalizationError(
            "公開巻番号が不明・欠番・重複です。上下巻などは「BOOK☆WALKER 全巻の対応・巻頭素材準備」で"
            "各実巻の商品を手動指定・保存してから、フォルダー名を再取得してください"
        )
    return numbered


async def read_output_naming(root, plan, *, catalog, watchlist, runtime, url, check, progress,
                             reference=None, authors=None):
    check()
    if reference is None:
        reference = await read_mapping_reference(
            root, plan, catalog=catalog, watchlist=watchlist, runtime=runtime, url=url, check=check,
        )
    elif reference.url != url:
        raise FinalizationStale("確認済みのシリーズとフォルダー名の取得元が異なります")
    numbered = {}
    automatic = True
    for product in reference.products:
        if product.special:
            continue
        order, _ = parse_bookwalker_order(product.title)
        if order is None or not order.isdigit() or int(order) <= 0 or int(order) in numbered:
            automatic = False
            break
        numbered[int(order)] = product
    reviewed = not automatic or not numbered or sorted(numbered) != list(range(1, len(numbered) + 1))
    if reviewed:
        if root is None or plan is None:
            raise FinalizationError("公開巻の連続した一覧を確認できません。手動の巻対応が必要です")
        numbered = _reviewed_numbering(root, plan, reference)
    if authors is None or numbered[1].external_id not in authors:
        authors = await read_mapping_authors(
            root, reference, {1: numbered[1].external_id}, catalog=catalog, runtime=runtime,
            check=check, progress=progress,
        )
    check()
    if reviewed and _reviewed_numbering(root, plan, reference) != numbered:
        raise FinalizationStale("手動指定した巻対応が公開著者の取得中に変わりました。再取得してください")
    author = authors.get(numbered[1].external_id)
    if not isinstance(author, str) or not author.strip():
        raise FinalizationError("BOOK☆WALKERの公開著者を取得できませんでした")
    return OutputNaming(reference.title, author.strip(), len(numbered), True, reference.url, reference.digest)
