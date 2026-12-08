"""Read public bibliographic evidence for an explicitly requested folder name."""

from screenshot_crawler.site_adapters.bookwalker.discovery import parse_bookwalker_order

from .frontmatter_mapping import read_mapping_authors, read_mapping_reference
from .inventory import FinalizationError
from .planner import OutputNaming


async def read_output_naming(root, plan, *, catalog, watchlist, runtime, url, check, progress):
    reference = await read_mapping_reference(
        root, plan, catalog=catalog, watchlist=watchlist, runtime=runtime, url=url, check=check,
    )
    numbered = {}
    for product in reference.products:
        if product.special:
            continue
        order, _ = parse_bookwalker_order(product.title)
        if order is None or not order.isdigit() or int(order) <= 0 or int(order) in numbered:
            raise FinalizationError("公開巻番号が不明または重複しています。版とシリーズを確認してください")
        numbered[int(order)] = product
    if not numbered or sorted(numbered) != list(range(1, len(numbered) + 1)):
        raise FinalizationError("公開巻の連続した一覧を確認できません。全巻数を確定できません")
    authors = await read_mapping_authors(
        root, reference, {1: numbered[1].external_id}, catalog=catalog, runtime=runtime,
        check=check, progress=progress,
    )
    author = authors.get(numbered[1].external_id)
    if not isinstance(author, str) or not author.strip():
        raise FinalizationError("BOOK☆WALKERの公開著者を取得できませんでした")
    return OutputNaming(reference.title, author.strip(), len(numbered), True, reference.url, reference.digest)
