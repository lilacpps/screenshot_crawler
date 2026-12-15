"""Look for public volume evidence in acquisition order, then via title search."""

from __future__ import annotations

from contextlib import AsyncExitStack
from pathlib import Path

from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.registration.observation import ObservationUnavailable
from screenshot_crawler.site_adapters import hakusensha_volume
from screenshot_crawler.site_adapters.comicfuz import volume_mapping as comicfuz
from screenshot_crawler.site_adapters.comicfuz.access import comicfuz_access_profile
from screenshot_crawler.site_adapters.hanayume.access import hanayume_access_profile
from screenshot_crawler.site_adapters.piccoma.volume_mapping import normalized
from screenshot_crawler.site_adapters.piccoma.work_search import WorkCandidate
from screenshot_crawler.site_adapters.younganimal.access import younganimal_access_profile
from screenshot_crawler.site_adapters.zeblack import volume_mapping as zeblack
from screenshot_crawler.site_adapters.zeblack.access import zeblack_access_profile
from screenshot_crawler.volume_reference import authors_match

from .inventory import FinalizationError, InputInventory
from .piccoma_reference import (
    ReferenceSearch,
    find_reference,
    has_numbered_ranges,
    matches_work,
    piccoma_session,
    public_reference_session,
)
from .reference_sources import SITE_LABELS, reference_location

_NATIVE_PROFILES = {
    "zeblack": zeblack_access_profile,
    "younganimal": younganimal_access_profile,
    "comicfuz": comicfuz_access_profile,
    "hanayume": hanayume_access_profile,
}


async def fetch_reference(value: str, runtime_path: Path):
    location = reference_location(value)
    if location is None:
        raise FinalizationError("対応サイトの作品URLを入力してください")
    site, product, url = location
    async with _site_session(site, runtime_path) as session:
        return await _read_site_reference(session, site, product, url)


def _site_session(site: str, runtime_path: Path):
    if site == "piccoma":
        return piccoma_session(runtime_path)
    return public_reference_session(runtime_path, site, _NATIVE_PROFILES[site]())


async def _read_site_reference(session, site: str, product: str, url: str):
    if site == "piccoma":
        return await session.reference(url)
    if site == "zeblack":
        return await zeblack.observe_volume_reference(session.observe, product)
    if site == "comicfuz":
        return await session.observe(lambda page: comicfuz.observe_volume_reference(page, url))
    return await hakusensha_volume.observe_series_reference(session.observe, site, product)


def _candidate(reference, evidence):
    return WorkCandidate(
        reference.product, reference.title, reference.author, evidence, reference.url,
    )


def _selectable(candidates, title):
    return tuple(candidate for candidate in candidates if normalized(candidate.title) == normalized(title))


async def discover_reference(
    inventory: InputInventory, saved: dict | None, runtime_path: Path,
) -> ReferenceSearch:
    async with AsyncExitStack() as stack:
        sessions = {}

        async def session_for(site):
            if site not in sessions:
                sessions[site] = await stack.enter_async_context(_site_session(site, runtime_path))
            return sessions[site]

        return await _discover_reference(inventory, saved, session_for)


async def _discover_reference(inventory, saved, session_for):
    work = inventory.work
    candidates = []
    notes = []
    matches = []
    for site, url in inventory.source_reference_urls:
        location = reference_location(url)
        if location is None or location[0] != site:
            continue
        _, product, canonical = location
        ready_ids = {
            row.source.external_id for row in inventory.rows
            if row.status == "ready" and row.kind == "episode" and row.source.site == site
        }
        session = await session_for(site)
        try:
            reference = await _read_site_reference(session, site, product, canonical)
        except (ObservationUnavailable, FinalizationError):
            raise
        except (ValueError, DiscoveryIncompleteError) as exc:
            notes.append(f"{SITE_LABELS[site]}の取得元一覧: {exc}")
            continue
        if (has_numbered_ranges(reference) and matches_work(reference, work, require_author=False)
                and any(episode.external_id in ready_ids for episode in reference.episodes)):
            matches.append(reference)
        candidates.append(_candidate(reference, f"{SITE_LABELS[site]}の取得元"))
    if len(matches) == 1:
        label = SITE_LABELS[matches[0].site]
        return ReferenceSearch(matches[0], (), f"取得元の{label}で公開巻情報を確認しました。")
    if len(matches) > 1:
        return ReferenceSearch(None, tuple(candidates), "巻情報がある取得元が複数あります。作品・版を選んでください。")

    piccoma_saved = saved if saved and saved.get("site", "piccoma") == "piccoma" else None
    result = await find_reference(await session_for("piccoma"), work, (), piccoma_saved)
    if result.reference is not None and has_numbered_ranges(result.reference):
        return result
    candidates.extend(result.candidates)
    if result.message:
        notes.append(result.message)
    if result.reference is not None:
        candidates.append(_candidate(result.reference, "ピッコマの公開一覧"))
        notes.extend(result.reference.issues)
    if not result.complete:
        return ReferenceSearch(None, tuple(candidates), "\n".join(notes))

    session = await session_for("zeblack")
    found, complete = await zeblack.search_works(session.observe, work.title)
    normalized_title = normalized(work.title)
    if normalized_title != work.title and not any(
        normalized(title) == normalized_title for title, _ in found.values()
    ):
        more, more_complete = await zeblack.search_works(session.observe, normalized_title)
        complete = complete and more_complete and all(
            product not in found or found[product] == data for product, data in more.items()
        )
        found.update(more)
    zebra = tuple(
        WorkCandidate(product, title, author, "ゼブラックの公開検索結果", zeblack.chapter_list_url(product))
        for product, (title, author) in found.items()
    )
    exact = _selectable(zebra, work.title)
    if (complete and len(exact) == 1 and work.author and exact[0].author
            and authors_match(work.author, exact[0].author)):
        try:
            reference = await zeblack.observe_volume_reference(session.observe, exact[0].product)
        except ObservationUnavailable:
            raise
        except ValueError as exc:
            notes.append(f"ゼブラックの公開巻一覧: {exc}")
        else:
            if matches_work(reference, work, require_author=True):
                return ReferenceSearch(reference, (), "作品名・著者が一致するゼブラックの公開巻情報を確認しました。")
    candidates.extend(zebra)
    message = "公開検索の候補から作品・版を確認してください。" if candidates else "公開検索に作品候補がありません。"
    if not complete:
        notes.append("ゼブラックの検索結果は全件を確認できていません。")
    unique = tuple({candidate.url: candidate for candidate in candidates}.values())
    return ReferenceSearch(None, unique, "\n".join((message, *notes)))
