"""Read or reuse public bibliographic evidence for the default folder name."""

from screenshot_crawler.site_adapters.bookwalker.discovery import (
    bookwalker_temporary_free_counterpart_title,
    parse_bookwalker_order,
)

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
    selected = set(ids)
    duplicates = {
        product.external_id for product in products.values()
        if product.external_id not in selected
        and (counterpart := bookwalker_temporary_free_counterpart_title(product.title)) is not None
        and sum(' '.join((chosen.title or '').split()) == counterpart
                and bookwalker_temporary_free_counterpart_title(chosen.title) is None
                for chosen in numbered.values()) == 1
    }
    required = products.keys() - duplicates
    if (not numbered or len(numbered) != len(merge_volume_starts(plan))
            or sorted(numbered) != list(range(1, len(required) + 1))
            or len(ids) != len(selected) or selected != required):
        raise FinalizationError(
            "公開巻番号または保存済みの巻対応を確認できません。通常商品全件の対応・公開一覧の更新を"
            "「BOOK☆WALKER 全巻の対応・巻頭素材準備」で確認し、各実巻の商品を手動指定・保存してから"
            "フォルダー名を再取得してください。未選択の期間限定無料版は、表記を除いたタイトルが"
            "確定済み通常版と一意に一致する場合だけ重複として扱います"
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
        if bookwalker_temporary_free_counterpart_title(product.title) is not None:
            automatic = False
            break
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
