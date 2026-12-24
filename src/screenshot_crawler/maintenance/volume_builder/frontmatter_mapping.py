"""Review all actual-volume/product assignments before any reader is opened."""

from dataclasses import dataclass

from screenshot_crawler.catalog.job_lock import CatalogJobLock
from screenshot_crawler.site_adapters.bookwalker.access import bookwalker_access_profile
from screenshot_crawler.site_adapters.bookwalker.discovery import BookWalkerDiscoveryAdapter
from screenshot_crawler.site_adapters.bookwalker.work_search import (
    WorkCandidate,
    candidate_series_url,
    exact_candidate,
    search_works,
)

from .frontmatter import (
    current_mapping,
    load_frontmatter_state,
    merge_volume_starts,
    update_mappings,
)
from .frontmatter_reference import (
    SeriesReference,
    confirmed_product,
    read_series,
    read_series_in_session,
    registered_series,
)
from .inventory import FinalizationError, FinalizationStale
from .piccoma_reference import public_reference_session


@dataclass(frozen=True, slots=True)
class MappingProposal:
    number: int
    product_id: str | None
    status: str
    saved: dict | None


@dataclass(frozen=True, slots=True)
class SeriesSearch:
    reference: SeriesReference | None
    candidates: tuple[WorkCandidate, ...] = ()
    message: str = ''


async def find_mapping_reference(
    root, plan, *, catalog, watchlist, runtime, check, progress=lambda _text: None,
    search_only=False, candidate=None,
):
    """Find a URL without publishing a mapping or changing Catalog/Watchlist."""
    with CatalogJobLock(catalog), CatalogJobLock(root / 'frontmatter-browser'):
        check()
        saved = registered_series(watchlist, plan.inventory.work.work_key)
        if not search_only and candidate is None:
            state, _, _ = load_frontmatter_state(root, plan.inventory)
            urls = {entry['series_url'] for number, source in merge_volume_starts(plan).items()
                    if (entry := current_mapping(plan, state, number, source))
                    and entry.get('status') == 'confirmed' and entry.get('series_url')}
            if len(urls) > 1 or (not urls and len(saved) > 1):
                return SeriesSearch(None, message='保存済み・登録済みのシリーズが複数あります。作品名で検索するかURLを指定してください。')
            url = next(iter(urls)) if urls else saved[0] if saved else None
            if url:
                reference = await read_series(plan.inventory, watchlist, runtime, url)
                check()
                return SeriesSearch(reference, message='保存済み・登録済みのシリーズを確認しました。')
        async with public_reference_session(runtime, 'bookwalker', bookwalker_access_profile()) as session:
            if candidate is None:
                progress(f'「{plan.inventory.work.title}」をBOOK☆WALKERで検索中…')
                search = await session.observe(lambda page: search_works(page, plan.inventory.work.title))
                check()
                candidate = exact_candidate(search, plan.inventory.work)
                if candidate is None:
                    message = ('検索候補がありません。シリーズURLを手動入力できます。' if not search.candidates
                               else '作品名・著者・種類・版を確認して候補を選んでください。')
                    if not search.complete:
                        message += ' 検索結果の一部（最大24件）です。自動選択しません。'
                    return SeriesSearch(None, search.candidates, message)
            check()
            progress(f'「{candidate.title}」の商品とシリーズを確認中…')
            url = await session.observe(lambda page: candidate_series_url(page, candidate))
            check()
            reference = await read_series_in_session(session, plan.inventory.work, url, saved)
            if not any(product.url == candidate.url for product in reference.products):
                raise FinalizationError('選択した商品を現在のシリーズ一覧で確認できません')
            check()
            return SeriesSearch(reference, message='BOOK☆WALKERのシリーズを確認しました。商品・版と巻対応は未確定です。')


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
    plan=None,
):
    """Read the first volume once as representative bibliographic evidence."""
    products = {product.external_id: product for product in reference.products}
    ids = tuple(dict.fromkeys(value for value in selections.values() if value is not None))
    if any(product_id not in products for product_id in ids):
        raise FinalizationError("選択した商品を公開一覧で確認できません。再取得してください")
    if not ids:
        return {}
    with CatalogJobLock(catalog), CatalogJobLock(root / "frontmatter-browser"):
        effective = dict(selections)
        if plan is not None and 1 not in effective and (source_id := merge_volume_starts(plan).get(1)):
            state, _, _ = load_frontmatter_state(root, plan.inventory)
            first = current_mapping(plan, state, 1, source_id)
            if first and first.get("status") == "confirmed":
                effective[1] = first["product_id"]
        product = representative_product(reference, effective)
        adapter = BookWalkerDiscoveryAdapter()
        async with public_reference_session(runtime, "bookwalker", bookwalker_access_profile()) as session:
            check()
            progress(f"{product.title} の作品名・著者を確認中…")
            author = await session.observe(lambda page: adapter.preview_frontmatter_author(page, product))
        check()
    return {product.external_id: author}


def representative_product(reference, selections):
    """Prefer an explicit actual-volume-one choice, otherwise unique public volume one."""
    products = {product.external_id: product for product in reference.products}
    if selections.get(1) in products:
        return products[selections[1]]
    candidates = reference.candidates(1)
    if len(candidates) != 1:
        raise FinalizationError("作品の書誌を確認するため、実巻1の商品を指定してください")
    return candidates[0]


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
        representative = representative_product(reference, ownership) if any(selections.values()) else None
        # Keep the exact evidence shown for approval; saving must not fetch it again.
        # The mapping CAS and fresh-plan check still reject concurrent local edits.
        authors = expected_authors
        if representative is not None:
            if authors is None:
                adapter = BookWalkerDiscoveryAdapter()
                async with public_reference_session(runtime, "bookwalker", bookwalker_access_profile()) as session:
                    check()
                    progress(f"{representative.title} の作品名・著者を確認中…")
                    author = await session.observe(
                        lambda page: adapter.preview_frontmatter_author(page, representative),
                    )
                authors = {representative.external_id: author}
            if set(authors) != {representative.external_id}:
                raise FinalizationStale("確認した先頭巻と選択商品が一致しません。対応を確認し直してください")
        for number, product_id in sorted(selections.items()):
            check()
            saved = current_mapping(plan, state, number, starts[number])
            if product_id is None:
                entries[number] = None
            elif saved and saved.get("status") == "confirmed" and saved.get("product_id") == product_id:
                entries[number] = saved
            else:
                entries[number] = confirmed_product(
                    plan.inventory, reference, number, products[product_id], authors[representative.external_id],
                    f"{note.strip()}（実巻 {number} → {products[product_id].title}）", allow_volume_override=True,
                    author_source_url=representative.url,
                )
        check()
        current = fresh_plan() if fresh_plan is not None else plan
        if current.draft != plan.draft or current.inventory.layout_revision != plan.inventory.layout_revision:
            raise FinalizationStale("公開書誌の確認中に巻設定または入力が変わりました")
        update_mappings(root, current, entries, expected_token)
        return current
